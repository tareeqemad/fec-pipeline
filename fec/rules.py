"""Read and check reviewed decisions."""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from fec import common, paths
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
            "merge_keys": Action("sub_id_a sub_id_b" + _REVIEWED, "sub_id_a sub_id_b"),
            "separate": Action("name_a name_b" + _REVIEWED, "name_a name_b city_a state_a zip_a city_b state_b zip_b"),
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
    "employer_decisions.csv": (
        "name entity_type source address_source reason verified_address",
        {"": Action("name entity_type reason", "name")},
    ),
}
# The values a cell may hold when it is filled.
_KNOWN_VALUES = {
    "identity_rules.csv": {
        "review_status": {"verified_fec", "verified_web", "proposed"},
        "entity_type": {"ORGANIZATION", "COMMITTEE/PAC"},
    },
    "filing_corrections.csv": {"occupation_category": VALID_CATEGORIES},
    "employer_decisions.csv": {
        "entity_type": {
            "company",
            "nonprofit",
            "education",
            "government",
            "healthcare",
            "other",
            "unknown",
            "not_employer",
        },
    },
    "occupations.csv": {"category": VALID_CATEGORIES, "status": common.STATUS_WORDS},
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
    employer_decisions: list[dict]
    filing_corrections: pd.DataFrame  # filing_corrections.csv
    previous_employers: tuple[dict, ...]  # filing_corrections.csv: the rows with a previous_employer
    named_filings: tuple[tuple[str, str], ...]  # every file: each row naming a sub_id


def find_rule_paths() -> list[Path]:
    """Return the path of each rule file."""
    return [paths.RULES_DIR / name for name in RULE_FILES]


def read_rules() -> Rules:
    """Read every rule file clean.py reads."""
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
        employer_decisions=read_rule_rows(paths.EMPLOYER_DECISIONS),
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
            action = _check_row(name, row, actions)
            case = tuple((column, row[column].upper()) for column in action.case.split())
            if case in decided:
                raise ValueError(f"{where} decides the case of line {decided[case]} again: one decision is one row")
            decided[case] = reader.line_num
            rows.append(row)
    return rows


def _check_row(name: str, row: dict, actions: dict[str, Action]) -> Action:
    """Stop on a rule row that is not valid."""
    where = row["where"]
    action = actions.get(row.get("action", ""))
    if action is None:
        raise ValueError(f"{where} has the unknown action {row['action']!r}")
    empty = [column for column in [*action.fills.split(), "source"] if not row[column]]
    if empty:
        raise ValueError(f"{where} leaves empty: {', '.join(empty)}")
    for column, known in _KNOWN_VALUES.get(name, {}).items():
        if row[column] and row[column] not in known:
            raise ValueError(f"{where} has the unknown {column} {row[column]!r}")
    if name == "occupations.csv" and not (row["occupation"] or row["status"] or row["category"]):
        raise ValueError(f"{where} gives the text no occupation, status or category")
    if name == "employer_decisions.csv":
        _check_employer_evidence(row)
    if row.get("review_status") == "proposed" and row["action"] != "merge_keys":
        raise ValueError(f"{where} is proposed: only a merge_keys row can wait as a proposal")
    if row.get("reviewed_at") and not _DATE_RE.fullmatch(row["reviewed_at"]):
        raise ValueError(f"{where} has a reviewed_at that is not YYYY-MM-DD")
    return action


def _check_employer_evidence(row: dict) -> None:
    """Require evidence for each classification and verified address."""
    where = row["where"]
    classified = row["entity_type"] not in {"unknown", "not_employer"}
    if classified and not re.fullmatch(r"https?://[^/\s]+(?:/\S*)?", row["source"]):
        raise ValueError(f"{where} needs an employer source URL")
    if bool(row["address_source"]) != bool(row["verified_address"]):
        raise ValueError(f"{where} needs both verified_address and address_source")
    if row["address_source"] and (
        not classified or not re.fullmatch(r"https?://[^/\s]+(?:/\S*)?", row["address_source"])
    ):
        raise ValueError(f"{where} needs a classified employer and an address source URL")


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
