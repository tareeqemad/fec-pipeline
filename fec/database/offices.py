"""Company offices: read the publishable ones, each company with one primary office."""

import pandas as pd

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


def publishable_offices(locations: pd.DataFrame) -> list[dict]:
    """Return the publishable offices in file order, each company with a primary office."""
    offices = []
    for row in locations.to_dict("records"):
        street = _text_or_none(row["employer_address"])
        city = _text_or_none(row["employer_city"])
        state = _text_or_none(row["employer_state"])
        # A town alone is a location; a row with neither street nor town is not.
        if row["address_trust"] not in PUBLISHABLE_ADDRESS_TRUST or (street is None and city is None):
            continue
        offices.append(
            {
                "employer_name": row["employer_name"],
                "street": street,
                "city": city,
                "state": state,
                "zip_code": _text_or_none(row["employer_zip"]),
                "latitude": _coordinate_or_none(row["employer_latitude"]),
                "longitude": _coordinate_or_none(row["employer_longitude"]),
                "is_primary": row["is_primary"].lower() == "true",
            }
        )

    # When a company's primary office is not publishable, its first publishable office becomes primary.
    companies_with_primary = {office["employer_name"] for office in offices if office["is_primary"]}
    for office in offices:
        if office["employer_name"] not in companies_with_primary:
            office["is_primary"] = True
            companies_with_primary.add(office["employer_name"])
    return offices


def office_address(office: dict) -> tuple:
    """Return the office as street_1, street_2, city, state and zip code; an office has no second street line."""
    return (office["street"], None, office["city"], office["state"], office["zip_code"])
