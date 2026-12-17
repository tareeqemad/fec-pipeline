"""Clean each filed address, then align each donor's addresses."""

from __future__ import annotations

import re
from functools import cache

import numpy as np
import pandas as pd
import usaddress
import zipcodes
from rapidfuzz.distance import OSA
from scourgify.address_constants import (
    CITY_ABBREVIATIONS,
    DIRECTIONAL_REPLACEMENTS,
    LONGHAND_STREET_TYPES,
    OCCUPANCY_TYPE_ABBREVIATIONS,
    STREET_TYPE_ABBREVIATIONS,
)

from fec import common

logger = common.get_logger(__name__)

ORDINAL_ENDINGS = common.get_word_map("address_ordinal_ending")
# Any of these endings, in a regular expression: 78TH, 1ST.
ORDINAL_ENDING = "(?:" + "|".join(sorted(set(ORDINAL_ENDINGS.values()))) + ")"

_UNIT_TYPES = {**OCCUPANCY_TYPE_ABBREVIATIONS, **common.get_word_map("address_unit")}
_UNIT_TYPES |= {short: short for short in OCCUPANCY_TYPE_ABBREVIATIONS.values()}
_UNIT_FIRST = "(?:" + "|".join(re.escape(word) for word in _UNIT_TYPES if word != "#") + ")"
# The USPS short forms of street types: ST, AVE, RD.
_STREET_TYPES = frozenset(STREET_TYPE_ABBREVIATIONS.values())
_NUMBERS = common.get_word_map("address_number")
_ORDINALS = common.get_word_map("address_ordinal")
# USPS Publication 28: these designators stand without an id
_NEEDS_NO_ID = common.get_words("needs_no_id")
_NOT_A_STREET = common.MISSING_VALUES | common.get_words("not_a_street")
_NUMBERED_ROAD_TYPES = common.get_words("numbered_road_types")
# The country written after the city in a street box.
_COUNTRY_WORDS = common.get_words("country_words")
_NAME_WORDS_READ_AS_TYPES = common.get_words("name_words_read_as_types")
_PO_BOX_RE = re.compile(
    r"^(?:" + "|".join(common.get_ordered_words("po_box_patterns")) + r")(?: ?BOX)? ?#? ?(\w*\d\w*|[A-Z])$"
)
_VOWELS = common.get_words("vowels")
_CITY_WORD_VOWELS = common.get_words("city_word_vowels")
_GLUED_LETTER_RE = re.compile("|".join(common.get_ordered_words("glued_letter_patterns")))
_CARE_OF = "(?:" + "|".join(map(re.escape, common.get_ordered_words("care_of_words"))) + r")\b"
# A longer city short form drops only vowels.
LONGEST_SHORT_FORM_DROPPING_CONSONANTS = 4
# A shorter filed city is not read through a slip.
SHORTEST_CITY_WITH_A_SLIP = 5
# A text of fewer letters repeats no place name.
FEWEST_LETTERS_OF_A_PLACE = 2
# Shorter text is not read as the place repeated.
SHORTEST_PLACE_TEXT = 4
# The place is looked for after this many street words.
STREET_WORDS_BEFORE_THE_PLACE = 3
# A state and these digits start a ZIP.
SHORTEST_ZIP_START = 3
# ZIPs below this one are not assigned.
LOWEST_ZIP = "00501"
# A street box naming the donor is cleared.
SHORTEST_NAME_IN_A_STREET_BOX = 3

# The text columns a fix row matches, read in capitals.
MATCH_TEXT = ("match_street", "match_state", "match_zip", "match_unit")
MATCH = (*MATCH_TEXT, "match_sub_id")
FIXED = {
    "street": "contributor_street_1",
    "unit": "contributor_street_2",
    "city": "contributor_city",
    "state": "contributor_state",
    "zip": "contributor_zip",
}
_TYPE_TOKENS = common.get_words("type_tokens")
# NORTH and N are one direction, written N.
_DIRECTIONS = {**DIRECTIONAL_REPLACEMENTS, **{short: short for short in DIRECTIONAL_REPLACEMENTS.values()}}
_SHORT_DIRECTIONS = sorted(set(DIRECTIONAL_REPLACEMENTS.values()), key=len, reverse=True)
_STREET_WORDS = {
    **common.get_word_map("address_number"),
    **common.get_word_map("address_ordinal"),
    **common.get_word_map("address_street_word"),
}

