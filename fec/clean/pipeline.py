"""Clean the raw FEC filings, match donors, check and save the cleaned CSV.

Run: python clean.py

Steps, in the order clean and main run them:
    1. read_pipeline_csv         data/raw/contributions.csv; read_rules reads data/rules once
    2. _read_filings             drop a repeated sub_id; read the dates, the FEC's person flag and the generation
    3. apply_filing_corrections  the reviewed work boxes of single filings, written on the filed cells
    4. read_names                each name and entity type: a reviewed row, else the FEC's code, else the name
    5. clean_addresses           USPS standard form and the reviewed address rules, each filing alone
    6. recipient_committee       committee names; only the cleaned and working columns stay
    7. read_work                 company, occupation, category and work status, from the filing's own two boxes
    8. identify_donors           one donor key per person, joined on proof (fec/match)
    9. _align_donors             one name, the donor's own company rows, one spelling of each house per donor
   10. resolve_employers         each filing's employer status, and the previous employer of a retired filing
   11. run_quality_gates         then data/output/contributions_cleaned.csv
   12. _save_donor_keys          data/cache/donor_keys.csv, so keys stay stable next month
   13. write_reports             new occupations (of the rosters too), employer spellings, identity proposals

The quality gates (run_quality_gates) are the checks the cleaned data must pass before it is saved or loaded; each
returns the filings that break it. clean.py runs them before it writes the cleaned file, loader.py the same list
before it touches the database. Each holds what a new filing, a reviewed row or a reference table can break: a step
that sets a value by construction is not checked again. A check needing a column the file does not hold fails.

The reports (write_reports) are what is still to be read by a person: new_occupations.csv (occupations with no
category yet, of the rosters too), employer_spellings.csv (company names that may be one company) and
identity_proposals.csv (donors that may be one person, not joined: fec/match/proof.py).
"""

from __future__ import annotations

import csv
import os
import time
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from fec.clean.addresses import align_donor_addresses, clean_addresses
from fec.clean.names import read_names
from fec.clean.work import (
    MISSING_VALUES,
    STATUS_WORDS,
    CompanyNames,
    apply_donor_company_rows,
    company_spelling_key,
    documented_employer_name,
    employer_rule_key,
    own_spelling_pairs,
    read_work,
    resolve_employers,
)
from fec.common import (
    CLEAN_COLUMNS,
    CLEANED_CSV,
    DONOR_KEYS_CSV,
    EMPLOYER_SPELLINGS_CSV,
    IDENTITY_PROPOSALS_CSV,
    NEW_OCCUPATIONS_CSV,
    PROJECT_ROOT,
    QUALITY_GATES_JSON,
    RAW_CSV,
    REPORTS_DIR,
    RULE_SUB_ID_COLUMNS,
    RULES_DIR,
    committee_id_to_name,
    filled_text,
    get_logger,
    load_env,
    read_committees,
    read_pipeline_csv,
    stripped_text,
    write_csv_atomic,
    write_json_atomic,
)
from fec.database.rosters import new_donor_rows, read_rosters
from fec.geocode import read_geocode_cache
from fec.match.names import name_donors
from fec.match.phases import identify_donors
from fec.match.proof import extract_generational_suffix, identity_proposals
from fec.rules import Rules, apply_filing_corrections, read_rules, reviewed_categories, rule_paths

logger = get_logger(__name__)

# Read while cleaning and matching, never written: the FEC's own entity type and the generation of the filed name.
_WORKING_COLUMNS = ("fec_entity_type", "_generational_suffix")
# What only a person has: a committee or an organisation leaves them empty.
_PERSON_COLUMNS = ["contributor_first_name", "contributor_last_name", "contributor_employer", "contributor_occupation"]


