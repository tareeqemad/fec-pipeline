"""Find candidate pairs of donor profiles in the five matching phases, then join them on proof (join_on_proof).

1. the same normalised name (LAST|FIRST)
2. first-name variants of one surname: nickname, typo, truncation
3. surname variants, with strong geography
4. other formats of one name: FIRST, LAST or the words reordered
5. a surname inside a compound surname, on the same street

A candidate pair joins when it shares proof (a shared street, ZIP5 or employer, proof.py) and no guard stops it:
two different middle names, two generation suffixes (JR and SR), or a reviewed separate row. No score sits beside
the proof (2026-12-16): the same name in the same state, however rare, is no proof (the owner, 2026-12-14), and
two profiles that share proof are not kept apart for a common name. A candidate pair filed in one state with no
proof is returned by join_on_proof and listed in data/reports/identity_proposals.csv, where a reviewed merge_keys
row can join it. The phases only find pairs; the joins come after, the strongest proof first, so no join depends
on the order of the rows or of the phases.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import combinations

from rapidfuzz.distance import Levenshtein

from fec.matching.identity_rules import IdentityRules, identities_must_stay_separate
from fec.matching.name_compare import (
    GENERATION_SUFFIXES,
    filed_name_words,
    first_names_may_match,
    is_surname_variant,
)
from fec.matching.proof import Proof, share_proof, share_street

_TOKEN_SPLIT_RE = re.compile(r"[\s,]+")


@dataclass(slots=True)
class Profile:
    """One name in one ZIP5: what its filings share, the evidence a pair of profiles is compared on."""

    name: str
    # Every (name, city, state, ZIP5) its filings name, as filed_places reads them: a ZIP can hold two city names.
    places: frozenset = frozenset()
    norm_name: str = ""
    middle: str = ""
    suffix: str = ""
    proof: Proof = field(default_factory=lambda: Proof(frozenset(), frozenset(), frozenset()))


@dataclass
class MatchContext:
    """Hold the name groups, profiles and union-find state shared by the matching phases."""

    name_groups: dict
    profiles: dict[str, Profile]
    union_find: UnionFind
    # Each group's root -> the profiles in the group.
    members: dict
    # The reviewed separations: two groups holding a pair they name never join.
    identity_rules: IdentityRules
    # Every candidate pair a phase found, as (profile id, profile id): join_on_proof reads them once all are in.
    candidates: set = field(default_factory=set)
    # The pairs that joined on an employer alone, the strength join_on_proof records for identity_proposals.csv.
    employer_joins: list = field(default_factory=list)


class UnionFind:
    """Track connected profiles with path compression and union by rank."""

    def __init__(self) -> None:
        """Start with no profiles."""
        self.parent = {}
        self.rank = {}

    def find(self, item: str) -> str:
        """Return the root of item's group, adding item as its own group if new."""
        if item not in self.parent:
            self.parent[item] = item
            self.rank[item] = 0
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, item_a: str, item_b: str) -> bool:
        """Join the groups of item_a and item_b; return False if they were already one group."""
        root_a, root_b = self.find(item_a), self.find(item_b)
        if root_a == root_b:
            return False
        if self.rank[root_a] < self.rank[root_b]:
            root_a, root_b = root_b, root_a
        self.parent[root_b] = root_a
        if self.rank[root_a] == self.rank[root_b]:
            self.rank[root_a] += 1
        return True


def _suffixes(context: MatchContext, root: str) -> set[str]:
    return {context.profiles[profile_id].suffix for profile_id in context.members[root]} - {""}


def _kept_apart(context: MatchContext, root_a: str, root_b: str) -> bool:
    """Tell whether a reviewed separation names a profile of each group: the whole groups then stay apart."""
    return any(
        identities_must_stay_separate(context.profiles[id_a], context.profiles[id_b], context.identity_rules)
        for id_a in context.members[root_a]
        for id_b in context.members[root_b]
    )


