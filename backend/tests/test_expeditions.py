"""Public command path, game-time boundaries, visibility and lossless restore."""

import pytest

from app.balance import AIR, AREAS, CHARGES, LATE_CHARGES, PRODUCTS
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


def space(g, home, *, minimum=1, maximum=3, test=lambda _: True):
    """Select a genuinely open tile. Starts are no longer tied to the left edge."""
    occupied = g.blocks | {u.pos for u in g.actors.values()}
    return next(p for p in g.geo.around(home, maximum)
                if p not in occupied and g.geo.dist(p, home) >= minimum and test(p)
                and g.geo.route(home, p, g.blocks) is not None)


def test_shared_drone_vision_expires_and_is_not_global():
    g = sandbox("teams")
    h = g.board.homes[0]
    station = g.spawn("station", 0, space(g, h))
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
    pad = g.spawn("airfield", 0, space(g, h, maximum=2))
    workers = g.own(0)[2:5]
    workers[0].cargo = dict(kind="gold", amount=4)
    pop = g.state()["teams"][0]["pop"]
    dest = space(g, h, minimum=5, maximum=7,
                 test=lambda p: g.geo.dist(pad.pos, p) >= 5 and len([q for q in g.geo.adj[p]
                                                                   if q not in g.blocks]) >= 2)
    command = dict(action="transport", ids=[pad.id, *(u.id for u in workers)], at=list(g.geo.point(dest)))
    for p in (h, min(g.board.walls), g.board.homes[1], next(iter(g.resources))):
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
    center = g.spawn("academy", 0, space(g, h))
    silo = g.spawn("silo", 0, space(g, h))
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
    # The longest fictional ability takes longer than the default peace.
    # Extend only that fixture to exercise the exact tick before peace ends.
    duration = (PRODUCTS[kind].seconds + 1) * g.hz
    g.truce_until = max(g.truce_until, duration)
    g.tick = g.truce_until - duration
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
    g.own(0)[2].pos = space(g, dest)
    g.observe()
    assert g.tick == g.truce_until - g.hz and not g.issue(0, "early", action)[0]
    step(g, g.hz)
    if kind in LATE_CHARGES:
        assert not g.issue(0, "unmarked", action)[0]
        g.teams[0].drone = dict(pos=dest, origin=g.board.homes[0], start=g.tick, end=g.tick+g.hz)
        g.observe()
    assert g.issue(0, "use", action)[0]
    assert not g.issue(0, "again", action)[0]
    warning, = public_world(g, 1)["effects"]
    assert "origin" not in warning and "start" not in warning and not public_world(g, 2)["effects"]
    g.paused = True
    step(g, g.hz)
    assert g.tick == g.truce_until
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
    # Choose the sign once and leave room for the outside cell on the same row.
    border = edges[-1] + 1
    silo = g.spawn("silo", 0, space(g, h, maximum=6,
                   test=lambda p: max(p % g.board.size, g.board.size - 1 - p % g.board.size) >= border))
    sign = -1 if silo.pos % g.board.size >= border else 1
    center = g.spawn("academy", 0, space(g, h))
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
        dest = silo.pos + sign * edge
        assert g.geo.dist(dest, silo.pos) == edge and g.geo.dist(dest + sign, silo.pos) == edge + 1
        g.eyes[0] |= bit(dest) | bit(dest + sign)
        order = dict(action="activate", ids=[silo.id], at=list(g.geo.point(dest)))
        outside = dict(order, at=list(g.geo.point(dest + sign)))
        ok, reason = g.issue(0, f"out{edge}", outside)
        assert not ok and "границы" in reason and not g.effects and silo.charge == "basic"
        assert g.issue(0, f"in{edge}", order)[0]
        area, = public_world(g, 0)["effects"]
        assert (area["origin"], area["pos"], area["start"]) == (silo.pos, dest, g.tick)
        assert public_world(Game.restore(g.dump()), 0)["effects"] == [area]
        step(g, AREAS["basic"]["warning"] * g.hz)
        assert not g.effects and not silo.charge


def test_survey_timers_are_per_station_across_saves_and_shared_vision():
    g = sandbox("teams")
    home, dest = g.board.homes[:2]
    a, b = [g.spawn("station", 0, space(g, home)) for _ in range(2)]
    first = dict(action="drone", ids=[a.id], at=list(g.geo.point(dest)))
    second = dict(action="drone", ids=[b.id], at=list(g.geo.point(g.board.post)))
    assert g.issue(0, "a", first)[0]
    step(g, g.hz)
    assert not g.issue(0, "blocked", first)[0]
    assert g.issue(0, "b", second)[0]
    assert g.teams[0].oil == 64 - 2 * AIR["droneCost"]
    g = Game.restore(g.dump())
    world = public_world(g, 0)
    assert len(world["teams"][0]["drones"]) == 2
    assert {u["id"]: u["available"] for u in world["entities"] if u["kind"] == "station"} == {
        a.id: a.ready, b.id: b.ready}
    assert b.ready == a.ready + g.hz
    assert len(public_world(g, 2)["teams"][2]["marks"]) == 2
    assert public_world(g, 1)["teams"][0] is None
    for side in (0, 2):
        assert g.eyes[side] & bit(dest) and g.eyes[side] & bit(g.board.post)
    step(g, (AIR["survey"]-1)*g.hz)
    assert len(g.teams[0].drones) == 1
    assert not g.eyes[2] & bit(dest) and g.eyes[2] & bit(g.board.post)
    step(g, a.ready - g.tick)
    assert g.issue(0, "a2", first)[0]
    assert not g.issue(0, "b2", second)[0]
    step(g, g.hz)
    assert g.issue(0, "b3", second)[0]


def test_legacy_survey_migrates_to_original_station():
    import json
    g = sandbox()
    home = g.board.homes[0]
    a, b = [g.spawn("station", 0, space(g, home)) for _ in range(2)]
    raw = json.loads(g.dump())
    old = raw["teams"][0]
    old.pop("drones")
    old["drone"] = dict(origin=a.pos, pos=g.board.post, start=0, end=AIR["survey"]*g.hz)
    old["air_ready"]["drone"] = (AIR["survey"] + AIR["rest"])*g.hz
    restored = Game.restore(json.dumps(raw))
    assert restored.teams[0].drones == [old["drone"]]
    assert restored.actors[a.id].ready == old["air_ready"]["drone"]
    assert restored.actors[b.id].ready == 0
    restored.step()
    assert restored.eyes[0] & bit(g.board.post)
    old["drone"] = None
    restored = Game.restore(json.dumps(raw))
    assert not restored.teams[0].drones
    assert restored.actors[a.id].ready == restored.actors[b.id].ready == old["air_ready"]["drone"]
