"""Run clean.py: read, clean, match, check, save, report."""

from __future__ import annotations

import os
import time
from itertools import combinations

import numpy as np
import pandas as pd

from fec.clean.addresses import align_donor_addresses, clean_addresses
from fec.clean.names import read_names
from fec.clean.work import (
    CompanyNames,
    apply_donor_company_rows,
    clean_employer_offices,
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
    EMPLOYER_LOCATIONS_CSV,
    EMPLOYER_OFFICES_CSV,
    EMPLOYER_SPELLINGS_CSV,
    IDENTITY_PROPOSALS_CSV,
    MISSING_VALUES,
    NAME_FORMS_CSV,
    NEW_OCCUPATIONS_CSV,
    PROJECT_ROOT,
    QUALITY_GATES_JSON,
    RAW_CSV,
    REPORTS_DIR,
    STATUS_WORDS,
    committee_id_to_name,
    employer_names,
    filled_text,
    get_logger,
    load_env,
    read_committees,
    read_pipeline_csv,
    read_text_csv,
    stripped_text,
    write_csv_atomic,
    write_json_atomic,
)
from fec.geocode import read_geocode_cache
from fec.match.names import name_donors
from fec.match.phases import identify_donors
from fec.match.proof import extract_generational_suffix, identity_proposals
from fec.rules import Rules, apply_filing_corrections, read_rules, reviewed_categories

logger = get_logger(__name__)

_WORKING_COLUMNS = ("fec_entity_type", "_generational_suffix")
_PERSON_COLUMNS = ["contributor_first_name", "contributor_employer", "contributor_occupation"]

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
FEC_EMPLOYER_LENGTH = 38


def clean(raw: pd.DataFrame, rules: Rules, earlier_keys: dict) -> tuple[pd.DataFrame, pd.DataFrame, list]:
    """Return the matched filings, cleaned output and unproven pairs."""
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
    matched, unproven = identify_donors(df, rules.identity, earlier_keys)
    _align_donors(matched, rules)
    output = matched.copy()
    resolve_employers(output, rules.previous_employers, rules.work)
    return matched, output[list(CLEAN_COLUMNS)], unproven


def _read_filings(df: pd.DataFrame) -> pd.DataFrame:
    """Read the sub_id as text, the suffix, state, date, flag."""
    df["sub_id"] = df["sub_id"].astype(str)
    df["_generational_suffix"] = df["contributor_name"].map(extract_generational_suffix)
    repeated = int(df["sub_id"].duplicated().sum())
    if repeated:
        logger.warning("Dropping %s duplicate sub_ids", f"{repeated:,}")
        df = df.drop_duplicates(subset="sub_id", keep="first").copy()
    state = df["contributor_state"].astype("string").str.strip().str.upper()
    df["contributor_state"] = state.where(state.fillna("") != "", pd.NA).astype(object)
    df["contribution_receipt_date"] = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    df["is_individual"] = stripped_text(df["is_individual"]).eq("True")
    return df


def _align_donors(df: pd.DataFrame, rules: Rules) -> None:
    """Give each donor one name, company rows, one house spelling."""
    held = df["identity_status"].ne("confirmed")
    donors = df["donor_key"].where(~held, df["donor_key"] + "|" + df["sub_id"])
    name_donors(df, donors, rules.identity.donor_names)
    apply_donor_company_rows(df, rules.work.company_names)
    align_donor_addresses(df, donors)
    organization = df["entity_type"].ne("INDIVIDUAL")
    df.loc[organization, _PERSON_COLUMNS] = np.nan
    df.loc[organization, "contributor_last_name"] = df.loc[organization, "contributor_name"]


