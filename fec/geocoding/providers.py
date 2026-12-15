"""Address lookups: the Census batch check of many addresses, then one query per provider.

What the batch does not place is asked of OpenStreetMap's Nominatim, then Census, with bounded retries and pacing.
"""

import csv
import io
import os
import re
import time

import requests

from fec.vocabulary.geography import US_TERRITORIES
from fec.vocabulary.tables import words

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_USER_AGENT = "FEC-Geocoder/1.0 (research project)"
NOMINATIM_SECONDS_BETWEEN_REQUESTS = 15.0
CENSUS_URL = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
# The batch form takes at most 10,000 addresses a file
# (https://geocoding.geo.census.gov/geocoder/locations/addressbatch?form); a file of 10,000 can take longer than
# the server keeps the request open, so the addresses go 2,000 at a time.
CENSUS_BATCH_URL = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
CENSUS_BATCH_SIZE = 2_000
CENSUS_BATCH_TIMEOUT = 300
TIMEOUT = 10
RETRIES = 2

# Nominatim answers of these kinds are an area or a road, not the address itself.
_AREA_TYPES = words("nominatim_area_types")
_AREA_CATEGORIES = words("nominatim_area_categories")
# Without a house number, an answer of these kinds is the place itself: a building, a shop, an office.
_PLACE_CATEGORIES = words("nominatim_place_categories")
_HOUSE_TYPES = words("nominatim_house_types")
_HOUSE_ADDRESS_TYPES = words("nominatim_house_address_types")
_HOUSE_NUMBER = re.compile(r"^\s*(\d+[A-Z]?(?:[-/]\d+[A-Z]?)?(?:\s+\d/\d)?)\b", re.IGNORECASE)
_last_nominatim_request = float("-inf")


class GeocoderUnavailableError(RuntimeError):
    """A provider failed temporarily; this is not an address miss."""


def _seconds_between_nominatim_requests(url: str) -> float:
    # The public server asks for slow use; one's own server (NOMINATIM_URL) may go faster, never under a second.
    minimum = NOMINATIM_SECONDS_BETWEEN_REQUESTS if "nominatim.openstreetmap.org" in url else 1.0
    return max(minimum, float(os.environ.get("NOMINATIM_DELAY_SECONDS", minimum)))


def _get_json(provider: str, url: str, params: dict, headers: dict | None = None) -> object:
    global _last_nominatim_request
    last_error = f"{provider} unavailable"
    for attempt in range(1 + RETRIES):
        if provider == "Nominatim":
            wait = _seconds_between_nominatim_requests(url) - (time.monotonic() - _last_nominatim_request)
            if wait > 0:
                time.sleep(wait)
            _last_nominatim_request = time.monotonic()
        try:
            response = requests.get(url, params=params, headers=headers, timeout=TIMEOUT)
            if response.status_code == 429 or response.status_code >= 500:
                last_error = f"{provider} HTTP {response.status_code}"
            elif not response.ok:
                raise GeocoderUnavailableError(f"{provider} HTTP {response.status_code}")
            else:
                return response.json()
        except requests.exceptions.RequestException as error:
            last_error = f"{provider} {type(error).__name__}"
        if attempt < RETRIES:
            time.sleep(2**attempt)
    raise GeocoderUnavailableError(last_error)


def _is_same_house_number(street: str, returned_number: str) -> bool:
    expected = _HOUSE_NUMBER.match(street)
    if expected is None:
        first_word = street.split(maxsplit=1)[0] if street.strip() else ""
        return not any(char.isdigit() for char in first_word) or first_word.upper() == returned_number.strip().upper()
    return expected.group(1).upper() == returned_number.strip().upper()


def _is_same_us_place(state: str, zipcode: str, returned_state: object, returned_zip: object) -> bool:
    if state and returned_state:
        actual_state = str(returned_state).strip().upper().removeprefix("US-")
        if actual_state != state.strip().upper():
            return False
    if not (zipcode and returned_zip):
        return True
    return str(returned_zip).strip()[:5] == zipcode.strip()[:5]


def _is_address_result(result: dict, street: str) -> bool:
    category = result.get("category", result.get("class", ""))
    kind = result.get("type", "")
    address_type = result.get("addresstype", "")
    if category in _AREA_CATEGORIES or address_type in _AREA_TYPES:
        return False
    if kind in _AREA_TYPES and category != "building":
        return False
    number = str((result.get("address") or {}).get("house_number") or "")
    if not _is_same_house_number(street, number):
        return False
    return bool(number or category in _PLACE_CATEGORIES or kind in _HOUSE_TYPES or address_type in _HOUSE_ADDRESS_TYPES)


