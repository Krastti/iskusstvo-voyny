"""Focused board invariants. Complete unmodified matches: scripts/check-alliances.py."""
import json

import pytest

from app import balance as rules
from app.brain import Commander
from app.campaign import flash, ledgers
from app.field import magnitude
from app.grid import bit
from app.model import public_world
from app.shipping import coast
from app.simulation import Game
from app.storage import Store


def board(layout="duel", **opts):
    return Game(dict(mode="play", map="frontier", seed=42, layout=layout, **opts))


def near(g, origin, distance=4, eligible=lambda p: True):
    occupied = g.blocks | {u.pos for u in g.actors.values()} | set(g.board.bridges)
    return next(p for p in g.geo.around(origin, distance)
                if p not in occupied and eligible(p) and g.geo.preserves_access(p, g.blocks))


def place(g, kind, side=0):
    return g.spawn(kind, side, near(g, g.board.homes[side], 6))


def order(g, u, action, product=None, pos=None):
    cmd = dict(ids=[u.id], action=action)
    if product:
        cmd["product"] = product
    if pos is not None:
        cmd["at"] = list(g.geo.point(pos))
    return g.issue(u.side, f"test:{len(g.log)}",cmd)


def resume(g, tmp_path):
    path = tmp_path / "campaign.sqlite3"
    db = Store(path)
    slot = db.save(g, "run", name="Контрольный шаг")
    db.close()
    db = Store(path)
    _, loaded = db.load(slot)
    db.close()
    assert loaded.dump() == g.dump()
    return loaded


def wallet(t):
    return tuple(getattr(t, k) for k in rules.RESOURCES)


def funded(t):
    for k in rules.RESOURCES:
        setattr(t, k, 1000)
    t.upgrades.extend(["goldcraft","gemcraft"])


def test_running_headquarters_give_one_stipend_and_no_score(tmp_path):
    g = board(hz=20)
    t = g.teams[0]
    place(g, "hq")
    g.observe()
    t.ore = t.wood = 0
    score = t.score(g.own(0))
    for _ in range(rules.HQ_PERIOD*g.hz-1):
        g.step()
    assert not (t.ore or t.wood)
    g = resume(g, tmp_path)
    g.step()
    t = g.teams[0]
    assert (t.ore,t.wood) == (rules.HQ_ORE,rules.HQ_WOOD)
    assert t.score(g.own(0)) == score
    assert t.ore >= t.prices["worker"].ore
    for u in g.own(0):
        if u.kind == "hq":
            u.remaining = 1
    t.grants = rules.HQ_PERIOD*g.hz-1
    ledgers(g)
    assert (t.ore,t.wood) == (rules.HQ_ORE,rules.HQ_WOOD)


def test_recovery_with_no_money_workers_or_spare_slots(tmp_path):
    g = Game(dict(mode="watch", seed=17, map="frontier", profiles=["forge","bastion"]))
    t = g.teams[0]
    for u in g.own(0):
        if u.kind == "worker":
            g.remove(u)
    for _ in range(rules.BASE_SLOTS - 1):
        place(g, "guard")
    t.ore = t.wood = t.crystal = t.gold = t.oil = 0
    g.observe()
    for _ in range(40*g.hz):
        g.step()
    assert not any(e["side"] == 0 for e in g.log)
    g = resume(g,tmp_path)
    for _ in range(50*g.hz):
        g.step()
    actions = [e for e in g.log if e["side"] == 0]
    assert actions[0]["ok"] and actions[0]["data"]["product"] == "worker"
    assert any(u.kind=="worker" and u.order.get("action")=="gather" for u in g.own(0))
    assert any("нанимаю первого рабочего" in e["text"] for e in g.events)


