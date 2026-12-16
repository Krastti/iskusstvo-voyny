"""The three historical maps and immutable, serializable match terrain."""

from dataclasses import dataclass
from functools import lru_cache

from .balance import SIZE
from .grid import grid

# Stable geometry and legacy helpers used by the original maps, A.1–A.6 and test fixtures.
classic = grid(SIZE)
COUNT, ADJ = classic.count, classic.adj
cell, point, mirror, dist, route = classic.cell, classic.point, classic.mirror, classic.dist, classic.route
HOME = (cell(6, 32), cell(57, 32))
MAPS = ("valley", "islands", "ridge")


@dataclass(frozen=True)
class Terrain:
    walls: frozenset[int]
    nodes: tuple[tuple[str, int, int], ...]
    gates: tuple[int, int]
    homes: tuple[int, ...] = HOME
    size: int = SIZE
    version: int = 0
    attempt: int = 0
    river: tuple[int, ...] = ()
    lakes: tuple[int, ...] = ()
    bridges: tuple[int, ...] = ()
    crossings: tuple[int, ...] = ()

    biomes: str = ""
    post: int | None = None

    passes: tuple[int, ...] = ()
    sea: tuple[int, ...] = ()
    islands: tuple[int, ...] = ()
    heart: tuple[int, ...] = ()
    geography: str = ""
    transposed: bool = False
    forest: tuple[int, ...] = ()
    posts: tuple[int, ...] = ()
    laboratory: int | None = None

    def cactus(self, p):
        return bool(self.biomes) and self.biomes[p] == "s"

    def snapshot(self):
        return dict(vars(self), walls=sorted(self.walls))

    @classmethod
    def load(cls, data):
        return cls(
            **dict(
                data,
                walls=frozenset(data["walls"]),
                nodes=tuple(map(tuple, data["nodes"])),
                homes=tuple(data["homes"]),
                gates=tuple(data["gates"]),
                **{k: tuple(data.get(k, ())) for k in ("river", "lakes", "bridges", "crossings", "passes", "sea", "islands", "heart", "forest", "posts")},
            )
        )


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
