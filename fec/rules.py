"""Read and check the five files of reviewed decisions."""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from fec import common, paths, publication
from fec.clean import addresses, names, work
from fec.match import keys

_FILED_BOXES = ["contributor_employer", "contributor_occupation"]


# Every category an occupation can take.
VALID_CATEGORIES = common.get_words("category_names")


@dataclass(frozen=True)
class Action:
    """The cells one action fills and those naming its case."""

    fills: str
    case: str


_REVIEWED = " review_status reviewed_at"
RULE_FILES = {
    "identity_rules.csv": (
        "action group sub_id_a sub_id_b name_a name_b city_a state_a zip_a city_b state_b zip_b evidence"
        " review_status reviewed_at source note sub_id street_a canonical_name anchor_sub_id entity_type",
        {
            "confirm_alias": Action("sub_id_a sub_id_b name_a name_b evidence" + _REVIEWED, "sub_id_a sub_id_b"),
            "recipient_alias": Action("sub_id_a sub_id_b name_a name_b evidence" + _REVIEWED, "sub_id_a sub_id_b"),
            "review_contact": Action("sub_id_a sub_id_b name_a name_b evidence" + _REVIEWED, "sub_id_a sub_id_b"),
            "merge_keys": Action("sub_id_a sub_id_b" + _REVIEWED, "sub_id_a sub_id_b"),
            "confirm_suffix": Action("sub_id group name_a evidence" + _REVIEWED, "sub_id"),
            "separate_filings": Action("sub_id_a sub_id_b evidence" + _REVIEWED, "action sub_id_a sub_id_b"),
            "separate": Action("name_a name_b" + _REVIEWED, "name_a name_b city_a state_a zip_a city_b state_b zip_b"),
            "joint_hold": Action("sub_id group evidence" + _REVIEWED, "sub_id"),
            "joint_hold_address": Action("name_a street_a zip_a group evidence" + _REVIEWED, "name_a street_a zip_a"),
            "hold": Action("sub_id group" + _REVIEWED, "sub_id"),
            "hold_address": Action("name_a street_a zip_a group" + _REVIEWED, "name_a street_a zip_a"),
            "donor_name": Action("anchor_sub_id canonical_name" + _REVIEWED, "anchor_sub_id"),
            "name_fix": Action("canonical_name", "sub_id name_a"),
        },
    ),
    "address_rules.csv": (
        "action match_street match_state match_zip match_unit match_sub_id street unit city state zip"
        " other_street other_zip anchor_sub_id source",
        {
            "fix": Action(
                "match_street match_state street", "match_street match_state match_zip match_unit match_sub_id"
            ),
            "left_as_filed": Action("street zip", "street city state zip other_street other_zip anchor_sub_id"),
            "foreign": Action("match_sub_id", "match_sub_id"),
        },
    ),
    "employer_rules.csv": (
        "variant canonical source action anchor_sub_id",
        {
            action: Action("variant canonical", "variant canonical anchor_sub_id")
            for action in ("rename", "spelling", "apart")
        },
    ),
    "filing_corrections.csv": (
        "sub_id name contributor_employer contributor_occupation occupation_category previous_employer note source",
        {"": Action("sub_id", "sub_id")},
    ),
    "occupations.csv": ("text occupation status category source", {"": Action("text", "text")}),
}
# The values a cell may hold when it is filled.
_KNOWN_VALUES = {
    ("identity_rules.csv", "review_status"): {"verified_fec", "verified_web", "proposed"},
    ("identity_rules.csv", "entity_type"): {"ORGANIZATION", "COMMITTEE/PAC"},
    ("filing_corrections.csv", "occupation_category"): VALID_CATEGORIES,
    ("occupations.csv", "category"): VALID_CATEGORIES,
    ("occupations.csv", "status"): common.STATUS_WORDS,
}
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class Rules:
    """Every file of data/rules, as clean.py reads it."""

    identity: keys.IdentityRules  # identity_rules.csv: who a filer is
    contributor_names: names.NameRules  # identity_rules.csv: name_fix rows
    address_rules: pd.DataFrame  # address_rules.csv: fix rows
    foreign_filings: frozenset[str]  # address_rules.csv: foreign rows
    work_rules: work.WorkRules  # employer_rules.csv and occupations.csv
    filing_corrections: pd.DataFrame  # filing_corrections.csv
    previous_employers: tuple[dict, ...]  # filing_corrections.csv: the rows with a previous_employer
    named_filings: tuple[tuple[str, str], ...]  # every file: each row naming a sub_id


def find_rule_paths() -> list[Path]:
    """Return the path of each rule file."""
    return [paths.RULES_DIR / name for name in RULE_FILES]


