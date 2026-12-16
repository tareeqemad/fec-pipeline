"""The leader and key-accomplice rosters, read once for clean.py's report and for the loader.

A roster person the filings know is that donor: the roster adds their image, committees and card text only. A
person the filings do not know becomes a donor of their own, read as a row shaped like a filing, so that the donor,
address and employment loaders treat them like a filing without a contribution. Their employer and occupation are
read like a filing's: the reviewed company name, the category of the occupation, the work status of the two.
"""

import pandas as pd

from fec.cleaning.addresses.standard_form import standard_address
from fec.cleaning.work.employer_status import WORKING, employer_status
from fec.cleaning.work.work_fields import WorkRules, read_filing_work, tidy_box_text
from fec.common.columns import ADDRESS_COLUMNS
from fec.common.log import get_logger
from fec.common.settings import REFERENCE_DIR

logger = get_logger(__name__)

# Roster file and the prefix of its name, address and job columns.
ROSTERS = {"leaders": "leader_", "key_accomplices": "accomplice_"}

# Roster column and the filing column it fills.
FILING_COLUMNS = {
    "street_1": "contributor_street_1",
    "street_2": "contributor_street_2",
    "city": "contributor_city",
    "state": "contributor_state",
    "zip": "contributor_zip",
    "address_lat": "latitude",
    "address_lng": "longitude",
}


def _read_roster(roster: str, column_prefix: str) -> pd.DataFrame:
    people = pd.read_csv(REFERENCE_DIR / f"{roster}.csv", dtype=str, keep_default_na=False)
    people.columns = people.columns.str.removeprefix(column_prefix)
    people = people.apply(lambda column: column.str.strip())
    unnamed = people["name"].eq("")
    if unnamed.any():
        logger.warning("WARNING: %s.csv has %s rows without a name; skipped", roster, int(unnamed.sum()))
    return people[~unnamed].assign(roster=roster)


def _check_donor_keys(people: pd.DataFrame, filed_keys: set[str]) -> None:
    create = people["create_if_missing"].str.lower()
    undecided = people[~create.isin(["true", "false"])]
    if len(undecided):
        raise ValueError(f"{undecided['name'].tolist()} need create_if_missing=true or false in the roster CSV")
    keyless = people[people["donor_key"].eq("")]
    if len(keyless):
        raise ValueError(f"Missing donor_key for {keyless['name'].tolist()}")
    files = people["donor_key"].isin(filed_keys)
    unknown = people[create.eq("false") & ~files]
    if len(unknown):
        raise ValueError(f"Unknown donor_key for {unknown['name'].tolist()}; update the roster CSV")
    filer = people[create.eq("true") & files]
    if len(filer):
        raise ValueError(f"{filer['name'].tolist()} file as donors: write create_if_missing=false in the roster CSV")


def read_rosters(filed_keys: set[str]) -> pd.DataFrame:
    """Return the people of both rosters, each under their donor key.

    filed_keys are the donor keys of the cleaned filings. A roster person who files is named by their donor's key,
    which the key cache keeps from one run to the next; one who does not file has a key of their own.
    """
    people = pd.concat([_read_roster(roster, prefix) for roster, prefix in ROSTERS.items()], ignore_index=True)
    people = people.fillna("").rename(columns={"committee_id": "card_committee"})
    _check_donor_keys(people, filed_keys)
    return people


def new_donor_rows(people: pd.DataFrame, filed_keys: set[str], work: WorkRules) -> pd.DataFrame:
    """Return one row shaped like a filing for each roster person the filings do not know: the first roster's."""
    new = people[~people["donor_key"].isin(filed_keys)].drop_duplicates("donor_key")
    # leaders.csv has no name columns; its names are written LAST, FIRST.
    last_part, comma, first_part = (new["name"].str.partition(",")[part].str.strip() for part in range(3))
    first = new["first_name"].where(new["first_name"].ne("") | comma.eq(""), first_part)
    last = new["last_name"].where(new["last_name"].ne("") | comma.eq(""), last_part)

    # Read like a filing: the two boxes alone.
    boxes = zip(new["employer"], new["occupation"], first, last, strict=True)
    read = pd.DataFrame(
        [
            read_filing_work(tidy_box_text(employer, True), tidy_box_text(occupation, False), (first, last), work)
            for employer, occupation, first, last in boxes
        ],
        index=new.index,
        columns=["company", "occupation", "category", "work_status"],
    )
    status = [employer_status(*each) for each in zip(read["work_status"], read["company"], strict=True)]
    employer = read["company"].where(pd.Series(status, index=new.index, dtype=object).isin(WORKING), "")
    rows = new[["donor_key", "name", *FILING_COLUMNS]].rename(columns=FILING_COLUMNS)
    rows = rows.rename(columns={"name": "contributor_name"}).assign(
        entity_type="INDIVIDUAL",
        identity_status="confirmed",
        contributor_first_name=first.str.upper(),
        contributor_last_name=last.str.upper(),
        contributor_employer=employer,
        contributor_occupation=read["occupation"],
        occupation_category=read["category"],
        employer_status=status,
    )
    # The roster's address in the standard form of the filings (777 THIRD AVE is 777 3RD AVE): one address row each.
    standard = [standard_address(*parts) for parts in rows[ADDRESS_COLUMNS].itertuples(index=False, name=None)]
    rows[ADDRESS_COLUMNS] = pd.DataFrame(standard, index=rows.index, columns=ADDRESS_COLUMNS)
    rows = rows.replace("", None)
    for column in ("latitude", "longitude"):
        # A coordinate that is not a number stops the load, so that a typing slip is seen.
        rows[column] = pd.to_numeric(rows[column])
    return rows
