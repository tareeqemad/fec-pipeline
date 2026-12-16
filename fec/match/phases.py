"""Give every person one donor key, joining on proof."""

import re
from collections import defaultdict
from itertools import combinations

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


class UnionFind:
    """Track connected items and the items of each group."""

    def __init__(self) -> None:
        """Start with no items."""
        self.parent = {}
        self.rank = {}
        self.members = {}

    def find(self, item: str) -> str:
        """Return the root of an item's group."""
        if item not in self.parent:
            self.parent[item] = item
            self.rank[item] = 0
            self.members[item] = {item}
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def join(self, item_a: str, item_b: str) -> bool:
        """Join two items' groups; False if already one."""
        root_a, root_b = self.find(item_a), self.find(item_b)
        if root_a == root_b:
            return False
        if self.rank[root_a] < self.rank[root_b]:
            root_a, root_b = root_b, root_a
        self.parent[root_b] = root_a
        self.members[root_a] |= self.members.pop(root_b)
        if self.rank[root_a] == self.rank[root_b]:
            self.rank[root_a] += 1
        return True


def identify_donors(
    df: pd.DataFrame, identity_rules: keys.IdentityRules, earlier_keys: dict
) -> tuple[pd.DataFrame, list]:
    """Give each person one key; return the unproven pairs."""
    df = df.reset_index(drop=True)
    df["identity_status"] = "confirmed"
    hold_group = keys.find_held_groups(df, identity_rules)
    matched = df["entity_type"].eq("INDIVIDUAL") & hold_group.eq("")
    match, unproven = match_donors(df[matched], identity_rules)
    keys.apply_donor_key(df, match["donor_key"])
    lost = keys.keep_earlier_keys(df, earlier_keys, skip=hold_group.ne(""))
    if lost:
        logger.warning("%s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5]))
    df["_matched_key"] = df["donor_key"].where(matched)
    keys.hold_unproven_filings(df, hold_group, identity_rules.held_filings)
    keys.validate_donors(df, identity_rules)
    return df, unproven


def match_donors(individuals: pd.DataFrame, identity_rules: keys.IdentityRules) -> tuple[pd.DataFrame, list]:
    """Return each filing's key and the unproven pairs of filings."""
    profiles, profile_ids = proof.build_profiles(individuals)
    matcher = _Matcher(profiles, identity_rules)
    candidates = sorted(find_candidate_pairs(profiles))
    matcher.join_on_proof(candidates)
    left_apart = matcher.find_pairs_to_read(candidates)
    profile_of_filing = dict(zip(individuals["sub_id"], profile_ids, strict=True))
    unmatched = 0
    for sub_id_a, sub_id_b in identity_rules.merges:
        if sub_id_a in profile_of_filing and sub_id_b in profile_of_filing:
            matcher.groups.join(profile_of_filing[sub_id_a], profile_of_filing[sub_id_b])
        else:
            unmatched += 1
    if unmatched:
        logger.warning("%s donor merge rules name a filing that is not matched", unmatched)

    key_of_profile = {profile_id: keys.build_group_key(matcher.groups.find(profile_id)) for profile_id in profiles}
    first_filing = ~profile_ids.duplicated()
    first_sub_id = dict(zip(profile_ids[first_filing], individuals["sub_id"][first_filing], strict=True))
    unproven = [(first_sub_id[id_a], first_sub_id[id_b]) for id_a, id_b in left_apart]
    return pd.DataFrame({"donor_key": profile_ids.map(key_of_profile)}), unproven


def find_candidate_pairs(profiles: dict[str, proof.Profile]) -> set[tuple[str, str]]:
    """Return every pair of profiles the name phases find."""
    ids_of_name = defaultdict(list)
    for profile_id, profile in profiles.items():
        ids_of_name[profile.name_key].append(profile_id)
    name_pairs = [(name, name, None) for name in ids_of_name]
    name_pairs += _find_variant_name_pairs(ids_of_name)
    name_pairs += _find_compound_surname_pairs(ids_of_name)
    pairs = set()
    for name_a, name_b, profiles_match in name_pairs:
        for id_a in ids_of_name[name_a]:
            for id_b in ids_of_name[name_b]:
                if id_a != id_b and (
                    profiles_match is None or profiles_match(profiles[id_a].proof, profiles[id_b].proof)
                ):
                    pairs.add(tuple(sorted((id_a, id_b))))
    return pairs | _find_name_format_pairs(profiles)


def _find_variant_name_pairs(names: dict) -> list[tuple]:
    """Pair names whose first names or surnames may be one."""
    by_last, by_first = defaultdict(set), defaultdict(set)
    for name in names:
        if "|" in name:
            last, first = name.split("|", 1)
            by_last[last].add(name)
            if first and last:
                by_first[first].add(name)
    pairs = []
    for same_last in by_last.values():
        pairs += [(a, b, None) for a, b in combinations(sorted(same_last), 2) if proof.may_first_names_match(a, b)]
    for same_first in by_first.values():
        for name_a, name_b in combinations(sorted(same_first), 2):
            if proof.is_surname_variant(name_a.split("|", 1)[0], name_b.split("|", 1)[0]):
                pairs.append((name_a, name_b, _share_street_or_zip_and_employer))
    return pairs


def _share_street_or_zip_and_employer(proof_a: proof.Proof, proof_b: proof.Proof) -> bool:
    """Say if they share a street, or ZIP and employer."""
    return proof.share_street(proof_a, proof_b) or bool(
        proof_a.zip5s & proof_b.zip5s and proof_a.employers & proof_b.employers
    )


def _find_compound_surname_pairs(names: dict) -> list[tuple]:
    """Pair a compound surname with the shorter one it holds."""
    tokens_of, first_tokens_of, names_with_token = {}, {}, defaultdict(set)
    for name in names:
        if "|" not in name:
            continue
        last, _, first = name.partition("|")
        tokens = _get_long_tokens(f"{last.replace('-', ' ')} {first}")
        if len(tokens) >= 2:
            tokens_of[name], first_tokens_of[name] = tokens, _get_long_tokens(first)
            for token in tokens:
                names_with_token[token].add(name)
    pairs = []
    for short_name, short_tokens in tokens_of.items():
        for long_name in set.intersection(*(names_with_token[token] for token in short_tokens)):
            extra = tokens_of[long_name] - short_tokens
            if (
                short_tokens < tokens_of[long_name]
                and len(extra) <= MOST_EXTRA_SURNAME_WORDS
                and not extra <= proof.GENERATION_SUFFIXES
                and first_tokens_of[short_name] & tokens_of[long_name]
            ):
                pairs.append((short_name, long_name, proof.share_street))
    return pairs


def _get_long_tokens(text: str) -> frozenset:
    """Return the words of two letters or more."""
    return frozenset(token for token in _TOKEN_SPLIT_RE.split(text) if len(token) >= SHORTEST_NAME_WORD)


def _find_name_format_pairs(profiles: dict[str, proof.Profile]) -> set[tuple[str, str]]:
    """Pair other formats of one name sharing a place."""
    buckets = defaultdict(set)
    for profile_id, profile in profiles.items():
        last, _, first = profile.name_key.partition("|")
        for words in (proof.get_filed_name_words(profile.name), _get_long_tokens(f"{last} {first}")):
            if len(words) >= 2:
                buckets[words].add(profile_id)
    pairs = set()
    for profile_ids in buckets.values():
        for id_a, id_b in combinations(sorted(profile_ids), 2):
            profile_a, profile_b = profiles[id_a], profiles[id_b]
            shared_place = (
                proof.share_street(profile_a.proof, profile_b.proof) or profile_a.proof.zip5s & profile_b.proof.zip5s
            )
            if profile_a.name_key != profile_b.name_key and shared_place:
                pairs.add((id_a, id_b))
    return pairs


def has_middle_name_conflict(profile_a: proof.Profile, profile_b: proof.Profile) -> bool:
    """Say whether two profiles file two different middle names."""
    middle_a, middle_b = profile_a.middle, profile_b.middle
    if (
        proof.get_filed_name_words(profile_a.name) == proof.get_filed_name_words(profile_b.name)
        or not middle_a
        or not middle_b
    ):
        return False
    if middle_a[0] == middle_b[0] and (len(middle_a) == 1 or len(middle_b) == 1):
        return False
    if len(middle_a) == 1 and len(middle_b) == 1:
        return middle_a != middle_b
    return Levenshtein.distance(middle_a, middle_b) > 1


class _Matcher:
    """The profiles, their groups and the reviewed separations."""

    def __init__(self, profiles: dict[str, proof.Profile], identity_rules: keys.IdentityRules) -> None:
        """Start with each profile a group of its own."""
        self.profiles = profiles
        self.rules = identity_rules
        self.groups = UnionFind()

    def _get_suffixes(self, root: str) -> set[str]:
        """Return the generation suffixes of a group."""
        return {self.profiles[profile_id].suffix for profile_id in self.groups.members[root]} - {""}

    def _is_kept_apart(self, root_a: str, root_b: str) -> bool:
        """Say whether a separation names a profile of each group."""
        places_a = {place for profile_id in self.groups.members[root_a] for place in self.profiles[profile_id].places}
        places_b = {place for profile_id in self.groups.members[root_b] for place in self.profiles[profile_id].places}
        return keys.are_places_kept_apart(places_a, places_b, self.rules)

    def may_join(self, profile_id_a: str, profile_id_b: str) -> bool:
        """Say whether two profiles' groups may join."""
        root_a, root_b = self.groups.find(profile_id_a), self.groups.find(profile_id_b)
        suffixes_a, suffixes_b = self._get_suffixes(root_a), self._get_suffixes(root_b)
        if len(suffixes_a | suffixes_b) > 1:
            return False
        one_side_only = bool(suffixes_a) != bool(suffixes_b)
        if one_side_only and not proof.share_street(
            self.profiles[profile_id_a].proof, self.profiles[profile_id_b].proof
        ):
            return False
        return not self._is_kept_apart(root_a, root_b)

    def join_on_proof(self, candidates: list) -> None:
        """Join the candidate pairs that share proof, strongest first."""
        by_strength = [[], [], []]
        for id_a, id_b in candidates:
            profile_a, profile_b = self.profiles[id_a], self.profiles[id_b]
            strength = proof.rank_proof(profile_a.proof, profile_b.proof)
            if strength is not None and not has_middle_name_conflict(profile_a, profile_b):
                by_strength[strength].append((id_a, id_b))
        find = self.groups.find
        for same_strength in by_strength:
            pairs = [pair for pair in same_strength if find(pair[0]) != find(pair[1]) and self.may_join(*pair)]
            for id_a, id_b in self._drop_conflicting_pairs(pairs):
                self.groups.join(id_a, id_b)

    def _drop_conflicting_pairs(self, pairs: list) -> list:
        """Return the pairs whose joins break no guard together."""
        find = self.groups.find
        trial = UnionFind()
        for id_a, id_b in pairs:
            trial.join(find(id_a), find(id_b))
        refused = set()
        for trial_root, roots in trial.members.items():
            suffixes = set().union(*(self._get_suffixes(root) for root in roots))
            if len(suffixes) > 1 or any(self._is_kept_apart(*two) for two in combinations(roots, 2)):
                refused.add(trial_root)
        return [pair for pair in pairs if trial.find(find(pair[0])) not in refused]

    def find_pairs_to_read(self, candidates: list) -> list[tuple[str, str]]:
        """Return the candidate pairs left apart for a person."""
        pairs = []
        for id_a, id_b in candidates:
            profile_a, profile_b = self.profiles[id_a], self.profiles[id_b]
            if self.groups.find(id_a) == self.groups.find(id_b) or has_middle_name_conflict(profile_a, profile_b):
                continue
            one_state = {place[2] for place in profile_a.places} & {place[2] for place in profile_b.places} - {""}
            shared = proof.share_proof(profile_a.proof, profile_b.proof) or proof.name_refused_proof(
                profile_a.proof, profile_b.proof
            )
            if (one_state or shared) and self.may_join(id_a, id_b):
                pairs.append((id_a, id_b))
        return pairs