def read_rules() -> Rules:
    """Read every rule file clean.py reads."""
    publication.require_complete()
    identity_rows = read_rule_rows(paths.IDENTITY_RULES)
    address_rows = read_rule_rows(paths.ADDRESS_RULES)
    employer_rows = read_rule_rows(paths.EMPLOYER_RULES)
    correction_rows = read_rule_rows(paths.FILING_CORRECTIONS)
    occupation_rows = read_rule_rows(paths.OCCUPATIONS)
    work_rules = work.WorkRules(work.build_company_names(employer_rows), work.build_occupations(occupation_rows))
    return Rules(
        identity=keys.build_identity_rules(identity_rows),
        contributor_names=names.build_name_rules(identity_rows),
        address_rules=addresses.build_address_fixes(common.select_action_rows(address_rows, "fix")),
        foreign_filings=frozenset(row["match_sub_id"] for row in common.select_action_rows(address_rows, "foreign")),
        work_rules=work_rules,
        filing_corrections=build_filing_corrections(correction_rows),
        previous_employers=tuple(row for row in correction_rows if row["previous_employer"]),
        named_filings=find_named_filings(
            [*identity_rows, *address_rows, *employer_rows, *correction_rows, *occupation_rows]
        ),
    )


def read_rule_rows(path: Path) -> list[dict]:
    """Read one rule file; stop on an invalid row."""
    name = path.name
    columns, actions = RULE_FILES[name]
    rows, decided = [], {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if sorted(reader.fieldnames or ()) != sorted(columns.split()):
            raise ValueError(f"{name} has the columns {reader.fieldnames}, not {columns.split()}")
        for filed in reader:
            where = f"{name} line {reader.line_num}"
            if None in filed or None in filed.values():
                raise ValueError(f"{where} does not have one cell per column")
            row = {column: value.strip() for column, value in filed.items()} | {"where": where}
            _check_row(name, where, row, actions)
            case = tuple((column, row[column].upper()) for column in actions[row.get("action", "")].case.split())
            if case in decided:
                raise ValueError(f"{where} decides the case of line {decided[case]} again: one decision is one row")
            decided[case] = reader.line_num
            rows.append(row)
    return rows


def _check_row(name: str, where: str, row: dict, actions: dict[str, Action]) -> None:
    """Stop on a rule row that is not valid."""
    action = actions.get(row.get("action", ""))
    if action is None:
        raise ValueError(f"{where} has the unknown action {row['action']!r}")
    empty = [column for column in [*action.fills.split(), "source"] if not row[column]]
    if empty:
        raise ValueError(f"{where} leaves empty: {', '.join(empty)}")
    for (file_name, column), known in _KNOWN_VALUES.items():
        if file_name == name and row[column] and row[column] not in known:
            raise ValueError(f"{where} has the unknown {column} {row[column]!r}")
    if name == "occupations.csv" and not (row["occupation"] or row["status"] or row["category"]):
        raise ValueError(f"{where} gives the text no occupation, status or category")
    if row.get("review_status") == "proposed" and row["action"] != "merge_keys":
        raise ValueError(f"{where} is proposed: only a merge_keys row can wait as a proposal")
    if row.get("reviewed_at") and not _DATE_RE.fullmatch(row["reviewed_at"]):
        raise ValueError(f"{where} has a reviewed_at that is not YYYY-MM-DD")


def build_filing_corrections(rows: list[dict]) -> pd.DataFrame:
    """Read the rows of filing_corrections.csv by sub_id."""
    columns = ["sub_id", *_FILED_BOXES, "occupation_category"]
    return pd.DataFrame(rows, columns=columns, dtype=object).set_index("sub_id")


def find_named_filings(rows: list[dict]) -> tuple[tuple[str, str], ...]:
    """Return where each row names a sub_id, and that sub_id."""
    return tuple(
        (f"{row['where']}: {column} {row[column]}", row[column])
        for row in rows
        for column in common.RULE_SUB_ID_COLUMNS
        if row.get(column)
    )


def apply_filing_corrections(df: pd.DataFrame, corrections: pd.DataFrame) -> None:
    """Write the reviewed work boxes of each named filing."""
    sub_ids = df["sub_id"]
    for column in _FILED_BOXES:
        cells = corrections.loc[corrections[column].ne(""), column]
        cells = cells.where(cells.str.upper().ne(common.CLEAR), pd.NA)
        found = sub_ids[sub_ids.isin(cells.index)]
        df.loc[found.index, column] = found.map(cells)


def get_reviewed_categories(corrections: pd.DataFrame) -> pd.Series:
    """Return the category a row gives its filing, by sub_id."""
    return corrections.loc[corrections["occupation_category"].ne(""), "occupation_category"]
