"""Frontier v6: seeded macro-geography, not mirrored player sectors."""

from dataclasses import replace
from math import pi, sin
from random import Random

from .balance import TREE_YIELDS
from .heartland import START_RADIUS


def style(seed, layout, n):
    # Retries change the details, not the promised class of map.
    rng = Random(f"relief:6:{layout}:{seed}")
    return rng.choice(("valley", "divide", "archipelago" if n in (196, 256) else "delta")), bool(rng.getrandbits(1))


def channels(geo, rng, profile):
    """Plan a continuous watershed through a broad valley, narrows or a delta.

    The trade crossing has two dry banks for the central deposits. The other
    lanes depend on the profile. Each interval has enough room for a new ford.
    """
    n = geo.size
    count = {"divide": 3, "valley": 3 if n == 80 else 5,
             "delta": 5 if n == 80 else 7, "archipelago": 5}[profile]
    extent = n // 2 if n < 256 else 86
    gap = (2 * extent) // count
    gates = [n//2 + i*gap + rng.randint(-gap//5, gap//5) for i in range(-(count//2), count//2+1)]
    gates[count//2] = n//2 + rng.randint(-2, 2)
    breadth = {"valley": 5, "divide": 1, "delta": 2, "archipelago": 3}[profile]
    amp = {"valley": n/12, "divide": n/15, "delta": n/8, "archipelago": n/14}[profile]
    phase = rng.random()*6
    bends = rng.randint(2, 4)
    channel, decks, clearance, crossings = set(), set(), set(), []
    x = n//2
    for y in range(n):
        bank = min(abs(y-g) for g in gates) <= 3
        d = abs(y-gates[count//2])
        if not bank:
            target = n//2 + round(amp*sin(y*bends*pi/n + phase))
            x += (x < target) - (x > target)
        x = max(n//2-max(0,d-12), min(n//2+max(0,d-12), x))
        width = min(breadth, 2 + max(0, d-12)) if d > 12 else 2
        strip = {geo.cell(i, y) for i in range(x-width, x+width+1)}
        channel.update(strip)
        if gates[0]-2 <= y <= gates[-1]+1:
            # Leave a bank trail connecting the landings even on a mountain
            # divide. The extra margin accounts for a bend or changing width.
            for side in (-1, 1):
                clearance.update(geo.cell(x+side*(width+d), y) for d in (1, 2, 3))
        if y in gates:
            crossings.append(geo.cell(x, y))
        if any(-2 <= y-g <= 1 for g in gates):
            decks.update(strip)
            clearance.update(geo.cell(i, y) for i in range(x-width-3, x+width+4))
    return channel, decks, crossings, clearance


def coastline(geo, rng, sea, islands, homes):
    """Cut coves between pairs and leave a string of skerries in each inlet."""
    for xsign in (-1, 1):
        for ysign in (-1, 1):
            # Approach along diagonals. The cut ends well before the mainland
            # route between partners, and does not change any starting tile.
            end = rng.randint(52, 61)
            shift = rng.randint(-4, 4)
            for i in range(end, 88):
                c = geo.cell(128 + xsign*i, 128 + ysign*(i+shift))
                sea.update(geo.around(c, min(12, 3+(i-end)//2)))
            x, y = 128 + xsign*(end+14), 128 + ysign*(end+14+shift)
            islands.update(geo.around(geo.cell(x, y), rng.randint(2, 4)))
    sea.difference_update(islands)
    for home in homes:
        sea.difference_update(geo.around(home, 16))


def bankside_woods(geo, center):
    """Both banks share a large second stand, clear of the post and exits."""
    x, y = geo.point(center)
    return [("wood", geo.cell(x+side*dx, y+dy), TREE_YIELDS)
            for side in (-1, 1) for dx in (10, 11) for dy in (-4, -3, -2, 2, 3, 4)]


def local_woods(geo, rng, home, nodes, occupied):
    """Two groves of four in the gap between mineral seams."""
    x, y = geo.point(home)
    directions = [(a, b) for a in (-1, 1) for b in (-1, 1)]
    rng.shuffle(directions)
    count = 0
    for a, b in directions:
        strip = [geo.cell(x+a*i, y+b*j) for i in (5, 6) for j in (5, 6)]
        if all(occupied.isdisjoint(geo.around(p)) for p in strip):
            nodes.extend(("wood", p, TREE_YIELDS) for p in strip)
            occupied.update(strip)
            count += 1
            if count == 2:
                break


def transpose(board):
    """Exchange axes once, including all saved features and climate cells."""
    n = board.size

    def turn(p):
        return p % n * n + p // n

    layers = {k: tuple(sorted(map(turn, getattr(board, k)))) for k in (
        "river", "lakes", "bridges", "passes", "sea", "islands", "forest",
    )}
    return replace(
        board, **layers, walls=frozenset(map(turn, board.walls)),
        homes=tuple(map(turn, board.homes)), post=turn(board.post),
        posts=tuple(map(turn, board.posts)),
        laboratory=turn(board.laboratory) if board.laboratory is not None else None,
        crossings=tuple(map(turn, board.crossings)), heart=tuple(map(turn, board.heart)),
        nodes=tuple((kind, turn(p), t) for kind, p, t in board.nodes),
        biomes="".join(board.biomes[i::n] for i in range(n)), transposed=True,
    )


def valid_regions(geo, board, blocked, resources):
    # A distant outlier cannot qualify as "central" merely by adding its ID.
    heart = set(board.heart)
    if board.crossings:
        center = board.crossings[len(board.crossings)//2]
    elif board.geography == "lakes" and board.post is not None:
        # Without a bridge, the opposite pair of woodlots straddles the
        # market. The public square is still five cells off its axis.
        stride = geo.size if board.transposed else 1
        center = next((board.post + d for d in (5*stride, -5*stride)
                       if board.post + d*2 in heart), None)
        if center is None:
            return False
    else:
        return False
    if not heart <= resources.keys() or any(geo.dist(center, p) > 16 for p in heart):
        return False
    forest = set(board.forest)
    if any(all(geo.dist(h, p) > START_RADIUS for h in board.homes)
           and not (resources[p] == "wood" and any(q in forest for q in geo.adj[p]))
           for p in resources.keys() - heart):
        return False
    # Every square of the initial construction disk is clear before spawning.
    for h in board.homes:
        if any(p != h and p in blocked for p in geo.around(h, 4) if geo.square_distance(h,p) <= 9):
            return False
    return True