def _read_nominatim_results(results: object, street: str, state: str, zipcode: str) -> dict | None:
    if not isinstance(results, list):
        raise ValueError("expected a result list")
    if not results or not _is_address_result(results[0], street):
        return None
    result = results[0]
    address = result.get("address") or {}
    returned_state = address.get("ISO3166-2-lvl4") or address.get("state_code")
    if not _is_same_us_place(state, zipcode, returned_state, address.get("postcode")):
        return None
    country = str(address.get("country_code") or "").upper() or None
    return {"lat": float(result["lat"]), "lng": float(result["lon"]), "source": "nominatim", "country": country}


def nominatim(street: str, city: str, state: str, zipcode: str) -> dict | None:
    """Look up a US address in OpenStreetMap; a territory is also asked under its own country code."""
    state_code = state.strip().upper()
    params = {
        "q": ", ".join(part for part in (street, city, state, zipcode) if part),
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 1,
        "countrycodes": f"us,{state_code.lower()}" if state_code in US_TERRITORIES else "us",
    }
    url = os.environ.get("NOMINATIM_URL", NOMINATIM_URL)
    headers = {"User-Agent": os.environ.get("NOMINATIM_USER_AGENT", NOMINATIM_USER_AGENT)}
    results = _get_json("Nominatim", url, params, headers)
    try:
        return _read_nominatim_results(results, street, state, zipcode)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise GeocoderUnavailableError("Invalid Nominatim response") from error


def _read_census_match(data: dict, street: str, state: str, zipcode: str) -> dict | None:
    matches = data["result"]["addressMatches"]
    if not isinstance(matches, list):
        raise ValueError("expected an address match list")
    if not matches:
        return None
    match = matches[0]
    street_text = str(match.get("matchedAddress") or "").split(",", 1)[0].strip()
    returned = _HOUSE_NUMBER.match(street_text)
    words = street_text.split()
    number = returned.group(1) if returned else (words[0] if words else "")
    if not _is_same_house_number(street, number):
        return None
    components = match.get("addressComponents") or {}
    if not _is_same_us_place(state, zipcode, components.get("state"), components.get("zip")):
        return None
    coordinates = match["coordinates"]
    return {"lat": float(coordinates["y"]), "lng": float(coordinates["x"]), "source": "census", "country": "US"}


def _post_census_batch(lines: str) -> str:
    last_error = "Census batch unavailable"
    for attempt in range(1 + RETRIES):
        try:
            files = {"addressFile": ("addresses.csv", lines, "text/csv")}
            response = requests.post(
                CENSUS_BATCH_URL, files=files, data={"benchmark": "Public_AR_Current"}, timeout=CENSUS_BATCH_TIMEOUT
            )
            if response.ok:
                return response.text
            last_error = f"Census batch HTTP {response.status_code}"
        except requests.exceptions.RequestException as error:
            last_error = f"Census batch {type(error).__name__}"
        if attempt < RETRIES:
            time.sleep(2**attempt)
    raise GeocoderUnavailableError(last_error)


def _read_census_batch_row(row: list[str], key: str) -> dict:
    # A row: id, address sent, Match / No_Match / Tie, Exact / Non_Exact, address matched, "lng,lat", ...
    if row[2] != "Match":
        return {"census_check": row[2]}
    check = {"census_check": row[3], "census_address": row[4]}
    street, _, state, zipcode = key.split("|")
    matched = [part.strip() for part in row[4].split(",")]
    number = matched[0].split()[0] if matched[0] else ""
    matched_state, matched_zip = (matched[-2], matched[-1]) if len(matched) >= 4 else ("", "")
    if _is_same_house_number(street, number) and _is_same_us_place(state, zipcode, matched_state, matched_zip):
        longitude, latitude = row[5].split(",")
        check |= {"lat": float(latitude), "lng": float(longitude)}
    return check


def census_batch(keys: list[str]) -> dict[str, dict]:
    """Check up to CENSUS_BATCH_SIZE addresses ("street|city|state|zip") in one Census batch request.

    Each answer says whether the Census found the address exactly (Exact), only after a correction (Non_Exact,
    with the address it found), more than once (Tie) or not at all (No_Match), and its point when it found it.
    """
    lines = io.StringIO()
    writer = csv.writer(lines)
    for number, key in enumerate(keys):
        writer.writerow([number, *key.split("|")])
    results = {}
    for row in csv.reader(io.StringIO(_post_census_batch(lines.getvalue()))):
        if len(row) >= 3 and row[0].isdigit():
            key = keys[int(row[0])]
            results[key] = _read_census_batch_row(row, key)
    return results


def census(street: str, city: str, state: str, zipcode: str) -> dict | None:
    """Match a US address with the Census geocoder."""
    params = {
        "address": ", ".join(part for part in (street, city, state, zipcode) if part),
        "benchmark": "Public_AR_Current",
        "format": "json",
    }
    data = _get_json("Census", CENSUS_URL, params)
    try:
        return _read_census_match(data, street, state, zipcode)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise GeocoderUnavailableError("Invalid Census response") from error
