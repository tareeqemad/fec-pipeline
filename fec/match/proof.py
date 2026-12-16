"""Donor profiles, what may join two of them into one person, and the pairs listed for a person to read.

A filed name is read as matching compares it, and two first names or surnames may be one (a nickname, a typo).
What may join two profiles is a shared street, ZIP5 or employer: the owner's rule of 2026-12-14, the same name,
however rare, never joins on its own. Since 2026-12-16 a ZIP5 is no proof when the two sides file two first-name
forms at two streets in it, and an employer is no proof when the two sides share no state. Matching (phases.py),
the identity proposals below and changes.py all read proof through this file, so it means one thing everywhere.

identity_proposals lists the donors that may be one person but share no proof (identity_proposals.csv). Four kinds
of rows, most money first:
    proposed_merge      the donors of the two filings of a merge_keys row nobody has read (review_status proposed),
                        with its evidence and source. The owner's reading turns it into a reviewed row, or deletes it.
    no_shared_proof     two donors of candidate names (one name, or a nickname or a typo of it) filed in one state,
                        with no shared street, ZIP5 or employer: matching did not join them. One name in two ZIPs of
                        one city is such a pair, since a profile is one name in one ZIP5. A reviewed merge_keys row
                        joins them; a separate row records that they were read apart.
    proof_not_joined    two donors of candidate names who share a street, ZIP5 or employer in the cleaned file and
                        were not joined: pairs of one proof that together would join what a separate row keeps
                        apart, or a donor's own company row (anchor_sub_id), applied once donors are known, that
                        makes two employer texts one (LSV, LSV ASSET MANAGEMENT). A reviewed merge_keys row joins
                        them.
    proof_refused       two donors of candidate names who share a fact that is not proof (evidence names it): an
                        employer filed in two states with no state in common, or one ZIP5 where the two sides file
                        two first-name forms at two streets. A reviewed merge_keys row joins them.
A pair is listed once: a proposed row takes the place of its pair in the other kinds. A pair a separate row keeps
apart is not listed: matching does not note it.
Each row shows both sides as filed: names, cities, ZIPs, streets, employers, first and last date, filings, money,
and the distance between their nearest two homes when the geocode cache places both.
"""

from dataclasses import dataclass, field

import pandas as pd
from rapidfuzz.distance import Levenshtein

from fec.clean.addresses import house_number, street_reading
from fec.clean.work import company_spelling_key
from fec.common import WORD_TOKEN_RE, address_keys, distance_km, stripped_text, upper_text, word_rows, words
from fec.geocode import accepted_coordinates
from fec.match.keys import IdentityRules, filed_places

GENERATION_SUFFIXES = words("generation_suffixes")
NAME_SUFFIXES = GENERATION_SUFFIXES | words("credential_suffixes")
# A first name -> the full names it is short for: JON is JOHN or JONATHAN, so a word may have several rows.
FULL_NAMES: dict[str, set] = {}
for _row in word_rows("nicknames"):
    FULL_NAMES.setdefault(_row["word"], set()).add(_row["means"])
# First names that look alike but name different people (DAN / DANA).
_BLOCKED_FIRST_PAIRS = {frozenset((row["word"], row["means"])) for row in word_rows("different_first_names")}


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
    """Every word of the filed name, initials included, whatever the order."""
    tokens = WORD_TOKEN_RE.findall(str(name or "").upper())
    return frozenset(token for token in tokens if token not in NAME_SUFFIXES)


def normalize_name(name: str) -> str:
    """Normalize to LAST|FIRST (drop middle, suffixes, apostrophes); read_name already took every period out."""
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


