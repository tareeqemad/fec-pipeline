"""Clean each filed address, then align each donor's addresses."""

import logging
import re
from functools import cache
from typing import NamedTuple

import pandas as pd
import usaddress
import zipcodes
from scourgify.address_constants import (
    CITY_ABBREVIATIONS,
    DIRECTIONAL_REPLACEMENTS,
    LONGHAND_STREET_TYPES,
    OCCUPANCY_TYPE_ABBREVIATIONS,
    STREET_TYPE_ABBREVIATIONS,
)

from fec.shared import filing_columns, rules, text_tools, word_lists

logger = logging.getLogger(__name__)

# Unit words and the USPS short form of each.
_UNIT_TYPES = {**OCCUPANCY_TYPE_ABBREVIATIONS, **word_lists.get_word_map("address_unit")}
_UNIT_TYPES |= {short: short for short in OCCUPANCY_TYPE_ABBREVIATIONS.values()}
# USPS Publication 28: these designators stand without an id.
_NEEDS_NO_ID = word_lists.get_words("needs_no_id")
# The USPS short forms of street types: ST, AVE, RD.
_STREET_TYPES = frozenset(STREET_TYPE_ABBREVIATIONS.values())
_NUMBERED_ROAD_TYPES = word_lists.get_words("numbered_road_types")
_NAME_WORDS_READ_AS_TYPES = word_lists.get_words("name_words_read_as_types")
_TYPE_TOKENS = word_lists.get_words("type_tokens")
_NOT_A_STREET = word_lists.MISSING_VALUES | word_lists.get_words("not_a_street")
_NUMBERS = word_lists.get_word_map("address_number")
_ORDINALS = word_lists.get_word_map("address_ordinal")
_ORDINAL_ENDINGS = word_lists.get_word_map("address_ordinal_ending")
_STREET_WORDS = {**_NUMBERS, **_ORDINALS, **word_lists.get_word_map("address_street_word")}
# NORTH and N are one direction, written N.
_DIRECTIONS = {**DIRECTIONAL_REPLACEMENTS, **{short: short for short in DIRECTIONAL_REPLACEMENTS.values()}}
_SHORT_DIRECTIONS = sorted(set(DIRECTIONAL_REPLACEMENTS.values()), key=len, reverse=True)
# Filed cities a reviewed row writes as a ZIP city.
_CITY_SPELLINGS = word_lists.get_word_map("city_spellings")
_CITY_WORD_VOWELS = word_lists.get_words("city_word_vowels")
# The country written after the city in a street box.
_COUNTRY_WORDS = word_lists.get_words("country_words")

# A unit word and a care-of word, for the patterns.
_UNIT_FIRST = "(?:" + "|".join(re.escape(word) for word in _UNIT_TYPES if word != "#") + ")"
_CARE_OF = "(?:" + "|".join(map(re.escape, word_lists.get_ordered_words("care_of_words"))) + r")\b"
_PO_BOX_RE = re.compile(
    r"^(?:" + "|".join(word_lists.get_ordered_words("po_box_patterns")) + r")(?: ?BOX)? ?#? ?(\w*\d\w*|[A-Z])$"
)
_UNIT_DESIGNATOR_RE = re.compile(r"#|\b(?:" + "|".join(word_lists.get_ordered_words("unit_designators")) + r")\b\.?")
# Letters glued to a number: W78.
_GLUED_LETTER_RE = re.compile(r"\b[A-Z]+\d")
_NOT_A_LETTER_OR_DIGIT_RE = re.compile(r"[^A-Z0-9]")

# The place is looked for after this many street words.
_MIN_STREET_WORDS = 3
# A state and these digits start a ZIP.
_SHORTEST_ZIP_START = 3
# ZIPs below this one are not assigned.
_LOWEST_ZIP = "00501"
# A street box naming the donor is cleared.
_SHORTEST_STREET_NAME = 3

# The text columns a fix row matches, read in capitals.
_MATCH_TEXT = ("match_street", "match_state", "match_zip", "match_unit")
# The address columns a fix row writes.
_FIXED = dict(zip(("street", "unit", "city", "state", "zip"), filing_columns.ADDRESS_COLUMNS, strict=True))


