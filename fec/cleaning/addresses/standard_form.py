"""One standard form for a filed US address, offline and the same for the same filing.

usaddress names each word of a street line; the USPS Publication 28 tables of usaddress-scourgify give the short
forms; the USPS ZIP table of zipcodes names the cities of a ZIP. A line the parser cannot name stays as filed,
without its punctuation. Foreign addresses stay as filed; data/rules/address_rules.csv is applied afterwards.
"""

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

from fec.common.text import filled_text, upper_text
from fec.common.words import ordered_words, word_map, words

ADDRESS_FIELDS = tuple(f"contributor_{field}" for field in ("street_1", "street_2", "city", "state", "zip"))
# The ending of a number written as an ordinal, by its last two digits (11TH), else its last digit (21ST).
ORDINAL_ENDINGS = word_map("address_ordinal_ending")
# Any of these endings, in a regular expression: 78TH, 1ST.
ORDINAL_ENDING = "(?:" + "|".join(sorted(set(ORDINAL_ENDINGS.values()))) + ")"

_UNIT_TYPES = {**OCCUPANCY_TYPE_ABBREVIATIONS, **word_map("address_unit")}
_UNIT_TYPES |= {short: short for short in OCCUPANCY_TYPE_ABBREVIATIONS.values()}
# A unit word typed before the street: UNIT 8606 7485 VICTORY LANE.
_UNIT_FIRST = "(?:" + "|".join(re.escape(word) for word in _UNIT_TYPES if word != "#") + ")"
# The USPS short forms of street types: ST, AVE, RD.
_STREET_TYPES = frozenset(STREET_TYPE_ABBREVIATIONS.values())
_NUMBERS = word_map("address_number")
_ORDINALS = word_map("address_ordinal")
# USPS Publication 28: these designators stand without an id
_NEEDS_NO_ID = words("needs_no_id")
# Placeholders written in the street box: a box that holds no answer (N/A, NONE), or HOME.
MISSING_VALUES = words("missing_values")
_NOT_A_STREET = MISSING_VALUES | words("not_a_street")
# A number after one of these road types is the road (HIGHWAY 101), not a unit.
_NUMBERED_ROAD_TYPES = words("numbered_road_types")
# The country written after the city in a street box.
_COUNTRY_WORDS = words("country_words")
# Words that start a street's name but that the parser reads as a street type before it: BEACH 137TH ST
_NAME_WORDS_READ_AS_TYPES = words("name_words_read_as_types")
# PO BOX 12, P 0 BOX 12, POB 12: the box and its number.
_PO_BOX = re.compile(r"^(?:" + "|".join(ordered_words("po_box_patterns")) + r")(?: ?BOX)? ?#? ?(\w*\d\w*|[A-Z])$")
# C/O, ATTN: a line or the rest of a line that names who receives the mail, not where.
_CARE_OF = "(?:" + "|".join(map(re.escape, ordered_words("care_of_words"))) + r")\b"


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


