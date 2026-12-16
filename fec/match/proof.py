"""Donor profiles, what proves one person, and identity proposals."""

from dataclasses import dataclass, field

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
# Surnames: shortest compared, edits allowed between two spellings.
SHORTEST_SURNAME_COMPARED = 4
SURNAME_EDITS_ALLOWED = 2
_BLOCKED_FIRST_PAIRS = {frozenset((row["word"], row["means"])) for row in common.get_word_rows("different_first_names")}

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
    name_key: str = ""
    middle: str = ""
    suffix: str = ""
    proof: Proof = field(default_factory=lambda: Proof(frozenset(), frozenset(), frozenset()))


def extract_generational_suffix(name: str) -> str:
    """Return a JR/SR/roman suffix from either side of the comma."""
    last, _, first = str(name or "").strip().upper().partition(",")
    found = set()
    for part in (last, first):
        tokens = common.WORD_TOKEN_RE.findall(part)
        if tokens and tokens[-1] in GENERATION_SUFFIXES:
            found.add(tokens[-1])
    return found.pop() if len(found) == 1 else ""


def build_profiles(individuals: pd.DataFrame) -> tuple[dict[str, Profile], pd.Series]:
    """Build profiles by name, ZIP5 and generation suffix."""
    proof = _build_proof_columns(individuals)
    name = common.fill_text(individuals["contributor_name"])
    suffix = individuals["_generational_suffix"]
    place = "@" + proof["zip5s"]
    no_zip = proof["zip5s"].eq("")
    place[no_zip] = (
        common.fill_text(individuals["contributor_city"])
        + "|"
        + common.fill_text(individuals["contributor_state"])
        + "|"
        + proof["streets"]
    )[no_zip]
    profile_ids = name + "|" + place + ("|" + suffix).where(suffix.ne(""), "")

    sets = {column: proof[column][proof[column].ne("")].groupby(profile_ids).agg(frozenset) for column in proof}
    places = keys.read_filed_places(individuals).groupby(profile_ids).agg(frozenset)
    first_filings = pd.DataFrame({"profile_id": profile_ids, "name": name, "suffix": suffix})[~profile_ids.duplicated()]
    profiles = {}
    for filing in first_filings.itertuples(index=False):
        profiles[filing.profile_id] = Profile(
            name=filing.name,
            places=places[filing.profile_id],
            name_key=build_name_key(filing.name),
            middle=extract_middle(filing.name),
            suffix=filing.suffix,
            proof=Proof(**{column: sets[column].get(filing.profile_id, frozenset()) for column in sets}),
        )
    return profiles, profile_ids


def _build_proof_columns(filings: pd.DataFrame) -> pd.DataFrame:
    """Return each filing's facts as proof compares them."""
    streets = common.fill_text(filings["contributor_street_1"])
    read = {street: _get_street_as_proof(street) for street in streets.unique()}
    bare = {street: _get_street_as_proof(street, with_type=False) for street in streets.unique()}
    zip5s = common.fill_text(filings["contributor_zip"]).str[:5]
    zip5s = zip5s.where(zip5s.str.len().eq(5), "")
    proof_streets = streets.map(read)
    employers = common.fill_text(filings["contributor_employer"])
    names = common.fill_text(filings["contributor_name"])
    return pd.DataFrame(
        {
            "streets": proof_streets,
            "zip5s": zip5s,
            "employers": employers.map(lambda employer: normalize_employer(employer) if employer else ""),
            "typed_streets_bare": streets.map(lambda street: "" if bare[street] == read[street] else bare[street]),
            "states": common.fill_text(filings["contributor_state"]),
            "first_names": names.map(lambda name: build_name_key(name).partition("|")[2]),
            "zip5s_with_street": zip5s.where(proof_streets.ne(""), ""),
        },
        index=filings.index,
    )


def _get_street_as_proof(street: str, *, with_type: bool = True) -> str:
    """Read a street as proof: house number and reading."""
    if street.isdigit():
        return ""
    return addresses.get_street_reading(street, with_type=with_type) if addresses.get_house_number(street) else street


