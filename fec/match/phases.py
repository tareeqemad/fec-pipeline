"""Give every person one donor key, joining on proof."""

import re
from collections import defaultdict
from itertools import combinations

import pandas as pd
from rapidfuzz.distance import Levenshtein

from fec.common import get_logger
from fec.match.keys import (
    IdentityRules,
    apply_donor_key,
    group_key,
    held_groups,
    hold_unproven_filings,
    keep_earlier_keys,
    places_kept_apart,
    validate_donors,
)
from fec.match.proof import (
    GENERATION_SUFFIXES,
    Profile,
    build_profiles,
    filed_name_words,
    first_names_may_match,
    is_surname_variant,
    proof_strength,
    refused_proof,
    share_proof,
    share_street,
)

logger = get_logger(__name__)
_TOKEN_SPLIT_RE = re.compile(r"[\s,]+")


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

    def union(self, item_a: str, item_b: str) -> bool:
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


def match_donors(individuals: pd.DataFrame, identity_rules: IdentityRules) -> pd.DataFrame:
    """Match profiles on proof, then join the reviewed merges."""
    profiles, profile_ids = build_profiles(individuals)
    matcher = _Matcher(profiles, identity_rules)
    candidates = sorted(candidate_pairs(profiles))
    matcher.join_on_proof(candidates)
    left_apart = matcher.pairs_to_read(candidates)
    profile_of_filing = dict(zip(individuals["sub_id"].astype(str), profile_ids, strict=True))
    unmatched = 0
    for sub_id_a, sub_id_b in identity_rules.merges:
        if sub_id_a in profile_of_filing and sub_id_b in profile_of_filing:
            matcher.groups.union(profile_of_filing[sub_id_a], profile_of_filing[sub_id_b])
        else:
            unmatched += 1
    if unmatched:
        logger.warning("WARNING: %s donor merge rules name a filing that is not matched", unmatched)

    keys = {profile_id: group_key(matcher.groups.find(profile_id)) for profile_id in profiles}
    matched = pd.DataFrame({"donor_key": profile_ids.map(keys), "_profile_id": profile_ids})
    first_filing = ~profile_ids.duplicated()
    first_sub_id = dict(
        zip(profile_ids[first_filing], individuals.loc[first_filing, "sub_id"].astype(str), strict=True)
    )
    others = defaultdict(list)
    for profile_id_a, profile_id_b in left_apart:
        others[profile_id_a].append(first_sub_id[profile_id_b])
    matched["_unproven_with"] = [" ".join(others[profile_id]) for profile_id in profile_ids.where(first_filing, "")]
    return matched


def candidate_pairs(profiles: dict[str, Profile]) -> set[tuple[str, str]]:
    """Return every pair of profiles the name phases find."""
    ids_of_name = defaultdict(list)
    for profile_id, profile in profiles.items():
        ids_of_name[profile.norm_name].append(profile_id)
    name_pairs = [(name, name, None) for name in ids_of_name]
    name_pairs += _variant_name_pairs(ids_of_name)
    name_pairs += _compound_surname_pairs(ids_of_name)
    pairs = set()
    for name_a, name_b, profiles_match in name_pairs:
        for id_a in ids_of_name[name_a]:
            for id_b in ids_of_name[name_b]:
                if id_a != id_b and (profiles_match is None or profiles_match(profiles[id_a], profiles[id_b])):
                    pairs.add(tuple(sorted((id_a, id_b))))
    return pairs | _name_format_pairs(profiles)


def _share_street(profile_a: Profile, profile_b: Profile) -> bool:
    """Say whether two profiles share a street."""
    return share_street(profile_a.proof, profile_b.proof)


def _share_street_or_zip_and_employer(profile_a: Profile, profile_b: Profile) -> bool:
    """Say whether profiles share a street, or ZIP and employer."""
    proof_a, proof_b = profile_a.proof, profile_b.proof
    return share_street(proof_a, proof_b) or bool(
        proof_a.zip5s & proof_b.zip5s and proof_a.employers & proof_b.employers
    )


