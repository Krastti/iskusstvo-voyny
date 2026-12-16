"""Generator 5: independent deposits compared by *reachable* stock and travel time."""

from collections import Counter
from math import sin

from .balance import DEPOSITS, PACK, TREE_YIELDS
from .biomes import delivery_times
from .grid import grid

START_RADIUS = 12
STOCK_SPREAD = .10
DELIVERY_SPREAD = 3.6
LARGE = ("eight", "pairs")


def opening_budget(board):
    """Count each deposit once, even if it has several working faces.

    A worker must reach the face in twelve steps from the HQ door. Trees and
    cacti store pulls rather than material, hence PACK for a standard worker.
    """
    geo = grid(board.size)
    deposits = {p: (kind, stock) for kind, p, stock in board.nodes}
    kinds = {p: k for p, (k, _) in deposits.items()}
    blocked = board.walls | set(board.homes) | deposits.keys()
    budgets = []
    for home in board.homes:
        queue = [(p, 0) for p in geo.adj[home] if p not in blocked]
        seen = {p for p, _ in queue}
        stock = Counter()
        for p, steps in queue:
            for q in geo.adj[p]:
                if q in seen:
                    continue
                seen.add(q)
                if q in deposits:
                    kind, units = deposits[q]
                    stock[kind] += units * (PACK if kind == "wood" else 1)
                elif q not in blocked and steps < START_RADIUS:
                    queue.append((q, steps + 1))
        budgets.append((stock, delivery_times(geo, home, blocked, kinds)))
    return budgets


def balanced(board, reached):
    geo = grid(board.size)
    budgets = opening_budget(board)
    for kind in DEPOSITS:
        amounts = [s[kind] for s, _ in budgets]
        times = [t[kind] for _, t in budgets]
        if min(amounts) <= 0 or max(amounts) > min(amounts) * (1 + STOCK_SPREAD):
            return False
        if max(times) - min(times) > DELIVERY_SPREAD + 1e-6:
            return False
    if not board.heart or board.post in board.heart:
        return False
    contents = {k for k, p, _ in board.nodes if p in board.heart}
    if not {*DEPOSITS, "oil"} <= contents or min(geo.dist(board.post, p) for p in board.heart) < 5:
        return False
    if len(board.homes) == 8 and board.version < 7:
        metrics = routes(board, reached)
        # Compare starts individually AND each preassigned pair (also in FFA).
        for key, maximum, tolerance in (("partner", 115, 32), ("coast", 38, 17), ("center", 156, 35)):
            costs = [r[key] for r in metrics]
            pairs = [sum(costs[i:i+2]) / 2 for i in range(0, 8, 2)]
            if max(costs) > maximum or max(costs) - min(costs) > tolerance:
                return False
            if max(pairs) - min(pairs) > .85 * tolerance:
                return False
    return True


def routes(board, reached):
    """Shortest land routes over the finished playable map, not straight lines."""
    geo = grid(board.size)
    shore = {q for p in board.sea for q in geo.adj[p] if q in reached}

    def distances(starts):
        costs = dict.fromkeys(starts, 0)
        queue = list(costs)
        for p in queue:
            distance = costs[p] + 1
            for q in geo.adj[p]:
                if q in reached and q not in costs:
                    costs[q] = distance
                    queue.append(q)
        return costs

    centers = distances([board.post])
    coasts = distances(shore)
    metrics = []
    blocked = set(range(geo.count)) - reached
    for i, home in enumerate(board.homes):
        partner = board.homes[i ^ 1]
        land = geo.route(home, partner, blocked, adjacent=True)
        exit_cells = set(geo.adj[home]) & reached
        metrics.append(dict(partner=len(land) if land is not None else 999,
                            coast=min((coasts.get(p, 999) for p in exit_cells), default=999),
                            center=min((centers.get(p, 999) for p in exit_cells), default=999)))
    return metrics


def island_starts(geo, rng):
    points = ((92, 56), (56, 92), (164, 56), (200, 92),
              (56, 164), (92, 200), (200, 164), (164, 200))
    return tuple(geo.cell(x + rng.randint(-3, 3), y + rng.randint(-3, 3)) for x, y in points)


def ocean(geo, rng, homes):
    """A continuous navigable sea with inlets, four island chains and straits."""
    sea = set()
    a, b = rng.random()*6, rng.random()*6
    waves = [4*sin(i/10 + a) + 2*sin(i/4 + b) for i in range(256)]
    for y in range(256):
        for x in range(256):
            if (x-128)**2 + (y-128)**2 > (102 + waves[x] + waves[y])**2:
                sea.add(geo.cell(x, y))
    islands = set()
    for x, y in ((32, 32), (220, 32), (34, 222), (220, 220)):
        for cx, cy in ((x, y), (x + rng.choice((-15, 15)), y + rng.choice((-14, 14)))):
            center = geo.cell(cx, cy)
            radius = rng.randint(4, 8)
            patch = {p for p in geo.around(center, radius+3)
                     if geo.square_distance(p, center) <= radius**2 + rng.randrange(9)}
            if all(q in sea for p in patch for q in geo.adj[p]):
                islands.update(patch)
    sea.difference_update(islands)
    for home in homes:
        sea.difference_update(geo.around(home, 16))
    return sea, islands


def heartland(geo, rng, crossing):
    """Five independent exposed seams. A public square adjoins the outer bank.

    Keep both river banks and three east-west lanes open. Nobody owns the veins
    merely by standing within three steps of the post.
    """
    x, y = geo.point(crossing)
    toward = rng.choice((-1, 1))
    post = geo.cell(x - 5*toward, y)
    center = []
    # The long axis is parallel to each bank. Both ends are open.
    for kind, side, offset, length, stock in (
            ("ore", toward, 7, 5, 340), ("crystal", -toward, 7, 5, 220),
            ("gold", -toward, -7, 5, 125), ("wood", toward, -7, 6, TREE_YIELDS),
            ("oil", toward, 0, 4, 135)):
        for i in range(length):
            for depth in (5, 6):
                if depth == 6 and i in (0, length-1) and rng.randrange(2):
                    continue
                p = geo.cell(x + side*depth, y + offset + i - length//2)
                center.append((kind, p, stock))
    reserve = {p for _, c, _ in center for p in geo.around(c, 2)}
    reserve.update(geo.around(post, 3))
    return center, post, reserve
