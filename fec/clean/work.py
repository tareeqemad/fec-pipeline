"""Read each filing's work boxes, then employer status by donor."""

import re
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

from fec import common

logger = common.get_logger(__name__)

_LOOSE_AMPERSAND_RE = re.compile(r"(?<![A-Z0-9])&|&(?![A-Z0-9])")
_PLAIN_DOT_RE = re.compile(r"\.(?!(?:" + "|".join(common.get_ordered_words("web_endings")) + r")\b)")
_EMPLOYER_STATUS_OF = {word: value for word, value in common.get_word_map("status_words").items() if value}
# Replaced in file order, before any other entity is dropped.
_HTML_ENTITIES = common.get_word_map("html_entities")
# A web form's unchosen menu left before the text.
_FORM_MENU_PREFIXES = common.get_ordered_words("form_menu_prefixes")
_STATUS_OF_LETTERS = {common.keep_letters(status): status for status in common.STATUS_WORDS}
# A box text this short or shorter names nothing.
_LONGEST_EMPTY_TEXT = 2
_FILED_BOXES = ["contributor_employer", "contributor_occupation"]
_NON_JOB_VALUES = common.STATUS_WORDS | {""}


# The rows of occupations.csv, by text.
@dataclass(frozen=True)
class Occupations:
    readings: dict[str, str]
    # The work status a text states (MYSELF is SELF-EMPLOYED).
    statuses: dict[str, str]
    # The category of each text that has one.
    categories: dict[str, str]


# The reviewed company names of employer_rules.csv, as build_company_names reads them.
@dataclass(frozen=True)
class CompanyNames:
    # A spelling (get_employer_key) -> its reviewed name, for every donor.
    aliases: dict[str, str]
    donor_rows: tuple[tuple[str, str, str], ...]
    apart_for_everyone: frozenset[frozenset[str]]
    apart_for_one_donor: tuple[tuple[str, frozenset[str]], ...]
    rename_keys: frozenset[str]
    known_keys: frozenset[str]


# What the reviewed rules say about a work text.
@dataclass(frozen=True)
class WorkRules:
    company_names: CompanyNames
    occupations: Occupations


# What one box text names.
@dataclass(frozen=True)
class BoxReading:
    company: str = ""
    job: str = ""
    status: str = ""
    category: str = ""


# Read employer_rules.csv; stop on contradicting rows.
def build_company_names(rows: list[dict]) -> CompanyNames:
    synonyms, donor_rows = _read_spelling_rows(rows)
    aliases = _build_aliases(synonyms)
    apart_for_everyone, apart_for_one_donor = _read_apart_rows(rows)
    _check_apart_rows(aliases, apart_for_everyone)
    renames = [row for row in common.select_action_rows(rows, "rename") if not row["anchor_sub_id"]]
    rename_keys = {get_employer_key(row[cell]) for row in renames for cell in ("variant", "canonical")}
    known_keys = set(aliases) | {key for _anchor, key, _name in donor_rows}
    known_keys |= {get_employer_key(name) for _anchor, _key, name in donor_rows}
    return CompanyNames(
        aliases=aliases,
        donor_rows=tuple(donor_rows),
        apart_for_everyone=frozenset(apart_for_everyone),
        apart_for_one_donor=tuple(apart_for_one_donor),
        rename_keys=frozenset(rename_keys),
        known_keys=frozenset(known_keys),
    )


# Read the rename and spelling rows of employer_rules.csv.
def _read_spelling_rows(rows: list[dict]) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    synonyms, donor_rows = {}, []
    for row in rows:
        if row["action"] == "apart":
            continue
        variant, canonical = row["variant"].upper(), row["canonical"].upper()
        if row["anchor_sub_id"]:
            donor_rows.append((row["anchor_sub_id"], get_employer_key(variant), canonical))
            continue
        if variant in synonyms and synonyms[variant] != canonical:
            raise ValueError(f"{row['where']} gives {variant} another name than an earlier row")
        synonyms[variant] = canonical
    return synonyms, donor_rows


