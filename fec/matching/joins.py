"""Give every person one donor key, joining on proof."""

import logging
from collections import defaultdict
from itertools import combinations, product

import pandas as pd

from fec.matching import filed_names, keys, proof

logger = logging.getLogger(__name__)


# Give each person one key; return the left_apart pairs.
def identify_donors(
    df: pd.DataFrame, identity_rules: keys.IdentityRules, earlier_keys: dict
) -> tuple[pd.DataFrame, list]:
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
    df["identity_status"] = keys.name_status(held)
    keys.check_donors(df, identity_rules)
    return df, left_apart


# Return each filing's key and the left_apart pairs of filings.
def match_donors(individuals: pd.DataFrame, identity_rules: keys.IdentityRules) -> tuple[pd.Series, list]:
    profiles, profile_ids = proof.build_profiles(individuals)
    matcher = _Matcher(profiles, identity_rules)
    candidates = sorted(find_candidate_pairs(profiles))
    left_apart = matcher.join_on_proof(candidates)
    matcher.apply_reviewed_merges(dict(zip(individuals["sub_id"], profile_ids, strict=True)))

    key_of_profile = {pid: keys.build_group_key(matcher.groups.find(pid)) for pid in profiles}
    return profile_ids.map(key_of_profile), left_apart


# Return every pair of profiles the name phases find.
def find_candidate_pairs(profiles: dict[str, proof.Profile]) -> set[tuple[str, str]]:
    ids_of_name = defaultdict(list)
    for profile_id, profile in profiles.items():
        ids_of_name[profile.filed.key].append(profile_id)
    pairs = set()
    by_last = defaultdict(list)
    for name, ids in ids_of_name.items():
        pairs.update(combinations(ids, 2))
        last, _, first = name.partition("|")
        if first:
            by_last[last].append((first, ids))

    for names in by_last.values():
        for (first_a, left), (first_b, right) in combinations(names, 2):
            if filed_names.share_a_full_name(first_a, first_b):
                pairs.update(product(left, right))
    pairs.update(_find_compound_surname_pairs(ids_of_name, profiles))
    return {tuple(sorted(pair)) for pair in pairs}


# Pair a compound surname with the shorter one it holds.
def _find_compound_surname_pairs(ids_of_name: dict, profiles: dict) -> set[tuple[str, str]]:
    surnames_of_first = defaultdict(list)
    for name in ids_of_name:
        last, _, first = name.partition("|")
        surname_words = frozenset(last.replace("-", " ").split())
        if first and surname_words:
            surnames_of_first[first].append((surname_words, name))
    pairs = set()
    for surnames in surnames_of_first.values():
        for (words_a, name_a), (words_b, name_b) in combinations(surnames, 2):
            if words_a <= words_b or words_b <= words_a:
                variants = product(ids_of_name[name_a], ids_of_name[name_b])
                pairs.update((a, b) for a, b in variants if proof.share_street(profiles[a].proof, profiles[b].proof))
    return pairs


# Say whether two profiles file two different middle names.
def has_middle_name_conflict(profile_a: proof.Profile, profile_b: proof.Profile) -> bool:
    middle_a, middle_b = profile_a.filed.middle, profile_b.filed.middle
    if profile_a.filed.words == profile_b.filed.words or not middle_a or not middle_b:
        return False
    if middle_a[0] == middle_b[0] and min(len(middle_a), len(middle_b)) == 1:
        return False
    return middle_a != middle_b


# The profiles, their groups and the reviewed separations.
class _Matcher:
    # Start with each profile a group of its own.
    def __init__(self, profiles: dict[str, proof.Profile], identity_rules: keys.IdentityRules) -> None:
        self.profiles = profiles
        self.rules = identity_rules
        self.groups = UnionFind()

    # Join pairs on proof, strongest first; return those left apart.
    def join_on_proof(self, candidates: list) -> list[tuple[str, str, str, str]]:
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

    # Say whether two profiles' groups may join.
    def may_join(self, a: str, b: str, rank: int | None) -> bool:
        root_a, root_b = self.groups.find(a), self.groups.find(b)
        if root_a == root_b:
            return False
        suffixes_a, suffixes_b = self._get_suffixes(root_a), self._get_suffixes(root_b)
        if len(suffixes_a | suffixes_b) > 1:
            return False
        if suffixes_a != suffixes_b and rank != proof.STREET:
            return False
        return not self._is_kept_apart(root_a, root_b)

    # Return the generation suffixes of a group.
    def _get_suffixes(self, root: str) -> set[str]:
        return {self.profiles[pid].filed.suffix for pid in self.groups.members[root]} - {""}

    # Check reviewed separations across both groups.
    def _is_kept_apart(self, root_a: str, root_b: str) -> bool:
        members = self.groups.members
        places_a = {place for pid in members[root_a] for place in self.profiles[pid].places}
        places_b = {place for pid in members[root_b] for place in self.profiles[pid].places}
        return keys.are_places_kept_apart(places_a, places_b, self.rules)

    # Explain conflicts before committing any joins of equal strength.
    def _find_batch_conflicts(self, pairs: list) -> dict[tuple[str, str], str]:
        trial = UnionFind()
        find = self.groups.find
        for a, b in pairs:
            trial.join(find(a), find(b))
        reasons = {}
        for roots in trial.members.values():
            reasons.update(dict.fromkeys(roots, self._find_conflict(roots)))
        return {(a, b): reasons[find(a)] for a, b in pairs}

    # Check every profile connected by this batch of joins.
    def _find_conflict(self, roots: set[str]) -> str:
        profiles = [self.profiles[pid] for root in roots for pid in self.groups.members[root]]
        if len({p.filed.suffix for p in profiles if p.filed.suffix}) > 1:
            return "conflicting generation suffixes"
        if any(self._is_kept_apart(a, b) for a, b in combinations(roots, 2)):
            return "reviewed separation"
        if any(has_middle_name_conflict(a, b) for a, b in combinations(profiles, 2)):
            return "indirect middle-name conflict"
        return ""

    # Explain unresolved candidates that remain eligible for review.
    def _list_left_apart(self, ranks: dict, blocked: dict) -> list[tuple[str, str, str, str]]:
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

    # Join reviewed pairs whose filings both entered matching.
    def apply_reviewed_merges(self, profile_of: dict[str, str]) -> None:
        matched = [(profile_of[a], profile_of[b]) for a, b in self.rules.merges if a in profile_of and b in profile_of]
        for a, b in matched:
            self.groups.join(a, b)
        unmatched = len(self.rules.merges) - len(matched)
        if unmatched:
            logger.warning("%s donor merge rules name a filing that is not matched", unmatched)


# Track connected items and the items of each group.
class UnionFind:
    # Start with no items.
    def __init__(self) -> None:
        self.parent = {}
        self.rank = {}
        self.members = {}

    # Return the root of an item's group.
    def find(self, item: str) -> str:
        if item not in self.parent:
            self.parent[item] = item
            self.rank[item] = 0
            self.members[item] = {item}
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    # Join two items' groups.
    def join(self, item_a: str, item_b: str) -> None:
        root_a, root_b = self.find(item_a), self.find(item_b)
        if root_a == root_b:
            return
        if self.rank[root_a] < self.rank[root_b]:
            root_a, root_b = root_b, root_a
        self.parent[root_b] = root_a
        self.members[root_a] |= self.members.pop(root_b)
        if self.rank[root_a] == self.rank[root_b]:
            self.rank[root_a] += 1
