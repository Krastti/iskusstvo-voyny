"""One neutral landmark; visibility, independent economies and redacted AI choices."""

import pytest
from app.balance import CAPTURE_SECONDS, EXCHANGE_SECONDS, POST_RADIUS
from app.brain import Commander
from app.market import control, plaza
from app.model import public_world
from app.simulation import Game


def scenario(layout="duel", *, legacy=None):
    g = legacy(layout=layout, seed=42) if legacy else Game(dict(layout=layout, map="frontier", seed=42))
    for team in g.teams:
        team.profile = "human"
    g.tick = g.truce_until
    return g


def garrison(g, side=0):
    unit = g.own(side)[1]
    unit.pos = g.board.post + side
    g.observe()
    return unit


def capture(g):
    for _ in range(g.hz * CAPTURE_SECONDS):
        control(g)


@pytest.mark.parametrize("speed", [1, 4])
def test_truce_capture_contest_and_two_currencies(speed):
    g = scenario()
    g.speed = speed
    g.tick -= g.hz
    unit = garrison(g)
    g.teams[0].wood = 56
    order = dict(action="exchange", ids=[unit.id], product="gold")
    assert not g.issue(0, "early", order)[0]
    for _ in range(g.hz):
        g.step()
    assert g.tick == g.truce_until and not g.market["held"]
    for _ in range(g.hz * CAPTURE_SECONDS - 1):
        g.step()
    assert g.market["owner"] is None
    rival = garrison(g, 1)
    control(g)
    assert plaza(g, 0)["contested"] and g.market["held"] == g.hz * CAPTURE_SECONDS - 1
    rival.pos = g.board.homes[1] + 2
    g.observe()
    control(g)
    assert g.market["owner"] == 0
    assert not g.issue(0, "locked-gold", order)[0]
    assert g.teams[0].wood == 56 and g.teams[0].gold == 0
    g.teams[0].upgrades.append("goldcraft")
    assert g.issue(0, "once", order)[0]
    assert not g.issue(0, "once", order)[0]
    assert not g.issue(0, "cooldown", order)[0]
    assert g.teams[0].wood == 42 and g.teams[0].gold == 7
    g = Game.restore(g.dump())
    g.tick += g.hz * EXCHANGE_SECONDS
    garrison(g, 1)
    assert not g.issue(0, "contest", order)[0]
    g.own(1)[1].pos = g.board.homes[1] + 2
    g.observe()
    ore = g.teams[0].ore
    assert g.issue(0, "second", dict(order, product="ore"))[0]
    assert g.teams[0].ore == ore + 18 and not g.teams[0].stats["ore"]


def test_allies_share_control_but_not_cost_or_cooldown():
    g = scenario("teams")
    garrison(g)
    garrison(g, 2)
    capture(g)
    for side in (0, 2):
        g.teams[side].wood = 14
        g.teams[side].upgrades.append("goldcraft")
        assert g.issue(side, "deal", dict(action="exchange", product="gold", ids=[g.own(side)[0].id]))[0]
        assert g.teams[side].wood == 0 and g.teams[side].gold == 7
    assert g.teams[1].gold == 0
    assert plaza(g, 1) == dict(pos=g.board.post, visible=False, ours=False, radius=POST_RADIUS)
    assert plaza(g, None)["owner"] == 0


def test_ffa_reacts_to_lost_post_without_access_to_hidden_owner(legacy_game):
    g = scenario("ffa", legacy=legacy_game)
    old = garrison(g, 2)
    capture(g)
    assert g.market["owner"] == 2
    old.pos = g.board.homes[2] + 2
    garrison(g)
    capture(g)
    assert g.market["owner"] == 0 and "owner" not in plaza(g, 2)
    for profile, expected in (("forge", "Своя добыча"), ("kite", "Поиск обхода")):
        v = public_world(g, 2, planning=True)
        ai = Commander(v, 2, profile, {"owned": True}, g.rng)
        _, memory, goal, reason, _ = ai.strategy()
        assert goal == expected and "потерял пост" in reason
        assert memory["tradeAfter"] > g.tick // g.hz
        g.tick += g.hz
        assert Commander(public_world(g, 2), 2, profile, memory, g.rng).strategy()[2] == goal


