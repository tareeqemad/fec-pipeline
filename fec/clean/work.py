"""Read each filing's work boxes, then employer status by donor."""

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import cache, partial
from itertools import combinations

import numpy as np
import pandas as pd
from rapidfuzz.distance import OSA

from fec import common
from fec.clean import addresses

logger = common.get_logger(__name__)

_LOOSE_AMPERSAND_RE = re.compile(r"(?<![A-Z0-9])&|&(?![A-Z0-9])")
_PLAIN_DOT_RE = re.compile(r"\.(?!(?:" + "|".join(common.get_ordered_words("web_endings")) + r")\b)")
_SEPARATORS = common.get_words("company_name_separators")
_SHORT_WORDS = {(row["word"], row["means"]) for row in common.get_word_rows("company_short_words")}
_ADDRESS_TRUST = common.get_word_map("address_trust")
_EMPLOYER_STATUS_OF = {"RETIRED": "retired", "NOT EMPLOYED": "not_employed", "SELF-EMPLOYED": "self_employed"}
# Replaced in file order, before any other entity is dropped.
_HTML_ENTITIES = common.get_word_map("html_entities")
# A web form's unchosen menu left before the text.
_FORM_MENU_PREFIXES = common.get_ordered_words("form_menu_prefixes")
_STATUS_LETTERS = {status: common.keep_letters(status) for status in common.get_ordered_words("status_words")}
_MIN_PREFIX = 7  # SELFEMP: a truncated SELF-EMPLOYED
_SHORTEST_STATUS_TEXT = 6  # letters a status filed with a slip needs
# Company name lengths that allow one slip, then two.
_SHORTEST_NAME_WITH_A_SLIP = 7
_SHORTEST_NAME_WITH_TWO_SLIPS = 12
# A box text this short or shorter names nothing.
_LONGEST_TEXT_NAMING_NOTHING = 2
_NON_JOB_VALUES = common.STATUS_WORDS | {""}


@dataclass(frozen=True)
class Occupations:
    """The rows of occupations.csv, by text."""

    readings: dict[str, str]
    # The work status a text states (MYSELF is SELF-EMPLOYED).
    statuses: dict[str, str]
    # The category of each text that has one.
    categories: dict[str, str]


@dataclass(frozen=True)
class CompanyNames:
    """The reviewed company names of employer_rules.csv, as build_company_names reads them."""

    # A spelling (employer_rule_key) -> its reviewed name, for every donor.
    aliases: dict[str, str]
    scoped: tuple[tuple[str, str, str], ...]
    apart_for_everyone: frozenset[frozenset[str]]
    apart_for_one_donor: tuple[tuple[str, frozenset[str]], ...]
    companies: frozenset[str]
    employer_names: frozenset[str]


@dataclass(frozen=True)
class WorkRules:
    """What the reviewed rules say about a work text."""

    company_names: CompanyNames
    occupations: Occupations


@dataclass(frozen=True)
class BoxReading:
    """What one box text names."""

    company: str = ""
    job: str = ""
    status: str = ""
    category: str = ""


def build_company_names(rows: list[dict]) -> CompanyNames:
    """Read employer_rules.csv; stop on contradicting rows."""
    synonyms, renames, scoped = _read_name_rules(rows)
    _resolve_chains(synonyms)
    aliases = _build_aliases(synonyms)
    apart_for_everyone, apart_for_one_donor = _read_names_kept_apart(rows)
    _check_names_kept_apart(aliases, apart_for_everyone)
    companies = {make_employer_rule_key(name) for name in (*renames, *renames.values())}
    employer_names = set(aliases) | {key for _anchor, key, _name in scoped}
    employer_names |= {make_employer_rule_key(name) for _anchor, _key, name in scoped}
    return CompanyNames(
        aliases=aliases,
        scoped=tuple(scoped),
        apart_for_everyone=frozenset(apart_for_everyone),
        apart_for_one_donor=tuple(apart_for_one_donor),
        companies=frozenset(companies),
        employer_names=frozenset(employer_names),
    )


def _read_name_rules(rows: list[dict]) -> tuple[dict[str, str], dict[str, str], list[tuple[str, str, str]]]:
    """Read the rename and spelling rows of employer_rules.csv."""
    synonyms, renames, scoped = {}, {}, []
    for row in rows:
        variant, canonical, anchor, action = _read_company_rule(row)
        if action == "apart":
            continue
        if anchor:
            scoped.append((anchor, make_employer_rule_key(variant), canonical))
            continue
        if variant in synonyms and synonyms[variant] != canonical:
            raise ValueError(f"{row['where']} gives {variant} another name than an earlier row")
        synonyms[variant] = canonical
        if action == "rename":
            renames[variant] = canonical
    return synonyms, renames, scoped


