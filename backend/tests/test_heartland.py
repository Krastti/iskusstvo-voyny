"""Public orders and conserved stocks on the actual generated game boards."""
from dataclasses import replace
import json

import pytest

from app.balance import BASE_SLOTS, DEPOSITS, HELI_RADIUS, MINING, MODERN_PRODUCTS, REPAIR_HP
from app.field import contacts, resolve_contacts
from app.frontier import candidate, flood, frontier, validate
from app.grid import bit, grid
from app.heartland import DELIVERY_SPREAD, STOCK_SPREAD, opening_budget, routes
from app.market import control, plaza
from app.model import public_world
from app.shipping import coast, landings
from app.simulation import Game
from app.storage import Store


def human(layout="duel", seed=42):
    game = Game(dict(map="frontier", seed=seed, layout=layout))
    for team in game.teams:
        team.profile = "human"
    return game


def advance(game, count):
    for _ in range(count):
        game.step()
    assert not game.result


@pytest.mark.parametrize("layout,size,players", [("duel", 80, 2), ("ffa", 128, 4), ("teams", 128, 4),
                                                  ("eight", 256, 8), ("pairs", 256, 8)])
@pytest.mark.parametrize("seed", [17, 42, 91])
def test_stock_area_real_round_trip_and_team_approaches(layout, size, players, seed):
    board = frontier(seed, layout)
    geo = grid(size)
    assert board.size == size and len(board.homes) == players
    assert board == candidate(seed, board.attempt, layout)
    budgets = opening_budget(board)
    for k in DEPOSITS:
        amounts = [s[k] for s, _ in budgets]
        times = [t[k] for _, t in budgets]
        assert max(amounts) <= min(amounts) * (1 + STOCK_SPREAD) and min(amounts) > 0
        assert max(times) - min(times) <= DELIVERY_SPREAD + 1e-6
    assert {"ore", "wood", "gold", "oil", "crystal"} <= {k for k, p, _ in board.nodes if p in board.heart}
    blocked = board.walls | set(board.homes) | {p for _, p, _ in board.nodes}
    reached = flood(geo, board.homes[0], blocked)
    for k in (*DEPOSITS, "oil"):
        faces = {q for kind, p, _ in board.nodes if kind == k and p in board.heart
                 for q in geo.adj[p] if q in reached}
        assert len(faces) >= 2 and geo.dist(min(faces), board.post) > 3
    if players == 8:
        assert board.sea and board.islands and not set(board.sea) & set(board.islands)
        assert not set(board.sea) - board.walls
        assert flood(geo, 0, set(range(geo.count)) - set(board.sea)) == set(board.sea)
        assert len(set(board.sea).intersection(board.bridges)) == 0
        for r in routes(board, reached):
            assert r["partner"] < 116 and r["center"] < 157 and r["coast"] < 39
        for p in board.islands:
            assert p not in reached and p not in blocked


def test_reject_imbalanced_total_even_if_distance_and_nearest_tile_unchanged():
    b = frontier(42)
    geo = grid(b.size)
    veins = sorted((p for k, p, _ in b.nodes if k == "ore"), key=lambda p: geo.dist(p, b.homes[0]))
    assert geo.dist(veins[1], b.homes[0]) <= 12
    rich = replace(b, nodes=tuple((k, p, stock + 300 if p == veins[1] else stock) for k, p, stock in b.nodes))
    assert not validate(rich) and validate(b)


def test_opening_production_does_not_depend_on_the_locked_wallets():
    g = human()
    team = g.teams[0]
    hq, _, worker, other = g.own(0)[:4]
    assert team.crystal == team.gold == 0
    assert team.wood >= MODERN_PRODUCTS["factory"].wood
    assert g.issue(0, "worker", dict(action="train", product="worker", ids=[hq.id]))[0]
    position = hq.pos - 3
    build = dict(action="build", ids=[worker.id, other.id], product="factory", at=list(g.geo.point(position)))
    assert not g.issue(0, "advanced", dict(build, product="academy"))[0]
    assert g.issue(0, "factory", build)[0]
    advance(g, 33 * g.hz)
    factory, = [u for u in g.own(0) if u.kind == "factory"]
    assert not factory.remaining
    assert g.issue(0, "basic", dict(action="train", product="guard", ids=[factory.id]))[0]
    assert team.capacity(g.own(0)) == (2, BASE_SLOTS)
    assert team.crystal == team.gold == 0


