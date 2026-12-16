"""Small open test board isolates neutral landmarks from generation and AI."""

import json

import pytest

from app.balance import AREAS, CAPTURE_SECONDS, RESOURCES, UPKEEP
from app.economy import produce
from app.market import control, lose_control, site
from app.model import public_world
from app.simulation import Game
from app.terrain import Terrain


def fixture(*, teams=False, profile="spark", legacy=False, hz=10):
    homes = (410, 469, 5930, 5989) if teams else (410, 5989)
    board = Terrain(walls=frozenset(), nodes=(), gates=(20, 60), homes=homes,
                    version=6 if legacy else 7, size=80, post=3208,
                    posts=() if legacy else (3208, 3271), biomes="f" * 6400,
                    laboratory=None if legacy else 3240)
    game = Game(dict(map="frontier", layout="teams" if teams else "duel", hz=hz,
                     events_enabled=False, profiles=[profile, *(["forge"] * (len(homes) - 1))]), board=board)
    game.tick = game.hz * 300
    for team in game.teams:
        team.profile = "human"
        team.upgrades = ["gemcraft", "goldcraft", "standard", "disrupt", "nova"]
        team.ore = team.gold = team.crystal = team.oil = 600
    return game


def command(g, action, product=None, pos=None, *, side=0, obj=None):
    cmd = dict(action=action, product=product, ids=[(obj or g.own(side)[0]).id])
    if pos is not None:
        cmd["at"] = list(g.geo.point(pos))
    return g.issue(side, str(len(g.handled)), cmd)[0]


def capture(g, side, pos):
    u = g.spawn("worker", side, pos)
    g.observe()
    for _ in range(CAPTURE_SECONDS * g.hz):
        control(g)
    return u


def wallet(g, side=0):
    return tuple(getattr(g.teams[side], k) for k in RESOURCES)


def test_select_post_independent_captures_wallets_and_cooldowns():
    g = fixture(teams=True)
    a, b = g.board.posts
    capture(g, 0, a)
    capture(g, 2, b)
    assert public_world(g, 0)["post"] == public_world(g, 0)["posts"][0]
    assert all(p["ours"] and p["staffed"] for p in public_world(g, 2)["posts"])
    hidden = public_world(g, 1, planning=True)
    assert all(set(p) == {"pos", "radius", "visible", "ours"} for p in hidden["posts"])
    assert command(g, "exchange", "gold")  # old messages choose first post
    assert not command(g, "exchange", "gold", a)
    assert command(g, "exchange", "gold", b)
    assert command(g, "exchange", "gold", b, side=2)
    assert not command(g, "exchange", "gold", b + 1)
    assert command(g, "hire", "shooter", b)
    assert any(o.kind == "shooter" and g.geo.dist(o.pos, b) <= 1 for o in g.own(0))
    assert not command(g, "hire", "shooter", g.board.laboratory)
    g = Game.restore(g.dump())
    assert not command(g, "exchange", "crystal", b)
    assert not command(g, "hire", "warden", b)
    g.spawn("worker", 1, a + 1)
    g.observe()
    assert public_world(g, 0)["posts"][0]["contested"]
    assert not command(g, "hire", "shooter", a)
    assert command(g, "hire", "shooter", b)
    lose_control(g, 0)
    assert all(not p["ours"] for p in public_world(g, 0)["posts"])


@pytest.mark.parametrize("kind,hz", [("warden", 10), ("specter", 20)])
def test_lab_alliance_hire_reserves_slots_until_delivered_and_survives_loss(kind, hz):
    g = fixture(teams=True, hz=hz)
    lab, team = g.board.laboratory, g.teams[0]
    assert not command(g, "hire", kind, lab)
    capture(g, 2, lab)
    before, ally = wallet(g), wallet(g, 2)
    stats, price = g.state()["teams"][0], team.prices[kind]
    assert command(g, "hire", kind, lab)
    assert wallet(g) == tuple(n - getattr(price, k) for n, k in zip(before, RESOURCES))
    assert wallet(g, 2) == ally
    assert not command(g, "hire", kind, lab)
    assert g.state()["teams"][0]["pop"] == stats["pop"] + price.pop
    assert g.state()["teams"][0]["reserved"] == price.pop
    assert team.lab_job["end"] == g.tick + hz * price.seconds
    assert public_world(g, 1)["teams"][0] is None
    assert "owner" not in public_world(g, 1)["laboratory"]
    assert g.state()["laboratory"]["owner"] == 0
    g.tick = team.lab_job["end"] - 2
    g = Game.restore(g.dump())
    g.step()
    assert g.teams[0].lab_job
    g.step()
    assert g.teams[0].lab_job is None and not g.state()["teams"][0]["reserved"]
    unit, = [u for u in g.own(0) if u.kind == kind]
    assert g.state()["teams"][0]["upkeep"] == UPKEEP[kind]
    assert g.state()["teams"][0]["pop"] == stats["pop"] + price.pop
    unit.pos, g.own(2)[-1].pos = 401, 5925
    capture(g, 1, lab)
    assert g.objects[unit.id] == unit and not command(g, "hire", kind, lab)