def clean(raw: pd.DataFrame, rules: Rules, earlier_keys: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the matched filings, with the working columns the reports read, and the cleaned output."""
    logger.info("[1/5] Reading names")
    df = _read_filings(raw.copy())
    apply_filing_corrections(df, rules.filing_corrections)
    read_names(df, rules.contributor_names, rules.work.company_names)
    logger.info("[2/5] Cleaning addresses")
    df = clean_addresses(df, rules.address_rules, rules.foreign_filings)
    df["recipient_committee"] = df["committee_id"].map(committee_id_to_name()).fillna(df["committee_id"])
    df = df[[column for column in df.columns if column in CLEAN_COLUMNS or column in _WORKING_COLUMNS]]
    logger.info("[3/5] Reading the work fields")
    read_work(df, rules.work, reviewed_categories(rules.filing_corrections))
    logger.info("[4/5] Matching and aligning donors")
    matched = _align_donors(identify_donors(df, rules.identity, earlier_keys), rules)
    output = resolve_employers(matched.copy(), rules.previous_employers, rules.work)[list(CLEAN_COLUMNS)]
    return matched, output


def _read_filings(df: pd.DataFrame) -> pd.DataFrame:
    df["_generational_suffix"] = df["contributor_name"].map(extract_generational_suffix)
    repeated = int(df["sub_id"].duplicated().sum())
    if repeated:
        logger.warning("WARNING: Dropping %s duplicate sub_ids", f"{repeated:,}")
        df = df.drop_duplicates(subset="sub_id", keep="first").copy()
    # Foreign and unknown states do not invalidate contributions.
    state = df["contributor_state"].astype("string").str.strip().str.upper()
    df["contributor_state"] = state.where(state.fillna("") != "", pd.NA).astype(object)
    df["contribution_receipt_date"] = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    # The FEC's own flag, written True or False by pull.py.
    df["is_individual"] = stripped_text(df["is_individual"]).eq("True")
    return df


def _align_donors(df: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Give each donor one name, their own company rows and one spelling of each house; no step changes a key."""
    df = df.reset_index(drop=True)
    # A held filing stands alone here.
    held = df["identity_status"].ne("confirmed")
    matched_keys = df.loc[held, "donor_key"].copy()
    df.loc[held, "donor_key"] = matched_keys + "|" + df.loc[held, "sub_id"].astype(str)
    name_donors(df, rules.identity.donor_names)
    apply_donor_company_rows(df, rules.work.company_names)
    align_donor_addresses(df)
    df.loc[df["entity_type"].ne("INDIVIDUAL"), _PERSON_COLUMNS] = np.nan
    df.loc[matched_keys.index, "donor_key"] = matched_keys
    return df


def main() -> pd.DataFrame:
    """Read the raw filings, clean them, run the checks and save the cleaned CSV."""
    start = time.perf_counter()
    load_env()
    raw = read_pipeline_csv(RAW_CSV)
    logger.info("Reading: %s (%s rows)", os.path.relpath(RAW_CSV, PROJECT_ROOT), f"{len(raw):,}")
    rules = read_rules()
    matched, output = clean(raw, rules, _read_earlier_donor_keys())
    logger.info("[5/5] Checking data and saving")
    quality = run_quality_gates(output)
    write_json_atomic(QUALITY_GATES_JSON, {**quality, "stage": "clean"}, indent=2)
    if not quality["passed"]:
        logger.error("  ABORT - quality gates failed, %s kept as it was:", CLEANED_CSV)
        for issue in quality["issues"]:
            logger.error("    %s", issue)
        raise SystemExit(1)
    write_csv_atomic(output, str(CLEANED_CSV))
    _save_donor_keys(matched)
    write_reports(output, matched, raw, rules)
    donors = output.loc[output["entity_type"].eq("INDIVIDUAL"), "donor_key"].nunique()
    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    logger.info("Rows: %s | Individual donors: %s", f"{len(output):,}", f"{donors:,}")
    logger.info("Saved: %s", os.path.relpath(CLEANED_CSV, PROJECT_ROOT))
    logger.info("Reports: %s", os.path.relpath(REPORTS_DIR, PROJECT_ROOT))
    logger.info("Completed in %dm %02ds. Next: python geocode.py", minutes, seconds)
    return output


def _read_earlier_donor_keys() -> dict:
    if not DONOR_KEYS_CSV.exists():
        return {}
    keys = pd.read_csv(DONOR_KEYS_CSV, dtype=str, keep_default_na=False)
    return dict(zip(keys["sub_id"], keys["donor_key"], strict=True))


def _save_donor_keys(matched: pd.DataFrame) -> None:
    # Only a matched filing (an individual who is not held) has a matched key: the next run reads no other.
    keys = matched.loc[matched["_matched_key"].notna(), ["sub_id", "_matched_key"]]
    write_csv_atomic(keys.rename(columns={"_matched_key": "donor_key"}), str(DONOR_KEYS_CSV))


def _find_not_a_unique_number(df: pd.DataFrame) -> pd.Series:
    return ~stripped_text(df["sub_id"]).str.fullmatch(r"\d+") | df["sub_id"].duplicated()


def _find_unreadable_amount(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").isna()


def _find_unreadable_period(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["two_year_transaction_period"], errors="coerce").isna()


def _find_unreadable_date(df: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(df["contribution_receipt_date"], errors="coerce").isna()


def _find_dated_ahead(df: pd.DataFrame) -> pd.Series:
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    return dates > pd.Timestamp.now() + pd.Timedelta(days=60)


def _find_unknown_committee(df: pd.DataFrame) -> pd.Series:
    known = {committee["committee_short"] for committee in read_committees() if committee["committee_short"]}
    return ~stripped_text(df["recipient_committee"]).isin(known)


def _find_odd_name_characters(df: pd.DataFrame) -> pd.Series:
    names = stripped_text(df["contributor_first_name"]) + " " + stripped_text(df["contributor_last_name"])
    return names.str.contains(r"[`;\[\]@]")


def _find_not_an_employer(df: pd.DataFrame) -> pd.Series:
    # A company row of employer_rules.csv, or a status text no row of occupations.csv reads, can name a status.
    no_company = (STATUS_WORDS | MISSING_VALUES) - {""}
    current, previous = stripped_text(df["contributor_employer"]), stripped_text(df["previous_employer"])
    return df["entity_type"].eq("INDIVIDUAL") & (current.isin(no_company) | previous.isin(no_company))


# What must hold, and the filings that break it.
CHECKS = (
    ("sub_id is a unique number", _find_not_a_unique_number),
    ("transaction_id is unique", lambda df: df["transaction_id"].duplicated()),
    ("every contribution has a readable amount", _find_unreadable_amount),
    ("every contribution has a readable date", _find_unreadable_date),
    ("no contribution is dated more than 60 days ahead", _find_dated_ahead),
    ("every two-year period is a number", _find_unreadable_period),
    ("the recipient is a committee of data/reference/committees.csv", _find_unknown_committee),
    ("no name holds ` ; [ ] or @", _find_odd_name_characters),
    ("an employer or previous employer is not a work status or no answer", _find_not_an_employer),
)


def rule_rows_naming_no_filing(sub_ids: pd.Series, rules_dir: Path = RULES_DIR) -> list[str]:
    """Return the place of each rule row whose sub_id (a column of RULE_SUB_ID_COLUMNS) names none of these filings."""
    filed = set(stripped_text(sub_ids))
    places = []
    for path in rule_paths(rules_dir):
        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                for column, value in row.items():
                    if column in RULE_SUB_ID_COLUMNS and value.strip() and value.strip() not in filed:
                        places.append(f"{path.name} line {reader.line_num}: {column} {value.strip()}")
    return places


def run_quality_gates(df: pd.DataFrame, rules_dir: Path = RULES_DIR) -> dict:
    """Run every check: {'passed', 'rows', 'checks': {what must hold: filings that break it}, 'issues'}.

    Last, every sub_id a row of rules_dir names must be a filing: a row whose filing the FEC replaced or dropped
    stops the run with its file and line.
    """
    checks, issues = {}, []
    for must_hold, breaking in CHECKS:
        try:
            count = int(breaking(df).sum())
        except KeyError as missing:
            checks[must_hold] = f"failed: no column {missing}"
            issues.append(f"{must_hold}: the file has no column {missing}")
            continue
        checks[must_hold] = count
        if count:
            issues.append(f"{must_hold}: {count:,} filing(s) do not")
    gone = rule_rows_naming_no_filing(df["sub_id"], rules_dir)
    checks["every sub_id a rule names is a filing"] = len(gone)
    issues += [f"a rule names a sub_id that is not a filing, {place}" for place in gone]
    return {"passed": not issues, "rows": len(df), "checks": checks, "issues": issues}


def write_reports(output: pd.DataFrame, matched: pd.DataFrame, raw: pd.DataFrame, rules: Rules) -> None:
    """Write each report and say how many rows wait in it; matched holds the working columns of the matcher."""
    filed_keys = set(output["donor_key"])
    roster_donors = new_donor_rows(read_rosters(filed_keys), filed_keys, rules.work)
    reports = (
        (NEW_OCCUPATIONS_CSV, "New occupations", new_occupations(output, roster_donors)),
        (EMPLOYER_SPELLINGS_CSV, "Company names that may be one company", employer_spellings(output, raw, rules)),
        (
            IDENTITY_PROPOSALS_CSV,
            "Donors that may be one person, not joined",
            identity_proposals(matched, read_geocode_cache(), rules.identity),
        ),
    )
    for path, what, report in reports:
        write_csv_atomic(report, path)
        if len(report):
            logger.info("%s: %s (data/reports/%s)", what, f"{len(report):,}", path.name)


def new_occupations(df: pd.DataFrame, roster_donors: pd.DataFrame) -> pd.DataFrame:
    """List the occupations no row of occupations.csv gives a category, most money first, with their filings.

    The filings and the roster people the filings do not know (new_donor_rows), whose job the loader loads like a
    filing's.
    """
    people = pd.concat([df[df["entity_type"].eq("INDIVIDUAL")], roster_donors], ignore_index=True)
    occupation = filled_text(people["contributor_occupation"])
    new = people[occupation.ne("") & filled_text(people["occupation_category"]).eq("")]
    amount = pd.to_numeric(new["contribution_receipt_amount"], errors="coerce").fillna(0)
    report = (
        new.assign(amount=amount)
        .groupby("contributor_occupation")
        .agg(filings=("sub_id", "size"), amount=("amount", "sum"))
    )
    return report.reset_index().sort_values(["amount", "contributor_occupation"], ascending=[False, True])


REPORT_COLUMNS = [
    "kind",
    "name_a",
    "name_b",
    "filings_a",
    "filings_b",
    "first_a",
    "last_a",
    "first_b",
    "last_b",
    "donors_a",
    "donors_b",
    "reviewed_a",
    "reviewed_b",
    "cut_at_38",
    "donor_key",
    "anchor_sub_id",
]
# The FEC's employer field holds 38 characters: a filed text that long may be cut.
FEC_EMPLOYER_LENGTH = 38


def _describe_names(people: pd.DataFrame) -> pd.DataFrame:
    dates = people["contribution_receipt_date"].astype(str).str[:10]
    named = people.assign(date=dates)
    return named.groupby("contributor_employer").agg(
        filings=("sub_id", "size"), first=("date", "min"), last=("date", "max"), donors=("donor_key", "nunique")
    )


def _pair_row(
    name: str, other: str, own: pd.DataFrame, everyone: pd.DataFrame, cut: set, company_names: CompanyNames
) -> dict:
    # own: the names as the donor (or, with no donor, everyone) files them; everyone: how many donors file each.
    row = {"name_a": name, "name_b": other}
    for side, text in (("a", name), ("b", other)):
        row[f"filings_{side}"] = own.at[text, "filings"]
        row[f"first_{side}"] = own.at[text, "first"]
        row[f"last_{side}"] = own.at[text, "last"]
        row[f"donors_{side}"] = everyone.at[text, "donors"]
        row[f"reviewed_{side}"] = documented_employer_name(text, company_names) or ""
    row["cut_at_38"] = " ".join(side for side, text in (("a", name), ("b", other)) if text in cut)
    return row


def _employers_cut_at_the_limit(output: pd.DataFrame, raw: pd.DataFrame) -> set:
    filed = raw.set_index(raw["sub_id"].astype(str))["contributor_employer"].pipe(filled_text)
    long_enough = filed[filed.str.len() >= FEC_EMPLOYER_LENGTH]
    return set(output.loc[output["sub_id"].astype(str).isin(long_enough.index), "contributor_employer"].dropna())


def employer_spellings(output: pd.DataFrame, raw: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """List pairs of employer names that may be one company, one row per pair; a reviewed row decides.

    Code cannot tell whether COMPASS and COMPASS INC are one company: "spelling" joins them, "apart" says a person
    read them as two (for every donor, or with anchor_sub_id for that donor only) and takes them off this list.
    """
    company_names = rules.work.company_names
    people = output[output["entity_type"].eq("INDIVIDUAL") & output["contributor_employer"].notna()]
    everyone = _describe_names(people)
    cut = _employers_cut_at_the_limit(people, raw)
    rows = []
    # Names apart only by THE or a legal form, whoever files them.
    by_form = everyone.index.to_series().groupby(everyone.index.map(company_spelling_key))
    for _, names in by_form:
        for name, other in combinations(sorted(names), 2):
            if frozenset((employer_rule_key(name), employer_rule_key(other))) not in company_names.apart_for_everyone:
                pair = _pair_row(name, other, everyone, everyone, cut, company_names)
                rows.append({"kind": "legal form or THE", **pair})
    # One donor's two names: a slip, a shorter name, a second name after a separator, initials.
    confirmed = people[people["identity_status"].eq("confirmed")]
    a_filing = confirmed.groupby(confirmed["donor_key"].astype(str))["sub_id"].min().astype(str)
    donors = dict(tuple(confirmed.groupby(confirmed["donor_key"].astype(str))))
    for donor, name, other, kind in own_spelling_pairs(output, company_names):
        if kind == "legal form":
            continue
        own = _describe_names(donors[donor])
        rows.append(
            {
                "kind": kind,
                **_pair_row(name, other, own, everyone, cut, company_names),
                "donor_key": donor,
                "anchor_sub_id": a_filing[donor],
            }
        )
    report = pd.DataFrame(rows, columns=REPORT_COLUMNS).fillna({"donor_key": "", "anchor_sub_id": ""})
    return report.sort_values(["kind", "name_a", "donor_key"], kind="stable")
