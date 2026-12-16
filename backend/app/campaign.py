"""Game-clock bookkeeping and visible board events for new Frontier matches."""
from .balance import HQ_ORE, HQ_PERIOD, HQ_WOOD, UPKEEP_PERIOD, SUPPORT, AIR
from .grid import bit


def ledgers(game):
    """Count complete seconds in ticks. Grants are not deliveries or score."""
    active = {u.side for u in game.actors.values() if u.kind == "hq" and not u.remaining}
    for side, team in enumerate(game.teams):
        if not team.campaign:
            continue
        if side in active:
            team.grants += 1
            if team.grants >= HQ_PERIOD * game.hz:
                team.grants = 0
                team.ore += HQ_ORE
                team.wood += HQ_WOOD
        if (game.tick + 1) % (UPKEEP_PERIOD * game.hz) and not team.unpaid:
            continue
        due = team.upkeep(game.own(side))
        if due > team.gold:
            if not team.unpaid:
                game.notice(side, "Не хватает золота: элита действует со штрафом")
            team.unpaid = True
        else:
            # One invoice, no stacking debt. Pay a missed invoice at the first
            # opportunity; the next scheduled payment stays on the match clock.
            team.gold -= due
            if team.unpaid:
                game.notice(side, "Содержание оплачено, штраф снят" if due else "Элитных отрядов не осталось")
            team.unpaid = False


def remember_hqs(game):
    if not game.teams[0].campaign:
        return
    bases = {o.pos: o.side for o in game.actors.values() if o.kind == "hq" and not o.remaining}
    for i, t in enumerate(game.teams):
        sight = game.eyes[i]
        for key, side in list(t.known_hqs.items()):
            if side == i or side in game.eliminated or sight & bit(int(key)):
                if bases.get(int(key)) != side:
                    del t.known_hqs[key]
        for pos, side in bases.items():
            if sight & bit(pos):
                t.known_hqs[str(pos)] = side


def flash(game, kind, pos, side, origin=None):
    """Require visibility both at event time and when serializing each frame."""
    audience = sum(bit(i) for i, mask in enumerate(game.eyes)
                   if mask & bit(pos) and (origin is None or mask & bit(origin)))
    event = dict(kind=kind, pos=pos, tick=game.tick, side=side, audience=audience)
    if origin is not None:
        event["from"] = origin
    game.flashes.append(event)
    return audience


def highlighted(game, side, dest):
    if not game.eyes[side] & bit(dest):
        return False
    return any(game.alliances[side] == game.alliances[i] and team.drone
               and game.tick < team.drone["end"]
               and game.geo.disk(team.drone["pos"], AIR["reveal"]) & bit(dest)
               for i, team in enumerate(game.teams))


def resolve_support(game, changes):
    """Resolve the card on the same board turn as ordinary contacts."""
    for side, pos in game.support:
        if game.truce:
            continue
        area = game.geo.disk(pos, SUPPORT["radius"]) & game.eyes[side]
        for u in game.actors.values():
            if game.alliances[u.side] != game.alliances[side] and bit(u.pos) & area:
                changes[u.id] -= SUPPORT["points"]
        flash(game, "support", pos, side)
    game.support.clear()
