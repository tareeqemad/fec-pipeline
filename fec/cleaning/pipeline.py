"""Clean the raw FEC filings, match donors, check and save the cleaned CSV.

Run: python clean.py

Steps, in order (main):
    1. read_pipeline_csv            data/raw/contributions.csv
    2. clean_and_match              the filed foreign addresses are kept aside, then put back at the end
       a. clean_records             one record at a time:
          _prepare_records          drop duplicate IDs, read dates, attach FEC's own entity type
          _clean_people             names and entity types (classify_entities), the reviewed names and types
          clean_addresses           USPS form and reviewed address rules (cleaning/addresses)
          recipient_committee       committee names; only the cleaned and working columns stay
          read_work                 business names, then the work fields of each person
       b. identify_donors           one donor key per person (fec/matching)
       c. standardize_donors        one name, job and address spelling per donor (fec/matching)
    3. resolve_employers            each filing's employer status, the previous employer of each retired filing
    4. _save_if_gates_pass          the quality checks, then data/output/contributions_cleaned.csv
    5. _save_donor_keys             data/cache/donor_keys.csv, so keys stay stable next month
    6. _write_new_occupations       data/reports/new_occupations.csv, texts not yet in the category table
    7. _write_employer_spellings    data/reports/employer_spellings.csv, company names that may be one company
    8. _write_identity_proposals    data/reports/identity_proposals.csv, donors that may be one person but share
                                    no street, ZIP5 or employer (fec/matching/proposals.py)
"""

from __future__ import annotations

import os
import time
from itertools import combinations

import pandas as pd

from fec.cleaning.addresses.foreign_addresses import restore_foreign_addresses, snapshot_foreign_addresses
from fec.cleaning.addresses.pipeline import clean_addresses
from fec.cleaning.contributor_names import apply_name_corrections, clean_names, preclean_name_punctuation
from fec.cleaning.entity_types import (
    apply_entity_overrides,
    attach_fec_entity_type,
    classify_entities,
    normalize_business_names,
)
from fec.cleaning.quality_gates import run_quality_gates
from fec.cleaning.work.company_names import (
    CompanyNames,
    company_spelling_key,
    documented_employer_name,
    employer_rule_key,
    own_spelling_pairs,
)
from fec.cleaning.work.previous_employer import resolve_employers
from fec.cleaning.work.work_fields import read_work
from fec.common import settings as env
from fec.common.columns import CLEAN_COLUMNS
from fec.common.committees import committee_id_to_name, read_committees
from fec.common.files import read_pipeline_csv, write_csv_atomic, write_json_atomic
from fec.common.log import get_logger
from fec.common.settings import (
    CLEANED_CSV,
    DONOR_KEYS_CSV,
    EMPLOYER_SPELLINGS_CSV,
    IDENTITY_PROPOSALS_CSV,
    NEW_OCCUPATIONS_CSV,
    QUALITY_GATES_JSON,
    RAW_CSV,
    REPORTS_DIR,
)
from fec.common.text import filled_text, stripped_text
from fec.geocoding.pipeline import read_geocode_cache
from fec.matching.donor_work import recategorize_occupations
from fec.matching.name_compare import extract_generational_suffix
from fec.matching.pipeline import identify_donors, standardize_donors
from fec.matching.proposals import identity_proposals
from fec.rules import Rules, read_rules

logger = get_logger(__name__)

# Read while cleaning and matching, never written: FEC's own entity type, and what the filed name and work said.
_WORKING_COLUMNS = ("fec_entity_type", "_generational_suffix", "_retired_marker", "_short_employer")


def clean_and_match(df: pd.DataFrame, rules: Rules, earlier_keys: dict | None = None) -> pd.DataFrame:
    """Clean records and match donors; foreign addresses end as filed."""
    df = df.copy()
    foreign = snapshot_foreign_addresses(df, rules.foreign_filings)
    df_clean = clean_records(df, rules)
    logger.info("[4/5] Matching and standardizing donors")
    df_clean = identify_donors(df_clean, rules.identity, earlier_keys)
    df_clean = standardize_donors(df_clean, rules)
    logger.info("[5/5] Checking data and saving")
    restore_foreign_addresses(df_clean, foreign)
    return df_clean


