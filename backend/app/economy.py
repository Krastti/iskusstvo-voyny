"""Construction, fabrication and a finite resource cycle. No browser dependencies."""

from .balance import (
    FORTRESS_HP,
    HARVEST_SECONDS,
    MATERIALS,
    PACK,
    PRODUCTS,
    REPAIR_COST,
    REPAIR_HP,
    TOOL_BONUS,
    UPGRADES,
)
from .grid import bit


def produce(game):
    occupied = {u.pos for u in game.objects.values()} | game.board.walls
    for factory in list(game.objects.values()):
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
        if product in UPGRADES:
            team.upgrades.append(product)
            if product == "fortify":
                for hq in game.own(side):
                    if hq.kind == "hq":
                        hq.hp += FORTRESS_HP
                        hq.max_hp += FORTRESS_HP
        else:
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
    for depot in sorted(candidates, key=lambda u: game.geo.dist(u.pos, worker.pos)):
        if game.geo.route(worker.pos, depot.pos, blocks, adjacent=True) is not None:
            return depot
    return None


def deposit(game, worker):
    side = game.teams[worker.side]
    kind, count = worker.cargo["kind"], worker.cargo["amount"]
    ore, crystal = (count, 0) if kind == "ore" else (0, count)
    side.ore += ore
    side.crystal += crystal
    side.stats[kind] += count
    side.deliveries.append([game.tick, ore, crystal])
    while side.deliveries and side.deliveries[0][0] <= game.tick - 60 * game.hz:
        side.deliveries.pop(0)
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
                for u in game.objects.values()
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
            count = min(target.hp, PACK + TOOL_BONUS * ("tools" in team.upgrades))
            worker.cargo = dict(kind=target.kind, amount=count)
            worker.work = 0
            target.hp -= count
            if not target.hp:
                for s in range(len(game.teams)):
                    if bit(target.pos) & game.eyes[s]:
                        game.notice(s, "Источник истощён: " + MATERIALS[target.kind], target.pos)
        return
    if action == "build" and target.remaining:
        duration = PRODUCTS[target.kind].seconds * game.hz
        target.remaining -= 1
        gain = target.max_hp * 4 // 5
        target.hp += (target.remaining + 1) * gain // duration - target.remaining * gain // duration
        if not target.remaining:
            target.hp = min(target.hp, target.max_hp)
            team.stats["buildings"] += 1
            game.notice(
                worker.side, "Построено: " + PRODUCTS[target.kind].label, target.pos, cue="complete"
            )
            worker.finish()
    elif action == "repair" and target.hp < target.max_hp:
        worker.work += 1
        if worker.work >= game.hz:
            if team.ore < REPAIR_COST:
                game.notice(worker.side, "Нет руды для ремонта", worker.pos)
                worker.finish()
                return
            team.ore -= REPAIR_COST
            target.hp = min(target.hp + REPAIR_HP, target.max_hp)
            worker.work = 0
    else:
        worker.finish()
