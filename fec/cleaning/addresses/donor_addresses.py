"""One donor, one house, one spelling: the address pass by donor key, after matching.

Before matching each filing's address is read alone (pipeline.py); nothing there compares two filings. Here, once
donors are known, one pass (align_donor_addresses) gives each donor's filings of one house one spelling. Every key
starts with the donor key, so this pass cannot change who a donor is. Steps, in order:
    1. ZIP by city      a ZIP left blank, or one USPS does not give the filed city, takes (with its state) the one
                        ZIP of the city that the donor files at the same house, when filed as often or more
    2. street spelling  the spellings of one street that read the same (street_reading) take the one filed most
    3. street type      a street filed without its type takes the donor's one typed street of that name
    4. number alone     a house number filed alone (2655) takes the donor's one street at that number
    5. unit             APT 4, UNIT 4 and # 4 at one street are one unit, written as filed most
    6. city             the city filed most at the house, a USPS city of the ZIP before any other, the longer at a
                        tie (PIKESVILLE over BALTIMORE 4 to 4); also where none was filed
Two streets that do not read alike (E and W, another type, another name) are never joined: geocode.py lists them in
address_review.csv, and a reviewed address rule decides.
"""

from __future__ import annotations

import re

import pandas as pd
from scourgify.address_constants import DIRECTIONAL_REPLACEMENTS, LONGHAND_STREET_TYPES, STREET_TYPE_ABBREVIATIONS

from fec.cleaning.addresses.standard_form import ORDINAL_ENDING, city_is_in_zip
from fec.common.places import is_abroad
from fec.common.text import filled_text
from fec.common.words import ordered_words, word_map, words

# The common street types: a street filed without one of these is the same street filed with it.
_TYPE_TOKENS = words("type_tokens")
# NORTH and N are one direction, written N.
_DIRECTIONS = {**DIRECTIONAL_REPLACEMENTS, **{short: short for short in DIRECTIONAL_REPLACEMENTS.values()}}
# Longest first, so that NE83 reads NE and 83, not N and E83.
_SHORT_DIRECTIONS = sorted(set(DIRECTIONAL_REPLACEMENTS.values()), key=len, reverse=True)
# SEVEN MILE and 7 MILE, FIFTH AVE and 5TH AVE, SAINT JAMES and ST JAMES.
_STREET_WORDS = {**word_map("address_number"), **word_map("address_ordinal"), **word_map("address_street_word")}


def _word_re(list_name: str) -> str:
    return r"\b(?:" + "|".join(ordered_words(list_name)) + r")\b\.?"


# Unit designators: APT, UNIT and #. A floor or building is not a unit (FL 3).
_UNIT_DESIGNATOR_RE = re.compile("#|" + _word_re("unit_designators"))
_FLOOR_RE = re.compile(_word_re("floor_words"))
_BUILDING_RE = re.compile(_word_re("building_words"))


def house_number(street: str) -> str:
    """Return the house number a street starts with (6620 of 6620 N 24TH ST), or "" when it has none."""
    parts = street.split(maxsplit=1)
    if street.isdigit() or (len(parts) == 2 and parts[0][:1].isdigit()):
        return parts[0]  # a number filed alone is a house whose street was left out
    return ""


def _read_street_word(word: str) -> list[str]:
    for direction in _SHORT_DIRECTIONS:
        rest = word.removeprefix(direction)
        if rest != word and rest[:1].isdigit():
            return [direction, *_read_street_word(rest)]  # W78 is W 78, E8TH is E 8TH
    word = _STREET_WORDS.get(word, word)
    ordinal = re.fullmatch(rf"(\d+){ORDINAL_ENDING}", word)
    if ordinal:
        return [ordinal.group(1)]  # 78TH and 78
    return [STREET_TYPE_ABBREVIATIONS.get(word, word)]  # CIRCLE and CIR