# The street and unit one filed line holds.
class _Line(NamedTuple):
    street: str
    unit: str


# Read the fix rows of address_rules.csv.
def build_address_fixes(rows: list[dict]) -> list[dict]:
    invalid = [row["where"] for row in rows if row["unit"] == rules.CLEAR and not row["match_unit"]]
    if invalid:
        raise ValueError(f"{', '.join(invalid)} clears a unit it does not name")
    return [row | {column: row[column].upper() for column in _MATCH_TEXT} for row in rows]


# Mark filings abroad, then clean every US address.
def clean_addresses(df: pd.DataFrame, address_fixes: list[dict], abroad_filings: frozenset[str]) -> None:
    abroad = _mark_abroad(df, abroad_filings)
    home = df.loc[~abroad]
    _clear_non_street(home)
    _standardize_addresses(home)
    apply_address_rules(home, address_fixes)
    columns = list(filing_columns.ADDRESS_COLUMNS)
    df.loc[home.index, columns] = home[columns]


# Give filings abroad the state ZZ and no ZIP.
def _mark_abroad(df: pd.DataFrame, abroad_filings: frozenset[str]) -> pd.Series:
    abroad = filing_columns.is_abroad(df) | df["sub_id"].isin(abroad_filings)
    df.loc[abroad, "contributor_state"] = word_lists.ABROAD_STATE_CODE
    df.loc[abroad, "contributor_zip"] = ""
    return abroad


# Clear address boxes holding only a name or placeholder.
def _clear_non_street(df: pd.DataFrame) -> None:
    street = text_tools.uppercase_series(df["contributor_street_1"]).map(_strip_punctuation)
    unit = text_tools.uppercase_series(df["contributor_street_2"]).map(_strip_punctuation)
    first, last = (text_tools.uppercase_series(df[f"contributor_{box}_name"]) for box in ("first", "last"))
    is_name = (
        (street.eq(first) & first.str.len().ge(_SHORTEST_STREET_NAME))
        | (street.eq(last) & last.str.len().ge(_SHORTEST_STREET_NAME))
        | street.eq(first + " " + last)
        | street.eq(last + " " + first)
    )
    df.loc[is_name | street.isin(_NOT_A_STREET), "contributor_street_1"] = ""
    df.loc[unit.isin(_NOT_A_STREET), "contributor_street_2"] = ""
    df.loc[df["contributor_city"].isin(word_lists.MISSING_VALUES), "contributor_city"] = ""


# Rewrite every address in its standard form.
def _standardize_addresses(df: pd.DataFrame) -> None:
    filed = df[list(filing_columns.ADDRESS_COLUMNS)].apply(text_tools.uppercase_series)
    distinct = filed.drop_duplicates()
    standard = {address: _standardize_address(*address) for address in distinct.itertuples(index=False, name=None)}
    after = pd.DataFrame([standard[address] for address in filed.itertuples(index=False, name=None)], index=filed.index)
    df[list(filing_columns.ADDRESS_COLUMNS)] = after.set_axis(filing_columns.ADDRESS_COLUMNS, axis=1)


# Return the standard street, city, state and ZIP5.
def _standardize_address(street_1: str, street_2: str, city: str, state: str, zipcode: str) -> tuple[str, ...]:
    five = get_five_digit_zip(zipcode)
    town = _standardize_city(city, five)
    zip_state = _look_up_zip(five)[0]
    if zip_state and state and zip_state != state:
        if _is_city_in_zip(town, five):
            state = zip_state
        else:
            five = ""
    return (*_standardize_street(street_1, street_2, town, state, five), town, state, five)


# Return an office's standard address; abroad keeps its postal code.
def standardize_office_address(street: str, city: str, state: str, zipcode: str) -> tuple[str, ...]:
    if state in word_lists.US_STATES:
        return _standardize_address(street, "", city, state, zipcode)
    town = _spell_out_city(city)
    return (*_standardize_street(street, "", town, state, ""), town, state, zipcode)


# Replace periods, commas and semicolons with single spaces.
@cache
def _strip_punctuation(text: str) -> str:
    return " ".join(re.sub(r"[.,;]", " ", text).split())


