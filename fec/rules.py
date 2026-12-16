"""The reviewed decisions of data/rules: one reader and one check for its five files, read once by a command.

identity_rules.csv       who a filer is: two filings of one person, two names of different people, a held filing,
                         the one name a donor is shown under, a filed name corrected, a name's reviewed type
address_rules.csv        an address corrected, an address or a house pair read and left as filed, a filing abroad
employer_rules.csv       which company a text names: one company, spellings of one, two read and kept apart
filing_corrections.csv   reviewed cells of one filing, and the previous employer of the donor of that filing
occupations.csv          what an occupation text means: its wording, the status it states, its category

A row names a filing by its sub_id, a donor by a filing of theirs (anchor_sub_id), or a text as it reads. No
module reads a file of data/rules when it is imported: clean.py and loader.py call read_rules, changes.py and
geocode.py read the one file they need. A test gives a step its own rows, so a reviewed row changes no code test.

filing_corrections.csv is applied first, on the filed cells, before anything reads the boxes
(apply_filing_corrections): a corrected employer or occupation is then read as a filed one is, and nothing later
writes over it. A filled cell replaces the filed text and [CLEAR] empties it. A row's occupation_category is the
category of that filing (read_work), and its previous_employer the previous employer of the donor of that filing
(resolve_employers). An address is corrected by a row of address_rules.csv.
"""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from fec.clean.addresses import build_address_fixes
from fec.clean.names import NameRule, build_name_rules
from fec.clean.work import STATUS_WORDS, WorkRules, build_company_names, build_occupations
from fec.common import CLEAR, RULES_DIR, words
from fec.match.keys import IdentityRules, build_identity_rules

_FILED_BOXES = ["contributor_employer", "contributor_occupation"]


def build_filing_corrections(rows: list[dict]) -> pd.DataFrame:
    """Read the rows of filing_corrections.csv by sub_id."""
    columns = ["sub_id", *_FILED_BOXES, "occupation_category"]
    return pd.DataFrame(rows, columns=columns, dtype=object).set_index("sub_id")


def reviewed_categories(corrections: pd.DataFrame) -> pd.Series:
    """Return the category a row gives its filing, by sub_id."""
    return corrections.loc[corrections["occupation_category"].ne(""), "occupation_category"]


def apply_filing_corrections(df: pd.DataFrame, corrections: pd.DataFrame) -> None:
    """Write the reviewed employer and occupation box of each filing a row names, as if it had been filed so."""
    sub_ids = df["sub_id"].astype(str).str.strip()
    for column in _FILED_BOXES:
        cells = corrections.loc[corrections[column].ne(""), column]
        found = sub_ids[sub_ids.isin(cells.index)].map(cells)
        df.loc[found.index, column] = found.where(found.str.upper().ne(CLEAR), pd.NA)


# Every category an occupation can take.
VALID_CATEGORIES = words("category_names")


@dataclass(frozen=True)
class Action:
    """The cells a row of one action fills besides its source, and those that say which case it decides.

    Each is written as column names apart by spaces.
    """

    fills: str
    case: str


_REVIEWED = " review_status reviewed_at"
# Each file: its columns, apart by spaces, and its actions ('' for a file without an action column).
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
            # A filed name corrected: of one filing (sub_id) or as it reads (name_a); entity_type may give its type.
            "name_fix": Action("canonical_name", "sub_id name_a"),
            # The reviewed type of a name as it reads, the name unchanged.
            "entity_type": Action("name_a entity_type", "name_a"),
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
    # A row says at least one of occupation, status and category; build_occupations checks the table as a whole.
    "occupations.csv": ("text occupation status category source", {"": Action("text", "text")}),
}
# The values a cell may hold when it is filled.
_KNOWN_VALUES = {
    # proposed: a row nobody has read yet (a model's or a reader's proposal); clean.py does not apply it.
    ("identity_rules.csv", "review_status"): {"verified_fec", "verified_web", "proposed"},
    ("identity_rules.csv", "entity_type"): {"ORGANIZATION", "COMMITTEE/PAC"},
    ("filing_corrections.csv", "occupation_category"): VALID_CATEGORIES,
    ("occupations.csv", "category"): VALID_CATEGORIES,
    ("occupations.csv", "status"): STATUS_WORDS,
}
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def rule_paths(folder: Path = RULES_DIR) -> list[Path]:
    """Return the path of each rule file in folder that exists, in the order of RULE_FILES."""
    return [folder / name for name in RULE_FILES if (folder / name).exists()]


def read_rule_rows(name: str, folder: Path = RULES_DIR) -> list[dict]:
    """Read one file of data/rules, each cell stripped; stop on a row that is not a known, whole, single decision.

    A row stops the run when it has another number of cells than the header, an action the file does not know,
    an empty cell its action fills or an empty source, a value the column does not know, or a case another row
    already decides. The error names the file and the line, as a person finds it in an editor.
    """
    columns, actions = RULE_FILES[name]
    rows, decided = [], {}
    with open(folder / name, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if sorted(reader.fieldnames or ()) != sorted(columns.split()):
            raise ValueError(f"{name} has the columns {reader.fieldnames}, not {columns.split()}")
        for filed in reader:
            where = f"{name} line {reader.line_num}"
            if None in filed or None in filed.values():
                raise ValueError(f"{where} does not have one cell per column")
            row = {column: value.strip() for column, value in filed.items()}
            _check_row(name, where, row, actions)
            case = tuple((column, row[column].upper()) for column in actions[row.get("action", "")].case.split())
            if case in decided:
                raise ValueError(f"{where} decides the case of line {decided[case]} again: one decision is one row")
            decided[case] = reader.line_num
            rows.append(row)
    return rows


def _check_row(name: str, where: str, row: dict, actions: dict[str, Action]) -> None:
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


def rows_of(rows: list[dict], action: str) -> list[dict]:
    """Return the rows of one action, in file order."""
    return [row for row in rows if row["action"] == action]


@dataclass(frozen=True)
class Rules:
    """Every file of data/rules that clean.py reads, each as its step uses it."""

    identity: IdentityRules  # identity_rules.csv: who a filer is
    contributor_names: dict[str, dict[str, NameRule]]  # identity_rules.csv: name_fix and entity_type rows
    address_rules: pd.DataFrame  # address_rules.csv: fix rows
    foreign_filings: frozenset[str]  # address_rules.csv: foreign rows
    work: WorkRules  # employer_rules.csv and occupations.csv
    filing_corrections: pd.DataFrame  # filing_corrections.csv
    previous_employers: tuple[dict, ...]  # filing_corrections.csv: the rows with a previous_employer


def read_rules(folder: Path = RULES_DIR) -> Rules:
    """Read every file of data/rules that clean.py reads; a file with an invalid row stops the run."""
    identity = read_rule_rows("identity_rules.csv", folder)
    addresses = read_rule_rows("address_rules.csv", folder)
    corrections = read_rule_rows("filing_corrections.csv", folder)
    occupations = build_occupations(read_rule_rows("occupations.csv", folder))
    work = WorkRules(build_company_names(read_rule_rows("employer_rules.csv", folder)), occupations)
    return Rules(
        identity=build_identity_rules(identity),
        contributor_names=build_name_rules(identity),
        address_rules=build_address_fixes(rows_of(addresses, "fix")),
        foreign_filings=frozenset(row["match_sub_id"] for row in rows_of(addresses, "foreign")),
        work=work,
        filing_corrections=build_filing_corrections(corrections),
        previous_employers=tuple(row for row in corrections if row["previous_employer"]),
    )