_UNIT_DESIGNATOR_RE = re.compile(r"#|\b(?:" + "|".join(common.get_ordered_words("unit_designators")) + r")\b\.?")
_FLOOR_RE = re.compile(r"\b(?:" + "|".join(common.get_ordered_words("floor_words")) + r")\b\.?")
_BUILDING_RE = re.compile(r"\b(?:" + "|".join(common.get_ordered_words("building_words")) + r")\b\.?")


def build_address_fixes(rows: list[dict]) -> pd.DataFrame:
    """Read the fix rows of address_rules.csv."""
    fixes = pd.DataFrame(rows, columns=[*MATCH, *FIXED, "source", "where"], dtype=object)
    for column in MATCH_TEXT:
        fixes[column] = fixes[column].str.upper()
    invalid = fixes["unit"].eq(common.CLEAR) & fixes["match_unit"].eq("")
    if invalid.any():
        raise ValueError(f"{', '.join(fixes.loc[invalid, 'where'])} clears a unit it does not name")
    return fixes


def clean_addresses(df: pd.DataFrame, foreign_filings: frozenset[str]) -> pd.DataFrame:
    """Mark filings abroad, then clean every US address."""
    abroad = mark_foreign(df, foreign_filings)
    home = df.loc[~abroad]
    clear_non_street(home)
    standardize_addresses(home)
    return pd.concat([home, df.loc[abroad]]).loc[df.index]


def mark_foreign(df: pd.DataFrame, foreign_filings: frozenset[str]) -> pd.Series:
    """Give filings abroad the state ZZ and no ZIP."""
    abroad = common.is_abroad(df) | df["sub_id"].isin(foreign_filings)
    df.loc[abroad, "contributor_state"] = common.FOREIGN_STATE_CODE
    df["contributor_zip"] = df["contributor_zip"].mask(abroad).astype("str")
    return abroad


def standardize_addresses(df: pd.DataFrame) -> None:
    """Prepare conservative address evidence for matching."""
    if df.empty:
        return
    filed = df[list(common.ADDRESS_COLUMNS)].apply(common.uppercase_series)
    distinct = filed.drop_duplicates()
    standard = {
        address: standardize_address(*address, for_matching=True)
        for address in distinct.itertuples(index=False, name=None)
    }
    after = pd.DataFrame([standard[address] for address in filed.itertuples(index=False, name=None)], index=filed.index)
    for position, column in enumerate(common.ADDRESS_COLUMNS):
        df.loc[:, column] = after[position].replace("", np.nan)


def standardize_address(
    street_1: str, street_2: str, city: str, state: str, zipcode: str, *, for_matching: bool = False
) -> tuple[str, ...]:
    """Return the standard street, city, state and ZIP5."""
    five = get_five_digit_zip(zipcode)
    town = standardize_city(_strip_punctuation(city), five)
    zip_state = look_up_zip(five)[0]
    if zip_state and state and zip_state != state:
        if is_city_in_zip(town, five):
            state = zip_state
        else:
            five = ""
    return (*standardize_street(street_1, street_2, town, state, five, for_matching=for_matching), town, state, five)


def standardize_office_address(street: str, city: str, state: str, zipcode: str) -> tuple[str, ...]:
    """Return an office's standard address; abroad keeps its postal code."""
    if state in common.US_STATES:
        return standardize_address(street, "", city, state, zipcode)
    town = _spell_out_city(city)
    return (*standardize_street(street, "", town, state, ""), town, state, zipcode)


def _strip_punctuation(text: str) -> str:
    """Replace periods, commas and semicolons with single spaces."""
    return re.sub(r"\s+", " ", re.sub(r"[.,;]", " ", text)).strip()


def get_five_digit_zip(zipcode: str) -> str:
    """Return a filed ZIP's five digits, or empty if unassigned."""
    digits = re.sub(r"\D", "", zipcode)
    five = digits.zfill(5) if len(digits) <= 5 else digits.zfill(9)[:5]
    return five if five >= LOWEST_ZIP else ""