@pytest.mark.parametrize("resource,tech", list(MINING.items()))
def test_study_independently_unlocks_harvest_and_trade(resource, tech):
    g = human()
    team = g.teams[0]
    hq, guard, worker = g.own(0)[:3]
    target = min((obj for obj in g.resources.values() if obj.kind == resource),
                 key=lambda u: g.geo.dist(u.pos, hq.pos))
    g.tick = g.truce_until
    guard.pos = g.board.post
    g.observe()
    advance(g, 8 * g.hz)
    harvest = dict(action="interact", target=target.id, ids=[worker.id])
    deal = dict(action="exchange", product=resource, ids=[hq.id])
    for name, order in (("harvest", harvest), ("deal", deal)):
        ok, why = g.issue(0, name, order)
        assert not ok and MODERN_PRODUCTS[tech].label in why
    assert not worker.order and not team.gold and not team.crystal
    yard = g.spawn("yard", 0, hq.pos - 2)
    research = dict(action="research", product=tech, ids=[yard.id])
    assert not g.issue(0, "wrong", dict(research, ids=[hq.id]))[0]
    assert g.issue(0, "study", research)[0]
    advance(g, MODERN_PRODUCTS[tech].seconds * g.hz)
    assert team.upgrades == [tech] and not team.gold and not team.crystal
    assert g.issue(0, "collect", harvest)[0]
    assert g.issue(0, "exchange", deal)[0]
    assert getattr(team, resource) > 0


def test_cap_queue_barracks_loss_elite_and_worker_exception():
    g = human()
    t = g.teams[0]
    hq = g.own(0)[0]
    t.ore = t.crystal = t.gold = t.wood = 500
    t.upgrades.append("gemcraft")
    site = g.spawn("factory", 0, hq.pos - 3)
    train = dict(action="train", ids=[site.id], product="heavy")
    assert not g.issue(0, "locked", train)[0]
    t.upgrades.append("goldcraft")
    for i in range(2):
        assert g.issue(0, str(i), train)[0]
    assert t.gold == 500 - 2 * MODERN_PRODUCTS["heavy"].gold
    assert not g.issue(0, "full", train)[0]
    hud = g.state()["teams"][0]
    assert (hud["reserved"], hud["pop"], hud["cap"]) == (6, 7, 8)
    assert g.issue(0, "cancel", dict(action="cancel", ids=[site.id]))[0]
    assert g.state()["teams"][0]["reserved"] == 3
    barracks = g.spawn("barracks", 0, hq.pos + 3)
    assert g.issue(0, "again", train)[0] and g.issue(0, "more", train)[0]
    g.remove(barracks)
    assert t.capacity(g.own(0)) == (10, 8)
    assert not g.issue(0, "blocked", dict(train, product="scout"))[0]
    assert g.issue(0, "civilian", dict(train, ids=[hq.id], product="worker"))[0]
    advance(g, 160 * g.hz)
    assert len([u for u in g.own(0) if u.kind == "heavy"]) == 3
    assert t.capacity(g.own(0)) == (10, 8)
    assert g.state()["teams"][0]["reserved"] == 0