def test_charter_and_service_area_of_actual_hqs(tmp_path):
    g = board()
    # local-7 slots retain their map-sized district (new ones: test_industry).
    for team in g.teams:
        team.industry = False
    t = g.teams[0]
    funded(t)
    home = g.board.homes[0]
    old = next(u for u in g.own(0) if u.kind == "hq")
    yard = place(g,"yard")
    worker = next(u for u in g.own(0) if u.kind == "worker")
    r = rules.BUILD_RADIUS[g.geo.size]
    inside, outside = [
        near(g,home,r+12,lambda p:g.geo.square_distance(home,p)==d*d)
        for d in (r,r+1)
    ]
    worker.pos = near(g,inside,2)
    g.observe()
    assert order(g,worker,"build","depot",inside)[0]
    depot = next(b for b in g.own(0) if b.kind == "depot")
    depot.remaining = 0
    worker.finish()  # Finish the manual fixture too; do not walk back from the new plot.
    worker.pos = near(g,outside,2)
    g.observe()
    before = wallet(t)
    assert "зоны стройки" in order(g,worker,"build","factory",outside)[1]
    assert "исследование" in order(g,worker,"build","hq",outside)[1]
    assert wallet(t)==before
    assert order(g,yard,"research","charter")[0]
    for _ in range(t.prices["charter"].seconds*g.hz):
        g.step()
    assert "charter" in t.upgrades
    assert order(g,worker,"build","hq",outside)[0]
    forward = next(u for u in g.own(0) if u.kind == "hq" and u.remaining)
    plot = near(g, outside, 5, lambda p: g.geo.square_distance(home,p)>r*r)
    assert not order(g, worker, "build", "tower", plot)[0]
    for _ in range(130*g.hz):
        g.step()
        if not forward.remaining:
            break
    assert not forward.remaining
    g = resume(g,tmp_path)
    t, worker, forward = g.teams[0],g.actors[worker.id],g.actors[forward.id]
    forward.offline = g.tick+1
    assert not order(g,worker,"build","tower",plot)[0]
    g.step()
    assert order(g,worker,"build","tower",plot)[0]
    g.remove(g.actors[old.id])
    worker.pos = near(g,home)
    g.observe()
    assert not order(g,worker,"build","tower",home)[0]
    assert order(g,g.actors[depot.id],"trade","wood")[0]
    assert g.teams[0].capacity(g.own(0))[1] == rules.BASE_SLOTS


def test_port_needs_a_shore_and_a_service_area():
    g = board("pairs")
    for team in g.teams:
        team.industry = False  # local-7 coast and service area
    t = g.teams[0]
    funded(t)
    worker = next(u for u in g.own(0) if u.kind == "worker")
    home = g.board.homes[0]
    near_sea = near(g,home,46,lambda p: coast(g,p) and
                    g.geo.square_distance(home,p)<=rules.BUILD_RADIUS[g.geo.size]**2)
    far = near(g,home,75,lambda p: coast(g,p) and
               g.geo.square_distance(home,p)>rules.BUILD_RADIUS[g.geo.size]**2)
    for dest,ok in ((far,False),(near_sea,True)):
        worker.pos = near(g,dest,2)
        g.observe()
        assert order(g,worker,"build","port",dest)[0] is ok


def test_slot_receipt_queue_cancel_activation_and_replacement(tmp_path):
    g = board()
    t = g.teams[0]
    funded(t)
    t.upgrades.append("nova")
    first = place(g,"silo")
    second = place(g,"silo")
    extra = [place(g,"guard") for _ in range(5)]
    g.observe()
    start = wallet(t)
    assert "мест" in order(g,first,"prepare","sun")[1]
    assert wallet(t) == start and not first.queue
    g.remove(extra.pop())
    assert order(g,first,"prepare","sun")[0]
    held = wallet(t)
    assert t.capacity(g.own(0)) == (8,8)
    assert order(g,first,"cancel")[0] and wallet(t)==start and t.sun_uses==0
    assert order(g,first,"prepare","sun")[0]
    place(g,"barracks")
    g.observe()
    assert "уже" in order(g,second,"prepare","sun")[1]
    assert wallet(t)==held
    g = resume(g,tmp_path)
    for _ in range(g.teams[0].prices["sun"].seconds*g.hz): g.step()
    first, second, t = g.actors[first.id],g.actors[second.id],g.teams[0]
    assert first.charge == "sun" and not first.queue
    assert t.capacity(g.own(0)) == (8,14)
    assert not order(g,first,"activate",pos=g.board.homes[1])[0]
    assert not t.sun_uses and first.charge == "sun"
    assert order(g,first,"cancel")[0]
    assert t.capacity(g.own(0)) == (5,14)
    assert not t.sun_uses
    assert order(g,first,"prepare","sun")[0]
    for _ in range(t.prices["sun"].seconds*g.hz): g.step()
    base = t.prices["sun"]
    assert not order(g,first,"activate",pos=first.pos)[0]
    assert first.charge == "sun" and not t.sun_uses and t.sun_reserved(g.own(0))
    t.drone = dict(pos=first.pos, origin=first.pos, start=g.tick, end=g.tick+g.hz)
    g.observe()
    assert order(g,first,"activate",pos=first.pos)[0]
    assert t.sun_uses == 1 and t.capacity(g.own(0)) == (5,14)
    g.remove(first)
    g.observe()
    g = resume(g,tmp_path)
    t, second = g.teams[0],g.actors[second.id]
    price = g.state()["teams"][0]["sunPrice"]
    for k,step in rules.SUN_STEP.items():
        assert price[k] == getattr(base,k)+step
    before = wallet(t)
    assert order(g,second,"prepare","sun")[0]
    assert all(before[i]-getattr(t,k) == price[k] for i,k in enumerate(rules.RESOURCES))
    assert order(g,second,"cancel")[0] and wallet(t)==before
    assert t.sun_uses == 1 and not g.state()["teams"][0]["sunReserved"]


