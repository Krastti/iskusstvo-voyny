"""Public contract for generated matches, including loading without any generator."""

from dataclasses import replace
import json

import pytest
from pydantic import ValidationError

from app.frontier import GENERATOR, candidate, flood, frontier, validate
from app.model import public_world
from app.orders import Refused
from app.simulation import Game
from app.storage import Store


@pytest.mark.parametrize(
    ("layout", "size", "sides"), [("duel", 128, 2), ("ffa", 256, 4), ("teams", 256, 4)]
)
@pytest.mark.parametrize("seed", [0, 42, 2**31 - 1])
def test_seed_reproducibility_connectivity_and_equal_distances(layout, size, sides, seed):
    board = frontier(seed, layout)
    assert board.size == size and len(board.homes) == sides
    assert board.version == GENERATOR
    assert board == candidate(seed, board.attempt, layout)
    assert validate(board)
    other = frontier(seed ^ 7, layout)
    assert board.nodes != other.nodes and board.walls != other.walls
    g = Game(dict(mode="watch", layout=layout, map="frontier", seed=seed))
    assert len(set(u.pos for u in g.objects.values())) == len(g.objects)
    assert all(u.pos not in board.walls for u in g.objects.values())
    assert len(flood(g.geo, board.homes[0], g.blocks)) + len(g.blocks) == g.geo.count
    for home in board.homes:
        for away in board.homes:
            if home != away:
                assert g.geo.route(home, away, g.blocks, adjacent=True)
    for kind in ("ore", "crystal"):
        costs = []
        for home in board.homes:
            close = [o.pos for o in g.objects.values() if o.kind == kind and g.geo.dist(home, o.pos) < 11]
            costs.append(min(len(g.geo.route(home, p, g.blocks, adjacent=True)) for p in close))
        assert len(set(costs)) == 1
    assert len(g.state()["fog"]) == size * size
    assert not g.issue(0, "edge", {"ids": [1], "action": "rally", "at": [size, 0]})[0]


def test_retry_and_invalid_map(monkeypatch):
    board = frontier(7, "duel")
    g = Game(dict(map="frontier", seed=7))
    isolated = replace(board, walls=board.walls | set(g.geo.adj[board.homes[0]]))
    assert not validate(isolated)
    assert not validate(replace(board, nodes=tuple(n for n in board.nodes if n[0] != "ore")))

    def try_again(seed, attempt, layout):
        return isolated if attempt == 0 else candidate(seed, attempt, layout)

    monkeypatch.setattr("app.frontier.candidate", try_again)
    frontier.cache_clear()
    first = frontier(7, "duel")
    assert first.attempt > 0
    frontier.cache_clear()
    assert frontier(7, "duel") == first
    frontier.cache_clear()


def test_shared_sight_but_no_friendly_fire_or_joint_bank():
    g = Game(dict(layout="teams"))
    g.tick = g.truce_until  # Exercise alliance rules when ordinary combat is enabled.
    a, b = g.own(0)[1], g.own(2)[1]
    assert g.eyes[0] == g.eyes[2] != g.eyes[1] == g.eyes[3]
    assert g.state()["fog"][b.pos] == "2" and g.state()["teams"][2] is None
    assert not g.issue(0, "ally", dict(action="interact", ids=[a.id], target=b.id))[0]
    assert not g.issue(0, "ally-control", dict(action="stop", ids=[b.id]))[0]
    b.pos = a.pos + 1
    g.observe()
    for _ in range(10):
        g.step()
    assert (a.hp, b.hp) == (a.max_hp, b.max_hp)
    rival = g.spawn("guard", 3, a.pos + 2)
    g.observe()
    assert g.issue(0, "rival", dict(action="interact", ids=[a.id], target=rival.id))[0]
    g.step()
    assert rival.hp < rival.max_hp
    assert not any(e["side"] == 2 and e["queue"] for e in g.state()["entities"])


def test_teams_hq_elimination_clock_draw_and_joint_victory():
    g = Game(dict(layout="teams"))
    g.remove(g.own(0)[0])
    g.finish_if_needed()
    assert not g.result
    g.remove(g.own(1)[0])
    g.finish_if_needed()
    assert not g.result
    g.remove(g.own(3)[0])
    g.finish_if_needed()
    assert g.result["winner"] == 0
    for extra, winner in [(0, -1), (10, 0), (-10, 1)]:
        g = Game(dict(layout="teams"))
        g.teams[2].stats["ore"] = 20 + extra
        g.teams[1].stats["crystal"] = 20
        g.tick = g.limit
        g.finish_if_needed()
        assert g.result["winner"] == winner


def test_free_for_all_independent_sides_and_elimination():
    g = Game(dict(layout="ffa"))
    assert g.alliances == [0, 1, 2, 3]
    assert len(set(g.eyes)) == 4
    first = g.own(0)[1]
    rival = g.own(2)[1]
    rival.pos = first.pos + 1
    g.observe()
    g.tick = g.truce_until
    assert g.issue(0, "attack", dict(action="interact", ids=[first.id], target=rival.id))[0]
    for s in (2, 0, 1):
        g.remove(g.own(s)[0])
        g.finish_if_needed()
        assert not g.own(s) and s in g.eliminated
        assert bool(g.result) == (s == 1)
        if s == 0:
            with pytest.raises(Refused):
                g.surrender()
    assert g.result["winner"] == 3