# Return a filed ZIP's five digits, or empty if unassigned.
def get_five_digit_zip(zipcode: str) -> str:
    if re.search(r"[A-Za-z]", zipcode):
        return ""
    digits = re.sub(r"\D", "", zipcode)
    five = digits.zfill(5) if len(digits) <= 5 else digits.zfill(9)[:5]
    return five if five >= _LOWEST_ZIP else ""


# Return the city in full, read through its ZIP.
def _standardize_city(city: str, zipcode: str) -> str:
    full = _spell_out_city(city)
    zip_names = [_spell_out_city(name) for name in _look_up_zip(zipcode)[1]]
    if _CITY_SPELLINGS.get(full) in zip_names:
        return _CITY_SPELLINGS[full]
    letters = text_tools.keep_letters(full)
    return next((name for name in zip_names if text_tools.keep_letters(name) == letters), full)


# Write a city's short words in full.
def _spell_out_city(city: str) -> str:
    city_words = [CITY_ABBREVIATIONS.get(word, word) for word in _strip_punctuation(city).split()]
    if len(city_words) > 1 and not set(city_words[-1]) & _CITY_WORD_VOWELS:
        city_words[-1] = LONGHAND_STREET_TYPES.get(city_words[-1], city_words[-1])
    return " ".join(city_words)


# Return a ZIP's state and its USPS cities.
@cache
def _look_up_zip(zipcode: str) -> tuple[str, tuple[str, ...]]:
    record = _read_zip_records().get(zipcode)
    if record is None:
        return "", ()
    names = [name.upper() for name in (record["city"], *record["acceptable_cities"])]
    return record["state"], tuple(dict.fromkeys(names))


# Map every ZIP to its one USPS record.
@cache
def _read_zip_records() -> dict[str, dict]:
    return {record["zip_code"]: record for record in zipcodes.list_all()}


# Say whether USPS names this city for a ZIP.
def _is_city_in_zip(city: str, zipcode: str) -> bool:
    return city in _get_zip_city_names(zipcode)


# Return the standard city names of a ZIP.
@cache
def _get_zip_city_names(zipcode: str) -> frozenset[str]:
    return frozenset(_standardize_city(name, zipcode) for name in _look_up_zip(zipcode)[1])


# Return the two street lines in standard form.
def _standardize_street(street_1: str, street_2: str, city: str, state: str, zipcode: str) -> tuple[str, str]:
    if street_2 and city and _repeats_the_place(_strip_punctuation(street_2), city, state, zipcode):
        street_2 = ""
    street_words = _drop_place_after_street(street_1, city, state, zipcode)
    street_1 = re.sub(r"^BOX (?=\d+$)", "PO BOX ", " ".join(street_words))
    first, second = _parse_line(street_1), _parse_line(street_2)
    if first is not None and not first.street and first.unit and not _has_unit_word(street_1):
        first = None
    if first is None and second is not None and second.street and re.match(_CARE_OF, street_1):
        return second
    one = first if first is not None else _Line(street_1, "")
    two = second if second is not None else _read_second_line(street_2)
    return _combine_lines(one, two)


# Keep distinct streets and remove repeated units.
def _combine_lines(one: _Line, two: _Line) -> tuple[str, str]:
    if one.street and two.street and one.street != two.street:
        return one.street, " ".join(filter(None, (one.unit, two.street, two.unit)))
    units = dict.fromkeys((one.unit, two.unit))
    return one.street or two.street, " ".join(filter(None, units))


# Say whether a text holds a unit word.
def _has_unit_word(text: str) -> bool:
    return any(word in _UNIT_TYPES for word in _strip_punctuation(text).replace("#", " # ").split())


# Say whether a text only repeats the city or state.
def _repeats_the_place(text: str, city: str, state: str, zipcode: str) -> bool:
    if _is_unit_with_id(text, state, zipcode):
        return False
    text_words = [word for word in re.sub(r"[#\d]", " ", text).split() if word not in _COUNTRY_WORDS and word != state]
    rest = " ".join(text_words)
    if not rest:
        return bool(re.sub(r"[#\d ]", "", text))
    return text_tools.keep_letters(rest) == text_tools.keep_letters(city)


