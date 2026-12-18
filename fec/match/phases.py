"""Give every person one donor key, joining on proof."""

import re
from collections import defaultdict
from itertools import combinations, product

import pandas as pd
from rapidfuzz.distance import Levenshtein

from fec import common
from fec.match import keys, proof

logger = common.get_logger(__name__)
_TOKEN_SPLIT_RE = re.compile(r"[\s,]+")
# A shorter name word is an initial, not a word.
SHORTEST_NAME_WORD = 2
# Most words a compound surname adds to the shorter one.
MOST_EXTRA_SURNAME_WORDS = 2


def identify_donors(
    df: pd.DataFrame, identity_rules: keys.IdentityRules, earlier_keys: dict
) -> tuple[pd.DataFrame, list]:
    """Give each person one key; return the unproven pairs."""
    df = df.reset_index(drop=True)
    hold_group = keys.find_held_groups(df, identity_rules)
    held = hold_group.ne("")
    individual = df["entity_type"].eq("INDIVIDUAL")
    people = df[individual & ~held]
    match, unproven = match_donors(people, identity_rules)
    person_keys, lost = keys.keep_earlier_keys(match, people["sub_id"], earlier_keys)
    if lost:
        logger.warning("%s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5]))
    organization = ~individual & ~held
    organization_keys = keys.build_organization_keys(df.loc[organization, "contributor_name"])
    held_keys = hold_group[held].map(keys.build_hold_key)
    df["donor_key"] = pd.concat([person_keys, organization_keys, held_keys])
    df["identity_status"] = held.map({True: "held", False: "confirmed"})
    keys.validate_donors(df, identity_rules)
    return df, unproven


def match_donors(individuals: pd.DataFrame, identity_rules: keys.IdentityRules) -> tuple[pd.Series, list]:
    """Return each filing's key and the unproven pairs of filings."""
    profiles, profile_ids = proof.build_profiles(individuals)
    matcher = _Matcher(profiles, identity_rules)
    candidates = sorted(find_candidate_pairs(profiles))
    left_apart = matcher.join_on_proof(candidates)
    matcher.apply_reviewed_merges(dict(zip(individuals["sub_id"], profile_ids, strict=True)))

    key_of_profile = {pid: keys.build_group_key(matcher.groups.find(pid)) for pid in profiles}
    unproven = [
        (profiles[a].first_sub_id, profiles[b].first_sub_id, kind, evidence) for a, b, kind, evidence in left_apart
    ]
    return profile_ids.map(key_of_profile), unproven


def find_candidate_pairs(profiles: dict[str, proof.Profile]) -> set[tuple[str, str]]:
    """Return every pair of profiles the name phases find."""
    ids_of_name = defaultdict(list)
    for profile_id, profile in profiles.items():
        ids_of_name[profile.filed.key].append(profile_id)
    pairs = _find_name_format_pairs(profiles)
    for ids in ids_of_name.values():
        pairs.update(combinations(sorted(ids), 2))
    variants = _find_variant_name_pairs(ids_of_name) + _find_compound_surname_pairs(ids_of_name)
    for name_a, name_b, required_proof in variants:
        for a, b in product(ids_of_name[name_a], ids_of_name[name_b]):
            if required_proof is None or required_proof(profiles[a].proof, profiles[b].proof):
                pairs.add(tuple(sorted((a, b))))
    return pairs


def _find_variant_name_pairs(ids_of_name: dict) -> list[tuple]:
    """Pair names whose first names or surnames may be one."""
    by_last, by_first = defaultdict(list), defaultdict(list)
    for name in ids_of_name:
        last, separator, first = name.partition("|")
        if separator:
            by_last[last].append(name)
        if first and last:
            by_first[first].append(name)
    pairs = []
    for names in by_last.values():
        pairs.extend((a, b, None) for a, b in combinations(names, 2) if proof.may_first_names_match(a, b))
    for names in by_first.values():
        for a, b in combinations(names, 2):
            if proof.is_surname_variant(a.partition("|")[0], b.partition("|")[0]):
                pairs.append((a, b, _share_street_or_zip_and_employer))
    return pairs


def _share_street_or_zip_and_employer(proof_a: proof.Proof, proof_b: proof.Proof) -> bool:
    """Say if they share a street, or ZIP and employer."""
    return proof.share_street(proof_a, proof_b) or bool(
        proof_a.zip5s & proof_b.zip5s and proof_a.employers & proof_b.employers
    )


def _find_compound_surname_pairs(ids_of_name: dict) -> list[tuple]:
    """Pair a compound surname with the shorter one it holds."""
    tokens_of, names_with_token = {}, defaultdict(set)
    for name in ids_of_name:
        last, separator, first = name.partition("|")
        tokens = _get_long_tokens(f"{last.replace('-', ' ')} {first}")
        if separator and len(tokens) >= 2:
            tokens_of[name] = tokens
            for token in tokens:
                names_with_token[token].add(name)
    pairs = []
    for short_name, short_tokens in tokens_of.items():
        if not _get_long_tokens(short_name.partition("|")[2]):
            continue
        containing_all_words = set.intersection(*(names_with_token[token] for token in short_tokens))
        for long_name in containing_all_words:
            extra = tokens_of[long_name] - short_tokens
            if len(extra) <= MOST_EXTRA_SURNAME_WORDS and extra - proof.GENERATION_SUFFIXES:
                pairs.append((short_name, long_name, proof.share_street))
    return pairs


def _get_long_tokens(text: str) -> frozenset:
    """Return the words of two letters or more."""
    return frozenset(token for token in _TOKEN_SPLIT_RE.split(text) if len(token) >= SHORTEST_NAME_WORD)


def _find_name_format_pairs(profiles: dict[str, proof.Profile]) -> set[tuple[str, str]]:
    """Pair other formats of one name sharing a place."""
    buckets = defaultdict(set)
    for profile_id, profile in profiles.items():
        filed = profile.filed
        for words in (filed.words, _get_long_tokens(f"{filed.last} {filed.first}")):
            if len(words) >= 2:
                buckets[words].add(profile_id)
    pairs = set()
    for profile_ids in buckets.values():
        for a, b in combinations(sorted(profile_ids), 2):
            left, right = profiles[a].proof, profiles[b].proof
            if proof.share_street(left, right) or left.zip5s & right.zip5s:
                pairs.add((a, b))
    return pairs


def has_middle_name_conflict(profile_a: proof.Profile, profile_b: proof.Profile) -> bool:
    """Say whether two profiles file two different middle names."""
    middle_a, middle_b = profile_a.filed.middle, profile_b.filed.middle
    if profile_a.filed.words == profile_b.filed.words or not middle_a or not middle_b:
        return False
    if len(middle_a) == len(middle_b) == 1:
        return middle_a != middle_b
    if middle_a[0] == middle_b[0] and min(len(middle_a), len(middle_b)) == 1:
        return False
    return Levenshtein.distance(middle_a, middle_b) > 1


class _Matcher:
    """The profiles, their groups and the reviewed separations."""

    def __init__(self, profiles: dict[str, proof.Profile], identity_rules: keys.IdentityRules) -> None:
        """Start with each profile a group of its own."""
        self.profiles = profiles
        self.rules = identity_rules
        self.groups = common.UnionFind()

    def apply_reviewed_merges(self, profile_of: dict[str, str]) -> None:
        """Join reviewed pairs whose filings both entered matching."""
        matched = [(profile_of[a], profile_of[b]) for a, b in self.rules.merges if a in profile_of and b in profile_of]
        for a, b in matched:
            self.groups.join(a, b)
        unmatched = len(self.rules.merges) - len(matched)
        if unmatched:
            logger.warning("%s donor merge rules name a filing that is not matched", unmatched)

    def _get_suffixes(self, root: str) -> set[str]:
        """Return the generation suffixes of a group."""
        return {self.profiles[pid].filed.suffix for pid in self.groups.members[root]} - {""}

    def _is_kept_apart(self, root_a: str, root_b: str) -> bool:
        """Check reviewed separations across both groups."""
        members = self.groups.members
        places_a = {place for pid in members[root_a] for place in self.profiles[pid].places}
        places_b = {place for pid in members[root_b] for place in self.profiles[pid].places}
        return keys.are_places_kept_apart(places_a, places_b, self.rules)

    def may_join(self, a: str, b: str) -> bool:
        """Say whether two profiles' groups may join."""
        root_a, root_b = self.groups.find(a), self.groups.find(b)
        suffixes_a, suffixes_b = self._get_suffixes(root_a), self._get_suffixes(root_b)
        if len(suffixes_a | suffixes_b) > 1:
            return False
        one_side_only = bool(suffixes_a) != bool(suffixes_b)
        if one_side_only and not proof.share_street(self.profiles[a].proof, self.profiles[b].proof):
            return False
        return not self._is_kept_apart(root_a, root_b)

    def join_on_proof(self, candidates: list) -> list[tuple[str, str, str, str]]:
        """Join pairs on proof, strongest first; return those left apart."""
        profiles = self.profiles
        ranks = {
            (a, b): proof.rank_proof(profiles[a].proof, profiles[b].proof)
            for a, b in candidates
            if not has_middle_name_conflict(profiles[a], profiles[b])
        }

        find = self.groups.find
        for rank in (proof.STREET, proof.ZIP5, proof.EMPLOYER):
            eligible = [
                (a, b)
                for (a, b), strength in ranks.items()
                if strength == rank and find(a) != find(b) and self.may_join(a, b)
            ]
            for a, b in self._drop_conflicting_pairs(eligible):
                self.groups.join(a, b)

        return self._unproven_pairs(ranks)

    def _unproven_pairs(self, ranks: dict) -> list[tuple[str, str, str, str]]:
        """Explain unresolved candidates that remain eligible for review."""
        find = self.groups.find
        left_apart = []
        for (a, b), rank in ranks.items():
            if find(a) == find(b) or not self.may_join(a, b):
                continue
            left, right = self.profiles[a], self.profiles[b]
            if rank is not None:
                left_apart.append((a, b, "proof_not_joined", ""))
            elif evidence := proof.name_refused_proof(left.proof, right.proof):
                left_apart.append((a, b, "proof_refused", evidence))
            elif {p[2] for p in left.places} & {p[2] for p in right.places} - {""}:
                left_apart.append((a, b, "no_shared_proof", ""))
        return left_apart

    def _drop_conflicting_pairs(self, pairs: list) -> list:
        """Return the pairs whose joins break no guard together."""
        find = self.groups.find
        trial = common.UnionFind()
        for id_a, id_b in pairs:
            trial.join(find(id_a), find(id_b))
        refused = set()
        for trial_root, roots in trial.members.items():
            suffixes = set().union(*(self._get_suffixes(root) for root in roots))
            if len(suffixes) > 1 or any(self._is_kept_apart(*two) for two in combinations(roots, 2)):
                refused.add(trial_root)
        return [pair for pair in pairs if trial.find(find(pair[0])) not in refused]