def first_names_may_match(norm_name_a: str, norm_name_b: str) -> bool:
    """Tell whether two different LAST|FIRST names of one surname have nickname, near or short first names.

    A short form is a first name of three letters or more that begins the other and is at most two letters
    shorter (CHRIS, CHRISTA); a shorter one is a nickname row (TIM, TIMOTHY). Both names are read alone: which
    other first names this file holds changes nothing (2026-12-16).
    """
    first_a = norm_name_a.split("|", 1)[1]
    first_b = norm_name_b.split("|", 1)[1]
    if not first_a or not first_b or frozenset((first_a, first_b)) in _BLOCKED_FIRST_PAIRS:
        return False
    if ({first_a} | FULL_NAMES.get(first_a, set())) & ({first_b} | FULL_NAMES.get(first_b, set())):
        return True
    distance = Levenshtein.distance(first_a, first_b)
    if distance <= 1 and len(first_a) >= 3 and len(first_b) >= 3:
        return True
    short, long = (first_a, first_b) if len(first_a) <= len(first_b) else (first_b, first_a)
    return len(short) >= 3 and long.startswith(short) and distance == 2


def is_surname_variant(last_a: str, last_b: str) -> bool:
    """Tell whether two different surnames of four letters or more are at most two edits apart (KHODAR, KHODARI)."""
    return min(len(last_a), len(last_b)) >= 4 and Levenshtein.distance(last_a, last_b) <= 2


_PROOF_FIELDS = ("streets", "zip5s", "employers", "typed_streets_bare", "states", "first_names", "zip5s_with_street")


@dataclass(frozen=True)
class Proof:
    """The facts of one donor, or one profile, that may prove two of them one person."""

    streets: frozenset
    zip5s: frozenset
    employers: frozenset
    # The streets filed with a type, read without it: 19539 TULSA ST is the street filed as 19539 TULSA.
    typed_streets_bare: frozenset = frozenset()
    states: frozenset = frozenset()
    first_names: frozenset = frozenset()
    zip5s_with_street: frozenset = frozenset()


@dataclass(frozen=True)
class Profile:
    """One name in one ZIP5: what its filings share, the evidence a pair of profiles is compared on."""

    name: str
    # Every (name, city, state, ZIP5) its filings name, as filed_places reads them: a ZIP can hold two city names.
    places: frozenset = frozenset()
    norm_name: str = ""
    middle: str = ""
    suffix: str = ""
    proof: Proof = field(default_factory=lambda: Proof(frozenset(), frozenset(), frozenset()))


def normalize_employer(employer: str) -> str:
    """Return the employer as donor matching compares it: without THE, a closing legal form and apostrophes."""
    return company_spelling_key(str(employer or "").replace("'", ""))


def _street_as_proof(street: str, *, with_type: bool = True) -> str:
    """Read a street as proof: its house number and street_reading; a number filed alone names no street.

    Two spellings of one street (6620 24TH ST N and 6620 N 24TH ST) are one street, as the address pass by donor
    reads them. A street with no house number is compared as filed.
    """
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
            # Only a street whose type was left out reads otherwise.
            "typed_streets_bare": streets.map(lambda street: "" if bare[street] == read[street] else bare[street]),
            "states": upper_text(filings["contributor_state"]),
            "first_names": names.map(lambda name: normalize_name(name).partition("|")[2]),
            "zip5s_with_street": zip5s.where(streets.map(read).ne(""), ""),
        },
        index=filings.index,
    )


def proof_of_filings(filings: pd.DataFrame) -> Proof:
    """Return the streets, ZIP5s and employers of some filings, written as matching compares them."""
    columns = _proof_columns(filings)
    return Proof(**{name: frozenset(set(columns[name]) - {""}) for name in _PROOF_FIELDS})


def share_street(proof_a: Proof, proof_b: Proof) -> bool:
    """Tell whether two sides share a street; a street filed without its type is the same street filed with it."""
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
    """Tell whether two sides share a street, a ZIP5 or an employer."""
    return proof_strength(proof_a, proof_b) is not None


def refused_proof(proof_a: Proof, proof_b: Proof) -> str:
    """Name the shared fact that is not proof."""
    if share_proof(proof_a, proof_b):
        return ""
    if proof_a.zip5s & proof_b.zip5s:
        return "one ZIP5, two first names at two streets"
    return "one employer, no state in common" if proof_a.employers & proof_b.employers else ""