# Say whether a text is a unit with its id.
def _is_unit_with_id(text: str, state: str, zipcode: str) -> bool:
    text_words = text.split()
    if len(text_words) != 2 or text_words[0] not in _UNIT_TYPES or text_words[0] == "#":
        return False
    if not any(char.isdigit() for char in text_words[1]):
        return False
    return not (
        text_words[0] == state and len(text_words[1]) >= _SHORTEST_ZIP_START and zipcode.startswith(text_words[1])
    )


# Drop the city or state written after the street.
def _drop_place_after_street(line: str, city: str, state: str, zipcode: str) -> list[str]:
    street_words = _strip_punctuation(line).split()
    places = {city, f"{city} {state}", f"{city} {state} {zipcode}", f"{city} {zipcode}"}
    for place_start in range(_MIN_STREET_WORDS, len(street_words)):
        if city and " ".join(street_words[place_start:]) in places:
            return street_words[:place_start]
    return street_words


# Return the street and unit of one filed line.
@cache
def _parse_line(line: str) -> _Line | None:
    text = _strip_punctuation(line)
    if "@" in text:
        return _Line("", "")
    text = _strip_line_extras(text)
    if not text:
        return _Line("", "")
    if box := _PO_BOX_RE.match(text):
        return _Line(f"PO BOX {box.group(1)}", "")
    text, hash_sign, after_hash = text.partition("#")
    tagged = usaddress.parse(text)
    cut = _find_street_end(tagged)
    street_words, unit_words = tagged[:cut], tagged[cut:]
    if any(not label.startswith(("Occupancy", "Subaddress")) for _, label in unit_words):
        return None
    street = _build_street(street_words)
    if street is None:
        return None
    unit = _build_unit(" ".join([*(word for word, _ in unit_words), hash_sign + after_hash]))
    if street and unit and not any(label == "AddressNumber" for _, label in street_words):
        return None
    return _Line(street, unit) if street or unit else None


# Drop a mail recipient and repeated place from a line.
def _strip_line_extras(text: str) -> str:
    text = re.sub(rf"^{_CARE_OF}\D*(?=\d+ \S)", "", text)
    text = re.sub(rf"^(\d+)(?!{word_lists.ORDINAL_ENDING}\b)([A-Z]{{3,}})\b", r"\1 \2", text)
    text = re.sub(rf"^({_UNIT_FIRST} [\w-]+) (\d+ [A-Z].*)$", r"\2 \1", text)
    if text[:1].isdigit():
        text = re.sub(rf"(?<=\w) {_CARE_OF}.*$", "", text)
    return text


# Return where the street words end.
def _find_street_end(tagged: list[tuple[str, str]]) -> int:
    unit_starts = [i for i, (_, label) in enumerate(tagged) if label.startswith(("Occupancy", "Subaddress"))]
    cut = unit_starts[0] if unit_starts else len(tagged)
    if not cut or cut == len(tagged) or not tagged[cut][1].endswith("Identifier"):
        return cut
    word, before = tagged[cut][0], tagged[cut - 1]
    road_type = STREET_TYPE_ABBREVIATIONS.get(before[0])
    numbered_road = word.isdigit() and road_type in _NUMBERED_ROAD_TYPES
    cut_off_type = len(word) == 1 and word.isalpha() and before[1] == "StreetName"
    if not (numbered_road or cut_off_type):
        return cut
    tagged[cut] = (word, "StreetNameNumber" if numbered_road else "StreetName")
    return cut + 1


# Write the street from parsed words, or None.
def _build_street(tagged: list[tuple[str, str]]) -> str | None:
    labels = ["StreetName" if label == "StreetNameNumber" else label for _, label in tagged]
    if any(not label.startswith(("AddressNumber", "StreetName")) for label in labels):
        return None
    ends_in_type = bool(tagged) and tagged[-1][0] in STREET_TYPE_ABBREVIATIONS
    if ends_in_type and "StreetNamePostType" not in labels and labels[-2:] == ["StreetName", "StreetName"]:
        labels[-1] = "StreetNamePostType"
    direction_is_name = ends_in_type and len(tagged) - labels.count("AddressNumber") == 2
    shorten_direction = "StreetName" in labels and not direction_is_name
    words = []
    for i, (word, _) in enumerate(tagged):
        written = _write_street_word(word, labels, i, shorten_direction)
        if words and written == words[-1] and written in _STREET_TYPES:
            continue
        words.append(written)
    return " ".join(words)


