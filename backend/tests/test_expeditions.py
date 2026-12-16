"""Public command path, game-time boundaries, visibility and lossless restore."""

import pytest

from app.balance import AIR, AREAS, CHARGES, PRODUCTS
from app.grid import bit
from app.model import public_world
from app.simulation import Game


def sandbox(layout="duel"):
    g = Game(dict(map="frontier", seed=42, layout=layout))
    for team in g.teams:
        team.profile = "human"
        team.oil = 64
        team.upgrades.extend(["gemcraft", "goldcraft"])
        team.ore = team.crystal = team.gold = 500
    return g


def step(g, ticks):
    for _ in range(ticks):
        g.step()


def test_shared_drone_vision_expires_and_is_not_global():
    g = sandbox("teams")
    h = g.board.homes[0]
    station = g.spawn("station", 0, h - 2)
    dest = g.board.homes[1]
    command = dict(action="drone", ids=[station.id], at=list(g.geo.point(dest)))
    assert not g.eyes[0] & bit(dest)
    assert g.issue(0, "survey", command)[0]
    assert not g.issue(0, "survey", command)[0]
    assert not g.issue(0, "second", command)[0]
    g.step()
    assert g.teams[0].oil == 64 - AIR["droneCost"] and g.truce
    assert g.eyes[0] & bit(dest) and g.eyes[2] & bit(dest)
    assert not g.eyes[0] & bit(g.board.post)
    assert public_world(g, 1)["teams"][0] is None
    g = Game.restore(g.dump())
    step(g, AIR["survey"] * g.hz - 1)
    assert not g.eyes[0] & bit(dest) and not g.eyes[2] & bit(dest)
    assert not g.teams[0].drone and g.teams[0].explored & bit(dest)
    assert not g.issue(0, "rest", command)[0]


@pytest.mark.parametrize("reason", ["normal", "recall", "blocked"])
def test_passengers_resume_and_never_duplicate(reason):
    g = sandbox()
    h = g.board.homes[0]
    pad = g.spawn("airfield", 0, h - 2)
    workers = g.own(0)[2:5]
    workers[0].cargo = dict(kind="gold", amount=4)
    pop = g.state()["teams"][0]["pop"]
    dest = h - 4
    command = dict(action="transport", ids=[pad.id, *(u.id for u in workers)], at=list(g.geo.point(dest)))
    for p in (h, g.board.river[0], g.board.homes[1], next(iter(g.resources))):
        assert not g.issue(0, f"invalid-{p}", dict(command, at=list(g.geo.point(p))))[0]
    assert not g.issue(0, "overflow", dict(command, ids=command["ids"] + [g.own(0)[1].id]))[0]
    assert not g.issue(0, "duplicate", dict(command, ids=command["ids"] * 2))[0]
    assert g.teams[0].oil == 64
    assert g.issue(0, "fly", command)[0]
    assert not g.issue(0, "fly", command)[0]
    assert all(u.id not in g.objects for u in workers)
    assert g.state()["teams"][0]["pop"] == pop
    step(g, 3 * g.hz)
    g = Game.restore(g.dump())
    assert len(g.state()["teams"][0]["flight"]["passengers"]) == 3
    assert not g.issue(0, "fly", command)[0]
    if reason == "recall":
        g.remove(g.objects[pad.id])
        recall = dict(action="recall", ids=[g.own(0)[0].id])
        assert g.issue(0, "home", recall)[0] and not g.issue(0, "twice", recall)[0]
    elif reason == "blocked":
        g.spawn("house", 0, dest)
    step(g, 2 * AIR["travel"] * g.hz)
    assert g.teams[0].flight is None and g.teams[0].oil == 64 - AIR["flightCost"]
    assert g.objects[workers[0].id].cargo == workers[0].cargo
    assert g.state()["teams"][0]["pop"] == pop
    assert len({u.pos for u in g.actors.values()}) == len(g.actors)
    assert all(g.objects[u.id].pos not in g.blocks for u in workers)
    assert (dest in {g.objects[u.id].pos for u in workers}) == (reason == "normal")


def test_research_dependencies_cancel_and_payment():
    g = sandbox()
    h = g.board.homes[0]
    center = g.spawn("academy", 0, h - 2)
    silo = g.spawn("silo", 0, h - 3)
    tech = dict(action="research", ids=[center.id], product="standard")
    cmd = dict(action="prepare", ids=[silo.id], product="basic")
    assert not g.issue(0, "late", dict(tech, product="nova"))[0]
    assert not g.issue(0, "locked", cmd)[0]
    assert g.issue(0, "first", tech)[0]
    step(g, PRODUCTS["standard"].seconds * g.hz)
    assert g.issue(0, "prepare", cmd)[0]
    assert not g.issue(0, "duplicate", cmd)[0]
    assert g.teams[0].oil == 64 - PRODUCTS["basic"].oil
    assert g.issue(0, "cancel", dict(action="cancel", ids=[silo.id]))[0]
    assert not silo.queue and g.teams[0].oil == 64