# Normalize formatting only: keep words, order, legal forms.
def get_employer_key(name: str) -> str:
    name = name.upper().replace("&", " AND ")
    return " ".join(name.replace(",", " ").replace(".", "").split())


# Map each spelling key to its reviewed name.
def _build_aliases(synonyms: dict[str, str]) -> dict[str, str]:
    aliases = {}
    for variant, canonical in synonyms.items():
        tidy = _tidy_employer_name(canonical, keep_glued_ampersand=True)
        for name in (variant, canonical):
            key = get_employer_key(name)
            if key in aliases and aliases[key] != tidy:
                raise ValueError(f"Conflicting company spellings in employer rules: {name}")
            aliases[key] = tidy
    return aliases


# Tidy an employer name's punctuation only.
def _tidy_employer_name(name: str, keep_glued_ampersand: bool = False) -> str:
    text = name.upper()
    text = _LOOSE_AMPERSAND_RE.sub(" AND ", text) if keep_glued_ampersand else text.replace("&", " AND ")
    text = _PLAIN_DOT_RE.sub("", text.replace(",", " "))
    return " ".join(text.split())


# Read the apart rows of employer_rules.csv.
def _read_apart_rows(rows: list[dict]) -> tuple[set[frozenset[str]], list[tuple[str, frozenset[str]]]]:
    for_everyone, for_one_donor = set(), []
    for row in common.select_action_rows(rows, "apart"):
        pair = frozenset((get_employer_key(row["variant"]), get_employer_key(row["canonical"])))
        if len(pair) != 2:
            raise ValueError(f"{row['where']}: an apart row needs two different names")
        if row["anchor_sub_id"]:
            for_one_donor.append((row["anchor_sub_id"], pair))
        else:
            for_everyone.add(pair)
    return for_everyone, for_one_donor


# Stop when rows join two names kept apart.
def _check_apart_rows(aliases: dict[str, str], kept_apart: set[frozenset[str]]) -> None:
    for pair in kept_apart:
        if len({aliases.get(name, name) for name in pair}) == 1:
            raise ValueError(f"Employer rules both join and keep apart: {sorted(pair)}")


# Read occupations.csv; stop on a contradiction.
def build_occupations(rows: list[dict]) -> Occupations:
    for row in rows:
        if row["text"] != tidy_box_text(row["text"]):
            raise ValueError(f"{row['where']} names {row['text']!r}, which no filed box keeps once tidied")
    readings = {
        row["text"]: ("" if row["occupation"] == common.CLEAR else row["occupation"])
        for row in rows
        if row["occupation"]
    }
    further = sorted(wording for wording in set(readings.values()) if readings.get(wording, wording) != wording)
    if further:
        raise ValueError(f"occupations.csv: these wordings are read again as another text: {further[:5]}")
    categories_of_job = defaultdict(set)
    for row in rows:
        shown = readings.get(row["text"], row["text"])
        if shown:
            categories_of_job[shown].add(row["category"])
    two = sorted(job for job, categories in categories_of_job.items() if len(categories) > 1)
    if two:
        raise ValueError(f"occupations.csv: these jobs have two categories: {two[:5]}")
    return Occupations(
        readings=readings,
        statuses={row["text"]: row["status"] for row in rows if row["status"]},
        categories={row["text"]: row["category"] for row in rows if row["category"]},
    )


# Return the reviewed spelling of an employer name.
def get_employer_spelling(name: str, company_names: CompanyNames) -> str:
    return find_reviewed_name(name, company_names) or _tidy_employer_name(name)


# Return the reviewed name of a company spelling.
def find_reviewed_name(name: str, company_names: CompanyNames) -> str | None:
    return company_names.aliases.get(get_employer_key(name))


# Read the rows of filing_corrections.csv by sub_id.
def build_filing_corrections(rows: list[dict]) -> pd.DataFrame:
    columns = ["sub_id", *_FILED_BOXES, "occupation_category"]
    return pd.DataFrame(rows, columns=columns, dtype=object).set_index("sub_id")


