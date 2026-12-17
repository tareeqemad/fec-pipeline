"""Guard proposed identity groups against incompatible household evidence."""

from collections.abc import Iterable
from itertools import combinations

from fec.match import proof


def conflicting_units(members: Iterable[proof.Profile]) -> bool:
    """Compare known units even across records missing apartment numbers."""
    located = (member.proof for member in members if member.proof.units)
    return any(
        left.units.isdisjoint(right.units) and proof.share_street(left, right)
        for left, right in combinations(located, 2)
    )