def _read_company_rule(row: dict[str, str]) -> tuple[str, str, str, str]:
    """Return the cells of one employer rule row."""
    return row["variant"].upper(), row["canonical"].upper(), row["anchor_sub_id"], row["action"]


def make_employer_rule_key(name: str) -> str:
    """Normalize formatting only: keep words, order, legal forms."""
    name = name.upper().replace("&", " AND ")
    return " ".join(name.replace(",", " ").replace(".", "").split())


def _resolve_chains(synonyms: dict[str, str]) -> None:
    """Follow each spelling to its final reviewed name."""
    for variant, first_target in synonyms.items():
        seen = {variant}
        target = first_target
        while target in synonyms and synonyms[target] != target:
            if target in seen:
                raise ValueError(f"Cycle in employer rules: {variant}")
            seen.add(target)
            target = synonyms[target]
        synonyms[variant] = target


def _build_aliases(synonyms: dict[str, str]) -> dict[str, str]:
    """Map each spelling key to its reviewed name."""
    aliases = {}
    for variant, canonical in synonyms.items():
        tidy = _tidy_employer_name(canonical, keep_glued_ampersand=True)
        for name in (variant, canonical):
            key = make_employer_rule_key(name)
            if key in aliases and aliases[key] != tidy:
                raise ValueError(f"Conflicting company spellings in employer rules: {name}")
            aliases[key] = tidy
    return aliases


def _tidy_employer_name(name: str, keep_glued_ampersand: bool = False) -> str:
    """Tidy an employer name's punctuation only."""
    text = name.upper()
    text = _LOOSE_AMPERSAND_RE.sub(" AND ", text) if keep_glued_ampersand else text.replace("&", " AND ")
    text = _PLAIN_DOT_RE.sub("", text.replace(",", " "))
    return " ".join(text.split())


def _read_names_kept_apart(rows: list[dict]) -> tuple[set[frozenset[str]], list[tuple[str, frozenset[str]]]]:
    """Read the apart rows of employer_rules.csv."""
    for_everyone, for_one_donor = set(), []
    for row in common.select_action_rows(rows, "apart"):
        variant, canonical, anchor, _action = _read_company_rule(row)
        pair = frozenset(map(make_employer_rule_key, (variant, canonical)))
        if len(pair) != 2:
            raise ValueError(f"{row['where']}: an apart row needs two different names")
        if anchor:
            for_one_donor.append((anchor, pair))
        else:
            for_everyone.add(pair)
    return for_everyone, for_one_donor


def _check_names_kept_apart(aliases: dict[str, str], kept_apart: set[frozenset[str]]) -> None:
    """Stop when rows join two names kept apart."""
    for pair in kept_apart:
        if len({aliases.get(name, name) for name in pair}) == 1:
            raise ValueError(f"Employer rules both join and keep apart: {sorted(pair)}")


def build_occupations(rows: list[dict]) -> Occupations:
    """Read occupations.csv; stop on a contradiction."""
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


def get_reviewed_employer_name(name: str, company_names: CompanyNames) -> str:
    """Return the reviewed spelling of an employer name."""
    return _employer_spelling(name, make_employer_rule_key(name), company_names)


def _employer_spelling(name: str, key: str, company_names: CompanyNames) -> str:
    """Prefer a reviewed alias to punctuation cleanup."""
    alias = company_names.aliases.get(key)
    return alias if alias is not None else _tidy_employer_name(name)


def get_documented_employer_name(name: str, company_names: CompanyNames) -> str | None:
    """Return the reviewed name of a company spelling."""
    return company_names.aliases.get(make_employer_rule_key(name))


