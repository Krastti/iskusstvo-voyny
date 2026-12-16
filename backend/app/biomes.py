"""Frontier v3. Connected climate bands, dense groves and public landmarks."""

from .highlands import basin, oil_fields
from .balance import DEPOSITS, HARVEST_SECONDS, PRODUCTS, TREE_YIELDS


def climate(geo, rng):
    """Each scan line crosses one ragged ecotone. No independent per-cell biome rolls."""
    n = geo.size
    horizontal = n > 128 and rng.randrange(2)
    flip = rng.randrange(2)
    limit = n // 9
    edge = rng.randint(-limit, limit)
    cells = bytearray(geo.count)
    for line in range(n):
        if line % 13 == 0:
            goal = rng.randint(-limit, limit)
        edge += (goal > edge) - (goal < edge)
        bank = n // 2 + edge
        for offset in range(n):
            pos = geo.cell(line, offset) if horizontal else geo.cell(offset, line)
            d = (offset - bank) * (-1 if flip else 1)
            cells[pos] = ord("s" if d > 5 else "f" if d < -5 else "e")
    return cells.decode("ascii")


def populate(geo, rng, homes, centers, banks, walls, nodes, occupied, openings, *, water=None, square=None):
    required = [p for k, p, _ in nodes if k == "oil"]
    climate_map = climate(geo, rng) if water is None else basin(geo, rng, homes, water, required)
    # A trading square is open ground, not a blocking building on a bridge.
    crossing = centers[len(centers) // 2]
    choices = [crossing + dx for dx in (-5, 5) if crossing + dx in banks
               and crossing + dx not in walls]
    post = square if square is not None else rng.choice(choices) if choices else None
    if post is not None:
        occupied.update(geo.around(post, 3))

    # Each block is a short two-cell-wide strand with room to work from either side.
    # Many strands near a shared centre form a canopy separated by narrow paths.
    n = geo.size
    padded = occupied | openings
    near = [p for h in homes for p in geo.around(h, 22)
            if geo.dist(p, h) >= 16 and climate_map[p] == "f"]
    for i in range(geo.count // 1000):
        pool = near if i < len(homes) * 2 and near else None
        for _ in range(35):
            core = rng.choice(pool) if pool else rng.randrange(geo.count)
            if core not in padded and climate_map[core] == "f":
                break
        else:
            continue
        x, y = geo.point(core)
        dx, dy = rng.choice(((1, 0), (0, 1)))
        for j in range(-6, 7, 3):
            length = rng.randint(4, 6) - abs(j) // 3
            for k in range(-length, length + 1):
                if rng.randrange(100) < 14:
                    continue
                for shift in range(1 if rng.randrange(3) == 0 else 2):
                    a, b = x + dx * k + dy * (j + shift), y + dy * k + dx * (j + shift)
                    if not (1 <= a < n - 1 and 1 <= b < n - 1):
                        continue
                    p = geo.cell(a, b)
                    if p in padded or climate_map[p] != "f":
                        continue
                    if any(p + offset in occupied for offset in (-n-1, -n, -n+1, -1, 1, n-1, n, n+1)):
                        continue
                    nodes.append(("wood", p, TREE_YIELDS))
                    padded.add(p)
        # Keep distinct groves from closing gaps in each other.
        occupied.update(set(geo.around(core, 13)) & padded)

    # Reachable surface oil belongs to the desert, never to the starting wallet.
    if water is not None and not required:
        oil_fields(geo, rng, homes, climate_map, nodes, padded)
    oil = []
    for _ in range(geo.count // 2300 if water is None else 0):
        for _ in range(60):
            p = rng.randrange(geo.count)
            if climate_map[p] != "s" or p in padded or any(geo.dist(h, p) < 19 for h in homes):
                continue
            if any(q in padded for q in geo.adj[p]) or any(geo.dist(p, q) < 9 for q in oil):
                continue
            oil.append(p)
            nodes.append(("oil", p, 105))
            padded.add(p)
            break
    canopy(geo, rng, climate_map, nodes, padded)
    return climate_map, post


def canopy(geo, rng, climate_map, nodes, padded):
    """Plant deep woods with branching footpaths, not isolated five-tree islands.

    Grow an exposed path from the edge until every tree touches a working cell.
    Keep a buffer around existing obstacles and every opening; the final flood
    still rejects inaccessible land, paths to resources or a trapped start.
    """
    n = geo.size
    offsets = (-n-1, -n, -n+1, -1, 0, 1, n-1, n, n+1)
    for _ in range(max(1, geo.count // 8192)):
        centers = []
        for _ in range(170):
            p = geo.cell(rng.randrange(12, n-12), rng.randrange(12, n-12))
            if climate_map[p] == "f" and p not in padded:
                centers.append(p)
        if not centers:
            return
        # Pick habitat, not a fixed coordinate or a copied sector.
        def room(center):
            return sum(q not in padded and climate_map[q] == "f" for q in geo.around(center, 9))

        center = max(centers, key=room)
        trees = {p for p in geo.around(center, 11)
                 if geo.square_distance(p, center) < rng.randint(77, 121)
                 and climate_map[p] == "f" and all(p+d not in padded for d in offsets)}
        inside = {p for p in trees if all(q in trees for q in geo.adj[p])}
        while inside:
            fringe = {q for p in inside for q in geo.adj[p] if q in trees and q not in inside}
            entrance = rng.choice(sorted(fringe))
            trees.remove(entrance)
            inside.difference_update(geo.adj[entrance])
        nodes.extend(("wood", p, TREE_YIELDS) for p in sorted(trees))
        padded.update(geo.around(center, 12))


def delivery_times(geo, home, blocked, resources):
    """Earliest unloaded trip: any starting worker → work face → any HQ neighbour."""
    x, y = geo.point(home)
    direction = 1 if x < geo.size // 2 else -1
    workers = [geo.cell(x + a * direction, y + b) for a, b in ((1, -2), (2, -1), (2, 1), (1, 2))]

    def distance(starts):
        costs = {p: 0 for p in starts if p not in blocked}
        queue = list(costs)
        for p in queue:
            if costs[p] >= 12:
                continue
            for q in geo.adj[p]:
                if q not in costs and q not in blocked:
                    costs[q] = costs[p] + 1
                    queue.append(q)
        return costs

    outward, back = distance(workers), distance(geo.adj[home])
    best = dict.fromkeys(DEPOSITS, 999)
    for p in outward.keys() & back.keys():
        for q in geo.adj[p]:
            kind = resources.get(q)
            if kind in best:
                best[kind] = min(best[kind], outward[p] + back[p])
    return {k: HARVEST_SECONDS + steps * PRODUCTS["worker"].stride for k, steps in best.items()}
