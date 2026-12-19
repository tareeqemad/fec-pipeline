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
    """Give each person one key; return the left_apart pairs."""
    df = df.reset_index(drop=True)
    hold_group = keys.find_held_groups(df, identity_rules)
    held = hold_group.ne("")
    individual = df["entity_type"].eq("INDIVIDUAL")
    people = df[individual & ~held]
    match, left_apart = match_donors(people, identity_rules)
    person_keys, lost = keys.keep_earlier_keys(match, people["sub_id"], earlier_keys)
    if lost:
        logger.warning("%s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5]))
    organization = ~individual & ~held
    organization_keys = keys.build_organization_keys(df.loc[organization, "contributor_name"])
    held_keys = hold_group[held].map(keys.build_hold_key)
    df["donor_key"] = pd.concat([person_keys, organization_keys, held_keys])
    df["identity_status"] = held.map({True: "held", False: "confirmed"})
    keys.check_donors(df, identity_rules)
    return df, left_apart


def match_donors(individuals: pd.DataFrame, identity_rules: keys.IdentityRules) -> tuple[pd.Series, list]:
    """Return each filing's key and the left_apart pairs of filings."""
    profiles, profile_ids = proof.build_profiles(individuals)
    matcher = _Matcher(profiles, identity_rules)
    candidates = sorted(find_candidate_pairs(profiles))
    left_apart = matcher.join_on_proof(candidates)
    matcher.apply_reviewed_merges(dict(zip(individuals["sub_id"], profile_ids, strict=True)))

    key_of_profile = {pid: keys.build_group_key(matcher.groups.find(pid)) for pid in profiles}
    return profile_ids.map(key_of_profile), left_apart


def find_candidate_pairs(profiles: dict[str, proof.Profile]) -> set[tuple[str, str]]:
    """Return every pair of profiles the name phases find."""
    ids_of_name = defaultdict(list)
    for profile_id, profile in profiles.items():
        ids_of_name[profile.filed.key].append(profile_id)
    pairs = set()
    by_last, by_first = defaultdict(list), defaultdict(list)
    for name, ids in ids_of_name.items():
        pairs.update(combinations(ids, 2))
        last, _, first = name.partition("|")
        if first:
            by_last[last].append((first, ids))
            if last:
                by_first[first].append((last, ids))

    for names in by_last.values():
        for (first_a, left), (first_b, right) in combinations(names, 2):
            if proof.may_first_names_match(first_a, first_b):
                pairs.update(product(left, right))
    pairs.update(_find_surname_pairs(by_first, profiles))
    pairs.update(_find_compound_surname_pairs(ids_of_name, profiles))
    pairs.update(_find_name_format_pairs(profiles))
    return {tuple(sorted(pair)) for pair in pairs}


def _find_surname_pairs(by_first: dict, profiles: dict) -> set[tuple[str, str]]:
    """Surname variants require street or both ZIP and employer."""
    pairs = set()
    for names in by_first.values():
        for (last_a, left), (last_b, right) in combinations(names, 2):
            if proof.is_surname_variant(last_a, last_b):
                pairs.update(product(left, right))
    return {(a, b) for a, b in pairs if proof.share_surname_evidence(profiles[a].proof, profiles[b].proof)}


def _find_compound_surname_pairs(ids_of_name: dict, profiles: dict) -> set[tuple[str, str]]:
    """Pair a compound surname with the shorter one it holds."""
    tokens_of, names_with_token = {}, defaultdict(set)
    for name in ids_of_name:
        last, separator, first = name.partition("|")
        tokens = _get_long_tokens(f"{last.replace('-', ' ')} {first}")
        if separator and len(tokens) >= 2:
            tokens_of[name] = tokens
            for token in tokens:
                names_with_token[token].add(name)
    pairs = set()
    for short_name, short_tokens in tokens_of.items():
        if not _get_long_tokens(short_name.partition("|")[2]):
            continue
        containing_all_words = set.intersection(*(names_with_token[token] for token in short_tokens))
        for long_name in containing_all_words:
            extra = tokens_of[long_name] - short_tokens
            if len(extra) > MOST_EXTRA_SURNAME_WORDS or extra <= proof.GENERATION_SUFFIXES:
                continue
            variants = product(ids_of_name[short_name], ids_of_name[long_name])
            pairs.update((a, b) for a, b in variants if proof.share_street(profiles[a].proof, profiles[b].proof))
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
    for ids in buckets.values():
        for a, b in combinations(ids, 2):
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

    def join_on_proof(self, candidates: list) -> list[tuple[str, str, str, str]]:
        """Join pairs on proof, strongest first; return those left apart."""
        profiles = self.profiles
        ranks = {
            (a, b): proof.rank_proof(profiles[a].proof, profiles[b].proof)
            for a, b in candidates
            if not has_middle_name_conflict(profiles[a], profiles[b])
        }

        blocked = {}
        for rank in (proof.STREET, proof.ZIP5, proof.EMPLOYER):
            eligible = [(a, b) for (a, b), strength in ranks.items() if strength == rank and self.may_join(a, b, rank)]
            for pair, conflict in self._find_batch_conflicts(eligible).items():
                if conflict:
                    blocked[pair] = conflict
                else:
                    self.groups.join(*pair)

        return self._list_left_apart(ranks, blocked)

    def may_join(self, a: str, b: str, rank: int | None) -> bool:
        """Say whether two profiles' groups may join."""
        root_a, root_b = self.groups.find(a), self.groups.find(b)
        if root_a == root_b:
            return False
        suffixes_a, suffixes_b = self._get_suffixes(root_a), self._get_suffixes(root_b)
        if len(suffixes_a | suffixes_b) > 1:
            return False
        if suffixes_a != suffixes_b and rank != proof.STREET:
            return False
        return not self._is_kept_apart(root_a, root_b)

    def _get_suffixes(self, root: str) -> set[str]:
        """Return the generation suffixes of a group."""
        return {self.profiles[pid].filed.suffix for pid in self.groups.members[root]} - {""}

    def _is_kept_apart(self, root_a: str, root_b: str) -> bool:
        """Check reviewed separations across both groups."""
        members = self.groups.members
        places_a = {place for pid in members[root_a] for place in self.profiles[pid].places}
        places_b = {place for pid in members[root_b] for place in self.profiles[pid].places}
        return keys.are_places_kept_apart(places_a, places_b, self.rules)

    def _find_batch_conflicts(self, pairs: list) -> dict[tuple[str, str], str]:
        """Explain conflicts before committing any joins of equal strength."""
        trial = common.UnionFind()
        find = self.groups.find
        for a, b in pairs:
            trial.join(find(a), find(b))
        reasons = {}
        for roots in trial.members.values():
            reasons.update(dict.fromkeys(roots, self._find_conflict(roots)))
        return {(a, b): reasons[find(a)] for a, b in pairs}

    def _find_conflict(self, roots: set[str]) -> str:
        """Check every profile connected by this batch of joins."""
        profiles = [self.profiles[pid] for root in roots for pid in self.groups.members[root]]
        if len({p.filed.suffix for p in profiles if p.filed.suffix}) > 1:
            return "conflicting generation suffixes"
        if any(self._is_kept_apart(a, b) for a, b in combinations(roots, 2)):
            return "reviewed separation"
        if any(has_middle_name_conflict(a, b) for a, b in combinations(profiles, 2)):
            return "indirect middle-name conflict"
        return ""

    def _list_left_apart(self, ranks: dict, blocked: dict) -> list[tuple[str, str, str, str]]:
        """Explain unresolved candidates that remain eligible for review."""
        left_apart = []
        for (a, b), rank in ranks.items():
            if not self.may_join(a, b, rank):
                continue
            left, right = self.profiles[a], self.profiles[b]
            pair = left.first_sub_id, right.first_sub_id
            if rank is not None:
                left_apart.append((*pair, "proof_not_joined", blocked.get((a, b), "")))
            elif evidence := proof.name_refused_proof(left.proof, right.proof):
                left_apart.append((*pair, "proof_refused", evidence))
            elif left.proof.states & right.proof.states:
                left_apart.append((*pair, "no_shared_proof", ""))
        return left_apart

    def apply_reviewed_merges(self, profile_of: dict[str, str]) -> None:
        """Join reviewed pairs whose filings both entered matching."""
        matched = [(profile_of[a], profile_of[b]) for a, b in self.rules.merges if a in profile_of and b in profile_of]
        for a, b in matched:
            self.groups.join(a, b)
        unmatched = len(self.rules.merges) - len(matched)
        if unmatched:
            logger.warning("%s donor merge rules name a filing that is not matched", unmatched)