def test_repairs_pause_are_capped_and_bill_only_actual_work():
    g = human()
    t = g.teams[0]
    hq = g.own(0)[0]
    workers = [u for u in g.own(0) if u.kind == "worker"]
    for u, p in zip(workers, g.geo.adj[hq.pos], strict=True):
        u.pos = p
    resolve_contacts(g, {hq.id: -11})
    order = dict(action="interact", ids=[u.id for u in workers], target=hq.id)
    assert g.issue(0, "repair", order)[0]
    before = t.wood
    advance(g, 3 * g.hz)
    assert t.wood == before and hq.hp == hq.max_hp - 11
    advance(g, g.hz)
    assert t.wood == before - 1 and hq.hp == hq.max_hp - 11 + REPAIR_HP
    advance(g, g.hz)
    assert t.wood == before - 2 and hq.hp == hq.max_hp
    resolve_contacts(g, {hq.id: -4})
    assert g.issue(0, "resume", order)[0]
    advance(g, 5 * g.hz)
    assert t.wood == before - 2 and hq.hp == hq.max_hp
    assert not g.issue(0, "whole", order)[0]


def test_tower_limit_occlusion_truce_and_discovery():
    g = human("pairs")
    # Two isolated free cells across a single ridge, far from existing sight.
    a, b = next((p, q) for ridge in g.ridges for p in g.geo.adj[ridge] for q in g.geo.adj[ridge]
                if g.geo.dist(p, q) == 2 and p + q == 2 * ridge
                and p not in g.blocks and q not in g.blocks and not any(g.eyes[0] & bit(r) for r in g.geo.adj[p]))
    tower = g.spawn("tower", 0, a)
    target = g.spawn("guard", 2, b)
    g.observe()
    assert not g.eyes[0] & bit(b)
    near = next(p for p in g.geo.adj[a] if p not in g.blocks)
    target.pos = near
    g.observe()
    assert g.eyes[0] & bit(near) and g.eyes[0] == g.eyes[1]
    assert target.id not in contacts(g)[1]
    g.tick = g.truce_until
    changes = contacts(g)[1]
    assert changes[target.id] < 0 and tower.hit_pos == near
    g.remove(target)
    g.remove(tower)
    g.observe()
    assert not g.eyes[0] & bit(near)
    assert g.teams[0].explored & bit(near)


@pytest.mark.parametrize("layout", ["pairs", "eight"])
def test_eight_alliances_visibility_autonomy_post_and_victory(layout, tmp_path):
    g = human(layout)
    assert g.alliances == ([0,0,1,1,2,2,3,3] if layout == "pairs" else list(range(8)))
    unit = g.own(1)[1]
    unit.pos = g.board.post
    g.tick = 300 * g.hz
    g.observe()
    for _ in range(8 * g.hz):
        control(g)
    allied = layout == "pairs"
    assert plaza(g, 0)["ours"] == allied
    assert bool(g.eyes[0] & bit(unit.pos)) == allied
    assert g.state()["teams"][1] is None
    other = g.own(0)[1]
    other.pos = unit.pos + 1
    g.observe()
    assert g.issue(0, "contact", dict(action="interact", ids=[other.id], target=unit.id))[0] != allied
    if allied:
        g.teams[0].crystal = 25
        g.teams[0].upgrades.append("gemcraft")
        assert g.issue(0, "hire", dict(action="hire", ids=[other.id]))[0]
        assert g.teams[1].ore == 155 and g.teams[1].capacity(g.own(1)) == (1, 8)
    g.observe()  # A normal simulation step observes after applying the hire.
    db = Store(tmp_path / "pairs.sqlite3")
    slot = db.save(g, "match", "Партия")
    db.close()
    db = Store(tmp_path / "pairs.sqlite3")
    loaded = db.load(slot)[1]
    db.close()
    assert loaded.dump() == g.dump()
    for side in range(1, 8):
        loaded.remove(loaded.own(side)[0])
    loaded.finish_if_needed()
    assert loaded.result["winner"] == 0
    assert (1 not in loaded.eliminated) == allied