def standardize_city(city: str, zipcode: str) -> str:
    """Return the city in full, read through its ZIP."""
    full = _spell_out_city(city)
    names = _find_full_zip_names(zipcode)
    full_letters = common.keep_letters(full)
    same_letters = [name for name in names if common.keep_letters(name) == full_letters]
    if same_letters:
        return same_letters[0]
    shortened = [
        name
        for name in names
        if _is_shortening(full, name)
        or (" " in name and len(full) >= common.SHORTEST_INITIALS and common.get_initials(name) == full)
    ]
    if shortened:
        return max(shortened, key=len)
    allowed = common.count_allowed_slips(len(full_letters))
    slipped = [
        name
        for name in names
        if len(full_letters) >= SHORTEST_CITY_WITH_A_SLIP
        and OSA.distance(common.keep_letters(name), full_letters) <= allowed
    ]
    if len(slipped) == 1:
        return slipped[0]
    return full


def _spell_out_city(city: str) -> str:
    """Write a city's short words in full."""
    city_words = [CITY_ABBREVIATIONS.get(word, word) for word in _strip_punctuation(city).split()]
    if len(city_words) > 1 and not set(city_words[-1]) & _CITY_WORD_VOWELS:
        city_words[-1] = LONGHAND_STREET_TYPES.get(city_words[-1], city_words[-1])
    return " ".join(city_words)


def _find_full_zip_names(zipcode: str) -> list[str]:
    """Return the full city names USPS gives a ZIP."""
    listed = [_spell_out_city(name) for name in look_up_zip(zipcode)[1] if set(name.split()[-1]) & _CITY_WORD_VOWELS]
    full_names = (
        name
        for name in listed
        if not any(_is_shortening(name, other) or common.get_initials(other) == name for other in listed)
    )
    return list(dict.fromkeys(full_names))


@cache
def look_up_zip(zipcode: str) -> tuple[str, tuple[str, ...]]:
    """Return a ZIP's state and its USPS cities."""
    found = zipcodes.matching(zipcode) if len(zipcode) == 5 and zipcode.isdigit() else []
    names = [name.upper() for record in found for name in (record["city"], *record.get("acceptable_cities", []))]
    return (found[0]["state"] if found else ""), tuple(dict.fromkeys(names))


def _is_shortening(short: str, full: str) -> bool:
    """Say whether one city name shortens another."""
    pairs = list(zip(short.split(), full.split(), strict=False))
    if len(short.split()) != len(full.split()) or short == full:
        return False
    for word, whole in pairs:
        letters = iter(whole)
        if word[0] != whole[0] or not all(char in letters for char in word):
            return False
        if len(word) > LONGEST_SHORT_FORM_DROPPING_CONSONANTS and set(whole) - set(word) - _VOWELS:
            return False
    return True


def standardize_street(
    street_1: str, street_2: str, city: str, state: str, zipcode: str, *, for_matching: bool = False
) -> tuple[str, str]:
    """Return the two street lines in standard form."""
    if street_2 and city and _repeats_the_place(_strip_punctuation(street_2), city, state, zipcode):
        street_2 = ""
    street_words = _drop_place_after_street(street_1, city, state, zipcode)
    street_1 = re.sub(r"^BOX (?=\d+$)", "PO BOX ", " ".join(street_words))
    if street_1.isdigit() and not street_2:
        return street_1, ""
    first, second = parse_line(street_1), parse_line(street_2)
    if first is None and second and second[0] and re.match(_CARE_OF, street_1):
        return second
    one = first if first is not None else (street_1, "")
    two = second if second is not None else _read_unnamed_second_line(street_2)
    if not for_matching and not one[0] and not two[0] and one[1]:
        one = _recover_street(street_1, one)
    if one[0] and two[0] and two[0] != one[0]:
        return one[0], " ".join(part for part in (one[1], *two) if part)
    units = dict.fromkeys((one[1], two[1]))
    return one[0] or two[0], " ".join(part for part in units if part)


