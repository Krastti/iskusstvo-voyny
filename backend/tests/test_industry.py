"""New-match economy; use the same validated orders as the browser and the bots."""
import json

import pytest

from app import balance
from app.field import magnitude
from app.model import public_world
from app.shipping import coast
from app.simulation import Game
from app.storage import Store


def match(layout="duel", *, hz=10, seed=42):
    game = Game(dict(mode="play", map="frontier", layout=layout, seed=seed, hz=hz))
    for team in game.teams:
        team.profile = "human"  # Isolate the economy from opposing decisions.
    owner = game.teams[0]
    owner.ore = owner.wood = owner.crystal = owner.gold = owner.oil = 1000
    return game


def command(game, actor, action, *, pos=None, **options):
    if pos is not None:
        options["at"] = list(game.geo.point(pos))
    return game.issue(actor.side, f"economy:{len(game.log)}", dict(action=action, ids=[actor.id], **options))


def wallet(team):
    return [getattr(team, k) for k in balance.RESOURCES]


def units(game, kind):
    return [u for u in game.own(0) if u.kind == kind]


def advance(game, count):
    for _ in range(count):
        game.step()


def build(game, worker, kind, site):
    ok, reason = command(game, worker, "build", product=kind, pos=site)
    assert ok, reason
    building = game.objects[worker.order["target"]]
    for _ in range((balance.PRODUCTS[kind].seconds + 20) * game.hz):
        game.step()
        if not building.remaining:
            return building
    pytest.fail(f"{kind}: worker could not finish the site")


def study(game, yard, product):
    ok, reason = command(game, yard, "research", product=product)
    assert ok, reason
    advance(game, game.teams[0].prices[product].seconds * game.hz)
    assert product in game.teams[0].upgrades


def roundtrip(game, tmp_path):
    path = tmp_path / "industry.sqlite3"
    db = Store(path)
    slot = db.save(game, "run", name="Шахта")
    db.close()
    db = Store(path)
    _, loaded = db.load(slot)
    db.close()
    assert loaded.dump() == game.dump()
    return loaded


@pytest.mark.parametrize("hz", [10, 20])
def test_mine_research_staffing_and_checkpoint(tmp_path, hz):
    g = match(hz=hz)
    t = g.teams[0]
    h = g.board.homes[0]
    miner, other = units(g, "worker")[:2]
    yard = build(g, miner, "yard", h - 3)
    assert not command(g, yard, "research", product="mining")[0]
    study(g, yard, "gemcraft")
    assert not command(g, miner, "build", product="mine", pos=h - 2*g.geo.size)[0]
    study(g, yard, "mining")
    mine = build(g, miner, "mine", h - 2*g.geo.size)
    advance(g, balance.MINE_PERIOD*g.hz)
    assert t.stats["ore"] == 0  # HQ grants are not mine deliveries.
    assert not command(g, other, "build", product="mine", pos=h - 1)[0]
    assert command(g, miner, "interact", target=mine.id)[0]
    assert not command(g, other, "interact", target=mine.id)[0]
    assert not other.order
    period = balance.MINE_PERIOD*g.hz
    advance(g, period-1)
    assert miner.work == period-1 and not t.stats["ore"]
    shown = next(i for i in g.state()["entities"] if i["id"] == miner.id)
    assert shown["mineId"] == mine.id and shown["mineTicks"] == miner.work
    assert "mineId" not in miner.show(hz, g.tick, None, False, g.geo.point)
    g = roundtrip(g, tmp_path)
    t, miner, mine, other = g.teams[0], g.actors[miner.id], g.actors[mine.id], g.actors[other.id]
    g.paused = True
    advance(g, 4)
    assert miner.work == period-1 and not t.stats["ore"]
    g.paused = False
    mine.offline = g.tick + 3
    advance(g, 3)
    assert miner.work == period-1 and not t.stats["ore"]
    before = t.ore
    g.step()
    assert t.ore - before == t.stats["ore"] == balance.MINE_YIELD
    assert command(g, miner, "stop")[0]
    advance(g, period+1)
    assert t.stats["ore"] == balance.MINE_YIELD
    assert command(g, other, "interact", target=mine.id)[0]
    assert command(g, other, "move", pos=other.pos)[0]
    assert command(g, miner, "interact", target=mine.id)[0]
    g.remove(mine)
    advance(g, period)
    assert not miner.order and t.stats["ore"] == balance.MINE_YIELD