def read_work(df: pd.DataFrame, work_rules: WorkRules, reviewed_categories: pd.Series) -> None:
    """Set every person's company, occupation, category and status."""
    rows = df.index[df["entity_type"].eq("INDIVIDUAL")]
    tidy = cache(tidy_box_text)
    employers = df.loc[rows, "contributor_employer"].map(lambda text: tidy(text, employer=True))
    occupations = df.loc[rows, "contributor_occupation"].map(lambda text: tidy(text, employer=False))
    first = common.fill_text(df.loc[rows, "contributor_first_name"])
    last = common.fill_text(df.loc[rows, "contributor_last_name"])
    keys = zip(employers, occupations, zip(first, last, strict=True), strict=True)
    read = cache(partial(read_filing_work, work_rules=work_rules))
    columns = ["_company", "contributor_occupation", "occupation_category", "_work_status"]
    readings = pd.DataFrame([read(*key) for key in keys], index=rows, columns=columns)
    reviewed = df.loc[rows, "sub_id"].map(reviewed_categories).dropna()
    readings.loc[reviewed.index, "occupation_category"] = reviewed
    readings["contributor_occupation"] = readings["contributor_occupation"].replace("", np.nan)
    readings["_employer_text"], readings["_occupation_text"] = employers, occupations
    df[["_company", "_work_status", "_employer_text", "_occupation_text"]] = ""
    df[["contributor_occupation", "occupation_category"]] = None
    df.loc[rows, readings.columns] = readings


def tidy_box_text(text: object, employer: bool) -> str:
    """Return a box text tidied, or empty for no answer."""
    if not isinstance(text, str):
        return ""
    tidy = text.strip().upper()
    for entity, written in _HTML_ENTITIES.items():
        tidy = tidy.replace(entity, written)
    tidy = re.sub(r"&[A-Z]+;|[{}]", "", tidy)
    for prefix in _FORM_MENU_PREFIXES:
        tidy = tidy.removeprefix(prefix).strip()
    if not employer:
        tidy = re.sub(r"(\b[A-Z]{3,})\d+\b", r"\1", tidy)
        tidy = re.sub(r"^([A-Z ]+?)\s+\d+$", r"\1", tidy)
    tidy = re.sub(r"[.,;:/\\]+\s*$", "", tidy)
    tidy = " ".join(tidy.split())
    return "" if tidy in common.MISSING_VALUES or tidy.replace(".", "") in common.MISSING_VALUES else tidy


def read_filing_work(employer: str, occupation: str, filer: tuple[str, str], work_rules: WorkRules) -> tuple:
    """Return one filing's company, occupation, category and status."""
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


def read_box(text: str, employer: bool, work_rules: WorkRules, filer: tuple[str, str] = ("", "")) -> BoxReading:
    """Read one tidied box text by lookup."""
    if not text:
        return BoxReading()
    key = make_employer_rule_key(text)
    names_nothing = len(text) <= _LONGEST_TEXT_NAMING_NOTHING or not re.search(r"[A-Z]", text) or "@" in text
    names = work_rules.company_names
    known = key in names.companies or (employer and not names_nothing and key in names.employer_names)
    company = _employer_spelling(text, key, names) if known else ""
    occupation = _read_occupation(text, company, work_rules.occupations)
    if occupation is not None:
        return occupation
    if company or names_nothing:
        return BoxReading(company)
    if _names_the_filer(text, *filer):
        return BoxReading(status="SELF-EMPLOYED")
    if employer:
        return BoxReading(_employer_spelling(text, key, names))
    return BoxReading(job=text)


def _read_occupation(text: str, company: str, occupations: Occupations) -> BoxReading | None:
    """Read occupation rules before considering misspelled statuses."""
    if text in occupations.readings or text in occupations.statuses or text in occupations.categories:
        job = occupations.readings.get(text, "" if company else text)
        category = occupations.categories.get(text, "")
        status = occupations.statuses.get(text) or next(
            (each for each in (job, category) if each in common.STATUS_WORDS), ""
        )
        return BoxReading(company, job, status, category)
    slip = read_status_word(text)
    if slip:
        slip = occupations.statuses.get(slip, slip)
        return BoxReading(company, slip, slip, occupations.categories.get(slip, ""))
    return None


@cache
def read_status_word(text: str) -> str | None:
    """Return the status a text means, slips included."""
    letters = common.keep_letters(text.upper())
    if len(letters) < _SHORTEST_STATUS_TEXT:
        return None
    best, best_distance = None, math.inf
    for status, target in _STATUS_LETTERS.items():
        if letters == target:
            return status
        allowed = common.count_allowed_slips(len(target))
        distance = OSA.distance(letters, target, score_cutoff=allowed)
        if distance <= allowed and distance < best_distance:
            best, best_distance = status, distance
    if best is not None:
        return best
    if len(letters) >= _MIN_PREFIX and _STATUS_LETTERS["SELF-EMPLOYED"].startswith(letters):
        return "SELF-EMPLOYED"
    return None


