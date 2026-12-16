"""The two map services: the Census batch checks many addresses at once, Nominatim (OpenStreetMap) one at a time.

Each has one reader of its answer, which keeps a point only at the same house number in the same state and ZIP.
"""

import csv
import io
import os
import re
import time

import requests

from fec.common.places import US_TERRITORIES
from fec.common.words import words

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_USER_AGENT = "FEC-Geocoder/1.0 (research project)"
NOMINATIM_SECONDS_BETWEEN_REQUESTS = 15.0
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
    """A service failed temporarily; this is not an address miss."""


def _seconds_between_nominatim_requests(url: str) -> float:
    # The public server asks for slow use; one's own server (NOMINATIM_URL) may go faster, never under a second.
    minimum = NOMINATIM_SECONDS_BETWEEN_REQUESTS if "nominatim.openstreetmap.org" in url else 1.0
    return max(minimum, float(os.environ.get("NOMINATIM_DELAY_SECONDS", minimum)))


def _request(service: str, method: str, url: str, timeout: float, **request: object) -> requests.Response:
    # A busy service (429, 5xx) or a broken connection is asked again twice; any other refusal stops at once.
    global _last_nominatim_request
    last_error = f"{service} unavailable"
    for attempt in range(1 + RETRIES):
        if service == "Nominatim":
            wait = _seconds_between_nominatim_requests(url) - (time.monotonic() - _last_nominatim_request)
            if wait > 0:
                time.sleep(wait)
            _last_nominatim_request = time.monotonic()
        try:
            response = requests.request(method, url, timeout=timeout, **request)
            if response.ok:
                return response
            if response.status_code != 429 and response.status_code < 500:
                raise GeocoderUnavailableError(f"{service} HTTP {response.status_code}")
            last_error = f"{service} HTTP {response.status_code}"
        except requests.exceptions.RequestException as error:
            last_error = f"{service} {type(error).__name__}"
        if attempt < RETRIES:
            time.sleep(2**attempt)
    raise GeocoderUnavailableError(last_error)


def _is_same_house(street: str, state: str, zipcode: str, found: tuple[object, object, object]) -> bool:
    # The answer's house number, state and ZIP against the address asked; a part the answer lacks is not checked.
    number, found_state, found_zip = (str(part or "").strip().upper() for part in found)
    expected = _HOUSE_NUMBER.match(street)
    if expected is not None:
        same_number = expected.group(1).upper() == number
    else:
        first_word = street.split(maxsplit=1)[0].upper() if street.strip() else ""
        same_number = not any(char.isdigit() for char in first_word) or first_word == number
    same_state = not (state and found_state) or found_state.removeprefix("US-") == state.strip().upper()
    same_zip = not (zipcode and found_zip) or found_zip[:5] == zipcode.strip()[:5]
    return same_number and same_state and same_zip


def _read_nominatim_answer(results: list, street: str, state: str, zipcode: str) -> dict | None:
    if not isinstance(results, list):
        raise ValueError("expected a result list")
    if not results:
        return None
    result = results[0]
    category, kind = result.get("category", result.get("class", "")), result.get("type", "")
    address_type = result.get("addresstype", "")
    address = result.get("address") or {}
    number = str(address.get("house_number") or "")
    if category in _AREA_CATEGORIES or address_type in _AREA_TYPES or (kind in _AREA_TYPES and category != "building"):
        return None
    is_house = number or category in _PLACE_CATEGORIES or kind in _HOUSE_TYPES or address_type in _HOUSE_ADDRESS_TYPES
    found = (number, address.get("ISO3166-2-lvl4") or address.get("state_code"), address.get("postcode"))
    if not is_house or not _is_same_house(street, state, zipcode, found):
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
    response = _request("Nominatim", "GET", url, TIMEOUT, params=params, headers=headers)
    try:
        return _read_nominatim_answer(response.json(), street, state, zipcode)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise GeocoderUnavailableError("Invalid Nominatim response") from error


def _read_census_batch_row(row: list[str], key: str) -> dict:
    # A row: id, address sent, Match / No_Match / Tie, Exact / Non_Exact, address matched, "lng,lat", ...
    if row[2] != "Match":
        return {"census_check": row[2]}
    check = {"census_check": row[3], "census_address": row[4]}
    street, _, state, zipcode = key.split("|")
    matched = [part.strip() for part in row[4].split(",")]
    number = matched[0].split()[0] if matched[0] else ""
    matched_state, matched_zip = (matched[-2], matched[-1]) if len(matched) >= 4 else ("", "")
    if _is_same_house(street, state, zipcode, (number, matched_state, matched_zip)):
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
    files = {"addressFile": ("addresses.csv", lines.getvalue(), "text/csv")}
    data = {"benchmark": "Public_AR_Current"}
    response = _request("Census batch", "POST", CENSUS_BATCH_URL, CENSUS_BATCH_TIMEOUT, files=files, data=data)
    results = {}
    for row in csv.reader(io.StringIO(response.text)):
        if len(row) >= 3 and row[0].isdigit():
            results[keys[int(row[0])]] = _read_census_batch_row(row, keys[int(row[0])])
    return results
