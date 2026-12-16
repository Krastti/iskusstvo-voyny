"""Gameplay and public-observation contracts of the shared industrial council."""

from dataclasses import replace

import pytest

from app import balance as rules
from app.adaptive_brain import refusal
from app.brain import Commander, PROFILES
from app.model import public_world
from app.simulation import Game


def watch(seed=17, **options):
    return Game(dict(mode="watch", seed=seed, map="frontier", profiles=["echo", "swift"], **options))


def free(game, origin, distance=5):
    occupied = {u.pos for u in game.actors.values()}
    return next(p for p in game.geo.around(origin, distance) if p not in game.blocks and p not in occupied)


def ai(game, memory=None):
    team = game.teams[0]
    return Commander(public_world(game, 0, planning=True), 0, team.profile, memory or {}, game.rng)


def test_same_general_chooses_different_build_orders_in_ordinary_games():
    openings = set()
    for seed in (17, 5):
        game = watch(seed)
        while game.tick < 110 * game.hz:
            game.step()
        assert all(r["ok"] for r in game.log)
        decisions = [r["data"] for r in game.log if r["side"] == 0]
        first = lambda action: next(o["product"] for o in decisions if o["action"] == action)
        openings.add((first("build"), first("research")))
        assert any("Utility AI" in e["text"] and "центр" in e["text"] for e in game.events)
    assert openings == {("yard", "gemcraft"), ("factory", "goldcraft")}


def test_every_profile_can_replan_without_foreknowledge_or_double_assignments():
    assert len(PROFILES) == 10
    game = watch()
    for profile in PROFILES:
        game.teams[0].profile = profile
        before = game.plans()[0]
        game.teams[1].ore += 1000
        game.teams[1].upgrades.append("tools")
        assert game.plans()[0] == before
        orders, memory = before[:2]
        actors = [uid for order in orders for uid in order["ids"]]
        assert len(actors) == len(set(actors))
        assert len(memory["budget"]) == len(rules.RESOURCES) and 1 <= len(memory["plan"]) <= 3
        assert all(amount >= 0 for amount in memory["budget"])


def test_plans_from_prerequisites_and_spends_only_once():
    game = watch()
    council = ai(game)
    council.strategy()
    assert council.chain("mine") == ["yard", "gemcraft", "mining", "mine"]
    assert council.chain("hq") == ["yard", "gemcraft", "charter", "hq"]
    team = game.teams[0]
    team.ore = team.prices["yard"].ore
    game.step()
    assert all(r["ok"] for r in game.log)
    orders = [r["data"] for r in game.log if r["side"] == 0]
    assert [o["product"] for o in orders if "product" in o] == ["worker"]


def test_staggered_council_wakes_on_threat_depletion_and_refusal():
    game = watch()
    game.step()
    assert game.plans() == {}
    game.tick = game.hz // 2
    assert set(game.plans()) == {1}
    game.tick = game.hz
    assert game.plans() == {}
    enemy = next(u for u in game.own(1) if u.kind == "guard")
    enemy.pos = free(game, game.board.homes[0])
    game.observe()
    assert game.plans()[0][2] == "Оборона штаба"
    enemy.pos = free(game, game.board.homes[1])
    game.observe()
    team = game.teams[0]
    uid = team.memory["gathering"][0]
    team.nodes[uid] = 0
    orders, memory = game.plans()[0][:2]
    assert "истощён" in memory["status"]
    assert not any(o.get("target") == int(uid) for o in orders)
    team.nodes[uid] = 5
    game.tick += 1
    assert not game.plans()
    refusal(team.memory, {"action": "interact", "target": int(uid)}, "Нет пути", game.tick, game.hz)
    orders, memory = game.plans()[0][:2]
    assert "Нет пути" in memory["status"] and uid in memory["blocked"]
    assert not any(o.get("target") == int(uid) for o in orders)


def test_workers_switch_from_surplus_and_resume_interrupted_delivery():
    game = watch()
    team = game.teams[0]
    team.ore, team.wood = 0, 1000
    wood = next(u for u in public_world(game, 0)["entities"]
                if u["kind"] == "wood" and u["hp"])
    workers = [u for u in game.own(0) if u.kind == "worker"]
    workers[0].assign(dict(action="gather", target=wood["id"], pos=game.geo.cell(*wood["pos"])))
    workers[1].cargo = dict(kind="wood", amount=7)
    game.step()
    assert workers[0].order["action"] == "gather"
    assert game.objects[workers[0].order["target"]].kind == "ore"
    assert workers[1].order["action"] == "deliver"
    assert all(r["ok"] for r in game.log)


def test_unfavourable_encounter_leaves_a_regroup_window():
    game = watch()
    game.tick = game.truce_until
    for _ in range(3):
        game.spawn("guard", 0, free(game, game.board.homes[0]))
    game.observe()
    game.teams[0].stats["lost"] = 2
    _, mem, goal, reason, _ = ai(game, {"losses": 0}).strategy()
    assert goal == "Отход из центра" and "потери" in reason
    game.tick += game.hz * 10
    assert ai(game, mem).strategy()[2] == goal
    game.tick += game.hz * 35
    assert ai(game, mem).strategy()[2] != goal


