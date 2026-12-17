"""Run clean.py: read, clean, match, check, save, report."""

from __future__ import annotations

import os
import time
from itertools import combinations
from pathlib import Path

import pandas as pd

from fec import common, geocode, paths, publication, rules
from fec.clean import addresses, names, organizations, work
from fec.match import donor_names, keys, phases, proof, recipients

logger = common.get_logger(__name__)

_WORKING_COLUMNS = ("fec_entity_type", "fec_contributor_id", "contributor_name", "_generational_suffix", "_filed_joint")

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
# A filing dated further ahead than this stops the run.
MOST_DAYS_DATED_AHEAD = 60


def main() -> None:
    """Clean the raw filings, check them and save."""
    start = time.perf_counter()
    common.load_env()
    targets = _clean_targets()
    try:
        publication.recover_clean(targets)
        publication.require_complete()
    except ValueError as error:
        raise SystemExit(str(error)) from error
    if not paths.RAW_FILINGS.exists():
        logger.error("%s is missing: run python pull.py first.", paths.RAW_FILINGS)
        raise SystemExit(1)
    raw = common.read_pipeline_csv(paths.RAW_FILINGS)
    logger.info("Reading: %s (%s rows)", os.path.relpath(paths.RAW_FILINGS, paths.PROJECT_ROOT), f"{len(raw):,}")
    try:
        reviewed_rules = rules.read_rules()
        output, unproven = clean(raw, reviewed_rules, _read_earlier_donor_keys())
    except ValueError as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    logger.info("[6/6] Checking data and saving")
    cleaned = output[list(common.CLEANED_COLUMNS)]
    issues = run_quality_gates(cleaned, reviewed_rules.named_filings)
    if issues:
        logger.error("  ABORT - quality gates failed, %s kept as it was:", paths.CLEANED_FILINGS)
        for issue in issues:
            logger.error("    %s", issue)
        raise SystemExit(1)
    offices = work.clean_employer_offices(
        common.read_text_csv(paths.EMPLOYER_LOCATIONS),
        reviewed_rules.work_rules.company_names,
        common.get_employer_names(output),
    )
    with publication.stage_clean(targets) as staged:
        common.write_csv_atomic(cleaned, staged[paths.CLEANED_FILINGS])
        common.write_csv_atomic(offices, staged[paths.CLEANED_OFFICES])
        _save_donor_keys(output, staged[paths.DONOR_KEYS_CACHE])
        write_reports(output, unproven, raw, reviewed_rules, staged)
    donors = output.loc[common.find_confirmed_people(output), "donor_key"].nunique()
    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    logger.info("Rows: %s | Individual donors: %s", f"{len(output):,}", f"{donors:,}")
    logger.info("Saved: %s", os.path.relpath(paths.CLEANED_FILINGS, paths.PROJECT_ROOT))
    logger.info("Reports: %s", os.path.relpath(paths.REPORTS_DIR, paths.PROJECT_ROOT))
    logger.info("Completed in %dm %02ds. Next: python geocode.py", minutes, seconds)


def clean(raw: pd.DataFrame, reviewed_rules: rules.Rules, earlier_keys: dict) -> tuple[pd.DataFrame, list]:
    """Return the cleaned filings and the unproven pairs."""
    df, filed_streets = prepare_identity_input(raw, reviewed_rules)
    logger.info("[4/6] Reading the work fields")
    work.read_work(df, reviewed_rules.work_rules, rules.get_reviewed_categories(reviewed_rules.filing_corrections))
    logger.info("[5/6] Matching and aligning donors")
    pending, approved = organizations.resolve(raw, names.organization_overrides(reviewed_rules.contributor_names))
    identity = organizations.with_holds(reviewed_rules.identity, pending)
    df, unproven = phases.identify_donors(df, identity, earlier_keys, raw, approved)
    organizations.check_approved(df, approved)
    df["_organization_review"] = df["sub_id"].map(pending.set_index("sub_id")["reason"])
    _apply_display_addresses(df, reviewed_rules, filed_streets)
    _align_donors(df, reviewed_rules)
    work.resolve_employers(df, reviewed_rules.previous_employers, reviewed_rules.work_rules)
    return df, unproven