def test_travel_ownership_and_no_duplicate_or_queued_staff():
    g = match("teams")
    h = g.board.homes[0]
    mine = g.spawn("mine", 0, h - 3)
    ally = g.spawn("mine", 2, h - 2)
    a, b = units(g, "worker")[:2]
    g.observe()
    assert not command(g, a, "interact", target=ally.id)[0]
    assert not g.issue(0, "two", dict(action="interact", target=mine.id, ids=[a.id,b.id]))[0]
    assert command(g, a, "hold")[0]
    assert not command(g, a, "interact", target=mine.id, append=True)[0]
    assert not a.pending
    assert command(g, a, "interact", target=mine.id)[0]
    g.step()
    assert not a.work and not command(g, b, "interact", target=mine.id)[0]
    g.remove(a)
    assert command(g, b, "interact", target=mine.id)[0]
    advance(g, (balance.MINE_PERIOD+12)*g.hz)
    assert g.teams[0].stats["ore"] >= balance.MINE_YIELD


@pytest.mark.parametrize("layout", ["duel", "teams", "pairs"])
def test_opening_fits_and_radius_research(layout):
    g = match(layout)
    h = g.board.homes[0]
    t = g.teams[0]
    worker = units(g, "worker")[0]
    assert g.state()["teams"][0]["buildRadius"] == 3
    assert not command(g, worker, "build", product="yard", pos=h-4)[0]
    yard = build(g, worker, "yard", h-3)
    build(g, worker, "factory", h-2*g.geo.size)
    assert not command(g, yard, "research", product="district2")[0]
    study(g, yard, "gemcraft")
    for idx, radius in enumerate((5, 8), 1):
        occupied = g.blocks | set(g.board.bridges) | {u.pos for u in g.actors.values()}
        site = max((p for p in g.geo.around(h, radius+4)
                    if t.build_radius(g.geo.size)**2 < g.geo.square_distance(h,p) <= radius**2
                    and p not in occupied and g.geo.preserves_access(p, g.blocks)),
                   key=lambda p: g.geo.square_distance(h,p))
        before = wallet(t)
        assert "зоны стройки" in command(g, worker, "build", product="tower", pos=site)[1]
        assert wallet(t) == before
        study(g, yard, f"district{idx}")
        assert g.state()["teams"][0]["buildRadius"] == radius
        assert command(g, worker, "build", product="tower", pos=site)[0]
        assert command(g, units(g, "tower")[-1], "cancel")[0]


def test_last_exit_must_stay_open():
    g = match()
    h = g.board.homes[0]
    for p in g.geo.adj[h][:-1]:
        g.spawn("tower", 0, p)
    g.observe()
    worker = units(g, "worker")[0]
    before = wallet(g.teams[0])
    assert "последний выход" in command(g, worker, "build", product="depot", pos=g.geo.adj[h][-1])[1]
    assert wallet(g.teams[0]) == before


def test_coastal_expansion_has_weaker_hq_and_its_own_radius(tmp_path):
    g = match("pairs")
    hq = units(g, "hq")[0]
    worker = units(g, "worker")[0]
    enemy = next(u for u in g.own(1) if u.kind == "guard")
    blocked = g.blocks | set(g.board.bridges) | {u.pos for u in g.actors.values()}
    # A distant beach, reached already: test placement rather than generation.
    shore, site, pos = next(
        (p, q, r) for p in g.geo.around(hq.pos, 85)
        if p not in blocked and coast(g,p) and g.geo.dist(p,hq.pos) > 10
        for q in g.geo.adj[p] if q not in blocked and g.geo.preserves_access(q, g.blocks)
        and g.geo.preserves_access(p, g.blocks | {q})
        for r in g.geo.adj[q] if r != p and r not in blocked
    )
    worker.pos = pos
    g.observe()
    assert not command(g, worker, "build", product="port", pos=shore)[0]
    assert not command(g, worker, "build", product="hq", pos=site)[0]
    g.teams[0].upgrades.extend(["gemcraft", "charter"])
    assert command(g, worker, "build", product="hq", pos=site)[0]
    annex = units(g, "hq")[-1]
    assert not command(g, worker, "build", product="port", pos=shore)[0]
    advance(g, balance.PRODUCTS["hq"].seconds*g.hz)
    assert annex.annex and annex.hp == annex.max_hp == balance.ANNEX_HP < hq.max_hp
    assert abs(magnitude(annex, enemy, g.teams)) < abs(magnitude(hq, enemy, g.teams))
    assert command(g, worker, "build", product="port", pos=shore)[0]
    study(g, hq, "fortify")
    assert annex.max_hp == balance.ANNEX_HP + balance.FORTRESS_HP < hq.max_hp
    assert abs(magnitude(annex, enemy, g.teams)) < abs(magnitude(hq, enemy, g.teams))
    g.remove(hq)
    g.observe()
    g = roundtrip(g, tmp_path)
    assert units(g, "hq")[0].annex and units(g, "hq")[0].max_hp == annex.max_hp


