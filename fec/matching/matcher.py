"""Build profiles, match donors, and assign their keys."""

from collections import defaultdict

import pandas as pd

from fec.matching.donor_keys import individual_record_id, keys_for_groups
from fec.matching.identity_rules import NAME_MERGES, split_zip
from fec.matching.name_compare import extract_middle, normalize_employer, normalize_name
from fec.matching.phases import (
    MatchContext,
    score_compound_surnames,
    score_first_name_variants,
    score_name_formats,
    score_same_names,
    score_surname_variants,
)
from fec.vocabulary.tables import words
from fec.vocabulary.work_words import SKIP_EMPLOYERS

PHASES = (
    score_same_names,
    score_first_name_variants,
    score_surname_variants,
    score_name_formats,
    score_compound_surnames,
)
# Generic categories support no match; retirement is scored separately.
_GENERIC_OCC_CATEGORIES = words("generic_occupation_categories")


def match_donors(individuals: pd.DataFrame) -> pd.Series:
    """Score-based donor matching; returns the donor key of each individual's filing."""
    profiles, profile_ids = build_profiles(individuals)
    name_groups = defaultdict(list)
    for profile_id, profile in profiles.items():
        name_groups[profile["norm_name"]].append(profile_id)
    union_find = UnionFind()
    component_suffixes = {
        union_find.find(profile_id): ({profile["suffix"]} if profile["suffix"] else set())
        for profile_id, profile in profiles.items()
    }
    context = MatchContext(name_groups, profiles, union_find, component_suffixes)
    for phase in PHASES:
        phase(context)

    components = defaultdict(set)
    for profile_id in union_find.parent:
        components[union_find.find(profile_id)].add(profile_id)
    _apply_force_merges(components, profiles)
    return profile_ids.map(keys_for_groups(components))


def _clean_cell(value: object) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip()


def build_profiles(individuals: pd.DataFrame) -> tuple[dict, pd.Series]:
    """Build profiles by cleaned name, location, and generation suffix; return them and each filing's profile id."""
    name = individuals["contributor_name"].map(_clean_cell)
    city = individuals["contributor_city"].map(_clean_cell)
    state = individuals["contributor_state"].map(_clean_cell)
    zip_code = individuals["contributor_zip"].map(_clean_cell)
    suffix = individuals["_generational_suffix"].map(_clean_cell).str.upper()
    split_zips = [split_zip(each_name, each_zip) for each_name, each_zip in zip(name, zip_code, strict=True)]
    profile_ids = pd.Series(
        [individual_record_id(*parts) for parts in zip(name, city, state, suffix, split_zips, strict=True)],
        index=individuals.index,
        dtype=object,
    )

    # Only a filed street, a real employer and a category naming a field can support a match.
    street = individuals["contributor_street_1"].map(_clean_cell).str.upper()
    employer = individuals["contributor_employer"].map(_clean_cell).str.upper()
    category = individuals["occupation_category"].map(_clean_cell).str.upper()
    real_employer = employer.ne("") & ~employer.isin(SKIP_EMPLOYERS)
    field = category.ne("") & category.ne("RETIRED") & ~category.isin(_GENERIC_OCC_CATEGORIES)
    streets = street[street.ne("")].groupby(profile_ids).agg(set)
    employers = employer[real_employer].map(normalize_employer).groupby(profile_ids).agg(set)
    categories = category[field].groupby(profile_ids).agg(set)
    retired = set(profile_ids[category.eq("RETIRED")])

    # The first filing of each profile gives its name and place, in the order the filings come.
    first_filings = pd.DataFrame(
        {
            "profile_id": profile_ids,
            "filed_name": individuals["contributor_name"],
            "name": name,
            "city": city,
            "state": state,
            "zip5": zip_code,
            "suffix": suffix,
        }
    )[~profile_ids.duplicated()]
    profiles = {}
    for filing in first_filings.itertuples(index=False):
        profiles[filing.profile_id] = {
            "name": filing.name,
            "norm_name": normalize_name(filing.filed_name),
            "middle": extract_middle(filing.filed_name),
            "city": filing.city.upper(),
            "state": filing.state.upper(),
            "zip5": filing.zip5,
            "streets": streets.get(filing.profile_id, set()),
            "norm_employers": employers.get(filing.profile_id, set()),
            "occ_categories": categories.get(filing.profile_id, set()),
            "retired": filing.profile_id in retired,
            "suffix": filing.suffix,
        }
    return profiles, profile_ids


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


def _is_reviewed(profile: dict, reviewed: tuple) -> bool:
    """Tell whether a profile is the reviewed person: the name's start, filed from a reviewed state."""
    return any(profile["name"].startswith(name) and profile["state"] in states for name, states in reviewed)


def _apply_force_merges(components: dict, profiles: dict) -> None:
    root_of = {profile_id: root for root, members in components.items() for profile_id in members}
    for reviewed in NAME_MERGES.values():
        roots = sorted(
            {root_of[profile_id] for profile_id, profile in profiles.items() if _is_reviewed(profile, reviewed)}
        )
        for other_root in roots[1:]:
            for profile_id in components.pop(other_root):
                components[roots[0]].add(profile_id)
                root_of[profile_id] = roots[0]
