"""Give every person one donor key, joining on proof."""

import re
from collections import Counter, defaultdict
from itertools import combinations

import pandas as pd

from fec import common
from fec.match import aliases, contacts, keys, policy, proof

logger = common.get_logger(__name__)
_TOKEN_SPLIT_RE = re.compile(r"[\s,]+")
# A shorter name word is an initial, not a word.
SHORTEST_NAME_WORD = 2
# Most words a compound surname adds to the shorter one.
MOST_EXTRA_SURNAME_WORDS = 2


def identify_donors(
    df: pd.DataFrame,
    identity_rules: keys.IdentityRules,
    earlier_keys: dict,
    raw: pd.DataFrame | None = None,
    approved_organizations: dict[str, str] | None = None,
) -> tuple[pd.DataFrame, list]:
    """Give each person one key; return the unproven pairs."""
    df = df.reset_index(drop=True)
    hold_group = keys.find_held_groups(df, identity_rules)
    held = hold_group.ne("")
    df["_joint_unallocated"] = hold_group.str.startswith("JOINT|")
    person = df["entity_type"].eq("INDIVIDUAL") & ~held
    _apply_confirmed_suffixes(df, identity_rules)
    match, unproven = match_donors(df[person], identity_rules, raw)
    person_keys, lost = keys.keep_earlier_keys(match["donor_key"], df.loc[person, "sub_id"], earlier_keys)
    if lost:
        logger.warning("%s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5]))
    organization = ~df["entity_type"].eq("INDIVIDUAL") & ~held
    organization_keys = keys.build_organization_keys(df.loc[organization])
    if approved_organizations:
        approved = df.loc[organization, "sub_id"].map(approved_organizations)
        organization_keys = approved.fillna(organization_keys)
    held_keys = hold_group[held].map(keys.build_hold_key)
    df["donor_key"] = pd.concat([person_keys, organization_keys, held_keys])
    df["_matched_key"] = person_keys
    df["identity_status"] = held.map({True: "held", False: "confirmed"})
    keys.validate_donors(df, identity_rules)
    return df, unproven


def _apply_confirmed_suffixes(df: pd.DataFrame, identity_rules: keys.IdentityRules) -> None:
    """Apply recipient evidence only to its specific filing."""
    confirmed = identity_rules.confirmed_suffixes
    for index in df.index[df["sub_id"].isin(confirmed)]:
        sub_id = df.at[index, "sub_id"]
        expected, suffix = confirmed[sub_id]
        if (
            suffix not in proof.GENERATION_SUFFIXES
            or df.at[index, "_generational_suffix"] not in ("", suffix)
            or df.at[index, "contributor_name"] != expected
            or df.at[index, "entity_type"] != "INDIVIDUAL"
        ):
            raise ValueError(f"Check the confirmed suffix for filing {sub_id}")
        df.at[index, "_generational_suffix"] = suffix


def match_donors(
    individuals: pd.DataFrame, identity_rules: keys.IdentityRules, raw: pd.DataFrame | None = None
) -> tuple[pd.DataFrame, list]:
    """Return each filing's key and the unproven pairs of filings."""
    profiles, profile_ids = proof.build_profiles(individuals)
    matcher = _Matcher(profiles, identity_rules)
    left_apart = matcher.join_on_proof(sorted(find_candidate_pairs(profiles)))
    profile_of_filing = dict(zip(individuals["sub_id"], profile_ids, strict=True))
    withheld = matcher.join_reviewed(profile_of_filing)

    matcher.join_confirmed_aliases(profile_of_filing, identity_rules.confirmed_aliases)
    active = [
        pair
        for pair in identity_rules.recipient_aliases
        if pair[0] in profile_of_filing and pair[1] in profile_of_filing
    ]
    if active:
        owners = {sid: matcher.groups.find(pid) for sid, pid in profile_of_filing.items()}
        aliases.validate(raw, owners, active)
        matcher.join_confirmed_aliases(profile_of_filing, active)
    if raw is not None:
        matcher.join_contacts(profile_of_filing, contacts.candidates(raw))
    key_of_profile = {profile_id: keys.build_group_key(matcher.groups.find(profile_id)) for profile_id in profiles}
    first_sub_id = individuals["sub_id"].groupby(profile_ids).min().to_dict()
    unproven = [(first_sub_id[id_a], first_sub_id[id_b], kind, evidence) for id_a, id_b, kind, evidence in left_apart]
    return pd.DataFrame({"donor_key": profile_ids.map(key_of_profile)}), withheld + unproven


def find_candidate_pairs(profiles: dict[str, proof.Profile]) -> set[tuple[str, str]]:
    """Return every pair of profiles the name phases find."""
    ids_of_name = defaultdict(list)
    for profile_id, profile in profiles.items():
        ids_of_name[profile.filed.key].append(profile_id)
    name_pairs = [(name, name, None) for name in ids_of_name]
    name_pairs += _find_variant_name_pairs(ids_of_name)
    name_pairs += _find_compound_surname_pairs(ids_of_name)
    pairs = set()
    for name_a, name_b, profiles_match in name_pairs:
        for id_a in ids_of_name[name_a]:
            for id_b in ids_of_name[name_b]:
                if id_a != id_b and (
                    profiles_match is None or profiles_match(profiles[id_a].proof, profiles[id_b].proof)
                ):
                    pairs.add(tuple(sorted((id_a, id_b))))
    return pairs | _find_name_format_pairs(profiles)


def _find_variant_name_pairs(ids_of_name: dict) -> list[tuple]:
    """Pair names whose first names or surnames may be one."""
    by_last, by_first = defaultdict(set), defaultdict(set)
    for name in ids_of_name:
        if "|" in name:
            last, first = name.split("|", 1)
            by_last[last].add(name)
            if first and last:
                by_first[first].add(name)
    pairs = []
    for same_last in by_last.values():
        pairs += [(a, b, None) for a, b in combinations(sorted(same_last), 2) if proof.may_first_names_match(a, b)]
    for same_first in by_first.values():
        for name_a, name_b in combinations(sorted(same_first), 2):
            if proof.is_surname_variant(name_a.split("|", 1)[0], name_b.split("|", 1)[0]):
                pairs.append((name_a, name_b, _share_street_or_zip_and_employer))
    return pairs


def _share_street_or_zip_and_employer(proof_a: proof.Proof, proof_b: proof.Proof) -> bool:
    """Say if they share a street, or ZIP and employer."""
    return proof.share_street(proof_a, proof_b) or bool(
        proof_a.zip5s & proof_b.zip5s and proof_a.employers & proof_b.employers
    )


def _find_compound_surname_pairs(ids_of_name: dict) -> list[tuple]:
    """Pair a compound surname with the shorter one it holds."""
    tokens_of, first_tokens_of, names_with_token = {}, {}, defaultdict(set)
    for name in ids_of_name:
        if "|" not in name:
            continue
        last, _, first = name.partition("|")
        tokens = _get_long_tokens(f"{last.replace('-', ' ')} {first}")
        if len(tokens) >= 2:
            tokens_of[name], first_tokens_of[name] = tokens, _get_long_tokens(first)
            for token in tokens:
                names_with_token[token].add(name)
    pairs = []
    for short_name, short_tokens in tokens_of.items():
        for long_name in set.intersection(*(names_with_token[token] for token in short_tokens)):
            extra = tokens_of[long_name] - short_tokens
            if (
                short_tokens < tokens_of[long_name]
                and len(extra) <= MOST_EXTRA_SURNAME_WORDS
                and not extra <= proof.GENERATION_SUFFIXES
                and first_tokens_of[short_name] & tokens_of[long_name]
            ):
                pairs.append((short_name, long_name, proof.share_street))
    return pairs


def _get_long_tokens(text: str) -> frozenset:
    """Return the words of two letters or more."""
    return frozenset(token for token in _TOKEN_SPLIT_RE.split(text) if len(token) >= SHORTEST_NAME_WORD)


def _find_name_format_pairs(profiles: dict[str, proof.Profile]) -> set[tuple[str, str]]:
    """Pair other formats of one name sharing a place."""
    buckets = defaultdict(set)
    for profile_id, profile in profiles.items():
        filed = profile.filed
        for words in (filed.words, _get_long_tokens(f"{filed.last} {filed.first}")):
            if len(words) >= 2:
                buckets[words].add(profile_id)
    pairs = set()
    for profile_ids in buckets.values():
        for id_a, id_b in combinations(sorted(profile_ids), 2):
            profile_a, profile_b = profiles[id_a], profiles[id_b]
            shared_place = (
                proof.share_street(profile_a.proof, profile_b.proof) or profile_a.proof.zip5s & profile_b.proof.zip5s
            )
            if profile_a.filed.key != profile_b.filed.key and shared_place:
                pairs.add((id_a, id_b))
    return pairs


def has_middle_name_conflict(profile_a: proof.Profile, profile_b: proof.Profile) -> bool:
    """Say whether two profiles file two different middle names."""
    middle_a, middle_b = profile_a.filed.middle, profile_b.filed.middle
    if profile_a.filed.words == profile_b.filed.words or not middle_a or not middle_b:
        return False
    if middle_a[0] == middle_b[0] and (len(middle_a) == 1 or len(middle_b) == 1):
        return False
    return middle_a != middle_b


class _Matcher:
    """The profiles, their groups and the reviewed separations."""

    def __init__(self, profiles: dict[str, proof.Profile], identity_rules: keys.IdentityRules) -> None:
        """Start with each profile a group of its own."""
        self.profiles = profiles
        self.rules = identity_rules
        self.groups = common.UnionFind()

    def _get_suffixes(self, root: str) -> set[str]:
        """Return the generation suffixes of a group."""
        return {self.profiles[profile_id].filed.suffix for profile_id in self.groups.members[root]} - {""}

    def _is_kept_apart(self, root_a: str, root_b: str) -> bool:
        """Say whether a separation names a profile of each group."""
        places_a = {place for profile_id in self.groups.members[root_a] for place in self.profiles[profile_id].places}
        places_b = {place for profile_id in self.groups.members[root_b] for place in self.profiles[profile_id].places}
        return keys.are_places_kept_apart(places_a, places_b, self.rules)

    def _review_conflict(self, roots: set[str]) -> str:
        """Check manual links against the entire proposed group."""
        generations = {frozenset(self._get_suffixes(root)) for root in roots}
        if len(set().union(*generations)) > 1:
            raise ValueError("JR/SR identity guard rejected reviewed links")
        if len(generations) > 1:
            return "generation suffix missing on one side"
        if self._middle_names_conflict(roots):
            return "conflicting middle names"
        if self._units_conflict(roots, reviewed=True):
            return "conflicting units"
        return ""

    def join_reviewed(self, filings: dict[str, str]) -> list:
        """Check entire manual components before joining any of them."""
        trial = common.UnionFind()
        active = [(a, b) for a, b in self.rules.merges if a in filings and b in filings]
        unmatched = len(self.rules.merges) - len(active)
        if unmatched:
            logger.warning("%s donor merge rules name a filing that is not matched", unmatched)
        for a, b in active:
            trial.join(self.groups.find(filings[a]), self.groups.find(filings[b]))
        conflicts = {root: self._review_conflict(members) for root, members in trial.members.items()}
        withheld = []
        for a, b in active:
            if reason := conflicts[trial.find(self.groups.find(filings[a]))]:
                withheld.append((a, b, "proof_refused", f"reviewed group contains {reason}"))
            else:
                self.groups.join(filings[a], filings[b])
        if withheld:
            logger.warning("Blocked reviewed links pending review: %s", withheld)
        return withheld

    def join_contacts(self, filings: dict[str, str], blocks: list[tuple[str, ...]]) -> None:
        """Only reconnect isolated filings without conflicting evidence."""
        protected = {sid for pair in self.rules.separate_filings for sid in pair}
        counts = Counter(self.groups.find(pid) for pid in filings.values())
        for block in blocks:
            if protected.intersection(block) or not all(i in filings for i in block):
                continue
            ids = [filings[i] for i in block]
            if any(counts[self.groups.find(pid)] != 1 or self.profiles[pid].proof.streets for pid in ids):
                continue
            names = {self.profiles[pid].filed for pid in ids}
            if len(names) != 1 or next(iter(names)).suffix:
                continue
            if all(self.may_join(a, b) for a, b in combinations(ids, 2)):
                for pid in ids[1:]:
                    self.groups.join(ids[0], pid)

    def join_confirmed_aliases(self, profile_of_filing: dict[str, str], pairs: list | tuple) -> None:
        """Restore reviewed nickname matches without bypassing family safeguards."""
        for sid_a, sid_b, name_a, name_b in pairs:
            if sid_a not in profile_of_filing or sid_b not in profile_of_filing:
                continue
            a, b = profile_of_filing[sid_a], profile_of_filing[sid_b]
            left, right = self.profiles[a], self.profiles[b]
            x, y = left.filed, right.filed
            if (
                x != proof.read_filed_name(name_a)
                or y != proof.read_filed_name(name_b)
                or x.last != y.last
                or not proof.share_a_full_name(x.first, y.first)
                or not proof.share_street(left.proof, right.proof)
                or not left.proof.zip5s & right.proof.zip5s
                or left.proof.units != right.proof.units
                or self._get_suffixes(self.groups.find(a)) != self._get_suffixes(self.groups.find(b))
                or not self._drop_conflicting_pairs([(a, b)])
            ):
                raise ValueError(f"Conflicting alias evidence for {sid_a} and {sid_b}")
            self.groups.join(a, b)

    def may_join(self, profile_id_a: str, profile_id_b: str) -> bool:
        """Say whether two profiles' groups may join."""
        root_a, root_b = self.groups.find(profile_id_a), self.groups.find(profile_id_b)
        suffixes_a, suffixes_b = self._get_suffixes(root_a), self._get_suffixes(root_b)
        if suffixes_a != suffixes_b:
            return False
        if self.profiles[profile_id_a].filed.first != self.profiles[profile_id_b].filed.first:
            return False
        return not self._is_kept_apart(root_a, root_b)

    def join_on_proof(self, candidates: list) -> list[tuple[str, str, str, str]]:
        """Join pairs on proof, strongest first; return those left apart."""
        by_strength, strength_of = [[], [], []], {}
        for id_a, id_b in candidates:
            profile_a, profile_b = self.profiles[id_a], self.profiles[id_b]
            if not has_middle_name_conflict(profile_a, profile_b):
                strength_of[id_a, id_b] = proof.rank_proof(profile_a.proof, profile_b.proof)
                if strength_of[id_a, id_b] is not None:
                    by_strength[strength_of[id_a, id_b]].append((id_a, id_b))
        find = self.groups.find
        for same_strength in by_strength:
            pairs = [pair for pair in same_strength if find(pair[0]) != find(pair[1]) and self.may_join(*pair)]
            pairs = [pair for pair in pairs if not self._units_conflict({find(pid) for pid in pair})]
            for id_a, id_b in self._drop_conflicting_pairs(pairs):
                self.groups.join(id_a, id_b)
        left_apart = []
        for (id_a, id_b), strength in strength_of.items():
            reason = None if find(id_a) == find(id_b) else self._describe_left_apart(id_a, id_b, strength)
            if reason:
                left_apart.append((id_a, id_b, *reason))
        return left_apart

    def _describe_left_apart(self, id_a: str, id_b: str, strength: int | None) -> tuple[str, str] | None:
        """Return why a pair left apart is read, or None."""
        profile_a, profile_b = self.profiles[id_a], self.profiles[id_b]
        if strength is not None:
            kind, evidence = "proof_not_joined", ""
        else:
            evidence = proof.name_refused_proof(profile_a.proof, profile_b.proof)
            kind = "proof_refused" if evidence else "no_shared_proof"
        one_state = {place[2] for place in profile_a.places} & {place[2] for place in profile_b.places} - {""}
        if self._is_kept_apart(self.groups.find(id_a), self.groups.find(id_b)):
            return None
        if profile_a.filed.suffix != profile_b.filed.suffix:
            if profile_a.filed.suffix and profile_b.filed.suffix:
                return None
            return "proof_refused", "generation suffix missing on one side"
        if strength is not None and profile_a.filed.first != profile_b.filed.first:
            return "proof_refused", "different first names require independent evidence"
        if strength is not None and self._units_conflict({self.groups.find(id_a), self.groups.find(id_b)}):
            return "proof_refused", "conflicting units at the same street address"
        if kind == "no_shared_proof" and not one_state:
            return None
        return kind, evidence

    def _middle_names_conflict(self, roots: set[str]) -> bool:
        """Check all profiles connected by a proposed batch."""
        members = [self.profiles[p] for root in roots for p in self.groups.members[root]]
        return any(has_middle_name_conflict(a, b) for a, b in combinations(members, 2))

    def _units_conflict(self, roots: set[str], *, reviewed: bool = False) -> bool:
        """Prevent missing units from bridging incompatible households."""
        members = (self.profiles[p] for root in roots for p in self.groups.members[root])
        return policy.conflicting_units(members, reviewed=reviewed)

    def _drop_conflicting_pairs(self, pairs: list) -> list:
        """Return the pairs whose joins break no guard together."""
        find = self.groups.find
        trial = common.UnionFind()
        for id_a, id_b in pairs:
            trial.join(find(id_a), find(id_b))
        refused = set()
        for trial_root, roots in trial.members.items():
            suffixes = set().union(*(self._get_suffixes(root) for root in roots))
            if (
                len(suffixes) > 1
                or self._middle_names_conflict(roots)
                or self._units_conflict(roots)
                or any(self._is_kept_apart(*two) for two in combinations(roots, 2))
            ):
                refused.add(trial_root)
        return [pair for pair in pairs if trial.find(find(pair[0])) not in refused]