def _strip_punctuation(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[.,;]", " ", text)).strip()


def _to_ordinal(number: str) -> str:
    if not number.isdigit():
        return _ORDINALS.get(number, number)
    return number + (ORDINAL_ENDINGS.get(number[-2:]) or ORDINAL_ENDINGS[number[-1]])


def _build_street(tagged: list) -> str | None:
    labels = [label for _, label in tagged]
    words = [word for word, _ in tagged]
    if any(not label.startswith(("AddressNumber", "StreetName")) for label in labels):
        return None
    if (
        "StreetNamePostType" not in labels
        and labels[-2:] == ["StreetName", "StreetName"]
        and words[-1] in STREET_TYPE_ABBREVIATIONS
    ):
        labels[-1] = "StreetNamePostType"  # CENTRAL EXPRESSWAY
    # 750 SOUTH ST: a direction alone before the type is the street's name
    direction_is_name = len(words) - labels.count("AddressNumber") == 2 and words[-1] in STREET_TYPE_ABBREVIATIONS
    for position, label in enumerate(labels):
        last_of_run = position + 1 == len(labels) or labels[position + 1] != label
        if label == "AddressNumber":
            words[position] = _NUMBERS.get(words[position], words[position])
        elif label.endswith("Directional") and "StreetName" in labels and not direction_is_name:
            words[position] = DIRECTIONAL_REPLACEMENTS.get(words[position], words[position])
        elif label.endswith("Type") and last_of_run:
            if not (label == "StreetNamePreType" and words[position] in _NAME_WORDS_READ_AS_TYPES):
                words[position] = STREET_TYPE_ABBREVIATIONS.get(words[position], words[position])
        elif (
            label == "StreetName"
            and labels[position + 1 : position + 2] == ["StreetNamePostType"]
            and "StreetNamePreType" not in labels
            and position
            and labels[position - 1] != "StreetName"
        ):
            words[position] = _to_ordinal(words[position])  # 9 W 57 ST
    return " ".join(_drop_type_typed_twice(words))


def _drop_type_typed_twice(words: list[str]) -> list[str]:
    # 320 W 31 ST STREET: a street type typed twice is written once; 8 8 MILE RD and BORA BORA keep both words.
    kept = []
    for word in words:
        typed_twice = bool(kept) and word == kept[-1] and word in _STREET_TYPES
        if not typed_twice:
            kept.append(word)
    return kept


def _build_unit(text: str) -> str:
    parts, kind = [], ""
    for word in text.replace("#", " # ").split():
        number = re.fullmatch(rf"(\d+){ORDINAL_ENDING}", _ORDINALS.get(word, word))
        if word in _UNIT_TYPES:
            if _UNIT_TYPES[word] == "FL" and parts and parts[-1].startswith("# "):
                parts[-1] = "FL " + parts[-1][2:]  # 5TH FLOOR
            elif not (word == "#" and kind):
                kind = _UNIT_TYPES[word]  # PMB #333 is PMB 333
        elif len(word) == 1 and word.isalpha() and parts and not kind:
            parts[-1] += word  # APT 10 F is APT 10F
        elif word not in MISSING_VALUES:
            parts.append(f"{kind or '#'} {number.group(1) if number else word}")
            kind = ""
    return " ".join(dict.fromkeys(parts)) or (kind if kind in _NEEDS_NO_ID else "")


def _strip_line_extras(text: str) -> str:
    # C/O JFI 410 PARK AVENUE; C/O MICHAEL MADDIN 3257 PARKLAND, the street cut after one word
    text = re.sub(rf"^{_CARE_OF}\D*(?=\d+ \S)", "", text)
    # 13764RIVOLI
    text = re.sub(rf"^(\d+)(?!{ORDINAL_ENDING}\b)([A-Z]{{3,}})\b", r"\1 \2", text)
    # the unit typed first
    text = re.sub(rf"^({_UNIT_FIRST} [\w-]+) (\d+ [A-Z].*)$", r"\2 \1", text)
    if text[:1].isdigit():
        # 100 POND ST C/O IRVING KEMPNER
        text = re.sub(rf"(?<=\w) {_CARE_OF}.*$", "", text)
    return text


def _find_street_end(tagged: list[tuple[str, str]]) -> int:
    # Where the street words end; HIGHWAY 101 (a road number) and RICHMOND D (a cut-off type) stay street.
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


@cache
def parse_line(line: str) -> tuple[str, str] | None:
    """(street, unit) of one filed line; None when the parser cannot name every word."""
    text = _strip_punctuation(line)
    if "@" in text:
        return "", ""  # an email address is no street
    text = _strip_line_extras(text)
    if not text:
        return "", ""
    if box := _PO_BOX.match(text):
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


def _get_initials(text: str) -> str:
    return "".join(word[0] for word in text.split())


def _is_unit_with_id(text: str, state: str, zipcode: str) -> bool:
    # FL 4 and STE 2 are a unit, in Florida and in Sterling too; the state with the first digits of its ZIP (FL 334)
    # is the place.
    words = text.split()
    if len(words) != 2 or words[0] not in _UNIT_TYPES or words[0] == "#":
        return False
    if not any(char.isdigit() for char in words[1]):
        return False
    return not (words[0] == state and len(words[1]) >= 3 and zipcode.startswith(words[1]))


def _repeats_the_place(text: str, city: str, state: str, zipcode: str) -> bool:
    # The city, state and ZIP again, often cut by the field: BALT MD, NEW, # LA, ANTA GA3034, FL USA, LOUI MO
    # (SAINT LOUIS), CINC OH (CINCINNATI, a USPS name of the ZIP), FL BOCARA (BOCA RATON).
    if _is_unit_with_id(text, state, zipcode):
        return False
    words = [word for word in re.sub(r"[#\d]", " ", text).split() if word not in _COUNTRY_WORDS and word != state]
    rest = " ".join(words)
    if not rest:
        return bool(re.sub(r"[#\d ]", "", text))
    letters = _keep_letters(rest)
    if len(letters) < 2:
        return False
    if _keep_letters(city).startswith(letters) or _get_initials(city) == rest:
        return True
    if len(rest) < 4:
        return False
    for name in (city, *_zip_city_names(zipcode)):
        cut_word = any(word.startswith(rest) for word in name.split())
        if cut_word or name.endswith(rest) or _keep_letters(name).startswith(letters):
            return True
    return False


def _drop_place_after_street(line: str, city: str, state: str, zipcode: str) -> list[str]:
    # 22649 SHAKER BLVD BEACHWOOD OH 441: the place typed after the street. A part of the city, the rest cut by the
    # field, after a street type: 490 HOLIDAY DRIVE, HALLANDALE BEAC. One word of it counts only when a comma or a
    # period sets it off, since it can be the street's own (55 CENTRAL PARK WEST in WEST NEW YORK).
    words = _strip_punctuation(line).split()
    if len(city) < 4:
        return words
    place = f"{city} {state} {zipcode}"
    last_piece = _strip_punctuation(re.split(r"[.,;]", line)[-1])
    for place_start in range(3, len(words)):
        tail = " ".join(words[place_start:])
        if len(tail) < 4 or not (place.startswith(tail) or f"{city} {zipcode}".startswith(tail)):
            continue
        after_type = words[place_start - 1] in STREET_TYPE_ABBREVIATIONS
        if len(tail) >= len(city) or (after_type and (" " in tail or tail == last_piece)):
            return words[:place_start]
    return words


def _read_unnamed_second_line(street_2: str) -> tuple[str, str]:
    # A second line the parser cannot name: NUM 303 is a unit, a designator alone or a line naming who receives
    # the mail (C/O, ATTN) is nothing, the rest stays as filed (PH, BOX 346).
    alone = _strip_punctuation(street_2).replace("#", " # ").split()
    if len(alone) <= 2 and alone[0] in _UNIT_TYPES:
        return "", _build_unit(street_2)
    if re.match(_CARE_OF, street_2):
        return "", ""
    return "", _strip_punctuation(street_2)


def standard_street(street_1: str, street_2: str, city: str, state: str, zipcode: str) -> tuple[str, str]:
    """Return the two street lines in standard form: the street, then the unit."""
    if street_2 and city and _repeats_the_place(_strip_punctuation(street_2), city, state, zipcode):
        street_2 = ""
    words = _drop_place_after_street(street_1, city, state, zipcode)
    # BOX 137 alone on the first line
    street_1 = re.sub(r"^BOX (?=\d+$)", "PO BOX ", " ".join(words))
    # A house number filed alone, its street left out (2655): the house, not a unit, kept as filed.
    if street_1.isdigit() and not street_2:
        return street_1, ""
    first, second = parse_line(street_1), parse_line(street_2)
    if first is None and second and second[0] and re.match(_CARE_OF, street_1):
        return second  # C/O a company, then the street
    one = first if first is not None else (street_1, "")
    two = second if second is not None else _read_unnamed_second_line(street_2)
    if one[0] and two[0] and two[0] != one[0]:
        return one[0], " ".join(part for part in (one[1], *two) if part)  # a second street line
    units = dict.fromkeys((one[1], two[1]))
    return one[0] or two[0], " ".join(part for part in units if part)


def _spell_out_city(city: str) -> str:
    # ST LOUIS and FT WORTH in full; a last word with no vowel is a USPS short form (MOUNTAIN BRK, MAYFIELD HTS).
    words = [CITY_ABBREVIATIONS.get(word, word) for word in _strip_punctuation(city).split()]
    if len(words) > 1 and not set(words[-1]) & set("AEIOUY"):
        words[-1] = LONGHAND_STREET_TYPES.get(words[-1], words[-1])
    return " ".join(words)


def _keep_letters(text: str) -> str:
    return re.sub(r"[^A-Z]", "", text)


def _is_shortening(short: str, full: str) -> bool:
    # The word counts are compared on the next line, so the two sides may differ here.
    pairs = list(zip(short.split(), full.split(), strict=False))
    if len(short.split()) != len(full.split()) or short == full:
        return False
    for word, whole in pairs:
        letters = iter(whole)
        if word[0] != whole[0] or not all(char in letters for char in word):
            return False
        if len(word) > 4 and set(whole) - set(word) - set("AEIOU"):
            return False  # NEWTON is no short form of NEWTONVILLE
    return True


def _find_full_zip_names(zipcode: str) -> list[str]:
    listed = [_spell_out_city(name) for name in zip_place(zipcode[:5])[1] if set(name.split()[-1]) & set("AEIOUY")]
    # USPS lists its own short forms too (PARADISE VLY, SLC): only the full names are answers
    full_names = (
        name
        for name in listed
        if not any(_is_shortening(name, other) or _get_initials(other) == name for other in listed)
    )
    return list(dict.fromkeys(full_names))


def standard_city(city: str, zipcode: str) -> str:
    """Return the city in full, read through the USPS names of its ZIP: no short form, no slip of a letter."""
    full = _spell_out_city(city)
    names = _find_full_zip_names(zipcode)
    full_letters = _keep_letters(full)
    same_letters = [name for name in names if _keep_letters(name) == full_letters]
    if same_letters:
        return same_letters[0]
    shortened = [
        name
        for name in names
        if _is_shortening(full, name) or (" " in name and len(full) >= 2 and _get_initials(name) == full)
    ]
    if shortened:
        return max(shortened, key=len)
    allowed = 2 if len(full_letters) >= 10 else 1
    slipped = [
        name for name in names if len(full_letters) >= 5 and OSA.distance(_keep_letters(name), full_letters) <= allowed
    ]
    if len(slipped) == 1:
        return slipped[0]
    return full


@cache
def _zip_city_names(zipcode: str) -> frozenset[str]:
    return frozenset(standard_city(name, zipcode) for name in zip_place(zipcode)[1])


def city_is_in_zip(city: str, zipcode: str) -> bool:
    """Say whether a city, as standard_city writes it, is a USPS city of the ZIP (MOUNTAIN BROOK, 35213)."""
    return city in _zip_city_names(zipcode)


def settle_state_and_zip(df: pd.DataFrame) -> None:
    """Settle a ZIP of another state: the state is wrong when the city belongs to the ZIP, else the ZIP is."""
    zips, states, cities = (filled_text(df[f"contributor_{field}"]) for field in ("zip", "state", "city"))
    zip_state = zips.map(lambda zipcode: zip_place(zipcode)[0])
    conflict = zips.ne("") & states.ne("") & zip_state.ne("") & zip_state.ne(states)
    city_fits = pd.Series([city_is_in_zip(city, code) for city, code in zip(cities, zips, strict=True)], index=df.index)
    df.loc[conflict & city_fits, "contributor_state"] = zip_state[conflict & city_fits]
    df.loc[conflict & ~city_fits, "contributor_zip"] = np.nan


def standard_address(street_1: str, street_2: str, city: str, state: str, zipcode: str) -> tuple[str, ...]:
    """Return the standardized street, city, state and ZIP of one address."""
    city = _strip_punctuation(city)
    five = five_digit_zip(zipcode)
    town = standard_city(city, five)
    return (*standard_street(street_1, street_2, town, state, five), town, state, zipcode)


def standardize_addresses(df: pd.DataFrame) -> None:
    """Rewrite every address in its standard form (clean_addresses passes the US filings only)."""
    if df.empty:
        return
    columns = list(ADDRESS_FIELDS)
    filed = df[columns].fillna("").astype(str).apply(upper_text)
    distinct = filed.drop_duplicates()
    standard = {address: standard_address(*address) for address in distinct.itertuples(index=False, name=None)}
    after = pd.DataFrame([standard[address] for address in filed.itertuples(index=False, name=None)], index=filed.index)
    for position, column in enumerate(columns):
        df.loc[:, column] = after[position].replace("", np.nan)


def clear_non_street(df: pd.DataFrame) -> None:
    """Clear a street line that only repeats the donor's own name, or either line holding a placeholder (HOME, NONE)."""
    street = upper_text(df["contributor_street_1"])
    first, last = upper_text(df["contributor_first_name"]), upper_text(df["contributor_last_name"])
    is_name = (
        ((street == first) & (first.str.len() >= 3))
        | ((street == last) & (last.str.len() >= 3))
        | (street == first + " " + last)
        | (street == last + " " + first)
    )
    df.loc[is_name, "contributor_street_1"] = np.nan
    for line in ("contributor_street_1", "contributor_street_2"):
        placeholder = upper_text(df[line]).str.strip().isin(_NOT_A_STREET)
        df.loc[placeholder, line] = np.nan
