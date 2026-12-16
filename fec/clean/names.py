"""Read each contributor's name and entity type once."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from fec.clean.work import CompanyNames, documented_employer_name, employer_rule_key, reviewed_employer_name
from fec.common import (
    LEGAL_FORMS_NEVER_WORDS,
    LEGAL_SUFFIX_RE,
    US_STATES,
    filled_text,
    ordered_words,
    rows_of,
    upper_text,
    word_map,
    words,
)

# The category of a contributor that is not a person.
CATEGORY_OF_TYPE = {"ORGANIZATION": "ORGANIZATION", "COMMITTEE/PAC": "POLITICAL COMMITTEE"}
# FEC entity codes; a candidate (CAN) giving is a person.
_FEC_ENTITY_TYPES = word_map("fec_entity_types")
_COMMITTEE_WORDS = words("committee_words")
_ORGANIZATION_WORDS = words("organization_words")
_COMMITTEE_WORD_ENDINGS = tuple(ordered_words("committee_word_endings"))
_CAMPAIGN_RE = re.compile(r" FOR [^,]+,|,.* (?:" + "|".join(sorted(words("office_words_after_name"))) + r")\.?(?: |$)")
# Keep campaign phrases such as ROB FOR PA intact.
_FOR_STATE_RE = re.compile(r"\bFOR (?:" + "|".join(sorted(US_STATES)) + r")$")
# Individual names in FEC "LASTNAME, F..." form.
_PERSON_NAME_RE = re.compile(r"^[A-Z][\w\s.'\-()`;]*,\s*[A-Z]")
_COMMITTEE_TAIL_RE = re.compile(r",\s+[A-Z][A-Z.\s]{0,30}$")
_TITLES = words("name_titles")
_ENDINGS = words("name_endings")
_ENDINGS_AFTER_A_COMMA = words("endings_after_a_comma")
_TITLE_PERIOD_RE = re.compile(r"\b([A-Z]|" + "|".join(sorted(words("committee_title_periods"))) + r")\.")
_ONLY_A_TITLE = words("pure_title")
_NAME_COLUMNS = ("contributor_name", "contributor_first_name", "contributor_last_name")


@dataclass(frozen=True)
class NameRule:
    """A reviewed name of a filing and its type."""

    name: str
    entity_type: str


@dataclass(frozen=True)
class NameRules:
    """The name_fix and entity_type rows, by filing and by name."""

    by_sub_id: dict[str, NameRule] = field(default_factory=dict)
    by_name: dict[str, NameRule] = field(default_factory=dict)


def build_name_rules(rows: list[dict]) -> NameRules:
    """Read the name_fix and entity_type rows."""
    rules = NameRules()
    for row in rows_of(rows, "name_fix") + rows_of(rows, "entity_type"):
        if bool(row["sub_id"]) == bool(row["name_a"]):
            raise ValueError(f"{row['where']} names neither one filing (sub_id) nor one name (name_a)")
        found, key = (rules.by_sub_id, row["sub_id"]) if row["sub_id"] else (rules.by_name, row["name_a"])
        if key in found:
            raise ValueError(f"{row['where']} names {key} again: one name has one row")
        found[key] = NameRule(row["canonical_name"] or row["name_a"], row["entity_type"])
    return rules


def read_names(df: pd.DataFrame, name_rules: NameRules, company_names: CompanyNames) -> None:
    """Write each filing's name, name boxes and entity type."""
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

    by_name = df["contributor_name"].map(name_rules.by_name)
    reviewed = df["sub_id"].map(name_rules.by_sub_id).combine_first(by_name).dropna()
    corrected = reviewed.map(lambda rule: rule.name).astype(object)
    new_names = corrected[corrected.ne(df.loc[reviewed.index, "contributor_name"])]
    df.loc[new_names.index, "contributor_name"] = new_names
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
    """Tidy the filed names before they are read."""
    df["contributor_name"] = (
        df["contributor_name"]
        .astype(str)
        .str.replace("[`;]", "", regex=True)
        .str.replace(r"^\.+", "", regex=True)
        .str.replace(r",\s*\.+\s*", ", ", regex=True)
        .str.replace(r",{2,}", ",", regex=True)
        .str.replace(r"\s*-\s*$", "", regex=True)
        .str.replace(r"\b([A-Z])\.([A-Z]{2,})", r"\1 \2", regex=True)
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
    )


def is_committee_name(name: str) -> bool:
    """Say whether a name is a committee's."""
    name = name.upper()
    return bool(_CAMPAIGN_RE.search(name)) or any(
        word in _COMMITTEE_WORDS or word.endswith(_COMMITTEE_WORD_ENDINGS) for word in re.findall(r"[A-Z]+", name)
    )


def _company_evidence(
    df: pd.DataFrame, names: pd.Series, flagged: pd.Series, company_names: CompanyNames
) -> tuple[pd.Series, pd.Series]:
    """Return whether each name is certainly or maybe a company."""
    keys = names.map(employer_rule_key)
    legal_form = keys.map(lambda key: any(word in LEGAL_FORMS_NEVER_WORDS for word in key.split()))
    employers = set(df.loc[flagged, "contributor_employer"].dropna().map(employer_rule_key))
    filed_as_employer = keys.isin(employers) & keys.str.count("[A-Z]").ge(3)
    organization_word = keys.str.split().map(lambda each: bool(_ORGANIZATION_WORDS & set(each)))
    head = names.str.split(",").str[0].map(employer_rule_key).str.split()
    trust_head = head.map(lambda each: len(each) >= 2 and each[-1] in _ORGANIZATION_WORDS)
    certain = legal_form | keys.isin(company_names.companies) | filed_as_employer | (organization_word & trust_head)
    return certain, certain | organization_word


