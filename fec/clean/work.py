"""A filing's employer, occupation, category and status from its own two boxes; then employer status by donor.

Each box text is tidied (capitals, entities, spaces, end punctuation), then looked up:
    employer_rules.csv      a row names the text as a company, under its reviewed name: in the employer box any row
                            joining names (a donor's own row too), in the occupation box a "rename" row
    occupations.csv         the text as a job (its wording and category), a status it states, or nothing
    status_word             a status filed with a slip (RETIERD, SE;F EMPLOYED, SELF-EMPLO); a different word for
                            the same thing (MYSELF, JOBLESS) is a row of occupations.csv (status column)
A text with none of these is a company in the employer box and a job, as filed, in the occupation box, unless it
has one or two characters, no letter or an email address (it names nothing) or is the filer's own name (the filer
is self-employed). A text with no row of occupations.csv has no category and is listed in new_occupations.csv for a
person (or categorize.py) to give it a row.

The filing's work status is the first its boxes state of: retired, not employed, self-employed. Its company is the
employer box's, else the occupation box's; its occupation is the occupation box's job, else the employer box's,
else the status the occupation box states. An empty occupation takes the category of the status, else NO
OCCUPATION. Nothing in read_work reads another filing.

Company names: the reviewed rules file decides; code tidies punctuation and lists what a person should read. A
donor's own company rows apply once donors are known (apply_donor_company_rows).

read_work leaves in contributor_employer the company each filing names, whatever its status, so that matching
reads it as proof. Once donors are known, resolve_employers writes the status and moves the company where it
belongs: a working filing keeps it, a retired filing names it as its previous employer, a filing of a donor with no
work names none. Every retired filing of a person takes, in this order:
1. the reviewed answer for the donor (the previous_employer of a row of data/rules/filing_corrections.csv, read from
   their filings to other committees), on all the donor's retired filings; [CLEAR] means none;
2. the company the retired filing itself names (RETIRED FROM ACME, or ACME beside RETIRED);
3. else the company named by the donor's most recent earlier filing, working or retired. Earlier means before this
   filing in the order (contribution_receipt_date, sub_id), so a tie on the date is settled the same way on every run.
A filing's value never depends on a later filing. A donor whose identity is not confirmed keeps only what their own
filing names.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations

import numpy as np
import pandas as pd
from rapidfuzz.distance import OSA

from fec.common import (
    CLEAR,
    LEGAL_FORMS,
    LEGAL_SUFFIX_RE,
    filled_text,
    get_logger,
    name_words_without_initials,
    ordered_words,
    stripped_text,
    word_map,
    word_rows,
    words,
)

logger = get_logger(__name__)

_LETTERS_RE = re.compile(r"[^A-Z]")
# status word -> its letters alone; on a tie the earlier status wins
_STATUS_LETTERS = {status: _LETTERS_RE.sub("", status) for status in ordered_words("status_words")}
_MIN_PREFIX = 7  # SELFEMP: a truncated SELF-EMPLOYED


@lru_cache(maxsize=65536)
def status_word(text: object) -> str | None:
    """Return the status a text means: one slip away (two for long words) or a start of SELF-EMPLOYED."""
    if not isinstance(text, str):
        return None
    letters = _LETTERS_RE.sub("", text.upper())
    if len(letters) < 6:
        return None
    best, best_distance = None, 99
    for status, target in _STATUS_LETTERS.items():
        if letters == target:
            return status
        allowed = 2 if len(target) >= 10 else 1
        distance = OSA.distance(letters, target, score_cutoff=allowed)
        if distance <= allowed and distance < best_distance:
            best, best_distance = status, distance
    if best is not None:
        return best
    if len(letters) >= _MIN_PREFIX and "SELFEMPLOYED".startswith(letters):
        return "SELF-EMPLOYED"
    return None


@dataclass(frozen=True)
class Occupations:
    """The rows of occupations.csv, by text."""

    # The wording shown for a text that reads otherwise (ATTY is ATTORNEY); '' when the text names no job.
    readings: dict[str, str]
    # The work status a text states (MYSELF is SELF-EMPLOYED).
    statuses: dict[str, str]
    # The category of each text that has one.
    categories: dict[str, str]


def build_occupations(rows: list[dict]) -> Occupations:
    """Read the rows of occupations.csv; stop on a wording that reads on, or on one job with two categories.

    So a text is read once: the wording a row gives is final, and every row showing one wording gives one category.
    """
    readings = {
        row["text"]: ("" if row["occupation"] == CLEAR else row["occupation"]) for row in rows if row["occupation"]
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


def employer_rule_key(name: object) -> str:
    """Normalise formatting only: keep words, their order, and legal forms."""
    if not isinstance(name, str):
        return ""
    name = name.upper().replace("&", " AND ")
    return " ".join(name.replace(",", " ").replace(".", "").split())


def company_spelling_key(name: object) -> str:
    """Return the name without a leading THE and a closing legal form; spellings sharing it may be one company."""
    parts = employer_rule_key(name).split()
    if len(parts) > 1 and parts[0] == "THE":
        parts = parts[1:]
    while len(parts) > 1 and parts[-1] in LEGAL_FORMS:
        parts.pop()
    return " ".join(parts)


# An & that is not glued between two letters or digits: the one in "A & B", not the one in S&P.
_LOOSE_AMPERSAND_RE = re.compile(r"(?<![A-Z0-9])&|&(?![A-Z0-9])")
# A dot that does not start a web ending: the ones in "L.L.C.", not the one in AMAZON.COM.
_PLAIN_DOT_RE = re.compile(r"\.(?!(?:" + "|".join(ordered_words("web_endings")) + r")\b)")


def _tidy_employer_name(name: str, keep_glued_ampersand: bool = False) -> str:
    """Tidy punctuation only: & becomes AND, commas become spaces, plain dots go; the words stay."""
    text = name.upper()
    # A reviewed name keeps a glued & as the reviewer wrote it (S&P GLOBAL); a filed name never does.
    text = _LOOSE_AMPERSAND_RE.sub(" AND ", text) if keep_glued_ampersand else text.replace("&", " AND ")
    text = _PLAIN_DOT_RE.sub("", text.replace(",", " "))
    return " ".join(text.split())


def _read_company_rule(row: dict[str, str]) -> tuple[str, str, str, str]:
    return row["variant"].upper(), row["canonical"].upper(), row["anchor_sub_id"], row["action"]


def _read_name_rules(rows: list[dict], with_spellings: bool) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Read variant -> canonical rules; a "spelling" row joins spellings but, unlike "rename", proves no company.

    A row with anchor_sub_id holds only for the donor of that filing, in all of that donor's filings. An "apart"
    row joins nothing and is read by _read_names_kept_apart.
    """
    aliases, scoped = {}, []
    for number, row in enumerate(rows, start=2):
        variant, canonical, anchor, action = _read_company_rule(row)
        if action == "apart" or (action == "spelling" and not with_spellings):
            continue
        if anchor:
            scoped.append((anchor, employer_rule_key(variant), canonical))
            continue
        if variant in aliases and aliases[variant] != canonical:
            raise ValueError(f"Conflicting employer rule on row {number}")
        aliases[variant] = canonical
    return aliases, scoped


