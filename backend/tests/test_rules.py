from dataclasses import replace

import pytest
from pydantic import ValidationError

from app.balance import MAX_QUEUE, PRODUCTS, REFUND
from app.model import public_world
from app.simulation import Game
from app.terrain import HOME, cell


def game_without_ai():
    g = Game()
    g.teams[1].profile = "human"
    return g


def command(g, action, ids, **kwargs):
    return g.issue(0, str(len(g.log)), dict(action=action, ids=ids, **kwargs))


def advance(g, seconds):
    for _ in range(round(g.hz * seconds)):
        g.step()


def test_version_seed_command_replay_and_snapshot():
    g = Game(dict(seed=838, map="ridge", opponent="bastion", difficulty="hard"))
    g.step(
        [
            ("ore", dict(action="interact", ids=[7], target=3)),
            ("factory", dict(action="build", ids=[10], at=[9, 31], product="factory")),
            ("tools", dict(action="research", ids=[1], product="fortify")),
            ("worker", dict(action="train", ids=[1], product="worker")),
            ("explore", dict(action="move", ids=[4], at=[23, 24])),
            ("return", dict(action="move", ids=[4], at=[7, 31], append=True)),
        ]
    )
    advance(g, 14)
    assert g.own(0)[0].queue and g.objects[4].pending
    snapshot = g.dump()
    restored = Game.restore(snapshot)
    assert restored.dump() == snapshot
    for _ in range(1200):
        g.step()
        restored.step()
    assert g.dump() == restored.dump() == g.replay().dump()
    assert g.teams[0].stats["ore"] > 0
    assert g.teams[0].stats["buildings"] == 1
    assert g.teams[0].stats["produced"] == 1
    assert g.teams[0].upgrades == ["fortify"]
    assert g.teams[1].memory


def test_pause_stops_rng_world_and_ai():
    g = Game(dict(mode="watch"))
    advance(g, 10)
    g.paused = True
    old = g.dump()
    advance(g, 10)
    assert old == g.dump()
    assert not g.issue(0, "paused", dict(action="stop", ids=[4]))[0]
    g.paused = False
    g.step()
    assert g.tick == 101


def test_cost_9_10_and_duplicate_even_after_reload():
    g = Game()
    g.teams[0].ore = 9
    order = dict(action="research", product="fortify", ids=[1])
    assert not g.issue(0, "a", order)[0]
    assert g.teams[0].ore == 9 and "Нужно" in g.log[-1]["message"]
    g.teams[0].ore = 10
    assert g.issue(0, "b", order)[0]
    assert g.teams[0].ore == 0
    clone = Game.restore(g.dump())
    assert not clone.issue(0, "b", order)[0]
    assert len(clone.objects[1].queue) == 1 and clone.teams[0].ore == 0


@pytest.mark.parametrize(
    "bad",
    [
        dict(action="move", ids=[5], at=[3, 3]),
        dict(action="move", ids=[4, 4], at=[3, 3]),
        dict(action="move", ids=[4], at=[-1, 0]),
        dict(action="advance", ids=[4], at=[64, 0]),
        dict(action="interact", ids=[4], target=2),
        dict(action="train", ids=[1], product="heavy"),
        dict(action="build", ids=[7], at=[57, 32], product="hq"),
        dict(action="move", ids=[4], at=[31, 32]),
        dict(action="build", ids=[7], at=[7, 30], product="house"),
        dict(action="research", ids=[1], product="worker"),
        dict(action="cancel", ids=[1], index=-1),
        dict(action="modify", ids=[4]),
        dict(action="move", ids=[4], at=[1.0, 3]),
    ],
)
def test_bad_order_is_non_destructive(bad):
    g = Game()
    before = g.state()
    assert not g.issue(0, "bad", bad)[0]
    assert g.state() == before


