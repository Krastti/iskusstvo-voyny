"""Two-phase movement and contacts, resolved from one common position snapshot."""

from collections import defaultdict

from .balance import ANNEX_FORCE, BUILDINGS, PRODUCTS, UNPAID_PERCENT, UPKEEP
from .campaign import flash
from .economy import service
from .grid import bit
from .model import tower_sight


def magnitude(actor, target, teams):
    strength = ANNEX_FORCE if actor.annex else PRODUCTS[actor.kind].force
    buffs = teams[actor.side].upgrades
    if actor.kind == "medic":
        return strength
    if actor.kind == "hq":
        strength += 3 * ("fortify" in buffs)
    else:
        strength += 2 * ("power" in buffs)
    if target.unit and "armor" in teams[target.side].upgrades:
        strength -= 1
    if actor.kind == "heavy" and target.kind in (*BUILDINGS, "guard"):
        strength += 7
    if actor.kind == "runner" and target.kind in ("medic", "scout", "shooter"):
        strength += 4
    if actor.kind == "guard" and target.kind == "runner":
        strength += 5
    if actor.kind in UPKEEP and teams[actor.side].unpaid:
        strength = strength * UNPAID_PERCENT // 100
    return -max(1, strength)


def contacts(game):
    """No mutation of health or removal until every intended contact is known."""
    roster = [[] for _ in game.teams]
    areas = [0] * len(roster)
    hurt = [0] * len(roster)
    cells = defaultdict(list)
    for u in game.actors.values():
        roster[u.side].append(u)
        cells[u.pos].append(u)
        areas[u.side] |= bit(u.pos)
        if u.unit and u.hp < u.max_hp:
            hurt[u.side] |= bit(u.pos)
    changes = defaultdict(int)
    engaged = set()
    for side, group in enumerate(roster):
        enemies = [s for s, a in enumerate(game.alliances) if a != game.alliances[side]]
        hostile = 0
        for s in enemies:
            hostile |= areas[s]
        for actor in group:
            rules = PRODUCTS[actor.kind]
            if not rules.force or actor.remaining or actor.offline > game.tick:
                continue
            action = actor.order.get("action")
            if action == "move":
                continue
            support = actor.kind == "medic"
            if game.truce and not support:
                continue
            mask = hurt[side] if support else hostile
            nearby = game.geo.disk(actor.pos, rules.reach) & game.eyes[side] & mask
            if actor.kind == "tower":
                nearby &= tower_sight(game, actor.pos)
            if not nearby:
                continue
            if action == "focus" and not support:
                chosen = game.objects.get(actor.order["target"])
                if chosen is None or not nearby & bit(chosen.pos):
                    continue
            else:
                # The intersection already identifies the few relevant cells.
                # A scan of every piece for every contact repeatedly allocated
                # 65,536-bit masks in busy eight-side matches.
                candidates = []
                while nearby:
                    p = nearby.bit_length() - 1
                    nearby ^= bit(p)
                    for u in cells[p]:
                        eligible = u.side == side if support else u.side in enemies
                        if eligible and u.id != actor.id and (actor.kind != "tower" or u.unit):
                            candidates.append(u)
                if not candidates:
                    continue
                chosen = min(
                    candidates,
                    key=lambda u: (
                        0 if support or u.fighter else 1 if u.kind == "hq" else 2,
                        u.hp,
                        game.geo.square_distance(actor.pos, u.pos),
                        u.id,
                    ),
                )
            if not support:
                engaged.add(actor.id)
            if actor.ready > game.tick:
                continue
            changes[chosen.id] += magnitude(actor, chosen, game.teams)
            actor.ready = game.tick + round(rules.cooldown * game.hz)
            actor.last_hit, actor.hit_pos = game.tick, chosen.pos
            style = "heal" if support else "melee" if actor.kind in ("runner", "guard") else "ranged"
            actor.hit_audience = flash(game, style, chosen.pos, side, actor.pos)
    return engaged, changes


def resolve_contacts(game, changes):
    for identifier, change in changes.items():
        target = game.objects[identifier]
        if target.kind == "hq" and change < 0 and game.tick >= game.alerts[target.side]:
            game.notice(target.side, "Тревога: штаб теряет прочность", target.pos)
            game.alerts[target.side] = game.tick + 15 * game.hz
        if change < 0 and not target.unit:
            target.damaged_at = game.tick
        target.hp = min(target.max_hp, target.hp + change)
    for identifier in list(changes):
        target = game.objects[identifier]
        if target.hp > 0:
            continue
        if target.unit:
            game.teams[target.side].stats["lost"] += 1
            flash(game, "fall", target.pos, target.side)
        game.notice(target.side, "Потеря: " + PRODUCTS[target.kind].label, target.pos)
        game.remove(target)


def fail(game, unit):
    game.stops += 1
    game.notice(unit.side, "Путь закрыт. Приказ отменён", unit.pos)
    order = unit.order
    team = game.teams[unit.side]
    memory = team.memory
    if team.industry and team.profile != "human":
        memory["rethink"] = "путь закрыт, пересматриваю маршрут"
        if order.get("action") in ("move", "advance"):
            memory.setdefault("resting", {})[str(unit.id)] = game.tick + 12 * game.hz
            if game.tick >= memory.get("detourUntil", 0):
                memory["detourUntil"] = game.tick + 25 * game.hz
        elif order.get("target") is not None:
            memory.setdefault("blocked", {})[str(order["target"])] = game.tick + 15 * game.hz
    if order.get("action") == "gather":
        memory.setdefault("blocked", {})[str(order["target"])] = game.tick + 90 * game.hz
    unit.finish()