def _names_the_filer(text: str, first: str, last: str) -> bool:
    """Say whether a text is the filer's own name."""
    given = common.get_name_words_without_initials(first)
    own = given | common.get_name_words_without_initials(last)
    return (
        bool(given) and common.get_name_words_without_initials(text) == own and not common.LEGAL_SUFFIX_RE.search(text)
    )


def _choose_status(statuses: set[str]) -> str:
    """Return the first status of a list, by rank."""
    if "RETIRED" in statuses:
        return "RETIRED"
    if statuses - {"", "SELF-EMPLOYED"}:
        return "NOT EMPLOYED"
    return "SELF-EMPLOYED" if "SELF-EMPLOYED" in statuses else ""


def make_company_spelling_key(name: str) -> str:
    """Return the name without THE and legal form."""
    parts = make_employer_rule_key(name).split()
    if len(parts) > 1 and parts[0] == "THE":
        parts = parts[1:]
    while len(parts) > 1 and parts[-1] in common.LEGAL_FORMS:
        parts.pop()
    return " ".join(parts)


def _apply_donor_company_rows(df: pd.DataFrame, company_names: CompanyNames) -> pd.Series:
    """Return each filing's company, the donor's own rows applied."""
    scoped = _get_scoped_employer_rules(df, company_names)
    named = df["donor_key"].isin({donor for donor, _ in scoped})
    rows = df.index[named & common.find_confirmed_people(df)]
    texts = df.loc[rows, "_company"].where(df.loc[rows, "_company"].ne(""), df.loc[rows, "_employer_text"])
    donors = df.loc[rows, "donor_key"]
    found = [
        _find_scoped_name(make_employer_rule_key(text), donor, scoped, company_names.aliases) if text else None
        for text, donor in zip(texts, donors, strict=True)
    ]
    return pd.Series(found, index=rows, dtype=object).reindex(df.index).fillna(df["_company"])


def _get_scoped_employer_rules(df: pd.DataFrame, company_names: CompanyNames) -> dict:
    """Return each donor's own employer rules."""
    anchors = _map_anchor_donors(df)
    donor_rules, missing = {}, []
    for anchor, variant, canonical in company_names.scoped:
        donor = anchors.get(anchor)
        if not donor:
            missing.append(anchor)
            continue
        name = get_reviewed_employer_name(canonical, company_names)
        key = (donor, variant)
        if key in donor_rules and donor_rules[key] != name:
            raise ValueError(f"Conflicting employer rules for evidence filing {anchor}")
        donor_rules[key] = name
    _check_donor_rules(donor_rules, _find_names_kept_apart_for_donors(anchors, company_names), company_names)
    if missing:
        logger.warning("%s employer rules found no confirmed filing: %s", len(missing), ", ".join(missing[:5]))
    return donor_rules


def _map_anchor_donors(df: pd.DataFrame) -> dict[str, str]:
    """Map each anchor sub_id to its donor key."""
    confirmed = common.find_confirmed_people(df)
    return common.map_donor_keys(df.loc[confirmed, ["sub_id", "donor_key"]])


def _check_donor_rules(
    donor_rules: dict[tuple[str, str], str], apart_for_donors: set, company_names: CompanyNames
) -> None:
    """Stop on donor rows that contradict other rows."""
    for (donor, variant), name in donor_rules.items():
        canonical = make_employer_rule_key(name)
        pair = frozenset((variant, canonical))
        if pair in company_names.apart_for_everyone or (donor, pair) in apart_for_donors:
            raise ValueError(f"The employer rule of donor {donor} joins names kept apart: {variant}")
        if donor_rules.get((donor, canonical), name) != name:
            raise ValueError(f"The employer rule of donor {donor} leads to another row: write it to the last name")


def _find_names_kept_apart_for_donors(anchors: dict[str, str], company_names: CompanyNames) -> set:
    """Return the apart rows that hold for one donor."""
    return {(anchors[anchor], pair) for anchor, pair in company_names.apart_for_one_donor if anchor in anchors}


def _find_scoped_name(key: str, donor_key: str, scoped: dict[tuple[str, str], str], aliases: dict) -> str | None:
    """Return a donor's own reviewed name for a spelling."""
    direct = scoped.get((donor_key, key))
    if direct or key not in aliases:
        return direct or None
    return scoped.get((donor_key, make_employer_rule_key(aliases[key]))) or None