def _groups_may_join(context: MatchContext, profile_id_a: str, profile_id_b: str) -> bool:
    """Tell whether the groups of two profiles may join: one generation suffix at most, and no separate row."""
    root_a, root_b = context.union_find.find(profile_id_a), context.union_find.find(profile_id_b)
    suffixes_a, suffixes_b = _suffixes(context, root_a), _suffixes(context, root_b)
    if len(suffixes_a | suffixes_b) > 1:
        return False
    # A suffix on one side only (JR beside no suffix) joins only on a shared street.
    profile_a, profile_b = context.profiles[profile_id_a], context.profiles[profile_id_b]
    if bool(suffixes_a) != bool(suffixes_b) and not _share_street(profile_a, profile_b):
        return False
    return not _kept_apart(context, root_a, root_b)


def _proof_strength(profile_a: Profile, profile_b: Profile) -> int:
    """Rank the strongest proof two profiles share: 0 a street, 1 a ZIP5, 2 an employer."""
    if _share_street(profile_a, profile_b):
        return 0
    return 1 if _share_zip5(profile_a, profile_b) else 2


def middle_names_conflict(profile_a: Profile, profile_b: Profile) -> bool:
    """Tell whether two profiles file two different middle names: two different people.

    The same words in another order (LAST, MIDDLE FIRST) name one person, so their middle names are not compared. A
    middle name on one side only, an initial of the other side's middle name or a one-letter slip of a longer
    middle name is no conflict; two different initials are (DAVID A and DAVID S).
    """
    middle_a, middle_b = profile_a.middle, profile_b.middle
    if filed_name_words(profile_a.name) == filed_name_words(profile_b.name) or not middle_a or not middle_b:
        return False
    if middle_a[0] == middle_b[0] and (len(middle_a) == 1 or len(middle_b) == 1):
        return False
    if len(middle_a) == 1 and len(middle_b) == 1:
        return middle_a != middle_b
    return Levenshtein.distance(middle_a, middle_b) > 1


def join_on_proof(context: MatchContext) -> list[tuple[str, str]]:
    """Join the candidate pairs that share proof, the strongest proof first; return the pairs to read.

    The strongest proof is a shared street, then a ZIP5, then an employer, so when proof links a profile to both
    sides of a separate row its street decides (WEINBERG, BARBARA ANNE, 2026-12-16). Pairs of one strength are read
    against the groups the stronger ones made, never against each other: if together they would make a group that
    a separate row or two generation suffixes forbid, none of them in that group joins. No join depends on the
    order of the rows.
    """
    find = context.union_find.find
    pairs_by_strength = [[], [], []]
    for profile_id_a, profile_id_b in sorted(context.candidates):
        profile_a, profile_b = context.profiles[profile_id_a], context.profiles[profile_id_b]
        if share_proof(profile_a.proof, profile_b.proof) and not middle_names_conflict(profile_a, profile_b):
            pairs_by_strength[_proof_strength(profile_a, profile_b)].append((profile_id_a, profile_id_b))
    for strength, same_strength in enumerate(pairs_by_strength):
        pairs = [pair for pair in same_strength if find(pair[0]) != find(pair[1]) and _groups_may_join(context, *pair)]
        for profile_id_a, profile_id_b in _pairs_that_join_without_conflict(context, pairs):
            if _join(context, profile_id_a, profile_id_b) and strength == 2:
                context.employer_joins.append((profile_id_a, profile_id_b))
    return _pairs_to_read(context)


def _pairs_that_join_without_conflict(context: MatchContext, pairs: list) -> list:
    """Return the pairs whose joins together make no group holding a separated pair or two generation suffixes."""
    find = context.union_find.find
    trial = UnionFind()
    for profile_id_a, profile_id_b in pairs:
        trial.union(find(profile_id_a), find(profile_id_b))
    roots_of_trial_group = defaultdict(set)
    for root in {find(profile_id) for pair in pairs for profile_id in pair}:
        roots_of_trial_group[trial.find(root)].add(root)
    refused = set()
    for trial_root, roots in roots_of_trial_group.items():
        suffixes = set().union(*(_suffixes(context, root) for root in roots))
        if len(suffixes) > 1 or any(_kept_apart(context, *two) for two in combinations(sorted(roots), 2)):
            refused.add(trial_root)
    return [pair for pair in pairs if trial.find(find(pair[0])) not in refused]


