"""Donor profiles, and what proves two of them one person."""

from dataclasses import dataclass

import pandas as pd

from fec.cleaning import addresses, companies
from fec.matching import filed_names, keys

STREET, ZIP5, EMPLOYER = range(3)


# The facts that may prove two donors one person.
@dataclass(frozen=True)
class _Proof:
    streets: frozenset[str]
    zip5s: frozenset[str]
    employers: frozenset[str]
    states: frozenset[str]
    first_names: frozenset[str]
    zip5s_with_street: frozenset[str]


# One name in one ZIP5 and its proof.
@dataclass(frozen=True)
class Profile:
    first_sub_id: str
    filed: filed_names.FiledName
    suffix: str
    places: frozenset[tuple[str, ...]]
    proof: _Proof


# Build profiles by name, ZIP5 and generation suffix.
def build_profiles(individuals: pd.DataFrame) -> tuple[dict[str, Profile], pd.Series]:
    proof = _build_proof_columns(individuals)
    name = individuals["contributor_name"]
    suffix = individuals["_generational_suffix"]
    place = "@" + proof["zip5s"]
    no_zip = proof["zip5s"].eq("")
    city = individuals.loc[no_zip, "contributor_city"]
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
            proof=_Proof(**{column: values.get(profile_id, frozenset()) for column, values in facts.items()}),
        )
    return profiles, profile_ids


# Return each filing's facts as proof compares them.
def _build_proof_columns(filings: pd.DataFrame) -> pd.DataFrame:
    streets, zip5s = filings["contributor_street_1"], filings["contributor_zip"]
    proof_streets = streets.map(addresses.get_street_reading)
    return pd.DataFrame(
        {
            "streets": proof_streets,
            "zip5s": zip5s,
            "employers": filings["_company"].map(companies.get_employer_key),
            "states": filings["contributor_state"],
            "first_names": filings["contributor_name"].map(lambda name: filed_names.read_name_parts(name).first),
            "zip5s_with_street": zip5s.where(proof_streets.ne(""), ""),
        },
        index=filings.index,
    )


# Rank shared proof: 0 street, 1 ZIP5, 2 employer, None.
def rank_proof(proof_a: _Proof, proof_b: _Proof) -> int | None:
    share_state = proof_a.states & proof_b.states
    share_employer = proof_a.employers & proof_b.employers
    if share_street(proof_a, proof_b) and (share_state or share_employer):
        return STREET
    if _share_zip5(proof_a, proof_b):
        return ZIP5
    return EMPLOYER if share_employer and share_state else None


# Say whether two sides share a street.
def share_street(proof_a: _Proof, proof_b: _Proof) -> bool:
    return bool(proof_a.streets & proof_b.streets)


# Say whether a shared ZIP5 proves one person.
def _share_zip5(proof_a: _Proof, proof_b: _Proof) -> bool:
    shared = proof_a.zip5s & proof_b.zip5s
    if proof_a.first_names & proof_b.first_names:
        return bool(shared)
    both_have_streets = proof_a.zip5s_with_street & proof_b.zip5s_with_street
    return bool(shared - both_have_streets)


# Name the shared fact that is not proof.
def name_refused_proof(proof_a: _Proof, proof_b: _Proof) -> str:
    if proof_a.zip5s & proof_b.zip5s:
        return "one ZIP5, two first names at two streets"
    if share_street(proof_a, proof_b):
        return "one street, no state or employer in common"
    return "one employer, no state in common" if proof_a.employers & proof_b.employers else ""
