"""Say what each contributor is: a person, an organisation or a committee."""

import re

import numpy as np
import pandas as pd

from fec.cleaning.work.company_evidence import (
    COMPANY_LEVELS,
    ORGANISATION_WORDS,
    Filings,
    WorkRules,
    has_legal_form_token,
)
from fec.cleaning.work.company_names import (
    CompanyNames,
    documented_employer_name,
    employer_rule_key,
    reviewed_employer_name,
)
from fec.common.text import filled_text
from fec.vocabulary.geography import US_STATES
from fec.vocabulary.legal_forms import LEGAL_SUFFIX_RE
from fec.vocabulary.tables import CONFIG_DIR, read_map, words

# FEC entity codes; a candidate (CAN) giving is a person.
_FEC_ENTITY_TYPES = read_map(CONFIG_DIR / "fec_entity_types.csv")
CATEGORY_OF_TYPE = {"ORGANIZATION": "ORGANIZATION", "COMMITTEE/PAC": "POLITICAL COMMITTEE"}
_COMMITTEE_WORDS = words("committee_words")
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
    df: pd.DataFrame, names: pd.Series, flagged: pd.Series, work: WorkRules
) -> tuple[pd.Series, pd.Series]:
    filings = Filings(names[flagged], df.loc[flagged, "contributor_employer"].fillna(""))
    level = pd.Series([filings.level(name, 1, work) for name in names], index=names.index)
    legal_form = has_legal_form_token(names)
    # KAHAN TRUST, DAVID names a trust; TRUST, MARK names a person.
    head = names.str.split(",").str[0].str.upper()
    trust_head = head.str.split().map(lambda words: len(words) >= 2 and words[-1] in ORGANISATION_WORDS)
    certain = legal_form | level.isin(("legal_form", "reviewed", "frequent")) | (level.eq("named_org") & trust_head)
    company = legal_form | level.isin(COMPANY_LEVELS)
    return certain, company


def _apply_fec_types(df: pd.DataFrame, names: pd.Series, kind: pd.Series) -> pd.Series:
    filed = df["fec_entity_type"].map(_FEC_ENTITY_TYPES).dropna()
    if not len(filed):
        return kind
    by_name = filed.groupby(names[filed.index]).agg(lambda kinds: kinds.mode().iat[0])
    return names.map(by_name).fillna(kind)


def classify_entities(df: pd.DataFrame, work: WorkRules) -> None:
    """Set entity_type from the contributor name (committee phrase, company evidence); FEC's own type wins.

    A name written LAST, FIRST is a person unless the evidence is certain: a surname can be BANK.
    """
    names = filled_text(df["contributor_name"])
    flagged = df["is_individual"].astype(bool)
    certain, company = _find_company_evidence(df, names, flagged, work)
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
