"""One donor, one place, one spelling.

Each step takes the filings that agree on a key (the donor and where they are) and gives the fewer ones the
spelling the donor files most. The key always holds what makes the place the same: two real addresses never merge.
clean_addresses (pipeline.py) runs the steps in their order; align_houses and unify_units by donor key run after
matching (fec/matching/pipeline.py).
"""

from __future__ import annotations

import re
from functools import cache

import numpy as np
import pandas as pd
import zipcodes
from scourgify.address_constants import DIRECTIONAL_REPLACEMENTS, LONGHAND_STREET_TYPES, STREET_TYPE_ABBREVIATIONS

from fec.common.text import filled_text
from fec.vocabulary.tables import CONFIG_DIR, ordered_words, read_rows, words

_TYPE_TOKENS = words("type_tokens")


def read_address_words(kind: str) -> dict[str, str]:
    """Return the words of one kind of data/config/address_words.csv, each with its short form."""
    return {row["word"]: row["short"] for row in read_rows(CONFIG_DIR / "address_words.csv") if row["kind"] == kind}


# The ending of a number written as an ordinal, by its last two digits (11TH), else its last digit (21ST).
ORDINAL_ENDINGS = read_address_words("ordinal_ending")
# Any of these endings, in a regular expression: 78TH, 1ST.
ORDINAL_ENDING = "(?:" + "|".join(sorted(set(ORDINAL_ENDINGS.values()))) + ")"
# NORTH and N are one direction, written N.
_DIRECTIONS = {**DIRECTIONAL_REPLACEMENTS, **{short: short for short in DIRECTIONAL_REPLACEMENTS.values()}}
# Longest first, so that NE83 reads NE and 83, not N and E83.
_SHORT_DIRECTIONS = sorted(set(DIRECTIONAL_REPLACEMENTS.values()), key=len, reverse=True)
# SEVEN MILE and 7 MILE, FIFTH AVE and 5TH AVE, SAINT JAMES and ST JAMES.
_STREET_WORDS = {**read_address_words("number"), **read_address_words("ordinal"), **read_address_words("street_word")}


def _word_re(list_name: str) -> str:
    return r"\b(?:" + "|".join(ordered_words(list_name)) + r")\b\.?"


# Unit designators: APT, UNIT and #. A floor or building is not a unit (FL 3).
_UNIT_DESIGNATOR_RE = re.compile("#|" + _word_re("unit_designators"))
_FLOOR_RE = re.compile(_word_re("floor_words"))
_BUILDING_RE = re.compile(_word_re("building_words"))


def _read_text(df: pd.DataFrame, column: str) -> pd.Series:
    return filled_text(df[column])


def _build_key(df: pd.DataFrame, *parts: str | pd.Series) -> pd.Series:
    series = [_read_text(df, part) if isinstance(part, str) else part for part in parts]
    return series[0].str.cat(series[1:], sep="\x00")


def _find_most_filed(values: pd.Series, key: pd.Series, *, longest: bool = False) -> pd.DataFrame:
    counts = pd.DataFrame({"key": key, "value": values}).groupby(["key", "value"]).size().rename("n").reset_index()
    counts["length"] = counts["value"].str.len()
    # 1017 GREENTREE DR over 10 17 GREENTREE DR
    counts["split_number"] = counts["value"].str.match(r"^\d+ \d+\b")
    # 866 E 8TH ST over 866 E8TH ST: a letter glued to the number after it, however often it is filed
    counts["glued_letter"] = counts["value"].str.contains(r"\b[A-Z]+\d")
    order = ["key", "split_number", "glued_letter", *(("length", "n") if longest else ("n", "length"))]
    counts = counts.sort_values(order, ascending=[True, True, True, False, False])
    best = counts.drop_duplicates("key").set_index("key")
    best["spellings"] = counts.groupby("key").size()
    return best


def unify(df: pd.DataFrame, column: str, key: pd.Series, eligible: pd.Series, *, longest: bool = False) -> None:
    """Filings sharing a key take the spelling the donor files most."""
    values = _read_text(df, column)
    best = _find_most_filed(values[eligible], key[eligible], longest=longest)
    winner = key.map(best["value"].where(best["spellings"] > 1))
    change = eligible & winner.notna() & values.ne(winner)
    df.loc[change, column] = winner[change]