def _recover_street(line: str, parsed: tuple[str, str]) -> tuple[str, str]:
    """Keep numbered streets misread entirely as unit identifiers."""
    first, _, unit = _strip_punctuation(line).partition("#")
    first = first.strip()
    if re.fullmatch(r"\d+ [A-Z]{3,}", first) and first.split()[1] not in _UNIT_TYPES:
        return first, _build_unit("#" + unit)
    if re.fullmatch(r"\d+ [NSEW]\d{2,}|\d+[NS][EW]\d+[A-Z]{3,}", first):
        return first, _build_unit("#" + unit)
    return parsed


def recover_numbered_streets(home: pd.DataFrame, filed: pd.DataFrame) -> None:
    """Reparse unit-only results for display after identity matching."""
    street, unit = "contributor_street_1", "contributor_street_2"
    missing = home[street].isna() & home[unit].notna()
    for index, row in home.loc[missing].fillna("").iterrows():
        lines = filed.loc[row["sub_id"]].fillna("")
        address = [*lines, row["contributor_city"], row["contributor_state"], row["contributor_zip"]]
        parts = [common.uppercase_text(value) for value in address]
        if standardize_street(*parts, for_matching=True) != ("", row[unit]):
            continue
        first, second = standardize_street(*parts)
        if first:
            home.at[index, street] = first
            home.at[index, unit] = second or np.nan


def _repeats_the_place(text: str, city: str, state: str, zipcode: str) -> bool:
    """Say whether a text only repeats the city or state."""
    if _is_unit_with_id(text, state, zipcode):
        return False
    text_words = [word for word in re.sub(r"[#\d]", " ", text).split() if word not in _COUNTRY_WORDS and word != state]
    rest = " ".join(text_words)
    if not rest:
        return bool(re.sub(r"[#\d ]", "", text))
    letters = common.keep_letters(rest)
    if len(letters) < FEWEST_LETTERS_OF_A_PLACE:
        return False
    if common.keep_letters(city).startswith(letters) or common.get_initials(city) == rest:
        return True
    if len(rest) < SHORTEST_PLACE_TEXT:
        return False
    for name in (city, *_get_zip_city_names(zipcode)):
        cut_word = any(word.startswith(rest) for word in name.split())
        if cut_word or name.endswith(rest) or common.keep_letters(name).startswith(letters):
            return True
    return False


def _is_unit_with_id(text: str, state: str, zipcode: str) -> bool:
    """Say whether a text is a unit with its id."""
    text_words = text.split()
    if len(text_words) != 2 or text_words[0] not in _UNIT_TYPES or text_words[0] == "#":
        return False
    if not any(char.isdigit() for char in text_words[1]):
        return False
    return not (
        text_words[0] == state and len(text_words[1]) >= SHORTEST_ZIP_START and zipcode.startswith(text_words[1])
    )


@cache
def _get_zip_city_names(zipcode: str) -> frozenset[str]:
    """Return the standard city names of a ZIP."""
    return frozenset(standardize_city(name, zipcode) for name in look_up_zip(zipcode)[1])


def _drop_place_after_street(line: str, city: str, state: str, zipcode: str) -> list[str]:
    """Drop the city or state written after the street."""
    street_words = _strip_punctuation(line).split()
    if len(city) < SHORTEST_PLACE_TEXT:
        return street_words
    place = f"{city} {state} {zipcode}"
    last_piece = _strip_punctuation(re.split(r"[.,;]", line)[-1])
    for place_start in range(STREET_WORDS_BEFORE_THE_PLACE, len(street_words)):
        tail = " ".join(street_words[place_start:])
        if len(tail) < SHORTEST_PLACE_TEXT or not (place.startswith(tail) or f"{city} {zipcode}".startswith(tail)):
            continue
        after_type = street_words[place_start - 1] in STREET_TYPE_ABBREVIATIONS
        if len(tail) >= len(city) or (after_type and (" " in tail or tail == last_piece)):
            return street_words[:place_start]
    return street_words


