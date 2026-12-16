"""Frontier v4: compact layouts, a single dry basin and mountain passes."""

from heapq import heappop, heappush


def starts(geo, rng):
    n = geo.size
    if n == 80:
        return (geo.cell(rng.randint(14, 17), rng.randint(29, 50)),
                geo.cell(rng.randint(62, 65), rng.randint(29, 50)))
    return tuple(geo.cell(rng.randint(23, 35) if i % 2 == 0 else rng.randint(92, 104),
                          rng.randint(23, 35) if i < 2 else rng.randint(92, 104)) for i in range(4))


def basin(geo, rng, homes, water, required=()):
    """Grow over the land frontier only, stop at the *exact* sampled area.

    An irregular, anisotropic flood avoids circles and thin disconnected islands.
    Water may indent but never divide the desert. A soft fringe costs no sand.
    """
    terrain = bytearray(b"f" * geo.count)
    budget = rng.randint((geo.count + 7) // 8, geo.count // 5)
    pending = [(0, rng.choice(homes))]
    if required:
        root = required[0]
        for home in sorted(homes, key=lambda h: geo.dist(h, root)):
            path = geo.route(root, home, water)
            if path:
                pending = [(0, p) for p in sorted(set(required).union(path))]
                break
    seen = {p for _, p in pending}
    horizontal = rng.randint(5, 11)
    sand = []
    while pending and len(sand) < budget:
        cost, pos = heappop(pending)
        sand.append(pos)
        terrain[pos] = ord("s")
        for q in geo.adj[pos]:
            if q not in seen and q not in water:
                seen.add(q)
                step = horizontal if abs(pos-q) == 1 else 16-horizontal
                heappush(pending, (cost + step + rng.randrange(13), q))
    for pos in sand:
        for q in geo.adj[pos]:
            if terrain[q] == ord("f"):
                for p in geo.around(q, 2):
                    if terrain[p] == ord("f"):
                        terrain[p] = ord("e")
    return terrain.decode("ascii")


def connected_sand(geo, biomes):
    sand = {p for p, kind in enumerate(biomes) if kind == "s"}
    if len(sand) * 8 < geo.count or len(sand) * 5 > geo.count:
        return False
    queue = [sand.pop()]
    for p in queue:
        for q in geo.adj[p]:
            if q in sand:
                queue.append(q)
                sand.remove(q)
    return not sand


def ridges(geo, rng, reserved):
    """Trace a continuous crest, attach spurs, then cut a two-cell pass.

    Choose among several elevations so lakes don't chop the ridge into islands.
    The whole pass, including both landings, is reserved from later veins.
    """
    n = geo.size
    mountain, passes = set(), set()
    rows = (n // 6, 5*n // 6) if n == 80 else (n // 2, n // 9, 8*n // 9)
    for row in rows:
        for bank in (2, n//2 + 8):
            length = n//2 - 10
            choices = []
            for _ in range(10):
                crest = []
                height = row + rng.randint(-5, 5)
                for i in range(length):
                    if not i % 5:
                        goal = row + rng.randint(-7, 7)
                    height += (height < goal) - (height > goal)
                    crest.append(geo.cell(bank+i, height))
                # Prefer long uninterrupted runs and a gap that is dry on both sides.
                dry = [all(p not in reserved for p in geo.around(c, 2)) for c in crest]
                for i in range(length//3, 2*length//3):
                    if not all(dry[i-2:i+4]):
                        continue
                    cut = {crest[i]+dx+dy*n for dx in (0, 1) for dy in range(-4, 5)}
                    if cut & reserved:
                        continue
                    choices.append((sum(dry), crest, cut, i))
            if not choices:
                continue
            _, crest, cut, i = max(choices, key=lambda a: a[0])
            spine = set()
            for center in crest:
                spine.update(geo.around(center, rng.choice((1, 2, 2, 3))))
            branch = crest[rng.choice((i//2, (i+length)//2))]
            step = rng.choice((-n, n))
            for _ in range(rng.randint(5, n//8)):
                branch += step + rng.choice((-1, 0, 0, 1))
                if not n <= branch < geo.count-n or branch in reserved:
                    break
                spine.update(geo.around(branch, 1))
            passes.update(cut)
            mountain.update(spine - reserved)
    mountain.difference_update(passes)
    return connected_ridges(geo, mountain), passes


def connected_ridges(geo, mountain):
    """Discard short scraps left by lakes or reserved starts."""
    mountain = set(mountain)
    result = set()
    while mountain:
        chunk = [mountain.pop()]
        for p in chunk:
            for q in geo.adj[p]:
                if q in mountain:
                    mountain.remove(q)
                    chunk.append(q)
        if len(chunk) >= 12:
            result.update(chunk)
    return result


def oil_fields(geo, rng, homes, biomes, nodes, padded):
    """Two or three nearby exposed seams form one pocket, never scattered dots."""
    candidates = [p for p, kind in enumerate(biomes) if kind == "s" and p not in padded
                  and min(geo.dist(h, p) for h in homes) >= 19]
    rng.shuffle(candidates)
    available = set(candidates)
    for core in candidates:
        for near in geo.adj[core]:
            cluster = {core, near}
            if not cluster <= available or any(q in padded for p in cluster for q in geo.adj[p]):
                continue
            extension = [p for p in geo.adj[near] if p != core and p in available
                         and all(q not in padded for q in geo.adj[p])]
            if extension and geo.size > 80:
                cluster.add(rng.choice(extension))
            nodes.extend(("oil", p, 105) for p in sorted(cluster))
            padded.update(cluster)
            return