def main() -> None:
    """Clean the raw filings, check them and save."""
    start = time.perf_counter()
    load_env()
    raw = read_pipeline_csv(RAW_CSV)
    logger.info("Reading: %s (%s rows)", os.path.relpath(RAW_CSV, PROJECT_ROOT), f"{len(raw):,}")
    rules = read_rules()
    matched, output, unproven = clean(raw, rules, _read_earlier_donor_keys())
    logger.info("[5/5] Checking data and saving")
    quality = run_quality_gates(output, rules.named_filings)
    write_json_atomic(QUALITY_GATES_JSON, {**quality, "stage": "clean"}, indent=2)
    if not quality["passed"]:
        logger.error("  ABORT - quality gates failed, %s kept as it was:", CLEANED_CSV)
        for issue in quality["issues"]:
            logger.error("    %s", issue)
        raise SystemExit(1)
    offices = clean_employer_offices(
        read_text_csv(EMPLOYER_LOCATIONS_CSV), rules.work.company_names, employer_names(output)
    )
    write_csv_atomic(output, str(CLEANED_CSV))
    write_csv_atomic(offices, EMPLOYER_OFFICES_CSV)
    _save_donor_keys(matched)
    write_reports(output, matched, unproven, raw, rules)
    donors = output.loc[output["entity_type"].eq("INDIVIDUAL"), "donor_key"].nunique()
    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    logger.info("Rows: %s | Individual donors: %s", f"{len(output):,}", f"{donors:,}")
    logger.info("Saved: %s", os.path.relpath(CLEANED_CSV, PROJECT_ROOT))
    logger.info("Reports: %s", os.path.relpath(REPORTS_DIR, PROJECT_ROOT))
    logger.info("Completed in %dm %02ds. Next: python geocode.py", minutes, seconds)


def _read_earlier_donor_keys() -> dict:
    """Read the donor key cache, or empty."""
    if not DONOR_KEYS_CSV.exists():
        return {}
    keys = read_text_csv(DONOR_KEYS_CSV)
    return dict(zip(keys["sub_id"], keys["donor_key"], strict=True))


def _save_donor_keys(matched: pd.DataFrame) -> None:
    """Save each matched filing's donor key."""
    keys = matched.loc[matched["_matched_key"].notna(), ["sub_id", "_matched_key"]]
    write_csv_atomic(keys.rename(columns={"_matched_key": "donor_key"}), str(DONOR_KEYS_CSV))


def _find_not_a_unique_number(df: pd.DataFrame) -> pd.Series:
    """Find sub_ids that are not unique numbers."""
    return ~stripped_text(df["sub_id"]).str.fullmatch(r"\d+") | df["sub_id"].duplicated()


def _find_unreadable_amount(df: pd.DataFrame) -> pd.Series:
    """Find amounts that are not numbers."""
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").isna()


def _find_unreadable_period(df: pd.DataFrame) -> pd.Series:
    """Find periods that are not numbers."""
    return pd.to_numeric(df["two_year_transaction_period"], errors="coerce").isna()


def _find_unreadable_date(df: pd.DataFrame) -> pd.Series:
    """Find dates that cannot be read."""
    return pd.to_datetime(df["contribution_receipt_date"], errors="coerce").isna()


def _find_dated_ahead(df: pd.DataFrame) -> pd.Series:
    """Find filings dated after today."""
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    return dates > pd.Timestamp.now() + pd.Timedelta(days=60)


def _find_unknown_committee(df: pd.DataFrame) -> pd.Series:
    """Find committees not in the committee list."""
    known = {committee["committee_short"] for committee in read_committees() if committee["committee_short"]}
    return ~stripped_text(df["recipient_committee"]).isin(known)


def _find_odd_name_characters(df: pd.DataFrame) -> pd.Series:
    """Find name boxes holding characters no name has."""
    names = stripped_text(df["contributor_first_name"]) + " " + stripped_text(df["contributor_last_name"])
    return names.str.contains(r"[`;\[\]@]")


def _find_not_an_employer(df: pd.DataFrame) -> pd.Series:
    """Find employers that are a work status."""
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


def run_quality_gates(df: pd.DataFrame, named_filings: tuple[tuple[str, str], ...]) -> dict:
    """Run every quality check and return what broke."""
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
    filed = set(stripped_text(df["sub_id"]))
    gone = [place for place, sub_id in named_filings if sub_id not in filed]
    checks["every sub_id a rule names is a filing"] = len(gone)
    issues += [f"a rule names a sub_id that is not a filing, {place}" for place in gone]
    return {"passed": not issues, "rows": len(df), "checks": checks, "issues": issues}


