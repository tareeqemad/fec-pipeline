"""Load the roster tables: images, leaders with their committees, and the key accomplices' cards.

The people are read by fec/cleaning/rosters.py; those the filings do not know are loaded as donors first.
"""

from typing import Any

import pandas as pd
from psycopg2.extras import execute_values

from fec.database.filing_tables import missing_as_none, to_rows
from fec.database.reference_tables import committee_ids_by_short_name


def load_roster_tables(cur: Any, people: pd.DataFrame, donor_ids: dict[str, int]) -> None:
    """Load the images, the leaders with their committees, and the key accomplices' cards."""
    people = missing_as_none(people.replace("", None).assign(donor_id=people["donor_key"].map(donor_ids)))
    committee_ids = committee_ids_by_short_name(cur)
    unknown = sorted(set(_committee_names(people)) - set(committee_ids))
    if unknown:
        raise ValueError(f"The rosters name unknown committees {unknown}; use one of {sorted(committee_ids)}")

    # A person on both rosters keeps the image of the roster loaded last.
    images = people.dropna(subset="image_path").drop_duplicates("donor_id", keep="last")
    image_rows = to_rows(images[["donor_id", "image_path"]])
    execute_values(cur, "INSERT INTO donor_images (donor_id, image_path) VALUES %s", image_rows)

    leaders = people[people["roster"].eq("leaders")].to_dict("records")
    sql = "INSERT INTO leaders (donor_id) VALUES %s RETURNING donor_id, leader_id"
    leader_ids = dict(execute_values(cur, sql, [(leader["donor_id"],) for leader in leaders], fetch=True))
    memberships = [
        (leader_ids[leader["donor_id"]], committee_ids[short_name])
        for leader in leaders
        for short_name in _split_committee_names(leader["committee_ids"])
    ]
    execute_values(cur, "INSERT INTO leader_committees (leader_id, committee_id) VALUES %s", memberships)

    cards = people[people["roster"].eq("key_accomplices")].copy()
    cards["committee_id"] = cards["card_committee"].map(committee_ids).astype("Int64")
    # A display order that is not a number stops the load.
    cards["display_order"] = pd.to_numeric(cards["display_order"]).fillna(0).astype(int)
    execute_values(
        cur,
        "INSERT INTO key_accomplices (donor_id, sign, subtitle, body_text, committee_id, display_order) VALUES %s",
        to_rows(cards[["donor_id", "sign", "subtitle", "body_text", "committee_id", "display_order"]]),
    )


def _split_committee_names(text: str | None) -> list[str]:
    # A leader's committees are written as {AIPAC,DMFI}; blank for a leader of no committee.
    names = (text or "").strip("{}").split(",")
    return [name.strip() for name in names if name.strip()]


def _committee_names(people: pd.DataFrame) -> list[str]:
    names = [name for text in people["committee_ids"] for name in _split_committee_names(text)]
    return names + people["card_committee"].dropna().tolist()
