"""How many people in the United States carry a name, from the Census Bureau's name tables.

The count does not depend on who else files in this data, so a pull that brings a namesake cannot turn a rare
name into a common one. Sources (data/reference): the surnames of the 2010 Census, every surname held by 100
people or more, https://www.census.gov/topics/population/genealogy/data/2010_surnames.html ; the first names of
the 1990 Census, the share of men or of women with each name,
https://www.census.gov/topics/population/genealogy/data/1990_census/1990_census_namefiles.html
"""

from fec.common.files import read_rows
from fec.common.settings import CENSUS_FIRST_NAMES_CSV, CENSUS_SURNAMES_CSV

# The surname table lists every surname held by 100 people or more: one it lacks is held by fewer.
PEOPLE_WITH_UNLISTED_SURNAME = 50

_SURNAME_PEOPLE = {row["surname"]: int(row["people"]) for row in read_rows(CENSUS_SURNAMES_CSV)}
_FIRST_NAME_SHARE = {row["first_name"]: float(row["share"]) for row in read_rows(CENSUS_FIRST_NAMES_CSV)}
# A first name the table lacks is rarer than the rarest it lists.
_UNLISTED_FIRST_NAME_SHARE = min(_FIRST_NAME_SHARE.values())


def people_with_name(norm_name: str) -> float:
    """Return the expected number of people in the United States with this LAST|FIRST name."""
    last, _, first = norm_name.partition("|")
    surname_people = _SURNAME_PEOPLE.get(last.replace(" ", "").replace("-", ""), PEOPLE_WITH_UNLISTED_SURNAME)
    return surname_people * _FIRST_NAME_SHARE.get(first, _UNLISTED_FIRST_NAME_SHARE)
