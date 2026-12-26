"""Give every person one donor key, joining on proof."""

import copy
import logging
from collections import defaultdict
from collections.abc import Iterable
from itertools import combinations, product

import pandas as pd

from fec.matching import filed_names, keys, proof

logger = logging.getLogger(__name__)


# Track connected items and the items of each group.
class _UnionFind:
    # Start with no items.
    def __init__(self) -> None:
        self.parent = {}
        self.members = {}

    # Return the root of an item's group.
    def find(self, item: str) -> str:
        if item not in self.parent:
            self.parent[item] = item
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
        if len(self.members[root_a]) < len(self.members[root_b]):
            root_a, root_b = root_b, root_a
        self.parent[root_b] = root_a
        self.members[root_a] |= self.members.pop(root_b)


# Give each person one key; return the left_apart pairs.
def identify_donors(
    df: pd.DataFrame, identity_rules: keys.IdentityRules, earlier_keys: dict[str, str]
) -> tuple[pd.DataFrame, list[tuple[str, str, str, str]]]:
    df = df.reset_index(drop=True)
    hold_group = keys.find_held_groups(df, identity_rules)
    individual = df["entity_type"].eq("INDIVIDUAL")
    standalone = df["sub_id"].map(identity_rules.standalone).dropna()
    isolated = df.index.isin(standalone.index)
    if (isolated & ~individual).any():
        raise ValueError("Only individual filings can be standalone")
    held = hold_group.ne("") & ~isolated
    people = df[individual & ~held & ~isolated]
    match, left_apart = _match_donors(people, identity_rules)
    person_keys, lost = keys.keep_earlier_keys(match, people["sub_id"], earlier_keys)
    if lost:
        logger.warning("%s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5]))
    committee = df["entity_type"].eq("COMMITTEE/PAC")
    if (committee & held).any():
        raise ValueError("Resolve committee holds through the committee registry")
    committee_keys = keys.build_committee_keys(df.loc[committee])
    held |= committee & df["contributor_committee_id"].eq("")
    organization = ~individual & ~held & ~committee
    organization_keys = keys.build_organization_keys(df.loc[organization, "contributor_name"])
    held_keys = hold_group[held & ~committee].map(keys.build_hold_key)
    df["donor_key"] = pd.concat([person_keys, organization_keys, committee_keys, held_keys, standalone])
    df["identity_status"] = held.map({True: "held", False: "confirmed"})
    keys.check_donors(df, identity_rules)
    return df, left_apart


# Return each filing's key and the left_apart pairs of filings.
def _match_donors(
    individuals: pd.DataFrame, identity_rules: keys.IdentityRules
) -> tuple[pd.Series, list[tuple[str, str, str, str]]]:
    profiles, profile_ids = proof.build_profiles(individuals)
    groups = _UnionFind()
    left_apart = _join_on_proof(profiles, sorted(find_candidate_pairs(profiles)), groups, identity_rules)
    _apply_reviewed_merges(groups, dict(zip(individuals["sub_id"], profile_ids, strict=True)), identity_rules)

    key_of_profile = {pid: keys.build_group_key(groups.find(pid)) for pid in profiles}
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
def _find_compound_surname_pairs(
    ids_of_name: dict[str, list[str]], profiles: dict[str, proof.Profile]
) -> set[tuple[str, str]]:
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
def _has_middle_name_conflict(profile_a: proof.Profile, profile_b: proof.Profile) -> bool:
    middle_a, middle_b = profile_a.filed.middle, profile_b.filed.middle
    if not middle_a or not middle_b:
        return False
    if len(middle_a) == 1 or len(middle_b) == 1:
        return middle_a[0] != middle_b[0]
    return middle_a != middle_b


# Join pairs on proof, strongest first; return those left apart.
def _join_on_proof(
    profiles: dict[str, proof.Profile],
    candidates: list[tuple[str, str]],
    groups: _UnionFind,
    identity_rules: keys.IdentityRules,
) -> list[tuple[str, str, str, str]]:
    ranks = {
        (a, b): proof.rank_proof(profiles[a].proof, profiles[b].proof)
        for a, b in candidates
        if not _has_middle_name_conflict(profiles[a], profiles[b])
    }
    blocked = {}
    for rank in (proof.STREET, proof.ZIP5, proof.EMPLOYER):
        ranked = [pair for pair, strength in ranks.items() if strength == rank]
        wanted = [(a, b) for a, b in ranked if _may_join(profiles, groups, a, b, rank, identity_rules)]
        trial = copy.deepcopy(groups)
        for a, b in wanted:
            trial.join(a, b)
        conflicts = {
            root: _find_conflict([profiles[pid] for pid in trial.members[root]], identity_rules)
            for root in {trial.find(a) for a, _ in wanted}
        }
        for a, b in wanted:
            if conflict := conflicts[trial.find(a)]:
                blocked[a, b] = conflict
            else:
                groups.join(a, b)
    still_apart = {
        (a, b): rank for (a, b), rank in ranks.items() if _may_join(profiles, groups, a, b, rank, identity_rules)
    }
    return _list_left_apart(profiles, still_apart, blocked)


# Say whether two profiles' groups may join.
def _may_join(
    profiles: dict[str, proof.Profile],
    groups: _UnionFind,
    a: str,
    b: str,
    rank: int | None,
    identity_rules: keys.IdentityRules,
) -> bool:
    root_a, root_b = groups.find(a), groups.find(b)
    if root_a == root_b:
        return False
    left = [profiles[pid] for pid in groups.members[root_a]]
    right = [profiles[pid] for pid in groups.members[root_b]]
    suffixes_a, suffixes_b = _get_suffixes(left), _get_suffixes(right)
    if len(suffixes_a | suffixes_b) > 1:
        return False
    if suffixes_a != suffixes_b and rank != proof.STREET:
        return False
    return not _has_separated_pair(product(left, right), identity_rules)


# Explain why these profiles cannot all be one person.
def _find_conflict(profiles_of_group: list[proof.Profile], identity_rules: keys.IdentityRules) -> str:
    if len(_get_suffixes(profiles_of_group)) > 1:
        return "conflicting generation suffixes"
    if _has_separated_pair(combinations(profiles_of_group, 2), identity_rules):
        return "reviewed separation"
    if any(_has_middle_name_conflict(a, b) for a, b in combinations(profiles_of_group, 2)):
        return "indirect middle-name conflict"
    return ""


# Return the generation suffixes these profiles file.
def _get_suffixes(profiles: list[proof.Profile]) -> set[str]:
    return {profile.suffix for profile in profiles if profile.suffix}


# Say whether a reviewed row keeps any pair apart.
def _has_separated_pair(
    pairs: Iterable[tuple[proof.Profile, proof.Profile]], identity_rules: keys.IdentityRules
) -> bool:
    return any(keys.are_places_kept_apart(a.places, b.places, identity_rules) for a, b in pairs)


# Explain each pair still apart, for review.
def _list_left_apart(
    profiles: dict[str, proof.Profile],
    still_apart: dict[tuple[str, str], int | None],
    blocked: dict[tuple[str, str], str],
) -> list[tuple[str, str, str, str]]:
    left_apart = []
    for (a, b), rank in still_apart.items():
        left, right = profiles[a], profiles[b]
        pair = left.first_sub_id, right.first_sub_id
        if rank is not None:
            left_apart.append((*pair, "proof_not_joined", blocked.get((a, b), "")))
        elif evidence := proof.name_refused_proof(left.proof, right.proof):
            left_apart.append((*pair, "proof_refused", evidence))
        elif left.proof.states & right.proof.states:
            left_apart.append((*pair, "no_shared_proof", ""))
    return left_apart


# Join reviewed pairs whose filings both entered matching.
def _apply_reviewed_merges(groups: _UnionFind, profile_of: dict[str, str], identity_rules: keys.IdentityRules) -> None:
    merges = identity_rules.merges
    matched = [(profile_of[a], profile_of[b]) for a, b in merges if a in profile_of and b in profile_of]
    for a, b in matched:
        groups.join(a, b)
    if unmatched := len(merges) - len(matched):
        logger.warning("%s merge_keys rules name a filing that is not matched", unmatched)