# Write one street word in standard form, by its neighbors.
def _write_street_word(word: str, labels: list[str], i: int, shorten_direction: bool) -> str:
    label = labels[i]
    if label == "AddressNumber":
        return _NUMBERS.get(word, word)
    if label.endswith("Directional") and shorten_direction:
        return DIRECTIONAL_REPLACEMENTS.get(word, word)
    following = labels[i + 1] if i + 1 < len(labels) else None
    if label.endswith("Type") and following != label:
        if label == "StreetNamePreType" and word in _NAME_WORDS_READ_AS_TYPES:
            return word
        return STREET_TYPE_ABBREVIATIONS.get(word, word)
    if (
        label == "StreetName"
        and following == "StreetNamePostType"
        and i
        and labels[i - 1] != "StreetName"
        and "StreetNamePreType" not in labels
    ):
        return _write_ordinal(word)
    return word


# Write a number as an ordinal (78TH).
def _write_ordinal(number: str) -> str:
    if not number.isdigit():
        return _ORDINALS.get(number, number)
    return number + (_ORDINAL_ENDINGS.get(number[-2:]) or _ORDINAL_ENDINGS[number[-1]])


# Write a unit text in standard form.
def _build_unit(text: str) -> str:
    parts, kind = [], ""
    for word in text.replace("#", " # ").split():
        if word in _UNIT_TYPES:
            if _UNIT_TYPES[word] == "FL" and parts and parts[-1].startswith("# "):
                parts[-1] = "FL " + parts[-1][2:]
            elif not (word == "#" and kind):
                kind = _UNIT_TYPES[word]
        elif len(word) == 1 and word.isalpha() and parts and not kind:
            parts[-1] += word
        elif word not in word_lists.MISSING_VALUES:
            parts.append(f"{kind or '#'} {_drop_ordinal_ending(_ORDINALS.get(word, word))}")
            kind = ""
    return " ".join(dict.fromkeys(parts)) or (kind if kind in _NEEDS_NO_ID else "")


# Write an ordinal as its number: 78TH is 78.
def _drop_ordinal_ending(word: str) -> str:
    return re.sub(rf"^(\d+){word_lists.ORDINAL_ENDING}$", r"\1", word)


# Read a second line that starts with no unit word.
def _read_second_line(street_2: str) -> _Line:
    alone = _strip_punctuation(street_2).replace("#", " # ").split()
    if len(alone) <= 2 and alone[0] in _UNIT_TYPES:
        return _Line("", _build_unit(street_2))
    if re.match(_CARE_OF, street_2):
        return _Line("", "")
    return _Line("", _strip_punctuation(street_2))


# Apply each address rule to the filings it names.
def apply_address_rules(df: pd.DataFrame, address_fixes: list[dict]) -> None:
    before = df[["sub_id", *filing_columns.ADDRESS_COLUMNS]].copy()
    by_address = before.groupby([_FIXED["street"], _FIXED["state"], _FIXED["zip"]]).groups
    row_of = dict(zip(before["sub_id"], before.index, strict=True))
    written = {column: {} for column in filing_columns.ADDRESS_COLUMNS}
    unused, moved, idle = [], [], []
    for rule in address_fixes:
        if rule["match_sub_id"]:
            rows = [row_of[rule["match_sub_id"]]] if rule["match_sub_id"] in row_of else []
        else:
            rows = by_address.get((rule["match_street"], rule["match_state"], rule["match_zip"]), [])
            rows = [row for row in rows if rule["match_unit"] in ("", before.at[row, _FIXED["unit"]])]
        if not rows:
            unused.append(rule["where"])
            continue
        if before.loc[rows, _FIXED["street"]].ne(rule["match_street"]).any():
            moved.append(rule["where"])
        if not _note_fixed_cells(before, written, rows, rule):
            idle.append(rule["where"])
    for column, cells in written.items():
        df.loc[list(cells), column] = list(cells.values())
    for message, places in (
        ("%s address rules matched no filing: %s", unused),
        ("%s address rules name a filing whose street now reads otherwise: %s", moved),
        ("%s address rules change no cell: %s", idle),
    ):
        if places:
            logger.warning(message, len(places), "; ".join(places[:5]))


