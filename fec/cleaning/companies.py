"""Reviewed company names, and the one office of each company."""

import logging
import re
from dataclasses import dataclass

import pandas as pd

from fec.cleaning import addresses
from fec.shared import filing_columns, rules, text_tools, word_lists

logger = logging.getLogger(__name__)

_LOOSE_AMPERSAND_RE = re.compile(r"(?<![A-Z0-9])&|&(?![A-Z0-9])")
_PLAIN_DOT_RE = re.compile(r"\.(?!(?:" + "|".join(word_lists.get_ordered_words("web_endings")) + r")\b)")
_ADDRESS_TRUST = word_lists.get_word_map("address_trust")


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


# Read employer_rules.csv; stop on contradicting rows.
def build_company_names(rows: list[dict]) -> CompanyNames:
    synonyms, donor_rows = _read_spelling_rows(rows)
    aliases = _build_aliases(synonyms)
    apart_for_everyone, apart_for_one_donor = _read_apart_rows(rows)
    _check_apart_rows(aliases, apart_for_everyone)
    renames = [row for row in rules.select_action_rows(rows, "rename") if not row["anchor_sub_id"]]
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
    for row in rules.select_action_rows(rows, "apart"):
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


# Return the reviewed spelling of an employer name.
def get_employer_spelling(name: str, company_names: CompanyNames) -> str:
    return find_reviewed_name(name, company_names) or _tidy_employer_name(name)


# Return the reviewed name of a company spelling.
def find_reviewed_name(name: str, company_names: CompanyNames) -> str | None:
    return company_names.aliases.get(get_employer_key(name))


# Say whether an apart row keeps two names apart.
def are_kept_apart(name: str, other: str, apart: frozenset) -> bool:
    return frozenset(map(get_employer_key, (name, other))) in apart


# Return each filing's company, the donor's own rows applied.
def apply_donor_rows(df: pd.DataFrame, company_names: CompanyNames) -> pd.Series:
    donor_rows = _find_donor_rows(df, company_names)
    text = df["_company"].where(df["_company"].ne(""), df["_employer_text"])
    has_row = df["donor_key"].isin({donor for donor, _ in donor_rows}) & filing_columns.find_confirmed_people(df)
    company = df["_company"].copy()
    for row in df.index[has_row & text.ne("")]:
        key = get_employer_key(text[row])
        name = _find_donor_row_name(key, df.at[row, "donor_key"], donor_rows, company_names.aliases)
        if name:
            company[row] = name
    return company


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
    return filing_columns.map_donor_keys(df[filing_columns.find_confirmed_people(df)])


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


# Return each named company's publishable primary office, standardized.
def clean_employer_offices(locations: pd.DataFrame, company_names: CompanyNames, employers: list[str]) -> pd.DataFrame:
    offices = _rename_offices(locations, company_names)
    offices = offices[offices["employer_name"].isin(employers)]
    _check_employer_offices(offices)
    publish = offices["address_trust"].map(_ADDRESS_TRUST).eq("publish")
    published = offices[offices["is_primary"].eq("True") & _has_office_place(offices) & publish]
    places = [
        addresses.standardize_office_address(
            row.employer_address, row.employer_city, row.employer_state, row.employer_zip
        )
        for row in published.itertuples()
    ]
    address = pd.DataFrame(places, columns=list(filing_columns.ADDRESS_TABLE_COLUMNS), index=published.index)
    coordinates = published[["employer_latitude", "employer_longitude"]].set_axis(
        list(filing_columns.POINT_COLUMNS), axis=1
    )
    return pd.concat([published[["employer_name"]], address, coordinates], axis=1)


# Put each office under its company's reviewed name.
def _rename_offices(locations: pd.DataFrame, company_names: CompanyNames) -> pd.DataFrame:
    reviewed = locations["employer_name"].map(lambda name: get_employer_spelling(name, company_names))
    offices = locations.assign(employer_name=reviewed, joined=reviewed.ne(locations["employer_name"]))
    offices = offices.sort_values("joined", kind="stable")
    address = ["employer_name", "employer_address", "employer_city", "employer_state", "employer_zip"]
    offices = offices[~(offices["joined"] & (~_has_office_place(offices) | offices.duplicated(address)))]
    primary = offices["is_primary"].eq("True")
    first_primary = offices[primary].drop_duplicates("employer_name").index
    offices.loc[primary & offices["joined"] & ~offices.index.isin(first_primary), "is_primary"] = "False"
    return offices.drop(columns="joined")


# Mark the offices with a street or a city.
def _has_office_place(offices: pd.DataFrame) -> pd.Series:
    street, city = text_tools.strip_text(offices["employer_address"]), text_tools.strip_text(offices["employer_city"])
    return street.ne("") | city.ne("")


# Stop on a company without exactly one primary office.
def _check_employer_offices(offices: pd.DataFrame) -> None:
    if not offices["is_primary"].isin(["True", "False"]).all():
        raise ValueError("employer_locations.csv has an is_primary that is not True or False")
    if not offices["is_primary"].eq("True").groupby(offices["employer_name"]).sum().eq(1).all():
        raise ValueError("employer_locations.csv: each employer the filings name needs exactly one primary office")
    has_address = offices["employer_address"].str.strip().ne("")
    if (has_address & ~offices["address_trust"].str.strip().isin(_ADDRESS_TRUST)).any():
        raise ValueError("employer_locations.csv has an address_trust that is not a word of address_trust")
