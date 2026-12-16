"""Small, cosmetic herds. No Entity ids, orders, collisions, vision or shared RNG."""

from random import Random

from .grid import bit

INTERVAL = 2  # game seconds, independent of tick rate and playback speed
PREY = ("hen", "pig")
HUNGER = {"wolf": 300, "bear": 420}


def limit(game):
    return min(24, 8 + len(game.teams) * 2)


def _animal(uid, kind, pos, now):
    return dict(id=uid, kind=kind, pos=pos, due=now + HUNGER.get(kind, 100 + uid % 60))


def populate(game):
    if game.board.version < 7:
        return []
    rng = Random(f"fauna:{game.options.seed}:{game.board.size}")
    busy = {obj.pos for obj in game.actors.values()}
    herd = []
    for group in range(1 + (len(game.teams) >= 4) + (len(game.teams) == 8)):
        for kind in (*PREY, "wolf", "bear"):
            if group and kind in HUNGER and kind != ("bear" if group == 2 else "wolf"):
                continue
            for _ in range(200):
                pos = rng.randrange(game.geo.count)
                if pos in game.blocks or pos in busy or any(game.geo.dist(pos, h) < 6 for h in game.board.homes):
                    continue
                nearby = [p for p in game.geo.adj[pos] if p not in game.blocks and p not in busy]
                if not nearby:
                    continue
                for cell in [pos, rng.choice(nearby)] if kind in PREY else [pos]:
                    herd.append(_animal(len(herd) + 1, kind, cell, 0))
                    busy.add(cell)
                break
    return herd


def update_wildlife(game):
    """One local step per animal. Newborns wait until the next round."""
    if not game.wildlife or game.tick % (INTERVAL * game.hz):
        return
    now = game.tick // game.hz
    rng = Random(f"fauna:{game.options.seed}:{now}")
    actors = {u.pos for u in game.actors.values()}
    occupied = {a["pos"] for a in game.wildlife}
    herd = game.wildlife.copy()
    cap = limit(game)
    for i, a in enumerate(game.wildlife):
        if a not in herd:  # already eaten in this round
            continue
        p, kind = a["pos"], a["kind"]
        occupied.discard(p)
        free = [q for q in game.geo.adj[p] if q not in game.blocks and q not in actors and q not in occupied]
        forced = p in game.blocks or p in actors
        if forced and not free:
            herd.remove(a)
            continue
        destination = p
        if kind in HUNGER:
            prey = min((b for b in herd if b["kind"] in PREY and b["pos"] not in game.blocks
                        and b["pos"] not in actors), key=lambda b: game.geo.dist(p, b["pos"]), default=None)
            distance = game.geo.dist(p, prey["pos"]) if prey else None
            if distance == 1:
                destination = prey["pos"]
                herd.remove(prey)
                a["due"] = now + HUNGER[kind]
            elif now >= a["due"]:
                herd.remove(a)
                continue
            elif free and distance is not None and distance <= 10:
                rng.shuffle(free)
                destination = min(free, key=lambda q: game.geo.dist(q, prey["pos"]))
        elif not forced and free and now >= a["due"] and len(herd) < cap:
            if sum(b["kind"] == kind for b in herd) < cap // 2:
                child = rng.choice(free)
                # The time slot + herd index remains unique even after an entire family dies.
                herd.append(_animal(now * cap + i, kind, child, now))
                occupied.add(child)
                free.remove(child)
                a["due"] = now + rng.randint(100, 160)
        if destination == p and free and (forced or rng.randrange(3) == 0):
            destination = rng.choice(free)
        a["pos"] = destination
        occupied.add(destination)
    game.wildlife = herd


def visible_wildlife(game, eyes):
    # No last-seen ghosts or hunger timers on the wire, even for an observer.
    return [dict(id=a["id"], kind=a["kind"], pos=a["pos"]) for a in game.wildlife
            if a["pos"] not in game.blocks and (eyes is None or eyes & bit(a["pos"]))]