# Note the cells one rule writes; say whether any changes.
def _note_fixed_cells(before: pd.DataFrame, written: dict[str, dict[int, str]], rows: list[int], rule: dict) -> bool:
    changed = False
    for field, column in _FIXED.items():
        if not rule[field]:
            continue
        value = "" if rule[field] == rules.CLEAR else rule[field]
        for row in rows:
            if row in written[column]:
                raise ValueError(f"{rule['where']} writes {column} of a filing another rule writes")
            written[column][row] = value
            changed = changed or before.at[row, column] != value
    return changed


# Say, per filing, whether its city is in its ZIP.
def _are_cities_in_zips(city: pd.Series, zips: pd.Series) -> pd.Series:
    return pd.Series([_is_city_in_zip(town, code) for town, code in zip(city, zips, strict=True)], index=city.index)


# Read a street so two spellings read the same.
@cache
def get_street_reading(street: str, *, with_type: bool = True) -> str:
    if street.isdigit():
        return ""
    if not get_house_number(street):
        return street
    first_word, *filed_words = street.split()
    number = _keep_letters_and_digits(first_word)
    digits = re.match(r"\d*", number).group()
    letter_after_number = number[len(digits) :]
    read = [piece for word in filed_words for piece in _read_street_word(word)]
    name_words = [word for word in read if word not in _DIRECTIONS]
    if not with_type and name_words and name_words[-1] in _TYPE_TOKENS:
        name_words = name_words[:-1]
    name = "".join([letter_after_number, *(LONGHAND_STREET_TYPES.get(word, word) for word in name_words)])
    directions = "".join(sorted(_DIRECTIONS[word] for word in read if word in _DIRECTIONS))
    return digits + " " + _keep_letters_and_digits(name) + " | " + directions


# Read one street word as get_street_reading compares it.
def _read_street_word(word: str) -> list[str]:
    glued = [short for short in _SHORT_DIRECTIONS if word.startswith(short) and word[len(short) :][:1].isdigit()]
    if glued:
        word = word.removeprefix(glued[0])
    word = _drop_ordinal_ending(_STREET_WORDS.get(word, word))
    return [*glued[:1], STREET_TYPE_ABBREVIATIONS.get(word, word)]


# Return only the capital letters and digits of a text.
def _keep_letters_and_digits(text: str) -> str:
    return _NOT_A_LETTER_OR_DIGIT_RE.sub("", text)


# Return the house number a street starts with.
def get_house_number(street: str) -> str:
    parts = street.split(maxsplit=1)
    if street.isdigit() or (len(parts) == 2 and parts[0][:1].isdigit()):
        return parts[0]
    return ""


# Give each donor's filings of one house one spelling.
def align_donor_addresses(df: pd.DataFrame, donors: pd.Series) -> None:
    columns = list(filing_columns.ADDRESS_COLUMNS)
    homes = df[columns].set_axis(list(_FIXED), axis=1).assign(donor=donors)
    _settle_zip_by_city(homes)
    _take_most_filed(homes, "street", _make_house_key(homes, "zip"))
    _fill_street_type(homes)
    _fill_lone_number(homes)
    core = homes["unit"].map(_get_unit_core)
    has_unit = homes["street"].ne("") & homes["zip"].ne("") & core.ne("")
    _take_most_filed(homes, "unit", (_join_key(homes, "zip", "street") + "|" + core).where(has_unit, ""))
    in_city = _are_cities_in_zips(homes["city"], homes["zip"])
    _take_most_filed(homes, "city", _make_house_key(homes, "zip"), preferred=in_city)
    df[columns] = homes[list(_FIXED)].set_axis(columns, axis=1)