def test_paid_construction_cancel_finish_repair_and_lost_access():
    g = game_without_ai()
    side = g.teams[0]
    start = side.ore
    assert command(g, "build", [7], at=[7, 29], product="depot")[0]
    site = next(u for u in g.own(0) if u.kind == "depot")
    advance(g, 3)
    assert 0 < site.remaining < PRODUCTS["depot"].seconds * g.hz
    assert command(g, "cancel", [site.id])[0]
    assert side.ore == start - 45 + int(45 * REFUND)
    assert site.id not in g.objects and site.pos not in g.blocks
    assert command(g, "build", [7], at=[7, 29], product="depot")[0]
    advance(g, 19)
    built = next(u for u in g.own(0) if u.kind == "depot")
    assert built.hp == built.max_hp and not built.remaining
    built.hp -= 15
    before = side.ore
    assert command(g, "interact", [7], target=built.id)[0]
    advance(g, 3)
    assert built.hp == built.max_hp and side.ore == before - 2
    # A U shape around the worker may not be closed by a new building.
    for p in (cell(6, 30), cell(8, 30)):
        g.spawn("house", 0, p)
    assert not command(g, "build", [7], at=[7, 31], product="house")[0]


def test_queue_reserves_capacity_and_refunds_correct_product():
    g = game_without_ai()
    team = g.teams[0]
    team.ore = 1000
    for _ in range(7):
        assert command(g, "train", [1], product="worker")[0]
    assert not command(g, "train", [1], product="worker")[0]
    assert team.capacity(g.own(0)) == (12, 12)
    assert command(g, "cancel", [1], index=0)[0]
    assert team.ore == 1000 - 6 * 20
    g.spawn("house", 0, cell(4, 28))
    for _ in range(2):
        assert command(g, "train", [1], product="worker")[0]
    assert len(g.objects[1].queue) == MAX_QUEUE
    assert not command(g, "train", [1], product="worker")[0]
    assert command(g, "rally", [1], at=[4, 29])[0]
    advance(g, 23)
    assert any(u.pos == cell(4, 29) for u in g.own(0))


def test_depletion_delivery_and_rediscovery():
    g = game_without_ai()
    node = g.objects[3]
    node.hp = 5
    initial = g.teams[0].ore
    assert command(g, "interact", [7], target=node.id)[0]
    advance(g, 19)
    assert node.hp == 0 and g.teams[0].ore >= initial + 5
    assert any("истощён" in e["text"] for e in g.state()["events"])
    assert g.objects[7].order["target"] != node.id
    assert not command(g, "interact", [10], target=node.id)[0]


def test_fog_hides_enemy_orders_and_recalled_source_does_not_update():
    g = game_without_ai()
    assert g.state()["teams"][1] is None
    enemy = g.objects[5]
    enemy.pos = cell(13, 30)
    enemy.assign(dict(action="move", pos=HOME[1]))
    g.observe()
    visible = next(u for u in g.state()["entities"] if u["id"] == enemy.id)
    assert not visible.get("destination") and not visible["order"]
    known = enemy.pos
    enemy.pos = cell(54, 30)
    remote = g.spawn("ore", -1, cell(17, 30), stock=200)
    scout = g.spawn("scout", 0, cell(19, 30))
    g.observe()
    g.remove(scout)
    remote.hp = 1
    g.observe()
    view = g.state()
    assert all(u["side"] != 1 for u in view["entities"])
    assert view["fog"][known] == "2" and view["fog"][remote.pos] == "1"
    assert view["fog"][enemy.pos] == "0"
    assert next(u for u in view["entities"] if u["id"] == remote.id)["hp"] == 200
    assert not command(g, "interact", [7], target=remote.id)[0]
    assert public_world(g, None)["fog"] == "2" * 4096


def test_contact_resolution_no_first_mover_advantage_and_final_tick_draw():
    g = game_without_ai()
    for s, home in enumerate(HOME):
        g.objects[1 + s].hp = 1
        g.spawn("heavy", 1 - s, home + 1).assign(dict(action="focus", target=1 + s, pos=home))
    g.observe()
    g.tick = g.limit - 1
    g.step()
    assert not any(u.kind == "hq" for u in g.objects.values())
    assert g.result["winner"] == -1 and "одновременно" in g.result["reason"]
    after = g.dump()
    g.step()
    assert after == g.dump()