def _join(context: MatchContext, profile_id_a: str, profile_id_b: str) -> bool:
    root_a, root_b = context.union_find.find(profile_id_a), context.union_find.find(profile_id_b)
    if root_a == root_b:
        return False
    context.union_find.union(root_a, root_b)
    context.members[context.union_find.find(root_a)] = context.members.pop(root_a) + context.members.pop(root_b)
    return True


def _pairs_to_read(context: MatchContext) -> list:
    """Return the candidate pairs left in two groups that no guard stops: no proof in one state, or proof refused.

    Proof is refused when pairs of one strength together would make a group a separate row or two generation
    suffixes forbid.
    """
    find = context.union_find.find
    pairs = []
    for profile_id_a, profile_id_b in sorted(context.candidates):
        profile_a, profile_b = context.profiles[profile_id_a], context.profiles[profile_id_b]
        if find(profile_id_a) == find(profile_id_b) or middle_names_conflict(profile_a, profile_b):
            continue
        one_state = {place[2] for place in profile_a.places} & {place[2] for place in profile_b.places} - {""}
        proof = share_proof(profile_a.proof, profile_b.proof)
        if (one_state or proof) and _groups_may_join(context, profile_id_a, profile_id_b):
            pairs.append((profile_id_a, profile_id_b))
    return pairs


def pair_same_names(context: MatchContext) -> None:
    """Every two profiles of one normalised name are a candidate pair."""
    for profile_ids in context.name_groups.values():
        context.candidates.update(combinations(sorted(profile_ids), 2))


def _group_norms_by_name_part(name_groups: dict) -> tuple[dict, dict]:
    by_last, by_first = defaultdict(set), defaultdict(set)
    for norm_name in name_groups:
        if "|" not in norm_name:
            continue
        last, first = norm_name.split("|", 1)
        by_last[last].add(norm_name)
        if first and last:
            by_first[first].add(norm_name)
    return by_last, by_first


def _pair_groups(
    context: MatchContext,
    profile_ids_a: list,
    profile_ids_b: list,
    profiles_match: Callable[[Profile, Profile], bool] | None = None,
) -> None:
    for profile_id_a in profile_ids_a:
        for profile_id_b in profile_ids_b:
            profile_a, profile_b = context.profiles[profile_id_a], context.profiles[profile_id_b]
            if profiles_match is None or profiles_match(profile_a, profile_b):
                context.candidates.add(tuple(sorted((profile_id_a, profile_id_b))))


def _pair_buckets(
    context: MatchContext,
    buckets: dict,
    names_match: Callable[[str, str], bool],
    profiles_match: Callable[[Profile, Profile], bool] | None = None,
) -> None:
    for norm_names in buckets.values():
        for name_a, name_b in combinations(sorted(norm_names), 2):
            if names_match(name_a, name_b):
                ids_a, ids_b = context.name_groups[name_a], context.name_groups[name_b]
                _pair_groups(context, ids_a, ids_b, profiles_match)


def _share_street(profile_a: Profile, profile_b: Profile) -> bool:
    return share_street(profile_a.proof, profile_b.proof)


def _share_zip5(profile_a: Profile, profile_b: Profile) -> bool:
    return bool(profile_a.proof.zip5s & profile_b.proof.zip5s)


def _share_employer(profile_a: Profile, profile_b: Profile) -> bool:
    return bool(profile_a.proof.employers & profile_b.proof.employers)


def _share_street_or_zip_and_employer(profile_a: Profile, profile_b: Profile) -> bool:
    same_employer = _share_employer(profile_a, profile_b)
    return _share_street(profile_a, profile_b) or (_share_zip5(profile_a, profile_b) and same_employer)