def _read_names_kept_apart(rows: list[dict]) -> tuple[set[frozenset[str]], list[tuple[str, frozenset[str]]]]:
    """Read the "apart" rows: two names a person read and found not to be one company.

    A row with no anchor_sub_id holds for every donor; a row with one holds for the donor of that filing only
    (WELLS FARGO and WELLS FARGO ADVISORS: a unit for one donor, while another donor's row joins them).
    """
    for_everyone, for_one_donor = set(), []
    for number, row in enumerate(rows, start=2):
        variant, canonical, anchor, action = _read_company_rule(row)
        if action != "apart":
            continue
        pair = frozenset((employer_rule_key(variant), employer_rule_key(canonical)))
        if len(pair) != 2:
            raise ValueError(f"An apart rule needs two different names on row {number}")
        if anchor:
            for_one_donor.append((anchor, pair))
        else:
            for_everyone.add(pair)
    return for_everyone, for_one_donor


def _check_names_kept_apart(aliases: dict[str, str], kept_apart: set[frozenset[str]]) -> None:
    # One row says the two are one company and another says they are not: a person must settle it.
    for pair in kept_apart:
        if len({aliases.get(name, name) for name in pair}) == 1:
            raise ValueError(f"Employer rules both join and keep apart: {sorted(pair)}")