def resolve_employers(df: pd.DataFrame, reviewed_rows: tuple[dict, ...], work_rules: WorkRules) -> None:
    """Write each filing's employer, status and previous employer."""
    company = _apply_donor_company_rows(df, work_rules.company_names)
    status = df["_work_status"].map(_EMPLOYER_STATUS_OF)
    df["previous_employer"] = find_previous_employers(df, company, status, reviewed_rows, work_rules)
    df["employer_status"] = status
    working = ~status.isin(["retired", "not_employed"]) & company.ne("")
    df["contributor_employer"] = company.where(working, np.nan)


def find_previous_employers(
    df: pd.DataFrame, company: pd.Series, status: pd.Series, reviewed_rows: tuple[dict, ...], work_rules: WorkRules
) -> pd.Series:
    """Return the previous employer of each retired filing."""
    people = df["entity_type"].eq("INDIVIDUAL")
    own = company.where(people & status.ne("not_employed"), "")
    earlier = _find_company_named_earlier(df[people], own[people]).reindex(df.index, fill_value="")
    donor_of_filing = common.map_donor_keys(df)
    reviewed = df["donor_key"].map(_get_reviewed_previous_employers(reviewed_rows, donor_of_filing, work_rules))
    choices = [
        (~people | status.ne("retired"), ""),
        (df["identity_status"].ne("confirmed"), own),
        (reviewed.notna(), reviewed),
        (own.ne(""), own),
    ]
    chosen = np.select([choice for choice, _ in choices], [value for _, value in choices], default=earlier)
    return pd.Series(chosen, index=df.index, dtype=object)


def _find_company_named_earlier(df: pd.DataFrame, named: pd.Series) -> pd.Series:
    """Return the company the donor's last earlier filing names."""
    filings = df[["donor_key", "contribution_receipt_date", "sub_id"]].assign(company=named.replace("", pd.NA))
    ordered = filings.sort_values(["contribution_receipt_date", "sub_id"])
    named_so_far = ordered.groupby("donor_key")["company"].ffill()
    named_before = named_so_far.groupby(ordered["donor_key"]).shift()
    return named_before.reindex(df.index).fillna("")


def _get_reviewed_previous_employers(reviewed_rows: tuple[dict, ...], donors: dict, work_rules: WorkRules) -> dict:
    """Return the reviewed previous employer of each donor."""
    found, missing = {}, []
    for row in reviewed_rows:
        value = row["previous_employer"]
        donor = donors.get(row["sub_id"])
        if not donor:
            missing.append(row["sub_id"])
        else:
            found[donor] = (
                "" if value.upper() == common.CLEAR else read_box(tidy_box_text(value, True), True, work_rules).company
            )
    if missing:
        logger.warning("%s previous employer rules found no filing: %s", len(missing), ", ".join(missing[:5]))
    return found


def classify_employers(names: list[str], offices: pd.DataFrame, decisions: list[dict]) -> pd.DataFrame:
    """Attach evidence by exact label after donor matching."""
    reviewed = {row["name"]: row for row in decisions}
    addresses_by_name = {
        row.employer_name: " ".join(filter(None, (getattr(row, field) for field in common.ADDRESS_TABLE_COLUMNS)))
        for row in offices.fillna("").itertuples()
    }
    rows = []
    for name in names:
        decision = reviewed.get(name)
        if decision is None:
            rows.append((name, "unknown", "", "", "Not yet reviewed"))
            continue
        address = decision["verified_address"]
        if address and address != addresses_by_name.get(name):
            raise ValueError(f"Office changed for {name}: review employer_decisions.csv")
        rows.append((name, decision["entity_type"], decision["source"], decision["address_source"], decision["reason"]))
    return pd.DataFrame(rows, columns=["name", "entity_type", "source", "address_source", "reason"])


def clean_employer_offices(locations: pd.DataFrame, company_names: CompanyNames, employers: list[str]) -> pd.DataFrame:
    """Return each named company's publishable primary office, standardized."""
    offices = _put_offices_under_reviewed_names(locations, company_names)
    offices = offices[offices["employer_name"].isin(employers)]
    _check_employer_offices(offices)
    street, city = common.strip_text(offices["employer_address"]), common.strip_text(offices["employer_city"])
    has_place = street.ne("") | city.ne("")
    publish = offices["address_trust"].map(_ADDRESS_TRUST).eq("publish")
    published = offices[offices["is_primary"].eq("True") & has_place & publish]
    places = [
        addresses.standardize_office_address(
            row.employer_address, row.employer_city, row.employer_state, row.employer_zip
        )
        for row in published.itertuples()
    ]
    address = pd.DataFrame(places, columns=list(common.ADDRESS_TABLE_COLUMNS), index=published.index)
    coordinates = published[["employer_latitude", "employer_longitude"]].set_axis(list(common.POINT_COLUMNS), axis=1)
    return pd.concat([published[["employer_name"]], address, coordinates], axis=1)