@cache
def zip_place(zipcode: str) -> tuple[str, tuple[str, ...]]:
    """Return the state of a ZIP and the cities USPS names for it, in USPS order."""
    found = zipcodes.matching(zipcode) if len(zipcode) == 5 and zipcode.isdigit() else []
    names = [name.upper() for record in found for name in (record["city"], *record.get("acceptable_cities", []))]
    return (found[0]["state"] if found else ""), tuple(dict.fromkeys(names))


def five_digit_zip(zipcode: str) -> str:
    """Return the first five digits of a filed ZIP or ZIP+4, with the leading zeros it lost put back."""
    digits = re.sub(r"\D", "", zipcode)
    if len(digits) <= 5:
        return digits.zfill(5)
    return digits.zfill(9)[:5]


def unify_state(df: pd.DataFrame) -> None:
    """One person's city under two states: the state filed less is a slip."""
    name, city, state = (_read_text(df, f"contributor_{field}") for field in ("name", "city", "state"))
    eligible = df["entity_type"].eq("INDIVIDUAL") & name.ne("") & city.ne("") & state.ne("")
    unify(df, "contributor_state", _build_key(df, name, city), eligible)


def settle_state_and_zip(df: pd.DataFrame) -> None:
    """Settle a ZIP of another state: the state is wrong when the city belongs to the ZIP, else the ZIP is."""
    zips, states, cities = (_read_text(df, f"contributor_{field}") for field in ("zip", "state", "city"))
    place = zips.map(zip_place)
    zip_state = place.str[0]
    conflict = zips.ne("") & states.ne("") & zip_state.ne("") & zip_state.ne(states)
    city_fits = pd.Series([city in names for city, (_, names) in zip(cities, place, strict=True)], index=df.index)
    df.loc[conflict & city_fits, "contributor_state"] = zip_state[conflict & city_fits]
    df.loc[conflict & ~city_fits, "contributor_zip"] = np.nan


def _read_long_types(tokens: list[str]) -> list[str]:
    return [token if token in _TYPE_TOKENS else LONGHAND_STREET_TYPES.get(token, token) for token in tokens]


def _join_words(tokens: list[str], *, types: bool) -> str:
    return " ".join(token for token in tokens if (token in _TYPE_TOKENS) == types)


def unify_street_types(df: pd.DataFrame) -> None:
    """103 STANTON takes the type of the same donor's 103 STANTON AVE."""
    street, name = _read_text(df, "contributor_street_1"), _read_text(df, "contributor_name")
    # 5 YANKEE HL and 5 YANKEE HILL RD are one street: a rare type is read in full
    tokens = street.str.findall(r"[A-Z0-9]+").map(_read_long_types)
    bare, types = tokens.apply(_join_words, types=False), tokens.apply(_join_words, types=True)
    key = _build_key(df, name, "contributor_city", "contributor_state", bare)
    # two different types at one bare street are two streets
    typed = types.ne("")
    kinds = types[typed].groupby(key[typed]).nunique()
    eligible = name.ne("") & street.ne("") & ~key.isin(kinds[kinds > 1].index)
    unify(df, "contributor_street_1", key, eligible, longest=True)


def unify_street_spacing(df: pd.DataFrame) -> None:
    """Spacing and punctuation only: 1 MAINST and 1 MAIN ST."""
    street, name = _read_text(df, "contributor_street_1"), _read_text(df, "contributor_name")
    squeezed = street.str.replace(r"[^A-Z0-9]", "", regex=True)
    key = _build_key(df, name, "contributor_city", "contributor_state", squeezed)
    unify(df, "contributor_street_1", key, name.ne("") & street.ne(""))


def unit_core(unit: str) -> str:
    """Return the bare id of a unit; a floor or a building keeps its kind."""
    text = _UNIT_DESIGNATOR_RE.sub("|", str(unit).upper())
    text = _FLOOR_RE.sub("|FLOOR|", _BUILDING_RE.sub("|BUILDING|", text))
    parts = (re.sub(r"[^A-Z0-9]", "", piece) for piece in text.split("|"))
    return " ".join(part for part in parts if part)


def unify_units(df: pd.DataFrame, donor: str = "contributor_name") -> None:
    """APT 4, UNIT 4 and # 4 at one street are one unit."""
    unit = _read_text(df, "contributor_street_2")
    core = unit.map(unit_core)
    people = df["entity_type"].eq("INDIVIDUAL") & _read_text(df, donor).ne("")
    eligible = people & _read_text(df, "contributor_street_1").ne("") & core.ne("")
    place = ("contributor_street_1", "contributor_city", "contributor_state", "contributor_zip")
    if donor == "donor_key":
        place = ("contributor_street_1", "contributor_zip")
    unify(df, "contributor_street_2", _build_key(df, donor, *place, core), eligible & unit.ne(""))


