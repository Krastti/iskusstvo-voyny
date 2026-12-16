"""One neutral landmark; visibility, independent economies and redacted AI choices."""

import pytest
from app.balance import CAPTURE_SECONDS, EXCHANGE_SECONDS, POST_RADIUS
from app.brain import Commander
from app.market import control, plaza
from app.model import public_world
from app.simulation import Game


def scenario(layout="duel"):
    g = Game(dict(layout=layout, map="frontier", seed=42))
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
        assert g.issue(side, "deal", dict(action="exchange", product="gold", ids=[g.own(side)[0].id]))[0]
        assert g.teams[side].wood == 0 and g.teams[side].gold == 7
    assert g.teams[1].gold == 0
    assert plaza(g, 1) == dict(pos=g.board.post, visible=False, ours=False, radius=POST_RADIUS)
    assert plaza(g, None)["owner"] == 0


def test_ffa_reacts_to_lost_post_without_access_to_hidden_owner():
    g = scenario("ffa")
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


def test_seen_crossing_reopens_without_rapid_plan_switching():
    g = scenario()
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