def _filed_types(df: pd.DataFrame, company_names: CompanyNames) -> pd.Series:
    """Return each filing's entity type from code and evidence."""
    names = filled_text(df["contributor_name"])
    flagged = df["is_individual"].astype(bool)
    certain, company = _company_evidence(df, names, flagged, company_names)
    committee = names.map(is_committee_name)
    name_boxes = df[["contributor_first_name", "contributor_last_name"]].fillna("")
    trusted = flagged & name_boxes.ne("").all(axis=1)
    written_as_person = names.str.match(_PERSON_NAME_RE)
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
    """Drop backticks and semicolons, and collapse spaces."""
    return re.sub(r"\s+", " ", re.sub(r"[`;]", "", text)).strip().replace("''", "'")


def _strip_periods(word: str) -> str:
    """Drop the periods of a word."""
    return word.replace(".", "")


def read_name(name: str, first: str, last: str) -> tuple[str, str, str]:
    """Return a person's name and two name boxes."""
    name, first, last = _tidy(name), _tidy(first).lstrip(". "), _tidy(last)
    first = re.sub(r"\b([A-Z])\.(?=[A-Z]{2})", r"\1. ", first)
    parts = [part.strip() for part in name.split(",")]
    last, first = _read_surname_and_given_name(parts, last, first)
    given = _drop_titles(first.split())
    first = " ".join(given)
    last = _drop_endings(last)
    if first == last and " " in first:
        first, _, last = first.partition(" ")
    if first and parts[0] == last:
        first = _add_filed_given_names(name, first, given)
    if first in _ONLY_A_TITLE:
        first = ""
    if not first and len(last.split()) == 2:
        first, last = last.split()
    if first and last:
        name = f"{last}, {first}"
    return _without_periods(name), _without_periods(first), _without_periods(last)


def _read_surname_and_given_name(parts: list[str], last: str, first: str) -> tuple[str, str]:
    """Split a filed name into surname and given name."""
    if len(parts) == 3 and _strip_periods(parts[1]).replace(" ", "") in _ENDINGS:
        return parts[0], parts[2].rstrip(".")
    if not last and len(parts) == 2:
        return parts[0], first
    return last, first


def _drop_titles(given: list[str]) -> list[str]:
    """Drop a title before the given name."""
    while len(given) > 1 and _strip_periods(given[0]) in _TITLES:
        given.pop(0)
    return given


def _drop_endings(last: str) -> str:
    """Drop a generation or credential ending from the surname."""
    family = last.replace(",", " ").split()
    while len(family) > 1 and (
        _strip_periods(family[-1]) in _ENDINGS or ("," in last and family[-1] in _ENDINGS_AFTER_A_COMMA)
    ):
        family.pop()
    return " ".join(family)


def _add_filed_given_names(name: str, first: str, given: list[str]) -> str:
    """Add given names filed in the first-name box."""
    filed_first = name.partition(",")[2].strip().split()
    extra = filed_first[len(given) :]
    if filed_first[: len(given)] != given or not extra:
        return first
    if all(re.fullmatch(r"[A-Z][A-Z'-]+", word) and word not in _ONLY_A_TITLE and word not in given for word in extra):
        return " ".join(filed_first)
    return first


def _without_periods(text: str) -> str:
    """Drop the periods of a name and their spaces."""
    return " ".join(text.replace("''", "'").replace(".", " ").split()).replace(" ,", ",")


def _committee_name(name: str) -> str:
    """Write a committee name without its ending words."""
    name = _COMMITTEE_TAIL_RE.sub("", name).strip().rstrip(",").strip()
    name = _TITLE_PERIOD_RE.sub(r"\1 ", name.replace("''", "'"))
    return re.sub(r"\s+", " ", name).strip()


def _business_names(df: pd.DataFrame, company_names: CompanyNames) -> None:
    """Give organizations and committees their reviewed names."""
    names = df.loc[df["entity_type"].ne("INDIVIDUAL"), "contributor_name"].fillna("")
    kinds = df.loc[names.index, "entity_type"]
    keys = names.map(employer_rule_key)
    organization = keys.isin(set(keys[kinds.eq("ORGANIZATION")]))
    cleaned = names.where(~organization, names.map(lambda name: reviewed_employer_name(name, company_names)))
    committee = kinds.eq("COMMITTEE/PAC") & ~organization & ~names.str.contains(_FOR_STATE_RE)
    cleaned = cleaned.where(~committee, names.str.replace(LEGAL_SUFFIX_RE, "", regex=True).str.strip())
    cleaned = names.map(lambda name: documented_employer_name(name, company_names)).fillna(cleaned)
    changed = cleaned.ne(names) & cleaned.ne("")
    df.loc[changed[changed].index, "contributor_name"] = cleaned[changed]
