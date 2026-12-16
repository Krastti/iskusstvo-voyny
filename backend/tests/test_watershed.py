"""Contracts introduced by the watershed generator and local-3 economy."""

import json

import pytest

from app.balance import DEPOSITS, HARVEST_SECONDS, PACK, PRODUCTS, REGROW_SECONDS, TREE_YIELDS
from app.economy import regrow
from app.frontier import frontier, opening
from app.grid import grid
from app.simulation import Game
from app.storage import Store


@pytest.mark.parametrize("layout", ["duel", "teams", "ffa"])
@pytest.mark.parametrize("seed", [1, 17, 91])
def test_watershed_crossings_seams_and_opening_costs(seed, layout):
    b = frontier(seed, layout)
    geo = grid(b.size)
    assert b.version >= 2 and (b.lakes or b.river)
    assert not (set(b.river) & set(b.lakes))
    assert set(b.bridges) <= set(b.river)
    assert (set(b.river) - set(b.bridges)) | set(b.lakes) <= b.walls
    assert set(b.crossings) <= set(b.bridges)
    assert not b.walls.intersection(b.bridges)
    sources = {p: k for k, p, _ in b.nodes}
    blocked = b.walls | set(b.homes) | sources.keys()
    for p, k in sources.items():
        if k in ("ore", "gold"):
            assert any(sources.get(q) == k for q in geo.adj[p])
    assert set(map(geo.mirror, b.walls)) != b.walls
    assert {geo.mirror(p) for p in sources} != sources.keys()
    assert {geo.mirror(p) for p in b.homes} != set(b.homes)
    if b.geography == "lakes":
        assert b.lakes and not (b.river or b.bridges or b.crossings)
        assert geo.route(*b.homes[:2], blocked, adjacent=True)
    else:
        assert b.river and b.bridges and b.crossings
        # River is a single component from one edge to its opposite; remove
        # crossings and there must be no alternative path across the water.
        river = set(b.river)
        visit, seen = [b.river[0]], {b.river[0]}
        for p in visit:
            for q in geo.adj[p]:
                if q in river and q not in seen:
                    visit.append(q)
                    seen.add(q)
        assert seen == river
        axis = {p % b.size if b.transposed else p // b.size for p in river}
        assert axis == set(range(b.size))
        left, right = b.homes[:2]
        path = geo.route(left, right, blocked, adjacent=True)
        assert path and set(path).intersection(b.bridges)
        assert geo.route(left, right, blocked | set(b.bridges), adjacent=True) is None
    costs = [opening(geo, h, blocked, sources) for h in b.homes]
    for k in DEPOSITS:
        distances = [c[k] for c in costs]
        assert max(distances) <= 10 and max(distances) - min(distances) <= 1
    assert max(c["exit"] for c in costs) <= 18


def stand():
    g = Game(dict(seed=42, map="frontier"))
    g.teams[1].profile = "human"
    tree = next(
        obj for obj in g.resources.values()
        if obj.kind == "wood" and g.geo.dist(obj.pos, g.board.homes[0]) <= 9
        and sum(q in g.resources for q in g.geo.adj[obj.pos]) == 2
    )
    workers = [u for u in g.own(0) if u.kind == "worker"][:2]
    free = [p for p in g.geo.adj[tree.pos] if p not in g.blocks]
    for u, p in zip(workers, free, strict=True):
        u.pos = p
    g.observe()
    return g, tree, workers


@pytest.mark.parametrize("tools", [False, True])
def test_five_successful_loads_per_tree_and_no_sixth_even_on_same_tick(tools):
    g, tree, workers = stand()
    if tools:
        g.teams[0].upgrades.append("tools")
    assert g.issue(0, "gather", dict(action="interact", ids=[u.id for u in workers], target=tree.id))[0]
    for _ in range(HARVEST_SECONDS * g.hz - 1):
        g.step()
    assert tree.hp == 5
    g.step()
    assert tree.hp == 3 and all(u.cargo["kind"] == "wood" for u in workers)
    for i in range(2):
        for u in workers:
            u.cargo.clear()
            u.work = HARVEST_SECONDS * g.hz - 1
        g.step()
        assert tree.hp == max(0, 1 - 2 * i)
    assert sum(bool(u.cargo) for u in workers) == 1
    assert tree.pos not in g.blocks
    assert tree.id not in {e["id"] for e in g.state()["entities"]}
    assert not g.issue(0, "empty", dict(action="interact", ids=[workers[0].id], target=tree.id))[0]
    due = g.saplings[str(tree.id)]
    g = Game.restore(g.dump())
    tree = g.objects[tree.id]
    assert due == g.tick - 1 + REGROW_SECONDS * g.hz
    # Keep both workers clear: one may otherwise step onto the fresh stump.
    for worker in workers:
        g.objects[worker.id].assign({})
    g.tick = due - 1
    regrow(g)
    assert not tree.hp
    g.step()
    g.step()
    assert tree.hp == TREE_YIELDS and tree.pos in g.blocks


@pytest.mark.parametrize("block", ["unit", "building", "only-one"])
def test_no_growth_on_an_occupied_cell_or_with_one_neighbour(block):
    g, tree, workers = stand()
    tree.hp = 0
    g.blocks.remove(tree.pos)
    g.saplings[str(tree.id)] = 0
    if block == "unit":
        workers[1].pos = tree.pos
    elif block == "building":
        g.spawn("depot", 0, tree.pos)
    else:
        adjacent = next(g.resources[p] for p in g.geo.adj[tree.pos] if p in g.resources)
        g.remove(adjacent)
    regrow(g)
    assert not tree.hp and str(tree.id) in g.saplings


def test_fog_holds_tree_memory_until_seen_again():
    g, tree, workers = stand()
    old = next(e for e in g.state()["entities"] if e["id"] == tree.id)
    for u in g.own(0):
        u.pos = g.board.homes[1]
    g.observe()
    assert g.state()["fog"][tree.pos] == "1"
    tree.hp = 0
    g.blocks.remove(tree.pos)
    g.observe()
    assert tree.pos in g.known_blocks(0)
    assert old == next(e for e in g.state()["entities"] if e["id"] == tree.id)
    workers[0].pos = tree.pos - 1
    g.observe()
    assert tree.pos not in g.known_blocks(0)
    assert all(e["id"] != tree.id for e in g.state()["entities"])


@pytest.mark.parametrize(("resource", "upgrade"), [("gold", "carts"), ("wood", "carpentry")])
def test_actual_harvest_delivery_research_cancellation_and_restore(resource, upgrade, tmp_path):
    g, _, workers = stand()
    team = g.teams[0]
    team.wood = 0
    if resource == "gold":
        team.upgrades.append("goldcraft")
    node = min((o for o in g.resources.values() if o.kind == resource),
               key=lambda o: g.geo.dist(o.pos, g.board.homes[0]))
    order = dict(action="research", product=upgrade, ids=[1])
    cost = getattr(PRODUCTS[upgrade], resource)
    assert not g.issue(0, "poor", order)[0]
    assert g.issue(0, "gather", dict(action="interact", ids=[workers[0].id], target=node.id))[0]
    for _ in range(200 * g.hz):
        g.step()
        if getattr(team, resource) >= cost:
            break
    assert team.stats[resource] == getattr(team, resource) == cost
    assert cost > PACK and g.issue(0, "paid", order)[0]
    assert getattr(team, resource) == 0
    assert g.issue(0, "cancel", dict(action="cancel", ids=[1]))[0]
    assert getattr(team, resource) == cost
    assert g.issue(0, "again", order)[0]
    db = Store(tmp_path / "restart.sqlite3")
    slot = db.save(g, "new", name="Партия")
    db.close()
    db = Store(tmp_path / "restart.sqlite3")
    _, restored = db.load(slot)
    db.close()
    assert restored.dump() == g.dump()
    for _ in range(PRODUCTS[upgrade].seconds * g.hz):
        restored.step()
        g.step()
    assert restored.dump() == g.dump()
    assert upgrade in restored.teams[0].upgrades
    assert not restored.issue(0, "duplicate", order)[0]


@pytest.mark.parametrize("speed", [1, 4])
@pytest.mark.parametrize("hz", [10, 20])
def test_truce_both_commands_and_passive_damage_until_two_minutes(speed, hz):
    g = Game(dict(seed=17, map="frontier", hz=hz))
    g.teams[1].profile = "human"
    g.speed = speed
    a, b = g.own(0)[1], g.own(1)[1]
    b.pos = a.pos + 1
    g.observe()
    g.tick = 119 * hz
    for side, actor, target in [(0, a, b), (1, b, a)]:
        cmd = dict(action="interact", target=target.id, ids=[actor.id])
        assert not g.issue(side, "before", cmd)[0]
        assert not g.issue(side, "queued", dict(cmd, append=True))[0]
        assert not g.issue(side, "advance", dict(action="advance", ids=[actor.id],
                                                 at=list(g.geo.point(target.pos))))[0]
    for _ in range(hz):
        g.step()
    assert g.tick == g.truce_until == 120 * hz and not g.truce
    assert a.hp == a.max_hp and b.hp == b.max_hp
    assert g.issue(0, "now", dict(action="interact", ids=[a.id], target=b.id))[0]
    g.step()
    assert a.hp < a.max_hp and b.hp < b.max_hp


def test_speed_only_controls_wall_time_and_ai_uses_both_new_resources():
    # The original economy gives every side both upgrades before minute 3.
    from app.frontier import candidate, validate
    board = next(b for i in range(32) if validate(b := candidate(42, i, "duel", version=4)))
    a, b = [Game(dict(mode="watch", seed=42, map="frontier"), board=board) for _ in range(2)]
    a.speed = 1
    b.speed = 8
    for _ in range(180 * a.hz):
        a.step()
        b.step()
    assert not [e for e in b.log if e["tick"] < b.truce_until and e["data"]["action"] == "advance"]
    assert all({"carts", "carpentry"} <= set(t.upgrades) for t in a.teams)
    assert all(e["ok"] for e in a.log)
    b.speed = 1
    assert a.dump() == b.dump()


def test_v2_snapshot_has_its_old_map_and_no_retroactive_truce(monkeypatch):
    # Simulate the missing fields of the previous format on a fixed map.
    g = Game()
    g.step()
    prior = json.loads(g.dump())
    for k in ("truce_until", "regrow_seconds", "saplings"):
        prior.pop(k)
    for k in ("river", "lakes", "bridges", "crossings"):
        prior["board"].pop(k)
    for team in prior["teams"]:
        for k in ("wood", "gold"):
            team.pop(k)
            team["stats"].pop(k)
    prior["version"] = "local-2"
    monkeypatch.setattr("app.simulation.generate", lambda *_: pytest.fail("regenerated"))
    restored = Game.restore(json.dumps(prior))
    assert restored.board == g.board and not restored.truce
    assert not restored.teams[0].gold and not restored.teams[0].wood
    restored.step()
    assert Game.restore(restored.dump()).dump() == restored.dump()


def test_depot_exchange_is_repeatable_atomic_and_not_scored_twice():
    g = Game(dict(map="frontier"))
    hq = g.own(0)[0]
    depot = g.spawn("depot", 0, hq.pos - 2)
    order = dict(action="trade", ids=[depot.id], product="gold")
    team = g.teams[0]
    team.gold = 28
    team.upgrades.extend(["gemcraft", "goldcraft"])
    crystal = team.crystal
    score = team.score(g.own(0))
    assert not g.issue(0, "fake", dict(order, product="ore"))[0]
    assert not g.issue(0, "wrong", dict(order, ids=[hq.id]))[0]
    assert g.issue(0, "first", order)[0]
    assert not g.issue(0, "first", order)[0]
    assert g.issue(0, "second", order)[0]
    assert not g.issue(0, "poor", order)[0]
    assert team.gold == 0 and team.crystal == crystal + 20
    assert score == team.score(g.own(0))


def test_diagonals_do_not_restore_a_tree_and_retry_survives_reload():
    game, tree, _ = stand()
    tree.hp = 0
    game.blocks.remove(tree.pos)
    game.saplings[str(tree.id)] = 0
    neighbour = next(game.resources[p] for p in game.geo.adj[tree.pos] if p in game.resources)
    game.remove(neighbour)
    n = game.geo.size
    diagonal = next(
        p for p in (tree.pos + n + 1, tree.pos + n - 1, tree.pos - n + 1, tree.pos - n - 1)
        if p not in game.blocks
    )
    game.spawn("wood", -1, diagonal, stock=TREE_YIELDS)
    regrow(game)
    assert not tree.hp and game.saplings[str(tree.id)] == game.hz
    game.spawn("wood", -1, neighbour.pos, stock=TREE_YIELDS)
    game.regrow_seconds = 42
    restored = Game.restore(game.dump())
    assert restored.regrow_seconds == 42
    for _ in range(restored.hz):
        restored.step()
    assert not restored.objects[tree.id].hp
    restored.step()
    assert restored.objects[tree.id].hp == TREE_YIELDS


def test_bridge_and_water_refuse_construction_without_charging():
    game = Game(dict(map="frontier", seed=17))
    worker = next(u for u in game.own(0) if u.kind == "worker")
    worker.pos = game.board.crossings[0]
    game.observe()
    wallet = (game.teams[0].ore, game.teams[0].crystal)
    water = min(set(game.board.river) - set(game.board.bridges),
                key=lambda p: game.geo.dist(worker.pos, p))
    for target, reason in [(worker.pos + 1, "переправе"), (water, "воде")]:
        order = dict(action="build", ids=[worker.id], product="tower", at=list(game.geo.point(target)))
        ok, message = game.issue(0, str(target), order)
        assert not ok and reason in message
        assert wallet == (game.teams[0].ore, game.teams[0].crystal)