def clean_records(df: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Clean names, entity types and addresses, then read the work fields, one record at a time."""
    logger.info("[1/5] Cleaning names and work")
    df = _prepare_records(df)
    df = _clean_people(df, rules)
    logger.info("[2/5] Cleaning addresses")
    df = clean_addresses(df, rules.address_rules, rules.foreign_filings)
    df["recipient_committee"] = df["committee_id"].map(committee_id_to_name()).fillna(df["committee_id"])
    # The cleaned columns, and the working columns donor matching still reads.
    df = df[[column for column in df.columns if column in CLEAN_COLUMNS or column in _WORKING_COLUMNS]]
    logger.info("[3/5] Reading the work fields")
    normalize_business_names(df, rules.entity_overrides, rules.work.company_names)
    read_work(df, rules.work)
    # Donors are matched on the category of the occupation as it now reads.
    recategorize_occupations(df, rules.filing_corrections, rules.work.categories)
    return df


def _prepare_records(df: pd.DataFrame) -> pd.DataFrame:
    df["_generational_suffix"] = df["contributor_name"].map(extract_generational_suffix)
    dup_count = int(df["sub_id"].duplicated().sum())
    if dup_count:
        logger.warning("WARNING: Dropping %s duplicate sub_ids", f"{dup_count:,}")
        df = df.drop_duplicates(subset="sub_id", keep="first").copy()
    # Foreign and unknown states do not invalidate contributions.
    state = df["contributor_state"].astype("string").str.strip().str.upper()
    df["contributor_state"] = state.where(state.fillna("") != "", pd.NA).astype(object)
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    df["contribution_receipt_date"] = dates
    n_future, n_unread = int((dates > pd.Timestamp.now() + pd.Timedelta(days=30)).sum()), int(dates.isna().sum())
    if n_future or n_unread:
        logger.warning("WARNING: future dates (>30 days ahead): %s; unparseable dates: %s", n_future, n_unread)
    # The FEC's own flag, written True or False by pull.py: classify_entities reads it, then entity_type says who is
    # a person.
    df["is_individual"] = stripped_text(df["is_individual"]).eq("True")
    attach_fec_entity_type(df)
    return df


def _clean_people(df: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    preclean_name_punctuation(df)
    # The type is read from the name and the employer as filed; the work fields are read once the type is known.
    classify_entities(df, rules.work)
    clean_names(df, rules.contributor_names["committee_name"])
    apply_name_corrections(df, rules.contributor_names)
    # A reviewed name can name an organisation (BANK, FIRST CENTRAL is FIRST CENTRAL SAVINGS BANK): its type is
    # set here, so it is matched as an organisation, not as a person.
    apply_entity_overrides(df, rules.entity_overrides)
    return df


def main() -> pd.DataFrame:
    """Read the raw filings, clean them, run the checks and save the cleaned CSV."""
    start = time.perf_counter()
    env.load_env()
    df = read_pipeline_csv(RAW_CSV)
    logger.info("Reading: %s (%s rows)", os.path.relpath(RAW_CSV, env.PROJECT_ROOT), f"{len(df):,}")
    rules = read_rules()
    cleaned = clean_and_match(df, rules, earlier_keys=_read_earlier_donor_keys())
    output = resolve_employers(cleaned.copy(), rules.previous_employers, rules.work)[
        [*CLEAN_COLUMNS, "employer_status"]
    ]
    _assert_known_committees(output)
    _save_if_gates_pass(output, rules)
    _save_donor_keys(cleaned)
    _write_new_occupations(output, rules.work.categories)
    _write_employer_spellings(output, df, rules.work.company_names)
    _write_identity_proposals(cleaned)
    _print_summary(output, time.perf_counter() - start)
    logger.info("Next: python geocode.py")
    return output


def _assert_known_committees(df: pd.DataFrame) -> None:
    known = {row["committee_short"] for row in read_committees() if row.get("committee_short")}
    recipients = df["recipient_committee"]
    unknown = recipients[recipients.notna() & ~recipients.isin(known)]
    if unknown.empty:
        return
    logger.error("  ABORT - %s rows have an unknown recipient:", f"{len(unknown):,}")
    for committee, count in unknown.value_counts().items():
        logger.error("    %-14s %s rows", committee, f"{count:,}")
    logger.error("  Add each recipient to data/reference/committees.csv.")
    raise SystemExit(1)


def _read_earlier_donor_keys() -> dict:
    if not DONOR_KEYS_CSV.exists():
        return {}
    keys = pd.read_csv(DONOR_KEYS_CSV, dtype=str, keep_default_na=False)
    return dict(zip(keys["sub_id"], keys["donor_key"], strict=True))


def _save_donor_keys(cleaned: pd.DataFrame) -> None:
    # Only a matched filing (an individual who is not held) has a matched key: the next run reads no other.
    keys = cleaned.loc[cleaned["_matched_key"].notna(), ["sub_id", "_matched_key"]]
    write_csv_atomic(keys.rename(columns={"_matched_key": "donor_key"}), str(DONOR_KEYS_CSV))


def _write_new_occupations(df: pd.DataFrame, categories: dict[str, str]) -> None:
    occupation = df["contributor_occupation"].fillna("")
    new = df[df["entity_type"].eq("INDIVIDUAL") & occupation.ne("") & ~occupation.isin(categories)]
    report = new.groupby(["contributor_occupation", "occupation_category"]).size().reset_index(name="rows")
    write_csv_atomic(report, NEW_OCCUPATIONS_CSV)
    if len(report):
        logger.info("New occupations: %s (data/reports/new_occupations.csv)", f"{len(report):,}")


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


def _write_employer_spellings(output: pd.DataFrame, raw: pd.DataFrame, company_names: CompanyNames) -> None:
    """List pairs of employer names that may be one company, one row per pair; a reviewed row decides.

    Code cannot tell whether COMPASS and COMPASS INC are one company: "spelling" joins them, "apart" says a person
    read them as two (for every donor, or with anchor_sub_id for that donor only) and takes them off this list.
    """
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
    report = report.sort_values(["kind", "name_a", "donor_key"], kind="stable")
    write_csv_atomic(report, EMPLOYER_SPELLINGS_CSV)
    if len(report):
        logger.info(
            "Company names that may be one company: %s pairs (data/reports/employer_spellings.csv)", len(report)
        )


def _write_identity_proposals(cleaned: pd.DataFrame) -> None:
    report = identity_proposals(cleaned, read_geocode_cache())
    write_csv_atomic(report, IDENTITY_PROPOSALS_CSV)
    if len(report):
        logger.info("Donors that may be one person, not joined: %s (data/reports/identity_proposals.csv)", len(report))


def _print_summary(df: pd.DataFrame, elapsed: float) -> None:
    donors = df.loc[df["entity_type"].eq("INDIVIDUAL"), "donor_key"].nunique()
    minutes, seconds = divmod(round(elapsed), 60)
    logger.info("Clean checks passed.")
    logger.info("Rows: %s | Individual donors: %s", f"{len(df):,}", f"{donors:,}")
    logger.info("Saved: %s", os.path.relpath(CLEANED_CSV, env.PROJECT_ROOT))
    logger.info("Reports: %s", os.path.relpath(REPORTS_DIR, env.PROJECT_ROOT))
    logger.info("Completed in %dm %02ds.", minutes, seconds)


def _save_if_gates_pass(output: pd.DataFrame, rules: Rules) -> None:
    quality = run_quality_gates(output, rules)
    write_json_atomic(QUALITY_GATES_JSON, {**quality, "stage": "clean"}, indent=2)
    if not quality["passed"]:
        logger.error("  ABORT - quality gates failed, %s kept as it was:", CLEANED_CSV)
        for issue in quality["issues"]:
            logger.error("    %s", issue)
        raise SystemExit(1)
    write_csv_atomic(output, str(CLEANED_CSV))
