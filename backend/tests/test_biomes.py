"""Public biome contracts: seeded macro-biomes, opening deliveries and oil economy."""

from dataclasses import replace
import json

import pytest

from app.balance import DEPOSITS, PACK, TREE_YIELDS, WELL_PERIOD
from app.biomes import delivery_times
from app.economy import regrow
from app.frontier import candidate, frontier, validate
from app.grid import grid
from app.simulation import Game


@pytest.mark.parametrize("layout", ["duel", "teams", "ffa"])
@pytest.mark.parametrize("seed", [17, 42, 91])
def test_biomes_have_walkable_oil_and_comparable_delivery_times(layout, seed):
    b = frontier(seed, layout)
    geo = grid(b.size)
    assert b.version == 7 and b == candidate(seed, b.attempt, layout)
    assert "s" in {b.biomes[h] for h in b.homes} and any(b.biomes[h] in "fn" for h in b.homes)
    assert geo.count / 8 <= b.biomes.count("s") <= geo.count / 5 and b.biomes.count("f") > geo.count // 3
    assert b.biomes != frontier(seed + 1, layout).biomes
    resources = {p: k for k, p, _ in b.nodes}
    blocked = b.walls | set(b.homes) | resources.keys()
    times = [delivery_times(geo, h, blocked, resources) for h in b.homes]
    for k in DEPOSITS:
        assert max(t[k] for t in times) - min(t[k] for t in times) <= 3.61
    oils = [p for p, k in resources.items() if k == "oil"]
    assert oils and all(b.biomes[p] == "s" and min(geo.dist(h, p) for h in b.homes) >= 19 for p in oils)
    for h in b.homes:
        assert geo.route(h, b.post, blocked)
        assert geo.route(h, oils[0], blocked, adjacent=True)
    assert not validate(replace(b, post=b.homes[0]))


def game():
    g = Game(dict(map="frontier", seed=17))
    g.teams[1].profile = "human"
    return g


def test_cactus_is_five_shared_wood_loads_and_only_cacti_help_it_regrow():
    g = game()
    tree = next(n for n in g.resources.values() if n.kind == "wood" and g.board.cactus(n.pos)
                and sum(q in g.resources for q in g.geo.adj[n.pos]) == 2)
    workers = g.own(0)[2:4]
    for u, p in zip(workers, (q for q in g.geo.adj[tree.pos] if q not in g.blocks), strict=True):
        u.pos = p
    g.observe()
    assert g.issue(0, "cut", dict(action="interact", target=tree.id, ids=[u.id for u in workers]))[0]
    loads = 0
    for _ in range(3):
        for u in workers:
            u.work = g.hz * 3 - 1
            u.cargo.clear()
        g.step()
        loads += sum(bool(u.cargo) for u in workers)
    assert loads == 5 and not tree.hp and workers[0].cargo["kind"] == "wood"
    g.tick = g.saplings[str(tree.id)]
    q = next(q for q in g.geo.adj[tree.pos] if q in g.resources)
    board = g.board
    g.board = replace(board, biomes=board.biomes[:q] + "f" + board.biomes[q + 1:])
    regrow(g)
    assert not tree.hp
    g.board = board
    g.tick += g.hz
    regrow(g)
    assert tree.hp == TREE_YIELDS


def test_oil_harvest_and_well_deliveries_are_distinct():
    g = game()
    worker = g.own(0)[2]
    node = next(n for n in g.resources.values() if n.kind == "oil")
    worker.pos = next(q for q in g.geo.adj[node.pos] if q not in g.blocks)
    g.observe()
    assert g.issue(0, "pump", dict(action="interact", target=node.id, ids=[worker.id]))[0]
    for _ in range(g.hz * 3):
        g.step()
    assert worker.cargo == dict(kind="oil", amount=PACK) and node.hp == node.max_hp - PACK
    for _ in range(g.hz * 250):
        if g.teams[0].oil:
            break
        g.step()
    assert g.teams[0].oil == g.teams[0].stats["oil"] == PACK
    g = game()
    worker = g.own(0)[2]
    home = g.board.homes[0]
    order = dict(action="build", ids=[worker.id], product="well", at=list(g.geo.point(home - 3)))
    assert not g.issue(0, "early", order)[0]
    g.spawn("yard", 0, home + 3)
    g.teams[0].upgrades.append("gemcraft")
    rates = g.teams[0].prices
    g.teams[0].crystal = rates["drilling"].crystal + rates["well"].crystal
    site = g.spawn("academy", 0, home - 2)
    assert g.issue(0, "drill", dict(action="research", product="drilling", ids=[site.id]))[0]
    for _ in range(g.hz * 24):
        g.step()
    assert not g.teams[0].oil and "drilling" in g.teams[0].upgrades
    assert g.issue(0, "well", order)[0]
    for _ in range(g.hz * 80):
        g.step()
        if g.teams[0].oil:
            break
    assert g.teams[0].oil == 1
    clone = Game.restore(g.dump())
    for _ in range(g.hz * WELL_PERIOD):
        g.step()
        clone.step()
    assert g.teams[0].oil == 2 and clone.dump() == g.dump()


def test_restore_v2_geometry_without_post_or_oil(monkeypatch):
    legacy = candidate(42, 0, "duel", version=2)
    assert validate(legacy) and legacy.version == 2
    old = Game(dict(map="frontier"), board=legacy)
    fields = json.loads(old.dump())
    fields["version"] = "local-3"
    for k in ("biomes", "post"):
        fields["board"].pop(k)
    for t in fields["teams"]:
        t.pop("oil")
        t["stats"].pop("oil")
    monkeypatch.setattr("app.simulation.frontier", lambda *_: pytest.fail("generator invoked"))
    loaded = Game.restore(json.dumps(fields))
    assert loaded.board == legacy and all(not t.oil for t in loaded.teams)
    assert not loaded.issue(0, "build", dict(action="build", product="well", ids=[loaded.own(0)[2].id],
                                            at=list(loaded.geo.point(loaded.board.homes[0] - 3))))[0]
    loaded.step()
    assert Game.restore(loaded.dump()).dump() == loaded.dump()
