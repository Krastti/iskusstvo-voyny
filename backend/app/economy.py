"""Construction, fabrication and a finite resource cycle. No browser dependencies."""

from .balance import (
    RESOURCES,
    CHARGES,
    FORTRESS_HP,
    HARVEST_SECONDS,
    MATERIALS,
    MINE_PERIOD,
    MINE_YIELD,
    PACK,
    PRODUCTS,
    REPAIR_COST,
    REPAIR_HP,
    TOOL_BONUS,
    UPGRADES,
    WELL_PERIOD,
)
from .grid import bit


def regrow(game):
    """Retry on game seconds. Count only cardinal neighbours alive before this pass."""
    due = [key for key, tick in game.saplings.items() if tick <= game.tick]
    if not due:
        return
    occupied = {obj.pos for obj in game.actors.values()}
    alive = {p for p, obj in game.resources.items() if obj.kind == "wood" and obj.hp}
    for key in due:
        tree = game.objects[int(key)]
        p = tree.pos
        if (p not in occupied and sum(q in alive and game.board.cactus(p) == game.board.cactus(q) for q in game.geo.adj[p]) >= 2
                and game.geo.preserves_access(p, game.blocks)):
            tree.hp = tree.max_hp
            game.blocks.add(p)
            del game.saplings[key]
        else:
            game.saplings[key] = game.tick + game.hz


def produce(game):
    occupied = None
    for factory in list(game.actors.values()):
        if factory.offline > game.tick:
            continue
        if factory.kind == "well" and not factory.remaining:
            factory.work += 1
            if factory.work >= game.hz * WELL_PERIOD:
                credit(game, factory.side, "oil", 1)
                factory.work = 0
        if not factory.queue or factory.remaining:
            continue
        job = factory.queue[0]
        if job["remaining"] > 0:
            job["remaining"] -= 1
        if job["remaining"]:
            continue
        side = factory.side
        team = game.teams[side]
        product = job["product"]
        if product == "ship":
            factory.ship_ready = True
        elif product in CHARGES:
            factory.charge = product
        elif product in UPGRADES:
            team.upgrades.append(product)
            if product == "fortify":
                for hq in game.own(side):
                    if hq.kind == "hq":
                        hq.hp += FORTRESS_HP
                        hq.max_hp += FORTRESS_HP
        else:
            if occupied is None:
                occupied = {u.pos for u in game.actors.values()} | game.blocks
            points = [p for p in game.geo.adj[factory.pos] if p not in occupied]
            # Do not silently drop a paid-for unit or teleport it through a ring.
            if not points:
                if game.tick % (10 * game.hz) == 0:
                    game.notice(side, "Освободите выход из здания", factory.pos)
                continue
            target = factory.rally if factory.rally is not None else factory.pos
            p = min(points, key=lambda x: game.geo.dist(x, target))
            occupied.add(p)
            unit = game.spawn(product, side, p)
            team.stats["produced"] += 1
            if factory.rally is not None:
                close = sorted(game.geo.around(target, 4), key=lambda x: (game.geo.dist(x, target), x))
                destination = next((q for q in close if q not in occupied), None)
                if destination is not None:
                    unit.assign(dict(action="move", pos=destination))
        factory.queue.pop(0)
        game.notice(side, "Готово: " + PRODUCTS[product].label, factory.pos)


def closest_depot(game, worker):
    own = game.own(worker.side)
    candidates = [u for u in own if u.kind in ("hq", "depot") and not u.remaining]
    blocks = game.known_blocks(worker.side)
    # Compare real paths, not just the dry distance across a river or ridge.
    best = None
    distance = game.geo.count
    for depot in sorted(candidates, key=lambda u: game.geo.dist(u.pos, worker.pos)):
        if game.geo.dist(depot.pos, worker.pos) - 1 >= distance:
            break
        path = game.geo.route(worker.pos, depot.pos, blocks, adjacent=True)
        if path is not None and len(path) < distance:
            best, distance = depot, len(path)
    return best


def credit(game, owner, kind, count):
    side = game.teams[owner]
    setattr(side, kind, getattr(side, kind) + count)
    side.stats[kind] += count
    side.deliveries.append([game.tick, *(count if k == kind else 0 for k in RESOURCES)])
    while side.deliveries and side.deliveries[0][0] <= game.tick - 60 * game.hz:
        side.deliveries.pop(0)


