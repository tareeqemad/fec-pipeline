"""Build profiles, match donors, and assign their keys."""

from collections import defaultdict
from dataclasses import dataclass

import pandas as pd

from fec.common.log import get_logger
from fec.common.text import stripped_text
from fec.matching.donor_keys import individual_record_id, keys_for_groups
from fec.matching.identity_rules import IdentityRules, filed_places
from fec.matching.name_compare import extract_middle, normalize_name
from fec.matching.phases import (
    MatchContext,
    Profile,
    UnionFind,
    join_on_proof,
    pair_compound_surnames,
    pair_first_name_variants,
    pair_name_formats,
    pair_same_names,
    pair_surname_variants,
)
from fec.matching.proof import Proof, employers_as_proof, streets_as_proof, typed_streets_bare

PHASES = (
    pair_same_names,
    pair_first_name_variants,
    pair_surname_variants,
    pair_name_formats,
    pair_compound_surnames,
)
logger = get_logger(__name__)


@dataclass(frozen=True)
class MatchResult:
    """What matching gives each individual's filing, and the pairs of profiles a person should read.

    Each pair is the row labels of the first filing of its two profiles: to_read are the candidate pairs left as
    two donors (identity_proposals.csv), employer_joins the pairs joined on a shared employer alone.
    """

    donor_keys: pd.Series
    profile_ids: pd.Series
    to_read: list
    employer_joins: list


def match_donors(individuals: pd.DataFrame, identity_rules: IdentityRules) -> MatchResult:
    """Match donor profiles (one name in one ZIP5) on proof, then join the reviewed merges.

    The reviewed merges join the profiles of their two filings after the phases, before the keys are named.
    """
    profiles, profile_ids = build_profiles(individuals)
    name_groups = defaultdict(list)
    for profile_id, profile in profiles.items():
        name_groups[profile.norm_name].append(profile_id)
    union_find = UnionFind()
    members = {profile_id: [profile_id] for profile_id in profiles}
    context = MatchContext(name_groups, profiles, union_find, members, identity_rules)
    for phase in PHASES:
        phase(context)
    to_read = join_on_proof(context)
    join_reviewed_merges(union_find, individuals["sub_id"], profile_ids, identity_rules.merges)

    components = defaultdict(set)
    for profile_id in profiles:
        components[union_find.find(profile_id)].add(profile_id)
    first_filing = {profile_id: label for label, profile_id in profile_ids[~profile_ids.duplicated()].items()}
    return MatchResult(
        donor_keys=profile_ids.map(keys_for_groups(components)),
        profile_ids=profile_ids,
        to_read=[(first_filing[profile_a], first_filing[profile_b]) for profile_a, profile_b in to_read],
        employer_joins=[(first_filing[a], first_filing[b]) for a, b in context.employer_joins],
    )


def build_profiles(individuals: pd.DataFrame) -> tuple[dict[str, Profile], pd.Series]:
    """Build profiles by cleaned name, ZIP5 and generation suffix; return them and each filing's profile id.

    One name in one ZIP5 is one profile: the ZIP is the proof that joins its filings. A filing with no ZIP5 (abroad,
    or none filed) is its name at its city, state and street, and joins another profile only on proof.
    """
    name = stripped_text(individuals["contributor_name"])
    city = stripped_text(individuals["contributor_city"])
    state = stripped_text(individuals["contributor_state"])
    zip_code = stripped_text(individuals["contributor_zip"]).str[:5]
    street = streets_as_proof(individuals["contributor_street_1"])
    suffix = stripped_text(individuals["_generational_suffix"]).str.upper()
    place_keys = [
        f"@{zip5}" if len(zip5) == 5 else f"{each_city}|{each_state}|{each_street}"
        for zip5, each_city, each_state, each_street in zip(zip_code, city, state, street, strict=True)
    ]
    profile_ids = pd.Series(
        [individual_record_id(*parts) for parts in zip(name, place_keys, suffix, strict=True)],
        index=individuals.index,
        dtype=object,
    )

    employer = employers_as_proof(individuals["contributor_employer"])
    streets = street[street.ne("")].groupby(profile_ids).agg(set)
    bare = typed_streets_bare(individuals["contributor_street_1"])
    bare_streets = bare[bare.ne("")].groupby(profile_ids).agg(set)
    employers = employer[employer.ne("")].groupby(profile_ids).agg(set)
    # A ZIP5 can hold filings under two city names (NEWTON, NEWTON CENTER): the profile keeps every one.
    places = filed_places(individuals).groupby(profile_ids).agg(frozenset)

    # The first filing of each profile gives its name; every filing has the same name, ZIP5 and suffix.
    first_filings = pd.DataFrame(
        {
            "profile_id": profile_ids,
            "filed_name": individuals["contributor_name"],
            "name": name,
            "zip5": zip_code,
            "suffix": suffix,
        }
    )[~profile_ids.duplicated()]
    profiles = {}
    for filing in first_filings.itertuples(index=False):
        profiles[filing.profile_id] = Profile(
            name=filing.name,
            places=places[filing.profile_id],
            norm_name=normalize_name(filing.filed_name),
            middle=extract_middle(filing.filed_name),
            suffix=filing.suffix,
            proof=Proof(
                streets=frozenset(streets.get(filing.profile_id, set())),
                zip5s=frozenset({filing.zip5} if len(filing.zip5) == 5 else set()),
                employers=frozenset(employers.get(filing.profile_id, set())),
                typed_streets_bare=frozenset(bare_streets.get(filing.profile_id, set())),
            ),
        )
    return profiles, profile_ids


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
