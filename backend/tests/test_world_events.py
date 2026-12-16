"""The advertised river changes must be deterministic and reversible."""
from dataclasses import replace
import json

import pytest

from app.frontier import candidate, flood, frontier, validate
from app.grid import grid
from app.heartland import START_RADIUS
from app.model import public_world
from app.simulation import Game
from app.storage import Store
from app.world_events import WARNING, original_board


def match(seed, **options):
    g = Game(dict(map="frontier", seed=seed, **options))
    for team in g.teams:
        team.profile = "human"
    return g


def transition(g):
    g.tick = g.next_weather - 1
    g.step()


def test_macro_layouts_change_routes_and_do_not_create_outlying_mines():
    worlds = [frontier(i) for i in (0, 1, 4)]
    assert {b.geography for b in worlds} == {"valley", "divide", "delta"}
    assert {b.transposed for b in worlds} == {True, False}
    assert len({len(b.crossings) for b in worlds}) > 1
    island = frontier(42, "eight")
    assert island.geography == "archipelago" and island.islands and island.sea
    for b in [*worlds, island]:
        geo = grid(b.size)
        blocked = b.walls | {p for _, p, _ in b.nodes}
        heart = set(b.heart)
        center = b.crossings[len(b.crossings)//2]
        for home in b.homes:
            assert not any(p in blocked for p in geo.around(home, 4)
                           if geo.square_distance(home, p) <= 9)
        for kind, p, _ in b.nodes:
            if p in heart:
                assert geo.dist(center, p) <= 16
            elif kind == "wood" and any(q in b.forest for q in geo.adj[p]):
                assert p not in b.forest and p not in b.walls
            else:
                assert min(geo.dist(h, p) for h in b.homes) <= START_RADIUS
        rogue = next(p for p in range(geo.count) if p not in blocked and geo.dist(center, p) > 16
                     and all(geo.dist(h, p) > START_RADIUS for h in b.homes))
        altered = replace(b, nodes=b.nodes + (("crystal", rogue, 900),))
        assert not validate(altered)
        assert not validate(replace(altered, heart=b.heart + (rogue,)))


@pytest.mark.parametrize("seed,kind", [(42, "flood"), (17, "ford")])
@pytest.mark.parametrize("hz", [10, 20])
def test_shared_forecast_then_change_and_sqlite_resume(seed, kind, hz, tmp_path):
    g = match(seed, hz=hz)
    pristine = g.board
    transition(g)
    event = g.world_event
    assert event["kind"] == kind and event["phase"] == "warning"
    assert event["tick"] - g.tick == WARNING * hz
    assert event == public_world(g, 0)["worldEvent"] == public_world(g, 1, planning=True)["worldEvent"]
    assert g.state()["terrainRevision"] == 0
    assert g.events[-1]["side"] == -1
    g.paused = True
    g.step()
    assert event["tick"] - g.tick == WARNING * hz
    g.paused = False
    clone = Game.restore(g.dump())
    transition(g)
    transition(clone)
    assert g.dump() == clone.dump()
    assert event["phase"] == "active" and g.state()["terrainRevision"] == 1
    assert original_board(g) == pristine == frontier(seed)
    assert len(g.board.crossings) == len(pristine.crossings) + (-1 if kind == "flood" else 1)
    assert all((p in g.blocks) == (kind == "flood") for p in event["tiles"])
    reached = flood(g.geo, g.board.homes[0], g.blocks)
    assert g.board.post in reached
    assert len(reached) + len(g.blocks) == g.geo.count
    assert all(any(q in reached for q in g.geo.adj[p]) for _, p, _ in g.board.nodes)
    g.tick = (event["tick"] + event["end"]) // 2
    path = tmp_path / "weather.sqlite3"
    db = Store(path)
    slot = db.save(g, "flow", name="Меняется вода")
    db.close()
    db = Store(path)
    _, loaded = db.load(slot)
    db.close()
    assert loaded.dump() == g.dump()
    for _ in range(2):
        transition(g)
        transition(loaded)
        assert loaded.dump() == g.dump()
        assert g.board == pristine and g.terrain_revision == 2
    assert g.world_event["kind"] != kind


def test_flood_never_closes_the_only_route_even_after_announcement():
    g = match(42)
    transition(g)
    event = g.world_event
    # Deliberately obstruct every detour after the forecast was issued.
    g.blocks.update(set(g.board.bridges) - set(event["tiles"]))
    transition(g)
    assert g.world_event is None and not g.terrain_revision
    assert g.blocks.isdisjoint(event["tiles"])
    assert g.geo.route(*g.board.homes, g.blocks, adjacent=True)


def test_unit_on_flooded_deck_is_not_lost_and_an_order_is_rerouted():
    g = match(42)
    transition(g)
    event = g.world_event
    unit, other = g.own(0)[1:3]
    deck = set(event["tiles"])
    unit.pos = event["pos"]
    unit.assign(dict(action="hold"))
    other.path = [unit.pos]
    other.move_at = event["tick"] + g.hz
    transition(g)
    assert unit.pos not in g.blocks and unit.order["action"] == "hold"
    assert not other.path and g.blocks >= deck
    assert len({u.pos for u in g.actors.values()}) == len(g.actors)
    assert g.geo.route(*g.board.homes, g.blocks, adjacent=True)


def test_disabled_and_legacy_matches_keep_all_resources():
    g = match(42, events_enabled=False)
    assert g.next_weather is None
    g.tick = 600 * g.hz
    g.step()
    assert not g.world_event and g.board == frontier(42)
    b = next(b for i in range(64) if validate(b := candidate(42, i, "duel", version=5)))
    legacy = Game(dict(map="frontier", seed=42), board=b)
    raw = json.loads(legacy.dump())
    for k in ("world_event", "terrain_revision", "season", "next_weather"):
        raw.pop(k)
    for k in ("geography", "transposed"):
        raw["board"].pop(k)
    raw["options"].pop("events_enabled")
    restored = Game.restore(json.dumps(raw))
    assert not restored.options.events_enabled and restored.next_weather is None
    assert restored.board == b and restored.board.nodes != g.board.nodes
    assert {(d.kind, d.pos, d.hp) for d in restored.resources.values()} == set(b.nodes)