def _resolve_chains(synonyms: dict[str, str]) -> None:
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
    aliases = {}
    for variant, canonical in synonyms.items():
        tidy = _tidy_employer_name(canonical, keep_glued_ampersand=True)
        for name in (variant, canonical):
            key = employer_rule_key(name)
            if key in aliases and aliases[key] != tidy:
                raise ValueError(f"Conflicting company spellings in employer rules: {name}")
            aliases[key] = tidy
    return aliases


@dataclass(frozen=True)
class CompanyNames:
    """The reviewed company names of employer_rules.csv, as build_company_names reads them."""

    # A spelling (employer_rule_key) -> its reviewed name, for every donor.
    aliases: dict[str, str] = field(default_factory=dict)
    # (anchor sub_id, spelling, reviewed name): a row that holds for the donor of that filing only.
    scoped: tuple[tuple[str, str, str], ...] = ()
    # Two names a person read and found not to be one company: for every donor, and for the donor of one filing.
    apart_for_everyone: frozenset[frozenset[str]] = frozenset()
    apart_for_one_donor: tuple[tuple[str, frozenset[str]], ...] = ()
    # The texts a "rename" row for every donor writes or reads, as employer_rule_key writes them: each names a company
    # wherever it is filed.
    companies: frozenset[str] = frozenset()
    # The texts any row joining names writes or reads, for every donor or for one: filed as an employer, each is the
    # name of a company to someone, so it is read as one there.
    employer_names: frozenset[str] = frozenset()


def build_company_names(rows: list[dict]) -> CompanyNames:
    """Read the rows of employer_rules.csv (fec.rules.read_rule_rows); stop on two rows that contradict each other."""
    synonyms, scoped = _read_name_rules(rows, with_spellings=True)
    # Resolve explicit chains; a spelling cannot acquire two meanings globally.
    _resolve_chains(synonyms)
    aliases = _build_aliases(synonyms)
    apart_for_everyone, apart_for_one_donor = _read_names_kept_apart(rows)
    _check_names_kept_apart(aliases, apart_for_everyone)
    renames, _scoped_renames = _read_name_rules(rows, with_spellings=False)
    companies = {employer_rule_key(name) for name in (*renames, *renames.values())}
    employer_names = set(aliases) | {key for _anchor, key, _name in scoped}
    employer_names |= {employer_rule_key(name) for _anchor, _key, name in scoped}
    return CompanyNames(
        aliases=aliases,
        scoped=tuple(scoped),
        apart_for_everyone=frozenset(apart_for_everyone),
        apart_for_one_donor=tuple(apart_for_one_donor),
        companies=frozenset(companies),
        employer_names=frozenset(employer_names),
    )


def documented_employer_name(name: object, company_names: CompanyNames) -> str | None:
    """Return the reviewed name for a company spelling, or None if the rules do not list it."""
    return company_names.aliases.get(employer_rule_key(name))


def _anchor_donors(df: pd.DataFrame) -> dict[str, str]:
    # Resolve evidence to its current donor; never match by company.
    confirmed = df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")
    return dict(zip(df.loc[confirmed, "sub_id"].astype(str), df.loc[confirmed, "donor_key"].astype(str), strict=True))


def names_kept_apart_for_donors(df: pd.DataFrame, company_names: CompanyNames) -> set[tuple[str, frozenset[str]]]:
    """Return (donor, pair) for each "apart" row that holds for one donor only."""
    anchors = _anchor_donors(df)
    return {(anchors[anchor], pair) for anchor, pair in company_names.apart_for_one_donor if anchor in anchors}


def _check_donor_rules(rules: dict[tuple[str, str], str], apart_for_donors: set, company_names: CompanyNames) -> None:
    # A row for one donor may not join what is kept apart, nor lead to another row of that donor.
    for (donor, variant), name in rules.items():
        pair = frozenset((variant, employer_rule_key(name)))
        if pair in company_names.apart_for_everyone or (donor, pair) in apart_for_donors:
            raise ValueError(f"The employer rule of donor {donor} joins names kept apart: {variant}")
        if rules.get((donor, employer_rule_key(name)), name) != name:
            raise ValueError(f"The employer rule of donor {donor} leads to another row: write it to the last name")