def test_payroll_shortage_roundtrip_passengers_and_recovery(tmp_path):
    g = board()
    heavy = place(g,"heavy")
    shooter = place(g,"shooter")
    g.observe()
    t = g.teams[0]
    guard = next(u for u in g.own(1) if u.kind == "guard")
    normal = magnitude(heavy,guard,g.teams)
    due = rules.UPKEEP["heavy"]+rules.UPKEEP["shooter"]
    t.gold = due-1
    for _ in range(g.hz*rules.UPKEEP_PERIOD):
        g.step()
    assert t.unpaid and t.gold==due-1
    assert normal < magnitude(heavy,guard,g.teams) < 0
    assert g.state()["teams"][0]["upkeep"] == due
    g = resume(g,tmp_path)
    t = g.teams[0]
    assert t.unpaid
    t.gold += 1
    g.step()
    assert not t.unpaid and t.gold==0 and heavy.id in g.actors and shooter.id in g.actors
    assert magnitude(g.actors[heavy.id],g.actors[guard.id],g.teams) == normal
    for key in ("ship","flight"):
        t2 = Game.restore(g.dump())
        t2.remove(t2.actors[shooter.id])
        setattr(t2.teams[0],key,dict(passengers=[vars(shooter)]))
        assert t2.teams[0].upkeep(t2.own(0)) == due


def test_signal_requires_current_friendly_mark_and_complete_technology(tmp_path):
    g = board("teams")
    t = g.teams[0]
    funded(t)
    place(g, "yard")
    academy = place(g, "academy")
    worker = next(u for u in g.own(0) if u.kind=="worker")
    g.observe()
    assert not order(g,worker,"build","platform",near(g,g.board.homes[0]))[0]
    assert "Бурение" in order(g,academy,"research","coordination")[1]
    t.upgrades.append("drilling")
    g.tick = rules.SUPPORT["unlock"]*g.hz-1
    assert "8:00" in order(g,academy,"research","coordination")[1]
    g.tick += 1
    assert order(g,academy,"research","coordination")[0]
    for _ in range(t.prices["coordination"].seconds*g.hz): g.step()
    assert "coordination" in t.upgrades
    platform = place(g,"platform")
    marker = place(g,"station",2)
    g.teams[2].oil = rules.AIR["droneCost"]
    pos = g.board.homes[0]
    g.observe()
    assert not order(g,platform,"support",pos=pos)[0]
    g.teams[1].drone = dict(origin=pos,pos=pos,start=g.tick,end=g.tick+50)
    assert not order(g,platform,"support",pos=pos)[0]
    assert order(g,marker,"drone",pos=pos)[0]
    g.observe()
    team = g.state()["teams"][0]
    assert len(team["marks"])==1 and "origin" not in team["marks"][0]
    assert order(g,platform,"support",pos=pos)[0]
    assert not order(g,platform,"support",pos=pos)[0]
    g = resume(g,tmp_path)
    g.step()
    assert any(f["kind"]=="support" for f in g.state()["flashes"])
    for _ in range(rules.SUPPORT["cooldown"]*g.hz): g.step()
    assert not g.state()["teams"][0]["marks"]
    assert not order(g,g.actors[platform.id],"support",pos=pos)[0]


def test_projection_has_no_enemy_starts_unseen_events_or_live_hidden_bases(tmp_path):
    g = board()
    pos = g.board.homes[1]
    home = g.board.homes[0]
    first = g.state()
    assert first["homes"][1] == [-1,-1] and not first["remembered"] and not first["heart"]
    assert public_world(g,None)["homes"][1] == list(g.geo.point(pos))
    flash(g, "ranged",home,1,pos)
    flash(g, "fall",pos,1)
    assert not g.state()["flashes"] and len(public_world(g,None)["flashes"])==2
    scout = g.spawn("scout",0,near(g,pos))
    g.observe()
    assert not g.state()["flashes"]  # Was hidden at event time.
    flash(g,"melee",pos,0,scout.pos)
    assert len(g.state()["flashes"])==1
    g.remove(scout)
    g.observe()
    hidden = g.state()
    assert not hidden["flashes"] and hidden["remembered"] == [{"pos":pos,"side":1}]
    g = resume(g,tmp_path)
    rival = next(u for u in g.own(1) if u.kind=="hq")
    g.remove(rival)
    g.observe()
    assert g.state()["remembered"] == hidden["remembered"]
    g.spawn("scout",0,near(g,pos))
    g.observe()
    assert not g.state()["remembered"]