@pytest.mark.parametrize("kind", list(CHARGES))
@pytest.mark.parametrize("speed", [1, 4])
def test_board_time_truce_warnings_and_restore(kind, speed):
    g = sandbox("ffa")
    g.speed = speed
    # Keep the enemy HQ inside the board radius but outside this building's sight.
    h = g.board.homes[1]
    near = next(p for p in g.geo.around(h, 25)
                if g.geo.dist(p, h) >= 18 and p not in g.blocks)
    silo = g.spawn("silo", 0, near)
    g.teams[0].upgrades.extend(CHARGES.values())
    g.tick = g.truce_until - (PRODUCTS[kind].seconds + 1) * g.hz
    cmd = dict(action="prepare", ids=[silo.id], product=kind)
    assert g.issue(0, "pay", cmd)[0] and not g.issue(0, "pay", cmd)[0]
    step(g, PRODUCTS[kind].seconds * g.hz)
    assert silo.charge == kind and g.teams[0].oil == 64 - PRODUCTS[kind].oil
    assert not g.issue(0, "double", cmd)[0]
    g = Game.restore(g.dump())
    hq = g.own(1)[0]
    dest = hq.pos
    action = dict(action="activate", ids=[silo.id], at=list(g.geo.point(dest)))
    assert not g.issue(0, "hidden", action)[0]
    g.own(0)[2].pos = dest - 3
    g.observe()
    assert g.tick == g.hz * 119 and not g.issue(0, "early", action)[0]
    step(g, g.hz)
    if kind == "sun":
        assert not g.issue(0, "unmarked", action)[0]
        g.teams[0].drone = dict(pos=dest, origin=g.board.homes[0], start=g.tick, end=g.tick+g.hz)
        g.observe()
    assert g.issue(0, "use", action)[0]
    assert not g.issue(0, "again", action)[0]
    warning, = public_world(g, 1)["effects"]
    assert "origin" not in warning and "start" not in warning and not public_world(g, 2)["effects"]
    g.paused = True
    step(g, g.hz)
    assert g.tick == g.hz * 120
    g.paused = False
    g = Game.restore(g.dump())
    hq = g.objects[hq.id]
    spec = AREAS[kind]
    step(g, spec["warning"] * g.hz - 1)
    assert hq.hp == hq.max_hp and not hq.offline
    g.step()
    assert not g.effects and hq.hp == hq.max_hp - spec["points"] > 0
    if spec["pause"]:
        assert hq.offline == g.tick + spec["pause"] * g.hz
        command = dict(action="train", ids=[hq.id], product="worker")
        assert not g.issue(1, "paused", command)[0]
        g = Game.restore(g.dump())
        step(g, g.hz * spec["pause"])
        assert g.issue(1, "resumed", command)[0]


@pytest.mark.parametrize("layout,edges", [("duel", (20, 30, 40)), ("teams", (32, 48, 64))])
def test_board_boundary_and_research(layout, edges):
    g = sandbox(layout)
    g.tick = g.truce_until
    h = g.board.homes[0]
    silo = g.spawn("silo", 0, h - 2)
    center = g.spawn("academy", 0, h - 3)
    tech = dict(action="research", ids=[center.id], product="reach2")
    assert not g.issue(0, "skip", tech)[0]
    g.teams[0].upgrades.append("standard")
    for level, edge in enumerate(edges):
        if level:
            item = "reach" + str(level)
            assert g.issue(0, item, dict(tech, product=item))[0]
            step(g, PRODUCTS[item].seconds * g.hz)
        assert public_world(g, 0)["teams"][0]["radius"] == edge
        silo.charge = "basic"
        dest = silo.pos + edge
        g.eyes[0] |= bit(dest) | bit(dest + 1)
        order = dict(action="activate", ids=[silo.id], at=list(g.geo.point(dest)))
        outside = dict(order, at=list(g.geo.point(dest + 1)))
        ok, reason = g.issue(0, f"out{edge}", outside)
        assert not ok and "границы" in reason and not g.effects and silo.charge == "basic"
        assert g.issue(0, f"in{edge}", order)[0]
        area, = public_world(g, 0)["effects"]
        assert (area["origin"], area["pos"], area["start"]) == (silo.pos, dest, g.tick)
        assert public_world(Game.restore(g.dump()), 0)["effects"] == [area]
        step(g, AREAS["basic"]["warning"] * g.hz)
        assert not g.effects and not silo.charge