def street_reading(street: str, *, with_type: bool = True) -> str:
    """Read a street so that two spellings of one street at one house read the same.

    6620 24TH ST N and 6620 N 24TH ST, 7904 SEVEN MILE LN and 7904 7 MILE LANE, 230 W78 ST and 230 W 78TH ST.
    The house number is the first word, read without punctuation (35-11 and 3511), and stays apart from the street
    name: 200 E 83RD ST and 2008 E 3RD ST are two houses, and so are 533 48TH AVE and 5 33 48TH AVE. A letter
    written after the number is read as the street's first word, so 25A HANOVER RD and 25 A HANOVER RD read the
    same. The street words are read without spaces or punctuation, each street type in full: 2108 SAWMILL CT and
    2108 SAW MILL CT (a short type glued to a word, 2425 LST NW, stays apart). The directions are kept, only their
    place is set aside: E and W, or a direction filed in one spelling only, still read as two streets; NW and N W
    read the same. with_type=False leaves out a common street type ending the street (103 STANTON and 103 STANTON
    AVE).
    """
    first_word, *filed_words = street.split()
    number = re.sub(r"[^A-Z0-9]", "", first_word)
    digits = re.match(r"\d*", number).group()
    letter_after_number = number[len(digits) :]
    read = [piece for word in filed_words for piece in _read_street_word(word)]
    name_words = [word for word in read if word not in _DIRECTIONS]
    if not with_type and name_words and name_words[-1] in _TYPE_TOKENS:
        name_words = name_words[:-1]
    # Each type word in full, so that a word glued to it reads the same: SAW MILL CT and SAWMILL CT.
    name = "".join([letter_after_number, *(LONGHAND_STREET_TYPES.get(word, word) for word in name_words)])
    directions = "".join(sorted(_DIRECTIONS[word] for word in read if word in _DIRECTIONS))
    return digits + " " + re.sub(r"[^A-Z0-9]", "", name) + " | " + directions


def unit_core(unit: str) -> str:
    """Return the bare id of a unit; a floor or a building keeps its kind."""
    text = _UNIT_DESIGNATOR_RE.sub("|", str(unit).upper())
    text = _FLOOR_RE.sub("|FLOOR|", _BUILDING_RE.sub("|BUILDING|", text))
    parts = (re.sub(r"[^A-Z0-9]", "", piece) for piece in text.split("|"))
    return " ".join(part for part in parts if part)


def align_donor_addresses(df: pd.DataFrame) -> None:
    """Give each donor's filings of one house one spelling (the steps of this module's docstring)."""
    donor = filled_text(df["donor_key"])
    home = donor.ne("") & ~is_abroad(df)
    _settle_zip_by_city(df, donor, home)
    _align_streets(df, donor, home)
    street, zips = filled_text(df["contributor_street_1"]), filled_text(df["contributor_zip"])
    unit = filled_text(df["contributor_street_2"])
    core = unit.map(unit_core)
    has_unit = home & street.ne("") & zips.ne("") & core.ne("")
    _take_most_filed(df, "contributor_street_2", donor + "|" + zips + "|" + street + "|" + core, has_unit)
    house = _house_key(donor + "|" + zips + "|", street)
    in_city = _is_city_of_zip(filled_text(df["contributor_city"]), zips)
    _take_most_filed(df, "contributor_city", house, home & house.ne(""), preferred=in_city)


def _is_city_of_zip(city: pd.Series, zips: pd.Series) -> pd.Series:
    return pd.Series([city_is_in_zip(town, code) for town, code in zip(city, zips, strict=True)], index=city.index)


def _house_key(place: pd.Series, street: pd.Series) -> pd.Series:
    # The place (donor and ZIP, or donor and city) and the street of each filing, read by street_reading when it
    # has a house number (PO BOX 940 as filed); empty where the place or the street is missing, or the number was
    # filed alone.
    readings = {text: street_reading(text) if house_number(text) else text for text in street.unique()}
    key = place + "|" + street.map(readings)
    return key.where(~place.str.contains("||", regex=False) & street.ne("") & ~street.str.isdigit(), "")