@cache
def parse_line(line: str) -> tuple[str, str] | None:
    """Return the street and unit of one filed line."""
    text = _strip_punctuation(line)
    if "@" in text:
        return "", ""
    text = _strip_line_extras(text)
    if not text:
        return "", ""
    if box := _PO_BOX_RE.match(text):
        return f"PO BOX {box.group(1)}", ""
    text, _, after_hash = text.partition("#")
    tagged = [(word.strip(" ,.;"), label) for word, label in usaddress.parse(text.strip())]
    cut = _find_street_end(tagged)
    street_words = [(word, "StreetName" if label == "StreetNameNumber" else label) for word, label in tagged[:cut]]
    street = _build_street(street_words)
    unit_words = [word for word, _ in tagged[cut:]]
    hash_unit = "#" + after_hash if after_hash.strip() else ""
    unit = _build_unit(" ".join([*unit_words, hash_unit]))
    has_number = any(label == "AddressNumber" for _, label in tagged[:cut])
    if (
        street is None
        or any(not label.startswith(("Occupancy", "Subaddress")) for _, label in tagged[cut:])
        or (street and unit and not has_number)
    ):
        return None
    return (street, unit) if street or unit else None


def _strip_line_extras(text: str) -> str:
    """Drop a mail recipient and repeated place from a line."""
    text = re.sub(rf"^{_CARE_OF}\D*(?=\d+ \S)", "", text)
    text = re.sub(rf"^(\d+)(?!{ORDINAL_ENDING}\b)([A-Z]{{3,}})\b", r"\1 \2", text)
    text = re.sub(rf"^({_UNIT_FIRST} [\w-]+) (\d+ [A-Z].*)$", r"\2 \1", text)
    if text[:1].isdigit():
        text = re.sub(rf"(?<=\w) {_CARE_OF}.*$", "", text)
    return text


def _find_street_end(tagged: list[tuple[str, str]]) -> int:
    """Return where the street words end."""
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


def _build_street(tagged: list) -> str | None:
    """Write the street from parsed words, or None."""
    labels = [label for _, label in tagged]
    street_words = [word for word, _ in tagged]
    if any(not label.startswith(("AddressNumber", "StreetName")) for label in labels):
        return None
    if (
        "StreetNamePostType" not in labels
        and labels[-2:] == ["StreetName", "StreetName"]
        and street_words[-1] in STREET_TYPE_ABBREVIATIONS
    ):
        labels[-1] = "StreetNamePostType"
    direction_is_name = (
        len(street_words) - labels.count("AddressNumber") == 2 and street_words[-1] in STREET_TYPE_ABBREVIATIONS
    )
    for position, label in enumerate(labels):
        last_of_run = position + 1 == len(labels) or labels[position + 1] != label
        if label == "AddressNumber":
            street_words[position] = _NUMBERS.get(street_words[position], street_words[position])
        elif label.endswith("Directional") and "StreetName" in labels and not direction_is_name:
            street_words[position] = DIRECTIONAL_REPLACEMENTS.get(street_words[position], street_words[position])
        elif label.endswith("Type") and last_of_run:
            if not (label == "StreetNamePreType" and street_words[position] in _NAME_WORDS_READ_AS_TYPES):
                street_words[position] = STREET_TYPE_ABBREVIATIONS.get(street_words[position], street_words[position])
        elif (
            label == "StreetName"
            and labels[position + 1 : position + 2] == ["StreetNamePostType"]
            and "StreetNamePreType" not in labels
            and position
            and labels[position - 1] != "StreetName"
        ):
            street_words[position] = _write_ordinal(street_words[position])
    return " ".join(_drop_type_typed_twice(street_words))


def _write_ordinal(number: str) -> str:
    """Write a number as an ordinal (78TH)."""
    if not number.isdigit():
        return _ORDINALS.get(number, number)
    return number + (ORDINAL_ENDINGS.get(number[-2:]) or ORDINAL_ENDINGS[number[-1]])


def _drop_type_typed_twice(street_words: list[str]) -> list[str]:
    """Write a street type typed twice only once."""
    kept = []
    for word in street_words:
        typed_twice = bool(kept) and word == kept[-1] and word in _STREET_TYPES
        if not typed_twice:
            kept.append(word)
    return kept


