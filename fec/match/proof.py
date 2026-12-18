"""Donor profiles, what proves one person, and identity proposals."""

from dataclasses import dataclass
from functools import cache
from itertools import product
from typing import NamedTuple

import pandas as pd
from rapidfuzz.distance import Levenshtein

from fec import common, geocode
from fec.clean import addresses, work
from fec.match import keys

GENERATION_SUFFIXES = common.get_words("generation_suffixes")
NAME_SUFFIXES = GENERATION_SUFFIXES | common.get_words("credential_suffixes")
_SPELLING_PAIRS = [(row["word"], row["means"]) for row in common.get_word_rows("first_name_spellings")]
SHORT_FORMS: dict[str, set] = {}
for _row in common.get_word_rows("nicknames"):
    SHORT_FORMS.setdefault(_row["word"], set()).add(_row["means"])
for _full_names in SHORT_FORMS.values():
    for _spelling, _other_spelling in _SPELLING_PAIRS:
        if _spelling in _full_names or _other_spelling in _full_names:
            _full_names |= {_spelling, _other_spelling}
FULL_NAMES: dict[str, set] = {word: set(full_names) for word, full_names in SHORT_FORMS.items()}
for _spelling, _other_spelling in _SPELLING_PAIRS:
    FULL_NAMES.setdefault(_spelling, set()).add(_other_spelling)
# First names: shortest compared, letters a short form drops.
SHORTEST_FIRST_NAME_COMPARED = 3
SHORT_FORM_LETTERS_LESS = 2
STREET, ZIP5, EMPLOYER = range(3)
# Proposal kinds, the one listed first.
_KINDS_LEFT_APART = ("proof_not_joined", "proof_refused", "no_shared_proof")
# Surnames: shortest compared, edits allowed between two spellings.
SHORTEST_SURNAME_COMPARED = 4
SURNAME_EDITS_ALLOWED = 2
_BLOCKED_FIRST_PAIRS = {frozenset((row["word"], row["means"])) for row in common.get_word_rows("different_first_names")}

_LISTED = {
    "name": "contributor_name",
    "cities": "contributor_city",
    "zips": "contributor_zip",
    "streets": "contributor_street_1",
    "employers": "_company",
}
_SIDE_COLUMNS = ["donor_key", *_LISTED, "dates", "filings", "money", "anchor_sub_id"]
PROPOSAL_COLUMNS = [
    "kind",
    "money",
    "distance_km",
    *(f"{column}_{side}" for column in _SIDE_COLUMNS for side in "ab"),
    "evidence",
    "source",
]


@dataclass(frozen=True)
class Proof:
    """The facts that may prove two donors one person."""

    streets: frozenset
    zip5s: frozenset
    employers: frozenset
    typed_streets_bare: frozenset
    states: frozenset
    first_names: frozenset
    zip5s_with_street: frozenset


class FiledName(NamedTuple):
    """A filed name read once, as matching compares it."""

    key: str
    last: str
    first: str
    middle: str
    suffix: str
    words: frozenset


@cache
def read_filed_name(name: str) -> FiledName:
    """Read a name's key, parts, generation suffix and words."""
    name = name.strip().upper()
    last, comma, given = name.partition(",")
    parts = (common.WORD_TOKEN_RE.findall(last), common.WORD_TOKEN_RE.findall(given))
    words = frozenset(parts[0] + parts[1]) - NAME_SUFFIXES
    suffixes = {tokens[-1] for tokens in parts if tokens} & GENERATION_SUFFIXES
    suffix = suffixes.pop() if len(suffixes) == 1 else ""
    if not comma:
        return FiledName(name, name, "", "", suffix, words)
    last = " ".join(word for word in last.split() if word not in NAME_SUFFIXES).replace("'", "").strip()
    given_words = [word for word in given.split() if word not in NAME_SUFFIXES]
    first = given_words[0] if given_words else ""
    middle_words = [word for word in given_words if not word.startswith("(")]
    middle = middle_words[1] if len(middle_words) > 1 else ""
    return FiledName(f"{last}|{first}", last, first, middle, suffix, words)


@dataclass(frozen=True)
class Profile:
    """One name in one ZIP5 and its proof."""

    first_sub_id: str
    filed: FiledName
    places: frozenset
    proof: Proof