# Give a ZIP outside the city the donor's ZIP there.
def _settle_zip_by_city(homes: pd.DataFrame) -> None:
    zips = homes["zip"]
    house = _make_house_key(homes, "city")
    filed = house.ne("") & homes["state"].ne(word_lists.ABROAD_STATE_CODE)
    in_city = _are_cities_in_zips(homes["city"], zips)
    right_zip = _find_single_value(house, zips, filed & in_city).fillna("")
    times_filed = (house + "|" + zips)[filed].value_counts()
    filed_right = (house + "|" + right_zip).map(times_filed).fillna(0)
    filed_here = (house + "|" + zips).map(times_filed).fillna(0)
    settle = filed & ~in_city & right_zip.ne("") & (zips.eq("") | (filed_right >= filed_here))
    homes.loc[settle, "zip"] = right_zip[settle]
    homes.loc[settle, "state"] = right_zip[settle].map(lambda code: _look_up_zip(code)[0])


# Return each filing's donor, place and house, or empty.
def _make_house_key(homes: pd.DataFrame, place: str) -> pd.Series:
    reading = homes["street"].map(get_street_reading)
    return (_join_key(homes, place) + "|" + reading).where(homes[place].ne("") & reading.ne(""), "")


# Join each filing's donor and columns as one key.
def _join_key(homes: pd.DataFrame, *columns: str) -> pd.Series:
    return homes["donor"].str.cat([homes[column] for column in columns], sep="|")


# Return the one value each key has, else NaN.
def _find_single_value(key: pd.Series, values: pd.Series, among: pd.Series) -> pd.Series:
    choices = pd.DataFrame({"key": key[among], "value": values[among]}).drop_duplicates()
    return key.map(choices.drop_duplicates("key", keep=False).set_index("key")["value"])


# Give a street without its type the donor's typed one.
def _fill_street_type(homes: pd.DataFrame) -> None:
    street = homes["street"]
    named = homes["zip"].ne("") & _has_house_and_street(street)
    bare = street.map(get_street_reading, with_type=False)
    typed = named & street.map(get_street_reading).ne(bare)
    typed_street = _find_single_value(_join_key(homes, "zip") + "|" + bare, street, typed)
    fill = named & ~typed & typed_street.notna()
    homes.loc[fill, "street"] = typed_street[fill]


# Give a house number filed alone the donor's street there.
def _fill_lone_number(homes: pd.DataFrame) -> None:
    street, has_zip = homes["street"], homes["zip"].ne("")
    at_number = _join_key(homes, "zip") + "|" + street.map(get_house_number)
    one_street = _find_single_value(at_number, street, has_zip & _has_house_and_street(street))
    alone = has_zip & street.str.isdigit() & one_street.notna()
    homes.loc[alone, "street"] = one_street[alone]


# Mark the streets filed with a house number and name.
def _has_house_and_street(street: pd.Series) -> pd.Series:
    return street.map(get_house_number).ne("") & ~street.str.isdigit()


# Preferred, no glued letter, filed most, then the longest wins.
def _take_most_filed(homes: pd.DataFrame, column: str, key: pd.Series, preferred: pd.Series | bool = False) -> None:
    values = homes[column]
    filed = pd.DataFrame({"key": key, "value": values, "preferred": preferred})[key.ne("") & values.ne("")]
    counts = filed.value_counts().rename("n").reset_index()
    counts["length"] = counts["value"].str.len()
    counts["glued_letter"] = counts["value"].str.contains(_GLUED_LETTER_RE)
    order = ["key", "preferred", "glued_letter", "n", "length", "value"]
    counts = counts.sort_values(order, ascending=[True, False, True, False, False, True])
    best = counts.drop_duplicates("key").set_index("key")["value"]
    homes[column] = key.map(best).fillna(values)


# Return the bare id of a unit.
def _get_unit_core(unit: str) -> str:
    parts = (_keep_letters_and_digits(piece) for piece in _UNIT_DESIGNATOR_RE.split(unit.upper()))
    return " ".join(part for part in parts if part)
