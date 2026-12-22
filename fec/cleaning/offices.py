"""Write the one publishable office of each company."""

import pandas as pd

from fec.cleaning import addresses, work
from fec.shared import common

_ADDRESS_TRUST = common.get_word_map("address_trust")


# Return each named company's publishable primary office, standardized.
def clean_employer_offices(
    locations: pd.DataFrame, company_names: work.CompanyNames, employers: list[str]
) -> pd.DataFrame:
    offices = _rename_offices(locations, company_names)
    offices = offices[offices["employer_name"].isin(employers)]
    _check_employer_offices(offices)
    publish = offices["address_trust"].map(_ADDRESS_TRUST).eq("publish")
    published = offices[offices["is_primary"].eq("True") & _has_office_place(offices) & publish]
    places = [
        addresses.standardize_office_address(
            row.employer_address, row.employer_city, row.employer_state, row.employer_zip
        )
        for row in published.itertuples()
    ]
    address = pd.DataFrame(places, columns=list(common.ADDRESS_TABLE_COLUMNS), index=published.index)
    coordinates = published[["employer_latitude", "employer_longitude"]].set_axis(list(common.POINT_COLUMNS), axis=1)
    return pd.concat([published[["employer_name"]], address, coordinates], axis=1)


# Put each office under its company's reviewed name.
def _rename_offices(locations: pd.DataFrame, company_names: work.CompanyNames) -> pd.DataFrame:
    reviewed = locations["employer_name"].map(lambda name: work.get_employer_spelling(name, company_names))
    offices = locations.assign(employer_name=reviewed, joined=reviewed.ne(locations["employer_name"]))
    offices = offices.sort_values("joined", kind="stable")
    address = ["employer_name", "employer_address", "employer_city", "employer_state", "employer_zip"]
    offices = offices[~(offices["joined"] & (~_has_office_place(offices) | offices.duplicated(address)))]
    primary = offices["is_primary"].eq("True")
    first_primary = offices[primary].drop_duplicates("employer_name").index
    offices.loc[primary & offices["joined"] & ~offices.index.isin(first_primary), "is_primary"] = "False"
    return offices.drop(columns="joined")


# Mark the offices with a street or a city.
def _has_office_place(offices: pd.DataFrame) -> pd.Series:
    street, city = common.strip_text(offices["employer_address"]), common.strip_text(offices["employer_city"])
    return street.ne("") | city.ne("")


# Stop on a company without exactly one primary office.
def _check_employer_offices(offices: pd.DataFrame) -> None:
    if not offices["is_primary"].isin(["True", "False"]).all():
        raise ValueError("employer_locations.csv has an is_primary that is not True or False")
    if not offices["is_primary"].eq("True").groupby(offices["employer_name"]).sum().eq(1).all():
        raise ValueError("employer_locations.csv: each employer the filings name needs exactly one primary office")
    has_address = offices["employer_address"].str.strip().ne("")
    if (has_address & ~offices["address_trust"].str.strip().isin(_ADDRESS_TRUST)).any():
        raise ValueError("employer_locations.csv has an address_trust that is not a word of address_trust")