def _build_unit(text: str) -> str:
    """Write a unit text in standard form."""
    parts, kind = [], ""
    for word in text.replace("#", " # ").split():
        number = re.fullmatch(rf"(\d+){ORDINAL_ENDING}", _ORDINALS.get(word, word))
        if word in _UNIT_TYPES:
            if _UNIT_TYPES[word] == "FL" and parts and parts[-1].startswith("# "):
                parts[-1] = "FL " + parts[-1][2:]
            elif not (word == "#" and kind):
                kind = _UNIT_TYPES[word]
        elif len(word) == 1 and word.isalpha() and parts and not kind:
            parts[-1] += word
        elif word not in common.MISSING_VALUES:
            parts.append(f"{kind or '#'} {number.group(1) if number else word}")
            kind = ""
    return " ".join(dict.fromkeys(parts)) or (kind if kind in _NEEDS_NO_ID else "")


def _read_unnamed_second_line(street_2: str) -> tuple[str, str]:
    """Read a second line that starts with no unit word."""
    alone = _strip_punctuation(street_2).replace("#", " # ").split()
    if len(alone) <= 2 and alone[0] in _UNIT_TYPES:
        return "", _build_unit(street_2)
    if re.match(_CARE_OF, street_2):
        return "", ""
    return "", _strip_punctuation(street_2)


def clear_non_street(df: pd.DataFrame) -> None:
    """Clear street lines holding only a name or placeholder."""
    street = common.uppercase_series(df["contributor_street_1"]).map(_strip_punctuation)
    first, last = (
        common.uppercase_series(df["contributor_first_name"]),
        common.uppercase_series(df["contributor_last_name"]),
    )
    is_name = (
        ((street == first) & (first.str.len() >= SHORTEST_NAME_IN_A_STREET_BOX))
        | ((street == last) & (last.str.len() >= SHORTEST_NAME_IN_A_STREET_BOX))
        | (street == first + " " + last)
        | (street == last + " " + first)
    )
    df.loc[is_name, "contributor_street_1"] = np.nan
    for line in ("contributor_street_1", "contributor_street_2"):
        placeholder = common.uppercase_series(df[line]).map(_strip_punctuation).isin(_NOT_A_STREET)
        df.loc[placeholder, line] = np.nan


def apply_address_rules(df: pd.DataFrame, address_rules: pd.DataFrame) -> None:
    """Apply each address rule to the filings it names."""
    df[FIXED["unit"]] = df[FIXED["unit"]].astype(object)
    sub_ids = df["sub_id"]
    before = df[list(FIXED.values())].fillna("")
    written = pd.DataFrame(False, index=df.index, columns=list(FIXED.values()))
    unused, moved, idle = [], [], []
    for rule in address_rules.itertuples(index=False):
        mask = _find_rule_filings(before, rule, sub_ids)
        if not mask.any():
            unused.append(_describe(rule))
            continue
        if rule.match_sub_id and not before.loc[mask, FIXED["street"]].eq(rule.match_street).all():
            moved.append(_describe(rule))
        changes_a_cell = False
        for field, column in FIXED.items():
            value = getattr(rule, field)
            if not value:
                continue
            if (mask & written[column]).any():
                raise ValueError(f"{rule.where} writes {column} of a filing another rule writes")
            written.loc[mask, column] = True
            new = "" if value == common.CLEAR else value
            changes_a_cell = changes_a_cell or before.loc[mask, column].ne(new).any()
            df.loc[mask, column] = pd.NA if value == common.CLEAR else value
        if not changes_a_cell:
            idle.append(_describe(rule))
    for message, rows in (
        ("%s address rules matched no filing: %s", unused),
        ("%s address rules name a filing whose street now reads otherwise: %s", moved),
        ("%s address rules change no cell: %s", idle),
    ):
        if rows:
            logger.warning(message, len(rows), "; ".join(rows[:5]))


def _find_rule_filings(standard_addresses: pd.DataFrame, rule: tuple, sub_ids: pd.Series) -> pd.Series:
    """Return the filings one address rule names."""
    if rule.match_sub_id:
        return sub_ids.eq(rule.match_sub_id)
    mask = (
        standard_addresses[FIXED["street"]].eq(rule.match_street)
        & standard_addresses[FIXED["state"]].eq(rule.match_state)
        & standard_addresses[FIXED["zip"]].eq(rule.match_zip)
    )
    if rule.match_unit:
        mask &= standard_addresses[FIXED["unit"]].eq(rule.match_unit)
    return mask