def build_profiles(individuals: pd.DataFrame) -> tuple[dict[str, Profile], pd.Series]:
    """Build profiles by cleaned name, ZIP5 and generation suffix; return them and each filing's profile id.

    One name in one ZIP5 is one profile: the ZIP is the proof that joins its filings. A filing with no ZIP5 (abroad,
    or none filed) is its name at its city, state and street, and joins another profile only on proof. A profile's
    id is NAME|@ZIP5 or NAME|CITY|STATE|STREET, then |SUFFIX when it has one.
    """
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
    # A ZIP5 can hold filings under two city names (NEWTON, NEWTON CENTER): the profile keeps every one.
    places = filed_places(individuals).groupby(profile_ids).agg(frozenset)
    # The first filing of each profile gives its name; every filing has the same name, ZIP5 and suffix.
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
            proof=Proof(**{column: sets[column].get(filing.profile_id, frozenset()) for column in _PROOF_FIELDS}),
        )
    return profiles, profile_ids.astype(object)


# What each side shows, as filed: the column of the report -> the column of the cleaned file.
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


def identity_proposals(cleaned: pd.DataFrame, geocode_cache: dict, identity_rules: IdentityRules) -> pd.DataFrame:
    """Return the rows of identity_proposals.csv from the cleaned filings (with the columns matching notes)."""
    people = cleaned[cleaned["entity_type"].eq("INDIVIDUAL") & cleaned["identity_status"].eq("confirmed")].copy()
    people["_address_key"] = address_keys(people)
    points = {key: accepted_coordinates(key, geocode_cache.get(key)) for key in people["_address_key"].unique()}
    by_key = dict(tuple(people.groupby("donor_key")))
    key_of = dict(zip(people["sub_id"].astype(str), people["donor_key"], strict=True))
    rows, listed = [], set()
    for proposal in identity_rules.proposed_merges:
        key_a, key_b = key_of.get(proposal["sub_id_a"]), key_of.get(proposal["sub_id_b"])
        # Two filings already of one donor, or a filing held or gone, leave nothing to decide.
        if key_a and key_b and key_a != key_b:
            listed.add(tuple(sorted((key_a, key_b))))
            sides = (by_key[key_a], by_key[key_b])
            rows.append(_proposal_row("proposed_merge", *sides, points, proposal["evidence"], proposal["source"]))
    # A pair a reviewed row or another proven path already joined is no longer a question.
    unjoined = {tuple(sorted(keys)) for keys in _noted_pairs(people, "_unproven_with", key_of) if keys[0] != keys[1]}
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


def _noted_pairs(people: pd.DataFrame, column: str, side_of: dict) -> list[tuple]:
    """Return, as (side, side), the pairs matching noted in column, both of whose filings are listed in side_of."""
    noted = zip(people["sub_id"].astype(str), people[column].fillna(""), strict=True)
    pairs = [(sub_id, other) for sub_id, others in noted for other in others.split()]
    return [(side_of[a], side_of[b]) for a, b in pairs if side_of.get(a) and side_of.get(b)]


def _proposal_row(
    kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, points: dict, evidence: str = "", source: str = ""
) -> dict:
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
        row[f"anchor_sub_id_{side}"] = str(filings["sub_id"].astype(str).min())
    row["money"] = round(row["money_a"] + row["money_b"], 2)
    homes_a = [points[key] for key in set(side_a["_address_key"]) if points.get(key)]
    homes_b = [points[key] for key in set(side_b["_address_key"]) if points.get(key)]
    if homes_a and homes_b:
        row["distance_km"] = round(min(distance_km(home_a, home_b) for home_a in homes_a for home_b in homes_b), 1)
    return row


def _listed(texts: pd.Series) -> str:
    texts = texts.str.strip()
    return " | ".join(sorted(set(texts[texts.ne("")])))