def pair_first_name_variants(context: MatchContext) -> None:
    """Two first names of one surname that may be one: a nickname, a typo, a short form."""
    buckets, _ = _group_norms_by_name_part(context.name_groups)
    _pair_buckets(context, buckets, first_names_may_match)


def _are_surname_variants(name_a: str, name_b: str) -> bool:
    return is_surname_variant(name_a.split("|", 1)[0], name_b.split("|", 1)[0])


def pair_surname_variants(context: MatchContext) -> None:
    """Surname typos need a shared street, or ZIP and employer."""
    _, buckets = _group_norms_by_name_part(context.name_groups)
    _pair_buckets(context, buckets, _are_surname_variants, _share_street_or_zip_and_employer)


def _long_tokens(text: str) -> frozenset:
    return frozenset(token for token in _TOKEN_SPLIT_RE.split(text) if len(token) >= 2)


def _group_profiles_by_name_words(profiles: dict) -> dict:
    buckets = defaultdict(set)
    for profile_id, profile in profiles.items():
        words = filed_name_words(profile.name)
        if len(words) >= 2:
            buckets[words].add(profile_id)
        last, _, first = profile.norm_name.partition("|")
        tokens = _long_tokens(f"{last} {first}")
        if len(tokens) >= 2:
            buckets[tokens].add(profile_id)
    return buckets


def pair_name_formats(context: MatchContext) -> None:
    """Other formats of one name (FIRST, LAST; LAST, MIDDLE FIRST; FIRST-MIDDLE), sharing a street or ZIP."""
    buckets = _group_profiles_by_name_words(context.profiles)
    seen = set()
    for profile_ids in buckets.values():
        for profile_id_a, profile_id_b in combinations(sorted(profile_ids), 2):
            profile_a, profile_b = context.profiles[profile_id_a], context.profiles[profile_id_b]
            pair = (profile_id_a, profile_id_b)
            if profile_a.norm_name == profile_b.norm_name or pair in seen:
                continue
            seen.add(pair)
            if _share_street(profile_a, profile_b) or _share_zip5(profile_a, profile_b):
                context.candidates.add(pair)


def _index_superset_names(name_groups: dict) -> tuple[dict, dict, dict]:
    tokens_of, first_tokens_of, names_with_token = {}, {}, defaultdict(set)
    for norm_name in name_groups:
        if "|" not in norm_name:
            continue
        last, _, first = norm_name.partition("|")
        # A hyphen joins the words of a compound surname (ER-KOHEN-HURWITZ holds ER-KOHEN).
        name_tokens = _long_tokens(f"{last.replace('-', ' ')} {first}")
        if len(name_tokens) >= 2:
            tokens_of[norm_name] = name_tokens
            first_tokens_of[norm_name] = _long_tokens(first)
            for token in name_tokens:
                names_with_token[token].add(norm_name)
    return tokens_of, first_tokens_of, names_with_token


def _is_valid_superset(short_tokens: frozenset, long_tokens: frozenset, short_first_tokens: frozenset) -> bool:
    """Return whether the longer name adds up to two words to the shorter one and shares its first name."""
    if not short_tokens < long_tokens:
        return False
    extra = long_tokens - short_tokens
    if len(extra) > 2 or extra <= GENERATION_SUFFIXES:
        return False
    return bool(short_first_tokens & long_tokens)


def pair_compound_surnames(context: MatchContext) -> None:
    """Short and compound surnames only on the same exact street."""
    tokens_of, first_tokens_of, names_with_token = _index_superset_names(context.name_groups)
    for short_name, short_tokens in tokens_of.items():
        # The names holding every word of the short name, the short name itself included.
        candidates = set.intersection(*(names_with_token[token] for token in short_tokens))
        for long_name in sorted(candidates):
            if not _is_valid_superset(short_tokens, tokens_of[long_name], first_tokens_of[short_name]):
                continue
            short_ids, long_ids = context.name_groups[short_name], context.name_groups[long_name]
            _pair_groups(context, short_ids, long_ids, _share_street)