def _describe(rule: tuple) -> str:
    """Describe a rule by what it matches, for the log."""
    return f"{rule.match_street} | {rule.match_state} | {rule.match_zip} | {rule.match_sub_id}"


def are_cities_in_zips(city: pd.Series, zips: pd.Series) -> pd.Series:
    """Say, per filing, whether its city is in its ZIP."""
    return pd.Series([is_city_in_zip(town, code) for town, code in zip(city, zips, strict=True)], index=city.index)


def is_city_in_zip(city: str, zipcode: str) -> bool:
    """Say whether USPS names this city for a ZIP."""
    return city in _get_zip_city_names(zipcode)


def get_street_reading(street: str, *, with_type: bool = True) -> str:
    """Read a street so two spellings read the same."""
    first_word, *filed_words = street.split()
    number = common.keep_letters_and_digits(first_word)
    digits = re.match(r"\d*", number).group()
    letter_after_number = number[len(digits) :]
    read = [piece for word in filed_words for piece in _read_street_word(word)]
    name_words = [word for word in read if word not in _DIRECTIONS]
    if not with_type and name_words and name_words[-1] in _TYPE_TOKENS:
        name_words = name_words[:-1]
    name = "".join([letter_after_number, *(LONGHAND_STREET_TYPES.get(word, word) for word in name_words)])
    directions = "".join(sorted(_DIRECTIONS[word] for word in read if word in _DIRECTIONS))
    return digits + " " + common.keep_letters_and_digits(name) + " | " + directions


def _read_street_word(word: str) -> list[str]:
    """Read one street word as street_reading compares it."""
    for direction in _SHORT_DIRECTIONS:
        rest = word.removeprefix(direction)
        if rest != word and rest[:1].isdigit():
            return [direction, *_read_street_word(rest)]
    word = _STREET_WORDS.get(word, word)
    ordinal = re.fullmatch(rf"(\d+){ORDINAL_ENDING}", word)
    if ordinal:
        return [ordinal.group(1)]
    return [STREET_TYPE_ABBREVIATIONS.get(word, word)]


def get_house_number(street: str) -> str:
    """Return the house number a street starts with."""
    parts = street.split(maxsplit=1)
    if street.isdigit() or (len(parts) == 2 and parts[0][:1].isdigit()):
        return parts[0]
    return ""


def align_donor_addresses(df: pd.DataFrame, donors: pd.Series) -> None:
    """Give each donor's filings of one house one spelling."""
    donor = common.fill_text(donors)
    home = donor.ne("") & ~common.is_abroad(df)
    _settle_zip_by_city(df, donor, home)
    _align_streets(df, donor, home)
    street, zips = common.fill_text(df["contributor_street_1"]), common.fill_text(df["contributor_zip"])
    unit = common.fill_text(df["contributor_street_2"])
    core = unit.map(get_unit_core)
    has_unit = home & street.ne("") & zips.ne("") & core.ne("")
    _take_most_filed(df, "contributor_street_2", donor + "|" + zips + "|" + street + "|" + core, has_unit)
    house = _make_house_key(donor + "|" + zips + "|", street)
    in_city = are_cities_in_zips(common.fill_text(df["contributor_city"]), zips)
    _take_most_filed(df, "contributor_city", house, home & house.ne(""), preferred=in_city)


def _settle_zip_by_city(df: pd.DataFrame, donor: pd.Series, home: pd.Series) -> None:
    """Give a ZIP outside the city the donor's ZIP there."""
    city, state, zips = (common.fill_text(df[f"contributor_{field}"]) for field in ("city", "state", "zip"))
    house = _make_house_key(donor + "|" + city + "|", common.fill_text(df["contributor_street_1"]))
    filed = home & house.ne("")
    in_city = are_cities_in_zips(city, zips)
    place = zips + "|" + state
    right_place = _find_the_one_value(house, place, filed & in_city)
    counts = pd.DataFrame({"house": house, "place": place})[filed].value_counts()
    filed_right = _count_of(counts, house, right_place.fillna(""))
    filed_here = _count_of(counts, house, place)
    settle = filed & ~in_city & right_place.notna() & (zips.eq("") | (filed_right >= filed_here))
    parts = right_place.str.split("|")
    right_zip, right_state = parts.str[0], parts.str[1]
    df.loc[settle, "contributor_zip"] = right_zip[settle]
    df.loc[settle, "contributor_state"] = right_state[settle]


