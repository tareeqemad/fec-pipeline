"""US states and territories, and foreign cities that a state tells apart."""

from fec.common.settings import REFERENCE_DIR
from fec.vocabulary.tables import CONFIG_DIR, read_rows, words

# One table for the states: the database loads its code and name columns, the checks here read the rest.
_STATES = read_rows(REFERENCE_DIR / "us_states.csv")
US_STATES = frozenset(row["code"] for row in _STATES)
US_STATE_NAMES = {row["code"]: row["name"].upper() for row in _STATES}
US_TERRITORIES = frozenset(row["code"] for row in _STATES if row["territory"])
# Geocoding bounds: (lat_min, lat_max, lng_min, lng_max) per state.
_BOUNDS = ("lat_min", "lat_max", "lng_min", "lng_max")
US_STATE_BBOX = {row["code"]: tuple(float(row[bound]) for bound in _BOUNDS) for row in _STATES}
# Checked against state to avoid false positives (London OH, etc.)
FOREIGN_CITIES_NO_US_STATE = words("foreign_cities_no_us_state")
# Cities abroad and in the US: flagged when filed with none of their US states.
AMBIGUOUS_CITIES: dict[str, set] = {}
for _row in read_rows(CONFIG_DIR / "ambiguous_cities.csv"):
    AMBIGUOUS_CITIES.setdefault(_row["city"], set()).add(_row["state"])
