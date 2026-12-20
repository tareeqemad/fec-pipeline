"""Donor profiles, and what proves two of them one person."""

from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from typing import NamedTuple

import pandas as pd

from fec import common
from fec.clean import addresses, work
from fec.match import keys

GENERATION_SUFFIXES = common.get_words("generation_suffixes")
NAME_SUFFIXES = GENERATION_SUFFIXES | common.get_words("credential_suffixes")
STREET, ZIP5, EMPLOYER = range(3)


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
def read_name_parts(name: str) -> FiledName:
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
    places = keys.build_name_places(individuals).groupby(profile_ids).agg(frozenset).to_dict()
    first = ~profile_ids.duplicated()
    profiles = {}
    rows = zip(profile_ids[first], individuals["sub_id"][first], name[first], suffix[first], strict=True)
    for profile_id, sub_id, filed_name, filed_suffix in rows:
        profiles[profile_id] = Profile(
            first_sub_id=sub_id,
            filed=read_name_parts(filed_name)._replace(suffix=filed_suffix),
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
            "employers": employers.map(work.get_employer_key),
            "typed_streets_bare": bare.where(bare.ne(proof_streets), ""),
            "states": common.fill_text(filings["contributor_state"]),
            "first_names": names.map(lambda name: read_name_parts(name).first),
            "zip5s_with_street": zip5s.where(proof_streets.ne(""), ""),
        },
        index=filings.index,
    )


def share_a_full_name(first_a: str, first_b: str) -> bool:
    """Say whether two first names share a full name."""
    full_names = read_full_names()
    return bool(({first_a} | full_names.get(first_a, set())) & ({first_b} | full_names.get(first_b, set())))


@cache
def read_full_names() -> dict[str, set]:
    """Return the full names and other spellings of each name."""
    full_names = {word: set(names) for word, names in read_short_forms().items()}
    for spelling, other in _read_spelling_pairs():
        full_names.setdefault(spelling, set()).add(other)
    return full_names


@cache
def read_short_forms() -> dict[str, set]:
    """Return the full names each short form stands for."""
    short_forms = defaultdict(set)
    for row in common.get_word_rows("nicknames"):
        short_forms[row["word"]].add(row["means"])
    for full_names in short_forms.values():
        for pair in _read_spelling_pairs():
            if full_names & set(pair):
                full_names.update(pair)
    return dict(short_forms)


def _read_spelling_pairs() -> list[tuple[str, str]]:
    """Return the first names that are two spellings of one."""
    return [(row["word"], row["means"]) for row in common.get_word_rows("first_name_spellings")]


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
    return Proof(**{name: frozenset(columns[name]) - {""} for name in columns})
