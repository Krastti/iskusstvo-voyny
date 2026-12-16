"""Abstract RTS abilities. Timed board effects, no physical flight model."""

from .balance import AIR, AREAS, PRODUCTS, HELI_RADIUS
from .campaign import flash
from .grid import bit
from .model import Entity


def landing_cells(geo, center, occupied, count):
    if center in occupied:
        return []
    free = sorted((p for p in geo.around(center, 2) if p not in occupied),
                  key=lambda p: (geo.dist(p, center), p))
    return free[:count] if len(free) >= count else []


def fly(game, side, group, action, dest, require):
    team = game.teams[side]
    building, passengers = group[0], group[1:]
    survey = action == "drone"
    cost = AIR["droneCost" if survey else "flightCost"]
    require(building.kind == ("station" if survey else "airfield"), "Выберите нужное здание")
    require((building.ready if survey else team.air_ready[action]) <= game.tick, "Подождите до следующего вылета")
    require(team.oil >= cost, f"Нужно нефти: {cost}")
    if survey:
        require(not passengers, "Выберите одну станцию")
        end = game.tick + AIR["survey"] * game.hz
        team.drones.append(dict(origin=building.pos, pos=dest, start=game.tick, end=end))
        building.ready = end + AIR["rest"] * game.hz
        message = "Разведка начата"
    else:
        if team.modern:
            radius = HELI_RADIUS[game.board.size]
            require(game.geo.square_distance(building.pos, dest) <= radius ** 2,
                    f"Вне радиуса вертолёта: выберите точку до {radius} кл. от аэродрома")
        require(not team.flight, "Верните пассажиров предыдущего рейса")
        require(0 < len(passengers) <= AIR["seats"], "Выберите от одного до трёх пассажиров")
        require(all(u.unit and game.geo.dist(u.pos, building.pos) <= AIR["pickup"] for u in passengers),
                "Соберите свои отряды у аэродрома")
        require(team.explored & bit(dest), "Сначала разведайте место высадки")
        # Use the same memory as the player; a hidden change is discovered on arrival.
        known = game.known_blocks(side)
        busy = {u.pos for u in game.actors.values() if u.unit and bit(u.pos) & game.eyes[side]}
        require(landing_cells(game.geo, dest, known | busy, len(passengers)), "Нет свободной зоны высадки")
        end = game.tick + AIR["travel"] * game.hz
        for u in passengers:
            u.assign({})
            u.last_hit, u.hit_pos = -100, None
            game.remove(u)
        team.flight = dict(origin=building.pos, pos=dest, start=game.tick, end=end, returning=False,
                           passengers=[vars(u) for u in passengers])
        message = f"Вылет: пассажиров {len(passengers)}"
        team.air_ready[action] = end + AIR["rest"] * game.hz
    team.oil -= cost
    game.notice(side, message, dest)
    return message


def return_home(game, side):
    team = game.teams[side]
    end = game.tick + AIR["travel"] * game.hz
    # Preserve the visual position if a player recalls the group before arrival.
    trip = team.flight
    f = (game.tick - trip["start"]) / (trip["end"] - trip["start"])
    x = min(1, max(0, (f - 0.09) / 0.8))
    trip.update(start=game.tick, end=end, returning=True, turn=x*x*(3-2*x))
    team.air_ready["transport"] = end + AIR["rest"] * game.hz


def update_air(game):
    for side, team in enumerate(game.teams):
        # Equal durations keep the surveys ordered by their return tick.
        while team.drones and game.tick + 1 >= team.drones[0]["end"]:
            game.notice(side, "Дрон вернулся", team.drones.pop(0)["origin"])
        trip = team.flight
        if not trip or game.tick + 1 < trip["end"]:
            continue
        busy = game.blocks | {u.pos for u in game.actors.values() if u.unit}
        count = len(trip["passengers"])
        if trip["returning"]:
            # The pad may have disappeared: use the nearest open cells around
            # the original pad. A completely full map never deletes paid units.
            cells = []
            for radius in (4, 12, 32, game.geo.size * 2):
                cells = sorted((p for p in game.geo.around(trip["origin"], radius) if p not in busy),
                               key=lambda p: (game.geo.dist(p, trip["origin"]), p))[:count]
                if len(cells) == count:
                    break
            if len(cells) < count:
                trip["end"] += game.hz
                continue
        else:
            cells = landing_cells(game.geo, trip["pos"], busy, count)
            if not cells:
                return_home(game, side)
                game.notice(side, "Высадка недоступна, рейс возвращается", trip["pos"])
                continue
        for passenger, pos in zip(trip["passengers"], cells, strict=True):
            game.index(Entity(**dict(passenger, pos=pos, move_at=game.tick + 1)))
        team.flight = None
        game.notice(side, "Пассажиры высажены", cells[0])


def air_vision(game):
    for side, team in enumerate(game.teams):
        for drone in team.drones:
            mask = game.geo.disk(drone["pos"], AIR["reveal"])
            for i, alliance in enumerate(game.alliances):
                if alliance == game.alliances[side]:
                    game.eyes[i] |= mask


def announce(game, zone):
    # No coordinates for the origin or information about unseen opponents.
    spec = AREAS[zone["kind"]]
    cells = game.geo.disk(zone["pos"], spec["radius"])
    for s, eyes in enumerate(game.eyes):
        if s not in zone["audience"] and (s == zone["side"] or cells & eyes):
            zone["audience"].append(s)
            game.notice(s, "Внимание: " + PRODUCTS[zone["kind"]].label + " · отмеченная зона", zone["pos"])


def start_zone(game, side, dest, charge, origin):
    zone = dict(side=side, pos=dest, kind=charge, origin=origin, start=game.tick,
                end=game.tick + AREAS[charge]["warning"] * game.hz, audience=[])
    game.effects.append(zone)
    announce(game, zone)


def update_zones(game, changes):
    for zone in game.effects.copy():
        announce(game, zone)
        if game.tick + 1 < zone["end"]:
            continue
        game.effects.remove(zone)
        if game.truce:
            continue
        flash(game, zone["kind"], zone["pos"], -1)
        spec = AREAS[zone["kind"]]
        for u in game.actors.values():
            if game.alliances[u.side] == game.alliances[zone["side"]]:
                continue
            if game.geo.square_distance(u.pos, zone["pos"]) > spec["radius"] ** 2:
                continue
            if spec["pause"]:
                if not u.unit:
                    u.offline = max(u.offline, zone["end"] + spec["pause"] * game.hz)
            else:
                changes[u.id] -= spec["points"]
        for s in zone["audience"]:
            game.notice(s, PRODUCTS[zone["kind"]].label + ": действие завершено", zone["pos"])
