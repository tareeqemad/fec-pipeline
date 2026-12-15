"""Tests of the geocoding stage: the cache, the coordinate checks and the two providers."""

import json
import sys

import pandas as pd
import pytest
import requests

from fec.common.columns import ContractError
from fec.geocoding import pipeline as geocoding_pipeline
from fec.geocoding import providers
from fec.geocoding.coordinate_checks import accepted_coordinates

AUSTIN = "10 MAIN ST|AUSTIN|TX|78701"


def point(lat, lng, source, country="US"):
    return {"lat": lat, "lng": lng, "source": source, "country": country}


def use_providers(monkeypatch, nominatim, census, census_batch=lambda keys: {}):
    """Replace the providers by functions taking the address fields (the batch takes the keys)."""
    monkeypatch.setattr(geocoding_pipeline, "nominatim", nominatim)
    monkeypatch.setattr(geocoding_pipeline, "census", census)
    monkeypatch.setattr(geocoding_pipeline, "census_batch", census_batch)


def test_an_accepted_census_point_is_not_looked_up_again():
    entry = {"lat": 30.2672, "lng": -97.7431, "source": "census", "validated": True, "zip_checked": True}
    assert not geocoding_pipeline._needs_lookup(AUSTIN, entry)


def test_only_new_failed_or_rejected_addresses_are_looked_up():
    needs_lookup = geocoding_pipeline._needs_lookup
    assert needs_lookup(AUSTIN, None)
    assert needs_lookup(AUSTIN, {"lookup_status": "transient_fail"})
    assert not needs_lookup(AUSTIN, {"lookup_status": "not_found"})
    in_chicago = point(41.88, -87.63, "nominatim")
    assert needs_lookup(AUSTIN, in_chicago)  # outside Texas: rejected, so asked again
    assert not needs_lookup(AUSTIN, {**in_chicago, "lookup_status": "not_found"})
    assert needs_lookup(AUSTIN, {**in_chicago, "lookup_status": "transient_fail"})


def test_coordinates_are_accepted_only_for_a_street_address_in_the_right_place():
    austin = point(30.2672, -97.7431, "nominatim")
    assert accepted_coordinates(AUSTIN, austin) == (30.2672, -97.7431)
    assert accepted_coordinates(AUSTIN, {"lat": 30.2672, "lng": -97.7431, "source": "google"}) == (30.2672, -97.7431)
    assert accepted_coordinates(AUSTIN, None) is None
    assert accepted_coordinates(AUSTIN, {"lookup_status": "not_found"}) is None
    assert accepted_coordinates(AUSTIN, {**austin, "source": "zip_centroid"}) is None
    assert accepted_coordinates(AUSTIN, {**austin, "lat": 41.88, "lng": -87.63}) is None  # Chicago
    assert accepted_coordinates(AUSTIN, {**austin, "country": "MX"}) is None
    assert accepted_coordinates("PO BOX 12|AUSTIN|TX|78701", austin) is None
    assert accepted_coordinates("#10 MAIN ST|AUSTIN|TX|78701", austin) is None
    assert accepted_coordinates("|AUSTIN|TX|78701", austin) is None
    san_juan = point(18.4655, -66.1057, "nominatim", "PR")
    assert accepted_coordinates("1 CALLE SOL|SAN JUAN|PR|00901", san_juan) == (18.4655, -66.1057)
    # An address of no US state gets no map point, wherever its point is.
    assert accepted_coordinates("1 HIGH ST|LONDON||SW1A 1AA", point(51.5, -0.12, "nominatim", "GB")) is None
    assert accepted_coordinates("1 HIGH ST|LONDON|ZZ|", point(39.88, -83.44, "nominatim")) is None  # London, Ohio


def test_openstreetmap_answer_prevents_a_census_request(monkeypatch):
    calls = []
    use_providers(
        monkeypatch,
        nominatim=lambda *_args: calls.append("osm") or point(35.0466, -85.3072, "nominatim"),
        census=lambda *_args: calls.append("census") or point(35.00681, -85.25003, "census"),
    )
    found = geocoding_pipeline._look_up("1 FOUNTAIN SQUARE|CHATTANOOGA|TN|37402")
    assert found == point(35.0466, -85.3072, "nominatim")
    assert calls == ["osm"]


