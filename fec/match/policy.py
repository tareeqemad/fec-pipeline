"""Guard proposed identity groups against incompatible household evidence."""

from collections.abc import Iterable
from itertools import combinations

from fec.match import proof


def _same_repeated_unit(left: proof.Profile, right: proof.Profile) -> bool:
    """Require corroboration before discounting a repeated unit."""
    a, b = left.proof, right.proof
    return bool(
        left.filed == right.filed
        and a.states & b.states
        and a.zip5s & b.zip5s
        and a.employers & b.employers
        and (a.repeated_units & b.units or b.repeated_units & a.units)
    )


def conflicting_units(members: Iterable[proof.Profile], *, reviewed: bool = False) -> bool:
    """Compare known units even across records missing apartment numbers."""
    located = (member for member in members if member.proof.units)
    return any(
        left.proof.units.isdisjoint(right.proof.units)
        and proof.share_street(left.proof, right.proof)
        and not (reviewed and _same_repeated_unit(left, right))
        for left, right in combinations(located, 2)
    )
