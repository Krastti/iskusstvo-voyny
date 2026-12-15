"""64×64 grid, reflected openings, deterministic A* and integer bit planes for vision."""

from dataclasses import dataclass
from functools import lru_cache
from heapq import heappop, heappush

from .balance import SIZE

COUNT = SIZE * SIZE
MAPS = ("valley", "islands", "ridge")


def cell(x: int, y: int) -> int:
    return x + SIZE * y


def point(pos: int) -> tuple[int, int]:
    return pos % SIZE, pos // SIZE


def mirror(pos: int) -> int:
    x, y = point(pos)
    return cell(SIZE - 1 - x, y)


def dist(a: int, b: int) -> int:
    return abs(a % SIZE - b % SIZE) + abs(a // SIZE - b // SIZE)


def square_distance(a: int, b: int) -> int:
    return (a % SIZE - b % SIZE) ** 2 + (a // SIZE - b // SIZE) ** 2


def around(pos: int, radius=1):
    x, y = point(pos)
    for i in range(-radius, radius + 1):
        for j in range(-radius, radius + 1):
            if 0 <= x + i < SIZE and 0 <= y + j < SIZE and abs(i) + abs(j) <= radius:
                yield cell(x + i, y + j)


ADJ = tuple(tuple(p for p in around(k) if p != k) for k in range(COUNT))
BITS = tuple(1 << k for k in range(COUNT))
HOME = (cell(6, 32), cell(57, 32))


@lru_cache(maxsize=16384)
def disk(pos: int, radius: int) -> int:
    x, y = point(pos)
    span = 0
    for j in range(-radius, radius + 1):
        if 0 <= j + y < SIZE:
            half = int((radius * radius - j * j) ** 0.5)
            lo, hi = max(0, x - half), min(SIZE - 1, x + half)
            span |= ((1 << (hi - lo + 1)) - 1) << cell(lo, y + j)
    return span


def route(start: int, end: int, blocked, adjacent=False, busy=None) -> list[int] | None:
    """Empty route = success, None = unreachable. Units cost extra, not a hard wall."""
    if not 0 <= end < COUNT or (not adjacent and end in blocked and end != start):
        return None
    if adjacent and all(p in blocked and p != start for p in ADJ[end]):
        return None
    todo = [(dist(start, end), 0, start)]
    links = {start: start}
    costs = {start: 0}
    while todo:
        _, neg, p = heappop(todo)
        cost = -neg
        if cost != costs[p]:
            continue
        if p == end or (adjacent and p in ADJ[end]):
            path = []
            while p != start:
                path.append(p)
                p = links[p]
            return path[::-1]
        for q in ADJ[p]:
            if q in blocked:
                continue
            n = cost + (5 if busy and q in busy else 1)
            if n < costs.get(q, 10**8):
                costs[q] = n
                links[q] = p
                heappush(todo, (n + dist(q, end), -n, q))
    return None


@dataclass(frozen=True)
class Terrain:
    walls: frozenset[int]
    nodes: tuple[tuple[str, int, int], ...]
    gates: tuple[int, int]


@lru_cache(maxsize=6)
def generate(name: str, seal=False) -> Terrain:
    if name not in MAPS:
        raise ValueError("Неизвестная карта")
    gates, holes, nodes = {
        "valley": (
            (20, 43),
            [(16, 10, 2, 7), (22, 27, 3, 11), (12, 47, 6, 2)],
            [(15, 23), (20, 45), (24, 20), (26, 42)],
        ),
        "islands": (
            (15, 48),
            [
                (16, 18, 3, 10),
                (16, 37, 3, 8),
                (24, 6, 3, 6),
                (23, 24, 3, 16),
                (20, 51, 4, 7),
                (5, 13, 6, 4),
            ],
            [(13, 17), (14, 45), (27, 16), (26, 47)],
        ),
        "ridge": (
            (25, 52),
            [(14, 12, 2, 16), (11, 40, 11, 2), (24, 29, 2, 19), (19, 17, 7, 2), (4, 50, 5, 3)],
            [(10, 22), (17, 36), (20, 24), (25, 53)],
        ),
    }[name]
    walls = set()
    for x, y, w, h in holes:
        walls.update(cell(i, j) for i in range(x, x + w) for j in range(y, y + h))
    for y in range(SIZE):
        if abs(y - gates[0]) > (1 if name == "ridge" else 3) and (seal or abs(y - gates[1]) > 3):
            walls.update((cell(30, y), cell(31, y)))
    walls |= {mirror(p) for p in walls}
    sources = []
    for idx, (x, y) in enumerate([(11, 29), (11, 35)] + nodes):
        for kind, p in (("ore", cell(x, y)), ("crystal", cell(x + 1, y + 1))):
            for site in (p, mirror(p)):
                amount = (430 if kind == "ore" else 285) if idx < 2 else 850
                sources.append((kind, site, amount))
    return Terrain(frozenset(walls), tuple(sources), gates)


def preserves_access(site: int, blocked) -> bool:
    """Removing a free tile must not split walkable ground into separate regions."""
    free = set(ADJ[site]) - blocked
    if not free:
        return False
    start = free.pop()
    seen = {start, site}
    visit = [start]
    for p in visit:
        for q in ADJ[p]:
            if q not in seen and q not in blocked:
                free.discard(q)
                if not free:
                    return True
                seen.add(q)
                visit.append(q)
    return not free