@pytest.mark.parametrize(("layout","seconds"),[("duel",1800),("teams",1800),("ffa",1800),("pairs",3600),("eight",3600)])
def test_clock_halts_resumes_and_passes_old_deadline(layout,seconds,tmp_path):
    g = board(layout,hz=20)
    assert g.limit == 0 and g.speed == 4
    g.speed=8
    g.tick=seconds*g.hz-1
    g.paused=True
    g.step()
    assert g.tick==seconds*g.hz-1 and not g.result
    g=resume(g,tmp_path)
    assert g.paused and g.speed==8 and g.tick==seconds*g.hz-1
    g.paused=False
    g.step()
    assert g.tick==seconds*g.hz and not g.result
    g.step()
    assert g.tick==seconds*g.hz+1 and not g.result


def test_local_6_does_not_change_map_budget_or_rules_on_reload():
    g = board("pairs")
    raw = json.loads(g.dump())
    raw.update(version="local-6",limit=g.hz*1800)
    for t in raw["teams"]:
        for key in ("campaign","known_hqs","sun_uses","unpaid","grants"):
            del t[key]
    del raw["flashes"],raw["support"]
    loaded = Game.restore(json.dumps(raw))
    assert loaded.board.snapshot()==g.board.snapshot()
    assert not loaded.teams[0].campaign and loaded.teams[0].prices["sun"].pop==0
    assert loaded.limit == 0
    assert Game.restore(loaded.dump()).limit==loaded.limit
    assert not order(loaded,place(loaded,"yard"),"research","charter")[0]


def test_public_ai_escrows_two_bills_and_does_not_read_an_unseen_base():
    g = board()
    t = g.teams[0]
    funded(t)
    unit = place(g, "heavy")
    factory = place(g, "factory")
    factory.queue.append(dict(product="heavy",remaining=g.hz*20))
    g.observe()
    t.gold = t.prices["heavy"].gold + 2 * rules.UPKEEP["heavy"] * 3 - 1
    view = public_world(g, 0, planning=True)
    assert view["homes"][1] == [-1,-1]
    ai = Commander(view,0,"amber",{},42)
    ai.hold_budget()
    assert ai.funds[3] == t.gold - 4 * rules.UPKEEP[unit.kind]
    assert not ai.sustainable("heavy")
    ai.funds[3] += 1
    assert ai.sustainable("heavy")
    assert not ai.mem["bases"]
    # A distant unit hidden from the same observation cannot change the decision.
    rival = next(u for u in g.own(1) if u.kind == "hq")
    p = near(g, rival.pos)
    g.remove(rival)
    g.spawn("hq",1,p)
    g.observe()
    changed = public_world(g, 0, planning=True)
    assert changed == view
    assert Commander(changed,0,"amber",{},42).strategy() == Commander(view,0,"amber",{},42).strategy()


def test_hidden_origin_never_reappears_as_contact_animation_after_recon():
    g = board()
    actor = next(u for u in g.own(1) if u.kind == "guard")
    pos = g.board.homes[0]
    actor.hit_pos, actor.last_hit = pos, g.tick
    assert not g.eyes[0] & bit(actor.pos)
    actor.hit_audience = flash(g,"melee",pos,1,actor.pos)
    g.spawn("scout",0,near(g,actor.pos))
    g.observe()
    target = next(e for e in g.state()["entities"] if e["id"] == actor.id)
    assert "hit" not in target and "hitTick" not in target
    assert not g.state()["flashes"]


def test_foundation_blocks_routes_planned_later_in_the_same_batch():
    # A worker used to choose a now unreachable deposit on duel seed 57.
    g = board()
    funded(g.teams[0])
    g.teams[0].upgrades.append("charter")
    ai = Commander(public_world(g, 0, planning=True), 0, "bastion", {}, 42)
    assert ai.build(ai.economy[0], "hq", ai.home)
    order = ai.orders[-1]
    plot = g.geo.cell(*order["at"])
    assert plot not in g.blocks and plot in ai.blocks
    assert g.issue(0, "build", order)[0]
    assert plot in g.known_blocks(0)
