"""Tests of geocoding: cache, checks, map services and review."""

import json
import sys

import pandas as pd
import pytest
import requests

from fec import common, geocode, paths, rules

AUSTIN = "10 MAIN ST|AUSTIN|TX|78701"


def point(lat, lng, source, country="US"):
    """Return a cache entry with this point."""
    return {"lat": lat, "lng": lng, "source": source, "country": country}


def use_providers(monkeypatch, nominatim, census_batch=lambda keys: {}):
    """Replace the map services with these functions."""
    monkeypatch.setattr(geocode, "ask_nominatim", nominatim)
    monkeypatch.setattr(geocode, "ask_census_batch", census_batch)


def test_an_accepted_census_point_is_not_looked_up_again():
    entry = {"lat": 30.2672, "lng": -97.7431, "source": "census", "validated": True, "zip_checked": True}
    assert not geocode._needs_lookup(AUSTIN, entry)


def test_only_new_failed_or_rejected_addresses_are_looked_up():
    needs_lookup = geocode._needs_lookup
    assert needs_lookup(AUSTIN, None)
    assert needs_lookup(AUSTIN, {"lookup_status": "transient_fail"})
    assert not needs_lookup(AUSTIN, {"lookup_status": "not_found"})
    in_chicago = point(41.88, -87.63, "nominatim")
    assert needs_lookup(AUSTIN, in_chicago)
    assert not needs_lookup(AUSTIN, {**in_chicago, "lookup_status": "not_found"})
    assert needs_lookup(AUSTIN, {**in_chicago, "lookup_status": "transient_fail"})


def test_coordinates_are_accepted_only_for_a_street_address_in_the_right_place():
    austin = point(30.2672, -97.7431, "nominatim")
    assert geocode.get_accepted_coordinates(AUSTIN, austin) == (30.2672, -97.7431)
    assert geocode.get_accepted_coordinates(AUSTIN, {"lat": 30.2672, "lng": -97.7431, "source": "google"}) == (
        30.2672,
        -97.7431,
    )
    assert geocode.get_accepted_coordinates(AUSTIN, None) is None
    assert geocode.get_accepted_coordinates(AUSTIN, {"lookup_status": "not_found"}) is None
    assert geocode.get_accepted_coordinates(AUSTIN, {**austin, "source": "zip_centroid"}) is None
    assert geocode.get_accepted_coordinates(AUSTIN, {**austin, "lat": 41.88, "lng": -87.63}) is None
    assert geocode.get_accepted_coordinates(AUSTIN, {**austin, "country": "MX"}) is None
    assert geocode.get_accepted_coordinates("PO BOX 12|AUSTIN|TX|78701", austin) is None
    assert geocode.get_accepted_coordinates("#10 MAIN ST|AUSTIN|TX|78701", austin) is None
    assert geocode.get_accepted_coordinates("|AUSTIN|TX|78701", austin) is None
    san_juan = point(18.4655, -66.1057, "nominatim", "PR")
    assert geocode.get_accepted_coordinates("1 CALLE SOL|SAN JUAN|PR|00901", san_juan) == (18.4655, -66.1057)
    assert geocode.get_accepted_coordinates("1 HIGH ST|LONDON|ZZ|", point(51.5, -0.12, "nominatim", "GB")) is None
    assert geocode.get_accepted_coordinates("1 HIGH ST|LONDON|ZZ|", point(39.88, -83.44, "nominatim")) is None


def test_an_openstreetmap_answer_is_kept_only_when_accepted(monkeypatch):
    chattanooga, chicago = "1 FOUNTAIN SQUARE|CHATTANOOGA|TN|37402", "10 S LA SALLE ST|CHICAGO|IL|60603"
    use_providers(monkeypatch, nominatim=lambda *_args: point(35.0466, -85.3072, "nominatim"))
    cache = {}
    assert geocode._look_up_and_record(chattanooga, cache) == "found"
    assert geocode._look_up_and_record(chicago, cache) == "not_found"
    assert cache[chattanooga] == {**point(35.0466, -85.3072, "nominatim"), "lookup_status": "found"}
    assert cache[chicago] == {"lookup_status": "not_found"}


