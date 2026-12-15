"""What may join two donors into one person: a shared street, ZIP5 or employer.

The owner's rule of 2026-12-14: the same name, however rare, never joins on its own. Matching (phases.py), the
identity proposals (proposals.py) and changes.py all read proof through this file, so it means one thing everywhere
(2026-12-15).
"""

from dataclasses import dataclass

import pandas as pd

from fec.common.text import upper_text
from fec.matching.name_compare import normalize_employer
from fec.vocabulary.work_words import SKIP_EMPLOYERS


@dataclass(frozen=True)
class Proof:
    """The facts of one donor, or one profile, that may prove two of them one person."""

    streets: frozenset
    zip5s: frozenset
    employers: frozenset


def employers_as_proof(employers: pd.Series) -> pd.Series:
    """Return each employer as matching compares it, or empty when it names none (RETIRED, SELF-EMPLOYED)."""
    upper = upper_text(employers)
    real = upper.ne("") & ~upper.isin(SKIP_EMPLOYERS)
    return upper.where(real, "").map(lambda employer: normalize_employer(employer) if employer else "")


def streets_as_proof(streets: pd.Series) -> pd.Series:
    """Return each street as matching compares it, or empty when it names no street.

    A house number filed alone (2655) names no street: two namesakes filing it share nothing.
    """
    upper = upper_text(streets)
    return upper.where(~upper.str.isdigit(), "")


def proof_of_filings(filings: pd.DataFrame) -> Proof:
    """Return the streets, ZIP5s and employers of some filings, written as matching compares them."""
    streets = set(streets_as_proof(filings["contributor_street_1"]))
    zip5s = {zip5 for zip5 in upper_text(filings["contributor_zip"]).str[:5] if len(zip5) == 5}
    employers = set(employers_as_proof(filings["contributor_employer"]))
    return Proof(frozenset(streets - {""}), frozenset(zip5s), frozenset(employers - {""}))


def share_proof(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether two sides share a street, a ZIP5 or an employer."""
    shared_place = proof_a.streets & proof_b.streets or proof_a.zip5s & proof_b.zip5s
    return bool(shared_place or proof_a.employers & proof_b.employers)