# Write the reviewed work boxes of each named filing.
def apply_filing_corrections(df: pd.DataFrame, corrections: pd.DataFrame) -> None:
    sub_ids = df["sub_id"]
    for column in _FILED_BOXES:
        cells = corrections.loc[corrections[column].ne(""), column]
        cells = cells.where(cells.str.upper().ne(common.CLEAR), pd.NA)
        found = sub_ids[sub_ids.isin(cells.index)]
        df.loc[found.index, column] = found.map(cells)


# Return the category a row gives its filing, by sub_id.
def get_reviewed_categories(corrections: pd.DataFrame) -> pd.Series:
    return corrections.loc[corrections["occupation_category"].ne(""), "occupation_category"]


# Set every person's company, occupation, category and status.
def read_work(df: pd.DataFrame, work_rules: WorkRules, reviewed_categories: pd.Series) -> None:
    rows = df.index[df["entity_type"].eq("INDIVIDUAL")]
    employers = df.loc[rows, "contributor_employer"].map(tidy_box_text)
    occupations = df.loc[rows, "contributor_occupation"].map(tidy_box_text)
    first = common.fill_text(df.loc[rows, "contributor_first_name"])
    last = common.fill_text(df.loc[rows, "contributor_last_name"])
    keys = list(zip(employers, occupations, zip(first, last, strict=True), strict=True))
    read = {key: read_filing_work(*key, work_rules) for key in set(keys)}
    columns = ["_company", "contributor_occupation", "occupation_category", "_work_status"]
    readings = pd.DataFrame([read[key] for key in keys], index=rows, columns=columns)
    reviewed = df.loc[rows, "sub_id"].map(reviewed_categories).dropna()
    readings.loc[reviewed.index, "occupation_category"] = reviewed
    readings["contributor_occupation"] = readings["contributor_occupation"].replace("", np.nan)
    readings["_employer_text"], readings["_occupation_text"] = employers, occupations
    df[["_company", "_work_status", "_employer_text", "_occupation_text"]] = ""
    df[["contributor_occupation", "occupation_category"]] = None
    df.loc[rows, readings.columns] = readings


# Return a box text tidied, or empty for no answer.
def tidy_box_text(text: object) -> str:
    if not isinstance(text, str):
        return ""
    tidy = text.strip().upper()
    for entity, written in _HTML_ENTITIES.items():
        tidy = tidy.replace(entity, written)
    tidy = re.sub(r"&[A-Z]+;|[{}]", "", tidy)
    for prefix in _FORM_MENU_PREFIXES:
        tidy = tidy.removeprefix(prefix).strip()
    tidy = re.sub(r"[.,;:/\\]+\s*$", "", tidy)
    tidy = " ".join(tidy.split())
    return "" if tidy in common.MISSING_VALUES or tidy.replace(".", "") in common.MISSING_VALUES else tidy


# Return one filing's company, occupation, category and status.
def read_filing_work(employer: str, occupation: str, filer: tuple[str, str], work_rules: WorkRules) -> tuple:
    in_employer = read_box(employer, True, work_rules, filer)
    in_occupation = read_box(occupation, False, work_rules, filer)
    status = _choose_status({in_employer.status, in_occupation.status})
    company = in_employer.company or in_occupation.company
    shown = in_occupation
    if in_occupation.job in _NON_JOB_VALUES and in_employer.job not in _NON_JOB_VALUES:
        shown = in_employer
    if shown.job:
        return company, shown.job, shown.category, status
    return company, "", work_rules.occupations.categories.get(status, "NO OCCUPATION"), status


