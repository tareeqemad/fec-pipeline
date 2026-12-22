"""Donor profiles, and what proves two of them one person."""

from dataclasses import dataclass

import pandas as pd

from fec.cleaning import addresses, companies
from fec.matching import filed_names, keys
from fec.shared import common

STREET, ZIP5, EMPLOYER = range(3)


# The facts that may prove two donors one person.
@dataclass(frozen=True)
class Proof:
    streets: frozenset
    zip5s: frozenset
    employers: frozenset
    typed_streets_bare: frozenset
    states: frozenset
    first_names: frozenset
    zip5s_with_street: frozenset


# One name in one ZIP5 and its proof.
@dataclass(frozen=True)
class Profile:
    first_sub_id: str
    filed: filed_names.FiledName
    suffix: str
    places: frozenset
    proof: Proof


# Build profiles by name, ZIP5 and generation suffix.
def build_profiles(individuals: pd.DataFrame) -> tuple[dict[str, Profile], pd.Series]:
    proof = _build_proof_columns(individuals, individuals["_company"])
    name = common.fill_text(individuals["contributor_name"])
    suffix = individuals["_generational_suffix"]
    place = "@" + proof["zip5s"]
    no_zip = proof["zip5s"].eq("")
    city = common.fill_text(individuals.loc[no_zip, "contributor_city"])
    place[no_zip] = city + "|" + proof.loc[no_zip, "states"] + "|" + proof.loc[no_zip, "streets"]
    profile_ids = name + "|" + place + ("|" + suffix).where(suffix.ne(""), "")

    facts = {
        column: values[values.ne("")].astype(object).groupby(profile_ids).agg(frozenset).to_dict()
        for column, values in proof.items()
    }
    places = keys.build_name_places(individuals).groupby(profile_ids).agg(frozenset).to_dict()
    first = ~profile_ids.duplicated()
    profiles = {}
    rows = zip(profile_ids[first], individuals["sub_id"][first], name[first], suffix[first], strict=True)
    for profile_id, sub_id, filed_name, filed_suffix in rows:
        profiles[profile_id] = Profile(
            first_sub_id=sub_id,
            filed=filed_names.read_name_parts(filed_name),
            suffix=filed_suffix,
            places=places[profile_id],
            proof=Proof(**{column: values.get(profile_id, frozenset()) for column, values in facts.items()}),
        )
    return profiles, profile_ids


# Return each filing's facts as proof compares them.
def _build_proof_columns(filings: pd.DataFrame, employers: pd.Series) -> pd.DataFrame:
    streets = common.fill_text(filings["contributor_street_1"])
    proof_streets = streets.map(addresses.get_street_reading)
    bare = streets.map(addresses.get_street_reading, with_type=False)
    zip5s = common.fill_text(filings["contributor_zip"])
    employers = common.fill_text(employers)
    names = common.fill_text(filings["contributor_name"])
    return pd.DataFrame(
        {
            "streets": proof_streets,
            "zip5s": zip5s,
            "employers": employers.map(companies.get_employer_key),
            "typed_streets_bare": bare.where(bare.ne(proof_streets), ""),
            "states": common.fill_text(filings["contributor_state"]),
            "first_names": names.map(lambda name: filed_names.read_name_parts(name).first),
            "zip5s_with_street": zip5s.where(proof_streets.ne(""), ""),
        },
        index=filings.index,
    )


# Rank shared proof: 0 street, 1 ZIP5, 2 employer, None.
def rank_proof(proof_a: Proof, proof_b: Proof) -> int | None:
    if share_street(proof_a, proof_b):
        return STREET
    if share_zip5(proof_a, proof_b):
        return ZIP5
    share_state = proof_a.states & proof_b.states
    return EMPLOYER if proof_a.employers & proof_b.employers and share_state else None


# Say whether two sides share a street.
def share_street(proof_a: Proof, proof_b: Proof) -> bool:
    with_type_left_out = proof_a.streets & proof_b.typed_streets_bare or proof_b.streets & proof_a.typed_streets_bare
    return bool(proof_a.streets & proof_b.streets or with_type_left_out)


# Tell whether a shared ZIP5 proves one person.
def share_zip5(proof_a: Proof, proof_b: Proof) -> bool:
    shared = proof_a.zip5s & proof_b.zip5s
    if proof_a.first_names & proof_b.first_names:
        return bool(shared)
    both_have_streets = proof_a.zip5s_with_street & proof_b.zip5s_with_street
    return bool(shared - both_have_streets)


# Name the shared fact that is not proof.
def name_refused_proof(proof_a: Proof, proof_b: Proof) -> str:
    if proof_a.zip5s & proof_b.zip5s:
        return "one ZIP5, two first names at two streets"
    return "one employer, no state in common" if proof_a.employers & proof_b.employers else ""


# Say whether two sides share a street, ZIP5 or employer.
def share_proof(left: pd.DataFrame, right: pd.DataFrame) -> bool:
    return rank_proof(collect_proof(left), collect_proof(right)) is not None


# Return the proof of cleaned filings, previous employers included.
def collect_proof(cleaned: pd.DataFrame) -> Proof:
    employers = common.fill_text(cleaned["contributor_employer"])
    columns = _build_proof_columns(cleaned, employers.where(employers.ne(""), cleaned["previous_employer"]))
    return Proof(**{name: frozenset(columns[name]) - {""} for name in columns})
