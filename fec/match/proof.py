"""Donor profiles, what proves one person, and identity proposals."""

from dataclasses import dataclass, field

import pandas as pd
from rapidfuzz.distance import Levenshtein

from fec.clean.addresses import house_number, street_reading
from fec.clean.work import company_spelling_key
from fec.common import (
    WORD_TOKEN_RE,
    address_keys,
    confirmed_people,
    distance_km,
    stripped_text,
    upper_text,
    word_rows,
    words,
)
from fec.geocode import accepted_coordinates
from fec.match.keys import IdentityRules, filed_places

GENERATION_SUFFIXES = words("generation_suffixes")
NAME_SUFFIXES = GENERATION_SUFFIXES | words("credential_suffixes")
_SPELLING_PAIRS = [(row["word"], row["means"]) for row in word_rows("first_name_spellings")]
SHORT_FORMS: dict[str, set] = {}
for _row in word_rows("nicknames"):
    SHORT_FORMS.setdefault(_row["word"], set()).add(_row["means"])
for _full_names in SHORT_FORMS.values():
    for _spelling, _other_spelling in _SPELLING_PAIRS:
        if _spelling in _full_names or _other_spelling in _full_names:
            _full_names |= {_spelling, _other_spelling}
FULL_NAMES: dict[str, set] = {word: set(full_names) for word, full_names in SHORT_FORMS.items()}
for _spelling, _other_spelling in _SPELLING_PAIRS:
    FULL_NAMES.setdefault(_spelling, set()).add(_other_spelling)
_BLOCKED_FIRST_PAIRS = {frozenset((row["word"], row["means"])) for row in word_rows("different_first_names")}