def build_profiles(individuals: pd.DataFrame) -> tuple[dict[str, Profile], pd.Series]:
    """Build profiles by name, ZIP5 and generation suffix."""
    proof = _build_proof_columns(individuals, individuals["_company"])
    name = common.fill_text(individuals["contributor_name"])
    suffix = individuals["_generational_suffix"]
    place = "@" + proof["zip5s"]
    no_zip = proof["zip5s"].eq("")
    city = common.fill_text(individuals.loc[no_zip, "contributor_city"])
    place[no_zip] = city + "|" + proof.loc[no_zip, "states"] + "|" + proof.loc[no_zip, "streets"]
    profile_ids = name + "|" + place + ("|" + suffix).where(suffix.ne(""), "")

    facts = {
        column: values[values.ne("")].groupby(profile_ids).agg(frozenset).to_dict() for column, values in proof.items()
    }
    places = keys.read_filed_places(individuals).groupby(profile_ids).agg(frozenset).to_dict()
    first = ~profile_ids.duplicated()
    profiles = {}
    rows = zip(profile_ids[first], individuals["sub_id"][first], name[first], suffix[first], strict=True)
    for profile_id, sub_id, filed_name, filed_suffix in rows:
        profiles[profile_id] = Profile(
            first_sub_id=sub_id,
            filed=read_filed_name(filed_name)._replace(suffix=filed_suffix),
            places=places[profile_id],
            proof=Proof(**{column: values.get(profile_id, frozenset()) for column, values in facts.items()}),
        )
    return profiles, profile_ids


def _build_proof_columns(filings: pd.DataFrame, employers: pd.Series) -> pd.DataFrame:
    """Return each filing's facts as proof compares them."""
    streets = common.fill_text(filings["contributor_street_1"])
    distinct = streets.unique()
    proof_streets = streets.map({street: addresses.get_street_reading(street) for street in distinct})
    bare = streets.map({street: addresses.get_street_reading(street, with_type=False) for street in distinct})
    zip5s = common.fill_text(filings["contributor_zip"])
    employers = common.fill_text(employers)
    names = common.fill_text(filings["contributor_name"])
    return pd.DataFrame(
        {
            "streets": proof_streets,
            "zip5s": zip5s,
            "employers": employers.map(normalize_employer),
            "typed_streets_bare": bare.where(bare.ne(proof_streets), ""),
            "states": common.fill_text(filings["contributor_state"]),
            "first_names": names.map(lambda name: read_filed_name(name).first),
            "zip5s_with_street": zip5s.where(proof_streets.ne(""), ""),
        },
        index=filings.index,
    )


@cache
def normalize_employer(employer: str) -> str:
    """Return the employer as matching compares it."""
    return work.make_company_spelling_key(employer.replace("'", ""))


def may_first_names_match(first_a: str, first_b: str) -> bool:
    """Say whether two first names of one surname may match."""
    if not first_a or not first_b or frozenset((first_a, first_b)) in _BLOCKED_FIRST_PAIRS:
        return False
    if share_a_full_name(first_a, first_b):
        return True
    short, long = sorted((first_a, first_b), key=len)
    if len(short) < SHORTEST_FIRST_NAME_COMPARED:
        return False
    distance = Levenshtein.distance(short, long)
    return distance <= 1 or (long.startswith(short) and distance == SHORT_FORM_LETTERS_LESS)


def share_a_full_name(first_a: str, first_b: str) -> bool:
    """Say whether two first names share a full name."""
    return bool(({first_a} | FULL_NAMES.get(first_a, set())) & ({first_b} | FULL_NAMES.get(first_b, set())))


def is_surname_variant(last_a: str, last_b: str) -> bool:
    """Say whether two surnames are at most two edits apart."""
    shorter = min(len(last_a), len(last_b))
    return shorter >= SHORTEST_SURNAME_COMPARED and Levenshtein.distance(last_a, last_b) <= SURNAME_EDITS_ALLOWED


def share_surname_evidence(a: Proof, b: Proof) -> bool:
    """Require street or ZIP with employer for surname variants."""
    return share_street(a, b) or bool(a.zip5s & b.zip5s and a.employers & b.employers)


def rank_proof(proof_a: Proof, proof_b: Proof) -> int | None:
    """Rank shared proof: 0 street, 1 ZIP5, 2 employer, None."""
    if share_street(proof_a, proof_b):
        return STREET
    if share_zip5(proof_a, proof_b):
        return ZIP5
    share_state = proof_a.states & proof_b.states
    return EMPLOYER if proof_a.employers & proof_b.employers and share_state else None


def share_street(proof_a: Proof, proof_b: Proof) -> bool:
    """Say whether two sides share a street."""
    with_type_left_out = proof_a.streets & proof_b.typed_streets_bare or proof_b.streets & proof_a.typed_streets_bare
    return bool(proof_a.streets & proof_b.streets or with_type_left_out)


