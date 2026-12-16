"""Say what each contributor is: a person, an organisation or a committee."""

import re

import numpy as np
import pandas as pd

from fec.cleaning.work.company_names import (
    CompanyNames,
    documented_employer_name,
    employer_rule_key,
    reviewed_employer_name,
)
from fec.common.places import US_STATES
from fec.common.text import filled_text
from fec.common.words import LEGAL_FORMS_NEVER_WORDS, LEGAL_SUFFIX_RE, word_map, words

# FEC entity codes; a candidate (CAN) giving is a person.
_FEC_ENTITY_TYPES = word_map("fec_entity_types")
CATEGORY_OF_TYPE = {"ORGANIZATION": "ORGANIZATION", "COMMITTEE/PAC": "POLITICAL COMMITTEE"}
_COMMITTEE_WORDS = words("committee_words")
# Words that mark an organisation when a proper name stands beside them (KAHAN TRUST).
_ORGANISATION_WORDS = words("organisation_words")
# A campaign before the comma or an office after it: TENNEY FOR CONGRESS, CLAUDIA REP.
_CAMPAIGN_RE = re.compile(r" FOR [^,]+,|,.* (?:" + "|".join(sorted(words("office_words_after_name"))) + r")\.?(?: |$)")
# Keep campaign phrases such as ROB FOR PA intact.
_FOR_STATE_RE = re.compile(r"\bFOR (?:" + "|".join(sorted(US_STATES)) + r")$")
# Individual names in FEC "LASTNAME, F..." form.
_INDIV_NAME_RE = re.compile(r"^[A-Z][\w\s.'\-()`;]*,\s*[A-Z]")


def is_committee_name(name: str) -> bool:
    """Tell whether a name holds a committee word, a word ending in PAC, or a campaign phrase."""
    name = name.upper()
    return bool(_CAMPAIGN_RE.search(name)) or any(
        word in _COMMITTEE_WORDS or word.endswith("PAC") for word in re.findall(r"[A-Z]+", name)
    )


def _find_company_evidence(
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
    words_of = keys.str.split()
    organisation_word = words_of.map(lambda each: bool(_ORGANISATION_WORDS & set(each)))
    head = names.str.split(",").str[0].map(employer_rule_key).str.split()
    trust_head = head.map(lambda each: len(each) >= 2 and each[-1] in _ORGANISATION_WORDS)
    certain = legal_form | keys.isin(company_names.companies) | filed_as_employer | (organisation_word & trust_head)
    return certain, certain | organisation_word


def _apply_fec_types(df: pd.DataFrame, names: pd.Series, kind: pd.Series) -> pd.Series:
    filed = df["fec_entity_type"].map(_FEC_ENTITY_TYPES).dropna()
    if not len(filed):
        return kind
    by_name = filed.groupby(names[filed.index]).agg(lambda kinds: kinds.mode().iat[0])
    return names.map(by_name).fillna(kind)


def classify_entities(df: pd.DataFrame, company_names: CompanyNames) -> None:
    """Set entity_type from the contributor name (committee phrase, company evidence); FEC's own type wins.

    A name written LAST, FIRST is a person unless the evidence is certain: a surname can be BANK.
    """
    names = filled_text(df["contributor_name"])
    flagged = df["is_individual"].astype(bool)
    certain, company = _find_company_evidence(df, names, flagged, company_names)
    committee = names.map(is_committee_name)
    # The filer's own word that this is a person holds when the name boxes are filled.
    name_boxes = df[["contributor_first_name", "contributor_last_name"]].fillna("")
    trusted = flagged & name_boxes.ne("").all(axis=1)
    written_as_person = names.str.match(_INDIV_NAME_RE)
    person = ~committee & np.where(written_as_person, trusted | ~certain, trusted & ~company)
    kind = np.select([person, ~committee & company], ["INDIVIDUAL", "ORGANIZATION"], "COMMITTEE/PAC")
    set_entity_types(df, _apply_fec_types(df, names, pd.Series(kind, index=df.index)))


def set_entity_types(df: pd.DataFrame, kind: pd.Series) -> None:
    """Write the entity type of these rows; a non-person takes the category of its type."""
    df.loc[kind.index, "entity_type"] = kind
    other = kind[kind.ne("INDIVIDUAL")]
    df.loc[other.index, "occupation_category"] = other.map(CATEGORY_OF_TYPE)


def normalize_business_names(df: pd.DataFrame, company_names: CompanyNames) -> None:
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
