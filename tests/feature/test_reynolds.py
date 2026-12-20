"""Small exact checks independent of the disk templates."""

from __future__ import annotations

from fractions import Fraction as Q
from itertools import combinations, product

import pytest

from skfd.proof import _reynolds as avg
from skfd.proof._orbit_mining import mirrors
from skfd.proof.cost import CostIndex

ID = ((1, 2),)
SWAP = ID + ((2, 1),)
ZERO = Q(0), Q(0)


def test_signed_projection_and_pairing() -> None:
    x = Q(1, 3), Q(7, 5)
    y = Q(1, 7), Q(-5, 2)
    for group in (ID, SWAP, avg.plane(), ID + ((-2, -1),)):
        fixed = avg.mean(group, x)
        assert avg.mean(group, fixed) == fixed
        assert avg.dot(fixed, y) == avg.dot(x, avg.mean(group, y))
        for g in group:
            assert avg.act(g, fixed) == fixed
            assert avg.dot(avg.act(g, x), avg.act(g, y)) == avg.dot(x, y)
    assert avg.basis(avg.plane(), 2) == ()
    assert avg.basis(ID + ((-2, -1),), 2) == ((Q(1), Q(-1)),)


def test_guard_the_hull_and_the_target() -> None:
    a = (Q(1), Q(0))
    for group, msg in (
        ((), "identity"),
        (ID + ID, "identity"),
        (ID + ((1, 1),), "permutation"),
        (ID + ((2, -1),), "closed"),
    ):
        with pytest.raises(ValueError, match=msg):
            avg.basis(group, 2)
    with pytest.raises(ValueError, match="nonfixed"):
        avg.separate(SWAP, ((ZERO,),), a)
    with pytest.raises(ValueError, match="noninvariant"):
        avg.separate(SWAP, ((a,),), ZERO)
    with pytest.raises(ValueError, match="nonempty"):
        avg.separate(ID, ((),), ZERO)
    # Two individually feasible choices with no fixed point. Their convex hull
    # has one, so failure to separate gives no original witness.
    dual = avg.separate(ID + ((-1, -2),), ((a, (-a[0], a[1])),), ZERO)
    assert dual["fixed_dimension"] == 0 and dual["separator"] is None


def test_no_bounded_normal_enumeration() -> None:
    points = ((Q(2), Q(-1)), (Q(-3), Q(1)))
    result = avg.separate(ID, (points,), ZERO)
    assert result["separator"] == dict(normal=[2, 5], upper=["-1"], target="0", gap="1")


def test_all_small_plane_clouds_against_integer_oracle() -> None:
    # The eight rays have successive primitive normals with components <= 2
    # between their boundary lines. Search these directly without averaging.
    points = tuple(product(map(Q, range(-1, 2)), repeat=2))
    normals = tuple(product(range(-2, 3), repeat=2))
    sizes = set()
    for n in range(1, 9):
        for subset in combinations(points, n):
            group = tuple(
                g for g in avg.plane() if all(avg.act(g, x) in subset for x in subset)
            )
            sizes.add(len(group))
            exists = any(all(a * x + b * y < 0 for x, y in subset) for a, b in normals)
            result = avg.separate(group, (subset,), ZERO)
            assert (result["separator"] is not None) == exists
    assert sizes == {1, 2, 4, 8}


def test_mirror_requires_the_same_proof_context() -> None:
    ix = CostIndex.read(
        b"$c class 1st 2nd |- $. test $a |- 1st $. l $a class 1st $. r $a class 2nd $."
    )
    nodes = (
        ("l", ()),
        ("r", ()),
        ("z", ()),
        ("app", (0, 2)),
        ("app", (1, 2)),
        ("app", (2, 1)),
    )
    assert mirrors(nodes, ix.entries) == {0: 1, 1: 0, 3: 4, 4: 3}
    assert not mirrors(nodes[:1], ix.entries)


def test_distance_needs_a_feasible_foot() -> None:
    a, b = (Q(3), Q(-2)), (Q(-2), Q(3))
    target = (Q(2), Q(2))
    frontier = avg.separate(SWAP, ((a,), (b,)), target)
    assert avg.sharp_margin(frontier) == dict(
        closest=["1/2", "1/2"], normal_squared="2", distance_squared="9/2"
    )
    assert avg.sharp_margin({"diagonal": frontier}) == avg.sharp_margin(frontier)
    assert avg.sharp_margin(avg.separate(ID, ((a,),), target)) is None
    assert avg.sharp_margin(avg.separate(ID, ((target,),), target)) is None
    with pytest.raises(ValueError, match="support plane"):
        avg.sharp_margin(
            dict(frontier, projected_vertices=[["1/2", "1/2"], ["2", "2"]])
        )