def test_ship_save_passengers_same_sea_fog_and_return(tmp_path):
    g = human("pairs")
    side, other = g.teams[:2]
    hq, *passengers = g.own(0)
    shore = sorted({q for p in g.sea for q in g.geo.adj[p] if coast(g, q) and q not in g.blocks
                    and q not in g.board.islands}, key=lambda p: g.geo.dist(p, hq.pos))
    dock = next(p for p in shore if len(landings(g, p, g.blocks, 6)) == 6)
    port = g.spawn("port", 0, dock)
    assert g.issue(0, "train", dict(action="train", product="ship", ids=[port.id]))[0]
    advance(g, MODERN_PRODUCTS["ship"].seconds * g.hz)
    cells = landings(g, dock, g.blocks, 5, fallback=True)
    for p, u in zip(cells, passengers, strict=True):
        u.pos = p
    g.observe()
    before = side.capacity(g.own(0))
    vessel = dict(action="sail", ids=[port.id, *(u.id for u in passengers)])
    assert not g.issue(0, "inland", dict(vessel, at=list(g.geo.point(hq.pos))))[0]
    assert port.ship_ready and all(u.id in g.actors for u in passengers)
    dest = next(p for p in reversed(shore) if len(landings(g, p, g.blocks, 5)) == 5)
    assert g.issue(0, "sail", dict(vessel, at=list(g.geo.point(dest))))[0]
    assert not port.ship_ready and not side.oil
    assert side.capacity(g.own(0)) == before and other.capacity(g.own(1)) == (1, 8)
    assert all(p in g.sea for p in side.ship["path"])
    assert all(u.id not in g.actors for u in passengers)
    assert public_world(g, 2)["teams"][0] is None
    advance(g, (side.ship["end"] - g.tick) // 2)
    path = tmp_path / "sea.sqlite3"
    db = Store(path)
    slot = db.save(g, "sea", "Море")
    db.close()
    db = Store(path)
    live = db.load(slot)[1]
    db.close()
    assert live.dump() == g.dump()
    advance(live, side.ship["end"] - g.tick)
    assert live.teams[0].ship["returning"] and not live.teams[0].ship["passengers"]
    positions = {live.actors[u.id].pos for u in passengers}
    assert len(positions) == len(passengers) and dest in positions and all(coast(live, p) for p in positions)
    advance(live, live.teams[0].ship["end"] - live.tick)
    assert live.actors[port.id].ship_ready and not live.teams[0].ship


def test_helicopter_outside_range_costs_nothing():
    g = human()
    team = g.teams[0]
    home = g.board.homes[0]
    pad = g.spawn("airfield", 0, home - 2)
    soldier = g.own(0)[1]
    team.oil = 8
    pos = pad.pos + HELI_RADIUS[g.board.size] + 1
    team.explored |= bit(pos)
    ok, reason = g.issue(0, "far", dict(action="transport", ids=[pad.id, soldier.id],
                                     at=list(g.geo.point(pos))))
    assert not ok and "радиуса" in reason
    assert team.oil == 8 and team.flight is None and soldier.id in g.actors


def test_legacy_save_preserves_the_old_prices_board_and_hiring():
    b = next(b for i in range(32) if validate(b := candidate(42, i, "duel", version=4)))
    g = Game(dict(map="frontier", seed=42), board=b)
    state = json.loads(g.dump())
    state["version"] = "local-5"
    for field in ("sea", "islands", "heart"):
        state["board"].pop(field)
    for t in state["teams"]:
        t.pop("modern")
        t.pop("ship")
    old = Game.restore(json.dumps(state))
    assert old.board == b and not old.teams[0].modern
    assert old.teams[0].prices["factory"].crystal == 20
    old.tick = 300 * old.hz
    old.own(0)[1].pos = old.board.post
    old.observe()
    for _ in range(8 * old.hz):
        control(old)
    hire = dict(action="hire", ids=[old.own(0)[0].id])
    assert not old.issue(0, "early", hire)[0]
    old.tick = 900 * old.hz
    assert old.issue(0, "old", hire)[0]


def test_isolated_tidal_pool_is_not_a_valid_port():
    board = frontier(1, "pairs")
    geo = grid(board.size)
    assert flood(geo, 0, set(range(geo.count)) - set(board.sea)) == set(board.sea)


def test_replay_does_not_reset_the_running_teams():
    game = Game(dict(mode="watch", seed=17, map="frontier"))
    advance(game, 90)
    before = game.dump()
    replayed = game.replay()
    assert game.dump() == before
    assert replayed.dump() == before