def test_rejected_openstreetmap_answer_tries_census_with_same_address(monkeypatch):
    address = ("10 S LA SALLE ST", "CHICAGO", "IL", "60603")
    calls = []
    use_providers(
        monkeypatch,
        nominatim=lambda *args: calls.append(("osm", args)) or point(30.2672, -97.7431, "nominatim"),
        census=lambda *args: calls.append(("census", args)) or point(41.8814, -87.6324, "census"),
    )
    assert geocoding_pipeline._look_up("|".join(address)) == point(41.8814, -87.6324, "census")
    assert calls == [("osm", address), ("census", address)]


def test_a_po_box_and_an_address_abroad_are_not_sent_to_a_provider(monkeypatch):
    def unexpected(*_args):
        raise AssertionError("no provider should be asked")

    use_providers(monkeypatch, unexpected, unexpected)
    assert geocoding_pipeline._look_up("PO BOX 12|AUSTIN|TX|78701") is None
    assert geocoding_pipeline._look_up("1 HIGH ST|LONDON||SW1A 1AA") is None
    assert geocoding_pipeline._look_up("27 BAY ST|NASSAU BAHAMAS|ZZ|") is None


def _unavailable(*_args):
    raise providers.GeocoderUnavailableError("Nominatim HTTP 503")


