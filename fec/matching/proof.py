"""Donor profiles, and what may join two of them into one person: a shared street, ZIP5 or employer.

The owner's rule of 2026-12-14: the same name, however rare, never joins on its own. Matching (phases.py), the
identity proposals (proposals.py) and changes.py all read proof through this file, so it means one thing everywhere
(2026-12-15).
"""

from dataclasses import dataclass, field

import pandas as pd

from fec.cleaning.addresses.donor_addresses import house_number, street_reading
from fec.cleaning.work.company_names import company_spelling_key
from fec.common.text import stripped_text, upper_text
from fec.matching.identity_rules import filed_places
from fec.matching.name_compare import extract_middle, normalize_name

_PROOF_FIELDS = ("streets", "zip5s", "employers", "typed_streets_bare")


@dataclass(frozen=True)
class Proof:
    """The facts of one donor, or one profile, that may prove two of them one person."""

    streets: frozenset
    zip5s: frozenset
    employers: frozenset
    # The streets filed with a type, read without it: 19539 TULSA ST is the street filed as 19539 TULSA.
    typed_streets_bare: frozenset = frozenset()


@dataclass(frozen=True)
class Profile:
    """One name in one ZIP5: what its filings share, the evidence a pair of profiles is compared on."""

    name: str
    # Every (name, city, state, ZIP5) its filings name, as filed_places reads them: a ZIP can hold two city names.
    places: frozenset = frozenset()
    norm_name: str = ""
    middle: str = ""
    suffix: str = ""
    proof: Proof = field(default_factory=lambda: Proof(frozenset(), frozenset(), frozenset()))


def normalize_employer(employer: str) -> str:
    """Return the employer as donor matching compares it: without THE, a closing legal form and apostrophes."""
    return company_spelling_key(str(employer or "").replace("'", ""))


def _street_as_proof(street: str, *, with_type: bool = True) -> str:
    """Read a street as proof: its house number and street_reading; a number filed alone names no street.

    Two spellings of one street (6620 24TH ST N and 6620 N 24TH ST) are one street, as the address pass by donor
    reads them. A street with no house number is compared as filed.
    """
    if street.isdigit():
        return ""
    return street_reading(street, with_type=with_type) if house_number(street) else street


def _proof_columns(filings: pd.DataFrame) -> pd.DataFrame:
    """Return each filing's street, ZIP5, employer and typed street read bare, as proof compares them ('' for none)."""
    streets = upper_text(filings["contributor_street_1"])
    read = {street: _street_as_proof(street) for street in streets.unique()}
    bare = {street: _street_as_proof(street, with_type=False) for street in streets.unique()}
    zip5s = upper_text(filings["contributor_zip"]).str[:5]
    employers = upper_text(filings["contributor_employer"])
    return pd.DataFrame(
        {
            "streets": streets.map(read),
            "zip5s": zip5s.where(zip5s.str.len().eq(5), ""),
            "employers": employers.map(lambda employer: normalize_employer(employer) if employer else ""),
            # Only a street whose type was left out reads otherwise.
            "typed_streets_bare": streets.map(lambda street: "" if bare[street] == read[street] else bare[street]),
        },
        index=filings.index,
    )


def proof_of_filings(filings: pd.DataFrame) -> Proof:
    """Return the streets, ZIP5s and employers of some filings, written as matching compares them."""
    columns = _proof_columns(filings)
    return Proof(**{name: frozenset(set(columns[name]) - {""}) for name in _PROOF_FIELDS})


def share_street(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether two sides share a street; a street filed without its type is the same street filed with it."""
    with_type_left_out = proof_a.streets & proof_b.typed_streets_bare or proof_b.streets & proof_a.typed_streets_bare
    return bool(proof_a.streets & proof_b.streets or with_type_left_out)


def proof_strength(proof_a: Proof, proof_b: Proof) -> int | None:
    """Rank the strongest proof two sides share: 0 a street, 1 a ZIP5, 2 an employer, None for no proof."""
    if share_street(proof_a, proof_b):
        return 0
    if proof_a.zip5s & proof_b.zip5s:
        return 1
    return 2 if proof_a.employers & proof_b.employers else None


def share_proof(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether two sides share a street, a ZIP5 or an employer."""
    return proof_strength(proof_a, proof_b) is not None


def build_profiles(individuals: pd.DataFrame) -> tuple[dict[str, Profile], pd.Series]:
    """Build profiles by cleaned name, ZIP5 and generation suffix; return them and each filing's profile id.

    One name in one ZIP5 is one profile: the ZIP is the proof that joins its filings. A filing with no ZIP5 (abroad,
    or none filed) is its name at its city, state and street, and joins another profile only on proof. A profile's
    id is NAME|@ZIP5 or NAME|CITY|STATE|STREET, then |SUFFIX when it has one.
    """
    proof = _proof_columns(individuals)
    name = stripped_text(individuals["contributor_name"])
    suffix = stripped_text(individuals["_generational_suffix"]).str.upper()
    place = "@" + proof["zip5s"]
    no_zip = proof["zip5s"].eq("")
    place[no_zip] = (
        stripped_text(individuals["contributor_city"])
        + "|"
        + stripped_text(individuals["contributor_state"])
        + "|"
        + proof["streets"]
    )[no_zip]
    profile_ids = name + "|" + place + ("|" + suffix).where(suffix.ne(""), "")

    sets = {column: proof[column][proof[column].ne("")].groupby(profile_ids).agg(frozenset) for column in proof}
    # A ZIP5 can hold filings under two city names (NEWTON, NEWTON CENTER): the profile keeps every one.
    places = filed_places(individuals).groupby(profile_ids).agg(frozenset)
    # The first filing of each profile gives its name; every filing has the same name, ZIP5 and suffix.
    first_filings = pd.DataFrame(
        {"profile_id": profile_ids, "filed_name": individuals["contributor_name"], "name": name, "suffix": suffix}
    )[~profile_ids.duplicated()]
    profiles = {}
    for filing in first_filings.itertuples(index=False):
        profiles[filing.profile_id] = Profile(
            name=filing.name,
            places=places[filing.profile_id],
            norm_name=normalize_name(filing.filed_name),
            middle=extract_middle(filing.filed_name),
            suffix=filing.suffix,
            proof=Proof(**{column: sets[column].get(filing.profile_id, frozenset()) for column in _PROOF_FIELDS}),
        )
    return profiles, profile_ids.astype(object)