def destination(game, u):
    """Return (cell, stop_adjacent) or None; service continues while standing still."""
    order = u.order
    action = order.get("action")
    if not action or action == "hold":
        return
    if action in ("build", "gather", "deliver", "repair", "mine"):
        target = service(game, u)
        if target is not None:
            return target, True
        return
    if action == "focus":
        target = game.objects.get(order.get("target"))
        if target and game.eyes[u.side] & bit(target.pos):
            order["pos"] = target.pos
            return target.pos, True
        # A disappearing target is not tracked through fog.
        order["action"] = "advance"
        order.pop("target", None)
    if u.pos == order["pos"]:
        if action == "patrol" and order["home"] != order["pos"]:
            order["pos"], order["home"] = order["home"], order["pos"]
        else:
            u.finish()
            return
    return order["pos"], False


class Obstacles:
    """Read-only union for a path check, without copying a whole map per retry."""

    __slots__ = ("terrain", "temporary")

    def __init__(self, terrain, temporary):
        self.terrain = terrain
        self.temporary = temporary

    def __contains__(self, pos):
        return pos in self.terrain or pos in self.temporary


def adjust_endpoint(game, unit, occupied, solids):
    """If the last formation rank closes a ring, use the nearest reachable free slot."""
    order = unit.order
    if order["action"] not in ("move", "advance", "patrol") or "adjusted" in order:
        return False
    dest = order["pos"]
    if game.geo.dist(unit.pos, dest) > 7:
        return False
    reserved = {other.order.get("pos") for other in occupied.values()}
    walls = Obstacles(solids, occupied)
    for q in sorted(
        game.geo.around(dest, 5), key=lambda p: (game.geo.dist(p, dest), game.geo.dist(unit.pos, p), p)
    ):
        if q in reserved or q in walls:
            continue
        path = game.geo.route(unit.pos, q, walls)
        if path:
            order["pos"] = unit.path_goal = q
            order["adjusted"] = True
            unit.path = path
            unit.retry = 0
            return True
    if game.geo.dist(unit.pos, dest) <= 5:
        unit.finish()  # already inside a dense formation, no progress to be gained
        return True
    return False


def movement(game, engaged):
    occupied = {u.pos: u for u in game.actors.values() if u.unit}
    solids = game.blocks
    wishes = {}
    waiting = {}
    for u in occupied.values():
        if not u.order or u.id in engaged:
            continue
        result = destination(game, u)
        if result is None or u.move_at > game.tick:
            continue
        dest, adjacent = result
        if dest in solids and not adjacent:
            # The cell may have changed after exploration or a queued order.
            adjacent = True
        if adjacent and dest in game.geo.adj[u.pos]:
            if u.order.get("action") in ("move", "patrol", "advance"):
                u.finish()
            continue
        if not u.path or u.path_goal != dest or u.path[0] in solids or u.retry:
            busy = occupied.keys() - {u.pos}
            walls = solids
            if u.retry:
                avoid = {
                    p for p in busy if not occupied[p].order or occupied[p].order.get("action") == "hold"
                }
                if dest in avoid and not adjacent:
                    adjacent = True
                if u.retry >= 2:
                    avoid.update(p for p in game.geo.adj[u.pos] if p in busy)
                walls = Obstacles(solids, avoid)
            # A temporary crowd may seal the goal. Cap only this speculative
            # detour, then try the full map with normal movement costs.
            path = None
            if walls is not solids:
                path = game.geo.route(u.pos, dest, walls, adjacent, busy, budget=512)
            if not path:
                path = game.geo.route(u.pos, dest, solids, adjacent, busy)
            if path is None:
                fail(game, u)
                continue
            if not path:
                if not adjacent or u.order["action"] in ("move", "advance", "patrol"):
                    u.finish()
                continue
            u.path, u.path_goal = path, dest
        waiting[u.id] = u
        new = u.path[0]
        other = wishes.get(new)
        # Longest wait wins. Seeded rotation breaks ties across sides.
        if other is None or (u.retry, (u.id + game.rng) % 4093) > (
            other.retry,
            (other.id + game.rng) % 4093,
        ):
            wishes[new] = u

    # A chain ending at an empty tile and a closed rotation (including a swap)
    # are safe. A chain ending at a stationary unit must wait as a whole.
    movers = {u.id: p for p, u in wishes.items()}
    for uid in list(movers):
        seen = set()
        at = uid
        while at in movers and at not in seen:
            seen.add(at)
            next_unit = occupied.get(movers[at])
            if not next_unit:
                break
            at = next_unit.id
        if at not in movers:
            for blocked in seen:
                movers.pop(blocked, None)
    for uid, u in waiting.items():
        if uid not in movers:
            u.retry += 1
            if u.retry >= 8 and adjust_endpoint(game, u, occupied, solids):
                continue
            # A large formation can take much longer than one stride to pass a gate.
            traffic = sum(bool(o.order) and o.side == u.side for o in occupied.values())
            if u.retry >= min(100, 12 + traffic):
                fail(game, u)
            u.move_at = game.tick + max(1, game.hz // 2)
            continue
        u.retry = 0
        u.pos = u.path.pop(0)
        stride = PRODUCTS[u.kind].stride
        if u.cargo and "carts" in game.teams[u.side].upgrades:
            stride /= 1.5
        u.move_at = game.tick + max(1, round(stride * game.hz))
