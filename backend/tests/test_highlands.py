"""Saved geography, connected sand after all passes, and exposed mineral faces."""
from dataclasses import replace
import json

import pytest

from app.frontier import candidate, flood, frontier, validate
from app.grid import grid
from app.simulation import Game


def components(geo, cells):
    remaining = set(cells)
    while remaining:
        queue = [remaining.pop()]
        for p in queue:
            for q in geo.adj[p]:
                if q in remaining:
                    remaining.remove(q)
                    queue.append(q)
        yield queue


@pytest.mark.parametrize("layout", ["duel", "ffa", "teams"])
@pytest.mark.parametrize("seed", [1, 17, 42, 91])
def test_final_geography(layout, seed):
    b = frontier(seed, layout)
    geo = grid(b.size)
    sand, = components(geo, (p for p, k in enumerate(b.biomes) if k == "s"))
    assert geo.count / 8 <= len(sand) <= geo.count / 5
    assert set(sand).isdisjoint(b.lakes + b.river)
    dry = b.walls.difference(b.lakes, b.river, b.forest)
    chains = list(components(geo, dry))
    if b.passes:
        assert min(map(len, chains)) >= 12 and max(map(len, chains)) > b.size // 2
    else:
        assert b.geography == "lakes" and not dry
    resources = {p: k for k, p, _ in b.nodes}
    blocked = b.walls | set(b.homes) | resources.keys()
    reached = flood(geo, b.homes[0], blocked)
    assert set(b.passes).issubset(reached) and b.post in reached
    for kind in ("ore", "gold", "oil"):
        patches = list(components(geo, (p for p, k in resources.items() if k == kind)))
        assert min(map(len, patches)) >= 2
        if kind == "oil":
            assert len(patches) == 1
    assert any(resources.get(p) == "wood" for p in sand)
    island = next(q for q in reached if b.biomes[q] == "f")
    split = b.biomes[:island] + "s" + b.biomes[island + 1:]
    assert not validate(replace(b, biomes=split))
    if b.passes:
        assert not validate(replace(b, walls=b.walls | {b.passes[0]}))


@pytest.mark.parametrize("layout,size", [("duel", 128), ("teams", 256), ("ffa", 256)])
def test_previous_save_keeps_geography_without_passes(layout, size):
    b = candidate(42, 0, layout, version=3)
    data = json.loads(Game(dict(map="frontier", seed=42, layout=layout), board=b).dump())
    data["version"] = "local-4"
    data["board"].pop("passes")
    loaded = Game.restore(json.dumps(data))
    assert loaded.board == b and loaded.board.size == size
    assert loaded.state()["size"] == size and loaded.state()["passes"] == []
    loaded.step()
    assert Game.restore(loaded.dump()).board == b
