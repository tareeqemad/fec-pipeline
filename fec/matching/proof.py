"""What may join two donors into one person: a shared street, ZIP5 or employer.

The owner's rule of 2026-12-14: the same name, however rare, never joins on its own. Matching (phases.py), the
identity proposals (proposals.py) and changes.py all read proof through this file, so it means one thing everywhere
(2026-12-15).
"""

from dataclasses import dataclass

import pandas as pd

from fec.cleaning.addresses.donor_addresses import house_number, street_reading
from fec.common.text import upper_text
from fec.matching.name_compare import normalize_employer


@dataclass(frozen=True)
class Proof:
    """The facts of one donor, or one profile, that may prove two of them one person."""

    streets: frozenset
    zip5s: frozenset
    employers: frozenset
    # The streets filed with a type, read without it: 19539 TULSA ST is the street filed as 19539 TULSA.
    typed_streets_bare: frozenset = frozenset()


def employers_as_proof(employers: pd.Series) -> pd.Series:
    """Return each employer as matching compares it; the work reader leaves only companies in the column."""
    return upper_text(employers).map(lambda employer: normalize_employer(employer) if employer else "")


def streets_as_proof(streets: pd.Series) -> pd.Series:
    """Return each street as matching compares it: its house number and street_reading, or empty for no street.

    Two spellings of one street (6620 24TH ST N and 6620 N 24TH ST) are one street, as the address pass by donor
    reads them. A house number filed alone (2655) names no street: two namesakes filing it share nothing. A street
    with no house number is compared as filed.
    """
    upper = upper_text(streets)
    read = {street: _street_as_proof(street) for street in upper.unique()}
    return upper.map(read)


def typed_streets_bare(streets: pd.Series) -> pd.Series:
    """Return each street filed with a common type (ST, AVE) as proof reads it without the type, else empty."""
    upper = upper_text(streets)
    read = {street: _street_as_proof(street, with_type=False) for street in upper.unique()}
    bare = upper.map(read)
    return bare.where(bare.ne(streets_as_proof(streets)), "")


def _street_as_proof(street: str, *, with_type: bool = True) -> str:
    if street.isdigit():
        return ""
    return street_reading(street, with_type=with_type) if house_number(street) else street


def proof_of_filings(filings: pd.DataFrame) -> Proof:
    """Return the streets, ZIP5s and employers of some filings, written as matching compares them."""
    streets = set(streets_as_proof(filings["contributor_street_1"]))
    bare = set(typed_streets_bare(filings["contributor_street_1"]))
    zip5s = {zip5 for zip5 in upper_text(filings["contributor_zip"]).str[:5] if len(zip5) == 5}
    employers = set(employers_as_proof(filings["contributor_employer"]))
    return Proof(frozenset(streets - {""}), frozenset(zip5s), frozenset(employers - {""}), frozenset(bare - {""}))


def share_street(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether two sides share a street; a street filed without its type is the same street filed with it."""
    with_type_left_out = proof_a.streets & proof_b.typed_streets_bare or proof_b.streets & proof_a.typed_streets_bare
    return bool(proof_a.streets & proof_b.streets or with_type_left_out)


def share_proof(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether two sides share a street, a ZIP5 or an employer."""
    shared_place = share_street(proof_a, proof_b) or proof_a.zip5s & proof_b.zip5s
    return bool(shared_place or proof_a.employers & proof_b.employers)
