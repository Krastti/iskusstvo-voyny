"""Seeded basins, passes and deposits. Version 1 uses only integer random draws."""

from functools import lru_cache
from random import Random

from .grid import grid
from .terrain import Terrain

GENERATOR = 1


def flood(geo, home, blocked):
    start = next((p for p in geo.adj[home] if p not in blocked), None)
    if start is None:
        return set()
    reached = {start}
    visit = [start]
    for p in visit:
        for q in geo.adj[p]:
            if q not in blocked and q not in reached:
                reached.add(q)
                visit.append(q)
    return reached


def validate(board: Terrain):
    """Check traversable approaches to all bases and deposits, not just straight-line distance."""
    geo = grid(board.size)
    blocked = board.walls | set(board.homes) | {p for _, p, _ in board.nodes}
    if len(blocked) != len(board.walls) + len(board.homes) + len(board.nodes):
        return False
    approaches = [set(geo.adj[p]) - blocked for p in board.homes]
    if not all(approaches):
        return False
    reached = flood(geo, board.homes[0], blocked)
    if len(reached) + len(blocked) != geo.count:
        return False
    if any(not entry <= reached for entry in approaches):
        return False
    if any(not any(q in reached for q in geo.adj[p]) for _, p, _ in board.nodes):
        return False
    for kind in ("ore", "crystal"):
        distances = []
        for home in board.homes:
            candidates = [p for k, p, _ in board.nodes if k == kind and geo.dist(home, p) <= 12]
            paths = [geo.route(home, p, blocked, adjacent=True) for p in candidates]
            reachable = [len(path) for path in paths if path is not None]
            if not reachable or min(reachable) > 10:
                return False
            distances.append(min(reachable))
        if max(distances) - min(distances) > 1:
            return False
    return True


def candidate(seed, attempt, layout):
    four = layout != "duel"
    n = 256 if four else 128
    geo = grid(n)
    salt = {"duel": 0, "ffa": 1, "teams": 2}[layout]
    rng = Random((seed << 16) | (GENERATOR << 8) | (salt << 6) | attempt)
    mid = n // 2
    if four:
        hx, hy = rng.randint(69, 78), rng.randint(69, 78)
    else:
        hx, hy = rng.randint(15, 23), rng.randint(54, 72)
    height = mid if four else n

    def reflect(p):
        x, y = geo.point(p)
        yield p
        yield geo.mirror(p)
        if four:
            yield geo.cell(x, n - 1 - y)
            yield geo.cell(n - 1 - x, n - 1 - y)

    homes = tuple(reflect(geo.cell(hx, hy)))
    gates = (hy - rng.randint(7, 17), hy + rng.randint(7, 17))
    walls = set()
    # Broad, stepped outcrops; a winding central spine with two principal passes.
    for _ in range(98 if four else 49):
        x, y = rng.randrange(mid), rng.randrange(height)
        radius = rng.randint(2, 6)
        for p in geo.around(geo.cell(x, y), radius):
            if geo.dist(p, geo.cell(x, y)) < radius or rng.randrange(3):
                walls.add(p)
    for y in range(height):
        if min(abs(y - g) for g in gates) > 4 and abs(y - 14) > 3 and abs(y - n + 15) > 3:
            walls.update(geo.cell(mid - 1 - dx, y) for dx in range(rng.randint(1, 3)))
    # Reserve the opening, two roads and the first work sites before placing deposits.
    walls.difference_update(geo.around(homes[0], 13))
    for gate in gates:
        for x in range(hx, mid + 1):
            y = hy + (gate - hy) * (x - hx) // (mid - hx)
            walls.difference_update(geo.around(geo.cell(x, y), 3))
    if four:
        # A second pair of corridors links the northern and southern starts.
        for gate in (hx - rng.randint(7, 17), hx + rng.randint(7, 17)):
            for y in range(hy, mid + 1):
                x = hx + (gate - hx) * (y - hy) // (mid - hy)
                walls.difference_update(geo.around(geo.cell(x, y), 3))
    walls = {q for p in walls if p % n < mid and p // n < height for q in reflect(p)}
    nodes = []
    occupied = walls | set(homes)

    def cluster(x, y, near=False):
        for kind, dx, dy in (("ore", 0, 0), ("crystal", 1, 1)):
            amount = (430 if kind == "ore" else 285) if near else 850
            p = geo.cell(x + dx, y + dy)
            for site in reflect(p):
                nodes.append((kind, site, amount))
                occupied.add(site)

    cluster(hx + 5, hy - 3, True)
    cluster(hx + 5, hy + 3, True)
    for i in range(10):
        for _ in range(100):
            x = rng.randint(hx + 9, hx + 18) if i < 2 else rng.randint(3, mid - 5)
            y = hy + rng.randint(-6, 6) if i < 2 else rng.randint(3, height - 5)
            p = geo.cell(x, y)
            if geo.dist(homes[0], p) > 10 and occupied.isdisjoint(geo.around(p, 3)):
                cluster(x, y)
                break
    # Smooth any enclosed pockets left by overlapping ridges. A detached start
    # or deposit still invalidates the candidate below; no resources are removed.
    reached = flood(geo, homes[0], occupied)
    walls.update(p for p in range(geo.count) if p not in occupied and p not in reached)
    return Terrain(frozenset(walls), tuple(nodes), gates, homes, n, GENERATOR, attempt)


@lru_cache(maxsize=6)
def frontier(seed, layout="duel"):
    for attempt in range(32):
        board = candidate(seed, attempt, layout)
        if validate(board):
            return board
    raise ValueError("Не удалось построить связанную карту")