_LISTED = {
    "name": "contributor_name",
    "cities": "contributor_city",
    "zips": "contributor_zip",
    "streets": "contributor_street_1",
    "employers": "contributor_employer",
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


def extract_generational_suffix(name: str) -> str:
    """Return a JR/SR/roman suffix from either side of the comma."""
    last, _, first = str(name or "").strip().upper().partition(",")
    found = set()
    for part in (last, first):
        tokens = WORD_TOKEN_RE.findall(part)
        if tokens and tokens[-1] in GENERATION_SUFFIXES:
            found.add(tokens[-1])
    return found.pop() if len(found) == 1 else ""


def filed_name_words(name: str) -> frozenset:
    """Return every word of a filed name, initials included."""
    tokens = WORD_TOKEN_RE.findall(str(name or "").upper())
    return frozenset(token for token in tokens if token not in NAME_SUFFIXES)


def normalize_name(name: str) -> str:
    """Return a name as LAST|FIRST."""
    name = str(name or "").strip().upper()
    if "," not in name:
        return name
    last, first_raw = name.split(",", 1)
    last_words = [word for word in last.split() if word not in NAME_SUFFIXES]
    last = " ".join(last_words).replace("'", "").strip()
    first_parts = [part for part in first_raw.split() if part not in NAME_SUFFIXES]
    first = first_parts[0] if first_parts else ""
    return f"{last}|{first}"


def extract_middle(name: str) -> str:
    """Extract middle name/initial from full name."""
    name = str(name or "").strip().upper()
    if "," not in name:
        return ""
    parts = name.split(",", 1)[1].split()
    parts = [part for part in parts if part not in NAME_SUFFIXES and not part.startswith("(")]
    return parts[1] if len(parts) > 1 else ""


def first_names_share_a_name(first_a: str, first_b: str) -> bool:
    """Say whether two first names share a full name."""
    return bool(({first_a} | FULL_NAMES.get(first_a, set())) & ({first_b} | FULL_NAMES.get(first_b, set())))


def first_names_may_match(norm_name_a: str, norm_name_b: str) -> bool:
    """Say whether two first names of one surname may match."""
    first_a = norm_name_a.split("|", 1)[1]
    first_b = norm_name_b.split("|", 1)[1]
    if not first_a or not first_b or frozenset((first_a, first_b)) in _BLOCKED_FIRST_PAIRS:
        return False
    if first_names_share_a_name(first_a, first_b):
        return True
    distance = Levenshtein.distance(first_a, first_b)
    if distance <= 1 and len(first_a) >= 3 and len(first_b) >= 3:
        return True
    short, long = (first_a, first_b) if len(first_a) <= len(first_b) else (first_b, first_a)
    return len(short) >= 3 and long.startswith(short) and distance == 2


def is_surname_variant(last_a: str, last_b: str) -> bool:
    """Say whether two surnames are at most two edits apart."""
    return min(len(last_a), len(last_b)) >= 4 and Levenshtein.distance(last_a, last_b) <= 2


@dataclass(frozen=True)
class Proof:
    """The facts that may prove two donors one person."""

    streets: frozenset
    zip5s: frozenset
    employers: frozenset
    typed_streets_bare: frozenset = frozenset()
    states: frozenset = frozenset()
    first_names: frozenset = frozenset()
    zip5s_with_street: frozenset = frozenset()


@dataclass(frozen=True)
class Profile:
    """One name in one ZIP5 and its proof."""

    name: str
    places: frozenset = frozenset()
    norm_name: str = ""
    middle: str = ""
    suffix: str = ""
    proof: Proof = field(default_factory=lambda: Proof(frozenset(), frozenset(), frozenset()))


def normalize_employer(employer: str) -> str:
    """Return the employer as matching compares it."""
    return company_spelling_key(str(employer or "").replace("'", ""))


def _street_as_proof(street: str, *, with_type: bool = True) -> str:
    """Read a street as proof: house number and reading."""
    if street.isdigit():
        return ""
    return street_reading(street, with_type=with_type) if house_number(street) else street


def _proof_columns(filings: pd.DataFrame) -> pd.DataFrame:
    """Return each filing's facts as proof compares them."""
    streets = upper_text(filings["contributor_street_1"])
    read = {street: _street_as_proof(street) for street in streets.unique()}
    bare = {street: _street_as_proof(street, with_type=False) for street in streets.unique()}
    zip5s = upper_text(filings["contributor_zip"]).str[:5]
    zip5s = zip5s.where(zip5s.str.len().eq(5), "")
    employers = upper_text(filings["contributor_employer"])
    names = upper_text(filings["contributor_name"])
    return pd.DataFrame(
        {
            "streets": streets.map(read),
            "zip5s": zip5s,
            "employers": employers.map(lambda employer: normalize_employer(employer) if employer else ""),
            "typed_streets_bare": streets.map(lambda street: "" if bare[street] == read[street] else bare[street]),
            "states": upper_text(filings["contributor_state"]),
            "first_names": names.map(lambda name: normalize_name(name).partition("|")[2]),
            "zip5s_with_street": zip5s.where(streets.map(read).ne(""), ""),
        },
        index=filings.index,
    )


def proof_of_filings(filings: pd.DataFrame) -> Proof:
    """Return the streets, ZIP5s and employers of some filings."""
    columns = _proof_columns(filings)
    return Proof(**{name: frozenset(set(columns[name]) - {""}) for name in columns})


def share_street(proof_a: Proof, proof_b: Proof) -> bool:
    """Say whether two sides share a street."""
    with_type_left_out = proof_a.streets & proof_b.typed_streets_bare or proof_b.streets & proof_a.typed_streets_bare
    return bool(proof_a.streets & proof_b.streets or with_type_left_out)


def share_zip5(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether a shared ZIP5 proves one person."""
    shared = proof_a.zip5s & proof_b.zip5s
    if not shared or proof_a.first_names & proof_b.first_names:
        return bool(shared)
    return bool(shared - (proof_a.zip5s_with_street & proof_b.zip5s_with_street))


def proof_strength(proof_a: Proof, proof_b: Proof) -> int | None:
    """Rank shared proof: 0 street, 1 ZIP5, 2 employer, None."""
    if share_street(proof_a, proof_b):
        return 0
    if share_zip5(proof_a, proof_b):
        return 1
    share_state = proof_a.states & proof_b.states
    return 2 if proof_a.employers & proof_b.employers and share_state else None


def share_proof(proof_a: Proof, proof_b: Proof) -> bool:
    """Say whether two sides share a street, ZIP5 or employer."""
    return proof_strength(proof_a, proof_b) is not None


def refused_proof(proof_a: Proof, proof_b: Proof) -> str:
    """Name the shared fact that is not proof."""
    if share_proof(proof_a, proof_b):
        return ""
    if proof_a.zip5s & proof_b.zip5s:
        return "one ZIP5, two first names at two streets"
    return "one employer, no state in common" if proof_a.employers & proof_b.employers else ""


def build_profiles(individuals: pd.DataFrame) -> tuple[dict[str, Profile], pd.Series]:
    """Build profiles by name, ZIP5 and generation suffix."""
    proof = _proof_columns(individuals)
    name = stripped_text(individuals["contributor_name"])
    suffix = stripped_text(individuals["_generational_suffix"]).str.upper()
    place = "@" + proof["zip5s"]
    no_zip = proof["zip5s"].eq("")
    place[no_zip] = (
        stripped_text(individuals["contributor_city"])
        + "|"
        + stripped_text(individuals["contributor_state"])
        + "|"
        + proof["streets"]
    )[no_zip]
    profile_ids = name + "|" + place + ("|" + suffix).where(suffix.ne(""), "")

    sets = {column: proof[column][proof[column].ne("")].groupby(profile_ids).agg(frozenset) for column in proof}
    places = filed_places(individuals).groupby(profile_ids).agg(frozenset)
    first_filings = pd.DataFrame(
        {"profile_id": profile_ids, "filed_name": individuals["contributor_name"], "name": name, "suffix": suffix}
    )[~profile_ids.duplicated()]
    profiles = {}
    for filing in first_filings.itertuples(index=False):
        profiles[filing.profile_id] = Profile(
            name=filing.name,
            places=places[filing.profile_id],
            norm_name=normalize_name(filing.filed_name),
            middle=extract_middle(filing.filed_name),
            suffix=filing.suffix,
            proof=Proof(**{column: sets[column].get(filing.profile_id, frozenset()) for column in sets}),
        )
    return profiles, profile_ids.astype(object)


def identity_proposals(
    cleaned: pd.DataFrame, unproven: list[tuple[str, str]], geocode_cache: dict, identity_rules: IdentityRules
) -> pd.DataFrame:
    """Return the rows of identity_proposals.csv."""
    people = cleaned[confirmed_people(cleaned)].copy()
    people["_address_key"] = address_keys(people)
    points = {key: accepted_coordinates(key, geocode_cache.get(key)) for key in people["_address_key"].unique()}
    by_key = dict(tuple(people.groupby("donor_key")))
    key_of = dict(zip(people["sub_id"], people["donor_key"], strict=True))
    rows, listed = [], set()
    for proposal in identity_rules.proposed_merges:
        key_a, key_b = key_of.get(proposal["sub_id_a"]), key_of.get(proposal["sub_id_b"])
        if key_a and key_b and key_a != key_b:
            listed.add(tuple(sorted((key_a, key_b))))
            sides = (by_key[key_a], by_key[key_b])
            rows.append(_proposal_row("proposed_merge", *sides, points, proposal["evidence"], proposal["source"]))
    unjoined = {
        tuple(sorted((key_of[sub_id_a], key_of[sub_id_b])))
        for sub_id_a, sub_id_b in unproven
        if key_of.get(sub_id_a) and key_of.get(sub_id_b) and key_of[sub_id_a] != key_of[sub_id_b]
    }
    for key_a, key_b in sorted(unjoined - listed):
        side_a, side_b = by_key[key_a], by_key[key_b]
        proof_a, proof_b = proof_of_filings(side_a), proof_of_filings(side_b)
        refused = refused_proof(proof_a, proof_b)
        kind = "proof_refused" if refused else "no_shared_proof"
        if share_proof(proof_a, proof_b):
            kind = "proof_not_joined"
        rows.append(_proposal_row(kind, side_a, side_b, points, refused))
    report = pd.DataFrame(rows, columns=PROPOSAL_COLUMNS)
    return report.sort_values(["money", "donor_key_a", "donor_key_b"], ascending=[False, True, True])


def _proposal_row(
    kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, points: dict, evidence: str = "", source: str = ""
) -> dict:
    """Return one row of the identity proposals."""
    row = {"kind": kind, "evidence": evidence, "source": source}
    for side, filings in (("a", side_a), ("b", side_b)):
        row[f"donor_key_{side}"] = filings["donor_key"].iloc[0]
        for column, filed in _LISTED.items():
            texts = filings[filed].dropna().astype(str)
            row[f"{column}_{side}"] = _listed(texts.str[:5] if column == "zips" else texts)
        days = pd.to_datetime(filings["contribution_receipt_date"], errors="coerce").dropna()
        row[f"dates_{side}"] = f"{days.min():%Y-%m-%d} to {days.max():%Y-%m-%d}" if len(days) else ""
        row[f"filings_{side}"] = len(filings)
        row[f"money_{side}"] = round(filings["contribution_receipt_amount"].astype(float).sum(), 2)
        row[f"anchor_sub_id_{side}"] = filings["sub_id"].min()
    row["money"] = round(row["money_a"] + row["money_b"], 2)
    homes_a = [points[key] for key in set(side_a["_address_key"]) if points.get(key)]
    homes_b = [points[key] for key in set(side_b["_address_key"]) if points.get(key)]
    if homes_a and homes_b:
        row["distance_km"] = round(min(distance_km(home_a, home_b) for home_a in homes_a for home_b in homes_b), 1)
    return row


def _listed(texts: pd.Series) -> str:
    """Return the distinct non-empty texts joined by bars."""
    texts = texts.str.strip()
    return " | ".join(sorted(set(texts[texts.ne("")])))
