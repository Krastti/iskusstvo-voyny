"""One real maritime route per side, with the same passengers until disembarkation."""

from .balance import SHIPPING
from .grid import bit
from .model import Entity


def coast(game, pos):
    return pos not in game.board.walls and any(p in game.sea for p in game.geo.adj[pos])


def sea_route(geo, sea, origin, dest):
    """Multi-source BFS from dock edges. A river, bridge or lake is not sea."""
    previous = {p: None for p in geo.adj[origin] if p in sea}
    queue = list(previous)
    for p in queue:
        if p in geo.adj[dest]:
            path = []
            while p is not None:
                path.append(p)
                p = previous[p]
            return path[::-1]
        for q in geo.adj[p]:
            if q in sea and q not in previous:
                previous[q] = p
                queue.append(q)
    return []


def landings(game, beach, occupied, count, *, fallback=False):
    """Adjacent beach cells; do not jump to the opposite bank of a strait."""
    geo = game.geo
    if not fallback and beach in occupied:
        return []
    found, seen = [], {beach}
    queue = [(beach, 0)]
    for p, steps in queue:
        if p not in occupied and coast(game, p):
            found.append(p)
            if len(found) == count:
                return found
        if steps < (18 if fallback else 10):
            for q in geo.adj[p]:
                if q not in seen and q not in game.board.walls:
                    seen.add(q)
                    queue.append((q, steps+1))
    return []


def travel_time(game, path):
    return max(2 * game.hz, (len(path) * game.hz + SHIPPING["speed"] - 1) // SHIPPING["speed"])


def sail(game, side, group, dest, require):
    team = game.teams[side]
    port, passengers = group[0], group[1:]
    require(port.kind == "port" and not port.remaining and port.ship_ready, "Нужны готовый порт и корабль")
    require(not team.ship, "Дождитесь возвращения корабля")
    require(0 < len(passengers) <= SHIPPING["seats"], "Выберите от одного до восьми пассажиров")
    require(coast(game, dest), "Нужен берег того же моря")
    known = game.known_blocks(side)
    busy = {u.pos for u in game.actors.values() if u.unit and bit(u.pos) & game.eyes[side]}
    for u in passengers:
        require(u.unit and game.geo.dist(u.pos, port.pos) <= SHIPPING["pickup"], "Соберите отряды у порта")
        walk = game.geo.route(u.pos, port.pos, known, adjacent=True, budget=240)
        require(walk is not None and len(walk) < SHIPPING["pickup"], "Подойдите к причалу со стороны суши")
    require(landings(game, dest, known | busy, len(passengers)), "Здесь недостаточно свободного берега")
    path = sea_route(game.geo, game.sea, port.pos, dest)
    require(path, "Нужен берег того же моря")
    for u in passengers:
        u.assign({})
        u.last_hit, u.hit_pos = -100, None
        game.remove(u)
    port.ship_ready = False
    team.ship = dict(port=port.id, origin=port.pos, dest=dest, start=game.tick, returning=False,
                     end=game.tick + travel_time(game, path), path=path, passengers=[vars(u) for u in passengers])
    game.notice(side, f"Корабль вышел из порта. Пассажиров: {len(passengers)}", port.pos)
    return "Корабль отправлен"


def update_ships(game):
    for side, team in enumerate(game.teams):
        trip = team.ship
        if not trip or game.tick + 1 < trip["end"]:
            continue
        if trip["passengers"]:
            busy = game.blocks | {u.pos for u in game.actors.values() if u.unit}
            cells = landings(game, trip["dest"], busy, len(trip["passengers"]), fallback=True)
            if cells:
                for passenger, pos in zip(trip["passengers"], cells, strict=True):
                    game.index(Entity(**dict(passenger, pos=pos, move_at=game.tick + 1)))
                trip["passengers"] = []
                game.notice(side, "Корабль высадил отряд", cells[0])
            elif trip["returning"]:
                # Never discard paid units or materialize them on a blocked tile.
                trip["end"] += game.hz
                continue
            else:
                game.notice(side, "Берег занят, корабль возвращается с отрядом", trip["dest"])
        if trip["returning"]:
            port = game.objects.get(trip["port"])
            if port:
                port.ship_ready = True
                game.notice(side, "Корабль вернулся в порт", port.pos)
            team.ship = None
        else:
            trip["path"].reverse()
            trip.update(origin=trip["dest"], dest=trip["origin"], start=game.tick+1, returning=True,
                        end=game.tick + 1 + travel_time(game, trip["path"]))