def house_number(street: str) -> str:
    """Return the house number a street starts with (6620 of 6620 N 24TH ST), or "" when it has none."""
    parts = street.split(maxsplit=1)
    if street.isdigit() or (len(parts) == 2 and parts[0][:1].isdigit()):
        return parts[0]  # a number filed alone is a house whose street was left out
    return ""


def _read_street_word(word: str) -> list[str]:
    for direction in _SHORT_DIRECTIONS:
        number = word.removeprefix(direction)
        if number != word and number.isdigit():
            return [direction, number]  # W78 is W 78
    word = _STREET_WORDS.get(word, word)
    ordinal = re.fullmatch(rf"(\d+){ORDINAL_ENDING}", word)
    if ordinal:
        return [ordinal.group(1)]  # 78TH and 78
    return [STREET_TYPE_ABBREVIATIONS.get(word, word)]  # CIRCLE and CIR


def street_reading(street: str) -> str:
    """Read a street without its house number so that two spellings of one street read the same.

    6620 24TH ST N and 6620 N 24TH ST, 7904 SEVEN MILE LN and 7904 7 MILE LN, 230 W78 ST and 230 W 78TH ST.
    The directions are kept, only their place is set aside: E and W, or a direction filed in one spelling only,
    still read as two streets. A street named by directions and types alone (SOUTH PKWY) keeps its order.
    """
    read = [piece for word in street.split()[1:] for piece in _read_street_word(word)]
    name = [word for word in read if word not in _DIRECTIONS]
    if not name:
        return " ".join(read)
    directions = sorted(_DIRECTIONS[word] for word in read if word in _DIRECTIONS)
    return " ".join(name) + " | " + " ".join(directions)


def fill_number_only_streets(df: pd.DataFrame) -> None:
    """Give a house number filed alone (2655) the one street its donor files at that number in that ZIP.

    Runs after matching, by donor key, so it cannot change who a donor is. With no such street, or two, the number
    stays as filed and is listed in house_spellings.csv (the owner, 2026-12-15).
    """
    donor, zips = _read_text(df, "donor_key"), _read_text(df, "contributor_zip")
    street = _read_text(df, "contributor_street_1")
    people = df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed") & zips.ne("")
    alone = people & street.str.isdigit()
    named = people & ~street.str.isdigit() & street.ne("")
    house = street.map(house_number)
    key = donor + "|" + zips + "|" + house
    streets = pd.DataFrame({"key": key[named], "street": street[named]}).drop_duplicates()
    one_street = streets[~streets["key"].duplicated(keep=False)].set_index("key")["street"]
    found = key.map(one_street)
    fill = alone & found.notna()
    df.loc[fill, "contributor_street_1"] = found[fill]


def align_houses(df: pd.DataFrame) -> None:
    """One donor's spellings of one house, in one ZIP, take the spelling the donor files most.

    Runs after matching, by donor key, so it cannot change who a donor is. Only spellings that read the same
    (street_reading) join; any other two streets at one house number of one donor are listed by geocode.py in
    data/reports/house_spellings.csv for a reviewed row of address_rules.csv.
    """
    street = _read_text(df, "contributor_street_1")
    readings = {text: street_reading(text) for text in street.unique()}
    house = street.map(house_number)
    eligible = (
        df["entity_type"].eq("INDIVIDUAL")
        & _read_text(df, "donor_key").ne("")
        & _read_text(df, "contributor_zip").ne("")
        & house.ne("")
    )
    key = _build_key(df, "donor_key", "contributor_zip", house, street.map(readings))
    unify(df, "contributor_street_1", key, eligible)


def align_place(df: pd.DataFrame) -> None:
    """Align the place of one donor's street: a blank ZIP or state is filled, the city is the one filed most."""
    name, street = _read_text(df, "contributor_name"), _read_text(df, "contributor_street_1")
    people = df["entity_type"].eq("INDIVIDUAL") & name.ne("")
    home, at_home = _build_key(df, name, street), people & street.ne("")
    _fill_blank(df, "contributor_zip", _build_key(df, home, "contributor_city", "contributor_state"), at_home)
    _set_city_most_filed(df, home, at_home)
    _fill_blank(df, "contributor_state", _build_key(df, home, "contributor_city", "contributor_zip"), at_home)