def _variant_name_pairs(names: dict) -> list[tuple]:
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
        pairs += [(a, b, None) for a, b in combinations(sorted(same_last), 2) if first_names_may_match(a, b)]
    for same_first in by_first.values():
        for name_a, name_b in combinations(sorted(same_first), 2):
            if is_surname_variant(name_a.split("|", 1)[0], name_b.split("|", 1)[0]):
                pairs.append((name_a, name_b, _share_street_or_zip_and_employer))
    return pairs


def _long_tokens(text: str) -> frozenset:
    """Return the words of two letters or more."""
    return frozenset(token for token in _TOKEN_SPLIT_RE.split(text) if len(token) >= 2)


def _compound_surname_pairs(names: dict) -> list[tuple]:
    """Pair a compound surname with the shorter one it holds."""
    tokens_of, first_tokens_of, names_with_token = {}, {}, defaultdict(set)
    for name in names:
        if "|" not in name:
            continue
        last, _, first = name.partition("|")
        tokens = _long_tokens(f"{last.replace('-', ' ')} {first}")
        if len(tokens) >= 2:
            tokens_of[name], first_tokens_of[name] = tokens, _long_tokens(first)
            for token in tokens:
                names_with_token[token].add(name)
    pairs = []
    for short_name, short_tokens in tokens_of.items():
        for long_name in set.intersection(*(names_with_token[token] for token in short_tokens)):
            extra = tokens_of[long_name] - short_tokens
            if (
                short_tokens < tokens_of[long_name]
                and len(extra) <= 2
                and not extra <= GENERATION_SUFFIXES
                and first_tokens_of[short_name] & tokens_of[long_name]
            ):
                pairs.append((short_name, long_name, _share_street))
    return pairs


def _name_format_pairs(profiles: dict[str, Profile]) -> set[tuple[str, str]]:
    """Pair other formats of one name sharing a place."""
    buckets = defaultdict(set)
    for profile_id, profile in profiles.items():
        last, _, first = profile.norm_name.partition("|")
        for words in (filed_name_words(profile.name), _long_tokens(f"{last} {first}")):
            if len(words) >= 2:
                buckets[words].add(profile_id)
    pairs = set()
    for profile_ids in buckets.values():
        for id_a, id_b in combinations(sorted(profile_ids), 2):
            profile_a, profile_b = profiles[id_a], profiles[id_b]
            shared_place = (
                share_street(profile_a.proof, profile_b.proof) or profile_a.proof.zip5s & profile_b.proof.zip5s
            )
            if profile_a.norm_name != profile_b.norm_name and shared_place:
                pairs.add((id_a, id_b))
    return pairs


def middle_names_conflict(profile_a: Profile, profile_b: Profile) -> bool:
    """Say whether two profiles file two different middle names."""
    middle_a, middle_b = profile_a.middle, profile_b.middle
    if filed_name_words(profile_a.name) == filed_name_words(profile_b.name) or not middle_a or not middle_b:
        return False
    if middle_a[0] == middle_b[0] and (len(middle_a) == 1 or len(middle_b) == 1):
        return False
    if len(middle_a) == 1 and len(middle_b) == 1:
        return middle_a != middle_b
    return Levenshtein.distance(middle_a, middle_b) > 1