def _scoped_employer_rules(df: pd.DataFrame, company_names: CompanyNames) -> dict:
    anchors = _anchor_donors(df)
    rules, missing = {}, []
    for anchor, variant, canonical in company_names.scoped:
        donor = anchors.get(anchor)
        if not donor:
            missing.append(anchor)
            continue
        name = reviewed_employer_name(canonical, company_names)
        key = (str(donor), variant)
        if key in rules and rules[key] != name:
            raise ValueError(f"Conflicting employer rules for evidence filing {anchor}")
        rules[key] = name
    _check_donor_rules(rules, names_kept_apart_for_donors(df, company_names), company_names)
    if missing:
        logger.warning("WARNING: %s employer rules found no confirmed filing: %s", len(missing), ", ".join(missing[:5]))
    return rules


def _find_scoped_name(key: str, donor_key: str, scoped: dict[tuple[str, str], str], aliases: dict) -> str | None:
    for spelling in (key, employer_rule_key(aliases.get(key, key))):
        target = scoped.get((str(donor_key), spelling))
        if target:
            return target
    return None


def reviewed_employer_name(name: object, company_names: CompanyNames) -> str:
    """Return the reviewed spelling of an employer name for every donor, else the name with its punctuation tidied."""
    if not isinstance(name, str):
        return ""
    key = employer_rule_key(name)
    if key in company_names.aliases:
        return company_names.aliases[key]
    return _tidy_employer_name(name)