def test_lab_cancel_refund_no_bypass_and_no_spawns_without_staff():
    g = fixture()
    lab = g.board.laboratory
    guard = capture(g, 0, lab)
    team = g.teams[0]
    team.upgrades.remove("goldcraft")
    assert not command(g, "hire", "warden", lab)
    team.upgrades.append("goldcraft")
    factory = g.spawn("factory", 0, 415)
    assert not command(g, "train", "warden", obj=factory)
    assert not command(g, "train", "specter", obj=factory)
    before = wallet(g)
    slots = g.state()["teams"][0]["pop"]
    for action, product in [("hire", "warden"), ("research", "synthesis"), ("hire", "specter")] * 2:
        assert command(g, action, product, lab)
        assert command(g, "cancel", pos=lab)
        assert wallet(g) == before and not command(g, "cancel", pos=lab)
        assert g.state()["teams"][0]["pop"] == slots
    assert command(g, "hire", "warden", lab)
    guard.pos = 409
    g.tick += g.hz * team.prices["warden"].seconds // 2
    g = Game.restore(g.dump())
    assert g.state()["teams"][0]["reserved"] == 3
    capture(g, 1, lab)
    assert not g.teams[0].lab_job and wallet(g) == before
    assert g.state()["teams"][0]["pop"] == slots and not g.state()["teams"][0]["reserved"]
    assert not command(g, "hire", "warden", lab)
    assert site(g, lab)["owner"] == 1


def test_completed_hire_waits_for_staff_and_an_unblocked_exit():
    g = fixture()
    lab = g.board.laboratory
    guard = capture(g, 0, lab)
    assert command(g, "hire", "warden", lab)
    guard.pos = 409
    g.tick = g.teams[0].lab_job["end"]
    control(g)
    assert g.teams[0].lab_job and not any(u.kind == "warden" for u in g.own(0))
    guard.pos = lab
    for p in g.geo.adj[lab]:
        g.spawn("worker", 0, p)
    control(g)
    assert g.teams[0].lab_job
    guard.pos += 2
    control(g)
    assert not g.teams[0].lab_job
    assert [u.pos for u in g.own(0) if u.kind == "warden"] == [lab]


def test_lab_cannot_overfill_army_or_build_over_any_plaza():
    g = fixture()
    for p in (*g.board.posts, g.board.laboratory):
        builder = capture(g, 0, p)
        g.teams[0].upgrades.append("charter")
        assert not command(g, "build", "hq", p + 1, obj=builder)
    for p in range(440, 446):
        g.spawn("scout", 0, p)
    assert g.state()["teams"][0]["cap"] == g.state()["teams"][0]["pop"] + 1
    before = wallet(g)
    assert not command(g, "hire", "specter", g.board.laboratory)
    assert wallet(g) == before


@pytest.mark.parametrize("profile", ["spark", "reactor"])
def test_lab_and_private_tech_are_mutually_exclusive(profile):
    g = fixture(profile=profile)
    lab, team = g.board.laboratory, g.teams[0]
    academy = g.spawn("academy", 0, 415)
    assert g.state()["teams"][0]["canSelfStudy"] == (profile == "reactor")
    if profile != "reactor":
        assert not command(g, "research", "synthesis", obj=academy)
    assert not command(g, "research", "synthesis", lab)
    guard = capture(g, 0, lab)
    assert not command(g, "research", "synthesis", g.board.post)
    assert command(g, "research", "synthesis", lab)
    assert team.crystal == 600 - team.prices["archive"].crystal
    assert not command(g, "research", "synthesis", obj=academy)
    g.tick = team.lab_job["end"] - 1
    g.step()
    assert "synthesis" in team.upgrades and not team.lab_job
    guard.pos = 404
    capture(g, 1, lab)
    assert "synthesis" in team.upgrades
    assert not command(g, "research", "synthesis", obj=academy)


def test_reactor_self_study_and_single_late_reservation():
    g = fixture(profile="reactor")
    team = g.teams[0]
    academy = g.spawn("academy", 0, 415)
    assert command(g, "research", "synthesis", obj=academy)
    assert team.crystal == 150
    assert team.prices["synthesis"].crystal > 5 * team.prices["archive"].crystal
    capture(g, 0, g.board.laboratory)
    assert not command(g, "research", "synthesis", g.board.laboratory)
    for _ in range(team.prices["synthesis"].seconds * g.hz):
        produce(g)
    assert "synthesis" in team.upgrades
    a, b = g.spawn("silo", 0, 416), g.spawn("silo", 0, 417)
    before = wallet(g)
    assert command(g, "prepare", "fusion", obj=a)
    assert not command(g, "prepare", "sun", obj=b)
    assert g.state()["teams"][0]["reserved"] == team.prices["fusion"].pop
    assert command(g, "cancel", obj=a)
    assert wallet(g) == before
    assert command(g, "prepare", "sun", obj=b)
    assert not command(g, "prepare", "fusion", obj=a)
    assert AREAS["fusion"]["radius"] > AREAS["sun"]["radius"]
    original = team.prices["fusion"].crystal
    team.sun_uses += 1
    assert team.prices["fusion"].crystal > original


def test_old_world_retains_only_the_single_original_site():
    g = fixture(profile="reactor", legacy=True)
    capture(g, 0, g.board.post)
    blob = json.loads(g.dump())
    for key in ("laboratory", "posts", "forest"):
        blob["board"].pop(key)
    for t in blob["teams"]:
        t.pop("lab_job")
    g = Game.restore(json.dumps(blob))
    view = g.state()
    assert not view["laboratory"] and view["posts"] == [view["post"]]
    assert not view["teams"][0]["canSelfStudy"]
    assert command(g, "hire", "shooter")
    assert not command(g, "hire", "warden")