def test_only_current_friendly_board_mark_accepts_late_card():
    g = match("teams")
    h = g.board.homes[0]
    card = g.spawn("silo", 0, h - 3)
    card.charge = "sun"
    g.tick = g.truce_until
    t = g.teams[0]
    g.observe()
    before = wallet(t), t.sun_uses, t.capacity(g.own(0))
    mark = dict(pos=h, origin=h, start=g.tick, end=g.tick+5)
    g.teams[1].drone = mark
    g.teams[2].drone = dict(mark, end=g.tick)
    g.observe()
    assert not public_world(g, 0)["teams"][0]["marks"]
    assert not command(g, card, "activate", pos=h)[0]
    assert (wallet(t), t.sun_uses, t.capacity(g.own(0))) == before and card.charge == "sun"
    g.teams[2].drone = mark
    g.observe()
    assert public_world(g, 0)["teams"][0]["marks"]
    assert command(g, card, "activate", pos=h)[0]
    assert t.sun_uses == 1 and not card.charge


def test_saved_tariff_and_refunds():
    g = match()
    t = g.teams[0]
    factory = g.spawn("factory", 0, g.board.homes[0] - 3)
    v7 = json.loads(g.dump())
    v7["version"] = "local-7"
    for side in v7["teams"]:
        side.pop("industry")
    for item in v7["objects"]:
        item.pop("annex", None)
    old = Game.restore(json.dumps(v7))
    assert not old.teams[0].industry and old.state()["teams"][0]["buildRadius"] == balance.BUILD_RADIUS[80]
    assert not command(old, units(old,"worker")[0], "build", product="mine", pos=g.board.homes[0]-1)[0]
    for game, ore, wood in [(old,35,0),(g,30,7)]:
        side = game.teams[0]
        before = wallet(side)
        assert command(game, game.actors[factory.id], "train", product="guard")[0]
        assert (before[0]-side.ore, before[2]-side.wood) == (ore,wood)
        assert command(game, game.actors[factory.id], "cancel")[0] and wallet(side) == before
    for kind in ("armor", "power", "lab", "academy", "heavy", "hq"):
        assert t.prices[kind].crystal > old.teams[0].prices[kind].crystal
    assert t.prices["worker"].wood == t.prices["worker"].crystal == 0


@pytest.mark.parametrize("kind, prerequisite, tech, resource, amount", [
    ("goldmine", "goldcraft", "goldshafts", "gold", 1),
    ("crystalmine", "gemcraft", "gemshafts", "crystal", 2),
    ("sawmill", None, "sawing", "wood", 4),
])
def test_new_worksites(tmp_path, kind, prerequisite, tech, resource, amount):
    g = match()
    h = g.board.homes[0]
    worker, other = units(g, "worker")[:2]
    yard = build(g, worker, "yard", h - 3)
    site = h - 2*g.geo.size
    if prerequisite:
        before = wallet(g.teams[0])
        assert not command(g, yard, "research", product=tech)[0]
        assert before == wallet(g.teams[0])
        study(g, yard, prerequisite)
    assert not command(g, worker, "build", product=kind, pos=site)[0]
    study(g, yard, tech)
    forest = g.board.forest
    if kind == "sawmill":
        g.spawn("wood", -1, site+1, stock=35)
        before = wallet(g.teams[0])
        assert "густого леса" in command(g, worker, "build", product=kind, pos=site)[1]
        assert before == wallet(g.teams[0])
        # Seed 42: an actual grove with a free diagonal edge and an outpost.
        site = g.geo.cell(66, 72)
        assert g.geo.cell(67, 73) in forest
        g.spawn("hq", 0, site-2)
        worker.pos = site-1
        g.observe()
    building = build(g, worker, kind, site)
    assert command(g, worker, "interact", target=building.id)[0]
    assert not command(g, other, "interact", target=building.id)[0]
    advance(g, balance.MINE_PERIOD*g.hz-1)
    g = roundtrip(g, tmp_path)
    assert g.teams[0].stats[resource] == 0
    g.step()
    assert g.teams[0].stats[resource] == amount
    assert command(g, g.actors[worker.id], "stop")[0]
    advance(g, balance.MINE_PERIOD*g.hz)
    assert g.teams[0].stats[resource] == amount and g.board.forest == forest


def test_only_depot_ignores_district_not_occupancy_or_visibility():
    g = match()
    worker = units(g, "worker")[0]
    site = g.board.homes[0] - 5
    before = wallet(g.teams[0])
    assert not command(g, worker, "build", product="depot", pos=g.board.homes[1])[0]
    assert not command(g, worker, "build", product="depot", pos=worker.pos)[0]
    assert "зоны стройки" in command(g, worker, "build", product="factory", pos=site)[1]
    assert wallet(g.teams[0]) == before
    build(g, worker, "depot", site)
    assert not command(g, worker, "build", product="tower", pos=site-1)[0]
