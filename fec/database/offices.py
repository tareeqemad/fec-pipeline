"""Company offices: each company's primary office, when it is publishable."""

import pandas as pd

from fec.cleaning.addresses.standard_form import standard_address
from fec.cleaning.work.company_names import CompanyNames, reviewed_employer_name

# How far a company address is proven; only the first two are published.
ADDRESS_TRUST_VALUES = frozenset({"verified", "grounded", "corroborated", "uncorroborated"})

PUBLISHABLE_ADDRESS_TRUST = frozenset({"verified", "grounded"})


def _text_or_none(text: str) -> str | None:
    return text if text.strip() else None


def _coordinate_or_none(text: str) -> float | None:
    return float(text) if text.strip() else None


def offices_under_reviewed_names(locations: pd.DataFrame, company_names: CompanyNames) -> pd.DataFrame:
    """Put each office under its company's reviewed name, so a rule that joins two spellings joins their offices.

    A row that comes from a joined spelling is dropped when it has no address or repeats one the company has,
    and its primary mark gives way to the company's own primary office.
    """
    reviewed = locations["employer_name"].map(lambda name: reviewed_employer_name(name, company_names))
    offices = locations.assign(employer_name=reviewed, joined=reviewed.ne(locations["employer_name"]))
    # The company's own rows first, in file order; then the rows of its other spellings.
    offices = offices.sort_values("joined", kind="stable")
    address = ["employer_name", "employer_address", "employer_city", "employer_state", "employer_zip"]
    no_address = offices["employer_address"].str.strip().eq("") & offices["employer_city"].str.strip().eq("")
    offices = offices[~(offices["joined"] & (no_address | offices.duplicated(address)))]
    primary = offices["is_primary"].str.lower().eq("true")
    first_primary = offices[primary].drop_duplicates("employer_name").index
    offices.loc[primary & offices["joined"] & ~offices.index.isin(first_primary), "is_primary"] = "False"
    return offices.drop(columns="joined")


def check_employer_locations(locations: pd.DataFrame) -> None:
    """Stop on a company with no or two primary offices, or an office of unknown trust."""
    is_primary = locations["is_primary"].str.lower()
    if not is_primary.eq("true").groupby(locations["employer_name"]).sum().eq(1).all():
        raise ValueError("each employer must have exactly one primary location row")
    if not is_primary.isin(["true", "false"]).all():
        raise ValueError("employer_locations.csv contains an invalid is_primary value")
    has_address = locations["employer_address"].str.strip().ne("")
    if (has_address & ~locations["address_trust"].str.strip().isin(ADDRESS_TRUST_VALUES)).any():
        raise ValueError("employer_locations.csv contains an invalid address_trust value")


def publishable_offices(locations: pd.DataFrame) -> list[dict]:
    """Return the primary office of each company, when it is publishable, in the standard form of the filings.

    The office's street is read like a filed one: the unit goes to the second street line (848 BRICKELL AVE PH1 is
    848 BRICKELL AVE, # PH1), so an office at a donor's address is that address.
    """
    offices = []
    for row in locations.to_dict("records"):
        # A town alone is a location; a row with neither street nor town is not.
        has_place = bool(row["employer_address"].strip() or row["employer_city"].strip())
        is_primary = row["is_primary"].lower() == "true"
        if not (is_primary and has_place and row["address_trust"] in PUBLISHABLE_ADDRESS_TRUST):
            continue
        filed = (row["employer_address"], "", row["employer_city"], row["employer_state"], row["employer_zip"])
        street_1, street_2, city, state, zip_code = (_text_or_none(part) for part in standard_address(*filed))
        offices.append(
            {
                "employer_name": row["employer_name"],
                "address": (street_1, street_2, city, state, zip_code),
                "latitude": _coordinate_or_none(row["employer_latitude"]),
                "longitude": _coordinate_or_none(row["employer_longitude"]),
            }
        )
    return offices