# Read one tidied box text by lookup.
def read_box(text: str, employer: bool, work_rules: WorkRules, filer: tuple[str, str] = ("", "")) -> BoxReading:
    if not text:
        return BoxReading()
    key = get_employer_key(text)
    names_nothing = len(text) <= _LONGEST_EMPTY_TEXT or not re.search(r"[A-Z]", text) or "@" in text
    names = work_rules.company_names
    known = key in names.rename_keys or (employer and not names_nothing and key in names.known_keys)
    company = get_employer_spelling(text, names) if known else ""
    occupation = _read_occupation(text, company, work_rules.occupations)
    if occupation is not None:
        return occupation
    if company or names_nothing:
        return BoxReading(company)
    if _names_the_filer(text, *filer):
        return BoxReading(status="SELF-EMPLOYED")
    if employer:
        return BoxReading(get_employer_spelling(text, names))
    return BoxReading(job=text)


# Read occupation rules before considering misspelled statuses.
def _read_occupation(text: str, company: str, occupations: Occupations) -> BoxReading | None:
    if text in occupations.readings or text in occupations.statuses or text in occupations.categories:
        job = occupations.readings.get(text, "" if company else text)
        category = occupations.categories.get(text, "")
        status = occupations.statuses.get(text) or next(
            (each for each in (job, category) if each in common.STATUS_WORDS), ""
        )
        return BoxReading(company, job, status, category)
    status = _STATUS_OF_LETTERS.get(common.keep_letters(text))
    if status is None:
        return None
    status = occupations.statuses.get(status, status)
    return BoxReading(company, status, status, occupations.categories.get(status, ""))


# Say whether a text is the filer's own name.
def _names_the_filer(text: str, first: str, last: str) -> bool:
    given = common.get_full_words(first)
    own = given | common.get_full_words(last)
    return bool(given) and common.get_full_words(text) == own and not common.LEGAL_SUFFIX_RE.search(text)


# Return the first status of a list, by rank.
def _choose_status(statuses: set[str]) -> str:
    if "RETIRED" in statuses:
        return "RETIRED"
    if statuses - {"", "SELF-EMPLOYED"}:
        return "NOT EMPLOYED"
    return "SELF-EMPLOYED" if "SELF-EMPLOYED" in statuses else ""


# Say whether an apart row keeps two names apart.
def are_kept_apart(name: str, other: str, apart: frozenset) -> bool:
    return frozenset(map(get_employer_key, (name, other))) in apart


# Write each filing's employer, status and previous employer.
def resolve_employers(df: pd.DataFrame, reviewed_rows: tuple[dict, ...], work_rules: WorkRules) -> None:
    company = _apply_donor_rows(df, work_rules.company_names)
    status = df["_work_status"].map(_EMPLOYER_STATUS_OF)
    df["previous_employer"] = find_previous_employers(df, company, status, reviewed_rows, work_rules)
    df["employer_status"] = status
    working = ~status.isin(["retired", "not_employed"]) & company.ne("")
    df["contributor_employer"] = company.where(working, np.nan)


# Return each filing's company, the donor's own rows applied.
def _apply_donor_rows(df: pd.DataFrame, company_names: CompanyNames) -> pd.Series:
    donor_rows = _find_donor_rows(df, company_names)
    named = df["donor_key"].isin({donor for donor, _ in donor_rows})
    rows = df.index[named & common.find_confirmed_people(df)]
    texts = df.loc[rows, "_company"].where(df.loc[rows, "_company"].ne(""), df.loc[rows, "_employer_text"])
    donors = df.loc[rows, "donor_key"]
    found = [
        _find_donor_row_name(get_employer_key(text), donor, donor_rows, company_names.aliases) if text else None
        for text, donor in zip(texts, donors, strict=True)
    ]
    return pd.Series(found, index=rows, dtype=object).reindex(df.index).fillna(df["_company"])


# Return each donor's own rows, by donor and spelling.
def _find_donor_rows(df: pd.DataFrame, company_names: CompanyNames) -> dict:
    anchors = map_anchors_to_donors(df)
    by_donor, missing = {}, []
    for anchor, variant, canonical in company_names.donor_rows:
        donor = anchors.get(anchor)
        if not donor:
            missing.append(anchor)
            continue
        name = get_employer_spelling(canonical, company_names)
        key = (donor, variant)
        if key in by_donor and by_donor[key] != name:
            raise ValueError(f"Conflicting employer rules for evidence filing {anchor}")
        by_donor[key] = name
    _check_donor_rows(by_donor, find_donor_apart_rows(anchors, company_names), company_names)
    if missing:
        logger.warning("%s employer rules found no confirmed filing: %s", len(missing), ", ".join(missing[:5]))
    return by_donor