def _put_offices_under_reviewed_names(locations: pd.DataFrame, company_names: CompanyNames) -> pd.DataFrame:
    """Put each office under its company's reviewed name."""
    reviewed = locations["employer_name"].map(lambda name: get_reviewed_employer_name(name, company_names))
    offices = locations.assign(employer_name=reviewed, joined=reviewed.ne(locations["employer_name"]))
    offices = offices.sort_values("joined", kind="stable")
    address = ["employer_name", "employer_address", "employer_city", "employer_state", "employer_zip"]
    no_address = offices["employer_address"].str.strip().eq("") & offices["employer_city"].str.strip().eq("")
    offices = offices[~(offices["joined"] & (no_address | offices.duplicated(address)))]
    primary = offices["is_primary"].eq("True")
    first_primary = offices[primary].drop_duplicates("employer_name").index
    offices.loc[primary & offices["joined"] & ~offices.index.isin(first_primary), "is_primary"] = "False"
    return offices.drop(columns="joined")


def _check_employer_offices(offices: pd.DataFrame) -> None:
    """Stop on a company without exactly one primary office."""
    if not offices["is_primary"].isin(["True", "False"]).all():
        raise ValueError("employer_locations.csv has an is_primary that is not True or False")
    if not offices["is_primary"].eq("True").groupby(offices["employer_name"]).sum().eq(1).all():
        raise ValueError("employer_locations.csv: each employer the filings name needs exactly one primary office")
    has_address = offices["employer_address"].str.strip().ne("")
    if (has_address & ~offices["address_trust"].str.strip().isin(_ADDRESS_TRUST)).any():
        raise ValueError("employer_locations.csv has an address_trust that is not a word of address_trust")


def find_own_spelling_pairs(df: pd.DataFrame, company_names: CompanyNames) -> list[tuple[str, str, str, str]]:
    """Find one donor's employer names that may be one."""
    named = common.find_confirmed_people(df) & df["contributor_employer"].notna()
    filed = df.loc[named, ["donor_key", "contributor_employer"]].drop_duplicates()
    apart_for_donors = _find_names_kept_apart_for_donors(_map_anchor_donors(df), company_names)
    pairs = []
    for donor, names in filed.groupby("donor_key")["contributor_employer"]:
        for name, other in combinations(sorted(names), 2):
            pair = frozenset(map(make_employer_rule_key, (name, other)))
            if pair in company_names.apart_for_everyone or (donor, pair) in apart_for_donors:
                continue
            apart = _describe_what_parts(make_company_spelling_key(name), make_company_spelling_key(other))
            if apart:
                pairs.append((donor, name, other, apart))
    return pairs


def _describe_what_parts(key: str, other: str) -> str:
    """Return what parts two company names of one donor."""
    key, other = key.replace("'", ""), other.replace("'", "")
    if key == other:
        return ""
    if _is_slip(key, other):
        return "slip"
    if _differ_by_short_words(key, other):
        return "short word"
    shorter, longer = sorted((key, other), key=len)
    if longer.startswith(shorter + " "):
        rest = longer[len(shorter) :].split()
        return "second name after a separator" if rest[0] in _SEPARATORS else "shorter name"
    if (
        " " not in shorter
        and len(shorter) >= common.SHORTEST_INITIALS
        and len(longer.split()) >= 2
        and common.get_initials(longer) == shorter
    ):
        return "initials"
    return ""


def _is_slip(one: str, two: str) -> bool:
    """Say whether two company names are a slip apart."""
    if re.sub(r"\D", "", one) != re.sub(r"\D", "", two):
        return False
    if one.replace(" ", "") == two.replace(" ", ""):
        return True
    shorter = min(len(one), len(two))
    allowed = 2 if shorter >= _SHORTEST_NAME_WITH_TWO_SLIPS else 1
    return shorter >= _SHORTEST_NAME_WITH_A_SLIP and OSA.distance(one, two) <= allowed


def _differ_by_short_words(key: str, other: str) -> bool:
    """Say whether two names differ only by short words."""
    words_a, words_b = key.split(), other.split()
    if len(words_a) != len(words_b):
        return False
    differing = [(a, b) for a, b in zip(words_a, words_b, strict=True) if a != b]
    return bool(differing) and all((a, b) in _SHORT_WORDS or (b, a) in _SHORT_WORDS for a, b in differing)
