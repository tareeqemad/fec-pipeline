"""Ask the Census batch and OpenStreetMap; read their answers."""

import csv
import io
import time
from functools import cache

import requests

from fec.geocoding import map_points
from fec.shared import runs, word_lists

_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
_NOMINATIM_USER_AGENT = "FEC-Geocoder/1.0 (research project)"
# Seconds between requests: the public server's rule, your own server.
_PUBLIC_NOMINATIM_WAIT = 15.0
_OWN_NOMINATIM_WAIT = 1.0
_NOMINATIM_TIMEOUT = 10
_NOMINATIM_SOURCE = "nominatim"
_CENSUS_BATCH_URL = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
_CENSUS_BATCH_TIMEOUT = 300
_CENSUS_RETRY_SECONDS = 1.0
_RETRIES = 2


# When the last Nominatim request ended.
_last_nominatim_request = float("-inf")


# A service failed temporarily; this is not an address miss.
class GeocoderUnavailableError(RuntimeError):
    pass


# Check addresses in one Census batch request.
def ask_census_batch(address_keys: list[str]) -> dict[str, dict]:
    lines = io.StringIO()
    writer = csv.writer(lines)
    for number, key in enumerate(address_keys):
        writer.writerow([number, *map_points.split_address_key(key)])
    files = {"addressFile": ("addresses.csv", lines.getvalue(), "text/csv")}
    data = {"benchmark": "Public_AR_Current"}
    response = _send_request(
        "Census batch", "POST", _CENSUS_BATCH_URL, _CENSUS_BATCH_TIMEOUT, _CENSUS_RETRY_SECONDS, files=files, data=data
    )
    results = {}
    for row in csv.reader(io.StringIO(response.text)):
        if len(row) >= 3 and row[0].isdigit():
            key = address_keys[int(row[0])]
            results[key] = read_census_batch_row(row, key)
    return results


# Send a request, asking a busy service again twice.
def _send_request(
    service: str, method: str, url: str, timeout: float, retry_wait: float, **request: object
) -> requests.Response:
    last_error = f"{service} unavailable"
    for attempt in range(1 + _RETRIES):
        try:
            response = requests.request(method, url, timeout=timeout, **request)
            if response.ok:
                return response
            last_error = f"{service} HTTP {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                raise GeocoderUnavailableError(last_error)
        except requests.exceptions.RequestException as error:
            last_error = f"{service} {type(error).__name__}"
        if attempt < _RETRIES:
            time.sleep(retry_wait * 2**attempt)
    raise GeocoderUnavailableError(last_error)


# Read one row of a Census batch answer.
def read_census_batch_row(row: list[str], key: str) -> dict:
    if row[2] != "Match":
        return {"census_check": row[2]}
    check = {"census_check": row[3], "census_address": row[4]}
    matched = [part.strip() for part in row[4].split(",")]
    number = matched[0].split()[0] if matched[0] else ""
    matched_state, matched_zip = (matched[-2], matched[-1]) if len(matched) >= 4 else ("", "")
    if row[5] and _is_same_house(key, (number, matched_state, matched_zip)):
        longitude, latitude = row[5].split(",")
        check["lat"] = float(latitude)
        check["lng"] = float(longitude)
    return check


# Say whether an answer names the house asked.
def _is_same_house(key: str, found: tuple[object, object, object]) -> bool:
    street, _, state, zipcode = map_points.split_address_key(key)
    number, found_state, found_zip = (str(part or "").strip().upper() for part in found)
    same_number = street.split()[0].replace("-", "") == number.replace("-", "")
    same_state = not (state and found_state) or found_state.removeprefix("US-") == state
    same_zip = not (zipcode and found_zip) or found_zip[:5] == zipcode
    return same_number and same_state and same_zip


# Look up a US address in OpenStreetMap, at its pace.
def ask_nominatim(key: str) -> dict | None:
    global _last_nominatim_request
    address = map_points.split_address_key(key)
    state = address[2]
    params = {
        "q": ", ".join(part for part in address if part),
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 1,
        "countrycodes": f"us,{state.lower()}" if state in word_lists.US_TERRITORIES else "us",
    }
    url, user_agent, delay = _read_nominatim_settings()
    wait = delay - (time.monotonic() - _last_nominatim_request)
    if wait > 0:
        time.sleep(wait)
    try:
        response = _send_request(
            "Nominatim", "GET", url, _NOMINATIM_TIMEOUT, delay, params=params, headers={"User-Agent": user_agent}
        )
    finally:
        _last_nominatim_request = time.monotonic()
    try:
        return read_nominatim_answer(response.json(), key)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise GeocoderUnavailableError("Invalid Nominatim response") from error


# Return the Nominatim URL, user agent and wait, read once.
@cache
def _read_nominatim_settings() -> tuple[str, str, float]:
    url = runs.get_env("NOMINATIM_URL", _NOMINATIM_URL)
    public = "nominatim.openstreetmap.org" in url
    least = _PUBLIC_NOMINATIM_WAIT if public else _OWN_NOMINATIM_WAIT
    delay = max(least, float(runs.get_env("NOMINATIM_DELAY_SECONDS", least)))
    return url, runs.get_env("NOMINATIM_USER_AGENT", _NOMINATIM_USER_AGENT), delay


# Return the point of a Nominatim answer, or None.
def read_nominatim_answer(results: list[dict], key: str) -> dict | None:
    if not isinstance(results, list):
        raise ValueError("expected a result list")
    if not results:
        return None
    result = results[0]
    address = result.get("address") or {}
    number = str(address.get("house_number") or "")
    found = (number, address.get("ISO3166-2-lvl4") or address.get("state_code"), address.get("postcode"))
    if not _is_same_house(key, found):
        return None
    return {"lat": float(result["lat"]), "lng": float(result["lon"]), "source": _NOMINATIM_SOURCE}