def prepare_identity_input(raw: pd.DataFrame, reviewed_rules: rules.Rules) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reproduce identity evidence before any display corrections."""
    df = _read_filings(raw.copy())
    df["_filed_joint"] = keys.has_joint_names(raw)
    logger.info("[1/6] Applying the reviewed filing corrections")
    rules.apply_filing_corrections(df, reviewed_rules.filing_corrections)
    logger.info("[2/6] Reading names")
    names.read_names(df, reviewed_rules.contributor_names)
    logger.info("[3/6] Cleaning addresses")
    filed_streets = df[["sub_id", "contributor_street_1", "contributor_street_2"]].set_index("sub_id")
    df = addresses.clean_addresses(df, frozenset())
    df = df[[column for column in df.columns if column in common.CLEANED_COLUMNS or column in _WORKING_COLUMNS]]
    return df, filed_streets


def _read_filings(df: pd.DataFrame) -> pd.DataFrame:
    """Read the sub_id, suffix, date and committee name."""
    df["sub_id"] = df["sub_id"].astype(str)
    filed_names = common.fill_text(df["contributor_name"])
    df["_generational_suffix"] = [proof.read_filed_name(name).suffix for name in filed_names]
    df["contribution_receipt_date"] = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    df["recipient_committee"] = df["committee_id"].map(common.map_committee_names()).fillna(df["committee_id"])
    return df


def _apply_display_addresses(df: pd.DataFrame, reviewed_rules: rules.Rules, filed_streets: pd.DataFrame) -> None:
    """Correct only address columns after assigning identities."""
    abroad = addresses.mark_foreign(df, reviewed_rules.foreign_filings)
    columns = list(common.ADDRESS_COLUMNS)
    home = df.loc[~abroad, ["sub_id", *columns]].copy()
    addresses.recover_numbered_streets(home, filed_streets)
    addresses.apply_address_rules(home, reviewed_rules.address_rules)
    df.loc[home.index, columns] = home[columns]


def _align_donors(df: pd.DataFrame, reviewed_rules: rules.Rules) -> None:
    """Give each donor one name and one house spelling."""
    held = df["identity_status"].ne("confirmed")
    donors = df["donor_key"].where(~held, df["donor_key"] + "|" + df["sub_id"])
    donor_names.name_donors(df, donors, reviewed_rules.identity.donor_names)
    addresses.align_donor_addresses(df, donors)


def _read_earlier_donor_keys() -> dict:
    """Read the donor key cache, or empty."""
    if not paths.DONOR_KEYS_CACHE.exists():
        return {}
    keys = common.read_text_csv(paths.DONOR_KEYS_CACHE)
    return dict(zip(keys["sub_id"], keys["donor_key"], strict=True))


def run_quality_gates(df: pd.DataFrame, named_filings: tuple[tuple[str, str], ...]) -> list[str]:
    """Run every quality check and return what broke."""
    issues = []
    for must_hold, breaking in CHECKS:
        broken = df.loc[breaking(df), "sub_id"]
        if len(broken):
            issues.append(
                f"{must_hold}: {len(broken):,} filing(s) do not, the first {', '.join(broken.head(5).astype(str))}"
            )
    filed = set(common.strip_text(df["sub_id"]))
    issues += [
        f"a rule names a sub_id that is not a filing, {place}" for place, sub_id in named_filings if sub_id not in filed
    ]
    return issues


def _clean_targets() -> list[Path]:
    """List the only destinations a clean journal can replace."""
    return [
        paths.CLEANED_FILINGS,
        paths.CLEANED_OFFICES,
        paths.DONOR_KEYS_CACHE,
        paths.REPORTS_DIR / "organization_review.csv",
        paths.REPORTS_DIR / "joint_review.csv",
        paths.REPORTS_DIR / "namesake_review.csv",
        paths.NEW_OCCUPATIONS_REPORT,
        paths.EMPLOYER_SPELLINGS_REPORT,
        paths.IDENTITY_PROPOSALS_REPORT,
        paths.NAME_FORMS_REPORT,
        paths.REPORTS_DIR / "recipient_review.csv",
    ]


def _save_donor_keys(matched: pd.DataFrame, destination: Path) -> None:
    """Save each matched filing's donor key."""
    keys = matched.loc[matched["_matched_key"].notna(), ["sub_id", "_matched_key"]]
    common.write_csv_atomic(keys.rename(columns={"_matched_key": "donor_key"}), destination)