def test_last_headquarters_and_priority_over_clock():
    g = game_without_ai()
    second = g.spawn("hq", 1, cell(45, 28))
    g.remove(g.objects[2])
    g.observe()
    g.step()
    assert not g.result
    second.hp = 1
    g.spawn("runner", 0, second.pos + 1)
    g.observe()
    g.tick = g.limit - 1
    g.step()
    assert g.result["winner"] == 0 and "штаб" in g.result["reason"]


def test_limit_tiebreak_and_score():
    for extra, winner in [(0, -1), (10, 0)]:
        g = game_without_ai()
        g.teams[0].stats["ore"] = extra
        g.tick = g.limit - 1
        g.step()
        assert g.result["winner"] == winner and "Очки" in g.result["reason"]


def test_thirty_six_units_through_one_tile_never_overlap():
    g = game_without_ai()
    for u in list(g.objects.values()):
        if u.kind != "hq":
            g.remove(u)
    g.board = replace(g.board, walls=frozenset(cell(32, y) for y in range(64) if y != 32))
    g.blocks = set(g.board.walls) | set(HOME)
    group = [g.spawn("runner", 0, cell(19 + i % 6, 29 + i // 6)) for i in range(36)]
    g.observe()
    assert command(g, "move", [u.id for u in group], at=[44, 32])[0]
    assert len({u.order["pos"] for u in group}) == 36
    for _ in range(600):
        g.step()
        assert len({u.pos for u in group}) == 36
    assert all(u.pos % 64 > 32 and not u.order for u in group)
    assert g.stops == 0


def test_occupied_target_and_queue_then_hold():
    g = game_without_ai()
    assert command(g, "move", [4], at=[6, 32])[0]
    assert command(g, "move", [4], at=[10, 32], append=True)[0]
    assert command(g, "hold", [4], append=True)[0]
    advance(g, 8)
    assert g.objects[4].pos == cell(10, 32)
    assert g.objects[4].order["action"] == "hold"
    assert command(g, "stop", [4])[0]
    assert not g.objects[4].order


def test_damage_cooldown_support_and_upgrades():
    g = game_without_ai()
    g.tick = g.truce_until
    a = g.spawn("guard", 0, cell(20, 20))
    b = g.spawn("runner", 1, cell(21, 20))
    m = g.spawn("medic", 0, cell(18, 21))
    g.teams[0].upgrades = ["armor", "power"]
    g.observe()
    g.step()
    assert a.hp == a.max_hp - 4
    assert b.hp == b.max_hp - 14
    g.step()
    assert b.hp == b.max_hp - 14
    assert a.hp == a.max_hp and m.hit_pos == a.pos


@pytest.mark.parametrize(
    "invalid",
    [
        {"scenario": 1, "mode": "play"},
        {"hz": 9},
        {"hz": 21},
        {"map": "bad"},
        {"seed": -1},
    ],
)
def test_invalid_options(invalid):
    with pytest.raises(ValidationError):
        Game(invalid)


def test_squad_tradeoff_under_supply_and_budget_limits():
    def survivors(guards):
        g = game_without_ai()
        g.tick = g.truce_until
        for u in list(g.objects.values()):
            if u.kind != "hq":
                g.remove(u)
        for side, kind, n in [(0, "guard", guards), (1, "heavy", 2)]:
            for k in range(n):
                y = 20 + (k + 1) // 2 * (-1 if k % 2 else 1)
                g.spawn(kind, side, cell(19 + 2 * side, y))
        g.observe()
        advance(g, 60)
        return [sum(u.fighter for u in g.own(s)) for s in [0, 1]]

    # Four supply slots versus a budget of 200 combined resources per side.
    assert survivors(4)[0] == 0 and survivors(4)[1] > 0
    assert survivors(5)[0] > 0 and survivors(5)[1] == 0


@pytest.mark.parametrize("rate", [10, 15, 20])
def test_configured_tick_rate_preserves_seconds(rate):
    g = Game(dict(hz=rate))
    assert command(g, "train", [1], product="worker")[0]
    for _ in range(PRODUCTS["worker"].seconds * rate - 1):
        g.step()
    assert g.teams[0].stats["produced"] == 0
    g.step()
    assert g.teams[0].stats["produced"] == 1