def test_lookups_are_saved_in_the_cache_file_format(tmp_path, monkeypatch):
    cache_path = tmp_path / "geocode_cache.json"
    found, missed, down = "1 A ST|AUSTIN|TX|78701", "2 B ST|AUSTIN|TX|78701", "3 C ST|AUSTIN|TX|78701"
    moved, kept, abroad = "4 D ST|AUSTIN|TX|78701", "5 E ST|AUSTIN|TX|78701", "1 HIGH ST|LONDON||SW1A 1AA"
    in_chicago = {"lat": 41.88, "lng": -87.63, "source": "google"}
    cache = {moved: dict(in_chicago), kept: {"lat": 30.3, "lng": -97.7, "source": "google"}}
    answers = {found: point(30.2672, -97.7431, "nominatim"), missed: None, moved: None}

    def nominatim(*address):
        key = "|".join(address)
        return _unavailable() if key == down else answers[key]

    use_providers(monkeypatch, nominatim, census=lambda *_address: None)
    monkeypatch.setattr(geocoding_pipeline, "GEOCODE_CACHE_JSON", cache_path)
    monkeypatch.setattr(
        geocoding_pipeline, "foreign_address_mask", lambda df, _foreign: df["contributor_city"].eq("LONDON")
    )
    addresses = [key.split("|") for key in (found, missed, down, moved, kept, found, abroad)] + [[None] * 4]
    columns = ["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]
    df = pd.DataFrame(addresses, columns=columns)

    geocoding_pipeline.geocode_addresses(df, cache, frozenset())

    assert cache_path.read_text(encoding="utf-8") == json.dumps(cache, ensure_ascii=False)
    assert geocoding_pipeline.read_geocode_cache() == cache
    assert cache == {
        moved: {**in_chicago, "lookup_status": "not_found"},
        kept: {"lat": 30.3, "lng": -97.7, "source": "google"},
        found: {**point(30.2672, -97.7431, "nominatim"), "lookup_status": "found"},
        missed: {"lookup_status": "not_found"},
        down: {"lookup_status": "transient_fail"},
    }
    assert list(cache[found]) == ["lat", "lng", "source", "country", "lookup_status"]

    df = geocoding_pipeline.apply_coordinates(df, cache, frozenset())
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
    use_providers(monkeypatch, _unavailable, _unavailable, lambda keys: asked.append(keys) or answers)
    monkeypatch.setattr(geocoding_pipeline, "GEOCODE_CACHE_JSON", tmp_path / "geocode_cache.json")
    monkeypatch.setattr(geocoding_pipeline, "ADDRESS_REVIEW_CSV", tmp_path / "address_review.csv")
    columns = ["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]
    df = pd.DataFrame([key.split("|") for key in (new, old, corrected, "PO BOX 1|AUSTIN|TX|78701")], columns=columns)
    df["sub_id"], df["contributor_street_2"], df["donor_key"] = ["1", "2", "3", "4"], "", ["a", "b", "c", "d"]

    geocoding_pipeline.geocode_addresses(df, cache, frozenset())
    assert asked == [[new, old, corrected]]  # a PO box is never sent
    assert cache[new] == {**point(30.2, -97.7, "census"), "census_check": "Exact"}  # an exact match keeps no address
    assert cache[old] == {**point(30.27, -97.74, "nominatim"), "census_check": "No_Match"}  # its point stays
    assert cache[corrected]["lat"] == 30.28 and cache[corrected]["census_check"] == "Non_Exact"

    # Both have a point at the house from OpenStreetMap: they exist, and the review list is empty.
    geocoding_pipeline.write_address_review(df, cache, frozenset(), ())
    assert pd.read_csv(tmp_path / "address_review.csv", dtype=str).empty
    # No map found 2 B ST: it is listed.
    cache[old] = {"lookup_status": "not_found", "census_check": "No_Match"}
    geocoding_pipeline.write_address_review(df, cache, frozenset(), ())
    review = pd.read_csv(tmp_path / "address_review.csv", dtype=str)
    assert review["street"].tolist() == ["2 B ST"] and review["census_check"].tolist() == ["No_Match"]


def test_an_address_no_lookup_found_takes_a_later_census_point_and_is_listed_until_then(tmp_path, monkeypatch):
    missed = "2 B ST|AUSTIN|TX|78701"
    monkeypatch.setattr(geocoding_pipeline, "ADDRESS_REVIEW_CSV", tmp_path / "address_review.csv")
    df = pd.DataFrame(
        [missed.split("|")],
        columns=["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"],
    )
    df["sub_id"], df["contributor_street_2"], df["donor_key"] = "1", "", "a"
    # The Census found it exactly but gave no point at its house: no map placed it, so it is listed.
    cache = {missed: {"lookup_status": "not_found", "census_check": "Exact"}}
    geocoding_pipeline.write_address_review(df, cache, frozenset(), ())
    review = pd.read_csv(tmp_path / "address_review.csv", dtype=str)
    assert review[["street", "lookup_status"]].values.tolist() == [["2 B ST", "not_found"]]

    geocoding_pipeline._record_census_check(missed, {"census_check": "Exact", "lat": 30.2, "lng": -97.7}, cache)
    assert accepted_coordinates(missed, cache[missed]) == (30.2, -97.7)
    assert cache[missed]["source"] == "census"
    geocoding_pipeline.write_address_review(df, cache, frozenset(), ())
    assert pd.read_csv(tmp_path / "address_review.csv", dtype=str).empty


def test_nothing_to_look_up_leaves_the_cache_file_alone(tmp_path, monkeypatch):
    use_providers(monkeypatch, _unavailable, _unavailable)
    monkeypatch.setattr(geocoding_pipeline, "GEOCODE_CACHE_JSON", tmp_path / "geocode_cache.json")
    assert geocoding_pipeline.read_geocode_cache() == {}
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
    geocoding_pipeline.geocode_addresses(df, {AUSTIN: point(30.2672, -97.7431, "census")}, frozenset())
    assert not (tmp_path / "geocode_cache.json").exists()


class Response:
    def __init__(self, status_code=200, data=None):
        self.status_code = status_code
        self.ok = status_code < 400
        self.data = data

    def json(self):
        return self.data


@pytest.fixture
def web(monkeypatch):
    """Answer provider requests from a prepared list; record requests and sleeps."""
    seen = {"responses": [], "requests": [], "sleeps": []}

    def get(url, params, headers, timeout):
        seen["requests"].append((url, params, headers, timeout))
        response = seen["responses"].pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(providers.requests, "get", get)
    monkeypatch.setattr(providers.time, "sleep", seen["sleeps"].append)
    monkeypatch.setattr(providers.time, "monotonic", lambda: 1000.0)
    monkeypatch.setattr(providers, "_last_nominatim_request", float("-inf"))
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
    assert providers.nominatim("10 MAIN ST", "AUSTIN", "TX", "78701") == point(30.2672, -97.7431, "nominatim")
    params = {
        "q": "10 MAIN ST, AUSTIN, TX, 78701",
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 1,
        "countrycodes": "us",
    }
    assert web["requests"] == [(providers.NOMINATIM_URL, params, {"User-Agent": providers.NOMINATIM_USER_AGENT}, 10)]


def test_nominatim_refuses_an_area_another_house_or_another_state(web):
    street = {**HOUSE, "category": "highway", "type": "residential", "addresstype": "road"}
    other_house = {**HOUSE, "address": {**HOUSE["address"], "house_number": "12"}}
    other_state = {**HOUSE, "address": {**HOUSE["address"], "ISO3166-2-lvl4": "US-OK"}}
    other_zip = {**HOUSE, "address": {**HOUSE["address"], "postcode": "78702"}}
    for results in ([], [street], [other_house], [other_state], [other_zip]):
        web["responses"] = [Response(200, results)]
        assert providers.nominatim("10 MAIN ST", "AUSTIN", "TX", "78701") is None


def test_nominatim_asks_for_a_territory_under_its_own_code_too(web):
    web["responses"] = [Response(200, [])]
    providers.nominatim("1 CALLE SOL", "SAN JUAN", "PR", "00901")
    assert web["requests"][0][1]["countrycodes"] == "us,pr"


def test_nominatim_requests_are_15_seconds_apart(web, monkeypatch):
    web["responses"] = [Response(200, []), Response(200, [])]
    providers.nominatim("10 MAIN ST", "AUSTIN", "TX", "78701")
    monkeypatch.setattr(providers.time, "monotonic", lambda: 1004.0)
    providers.nominatim("10 MAIN ST", "AUSTIN", "TX", "78701")
    assert web["sleeps"] == [11.0]


def test_a_busy_provider_is_retried_twice_then_reported_unavailable(web):
    web["responses"] = [Response(503), requests.exceptions.Timeout("slow"), Response(429)]
    with pytest.raises(providers.GeocoderUnavailableError, match="Census HTTP 429"):
        providers.census("10 MAIN ST", "AUSTIN", "TX", "78701")
    assert web["sleeps"] == [1, 2]

    web["responses"] = [Response(403)]
    with pytest.raises(providers.GeocoderUnavailableError, match="Census HTTP 403"):
        providers.census("10 MAIN ST", "AUSTIN", "TX", "78701")
    web["responses"] = [Response(200, {"unexpected": "shape"})]
    with pytest.raises(providers.GeocoderUnavailableError, match="Invalid Census response"):
        providers.census("10 MAIN ST", "AUSTIN", "TX", "78701")
    assert web["responses"] == []


def test_census_reads_a_match_of_the_same_house_and_place(web):
    match = {
        "matchedAddress": "10 MAIN ST, AUSTIN, TX, 78701",
        "coordinates": {"x": -97.7431, "y": 30.2672},
        "addressComponents": {"state": "TX", "zip": "78701"},
    }
    other_house = {**match, "matchedAddress": "12 MAIN ST, AUSTIN, TX, 78701"}
    other_zip = {**match, "addressComponents": {"state": "TX", "zip": "78799"}}
    web["responses"] = [
        Response(200, {"result": {"addressMatches": matches}}) for matches in ([match], [], [other_house], [other_zip])
    ]

    assert providers.census("10 MAIN ST", "AUSTIN", "TX", "78701") == point(30.2672, -97.7431, "census")
    assert [providers.census("10 MAIN ST", "AUSTIN", "TX", "78701") for _ in range(3)] == [None, None, None]
    params = {"address": "10 MAIN ST, AUSTIN, TX, 78701", "benchmark": "Public_AR_Current", "format": "json"}
    assert web["requests"][0] == (providers.CENSUS_URL, params, None, 10)


def test_nominatim_settings_come_from_the_environment(monkeypatch):
    from fec.geocoding import providers

    sent = []

    def fake_get_json(provider, url, params, headers):
        sent.append((url, headers))
        return []

    monkeypatch.setattr(providers, "_get_json", fake_get_json)
    providers.nominatim("1 MAIN ST", "AUSTIN", "TX", "78701")
    monkeypatch.setenv("NOMINATIM_URL", "http://localhost:8080/search")
    monkeypatch.setenv("NOMINATIM_USER_AGENT", "my project")
    providers.nominatim("1 MAIN ST", "AUSTIN", "TX", "78701")

    assert sent[0] == (providers.NOMINATIM_URL, {"User-Agent": providers.NOMINATIM_USER_AGENT})
    assert sent[1] == ("http://localhost:8080/search", {"User-Agent": "my project"})
    assert providers._seconds_between_nominatim_requests(providers.NOMINATIM_URL) == 15.0
    assert providers._seconds_between_nominatim_requests("http://localhost:8080/search") == 1.0
    monkeypatch.setenv("NOMINATIM_DELAY_SECONDS", "5")
    assert providers._seconds_between_nominatim_requests(providers.NOMINATIM_URL) == 15.0
    assert providers._seconds_between_nominatim_requests("http://localhost:8080/search") == 5.0


def test_cache_only_asks_no_provider_and_leaves_an_uncached_address_without_a_point(tmp_path, monkeypatch):
    def must_not_be_asked(*_address):
        raise AssertionError("--cache-only asked a map service")

    use_providers(monkeypatch, must_not_be_asked, must_not_be_asked, must_not_be_asked)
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
    monkeypatch.setattr(geocoding_pipeline, "GEOCODE_CACHE_JSON", cache_path)
    monkeypatch.setattr(geocoding_pipeline, "ADDRESS_REVIEW_CSV", tmp_path / "address_review.csv")
    monkeypatch.setattr(geocoding_pipeline, "CLEANED_CSV", cleaned)
    monkeypatch.setattr(geocoding_pipeline, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(geocoding_pipeline, "read_pipeline_csv", lambda _path: df)
    monkeypatch.setattr(geocoding_pipeline, "check_input", lambda *_args: None)
    monkeypatch.setattr(geocoding_pipeline, "check_output", lambda *_args: None)
    monkeypatch.setattr(geocoding_pipeline, "CLEAN_COLUMNS", tuple(df.columns))
    monkeypatch.setattr(geocoding_pipeline, "LOADED_COLUMNS", [*df.columns, "latitude", "longitude"])
    monkeypatch.setattr(geocoding_pipeline, "write_csv_atomic", lambda frame, _path: saved.update(frame=frame))
    # The house report reads donor columns this frame lacks; it is tested in test_addresses.py.
    monkeypatch.setattr(geocoding_pipeline, "write_house_spellings", lambda _frame, _cache, _foreign, _read: None)
    # No reviewed row: the foreign filings and the addresses left as filed are none.
    monkeypatch.setattr(geocoding_pipeline, "read_foreign_filings", frozenset)
    monkeypatch.setattr(geocoding_pipeline, "read_addresses_left_as_filed", tuple)
    monkeypatch.setattr(sys, "argv", ["geocode.py", "--cache-only"])

    geocoding_pipeline.main()

    assert saved["frame"]["latitude"].tolist()[0] == 30.2672
    assert pd.isna(saved["frame"]["latitude"].tolist()[1])
    assert json.loads(cache_path.read_text(encoding="utf-8")) == {AUSTIN: point(30.2672, -97.7431, "census")}

    # A step that changed a column clean.py wrote stops before the cleaned file is saved.
    written = []
    monkeypatch.setattr(geocoding_pipeline, "write_csv_atomic", lambda _frame, path: written.append(path))
    add_points = geocoding_pipeline.apply_coordinates
    monkeypatch.setattr(
        geocoding_pipeline,
        "apply_coordinates",
        lambda frame, *rest: add_points(frame, *rest).assign(contributor_city="DALLAS"),
    )
    with pytest.raises(ContractError):
        geocoding_pipeline.main()
    assert cleaned not in written
