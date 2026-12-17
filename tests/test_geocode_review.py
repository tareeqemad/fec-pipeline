"""Check address review outcomes."""

import pandas as pd

from fec import geocode


def test_review_distinguishes_pending_lookups_from_completed_misses():
    keys = pd.Series([f"{i} MAIN ST|BOSTON|MA|02110" for i in [1, 1, 2, 3, 4, 5]] + ["PO BOX 6|BOSTON|MA|02110"])
    df = pd.DataFrame({"contributor_state": "MA", "donor_key": "key", "sub_id": keys.index.astype(str)})
    cache = {
        keys[2]: {"lookup_status": "transient_fail", "census_check": "No_Match"},
        keys[3]: {"lookup_status": "not_found"},
        keys[4]: {"lat": 42.36, "lng": -71.06, "source": next(iter(geocode.STREET_LEVEL_SOURCES))},
    }
    reviewed = ({"street": "5 MAIN ST", "city": "BOSTON", "state": "MA", "zip": "02110"},)
    rows = geocode._find_unmapped_addresses(df, keys, cache, reviewed)
    assert {row["street"]: (row["reason"], row["filings"]) for row in rows} == {
        "1 MAIN ST": ("pending_lookup", 2),
        "2 MAIN ST": ("pending_lookup", 1),
        "3 MAIN ST": ("no_map", 1),
    }