def normalize_employer(employer: str) -> str:
    """Return the employer as matching compares it."""
    return work.make_company_spelling_key(employer.replace("'", ""))


def build_name_key(name: str) -> str:
    """Return a name as LAST|FIRST."""
    name = name.strip().upper()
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
    name = name.strip().upper()
    if "," not in name:
        return ""
    parts = name.split(",", 1)[1].split()
    parts = [part for part in parts if part not in NAME_SUFFIXES and not part.startswith("(")]
    return parts[1] if len(parts) > 1 else ""


def may_first_names_match(name_key_a: str, name_key_b: str) -> bool:
    """Say whether two first names of one surname may match."""
    first_a = name_key_a.split("|", 1)[1]
    first_b = name_key_b.split("|", 1)[1]
    if not first_a or not first_b or frozenset((first_a, first_b)) in _BLOCKED_FIRST_PAIRS:
        return False
    if share_a_full_name(first_a, first_b):
        return True
    distance = Levenshtein.distance(first_a, first_b)
    if distance <= 1 and min(len(first_a), len(first_b)) >= SHORTEST_FIRST_NAME_COMPARED:
        return True
    short, long = (first_a, first_b) if len(first_a) <= len(first_b) else (first_b, first_a)
    return len(short) >= SHORTEST_FIRST_NAME_COMPARED and long.startswith(short) and distance == SHORT_FORM_LETTERS_LESS


def share_a_full_name(first_a: str, first_b: str) -> bool:
    """Say whether two first names share a full name."""
    return bool(({first_a} | FULL_NAMES.get(first_a, set())) & ({first_b} | FULL_NAMES.get(first_b, set())))


def is_surname_variant(last_a: str, last_b: str) -> bool:
    """Say whether two surnames are at most two edits apart."""
    shorter = min(len(last_a), len(last_b))
    return shorter >= SHORTEST_SURNAME_COMPARED and Levenshtein.distance(last_a, last_b) <= SURNAME_EDITS_ALLOWED


def share_street(proof_a: Proof, proof_b: Proof) -> bool:
    """Say whether two sides share a street."""
    with_type_left_out = proof_a.streets & proof_b.typed_streets_bare or proof_b.streets & proof_a.typed_streets_bare
    return bool(proof_a.streets & proof_b.streets or with_type_left_out)


def get_filed_name_words(name: str) -> frozenset:
    """Return every word of a filed name, initials included."""
    tokens = common.WORD_TOKEN_RE.findall(name.upper())
    return frozenset(token for token in tokens if token not in NAME_SUFFIXES)


def list_identity_proposals(
    cleaned: pd.DataFrame, unproven: list[tuple[str, str]], geocode_cache: dict, proposed_merges: tuple[dict, ...]
) -> pd.DataFrame:
    """Return the rows of identity_proposals.csv."""
    people = cleaned[common.find_confirmed_people(cleaned)]
    people["_address_key"] = common.make_address_keys(people)
    points = {
        key: geocode.get_accepted_coordinates(key, geocode_cache.get(key)) for key in people["_address_key"].unique()
    }
    by_key = dict(tuple(people.groupby("donor_key")))
    key_of = dict(zip(people["sub_id"], people["donor_key"], strict=True))
    rows, listed = [], set()
    for proposal in proposed_merges:
        key_a, key_b = key_of.get(proposal["sub_id_a"]), key_of.get(proposal["sub_id_b"])
        if key_a and key_b and key_a != key_b:
            listed.add(tuple(sorted((key_a, key_b))))
            sides = (by_key[key_a], by_key[key_b])
            rows.append(_build_proposal_row("proposed_merge", *sides, points, proposal["evidence"], proposal["source"]))
    unjoined = {
        tuple(sorted((key_of[sub_id_a], key_of[sub_id_b])))
        for sub_id_a, sub_id_b in unproven
        if key_of.get(sub_id_a) and key_of.get(sub_id_b) and key_of[sub_id_a] != key_of[sub_id_b]
    }
    for key_a, key_b in sorted(unjoined - listed):
        side_a, side_b = by_key[key_a], by_key[key_b]
        proof_a, proof_b = collect_proof(side_a), collect_proof(side_b)
        refused = name_refused_proof(proof_a, proof_b)
        kind = "proof_refused" if refused else "no_shared_proof"
        if share_proof(proof_a, proof_b):
            kind = "proof_not_joined"
        rows.append(_build_proposal_row(kind, side_a, side_b, points, refused))
    report = pd.DataFrame(rows, columns=PROPOSAL_COLUMNS)
    return report.sort_values(["money", "donor_key_a", "donor_key_b"], ascending=[False, True, True])