def test_seen_crossing_reopens_without_rapid_plan_switching(legacy_game):
    g = scenario(legacy=legacy_game)
    scout, enemy = g.own(0)[1], g.own(1)[1]
    def plan(memory):
        g.observe()
        return Commander(public_world(g, 0, planning=True), 0, "kite", memory, g.rng).strategy()
    view = Commander(public_world(g, 0), 0, "kite", {}, g.rng)
    p = view.pass_at(view.main)
    scout.pos, enemy.pos = p, p + 1
    _, mem, goal, reason, _ = plan({})
    assert goal == "Смена прохода" and "соперника" in reason
    enemy.pos = g.board.homes[1] + 2
    g.tick += g.hz
    _, mem, goal, _, _ = plan(mem)
    assert goal == "Смена прохода"
    g.tick += g.hz * 60
    _, mem, goal, reason, _ = plan(mem)
    assert goal == "Открытый путь" and "свободную переправу" in reason
    g.tick += g.hz
    assert plan(mem)[2] == goal


@pytest.mark.parametrize("layout,staff", [("duel", 0), ("ffa", 0), ("teams", 2)])
def test_hire_exact_opening_alliance_and_replay(layout, staff):
    g = scenario(layout)
    garrison(g, staff)
    capture(g)
    hire = dict(action="hire", ids=[g.own(0)[0].id])
    factory = g.spawn("factory", 0, g.board.homes[0] - 3)
    team = g.teams[0]
    team.ore, team.crystal = 85, 25
    team.upgrades.append("gemcraft")
    g.tick = 5 * 60 * g.hz - 1
    assert not g.issue(0, "locked", hire)[0]
    g.tick += 1
    assert not g.issue(0, "factory", dict(action="train", product="shooter", ids=[factory.id]))[0]
    assert not g.issue(0, "other", dict(hire, product="guard"))[0]
    assert (team.ore, team.crystal) == (85, 25)
    other_wallets = [(t.ore, t.crystal) for t in g.teams[1:]]
    before = team.capacity(g.own(0))[0]
    assert g.issue(0, "hire", hire)[0]
    assert (team.ore, team.crystal) == (0, 0)
    assert team.capacity(g.own(0))[0] == before + 2
    assert other_wallets == [(t.ore, t.crystal) for t in g.teams[1:]]
    g = Game.restore(g.dump())
    assert not g.issue(0, "hire", hire)[0] and not g.issue(0, "unpaid", hire)[0]
    actor, = [u for u in g.own(0) if u.kind == "shooter"]
    assert g.geo.dist(actor.pos, g.board.post) <= 1
    assert actor.pos not in g.blocks and sum(u.pos == actor.pos for u in g.actors.values()) == 1


def test_hire_requires_control_and_a_free_place():
    g = scenario()
    g.tick = 5 * 60 * g.hz
    wallet = g.teams[0]
    wallet.upgrades.append("gemcraft")
    wallet.ore, wallet.crystal = 500, 300
    order = dict(action="hire", ids=[g.own(0)[0].id])
    assert not g.issue(0, "neutral", order)[0]
    unit = garrison(g)
    capture(g)
    rival = garrison(g, 1)
    assert not g.issue(0, "contested", order)[0]
    rival.pos, unit.pos = (h + 3 for h in reversed(g.board.homes))
    g.observe()
    assert not g.issue(0, "left", order)[0]
    garrison(g)
    for pos in g.geo.adj[g.board.post]:
        g.spawn("worker", 0, pos)
    g.observe()
    assert not plaza(g, 0)["room"]
    assert not g.issue(0, "occupied", order)[0]
    assert (wallet.ore, wallet.crystal) == (500, 300)