def deposit(game, worker):
    credit(game, worker.side, worker.cargo["kind"], worker.cargo["amount"])
    worker.cargo = {}
    worker.order.pop("depot", None)


def service(game, worker):
    """Return a cell to approach if not in working range. Called once per tick."""
    order = worker.order
    action = order["action"]
    target = game.objects.get(order.get("target"))
    team = game.teams[worker.side]
    if action == "gather" and worker.cargo:
        target = game.objects.get(order.get("depot")) or closest_depot(game, worker)
        if target is not None:
            order["depot"] = target.id
    if not target:
        worker.finish()
        return
    if target.pos not in game.geo.adj[worker.pos]:
        return target.pos
    if action == "mine":
        # The worker's current order owns the single slot, including travel.
        # Walking, reassignment, a removed worker or an offline mine earn nothing.
        if target.offline <= game.tick:
            worker.work += 1
            if worker.work >= MINE_PERIOD * game.hz:
                credit(game, worker.side, "ore", MINE_YIELD)
                worker.work = 0
                if worker.pending:
                    worker.finish()
        return
    if worker.cargo and action in ("gather", "deliver"):
        deposit(game, worker)
        if action == "deliver":
            worker.finish()
        return
    if action == "gather":
        if not target.hp:
            # Switch locally only. Do not query hidden stock or cross the world blindly.
            alternatives = [
                u
                for u in game.resources.values()
                if u.kind == target.kind
                and bit(u.pos) & game.eyes[worker.side]
                and u.hp
                and game.geo.dist(u.pos, target.pos) <= 14
            ]
            if alternatives and not worker.pending:
                new = min(alternatives, key=lambda u: game.geo.dist(u.pos, worker.pos))
                worker.assign(dict(action="gather", target=new.id, pos=new.pos))
            else:
                worker.finish()
            return
        worker.work += 1
        if worker.work >= HARVEST_SECONDS * game.hz:
            pack = PACK + TOOL_BONUS * ("tools" in team.upgrades)
            # Tree stock is measured in completed loads, not in units of wood.
            count = pack if target.kind == "wood" else min(target.hp, pack)
            worker.cargo = dict(kind=target.kind, amount=count)
            worker.work = 0
            target.hp -= 1 if target.kind == "wood" else count
            if not target.hp:
                if target.kind == "wood":
                    game.blocks.remove(target.pos)
                    game.saplings[str(target.id)] = game.tick + game.regrow_seconds * game.hz
                for s in range(len(game.teams)):
                    if bit(target.pos) & game.eyes[s]:
                        game.notice(s, "Источник истощён: " + MATERIALS[target.kind], target.pos)
        return
    if action == "build" and target.remaining:
        duration = PRODUCTS[target.kind].seconds * game.hz
        before = target.remaining
        target.remaining = max(0, before - (2 if "carpentry" in team.upgrades else 1))
        gain = target.max_hp * 4 // 5
        target.hp += before * gain // duration - target.remaining * gain // duration
        if not target.remaining:
            target.hp = min(target.hp, target.max_hp)
            team.stats["buildings"] += 1
            game.notice(
                worker.side, "Построено: " + PRODUCTS[target.kind].label, target.pos, cue="complete"
            )
            worker.finish()
    elif action == "repair" and target.hp < target.max_hp:
        if team.modern:
            if game.tick - target.damaged_at < 3 * game.hz:
                worker.work = 0
                return
            worker.work += 1
            if worker.work < game.hz or game.tick - target.repaired_at < game.hz:
                return
            # One board of wood buys eight points on this building. Preserve
            # the unused fraction on small repairs, even across a save/load.
            if not target.repair_credit:
                if not team.wood:
                    game.notice(worker.side, "Нет древесины для ремонта", worker.pos)
                    worker.finish()
                    return
                target.repair_credit = REPAIR_HP
                team.wood -= 1
            gain = min(target.repair_credit, target.max_hp - target.hp)
            target.hp += gain
            target.repair_credit -= gain
            target.repaired_at = game.tick
            worker.work = 0
            return
        worker.work += 1
        if worker.work >= game.hz:
            if team.ore < REPAIR_COST:
                game.notice(worker.side, "Нет железа для ремонта", worker.pos)
                worker.finish()
                return
            team.ore -= REPAIR_COST
            target.hp = min(target.hp + REPAIR_HP, target.max_hp)
            worker.work = 0
    else:
        worker.finish()