def write_reports(
    output: pd.DataFrame, unproven: list, raw: pd.DataFrame, reviewed_rules: rules.Rules, staged: dict[Path, Path]
) -> None:
    """Write each report and log its row count."""
    pending = output.loc[output["_organization_review"].notna(), ["sub_id", "donor_key", "_organization_review"]]
    joint = output.loc[output["_joint_unallocated"], ["sub_id", "donor_key"]]
    joint = joint.merge(
        raw[["sub_id", "contributor_name", "contribution_receipt_date", "contribution_receipt_amount"]],
        on="sub_id",
        validate="one_to_one",
        how="left",
    )
    reports = (
        (paths.REPORTS_DIR / "joint_review.csv", "Unallocated joint receipts", joint),
        (paths.REPORTS_DIR / "organization_review.csv", "Organization receipts held", pending),
        (paths.REPORTS_DIR / "namesake_review.csv", "Same-name groups for review", list_namesakes(output, raw)),
        (paths.NEW_OCCUPATIONS_REPORT, "New occupations", list_new_occupations(output)),
        (
            paths.EMPLOYER_SPELLINGS_REPORT,
            "Company names that may be one company",
            list_employer_spellings(output, raw, reviewed_rules.work_rules.company_names),
        ),
        (
            paths.IDENTITY_PROPOSALS_REPORT,
            "Donors that may be one person, not joined",
            proof.list_identity_proposals(
                output, unproven, geocode.read_geocode_cache(), reviewed_rules.identity.proposed_merges
            ),
        ),
        (paths.REPORTS_DIR / "recipient_review.csv", "Recipient evidence for review", recipients.review(raw, output)),
        (paths.NAME_FORMS_REPORT, "Donors filing two first names no nickname links", list_name_forms(output)),
    )
    for path, what, report in reports:
        common.write_csv_atomic(report, staged[path])
        if len(report):
            logger.info("%s: %s (data/reports/%s)", what, f"{len(report):,}", path.name)


def list_namesakes(output: pd.DataFrame, raw: pd.DataFrame) -> pd.DataFrame:
    """Flag same-name groups with varying addresses and work."""
    people = output.loc[common.find_confirmed_people(output)]
    names = raw.set_index("sub_id")["contributor_name"]
    fields = pd.DataFrame(
        {
            "donor_key": people["donor_key"],
            "name": people["sub_id"].map(names),
            "zip": people["contributor_zip"],
            "year": pd.to_datetime(people["contribution_receipt_date"]).dt.year,
            "house": people["contributor_street_1"].str.extract(r"^(\d+)", expand=False),
            "employer": people["contributor_employer"],
            "occupation": people["contributor_occupation"],
            "sub_id": people["sub_id"],
            "amount": people["contribution_receipt_amount"],
        }
    )
    groups = ["donor_key", "name", "zip", "year"]
    facts = ["house", "employer", "occupation"]
    complete = fields.replace("", pd.NA).dropna()
    counts = complete.groupby(groups)[facts].transform("nunique")
    flagged = complete.loc[counts.min(axis=1) > 1]
    report = flagged.groupby(groups).agg(
        filings=("sub_id", "size"), money=("amount", "sum"), sub_ids=("sub_id", lambda ids: " ".join(sorted(ids)))
    )
    report["money"] = report["money"].round(2)
    return report.reset_index().sort_values(["money", "donor_key"], ascending=[False, True])