# Map each confirmed person's filing to its donor key.
def map_anchors_to_donors(df: pd.DataFrame) -> dict[str, str]:
    return common.map_donor_keys(df[common.find_confirmed_people(df)])


# Stop on donor rows that contradict other rows.
def _check_donor_rows(by_donor: dict[tuple[str, str], str], apart_of: dict, company_names: CompanyNames) -> None:
    for (donor, variant), name in by_donor.items():
        canonical = get_employer_key(name)
        if are_kept_apart(variant, name, apart_of.get(donor, company_names.apart_for_everyone)):
            raise ValueError(f"The employer rule of donor {donor} joins names kept apart: {variant}")
        if by_donor.get((donor, canonical), name) != name:
            raise ValueError(f"The employer rule of donor {donor} leads to another row: write it to the last name")


# Return the names kept apart for each donor with rows.
def find_donor_apart_rows(anchors: dict[str, str], company_names: CompanyNames) -> dict[str, frozenset]:
    apart_of = {}
    for anchor, pair in company_names.apart_for_one_donor:
        if anchor in anchors:
            donor = anchors[anchor]
            apart_of[donor] = apart_of.get(donor, company_names.apart_for_everyone) | {pair}
    return apart_of


# Return a donor's own reviewed name for a spelling.
def _find_donor_row_name(key: str, donor_key: str, donor_rows: dict[tuple[str, str], str], aliases: dict) -> str | None:
    for spelling in (key, get_employer_key(aliases.get(key, key))):
        target = donor_rows.get((donor_key, spelling))
        if target:
            return target
    return None


# Return the previous employer of each retired filing.
def find_previous_employers(
    df: pd.DataFrame, company: pd.Series, status: pd.Series, reviewed_rows: tuple[dict, ...], work_rules: WorkRules
) -> pd.Series:
    people = df["entity_type"].eq("INDIVIDUAL")
    own = company.where(people & status.ne("not_employed"), "")
    earlier = _find_earlier_company(df[people], own[people]).reindex(df.index, fill_value="")
    donor_of = common.map_donor_keys(df)
    reviewed = df["donor_key"].map(_map_reviewed_employers(reviewed_rows, donor_of, work_rules))
    choices = [
        (~people | status.ne("retired"), ""),
        (df["identity_status"].ne("confirmed"), own),
        (reviewed.notna(), reviewed),
        (own.ne(""), own),
    ]
    chosen = np.select([choice for choice, _ in choices], [value for _, value in choices], default=earlier)
    return pd.Series(chosen, index=df.index, dtype=object)


# Return the company the donor's last earlier filing names.
def _find_earlier_company(df: pd.DataFrame, named: pd.Series) -> pd.Series:
    filings = df[["donor_key", "contribution_receipt_date", "sub_id"]].assign(company=named.replace("", pd.NA))
    ordered = filings.sort_values(["contribution_receipt_date", "sub_id"])
    named_so_far = ordered.groupby("donor_key")["company"].ffill()
    named_before = named_so_far.groupby(ordered["donor_key"]).shift()
    return named_before.reindex(df.index).fillna("")


# Return the reviewed previous employer of each donor.
def _map_reviewed_employers(reviewed_rows: tuple[dict, ...], donors: dict, work_rules: WorkRules) -> dict:
    found, missing = {}, []
    for row in reviewed_rows:
        value = row["previous_employer"]
        donor = donors.get(row["sub_id"])
        if not donor:
            missing.append(row["sub_id"])
        else:
            found[donor] = (
                "" if value.upper() == common.CLEAR else read_box(tidy_box_text(value), True, work_rules).company
            )
    if missing:
        logger.warning("%s previous employer rules found no filing: %s", len(missing), ", ".join(missing[:5]))
    return found
