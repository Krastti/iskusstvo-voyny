"""Fauna stays out of the economy, orders, visibility and deterministic player RNG."""

from dataclasses import replace

from app.frontier import frontier
from app.grid import bit
from app.model import public_world
from app.simulation import Game
from app.wildlife import INTERVAL, limit, update_wildlife


def world():
    return Game(dict(map="frontier", seed=17), board=replace(frontier(17), version=7))


def test_population_is_an_independent_clock_with_a_private_view():
    game = world()
    assert {a["kind"] for a in game.wildlife} == {"hen", "pig", "wolf", "bear"}
    assert game.wildlife == world().wildlife
    assert not Game().wildlife
    p = game.wildlife[0]["pos"]
    game.eyes[0] = bit(p)
    assert public_world(game, 0)["wildlife"] == [dict(id=1, kind="hen", pos=p)]
    assert not public_world(game, 0, planning=True)["wildlife"]
    assert public_world(game, None)["wildlife"] == public_world(game, None, observer_delta=True)["wildlife"]
    game.eyes[0] = 0
    assert not public_world(game, 0)["wildlife"]
    game.observe()
    before = game.dump()
    twin = Game.restore(before)
    twin.wildlife = []
    game.paused = True
    game.step()
    game.paused = False
    assert game.dump() == before
    for _ in range(INTERVAL * game.hz * 4):
        game.step()
        twin.step()
    twin.wildlife = game.wildlife
    assert game.dump() == twin.dump()
    assert game.dump() == Game.restore(game.dump()).dump()


def test_bounded_hour_replay_with_birth_hunt_and_starvation():
    game = world()
    p, q = (a["pos"] for a in game.wildlife[:2])
    game.wildlife = [dict(kind="wolf", pos=p, due=60, id=1), dict(kind="hen", pos=q, due=60, id=2)]
    game.tick = INTERVAL * game.hz
    update_wildlife(game)
    wolf, = game.wildlife
    assert wolf["pos"] == q and wolf["due"] > 60
    game.tick = game.hz * wolf["due"]
    update_wildlife(game)
    assert not game.wildlife
    game = world()
    game.wildlife = [a for a in game.wildlife if a["kind"] not in ("wolf", "bear")]
    for sec in range(INTERVAL, 3601, INTERVAL):
        game.tick = sec * game.hz
        update_wildlife(game)
        size = len(game.wildlife)
        assert size <= limit(game)
        assert len({a["pos"] for a in game.wildlife}) == len({a["id"] for a in game.wildlife}) == size
        assert all(a["pos"] not in game.blocks for a in game.wildlife)
        if sec == 120:
            twin = Game.restore(game.dump())
        elif sec > 120:
            twin.tick = game.tick
            update_wildlife(twin)
            assert twin.wildlife == game.wildlife
    assert len(game.wildlife) == limit(game)
