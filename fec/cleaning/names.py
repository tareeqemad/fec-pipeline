"""A contributor's name and type, each read once (read_names).

In order:
    1. _tidy_filed_names     the filed name without backticks, semicolons, stray dots and double commas
    2. _filed_types          the type the name and the employer show; the FEC's own code wins over it
    3. read_name             a person's name from its three boxes; a committee's name loses its tail and periods
    4. the reviewed rows     a name_fix or entity_type row of identity_rules.csv, by filing or by the name as it
                             now reads: its name and its type win over the filed ones
    5. _business_names       an organisation's reviewed company name, a committee's name without a legal form
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from fec.cleaning.work.company_names import (
    CompanyNames,
    documented_employer_name,
    employer_rule_key,
    reviewed_employer_name,
)
from fec.common.places import US_STATES
from fec.common.text import filled_text, upper_text
from fec.common.words import LEGAL_FORMS_NEVER_WORDS, LEGAL_SUFFIX_RE, word_map, words

# The category of a contributor that is not a person.
CATEGORY_OF_TYPE = {"ORGANIZATION": "ORGANIZATION", "COMMITTEE/PAC": "POLITICAL COMMITTEE"}
# FEC entity codes; a candidate (CAN) giving is a person.
_FEC_ENTITY_TYPES = word_map("fec_entity_types")
_COMMITTEE_WORDS = words("committee_words")
# Words that mark an organisation when a proper name stands beside them (KAHAN TRUST).
_ORGANISATION_WORDS = words("organisation_words")
# A campaign before the comma or an office after it: TENNEY FOR CONGRESS, CLAUDIA REP.
_CAMPAIGN_RE = re.compile(r" FOR [^,]+,|,.* (?:" + "|".join(sorted(words("office_words_after_name"))) + r")\.?(?: |$)")
# Keep campaign phrases such as ROB FOR PA intact.
_FOR_STATE_RE = re.compile(r"\bFOR (?:" + "|".join(sorted(US_STATES)) + r")$")
# Individual names in FEC "LASTNAME, F..." form.
_INDIV_NAME_RE = re.compile(r"^[A-Z][\w\s.'\-()`;]*,\s*[A-Z]")
# The words after a comma that end a committee name: TEAM HAGERTY, BILL SEN.
_COMM_TAIL_RE = re.compile(r",\s+[A-Z][A-Z.\s]{0,30}$")
_TITLES = words("name_titles")
_ENDINGS = words("name_endings")
# IV and V end a surname only when its box has a comma: SMITH, IV.
_ENDINGS_AFTER_A_COMMA = words("endings_after_a_comma")
# An initial or a title before a period in a committee name: J. SMITH, DR. JONES.
_TITLE_PERIOD_RE = re.compile(r"\b([A-Z]|" + "|".join(sorted(words("committee_title_periods"))) + r")\.")
# A first-name box that holds only a title or a credential: MRS, MD.
_ONLY_A_TITLE = words("pure_title")
_NAME_COLUMNS = ("contributor_name", "contributor_first_name", "contributor_last_name")


@dataclass(frozen=True)
class NameRule:
    """A reviewed name of identity_rules.csv: the name a filing is given, and its type ('' when none).

    A reviewed type is ORGANIZATION or COMMITTEE/PAC: a name filed as a person's (BANK, FIRST CENTRAL) or a fund the
    committee words make a committee (MANZANITA ACTION FUND) can be an organisation.
    """

    name: str
    entity_type: str


def build_name_rules(rows: list[dict]) -> dict[str, dict[str, NameRule]]:
    """Read the name_fix and entity_type rows of identity_rules.csv: by filing (sub_id) and by the name as it reads.

    A row names one filing by sub_id or a name by name_a, not both; one name has one row. An entity_type row keeps
    the name.
    """
    rules = {"sub_id": {}, "exact_name": {}}
    for row in rows:
        if row["action"] not in ("name_fix", "entity_type"):
            continue
        if bool(row["sub_id"]) == bool(row["name_a"]):
            raise ValueError(f"A {row['action']} row names one filing (sub_id) or one name (name_a): {row}")
        kind, key = ("sub_id", row["sub_id"]) if row["sub_id"] else ("exact_name", row["name_a"])
        if key in rules[kind]:
            raise ValueError(f"Two name rows of identity_rules.csv name {key}")
        rules[kind][key] = NameRule(row["canonical_name"] or row["name_a"], row["entity_type"])
    return rules


def read_names(df: pd.DataFrame, name_rules: dict[str, dict[str, NameRule]], company_names: CompanyNames) -> None:
    """Write each filing's name, its two name boxes, its entity type and, for a non-person, its category.

    A reviewed type names an organisation or a committee: it has no employer or occupation.
    """
    _tidy_filed_names(df)
    filed_type = _filed_types(df, company_names)
    people = df.index[filed_type.eq("INDIVIDUAL")]
    boxes = [upper_text(df.loc[people, column]) for column in _NAME_COLUMNS]
    filed = list(zip(*boxes, strict=True))
    read = {key: read_name(*key) for key in set(filed)}
    for position, column in enumerate(_NAME_COLUMNS):
        df.loc[people, column] = pd.Series([read[key][position] or np.nan for key in filed], index=people, dtype=object)
    committees = filed_type.eq("COMMITTEE/PAC")
    df.loc[committees, "contributor_name"] = df.loc[committees, "contributor_name"].astype(str).map(_committee_name)

    by_name = df["contributor_name"].map(name_rules["exact_name"])
    reviewed = df["sub_id"].astype(str).map(name_rules["sub_id"]).combine_first(by_name).dropna()
    corrected = reviewed.map(lambda rule: rule.name).astype(object)
    new_names = corrected[corrected.ne(df.loc[reviewed.index, "contributor_name"])]
    df.loc[new_names.index, "contributor_name"] = new_names
    # A person's corrected LAST, FIRST also fills the two name boxes.
    people = new_names[filed_type[new_names.index].eq("INDIVIDUAL") & new_names.str.contains(",", regex=False)]
    parts = people.str.split(",", n=1)
    df.loc[people.index, "contributor_last_name"] = parts.str[0].str.strip()
    df.loc[people.index, "contributor_first_name"] = parts.str[1].str.strip()
    reviewed_type = reviewed.map(lambda rule: rule.entity_type)
    reviewed_type = reviewed_type[reviewed_type.ne("")]
    df.loc[reviewed_type.index, ["contributor_employer", "contributor_occupation"]] = np.nan

    df["entity_type"] = reviewed_type.reindex(df.index).fillna(filed_type)
    df["occupation_category"] = df["entity_type"].map(CATEGORY_OF_TYPE)
    _business_names(df, company_names)


def _tidy_filed_names(df: pd.DataFrame) -> None:
    # The first-name and surname boxes need no step of their own: read_name drops the same characters from them.
    df["contributor_name"] = (
        df["contributor_name"]
        .astype(str)
        .str.replace("[`;]", "", regex=True)
        .str.replace(r"^\.+", "", regex=True)
        # Remove dots after the comma, keeping dotted tails like "N.A.".
        .str.replace(r",\s*\.+\s*", ", ", regex=True)
        .str.replace(r",{2,}", ",", regex=True)
        # trailing dash ("LEVY, ALLAN -") would leak into first_name
        .str.replace(r"\s*-\s*$", "", regex=True)
        # Separate "W.DAVID" while keeping abbreviations like "N.A.".
        .str.replace(r"\b([A-Z])\.([A-Z]{2,})", r"\1 \2", regex=True)
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
    )


def is_committee_name(name: str) -> bool:
    """Tell whether a name holds a committee word, a word ending in PAC, or a campaign phrase."""
    name = name.upper()
    return bool(_CAMPAIGN_RE.search(name)) or any(
        word in _COMMITTEE_WORDS or word.endswith("PAC") for word in re.findall(r"[A-Z]+", name)
    )


def _company_evidence(
    df: pd.DataFrame, names: pd.Series, flagged: pd.Series, company_names: CompanyNames
) -> tuple[pd.Series, pd.Series]:
    """Return, for each name, whether it is certainly a company and whether it may be one.

    Certain: a legal form (LLC, never CO or PA, which a person's name can hold), a reviewed company name, a name a
    person files as their employer, or an organisation word after a proper name (KAHAN TRUST, DAVID). May be: an
    organisation word anywhere (TRUST, MARK names a person when the filer says so).
    """
    keys = names.map(employer_rule_key)
    legal_form = keys.map(lambda key: any(word in LEGAL_FORMS_NEVER_WORDS for word in key.split()))
    employers = set(df.loc[flagged, "contributor_employer"].dropna().map(employer_rule_key))
    filed_as_employer = keys.isin(employers) & keys.str.count("[A-Z]").ge(3)
    organisation_word = keys.str.split().map(lambda each: bool(_ORGANISATION_WORDS & set(each)))
    head = names.str.split(",").str[0].map(employer_rule_key).str.split()
    trust_head = head.map(lambda each: len(each) >= 2 and each[-1] in _ORGANISATION_WORDS)
    certain = legal_form | keys.isin(company_names.companies) | filed_as_employer | (organisation_word & trust_head)
    return certain, certain | organisation_word


def _filed_types(df: pd.DataFrame, company_names: CompanyNames) -> pd.Series:
    """Return each filing's type: the FEC's code given to its name, else the committee phrase and company evidence.

    The filer's flag says a person when the name boxes are filled; a name written LAST, FIRST is a person unless the
    company evidence is certain: a surname can be BANK.
    """
    names = filled_text(df["contributor_name"])
    flagged = df["is_individual"].astype(bool)
    certain, company = _company_evidence(df, names, flagged, company_names)
    committee = names.map(is_committee_name)
    name_boxes = df[["contributor_first_name", "contributor_last_name"]].fillna("")
    trusted = flagged & name_boxes.ne("").all(axis=1)
    written_as_person = names.str.match(_INDIV_NAME_RE)
    person = ~committee & np.where(written_as_person, trusted | ~certain, trusted & ~company)
    kind = pd.Series(
        np.select([person, ~committee & company], ["INDIVIDUAL", "ORGANIZATION"], "COMMITTEE/PAC"), index=df.index
    )
    coded = df["fec_entity_type"].map(_FEC_ENTITY_TYPES).dropna()
    if not len(coded):
        return kind
    by_name = coded.groupby(names[coded.index]).agg(lambda kinds: kinds.mode().iat[0])
    return names.map(by_name).fillna(kind)


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`;]", "", text)).strip().replace("''", "'")


def _strip_periods(word: str) -> str:
    return word.replace(".", "")


def read_name(name: str, first: str, last: str) -> tuple[str, str, str]:
    """(contributor_name, first, last) of a person, from the three filed boxes, the name written LAST, FIRST."""
    name, first, last = _tidy(name), _tidy(first).lstrip(". "), _tidy(last)
    first = re.sub(r"\b([A-Z])\.(?=[A-Z]{2})", r"\1. ", first)  # W.DAVID becomes W. DAVID
    parts = [part.strip() for part in name.split(",")]
    last, first = _read_surname_and_given_name(parts, last, first)
    given = _drop_titles(first.split())
    first = " ".join(given)
    last = _drop_endings(last)
    if first == last and " " in first:
        first, _, last = first.partition(" ")  # JOHN SMITH in both boxes
    # More given names in the filed name than in the first-name box: HARRIS, S. WOLF.
    if first and parts[0] == last:
        first = _add_filed_given_names(name, first, given)
    if first in _ONLY_A_TITLE:
        first = ""
    if not first and len(last.split()) == 2:
        first, last = last.split()
    if first and last:
        name = f"{last}, {first}"
    # One form for every person's name: no period, in the name and in its two boxes alike (PHILIP H. and
    # PHILIP H are one spelling). A period carries no information, and a later step must not put it back.
    return _without_periods(name), _without_periods(first), _without_periods(last)


def _read_surname_and_given_name(parts: list[str], last: str, first: str) -> tuple[str, str]:
    # LAST, MD, FIRST: a credential between the surname and the given name.
    if len(parts) == 3 and _strip_periods(parts[1]).replace(" ", "") in _ENDINGS:
        return parts[0], parts[2].rstrip(".")
    # An empty surname box: the surname is the part before the comma.
    if not last and len(parts) == 2:
        return parts[0], first
    return last, first


def _drop_titles(given: list[str]) -> list[str]:
    # A title before the given name: DR, MRS. One word always stays.
    while len(given) > 1 and _strip_periods(given[0]) in _TITLES:
        given.pop(0)
    return given


def _drop_endings(last: str) -> str:
    # A generation or a credential after the surname: JR, III, MD. One word always stays.
    # IV and V count only when the surname box has a comma: SMITH, IV.
    family = last.replace(",", " ").split()
    while len(family) > 1 and (
        _strip_periods(family[-1]) in _ENDINGS or ("," in last and family[-1] in _ENDINGS_AFTER_A_COMMA)
    ):
        family.pop()
    return " ".join(family)


def _add_filed_given_names(name: str, first: str, given: list[str]) -> str:
    filed_first = name.partition(",")[2].strip().split()
    extra = filed_first[len(given) :]
    if filed_first[: len(given)] != given or not extra:
        return first
    if all(re.fullmatch(r"[A-Z][A-Z'-]+", word) and word not in _ONLY_A_TITLE and word not in given for word in extra):
        return " ".join(filed_first)
    return first


def _without_periods(text: str) -> str:
    # The space a period leaves before the comma goes too, so that reading the result again changes nothing.
    return " ".join(text.replace("''", "'").replace(".", " ").split()).replace(" ,", ",")


def _committee_name(name: str) -> str:
    # TEAM HAGERTY, BILL SEN. is TEAM HAGERTY; J. SMITH is J SMITH.
    name = _COMM_TAIL_RE.sub("", name).strip().rstrip(",").strip()
    name = _TITLE_PERIOD_RE.sub(r"\1 ", name.replace("''", "'"))
    return re.sub(r"\s+", " ", name).strip()


def _business_names(df: pd.DataFrame, company_names: CompanyNames) -> None:
    """Give organisations their reviewed name and committees a name without a legal form."""
    names = df.loc[df["entity_type"].ne("INDIVIDUAL"), "contributor_name"].fillna("")
    kinds = df.loc[names.index, "entity_type"]
    keys = names.map(employer_rule_key)
    organisation = keys.isin(set(keys[kinds.eq("ORGANIZATION")]))
    cleaned = names.where(~organisation, names.map(lambda name: reviewed_employer_name(name, company_names)))
    committee = kinds.eq("COMMITTEE/PAC") & ~organisation & ~names.str.contains(_FOR_STATE_RE)
    cleaned = cleaned.where(~committee, names.str.replace(LEGAL_SUFFIX_RE, "", regex=True).str.strip())
    # A documented company alias can also fix committee names.
    cleaned = names.map(lambda name: documented_employer_name(name, company_names)).fillna(cleaned)
    changed = cleaned.ne(names) & cleaned.ne("")
    df.loc[changed[changed].index, "contributor_name"] = cleaned[changed]