def _settle_zip_by_city(df: pd.DataFrame, donor: pd.Series, home: pd.Series) -> None:
    # BEVERLY HILLS 90310 once beside 90210 29 times: 90310 is no ZIP of the city. Two ZIPs of the city stay. The
    # state comes with the ZIP: AVENTURA, NJ 07094 once beside AVENTURA, FL 33160.
    city, state, zips = (filled_text(df[f"contributor_{field}"]) for field in ("city", "state", "zip"))
    house = _house_key(donor + "|" + city + "|", filled_text(df["contributor_street_1"]))
    filed = home & house.ne("")
    in_city = _is_city_of_zip(city, zips)
    place = zips + "|" + state
    right_place = _the_one_value(house, place, filed & in_city)
    counts = pd.DataFrame({"house": house, "place": place})[filed].value_counts()
    filed_right = _count_of(counts, house, right_place.fillna(""))
    filed_here = _count_of(counts, house, place)
    settle = filed & ~in_city & right_place.notna() & (zips.eq("") | (filed_right >= filed_here))
    right_zip, right_state = right_place.str.split("|").str[0], right_place.str.split("|").str[1]
    df.loc[settle, "contributor_zip"] = right_zip[settle]
    df.loc[settle, "contributor_state"] = right_state[settle]


def _align_streets(df: pd.DataFrame, donor: pd.Series, home: pd.Series) -> None:
    zips = filled_text(df["contributor_zip"])
    at_zip = donor + "|" + zips + "|"
    street = filled_text(df["contributor_street_1"])
    house = _house_key(at_zip, street)
    _take_most_filed(df, "contributor_street_1", house, home & house.ne(""))
    # 103 STANTON takes the type of the same donor's 103 STANTON AVE; beside AVE and ST it stays as filed.
    street = filled_text(df["contributor_street_1"])
    named = home & _house_key(at_zip, street).ne("") & street.map(house_number).ne("")
    readings = {text: street_reading(text) for text in street[named].unique()}
    typeless_readings = {text: street_reading(text, with_type=False) for text in street[named].unique()}
    typeless = at_zip + street.map(typeless_readings).fillna("")
    typed = named & street.map(readings).ne(street.map(typeless_readings))
    typed_street = _the_one_value(typeless, street, typed)
    fill = named & ~typed & typed_street.notna()
    df.loc[fill, "contributor_street_1"] = typed_street[fill]
    # A house number filed alone (2655) takes the donor's one street at that number in that ZIP.
    street = filled_text(df["contributor_street_1"])
    at_number = at_zip + street.map(house_number)
    one_street = _the_one_value(at_number, street, named)
    alone = home & zips.ne("") & street.str.isdigit() & one_street.notna()
    df.loc[alone, "contributor_street_1"] = one_street[alone]


def _the_one_value(key: pd.Series, values: pd.Series, among: pd.Series) -> pd.Series:
    # For each row, the value its key has among the rows of among when it has exactly one; else NaN.
    choices = pd.DataFrame({"key": key[among], "value": values[among]}).drop_duplicates()
    one = choices[~choices["key"].duplicated(keep=False)].set_index("key")["value"]
    return key.map(one)


def _count_of(counts: pd.Series, key: pd.Series, values: pd.Series) -> pd.Series:
    # The number of filings of each row's (key, value) in counts, 0 where there are none.
    found = counts.reindex(pd.MultiIndex.from_arrays([key, values])).fillna(0).to_numpy()
    return pd.Series(found, index=key.index)


def _take_most_filed(
    df: pd.DataFrame, column: str, key: pd.Series, eligible: pd.Series, preferred: pd.Series | None = None
) -> None:
    """Filings sharing a key take the spelling filed most among them, the longer at a tie; a blank cell takes it too.

    A spelling of a preferred filing (a city USPS gives the ZIP) comes before any other, however often filed.
    """
    values = filled_text(df[column])
    filed = eligible & values.ne("")
    if preferred is None:
        preferred = pd.Series(False, index=df.index)
    counts = pd.DataFrame({"key": key, "value": values, "preferred": preferred})[filed]
    counts = counts.value_counts().rename("n").reset_index()
    counts["length"] = counts["value"].str.len()
    # 866 E 8TH ST over 866 E8TH ST: a letter glued to the number after it, however often it is filed
    counts["glued_letter"] = counts["value"].str.contains(r"\b[A-Z]+\d")
    # At a tie in count the longer spelling wins (NEWTON CENTER over NEWTON), then the first in alphabetical order,
    # so the result does not depend on the row order.
    order = ["key", "preferred", "glued_letter", "n", "length", "value"]
    counts = counts.sort_values(order, ascending=[True, False, True, False, False, True])
    best = counts.drop_duplicates("key").set_index("key")["value"]
    winner = key.map(best)
    change = eligible & winner.notna() & values.ne(winner)
    df.loc[change, column] = winner[change]