class _Matcher:
    """The profiles, their groups and the reviewed separations."""

    def __init__(self, profiles: dict[str, Profile], identity_rules: IdentityRules) -> None:
        """Start with each profile a group of its own."""
        self.profiles = profiles
        self.rules = identity_rules
        self.groups = UnionFind()

    def _suffixes(self, root: str) -> set[str]:
        """Return the generation suffixes of a group."""
        return {self.profiles[profile_id].suffix for profile_id in self.groups.members[root]} - {""}

    def _kept_apart(self, root_a: str, root_b: str) -> bool:
        """Say whether a separation names a profile of each group."""
        places_a = {place for profile_id in self.groups.members[root_a] for place in self.profiles[profile_id].places}
        places_b = {place for profile_id in self.groups.members[root_b] for place in self.profiles[profile_id].places}
        return places_kept_apart(places_a, places_b, self.rules)

    def may_join(self, profile_id_a: str, profile_id_b: str) -> bool:
        """Say whether two profiles' groups may join."""
        root_a, root_b = self.groups.find(profile_id_a), self.groups.find(profile_id_b)
        suffixes_a, suffixes_b = self._suffixes(root_a), self._suffixes(root_b)
        if len(suffixes_a | suffixes_b) > 1:
            return False
        one_side_only = bool(suffixes_a) != bool(suffixes_b)
        if one_side_only and not _share_street(self.profiles[profile_id_a], self.profiles[profile_id_b]):
            return False
        return not self._kept_apart(root_a, root_b)

    def join_on_proof(self, candidates: list) -> None:
        """Join the candidate pairs that share proof, strongest first."""
        by_strength = [[], [], []]
        for id_a, id_b in candidates:
            profile_a, profile_b = self.profiles[id_a], self.profiles[id_b]
            strength = proof_strength(profile_a.proof, profile_b.proof)
            if strength is not None and not middle_names_conflict(profile_a, profile_b):
                by_strength[strength].append((id_a, id_b))
        find = self.groups.find
        for same_strength in by_strength:
            pairs = [pair for pair in same_strength if find(pair[0]) != find(pair[1]) and self.may_join(*pair)]
            for id_a, id_b in self._without_conflict(pairs):
                self.groups.union(id_a, id_b)

    def _without_conflict(self, pairs: list) -> list:
        """Return the pairs whose joins break no guard together."""
        find = self.groups.find
        trial = UnionFind()
        for id_a, id_b in pairs:
            trial.union(find(id_a), find(id_b))
        refused = set()
        for trial_root, roots in trial.members.items():
            suffixes = set().union(*(self._suffixes(root) for root in roots))
            if len(suffixes) > 1 or any(self._kept_apart(*two) for two in combinations(roots, 2)):
                refused.add(trial_root)
        return [pair for pair in pairs if trial.find(find(pair[0])) not in refused]

    def pairs_to_read(self, candidates: list) -> list[tuple[str, str]]:
        """Return the candidate pairs left apart for a person."""
        pairs = []
        for id_a, id_b in candidates:
            profile_a, profile_b = self.profiles[id_a], self.profiles[id_b]
            if self.groups.find(id_a) == self.groups.find(id_b) or middle_names_conflict(profile_a, profile_b):
                continue
            one_state = {place[2] for place in profile_a.places} & {place[2] for place in profile_b.places} - {""}
            shared = share_proof(profile_a.proof, profile_b.proof) or refused_proof(profile_a.proof, profile_b.proof)
            if (one_state or shared) and self.may_join(id_a, id_b):
                pairs.append((id_a, id_b))
        return pairs


def identify_donors(
    df_clean: pd.DataFrame, identity_rules: IdentityRules, earlier_keys: dict | None = None
) -> pd.DataFrame:
    """Assign one donor_key to each identity; earlier_keys keeps keys stable."""
    df_clean = df_clean.reset_index(drop=True)
    df_clean["identity_status"] = "confirmed"
    hold_group = held_groups(df_clean, identity_rules)
    matched = df_clean["entity_type"].eq("INDIVIDUAL") & hold_group.eq("")
    match = match_donors(df_clean[matched], identity_rules)
    apply_donor_key(df_clean, match["donor_key"])
    df_clean = df_clean.join(match.drop(columns="donor_key"))
    if earlier_keys:
        lost = keep_earlier_keys(df_clean, earlier_keys, skip=hold_group.ne(""))
        if lost:
            logger.warning(
                "WARNING: %s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5])
            )
    df_clean["_matched_key"] = df_clean["donor_key"].where(matched)
    hold_unproven_filings(df_clean, hold_group, identity_rules.held_filings)
    validate_donors(df_clean, identity_rules)
    return df_clean