def list_new_occupations(df: pd.DataFrame) -> pd.DataFrame:
    """List occupations without a category row, most money first."""
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    occupation = common.fill_text(people["contributor_occupation"])
    shown_otherwise = people["_occupation_text"][people["_occupation_text"].ne(occupation)]
    read_otherwise = (set(people["_employer_text"]) | set(shown_otherwise)) - {""}
    new = people[occupation.ne("") & common.fill_text(people["occupation_category"]).eq("")]
    report = new.groupby("contributor_occupation").agg(
        filings=("sub_id", "size"), amount=("contribution_receipt_amount", "sum")
    )
    report["read_otherwise"] = report.index.isin(read_otherwise)
    return report.reset_index().sort_values(["amount", "contributor_occupation"], ascending=[False, True])


def list_employer_spellings(output: pd.DataFrame, raw: pd.DataFrame, company_names: work.CompanyNames) -> pd.DataFrame:
    """List employer name pairs that may be one company."""
    people = output[output["entity_type"].eq("INDIVIDUAL") & output["contributor_employer"].notna()]
    everyone = _describe_names(people)
    cut = _find_employers_cut_at_the_limit(people, raw)
    rows = []
    by_form = everyone.index.to_series().groupby(everyone.index.map(work.make_company_spelling_key))
    for _, spellings in by_form:
        for name, other in combinations(sorted(spellings), 2):
            if (
                frozenset((work.make_employer_rule_key(name), work.make_employer_rule_key(other)))
                not in company_names.apart_for_everyone
            ):
                pair = _build_pair_row(name, other, everyone, everyone, cut, company_names)
                rows.append({"kind": "legal form or THE", **pair})
    confirmed = people[people["identity_status"].eq("confirmed")]
    a_filing = confirmed.groupby("donor_key")["sub_id"].min()
    donors = dict(tuple(confirmed.groupby("donor_key")))
    for donor, name, other, kind in work.find_own_spelling_pairs(output, company_names):
        if kind == "legal form":
            continue
        own = _describe_names(donors[donor])
        rows.append(
            {
                "kind": kind,
                **_build_pair_row(name, other, own, everyone, cut, company_names),
                "donor_key": donor,
                "anchor_sub_id": a_filing[donor],
            }
        )
    report = pd.DataFrame(rows, columns=REPORT_COLUMNS).fillna({"donor_key": "", "anchor_sub_id": ""})
    return report.sort_values(["kind", "name_a", "donor_key"], kind="stable")


def _describe_names(people: pd.DataFrame) -> pd.DataFrame:
    """Count each employer's filings, dates and donors."""
    dates = people["contribution_receipt_date"].astype(str).str[:10]
    named = people.assign(date=dates)
    return named.groupby("contributor_employer").agg(
        filings=("sub_id", "size"), first=("date", "min"), last=("date", "max"), donors=("donor_key", "nunique")
    )


def _find_employers_cut_at_the_limit(output: pd.DataFrame, raw: pd.DataFrame) -> set:
    """Return the employers filed at the FEC's length limit."""
    filed = common.fill_text(raw.set_index("sub_id")["contributor_employer"])
    long_enough = filed[filed.str.len() >= FEC_EMPLOYER_LENGTH]
    return set(output.loc[output["sub_id"].isin(long_enough.index), "contributor_employer"].dropna())