def apply_donor_company_rows(df: pd.DataFrame, company_names: CompanyNames) -> None:
    """Apply the reviewed company rows of one donor (anchor_sub_id), once donors are known.

    A row names the company a donor's filings mean by a text: the company read_work found, or, when it found none,
    the text of the employer box (SCULPTOR, NM: a word or two letters that name no company for anyone else).
    """
    scoped = _scoped_employer_rules(df, company_names)
    rows = df.index[df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")]
    texts = filled_text(df.loc[rows, "contributor_employer"])
    texts = texts.where(texts.ne(""), df.loc[rows, "_employer_text"])
    donors = df.loc[rows, "donor_key"].astype(str)
    found = [
        _find_scoped_name(employer_rule_key(text), donor, scoped, company_names.aliases) if text else None
        for text, donor in zip(texts, donors, strict=True)
    ]
    names = pd.Series(found, index=rows, dtype=object).dropna()
    df.loc[names.index, "contributor_employer"] = names


# What starts a second organisation written after the first one in one box.
_SEPARATORS = words("company_name_separators")
# A company word written short and a word it can stand for (ENT is ENTERTAINMENT or ENTERPRISES): read only to
# find a pair for the report, word by word; no name is written out.
_SHORT_WORDS = {(row["word"], row["means"]) for row in word_rows("company_short_words")}


def _differ_by_short_words(key: str, other: str) -> bool:
    """Tell whether two names have the same words but for words written short in one (ROBICO MGMT, MANAGEMENT)."""
    words_a, words_b = key.split(), other.split()
    if len(words_a) != len(words_b):
        return False
    differing = [(a, b) for a, b in zip(words_a, words_b, strict=True) if a != b]
    return bool(differing) and all((a, b) in _SHORT_WORDS or (b, a) in _SHORT_WORDS for a, b in differing)


def _is_slip(one: str, two: str) -> bool:
    """Tell whether two company names are a typing slip apart: the spacing, or one letter (two in a long name)."""
    # A number is never a slip: STORE 12 and STORE 13 are two stores.
    if re.sub(r"\D", "", one) != re.sub(r"\D", "", two):
        return False
    if one.replace(" ", "") == two.replace(" ", ""):
        return True
    # Measured on the filings of 2026-11-29: 58 pairs of one donor at these lengths, each read, each one company.
    shorter = min(len(one), len(two))
    return shorter >= 7 and OSA.distance(one, two) <= (2 if shorter >= 12 else 1)


def _employers_of_confirmed_donors(df: pd.DataFrame) -> pd.DataFrame:
    known = df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")
    return df.loc[known & df["contributor_employer"].notna(), ["donor_key", "contributor_employer"]].astype(str)


def _initials(name: str) -> str:
    return "".join(word[0] for word in name.split() if word[0].isalpha())


def _what_parts(key: str, other: str) -> str:
    """Return what parts two company names of one donor.

    "legal form", "slip", "shorter name" (one name starts with every word of the other), "second name after a
    separator" (ACME / BETA beside ACME: two organisations named together), "initials" (BMA beside BRAMAN
    MANAGEMENT ASSOCIATION), "short word" (ROBICO MGMT beside ROBICO MANAGEMENT), or nothing. An apostrophe is
    no difference here (EDDIES, EDDIE'S OF ROLAND PARK).
    """
    key, other = key.replace("'", ""), other.replace("'", "")
    if key == other:
        return "legal form"
    if _is_slip(key, other):
        return "slip"
    if _differ_by_short_words(key, other):
        return "short word"
    shorter, longer = sorted((key, other), key=len)
    if longer.startswith(shorter + " "):
        rest = longer[len(shorter) :].split()
        return "second name after a separator" if rest[0] in _SEPARATORS else "shorter name"
    if " " not in shorter and len(shorter) >= 2 and len(longer.split()) >= 2 and _initials(longer) == shorter:
        return "initials"
    return ""


def own_spelling_pairs(df: pd.DataFrame, company_names: CompanyNames) -> list[tuple[str, str, str, str]]:
    """Find two employer names of one confirmed donor that may be one company and that no reviewed row settles.

    Each pair is (donor, name, other name, what parts them): "legal form" when only THE or a legal form does,
    "slip" when a typing slip does, "shorter name" when one name starts with all the words of the other. Code
    joins none of them: the same text can be one firm written short, a unit of it, a firm renamed, or another
    firm (docs/decisions.md, 2026-12-14). A reviewed row decides.
    """
    filed = _employers_of_confirmed_donors(df).drop_duplicates()
    apart_for_donors = names_kept_apart_for_donors(df, company_names)
    pairs = []
    for donor, names in filed.groupby("donor_key")["contributor_employer"]:
        for name, other in combinations(sorted(names), 2):
            pair = frozenset((employer_rule_key(name), employer_rule_key(other)))
            if pair in company_names.apart_for_everyone or (str(donor), pair) in apart_for_donors:
                continue
            apart = _what_parts(company_spelling_key(name), company_spelling_key(other))
            if apart:
                pairs.append((str(donor), name, other, apart))
    return pairs


# The work status read_work took from the boxes, and the employer_status it gives.
_EMPLOYER_STATUS_OF = {"RETIRED": "retired", "NOT EMPLOYED": "not_employed", "SELF-EMPLOYED": "self_employed"}
WORKING = ("active", "self_employed")


def employer_status(work_status: str, company: str) -> str:
    """Return retired, not_employed or self_employed as the boxes state it, else active with a company or missing."""
    return _EMPLOYER_STATUS_OF.get(work_status) or ("active" if company else "missing")


def employer_statuses(df: pd.DataFrame) -> pd.Series:
    """Return the employer status of every filing; a committee and an organisation are named for their type."""
    work = zip(stripped_text(df["_work_status"]), stripped_text(df["contributor_employer"]), strict=True)
    status = pd.Series([employer_status(*each) for each in work], index=df.index, dtype=object)
    status[df["entity_type"].eq("COMMITTEE/PAC")] = "committee"
    status[df["entity_type"].eq("ORGANIZATION")] = "organization"
    return status


# A box that holds no answer at all (N/A, NONE, INFORMATION REQUESTED).
MISSING_VALUES = words("missing_values")
# RETIRED, SELF-EMPLOYED and the statuses of a filer with no work (NOT EMPLOYED, HOMEMAKER, STUDENT).
STATUS_WORDS = words("status_words")
# Replaced in file order, before any other entity is dropped.
_HTML_ENTITIES = word_map("html_entities")
# A web form's unchosen menu left before the text.
_FORM_MENU_PREFIXES = ordered_words("form_menu_prefixes")


@dataclass(frozen=True)
class WorkRules:
    """What the reviewed rules say about a work text: employer_rules.csv and occupations.csv."""

    company_names: CompanyNames
    occupations: Occupations


@dataclass(frozen=True)
class BoxReading:
    """What one box text names: a company, a job (the wording shown), a status, the job's category."""

    company: str = ""
    job: str = ""
    status: str = ""
    category: str = ""


def tidy_box_text(text: object, employer: bool) -> str:
    """Return a box text in capitals, entities written out, single spaces, no end punctuation; '' for no answer.

    Digits after a word are keying noise in an occupation (OWNER3, DENTIST 3779), part of a name in an employer
    (ROC360).
    """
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
    return "" if tidy in MISSING_VALUES or tidy.replace(".", "") in MISSING_VALUES else tidy


def read_box(text: str, employer: bool, work: WorkRules, filer: tuple[str, str] = ("", "")) -> BoxReading:
    """Read one tidied box text by lookup; employer says which box it was filed in, filer is (first, last name)."""
    if not text:
        return BoxReading()
    key = employer_rule_key(text)
    # One or two characters, no letter or an email address name nothing, unless a rename row says otherwise (HP).
    names_nothing = len(text) <= 2 or not re.search(r"[A-Z]", text) or "@" in text
    company = ""
    if key in work.company_names.companies or (
        employer and not names_nothing and key in work.company_names.employer_names
    ):
        company = reviewed_employer_name(text, work.company_names)
    occupations = work.occupations
    if text in occupations.readings or text in occupations.statuses or text in occupations.categories:
        # A text a company row names is a job only when its row gives the wording (PRESIDENT, ACME INC).
        job = occupations.readings.get(text, "" if company else text)
        category = occupations.categories.get(text, "")
        # The status the row states: its status, else a wording or a category that is one (SELF-EMPLOYED).
        status = occupations.statuses.get(text) or next((each for each in (job, category) if each in STATUS_WORDS), "")
        return BoxReading(company, job, status, category)
    slip = status_word(text)
    if slip:
        slip = occupations.statuses.get(slip, slip)
        return BoxReading(company, slip, slip, occupations.categories.get(slip, ""))
    if company or names_nothing:
        return BoxReading(company)
    if _names_the_filer(text, *filer):
        return BoxReading(status="SELF-EMPLOYED")
    if employer:
        return BoxReading(reviewed_employer_name(text, work.company_names))
    return BoxReading(job=text)


def _names_the_filer(text: str, first: str, last: str) -> bool:
    # The filer's own name, without a legal form: MICHAEL KOSS, not ROBERT C GILBERT PA.
    own = name_words_without_initials(first, last)
    return (
        bool(name_words_without_initials(first))
        and name_words_without_initials(text) == own
        and (not LEGAL_SUFFIX_RE.search(text))
    )


def _status_of(statuses: set[str]) -> str:
    """Return the first status of: RETIRED, a status of no work (as NOT EMPLOYED), SELF-EMPLOYED."""
    if "RETIRED" in statuses:
        return "RETIRED"
    if statuses - {"", "SELF-EMPLOYED"}:
        return "NOT EMPLOYED"
    return "SELF-EMPLOYED" if "SELF-EMPLOYED" in statuses else ""


def read_filing_work(employer: str, occupation: str, filer: tuple[str, str], work: WorkRules) -> tuple:
    """(company, occupation, category, status) of one filing from its two tidied boxes; filer is (first, last)."""
    in_employer = read_box(employer, True, work, filer)
    in_occupation = read_box(occupation, False, work, filer)
    status = _status_of({in_employer.status, in_occupation.status})
    company = in_employer.company or in_occupation.company
    shown = in_occupation
    if in_occupation.job in ("", *STATUS_WORDS) and in_employer.job not in ("", *STATUS_WORDS):
        shown = in_employer
    if shown.job:
        return company, shown.job, shown.category, status
    return company, "", work.occupations.categories.get(status, "NO OCCUPATION"), status


def read_work(df: pd.DataFrame, work: WorkRules, reviewed_categories: pd.Series) -> None:
    """Set the company, occupation, category and work status of every person from the boxes of their filing.

    contributor_employer holds the company the filing names, whatever its status, so that matching reads it as
    proof; _work_status holds the status; _employer_text keeps the employer box for a donor's reviewed company rows.
    reviewed_categories is the category a row of filing_corrections.csv gives a filing, by sub_id.
    """
    rows = df.index[df["entity_type"].eq("INDIVIDUAL")]
    employers = df.loc[rows, "contributor_employer"].map(lambda text: tidy_box_text(text, employer=True))
    occupations = df.loc[rows, "contributor_occupation"].map(lambda text: tidy_box_text(text, employer=False))
    first = filled_text(df.loc[rows, "contributor_first_name"])
    last = filled_text(df.loc[rows, "contributor_last_name"])
    keys = list(zip(employers, occupations, zip(first, last, strict=True), strict=True))
    read = {key: read_filing_work(*key, work) for key in set(keys)}
    columns = ["contributor_employer", "contributor_occupation", "occupation_category", "_work_status"]
    readings = pd.DataFrame([read[key] for key in keys], index=rows, columns=columns)
    reviewed = df.loc[rows, "sub_id"].astype(str).map(reviewed_categories).dropna()
    readings.loc[reviewed.index, "occupation_category"] = reviewed
    df["_work_status"] = ""
    df["_employer_text"] = ""
    df.loc[rows, columns] = readings
    for column in ("contributor_employer", "contributor_occupation"):
        df.loc[rows, column] = readings[column].replace("", np.nan)
    df.loc[rows, "_employer_text"] = employers


def _reviewed_previous_employers(reviewed_rows: tuple[dict, ...], donors: dict, work: WorkRules) -> dict:
    found, missing = {}, []
    for row in reviewed_rows:
        value = row["previous_employer"]
        donor = donors.get(row["sub_id"])
        if not donor:
            missing.append(row["sub_id"])
        else:
            # The text the donor filed elsewhere, read as an employer box is.
            found[donor] = "" if value.upper() == CLEAR else read_box(tidy_box_text(value, True), True, work).company
    if missing:
        logger.warning("WARNING: %s previous employer rules found no filing: %s", len(missing), ", ".join(missing[:5]))
    return found


def _company_named_earlier(df: pd.DataFrame, named: pd.Series) -> pd.Series:
    """Return, for each filing, the company named by the same donor's most recent earlier filing, or ''."""
    ordered = pd.DataFrame(
        {
            "donor_key": df["donor_key"],
            "date": df["contribution_receipt_date"],
            "sub_id": df["sub_id"].astype(str),
            "company": named.replace("", pd.NA),
        }
    ).sort_values(["date", "sub_id"])
    # The last company named up to and including each filing, then moved one filing down,
    # so that each filing sees only the filings before it.
    named_so_far = ordered.groupby("donor_key")["company"].ffill()
    named_before = named_so_far.groupby(ordered["donor_key"]).shift()
    return named_before.reindex(df.index).fillna("")


def previous_employers(
    df: pd.DataFrame, status: pd.Series, reviewed_rows: tuple[dict, ...], work: WorkRules
) -> pd.Series:
    """Return the previous employer on each retired filing of a person, as of that filing."""
    people = df["entity_type"].eq("INDIVIDUAL")
    retired = people & status.eq("retired")
    # The company each filing names that counts for later ones: a working or a retired filing's.
    own = stripped_text(df["contributor_employer"]).where(people & status.isin([*WORKING, "retired"]), "")
    earlier = _company_named_earlier(df[people], own[people]).reindex(df.index, fill_value="")
    donor_of_filing = dict(zip(df["sub_id"].astype(str), df["donor_key"], strict=True))
    reviewed = _reviewed_previous_employers(reviewed_rows, donor_of_filing, work)

    result = pd.Series("", index=df.index, dtype=object)
    result[retired] = own.where(own.ne(""), earlier)[retired]
    has_review = retired & df["donor_key"].isin(reviewed.keys())
    result[has_review] = df.loc[has_review, "donor_key"].map(reviewed)
    # A donor whose identity is not confirmed keeps only what their own filing names.
    held = retired & df["identity_status"].ne("confirmed")
    result[held] = own[held]
    return result


def resolve_employers(df: pd.DataFrame, reviewed_rows: tuple[dict, ...], work: WorkRules) -> pd.DataFrame:
    """Set each filing's employer status, the previous employer of each retired filing, and the current employer.

    reviewed_rows are the rows of filing_corrections.csv that give a previous employer.
    """
    status = employer_statuses(df)
    df["employer_status"] = status
    df["previous_employer"] = previous_employers(df, status, reviewed_rows, work)
    df["contributor_employer"] = df["contributor_employer"].where(status.isin(WORKING), np.nan)
    return df
