"""Score the evidence shared by two donor profiles."""

from dataclasses import dataclass, field

from rapidfuzz.distance import Levenshtein

from fec.matching.name_compare import filed_name_words
from fec.matching.proof import Proof, share_street

MERGE_THRESHOLD = 50  # a pair at this score is one donor, unless a rule separates it
BLOCKED = -999  # two different full middle names: different people
# shared evidence
SCORE_SAME_STREET = 60
SCORE_SAME_EMPLOYER = 30
SCORE_SAME_STATE = 10
SCORE_SAME_ZIP3 = 5  # same ZIP area (first 3 digits), the same ZIP included
SCORE_SAME_OCC = 15  # same occupation category
SCORE_OCC_RETIRED = 10  # an occupation on one record, retired on the other
SCORE_MIDDLE_CONFLICT = -30  # different initials
# name rarity: the expected number of people in the United States with the name (name_rarity.py)
RARE_NAME_PEOPLE = 100
VERY_RARE_NAME_PEOPLE = 10
SCORE_RARE_NAME = 15  # at most RARE_NAME_PEOPLE
SCORE_VERY_RARE_BONUS = 20  # at most VERY_RARE_NAME_PEOPLE, on top of the rare bonus
SCORE_RETIRED_NO_EMP = 25  # no employer on either side, a rare name and shared geography
SCORE_RARE_EMPLOYER_OK = 10  # no geography, but a shared employer and a rare name


@dataclass(slots=True)
class Profile:
    """One name in one ZIP5: what its filings share, the evidence a pair of profiles is compared on."""

    name: str
    zip5: str
    # Every (name, city, state, ZIP5) its filings name, as filed_places reads them: a ZIP can hold two city names.
    places: frozenset = frozenset()
    norm_name: str = ""
    middle: str = ""
    suffix: str = ""
    proof: Proof = field(default_factory=lambda: Proof(frozenset(), frozenset(), frozenset()))
    occ_categories: set = field(default_factory=set)
    retired: bool = False


def _score_middle_names(middle_a: str, middle_b: str) -> int:
    # A middle name on one side only is no evidence either way.
    if not middle_a or not middle_b:
        return 0
    # The same middle, an initial of the full form, or a one-letter slip: no evidence either way.
    if (
        middle_a == middle_b
        or (len(middle_a) == 1 and middle_b[0] == middle_a)
        or (len(middle_b) == 1 and middle_a[0] == middle_b)
    ):
        return 0
    if len(middle_a) == 1 and len(middle_b) == 1:
        return SCORE_MIDDLE_CONFLICT
    return 0 if Levenshtein.distance(middle_a, middle_b) == 1 else BLOCKED


def compare_profiles(profile_a: Profile, profile_b: Profile, people_with_name: float) -> int:
    """Return the match score of two profiles; whether they share proof is proof.py's question.

    people_with_name is how many people in the United States carry the name, so the score does not depend on who
    else files in this data.
    """
    street = share_street(profile_a.proof, profile_b.proof)
    employer = bool(profile_a.proof.employers & profile_b.proof.employers)
    state = bool({place[2] for place in profile_a.places} & {place[2] for place in profile_b.places} - {""})
    zip_a, zip_b = profile_a.zip5, profile_b.zip5
    both_zips = len(zip_a) == 5 and len(zip_b) == 5
    zip5 = both_zips and zip_a == zip_b
    zip3 = both_zips and zip_a[:3] == zip_b[:3]
    has_geo = street or state or zip5 or zip3
    score = (
        street * SCORE_SAME_STREET + employer * SCORE_SAME_EMPLOYER + state * SCORE_SAME_STATE + zip3 * SCORE_SAME_ZIP3
    )

    categories_a, categories_b = profile_a.occ_categories, profile_b.occ_categories
    if categories_a & categories_b:
        score += SCORE_SAME_OCC
    elif (categories_a and profile_b.retired) or (categories_b and profile_a.retired):
        score += SCORE_OCC_RETIRED

    middle = 0
    # The same words in another order (LAST, MIDDLE FIRST) name one person: their middle names are not compared.
    if filed_name_words(profile_a.name) != filed_name_words(profile_b.name):
        middle = _score_middle_names(profile_a.middle, profile_b.middle)
        if middle == BLOCKED:
            return BLOCKED
        score += middle

    rare_name = people_with_name <= RARE_NAME_PEOPLE
    if rare_name:
        score += SCORE_RARE_NAME
    if people_with_name <= VERY_RARE_NAME_PEOPLE:
        score += SCORE_VERY_RARE_BONUS
    no_employers = not profile_a.proof.employers and not profile_b.proof.employers
    if has_geo and rare_name and no_employers:
        score += SCORE_RETIRED_NO_EMP

    # With no shared place, a shared employer and a rare name add a little.
    if not has_geo and employer and rare_name:
        score += SCORE_RARE_EMPLOYER_OK
    return score