def share_zip5(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether a shared ZIP5 proves one person."""
    shared = proof_a.zip5s & proof_b.zip5s
    if proof_a.first_names & proof_b.first_names:
        return bool(shared)
    both_have_streets = proof_a.zip5s_with_street & proof_b.zip5s_with_street
    return bool(shared - both_have_streets)


def name_refused_proof(proof_a: Proof, proof_b: Proof) -> str:
    """Name the shared fact that is not proof."""
    if proof_a.zip5s & proof_b.zip5s:
        return "one ZIP5, two first names at two streets"
    return "one employer, no state in common" if proof_a.employers & proof_b.employers else ""


def share_proof(left: pd.DataFrame, right: pd.DataFrame) -> bool:
    """Say whether two sides share a street, ZIP5 or employer."""
    return rank_proof(collect_proof(left), collect_proof(right)) is not None


def collect_proof(cleaned: pd.DataFrame) -> Proof:
    """Return the proof of cleaned filings, previous employers included."""
    employers = common.fill_text(cleaned["contributor_employer"])
    columns = _build_proof_columns(cleaned, employers.where(employers.ne(""), cleaned["previous_employer"]))
    return Proof(**{name: frozenset(set(columns[name]) - {""}) for name in columns})


def list_identity_proposals(
    cleaned: pd.DataFrame,
    unproven: list[tuple[str, str, str, str]],
    geocode_cache: dict,
    proposed_merges: tuple[dict, ...],
) -> pd.DataFrame:
    """Return the rows of identity_proposals.csv."""
    people = cleaned[common.find_confirmed_people(cleaned)]
    people["_address_key"] = common.make_address_keys(people)
    points = {
        key: geocode.get_accepted_coordinates(key, geocode_cache.get(key)) for key in people["_address_key"].unique()
    }
    by_key = people.groupby("donor_key")
    key_of = common.map_donor_keys(people)
    rows, listed = [], set()
    for proposal in proposed_merges:
        key_a, key_b = key_of.get(proposal["sub_id_a"]), key_of.get(proposal["sub_id_b"])
        if key_a and key_b and key_a != key_b:
            listed.add(tuple(sorted((key_a, key_b))))
            sides = (by_key.get_group(key_a), by_key.get_group(key_b))
            rows.append(_build_proposal_row("proposed_merge", *sides, points, proposal["evidence"], proposal["source"]))
    unjoined = {}
    for sub_id_a, sub_id_b, kind, evidence in sorted(unproven, key=lambda pair: _KINDS_LEFT_APART.index(pair[2])):
        key_a, key_b = key_of.get(sub_id_a), key_of.get(sub_id_b)
        if key_a and key_b and key_a != key_b:
            unjoined.setdefault(tuple(sorted((key_a, key_b))), (kind, evidence))
    for (key_a, key_b), (kind, evidence) in sorted(unjoined.items()):
        if (key_a, key_b) not in listed:
            rows.append(_build_proposal_row(kind, by_key.get_group(key_a), by_key.get_group(key_b), points, evidence))
    report = pd.DataFrame(rows, columns=PROPOSAL_COLUMNS)
    return report.sort_values(["money", "donor_key_a", "donor_key_b"], ascending=[False, True, True])


def _build_proposal_row(
    kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, points: dict, evidence: str = "", source: str = ""
) -> dict:
    """Return one row of the identity proposals."""
    row = {"kind": kind, "evidence": evidence, "source": source}
    homes = []
    for side, filings in (("a", side_a), ("b", side_b)):
        homes.append([points[key] for key in set(filings["_address_key"]) if points.get(key)])
        row[f"donor_key_{side}"] = filings["donor_key"].iloc[0]
        for column, filed in _LISTED.items():
            texts = filings[filed].dropna().str.strip()
            row[f"{column}_{side}"] = " | ".join(sorted(set(texts[texts.ne("")])))
        days = pd.to_datetime(filings["contribution_receipt_date"], errors="coerce").dropna()
        row[f"dates_{side}"] = f"{days.min():%Y-%m-%d} to {days.max():%Y-%m-%d}" if len(days) else ""
        row[f"filings_{side}"] = len(filings)
        row[f"money_{side}"] = round(filings["contribution_receipt_amount"].sum(), 2)
        row[f"anchor_sub_id_{side}"] = filings["sub_id"].min()
    row["money"] = round(row["money_a"] + row["money_b"], 2)
    if all(homes):
        row["distance_km"] = round(min(common.measure_distance_km(a, b) for a, b in product(*homes)), 1)
    return row