def _make_house_key(place: pd.Series, street: pd.Series) -> pd.Series:
    """Return each filing's place and street reading as one key."""
    readings = {text: get_street_reading(text) if get_house_number(text) else text for text in street.unique()}
    key = place + "|" + street.map(readings)
    return key.where(~place.str.contains("||", regex=False) & street.ne("") & ~street.str.isdigit(), "")


def _find_the_one_value(key: pd.Series, values: pd.Series, among: pd.Series) -> pd.Series:
    """Return the one value each key has, else NaN."""
    choices = pd.DataFrame({"key": key[among], "value": values[among]}).drop_duplicates()
    one = choices[~choices["key"].duplicated(keep=False)].set_index("key")["value"]
    return key.map(one)


def _count_of(counts: pd.Series, key: pd.Series, values: pd.Series) -> pd.Series:
    """Return how often each row's key and value are filed."""
    found = counts.reindex(pd.MultiIndex.from_arrays([key, values])).fillna(0).to_numpy()
    return pd.Series(found, index=key.index)


def _align_streets(df: pd.DataFrame, donor: pd.Series, home: pd.Series) -> None:
    """Give one donor's house one street spelling and type."""
    zips = common.fill_text(df["contributor_zip"])
    at_zip = donor + "|" + zips + "|"
    street = common.fill_text(df["contributor_street_1"])
    house = _make_house_key(at_zip, street)
    _take_most_filed(df, "contributor_street_1", house, home & house.ne(""))
    street = common.fill_text(df["contributor_street_1"])
    named = home & _make_house_key(at_zip, street).ne("") & street.map(get_house_number).ne("")
    named_streets = street[named].unique()
    readings = {text: get_street_reading(text) for text in named_streets}
    typeless_readings = {text: get_street_reading(text, with_type=False) for text in named_streets}
    typeless = at_zip + street.map(typeless_readings).fillna("")
    typed = named & street.map(readings).ne(street.map(typeless_readings))
    typed_street = _find_the_one_value(typeless, street, typed)
    fill = named & ~typed & typed_street.notna()
    df.loc[fill, "contributor_street_1"] = typed_street[fill]
    street = common.fill_text(df["contributor_street_1"])
    at_number = at_zip + street.map(get_house_number)
    one_street = _find_the_one_value(at_number, street, named)
    alone = home & zips.ne("") & street.str.isdigit() & one_street.notna()
    df.loc[alone, "contributor_street_1"] = one_street[alone]


def _take_most_filed(
    df: pd.DataFrame, column: str, key: pd.Series, eligible: pd.Series, preferred: pd.Series | None = None
) -> None:
    """Give filings sharing a key the spelling filed most."""
    values = common.fill_text(df[column])
    filed = eligible & values.ne("")
    if preferred is None:
        preferred = pd.Series(False, index=df.index)
    counts = pd.DataFrame({"key": key, "value": values, "preferred": preferred})[filed]
    counts = counts.value_counts().rename("n").reset_index()
    counts["length"] = counts["value"].str.len()
    counts["glued_letter"] = counts["value"].str.contains(_GLUED_LETTER_RE)
    order = ["key", "preferred", "glued_letter", "n", "length", "value"]
    counts = counts.sort_values(order, ascending=[True, False, True, False, False, True])
    best = counts.drop_duplicates("key").set_index("key")["value"]
    winner = key.map(best)
    change = eligible & winner.notna() & values.ne(winner)
    df.loc[change, column] = winner[change]


def get_unit_core(unit: str) -> str:
    """Return the bare id of a unit."""
    text = _UNIT_DESIGNATOR_RE.sub("|", unit.upper())
    text = _FLOOR_RE.sub("|FLOOR|", _BUILDING_RE.sub("|BUILDING|", text))
    parts = (common.keep_letters_and_digits(piece) for piece in text.split("|"))
    return " ".join(part for part in parts if part)