def settle_zip_by_city(df: pd.DataFrame) -> None:
    """One donor's house filed under one city and two ZIPs: a ZIP that is no USPS ZIP of the city is a slip.

    The key is the filed name, street, city and state. A ZIP that USPS does not give the city takes the one ZIP of
    the same house that it does, when that ZIP is filed as often or more (BEVERLY HILLS 90310 once beside 90210 29
    times). Two ZIPs that both belong to the city, or two cities, stay as filed and are listed in
    house_spellings.csv (the owner, 2026-12-15).
    """
    name, street, city, zips = (_read_text(df, f"contributor_{field}") for field in ("name", "street_1", "city", "zip"))
    people = df["entity_type"].eq("INDIVIDUAL") & name.ne("") & street.ne("") & city.ne("") & zips.ne("")
    in_city = pd.Series([town in zip_place(code)[1] for town, code in zip(city, zips, strict=True)], index=df.index)
    key = _build_key(df, name, street, city, "contributor_state")
    right = _one_zip_per_key(key, zips, people & in_city)
    counts = pd.DataFrame({"key": key[people], "zip": zips[people]}).value_counts()
    right_zip = key.map(right)
    slip = people & ~in_city & right_zip.notna()
    filed_right = _count_of(counts, [key, right_zip.fillna("")])
    filed_slip = _count_of(counts, [key, zips])
    settle = slip & (filed_right >= filed_slip)
    df.loc[settle, "contributor_zip"] = right_zip[settle]


def _one_zip_per_key(key: pd.Series, zips: pd.Series, eligible: pd.Series) -> pd.Series:
    # The ZIP of each key that has exactly one among the eligible filings.
    choices = pd.DataFrame({"key": key[eligible], "zip": zips[eligible]}).drop_duplicates()
    return choices[~choices["key"].duplicated(keep=False)].set_index("key")["zip"]


def _set_city_most_filed(df: pd.DataFrame, key: pd.Series, eligible: pd.Series) -> None:
    cities, zips = _read_text(df, "contributor_city"), _read_text(df, "contributor_zip")
    named = eligible & cities.ne("")
    counts = pd.DataFrame({"key": key[named], "city": cities[named]}).value_counts()
    best = _find_most_filed(cities[named], key[named])
    top_city, top_count = key.map(best["value"]), key.map(best["n"])
    filed = _count_of(counts, [key, cities])
    fewer = eligible & top_city.notna() & cities.ne(top_city) & (cities.eq("") | (filed < top_count))
    # a city nobody else files with that ZIP is no better than the one filed: it stays
    pairs = pd.DataFrame({"key": key, "city": cities, "zip": zips})[cities.ne("") & zips.ne("")]
    everyone, own = pairs.groupby(["city", "zip"]).size(), pairs.groupby(["key", "city", "zip"]).size()
    top_city_text = top_city.fillna("")
    others = _count_of(everyone, [top_city_text, zips]) - _count_of(own, [key, top_city_text, zips])
    keep = cities.ne("") & zips.ne("") & others.eq(0)
    df.loc[fewer & ~keep, "contributor_city"] = top_city[fewer & ~keep]


def _count_of(counts: pd.Series, columns: list[pd.Series]) -> pd.Series:
    # The count each row's values have in counts (indexed by those values), 0 where they have none.
    found = counts.reindex(pd.MultiIndex.from_arrays(columns)).fillna(0).to_numpy()
    return pd.Series(found, index=columns[0].index)


def _fill_blank(df: pd.DataFrame, column: str, key: pd.Series, eligible: pd.Series) -> None:
    values = _read_text(df, column)
    # a key with a blank part says nothing
    whole_key = ~key.str.contains("\x00\x00|\x00$", regex=True)
    known = eligible & values.ne("") & whole_key
    if column == "contributor_zip":
        known &= values.str.fullmatch(r"\d{5}") & values.ne("00000")
    choices = pd.DataFrame({"key": key[known], "value": values[known]}).drop_duplicates()
    choices = choices[~choices["key"].duplicated(keep=False)].set_index("key")["value"]
    fill = eligible & values.eq("") & key.map(choices).notna() & whole_key
    df.loc[fill, column] = key.map(choices)[fill]