def write_reports(output: pd.DataFrame, matched: pd.DataFrame, unproven: list, raw: pd.DataFrame, rules: Rules) -> None:
    """Write each report and log its row count."""
    reports = (
        (NEW_OCCUPATIONS_CSV, "New occupations", new_occupations(output)),
        (EMPLOYER_SPELLINGS_CSV, "Company names that may be one company", employer_spellings(output, raw, rules)),
        (
            IDENTITY_PROPOSALS_CSV,
            "Donors that may be one person, not joined",
            identity_proposals(matched, unproven, read_geocode_cache(), rules.identity),
        ),
        (NAME_FORMS_CSV, "Donors filing two first names no nickname links", name_forms(matched)),
    )
    for path, what, report in reports:
        write_csv_atomic(report, path)
        if len(report):
            logger.info("%s: %s (data/reports/%s)", what, f"{len(report):,}", path.name)


def new_occupations(df: pd.DataFrame) -> pd.DataFrame:
    """List occupations without a category row, most money first."""
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    occupation = filled_text(people["contributor_occupation"])
    new = people[occupation.ne("") & filled_text(people["occupation_category"]).eq("")]
    amount = pd.to_numeric(new["contribution_receipt_amount"], errors="coerce").fillna(0)
    report = (
        new.assign(amount=amount)
        .groupby("contributor_occupation")
        .agg(filings=("sub_id", "size"), amount=("amount", "sum"))
    )
    return report.reset_index().sort_values(["amount", "contributor_occupation"], ascending=[False, True])


def name_forms(matched: pd.DataFrame) -> pd.DataFrame:
    """List donors filing unlinked first names, most money first."""
    listed = matched[matched["_first_name_forms"].ne("")]
    amount = pd.to_numeric(listed["contribution_receipt_amount"], errors="coerce").fillna(0)
    report = (
        listed.assign(amount=amount)
        .groupby("donor_key")
        .agg(
            shown_name=("contributor_name", "first"),
            forms=("_first_name_forms", "first"),
            filings=("sub_id", "size"),
            money=("amount", "sum"),
            anchor_sub_id=("sub_id", "min"),
        )
        .reset_index()
        .assign(kind="unlinked_first_names")
    )
    columns = ["kind", "donor_key", "shown_name", "forms", "filings", "money", "anchor_sub_id"]
    return report[columns].sort_values(["money", "donor_key"], ascending=[False, True])


def _describe_names(people: pd.DataFrame) -> pd.DataFrame:
    """Count each employer's filings, dates and donors."""
    dates = people["contribution_receipt_date"].astype(str).str[:10]
    named = people.assign(date=dates)
    return named.groupby("contributor_employer").agg(
        filings=("sub_id", "size"), first=("date", "min"), last=("date", "max"), donors=("donor_key", "nunique")
    )


def _pair_row(
    name: str, other: str, own: pd.DataFrame, everyone: pd.DataFrame, cut: set, company_names: CompanyNames
) -> dict:
    """Return one row of the employer spellings report."""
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
    """Return the employers filed at the FEC's length limit."""
    filed = raw.set_index(raw["sub_id"])["contributor_employer"].pipe(filled_text)
    long_enough = filed[filed.str.len() >= FEC_EMPLOYER_LENGTH]
    return set(output.loc[output["sub_id"].isin(long_enough.index), "contributor_employer"].dropna())


def employer_spellings(output: pd.DataFrame, raw: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """List employer name pairs that may be one company."""
    company_names = rules.work.company_names
    people = output[output["entity_type"].eq("INDIVIDUAL") & output["contributor_employer"].notna()]
    everyone = _describe_names(people)
    cut = _employers_cut_at_the_limit(people, raw)
    rows = []
    by_form = everyone.index.to_series().groupby(everyone.index.map(company_spelling_key))
    for _, names in by_form:
        for name, other in combinations(sorted(names), 2):
            if frozenset((employer_rule_key(name), employer_rule_key(other))) not in company_names.apart_for_everyone:
                pair = _pair_row(name, other, everyone, everyone, cut, company_names)
                rows.append({"kind": "legal form or THE", **pair})
    confirmed = people[people["identity_status"].eq("confirmed")]
    a_filing = confirmed.groupby("donor_key")["sub_id"].min().astype(str)
    donors = dict(tuple(confirmed.groupby("donor_key")))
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
