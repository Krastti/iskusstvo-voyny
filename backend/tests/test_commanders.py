import pytest

from app.brain import Commander
from app.model import public_world
from app.simulation import Game
from app.terrain import HOME


@pytest.mark.parametrize("case", range(1, 7))
def test_appendix_a(case):
    g = Game(dict(mode="watch", seed=2026, scenario=case))
    starts = {u.id: u.pos for u in g.objects.values()}
    assert all(u.hp == u.max_hp and u.kind == "guard" for u in g.objects.values() if u.unit)
    g.step()
    assert g.tick <= g.hz and all(r["ok"] and r["tick"] == 0 for r in g.log)
    if case in (1, 2):
        spark = case - 1
        assert g.teams[spark].goal == "Наступление"
        assert g.teams[1 - spark].goal == "Укрепление"
        for u in g.objects.values():
            if u.kind == "guard" and u.side == spark:
                assert u.pos != starts[u.id]
                assert u.order["pos"] == HOME[1 - spark]  # fog hides the enemy occupied cell
            if u.kind == "guard" and u.side != spark:
                assert u.pos == starts[u.id] and not u.order
            if u.kind == "hq" and u.side != spark:
                assert u.queue[0]["product"] == "fortify" and g.teams[u.side].ore == 0
        return
    expected = {3: "Обход", 4: "Отступление", 5: "Наступление", 6: "Защита базы"}[case]
    assert expected == g.teams[0].goal
    first = next(e["data"] for e in g.log if e["side"] == 0)
    assert len(first["ids"]) == (2 if case in (3, 4) else 3)
    assert first["at"] == {3: [31, 43], 4: [6, 32], 5: [57, 32], 6: [9, 32]}[case]
    assert all(g.objects[uid].pos != starts[uid] or g.objects[uid].last_hit == 0 for uid in first["ids"])
    assert any(expected in e["text"] and "Utility AI" in e["text"] for e in g.events)


def test_same_visible_information_same_orders_and_avoid_failed_mine():
    g = Game(dict(mode="watch", opponent="spark"))

    def decide():
        return Commander(public_world(g, 0), 0, "bastion", {"blocked": {"3": 100}}, g.rng).strategy()

    initial = decide()
    g.teams[1].ore += 3000
    g.objects[5].pos += 30
    g.observe()
    assert initial == decide()
    gathers = [x["target"] for x in initial[0] if x["action"] == "interact"]
    assert gathers and 3 not in gathers


def test_plan_changes_after_scouting_an_intruder():
    g = Game(dict(mode="watch", scenario=5))
    g.step()
    assert g.teams[0].goal == "Наступление"
    g.objects[5].pos = HOME[0] + 3
    g.observe()
    for _ in range(g.hz):
        g.step()
    assert g.teams[0].goal == "Защита базы"
    assert any("Наступление → Защита базы" in n["text"] for n in g.events)


def test_bastion_waits_during_fortification_instead_of_immediately_rushing():
    g = Game(dict(mode="watch", seed=17, opponent="bastion"))
    guard = next(u for u in g.own(1) if u.kind == "guard")
    start = guard.pos
    for _ in range(28 * g.hz):
        g.step()
        assert guard.pos == start
    assert "fortify" in g.teams[1].upgrades
    assert all("→ Наступление" not in e["text"] for e in g.events if e["side"] == 1)
