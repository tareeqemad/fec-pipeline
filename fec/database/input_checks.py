"""Read the loader's input files and check them before the database is touched.

The filings pass the quality gates of clean.py (fec/cleaning/quality_gates.py); the company offices are checked here.
"""

import pandas as pd

from fec.cleaning.quality_gates import run_quality_gates
from fec.cleaning.work.employer_status import referenced_employers
from fec.common.columns import LOADED_COLUMNS, check_input
from fec.common.files import read_pipeline_csv
from fec.common.settings import CLEANED_CSV, EMPLOYER_LOCATIONS_CSV
from fec.database.offices import ADDRESS_TRUST_VALUES, offices_under_reviewed_names, publishable_offices
from fec.rules import Rules


def _check_employer_locations(locations: pd.DataFrame) -> None:
    is_primary = locations["is_primary"].str.lower()
    primary_count = is_primary.eq("true").groupby(locations["employer_name"]).sum()
    if not primary_count.eq(1).all():
        raise ValueError("each employer must have exactly one primary location row")
    if not is_primary.isin(["true", "false"]).all():
        raise ValueError("employer_locations.csv contains an invalid is_primary value")

    has_address = locations["employer_address"].str.strip().ne("")
    known_trust = locations["address_trust"].str.strip().isin(ADDRESS_TRUST_VALUES)
    if (has_address & ~known_trust).any():
        raise ValueError("employer_locations.csv contains an invalid address_trust value")


def read_load_input(rules: Rules) -> tuple[pd.DataFrame, list[dict]]:
    """Read and check the cleaned filings and the company offices, under the reviewed company names."""
    if not CLEANED_CSV.exists():
        raise FileNotFoundError(f"{CLEANED_CSV} not found; run the pipeline first")
    df = read_pipeline_csv(CLEANED_CSV)
    locations = pd.read_csv(EMPLOYER_LOCATIONS_CSV, dtype=str, keep_default_na=False)
    locations = offices_under_reviewed_names(locations, rules.work.company_names)

    check_input("loader.py", df.columns, LOADED_COLUMNS)
    quality = run_quality_gates(df)
    if not quality["passed"]:
        raise ValueError("cleaned data failed quality gates: " + "; ".join(quality["issues"]))
    # Only the offices of companies in this data are checked.
    _check_employer_locations(locations[locations["employer_name"].isin(referenced_employers(df))])

    df["contribution_receipt_amount"] = pd.to_numeric(df["contribution_receipt_amount"])
    return df, publishable_offices(locations)