def _build_proposal_row(
    kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, points: dict, evidence: str = "", source: str = ""
) -> dict:
    """Return one row of the identity proposals."""
    row = {"kind": kind, "evidence": evidence, "source": source}
    for side, filings in (("a", side_a), ("b", side_b)):
        row[f"donor_key_{side}"] = filings["donor_key"].iloc[0]
        for column, filed in _LISTED.items():
            texts = filings[filed].dropna()
            row[f"{column}_{side}"] = _join_listed(texts.str[:5] if column == "zips" else texts)
        days = pd.to_datetime(filings["contribution_receipt_date"], errors="coerce").dropna()
        row[f"dates_{side}"] = f"{days.min():%Y-%m-%d} to {days.max():%Y-%m-%d}" if len(days) else ""
        row[f"filings_{side}"] = len(filings)
        row[f"money_{side}"] = round(filings["contribution_receipt_amount"].sum(), 2)
        row[f"anchor_sub_id_{side}"] = filings["sub_id"].min()
    row["money"] = round(row["money_a"] + row["money_b"], 2)
    homes_a = [points[key] for key in set(side_a["_address_key"]) if points.get(key)]
    homes_b = [points[key] for key in set(side_b["_address_key"]) if points.get(key)]
    if homes_a and homes_b:
        row["distance_km"] = round(
            min(common.measure_distance_km(home_a, home_b) for home_a in homes_a for home_b in homes_b), 1
        )
    return row


def _join_listed(texts: pd.Series) -> str:
    """Return the distinct non-empty texts joined by bars."""
    texts = texts.str.strip()
    return " | ".join(sorted(set(texts[texts.ne("")])))


def collect_proof(filings: pd.DataFrame) -> Proof:
    """Return the streets, ZIP5s and employers of some filings."""
    columns = _build_proof_columns(filings)
    return Proof(**{name: frozenset(set(columns[name]) - {""}) for name in columns})


def name_refused_proof(proof_a: Proof, proof_b: Proof) -> str:
    """Name the shared fact that is not proof."""
    if share_proof(proof_a, proof_b):
        return ""
    if proof_a.zip5s & proof_b.zip5s:
        return "one ZIP5, two first names at two streets"
    return "one employer, no state in common" if proof_a.employers & proof_b.employers else ""


def share_proof(proof_a: Proof, proof_b: Proof) -> bool:
    """Say whether two sides share a street, ZIP5 or employer."""
    return rank_proof(proof_a, proof_b) is not None


def rank_proof(proof_a: Proof, proof_b: Proof) -> int | None:
    """Rank shared proof: 0 street, 1 ZIP5, 2 employer, None."""
    if share_street(proof_a, proof_b):
        return 0
    if share_zip5(proof_a, proof_b):
        return 1
    share_state = proof_a.states & proof_b.states
    return 2 if proof_a.employers & proof_b.employers and share_state else None


def share_zip5(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether a shared ZIP5 proves one person."""
    shared = proof_a.zip5s & proof_b.zip5s
    if not shared or proof_a.first_names & proof_b.first_names:
        return bool(shared)
    return bool(shared - (proof_a.zip5s_with_street & proof_b.zip5s_with_street))