@pytest.mark.parametrize("layout", ["duel", "ffa", "teams"])
@pytest.mark.parametrize("mode", ["play", "watch"])
def test_match_restart_never_regenerates_map(layout, mode, tmp_path, monkeypatch):
    g = Game(dict(layout=layout, mode=mode, seed=941, map="frontier"))
    if mode == "play":
        unit = g.own(0)[1]
        assert g.issue(0, "move", dict(ids=[unit.id], action="move", at=list(g.geo.point(unit.pos + 3))))[0]
    for _ in range(40):
        g.step()
    path = tmp_path / "restart.sqlite3"
    db = Store(path)
    slot = db.save(g, "demo", "Новый матч")
    db.close()
    monkeypatch.setattr("app.simulation.frontier", lambda *_: pytest.fail("generator invoked"))
    db = Store(path)
    _, loaded = db.load(slot)
    db.close()
    assert loaded.board == g.board and loaded.dump() == g.dump()
    for _ in range(20):
        loaded.step()
        g.step()
    assert loaded.dump() == g.dump()
    assert loaded.state() == g.state()


def test_upgrade_historical_layout_and_decimal_fog():
    # Shape of a local-1 payload: no terrain in SQLite, numeric explored mask,
    # no alliance fields and only the single east profile.
    g = Game(dict(seed=819, map="islands", opponent="bastion"))
    for _ in range(50):
        g.step()
    fields = json.loads(g.dump())
    fields["version"] = "local-1"
    for field in ("board", "eliminated", "alliances"):
        fields.pop(field)
    for field in ("layout", "profiles"):
        fields["options"].pop(field)
    for team in fields["teams"]:
        team["explored"] = int(team["explored"], 16)
    restored = Game.restore(json.dumps(fields))
    assert restored.dump() == g.dump()
    restored.step()
    g.step()
    assert restored.dump() == g.dump()


@pytest.mark.parametrize(
    "bad",
    [
        {"layout": "arena"},
        {"layout": "teams", "profiles": ["spark", "spark"]},
        {"layout": "ffa", "mode": "watch", "scenario": 2},
        {"profiles": ["fake", "spark"]},
    ],
)
def test_no_mixed_or_unknown_layouts(bad):
    with pytest.raises(ValidationError):
        Game(bad)


def test_four_distinct_openings_and_scout_response():
    g = Game(dict(mode="watch", layout="ffa", profiles=["spark", "bastion", "kite", "forge"]))
    g.step()
    assert [t.goal for t in g.teams] == ["Сбор у переправы", "Укрепление", "Разведка проходов", "Ближний склад"]
    for name in ("Искра", "Бастион", "Коршун", "Кузнец"):
        assert any(name + " · Utility AI" in e["text"] for e in g.state()["events"])
    assert any(o.kind == "depot" and o.remaining for o in g.own(3))
    scout = g.own(2)[1]
    first_pass = scout.order["pos"]
    scout.pos = first_pass
    g.own(1)[1].pos = first_pass + 1
    g.observe()
    g.tick = g.hz
    orders, _, goal, reason, _ = g.plans()[2]
    assert goal == "Смена прохода" and "соперника" in reason
    assert orders[0]["at"] != list(g.geo.point(first_pass))
    g.remove(next(u for u in g.own(3) if u.kind == "worker"))
    g.observe()
    assert g.plans()[3][2] == "Восстановление"


@pytest.mark.parametrize("profile", ["spark", "bastion", "kite", "forge"])
def test_all_profiles_pay_the_same_and_hidden_enemy_data_is_irrelevant(profile):
    g = Game(dict(mode="watch", layout="teams", profiles=[profile, "bastion", "kite", "forge"]))
    initial = g.plans()[0]
    g.teams[1].ore += 5000
    g.teams[3].stats["lost"] += 500
    g.own(3)[1].pos += 8
    g.observe()
    assert initial == g.plans()[0]
    g.teams[0].ore = g.teams[0].crystal = 0
    g.step()
    assert not g.own(0)[0].queue and not any(o.remaining for o in g.own(0))


def test_redacted_construction_events_and_attack_animations():
    g = Game(dict(layout="teams"))
    unit = g.own(1)[2]
    x, y = g.geo.point(g.board.homes[1])
    assert g.issue(1, "build", dict(action="build", ids=[unit.id], at=[x, y + 3], product="house"))[0]
    assert not g.state()["events"]
    assert public_world(g, None)["events"][-1]["cue"] == "foundation"
    visible = g.own(0)[1]
    visible.last_hit, visible.hit_pos = g.tick, unit.pos
    assert "hit" not in next(u for u in g.state()["entities"] if u["id"] == visible.id)