def _build_pair_row(
    name: str, other: str, own: pd.DataFrame, everyone: pd.DataFrame, cut: set, company_names: work.CompanyNames
) -> dict:
    """Return one row of the employer spellings report."""
    row = {"name_a": name, "name_b": other}
    for side, text in (("a", name), ("b", other)):
        row[f"filings_{side}"] = own.at[text, "filings"]
        row[f"first_{side}"] = own.at[text, "first"]
        row[f"last_{side}"] = own.at[text, "last"]
        row[f"donors_{side}"] = everyone.at[text, "donors"]
        row[f"reviewed_{side}"] = work.get_documented_employer_name(text, company_names) or ""
    row["cut_at_38"] = " ".join(side for side, text in (("a", name), ("b", other)) if text in cut)
    return row


def list_name_forms(matched: pd.DataFrame) -> pd.DataFrame:
    """List donors filing unlinked first names, most money first."""
    listed = matched[matched["_first_name_forms"].ne("")]
    listed = listed.assign(shown_name=common.show_names(listed))
    report = (
        listed.groupby("donor_key")
        .agg(
            shown_name=("shown_name", "first"),
            forms=("_first_name_forms", "first"),
            filings=("sub_id", "size"),
            money=("contribution_receipt_amount", "sum"),
            anchor_sub_id=("sub_id", "min"),
        )
        .reset_index()
        .assign(kind="unlinked_first_names")
    )
    columns = ["kind", "donor_key", "shown_name", "forms", "filings", "money", "anchor_sub_id"]
    return report[columns].sort_values(["money", "donor_key"], ascending=[False, True])


def _find_not_a_unique_number(df: pd.DataFrame) -> pd.Series:
    """Find sub_ids that are not unique numbers."""
    return ~common.strip_text(df["sub_id"]).str.fullmatch(r"\d+") | df["sub_id"].duplicated()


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
    """Find filings dated further ahead than the gate allows."""
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    return dates > pd.Timestamp.now() + pd.Timedelta(days=MOST_DAYS_DATED_AHEAD)


def _find_unknown_committee(df: pd.DataFrame) -> pd.Series:
    """Find committees not in the committee list."""
    known = {committee["committee_short"] for committee in common.read_committees() if committee["committee_short"]}
    return ~common.strip_text(df["recipient_committee"]).isin(known)


def _find_odd_name_characters(df: pd.DataFrame) -> pd.Series:
    """Find name boxes holding characters no name has."""
    full_names = common.strip_text(df["contributor_first_name"]) + " " + common.strip_text(df["contributor_last_name"])
    return full_names.str.contains(r"[`;\[\]@]")


def _find_not_an_employer(df: pd.DataFrame) -> pd.Series:
    """Find employers that are a work status."""
    no_company = (common.STATUS_WORDS | common.MISSING_VALUES) - {""}
    current, previous = common.strip_text(df["contributor_employer"]), common.strip_text(df["previous_employer"])
    return df["entity_type"].eq("INDIVIDUAL") & (current.isin(no_company) | previous.isin(no_company))


# What must hold, and the filings that break it.
CHECKS = (
    ("sub_id is a unique number", _find_not_a_unique_number),
    ("transaction_id is unique", lambda df: df["transaction_id"].duplicated()),
    ("every contribution has a readable amount", _find_unreadable_amount),
    ("every contribution has a readable date", _find_unreadable_date),
    (f"no contribution is dated more than {MOST_DAYS_DATED_AHEAD} days ahead", _find_dated_ahead),
    ("every two-year period is a number", _find_unreadable_period),
    ("the recipient is a committee of data/reference/committees.csv", _find_unknown_committee),
    ("no name holds ` ; [ ] or @", _find_odd_name_characters),
    ("every ZIP is five digits or empty", lambda df: ~common.fill_text(df["contributor_zip"]).str.fullmatch(r"\d{5}|")),
    ("every filing has an entity type, the FEC's code or a reviewed row's", lambda df: df["entity_type"].isna()),
    ("an employer or previous employer is not a work status or no answer", _find_not_an_employer),
)
