"""Build profiles, match donors, and assign their keys."""

from collections import defaultdict

import pandas as pd

from fec.common.log import get_logger
from fec.common.text import stripped_text
from fec.matching.donor_keys import individual_record_id, keys_for_groups
from fec.matching.identity_rules import IdentityRules, split_zip
from fec.matching.name_compare import extract_middle, normalize_name
from fec.matching.phases import (
    MatchContext,
    score_compound_surnames,
    score_first_name_variants,
    score_name_formats,
    score_same_names,
    score_surname_variants,
)
from fec.matching.proof import Proof, employers_as_proof, streets_as_proof
from fec.matching.scoring import Profile
from fec.vocabulary.tables import words

PHASES = (
    score_same_names,
    score_first_name_variants,
    score_surname_variants,
    score_name_formats,
    score_compound_surnames,
)
logger = get_logger(__name__)
# Generic categories support no match; retirement is scored separately.
_GENERIC_OCC_CATEGORIES = words("generic_occupation_categories")


def match_donors(individuals: pd.DataFrame, identity_rules: IdentityRules) -> tuple[pd.Series, pd.Series, list[tuple]]:
    """Score-based donor matching.

    Returns the donor key of each individual's filing, its profile id (one name in one place), and the pairs that
    scored as one person with no shared street, ZIP5 or employer, each as the row labels of the first filing of
    its two profiles. The reviewed merges join the profiles of their two filings after the phases, before the
    keys are named.
    """
    profiles, profile_ids = build_profiles(individuals, identity_rules.zip_split_names)
    name_groups = defaultdict(list)
    for profile_id, profile in profiles.items():
        name_groups[profile.norm_name].append(profile_id)
    union_find = UnionFind()
    component_suffixes = {
        union_find.find(profile_id): ({profile.suffix} if profile.suffix else set())
        for profile_id, profile in profiles.items()
    }
    context = MatchContext(name_groups, profiles, union_find, component_suffixes, identity_rules)
    for phase in PHASES:
        phase(context)
    join_reviewed_merges(union_find, individuals["sub_id"], profile_ids, identity_rules.merges)

    components = defaultdict(set)
    for profile_id in union_find.parent:
        components[union_find.find(profile_id)].add(profile_id)
    first_filing = {profile_id: label for label, profile_id in profile_ids[~profile_ids.duplicated()].items()}
    unproven = [(first_filing[profile_a], first_filing[profile_b]) for profile_a, profile_b in context.unproven]
    return profile_ids.map(keys_for_groups(components)), profile_ids, unproven


def build_profiles(individuals: pd.DataFrame, zip_split_names: frozenset[str]) -> tuple[dict[str, Profile], pd.Series]:
    """Build profiles by cleaned name, location, and generation suffix; return them and each filing's profile id."""
    name = stripped_text(individuals["contributor_name"])
    city = stripped_text(individuals["contributor_city"])
    state = stripped_text(individuals["contributor_state"])
    zip_code = stripped_text(individuals["contributor_zip"])
    suffix = stripped_text(individuals["_generational_suffix"]).str.upper()
    split_zips = [
        split_zip(each_name, each_zip, zip_split_names) for each_name, each_zip in zip(name, zip_code, strict=True)
    ]
    profile_ids = pd.Series(
        [individual_record_id(*parts) for parts in zip(name, city, state, suffix, split_zips, strict=True)],
        index=individuals.index,
        dtype=object,
    )

    # Only a filed street, a real employer and a category naming a field can support a match.
    street = streets_as_proof(individuals["contributor_street_1"])
    employer = employers_as_proof(individuals["contributor_employer"])
    category = stripped_text(individuals["occupation_category"]).str.upper()
    field = category.ne("") & category.ne("RETIRED") & ~category.isin(_GENERIC_OCC_CATEGORIES)
    streets = street[street.ne("")].groupby(profile_ids).agg(set)
    employers = employer[employer.ne("")].groupby(profile_ids).agg(set)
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
        profiles[filing.profile_id] = Profile(
            name=filing.name,
            city=filing.city.upper(),
            state=filing.state.upper(),
            zip5=filing.zip5,
            norm_name=normalize_name(filing.filed_name),
            middle=extract_middle(filing.filed_name),
            suffix=filing.suffix,
            proof=Proof(
                streets=frozenset(streets.get(filing.profile_id, set())),
                zip5s=frozenset({filing.zip5} if len(filing.zip5) == 5 else set()),
                employers=frozenset(employers.get(filing.profile_id, set())),
            ),
            occ_categories=categories.get(filing.profile_id, set()),
            retired=filing.profile_id in retired,
        )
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


def join_reviewed_merges(
    union_find: UnionFind, sub_ids: pd.Series, profile_ids: pd.Series, merges: tuple[tuple[str, str], ...]
) -> None:
    """Join the profiles of the two filings of each merge_keys row: the owner read them as one person.

    A row whose filing is not matched here (held, or not in these filings) joins nobody.
    """
    profile_of_filing = dict(zip(sub_ids.astype(str), profile_ids, strict=True))
    unmatched = 0
    for sub_id_a, sub_id_b in merges:
        if sub_id_a in profile_of_filing and sub_id_b in profile_of_filing:
            union_find.union(profile_of_filing[sub_id_a], profile_of_filing[sub_id_b])
        else:
            unmatched += 1
    if unmatched:
        logger.warning("WARNING: %s donor merge rules name a filing that is not matched", unmatched)