def test_rechecks_changed_crossings_after_a_snapshot():
    game = watch(42)
    game.step()
    game.tick = game.next_weather
    game.step()
    assert game.world_event["phase"] == "warning"
    loaded = Game.restore(game.dump())
    for board in (game, loaded):
        board.tick = board.world_event["tick"]
        board.step()
        assert board.terrain_revision == 1
        for _ in board.teams:
            board.step()
        for side, team in enumerate(board.teams):
            assert team.memory["terrainRevision"] == 1
            assert any(e["side"] == side and "изменились переправы" in e["text"] for e in board.events)
    assert game.dump() == loaded.dump()


@pytest.mark.parametrize("marked", [False, True])
def test_expensive_board_effect_conserves_charge_without_marked_structure(marked):
    game = watch()
    game.tick = 1000 * game.hz
    team = game.teams[0]
    silo = game.spawn("silo", 0, free(game, game.board.homes[0]))
    silo.charge = "sun"
    center = game.board.homes[0]
    rival = game.spawn("depot", 1, free(game, center, 7))
    game.spawn("runner", 1, free(game, rival.pos, 2))
    if marked:
        team.drone = dict(origin=center, pos=rival.pos, start=game.tick, end=game.tick + game.hz)
    game.observe()
    orders = [o for o in ai(game).strategy()[0] if o["action"] == "activate"]
    assert [o["at"] for o in orders] == ([list(game.geo.point(rival.pos))] if marked else [])
    game.remove(rival)
    game.observe()
    assert not any(o["action"] == "activate" for o in ai(game).strategy()[0])


def test_paired_trial_without_market_uses_only_public_terrain():
    original = watch(42)
    game = Game(original.options.model_dump(), board=replace(original.board, post=None))
    for tick in (0, 60 * game.hz, 130 * game.hz, 500 * game.hz):
        game.tick = tick
        game.step()
    assert game.teams[0].memory["walk"] and game.teams[0].goal
    assert not any(e["data"]["action"] in ("hire", "exchange") for e in game.log)


def test_public_weather_does_not_schedule_all_eight_councils_on_one_tick():
    game = Game(dict(mode="watch", layout="pairs", seed=42))
    game.terrain_revision += 1
    for tick in range(1, len(game.teams) + 1):
        game.tick = tick
        assert [s for s, t in enumerate(game.teams) if game.planning_due(s, t)] == [tick % 8]


def test_coastal_expansion_when_a_useful_port_would_be_out_of_range():
    game = Game(dict(mode="watch", layout="pairs", seed=42))
    team = game.teams[0]
    for k in rules.RESOURCES:
        setattr(team, k, 300)
    team.upgrades.extend(["gemcraft", "goldcraft", "charter"])
    game.tick = 180 * game.hz
    home = game.board.homes[0]
    shore = min((p for p in game.geo.around(home, 36) if p not in game.blocks
                 and any(q in game.sea for q in game.geo.adj[p])
                 and game.geo.route(home, p, game.blocks) is not None),
                key=lambda p: game.geo.dist(home, p))
    game.spawn("scout", 0, shore)
    for kind in ("factory", "yard"):
        game.spawn(kind, 0, free(game, home))
    game.observe()
    council = ai(game)
    # Isolate the land planner from the variable sea-journey comparison.
    council.plan_navies = lambda: setattr(council, "naval", (shore, game.board.homes[1]))
    orders = council.strategy()[0]
    site, why = council.expansion_site
    assert site == shore and "порт" in why and not council.in_district(site)
    order = next(o for o in orders if o.get("product") == "hq")
    assert game.issue(0, "expansion", order)[0]
    assert game.geo.square_distance(game.geo.cell(*order["at"]), shore) <= team.build_radius(game.board.size)**2


@pytest.mark.parametrize("existing", [False, True])
def test_ally_can_complete_new_headquarters_after_losing_its_last_one(existing):
    game = Game(dict(mode="watch", layout="teams", seed=42))
    team = game.teams[0]
    team.upgrades.extend(["gemcraft", "charter"])
    team.ore = team.crystal = team.wood = 0 if existing else 300
    home = game.board.homes[0]
    game.remove(next(u for u in game.own(0) if u.kind == "hq"))
    if existing:
        old_site = game.spawn("hq", 0, free(game, home), building=True)
    game.observe()
    game.finish_if_needed()
    assert 0 not in game.eliminated and any(u.kind == "hq" for u in game.own(2))
    orders, _, goal, reason, _ = game.plans()[0]
    assert goal == "Восстановление штаба"
    assert len(orders) == 1
    order = orders[0]
    if existing:
        assert order["action"] == "interact" and order["target"] == old_site.id
        assert "достраиваю" in reason
    else:
        assert order["action"] == "build" and order["product"] == "hq"
        assert "союзник" in reason
    game.step()
    [base] = [u for u in game.own(0) if u.kind == "hq"]
    assert base.remaining and (not existing or base == old_site)
    deadline = 100 * game.hz
    while base.remaining and not game.result and game.tick < deadline:
        game.step()
    assert base.id in game.actors and not base.remaining
    assert all(r["ok"] for r in game.log if r["side"] == 0)
    assert sum(r["side"] == 0 and r["data"].get("product") == "hq" for r in game.log) == (not existing)


def test_temporarily_disabled_headquarters_is_not_replaced():
    game = watch()
    team = game.teams[0]
    team.upgrades.extend(["gemcraft", "charter"])
    team.ore = team.crystal = team.wood = 300
    base = next(u for u in game.own(0) if u.kind == "hq")
    base.offline = 30 * game.hz
    orders, _, _, reason, _ = game.plans()[0]
    assert orders == [] and "возвращения" in reason