def test_a_po_box_and_an_address_abroad_are_not_sent_to_a_service(monkeypatch):
    def unexpected(*_args):
        """Fail when a service is asked."""
        raise AssertionError("no service should be asked")

    use_providers(monkeypatch, unexpected, unexpected)
    columns = ["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]
    addresses = ["PO BOX 12|AUSTIN|TX|78701", "1 HIGH ST|LONDON|ZZ|", "27 BAY ST|NASSAU BAHAMAS|IL|", "2655|A|MN|5"]
    df = pd.DataFrame([key.split("|") for key in addresses], columns=columns)
    df.loc[2, "contributor_state"] = "ZZ"
    cache = {}
    geocode.geocode_addresses(df, cache)
    assert cache == {}


def _unavailable(*_args):
    """Raise as an unavailable map service does."""
    raise geocode.GeocoderUnavailableError("Nominatim HTTP 503")


def test_lookups_are_saved_in_the_cache_file_format(tmp_path, monkeypatch):
    cache_path = tmp_path / "geocode_cache.json"
    found, missed, down = "1 A ST|AUSTIN|TX|78701", "2 B ST|AUSTIN|TX|78701", "3 C ST|AUSTIN|TX|78701"
    moved, kept, abroad = "4 D ST|AUSTIN|TX|78701", "5 E ST|AUSTIN|TX|78701", "1 HIGH ST|LONDON|ZZ|"
    in_chicago = {"lat": 41.88, "lng": -87.63, "source": "google"}
    cache = {moved: dict(in_chicago), kept: {"lat": 30.3, "lng": -97.7, "source": "google"}}
    answers = {found: point(30.2672, -97.7431, "nominatim"), missed: None, moved: None}

    def ask_nominatim(*address):
        """Answer each address as found, missed or unavailable."""
        key = "|".join(address)
        return _unavailable() if key == down else answers[key]

    use_providers(monkeypatch, ask_nominatim)
    monkeypatch.setattr(paths, "GEOCODE_CACHE", cache_path)
    addresses = [key.split("|") for key in (found, missed, down, moved, kept, found, abroad)] + [[None] * 4]
    columns = ["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]
    df = pd.DataFrame(addresses, columns=columns)

    geocode.geocode_addresses(df, cache)

    assert cache_path.read_text(encoding="utf-8") == json.dumps(cache, ensure_ascii=False)
    assert geocode.read_geocode_cache() == cache
    assert cache == {
        moved: {**in_chicago, "lookup_status": "not_found"},
        kept: {"lat": 30.3, "lng": -97.7, "source": "google"},
        found: {**point(30.2672, -97.7431, "nominatim"), "lookup_status": "found"},
        missed: {"lookup_status": "not_found"},
        down: {"lookup_status": "transient_fail"},
    }
    assert list(cache[found]) == ["lat", "lng", "source", "country", "lookup_status"]

    geocode.apply_coordinates(df, cache)
    assert df["latitude"].iloc[0] == 30.2672 and df["longitude"].iloc[0] == -97.7431
    assert df["latitude"].notna().tolist() == [True, False, False, False, True, True, False, False]


def test_the_census_batch_places_new_addresses_and_checks_the_old_ones(tmp_path, monkeypatch):
    new, old, corrected = "1 A ST|AUSTIN|TX|78701", "2 B ST|AUSTIN|TX|78701", "3 C ST|AUSTIN|TX|78701"
    cache = {old: point(30.27, -97.74, "nominatim"), corrected: point(30.28, -97.75, "nominatim")}
    answers = {
        new: {"census_check": "Exact", "census_address": "1 A ST, AUSTIN, TX, 78701", "lat": 30.2, "lng": -97.7},
        old: {"census_check": "No_Match"},
        corrected: {"census_check": "Non_Exact", "census_address": "3 C ST W, AUSTIN, TX, 78701", "lat": 1, "lng": 1},
    }
    asked = []
    use_providers(monkeypatch, _unavailable, lambda keys: asked.append(keys) or answers)
    monkeypatch.setattr(paths, "GEOCODE_CACHE", tmp_path / "geocode_cache.json")
    monkeypatch.setattr(paths, "ADDRESS_REVIEW_REPORT", tmp_path / "address_review.csv")
    columns = ["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]
    df = pd.DataFrame([key.split("|") for key in (new, old, corrected, "PO BOX 1|AUSTIN|TX|78701")], columns=columns)
    df["sub_id"], df["contributor_street_2"], df["donor_key"] = ["1", "2", "3", "4"], "", ["a", "b", "c", "d"]
    df["identity_status"] = "confirmed"

    geocode.geocode_addresses(df, cache)
    assert asked == [[new, old, corrected]]
    assert cache[new] == {**point(30.2, -97.7, "census"), "census_check": "Exact"}
    assert cache[old] == {**point(30.27, -97.74, "nominatim"), "census_check": "No_Match"}
    assert cache[corrected]["lat"] == 30.28 and cache[corrected]["census_check"] == "Non_Exact"

    geocode.write_address_review(df, cache, ())
    assert pd.read_csv(tmp_path / "address_review.csv", dtype=str).empty
    cache[old] = {"lookup_status": "not_found", "census_check": "No_Match"}
    geocode.write_address_review(df, cache, ())
    review = pd.read_csv(tmp_path / "address_review.csv", dtype=str)
    assert review["street"].tolist() == ["2 B ST"] and review["census_check"].tolist() == ["No_Match"]


def test_an_address_no_lookup_found_takes_a_later_census_point_and_is_listed_until_then(tmp_path, monkeypatch):
    missed = "2 B ST|AUSTIN|TX|78701"
    monkeypatch.setattr(paths, "ADDRESS_REVIEW_REPORT", tmp_path / "address_review.csv")
    df = pd.DataFrame(
        [missed.split("|")],
        columns=["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"],
    )
    df["sub_id"], df["contributor_street_2"], df["donor_key"], df["identity_status"] = "1", "", "a", "confirmed"
    cache = {missed: {"lookup_status": "not_found", "census_check": "Exact"}}
    geocode.write_address_review(df, cache, ())
    review = pd.read_csv(tmp_path / "address_review.csv", dtype=str)
    assert review[["street", "lookup_status"]].to_numpy().tolist() == [["2 B ST", "not_found"]]

    geocode._record_census_check(missed, {"census_check": "Exact", "lat": 30.2, "lng": -97.7}, cache)
    assert geocode.get_accepted_coordinates(missed, cache[missed]) == (30.2, -97.7)
    assert cache[missed]["source"] == "census"
    geocode.write_address_review(df, cache, ())
    assert pd.read_csv(tmp_path / "address_review.csv", dtype=str).empty


def test_nothing_to_look_up_leaves_the_cache_file_alone(tmp_path, monkeypatch):
    use_providers(monkeypatch, _unavailable)
    monkeypatch.setattr(paths, "GEOCODE_CACHE", tmp_path / "geocode_cache.json")
    assert geocode.read_geocode_cache() == {}
    df = pd.DataFrame(
        {
            "sub_id": ["1"],
            "contributor_street_1": ["10 MAIN ST"],
            "contributor_street_2": [""],
            "contributor_city": ["AUSTIN"],
            "contributor_state": ["TX"],
            "contributor_zip": ["78701"],
        }
    )
    geocode.geocode_addresses(df, {AUSTIN: point(30.2672, -97.7431, "census")})
    assert not (tmp_path / "geocode_cache.json").exists()


class Response:
    """A fake HTTP response."""

    def __init__(self, status_code=200, data=None):
        """Keep the status code and the data."""
        self.status_code = status_code
        self.ok = status_code < 400
        self.data = data

    def json(self):
        """Return the data."""
        return self.data


@pytest.fixture
def web(monkeypatch):
    """Answer service requests from a list; record requests and sleeps."""
    seen = {"responses": [], "requests": [], "sleeps": []}

    def request(method, url, timeout, params=None, headers=None):
        """Record the request and return the next answer."""
        seen["requests"].append((url, params, headers, timeout))
        response = seen["responses"].pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(geocode.requests, "request", request)
    monkeypatch.setattr(geocode.time, "sleep", seen["sleeps"].append)
    monkeypatch.setattr(geocode.time, "monotonic", lambda: 1000.0)
    monkeypatch.setattr(geocode, "_last_nominatim_request", float("-inf"))
    return seen


HOUSE = {
    "lat": "30.2672",
    "lon": "-97.7431",
    "category": "building",
    "type": "house",
    "addresstype": "building",
    "address": {"house_number": "10", "ISO3166-2-lvl4": "US-TX", "postcode": "78701-1234", "country_code": "us"},
}


def test_nominatim_asks_for_one_us_address_and_reads_the_house(web):
    web["responses"] = [Response(200, [HOUSE])]
    assert geocode.ask_nominatim("10 MAIN ST", "AUSTIN", "TX", "78701") == point(30.2672, -97.7431, "nominatim")
    params = {
        "q": "10 MAIN ST, AUSTIN, TX, 78701",
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 1,
        "countrycodes": "us",
    }
    assert web["requests"] == [(geocode.NOMINATIM_URL, params, {"User-Agent": geocode.NOMINATIM_USER_AGENT}, 10)]


def test_nominatim_refuses_an_area_another_house_or_another_state(web):
    street = {**HOUSE, "category": "highway", "type": "residential", "addresstype": "road"}
    other_house = {**HOUSE, "address": {**HOUSE["address"], "house_number": "12"}}
    other_state = {**HOUSE, "address": {**HOUSE["address"], "ISO3166-2-lvl4": "US-OK"}}
    other_zip = {**HOUSE, "address": {**HOUSE["address"], "postcode": "78702"}}
    for results in ([], [street], [other_house], [other_state], [other_zip]):
        web["responses"] = [Response(200, results)]
        assert geocode.ask_nominatim("10 MAIN ST", "AUSTIN", "TX", "78701") is None


def test_nominatim_asks_for_a_territory_under_its_own_code_too(web):
    web["responses"] = [Response(200, [])]
    geocode.ask_nominatim("1 CALLE SOL", "SAN JUAN", "PR", "00901")
    assert web["requests"][0][1]["countrycodes"] == "us,pr"


def test_nominatim_requests_are_15_seconds_apart(web, monkeypatch):
    web["responses"] = [Response(200, []), Response(200, [])]
    geocode.ask_nominatim("10 MAIN ST", "AUSTIN", "TX", "78701")
    monkeypatch.setattr(geocode.time, "monotonic", lambda: 1004.0)
    geocode.ask_nominatim("10 MAIN ST", "AUSTIN", "TX", "78701")
    assert web["sleeps"] == [11.0]


def test_a_busy_service_is_asked_again_twice_then_reported_unavailable(web):
    web["responses"] = [Response(503), requests.exceptions.Timeout("slow"), Response(429)]
    with pytest.raises(geocode.GeocoderUnavailableError, match="Nominatim HTTP 429"):
        geocode.ask_nominatim("10 MAIN ST", "AUSTIN", "TX", "78701")
    assert web["sleeps"] == [1, 15.0, 2, 15.0]

    web["responses"] = [Response(403)]
    with pytest.raises(geocode.GeocoderUnavailableError, match="Nominatim HTTP 403"):
        geocode.ask_nominatim("10 MAIN ST", "AUSTIN", "TX", "78701")
    web["responses"] = [Response(200, {"unexpected": "shape"})]
    with pytest.raises(geocode.GeocoderUnavailableError, match="Invalid Nominatim response"):
        geocode.ask_nominatim("10 MAIN ST", "AUSTIN", "TX", "78701")
    assert web["responses"] == []


def test_the_census_batch_keeps_a_point_only_at_the_same_house_and_place():
    key = "10 MAIN ST|AUSTIN|TX|78701"
    row = ["0", "10 MAIN ST, AUSTIN, TX, 78701", "Match", "Exact", "10 MAIN ST, AUSTIN, TX, 78701", "-97.7431,30.2672"]
    assert geocode._read_census_batch_row(row, key) == {
        "census_check": "Exact",
        "census_address": "10 MAIN ST, AUSTIN, TX, 78701",
        "lat": 30.2672,
        "lng": -97.7431,
    }
    for matched in ("12 MAIN ST, AUSTIN, TX, 78701", "10 MAIN ST, AUSTIN, TX, 78799", "10 MAIN ST, TULSA, OK, 78701"):
        assert "lat" not in geocode._read_census_batch_row([*row[:4], matched, row[5]], key)
    assert geocode._read_census_batch_row(["0", "x", "No_Match"], key) == {"census_check": "No_Match"}


def test_nominatim_settings_come_from_the_environment(monkeypatch):

    sent = []

    def fake_request(service, method, url, timeout, params, headers):
        """Record the URL and headers asked."""
        sent.append((url, headers))
        return Response(200, [])

    monkeypatch.setattr(geocode, "_send_request", fake_request)
    geocode.ask_nominatim("1 MAIN ST", "AUSTIN", "TX", "78701")
    monkeypatch.setenv("NOMINATIM_URL", "http://localhost:8080/search")
    monkeypatch.setenv("NOMINATIM_USER_AGENT", "my project")
    geocode.ask_nominatim("1 MAIN ST", "AUSTIN", "TX", "78701")

    assert sent[0] == (geocode.NOMINATIM_URL, {"User-Agent": geocode.NOMINATIM_USER_AGENT})
    assert sent[1] == ("http://localhost:8080/search", {"User-Agent": "my project"})
    assert geocode._get_nominatim_delay(geocode.NOMINATIM_URL) == 15.0
    assert geocode._get_nominatim_delay("http://localhost:8080/search") == 1.0
    monkeypatch.setenv("NOMINATIM_DELAY_SECONDS", "5")
    assert geocode._get_nominatim_delay(geocode.NOMINATIM_URL) == 15.0
    assert geocode._get_nominatim_delay("http://localhost:8080/search") == 5.0


def test_cache_only_asks_no_provider_and_leaves_an_uncached_address_without_a_point(tmp_path, monkeypatch):
    def must_not_be_asked(*_address):
        """Fail when a service is asked."""
        raise AssertionError("--cache-only asked a map service")

    use_providers(monkeypatch, must_not_be_asked, must_not_be_asked)
    cache_path = tmp_path / "geocode_cache.json"
    cache_path.write_text(json.dumps({AUSTIN: point(30.2672, -97.7431, "census")}), encoding="utf-8")
    cleaned = tmp_path / "contributions_cleaned.csv"
    cleaned.write_text("", encoding="utf-8")
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2"],
            "donor_key": ["a", "b"],
            "contributor_street_1": ["10 MAIN ST", "20 NEW ST"],
            "contributor_street_2": ["", ""],
            "contributor_city": ["AUSTIN", "AUSTIN"],
            "contributor_state": ["TX", "TX"],
            "contributor_zip": ["78701", "78701"],
        }
    )
    saved = {}
    monkeypatch.setattr(paths, "GEOCODE_CACHE", cache_path)
    monkeypatch.setattr(paths, "CLEANED_FILINGS", cleaned)
    monkeypatch.setattr(paths, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(common, "read_pipeline_csv", lambda _path: df)
    monkeypatch.setattr(common, "check_input", lambda *_args: None)
    monkeypatch.setattr(common, "CLEANED_COLUMNS", tuple(df.columns))
    monkeypatch.setattr(common, "LOADED_COLUMNS", [*df.columns, "latitude", "longitude"])
    monkeypatch.setattr(common, "write_csv_atomic", lambda frame, _path: saved.update(frame=frame))
    monkeypatch.setattr(geocode, "write_address_review", lambda _frame, _cache, _read: None)
    monkeypatch.setattr(rules, "read_rule_rows", lambda _name: [])
    monkeypatch.setattr(sys, "argv", ["geocode.py", "--cache-only"])

    geocode.main()

    assert saved["frame"]["latitude"].tolist()[0] == 30.2672
    assert pd.isna(saved["frame"]["latitude"].tolist()[1])
    assert json.loads(cache_path.read_text(encoding="utf-8")) == {AUSTIN: point(30.2672, -97.7431, "census")}

    written = []
    monkeypatch.setattr(common, "write_csv_atomic", lambda _frame, path: written.append(path))
    add_points = geocode.apply_coordinates

    def add_points_and_change_a_city(frame, *rest):
        """Add the points, then change a column clean.py wrote."""
        add_points(frame, *rest)
        frame["contributor_city"] = "DALLAS"

    monkeypatch.setattr(geocode, "apply_coordinates", add_points_and_change_a_city)
    with pytest.raises(common.ContractError):
        geocode.main()
    assert cleaned not in written
