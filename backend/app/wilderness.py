"""Layered settlement generator. A failed trial is retried with a new RNG stream."""

from random import Random

from .balance import DEPOSITS, TREE_YIELDS
from .grid import grid
from .heartland import LARGE, balanced, heartland, routes
from .highlands import basin, connected_ridges, connected_sand
from .landforms import bankside_woods, local_woods, style, transpose, valid_regions
from .relief import coastlines, lakes, ranges, streams, oval
from .terrain import Terrain


def distances(geo, roots, blocked):
    """Cost from the nearest reachable source (and not a Euclidean proxy)."""
    cost = [-1] * geo.count
    queue = list(roots)
    for p in queue:
        cost[p] = 0
    for p in queue:
        for q in geo.adj[p]:
            if cost[q] < 0 and q not in blocked:
                queue.append(q)
                cost[q] = cost[p] + 1
    return cost


def settlements(geo, rng, center, water, sea, course):
    """Shuffle buildable land, not sectors or angles. Pair nearby sites on foot."""
    n = geo.size
    margin = 12
    near_water = distances(geo, sorted(water), ()) if water else [n] * geo.count
    shore = distances(geo, sorted(sea), water) if sea else None
    access = distances(geo, [center], water)
    # The market square is on the crossing. Sample both banks using the dry
    # decks, leaving equal space for a 12-step network of exposed seams.
    sites = [[], []]
    for y in range(margin, n-margin):
        for x in range(margin, n-margin):
            p = geo.cell(x, y)
            if (near_water[p] < 13 or geo.dist(p, center) < 31 or access[p] < 1
                    or shore and not (13 <= shore[p] <= 25 and access[p] <= 123)):
                continue
            sites[x > course[y][0]].append(p)
    if not all(sites):
        return ()
    for bank in sites:
        rng.shuffle(bank)
    if not shore:
        # Keep the first two opponents on different shores, but make no
        # assumption about which corner, edge, or biome they will spawn in.
        rng.shuffle(sites)
        for _ in range(25):
            picked = []
            for group in sites * (1 if n == 80 else 2):
                start = rng.randrange(len(group))
                for i in range(min(140, len(group))):
                    p = group[(start+i) % len(group)]
                    if all(geo.square_distance(p, h) >= 900 and abs(access[p]-access[h]) <= n//3
                           for h in picked):
                        picked.append(p)
                        break
                else:
                    break
            else:
                return tuple(picked)
        return ()
    # Independent hamlets on each shore, generally 30–55 cells apart.
    # Proximity along the coast is not a guarantee of access: the finished
    # paths are checked again after foliage and ridgelines have been stamped.
    for _ in range(20):
        picked = []
        order = sites * 2
        rng.shuffle(order)
        for group in order:
            selected = []
            start = rng.randrange(len(group))
            for i in range(min(350, len(group))):
                p = group[(start+i) % len(group)]
                if any(geo.square_distance(p, h) < 900 or abs(access[p]-access[h]) > 50 for h in picked):
                    continue
                for a in selected:
                    if geo.square_distance(a, p) >= 900 and geo.dist(a, p) <= 57:
                        path = geo.route(a, p, water, budget=1800)
                        if path and len(path) <= 78:
                            picked.extend((a, p))
                            break
                else:
                    selected.append(p)
                    continue
                break
            else:
                break
        if len(picked) == 8:
            return tuple(picked)
    return ()


def corridors(geo, homes, sea, bridges, center, occupied):
    """Reserve short walking paths, rather than retrying for a lucky random gap.

    The lakes, ridges and forest edges still have room to force detours, but
    cannot close a settlement's only route to a port or the common market.
    """
    approaches = {q for p in bridges for q in geo.adj[p] if q not in occupied}
    exits = [next(q for q in geo.adj[h] if q not in occupied) for h in homes]
    if sea:
        shore = {q for p in sea for q in geo.adj[p] if q not in occupied
                 and sum(k not in occupied for k in geo.adj[q]) >= 2}
        costs = distances(geo, shore, occupied)
        for p in exits:
            if costs[p] < 0:
                return None
            while costs[p]:
                p = next(q for q in geo.adj[p] if costs[q] == costs[p]-1)
                approaches.add(p)
            approaches.update(geo.around(p, 4))
        for a,b in zip(exits[::2], exits[1::2]):
            path = geo.route(a, b, occupied)
            if path is None or len(path) > 101:
                return None
            approaches.update(path)
    costs = distances(geo, [center], occupied)
    roads = Random(f"trails:{homes}")
    paved = set()
    for p in sorted((approaches | set(exits)) - occupied):
        if costs[p] < 0:
            return None
        while costs[p] and p not in paved:
            paved.add(p)
            # Many shortest routes tie. A seeded descent gives natural
            # bends instead of left-first A* right angles through a wood.
            choices = [q for q in geo.adj[p] if costs[q] == costs[p]-1]
            p = roads.choice(choices)
            approaches.add(p)
    verge = set()
    for p in sorted(approaches):
        verge.update(geo.around(p, 1 if roads.randrange(7) else roads.randint(2, 4)))
    return verge


def supplies(geo, rng, homes):
    """Vary the seam directions but keep both working distance and stock exact."""
    nodes = []
    occupied = set(homes)
    directions = [(1, 0), (0, 1), (-1, 0), (0, -1)]
    for h in homes:
        rng.shuffle(directions)
        for (dx, dy), kind in zip(directions, DEPOSITS):
            length = {"ore": 3, "gold": 2, "wood": 3, "crystal": 2}[kind]
            sign = rng.choice((-1, 1))
            shift = rng.randrange(3)
            distance = (8 if kind == "gold" else 7) - shift
            seam = []
            for i in range(length):
                for j in (0, 1):
                    a, b = distance+i, (shift+j)*sign
                    seam.append(h + a*(dx+dy*geo.size) + b*(-dy+dx*geo.size))
            total = {"ore": 1080, "gold": 340, "wood": len(seam)*TREE_YIELDS, "crystal": 760}[kind]
            nodes.extend((kind, p, total//len(seam)) for p in seam)
            occupied.update(seam)
        local_woods(geo, rng, h, nodes, occupied)
    return nodes


def climate(geo, rng, homes, water, oil, cliffs):
    # A cold front grows preferentially along the highlands. It does not paint
    # white over sand or open water; the snow line follows their contours.
    biomes = bytearray(basin(geo, rng, homes, water, oil), "ascii")
    cold = [p for p in sorted(cliffs) if biomes[p] == ord("f")]
    if not cold:
        cold = [p for p, k in enumerate(biomes) if k == ord("f") and p not in water]
    if not cold:
        return ""
    seeds = rng.sample(cold, min(len(cold), rng.randint(1, 3)))
    target = rng.randint(geo.count//10, geo.count//4)
    seen = set(seeds)
    # A wet fjord or pass can fence off one small patch. Continue on
    # another cold slope instead of ending winter at the first pool.
    while len(seen) < target:
        if not seeds:
            remaining = [p for p, k in enumerate(biomes) if k == ord("f") and p not in water]
            if not remaining:
                break
            seeds.append(rng.choice(remaining))
            seen.add(seeds[0])
        i = rng.randrange(len(seeds))
        p = seeds[i]
        seeds[i] = seeds[-1]
        seeds.pop()
        biomes[p] = ord("n")
        for q in geo.adj[p]:
            if q not in seen and q not in water and biomes[q] == ord("f"):
                seen.add(q)
                seeds.append(q)
    return biomes.decode("ascii")


def woods(geo, rng, reserved, biomes):
    # Grow unions of broad overlapping crowns and strip one cell off the
    # exterior for a harvestable edge. A depleted edge never clears the core.
    n = geo.size
    canopy = set()
    target = rng.randint(geo.count//12, geo.count//6)
    for _ in range(n*2):
        c = rng.randrange(geo.count)
        if c in reserved or biomes[c] == "s":
            continue
        x, y = geo.point(c)
        r = rng.randint(5, max(8, n//13))
        for _ in range(rng.randint(2, 6)):
            canopy.update(p for p in oval(geo, x, y, r, r-2)
                          if p not in reserved and biomes[p] != "s")
            x += rng.randint(-r, r)
            y += rng.randint(-r, r)
        if len(canopy) >= target:
            break
    forest = connected_ridges(geo, {p for p in canopy if all(q in canopy for q in geo.adj[p])})
    rim = {q for p in forest for q in geo.adj[p] if q not in forest}
    return forest, rim


def catchments(geo, reached, homes):
    """The first HQ to a point by a *walkable* route owns its catchment."""
    owners = {}
    for h in homes:
        for q in geo.adj[h]:
            if q in reached:
                owners[q] = h
    queue = list(owners)
    for p in queue:
        for q in geo.adj[p]:
            if q in reached and q not in owners:
                queue.append(q)
                owners[q] = owners[p]
    return owners


def landmarks(geo, rng, reached, homes, post, island_posts, occupied):
    """Connected clearings, away from starts; do not gift all markets to one owner."""
    candidates = []
    for _ in range(1300):
        p = rng.randrange(geo.count)
        if p not in reached or p in occupied or geo.dist(post, p) < 14:
            continue
        if min(geo.dist(h, p) for h in homes) < 18:
            continue
        if all(q in reached and q not in occupied for q in geo.around(p, 2)):
            candidates.append(p)
        if len(candidates) >= 75:
            break
    if not candidates:
        return (), None
    # A research hub on a central but distinct route.
    lab = min(candidates, key=lambda p: max(geo.dist(h, p) for h in homes))
    posts = [post]
    owners = catchments(geo, reached, homes)
    count = rng.randint(3, 4) if island_posts else rng.randint(2, min(4, 2 + len(homes)//2))
    for p in candidates:
        if len(posts) == count:
            break
        if any(geo.dist(p, q) < 18 for q in [*posts, lab]):
            continue
        if len(posts) == 1 and owners.get(p) == owners.get(post):
            continue
        posts.append(p)
    return tuple(posts + island_posts), lab


def trial(seed, attempt, layout):
    from .frontier import flood

    n = 196 if layout in LARGE else 80 if layout == "duel" else 128
    geo = grid(n)
    rng = Random(f"wild:7:{layout}:{seed}:{attempt}")
    profile, turned = style(seed, layout, n)
    if profile != "archipelago" and not Random(f"hydro:7:{layout}:{seed}").randrange(6):
        profile = "lakes"
    sea, islands, ports = coastlines(geo, rng, profile == "archipelago")
    if n == 196 and len(ports) < (2 if profile == "archipelago" else 1):
        return None
    if profile == "lakes":
        # A chain of basins with overland corridors rather than a river
        # running edge to edge. No fictitious crossing in the event stream.
        x = rng.randint(3*n//8, 5*n//8)
        center = geo.cell(x, rng.randint(3*n//8, 5*n//8))
        river, bridges, centers, banks, course = set(), set(), [], set(), [(x, 0)] * n
    else:
        river, bridges, centers, banks, course = streams(geo, rng, profile, sea, islands)
        center = centers[len(centers)//2]
    core, post, reserve = heartland(geo, rng, center)
    core.extend(bankside_woods(geo, center))
    reserve.update(q for _, p, _ in core for q in geo.around(p, 2))
    if not bridges <= river or any(p in sea or p in river or p in islands for _, p, _ in core):
        return None
    water = (river - bridges) | sea
    homes = settlements(geo, rng, center, water, sea, course)
    if not homes:
        return None
    openings = {p for h in homes for p in geo.around(h, 14)}
    nodes = core + supplies(geo, rng, homes)
    occupied = {p for _, p, _ in nodes} | set(homes)
    roads = corridors(geo, homes, sea, bridges, center, water | occupied)
    if roads is None:
        return None
    reserved = openings | banks | reserve | sea | islands | river | roads
    pools = lakes(geo, rng, reserved, profile)
    reserved.update(pools)
    cliffs, passes = ranges(geo, rng, reserved, profile)
    water = pools | river | sea
    climate_map = climate(geo, rng, homes, water, [p for k,p,_ in core if k == "oil"], cliffs)
    if not climate_map or not connected_sand(geo, climate_map):
        return None
    forest, rim = woods(geo, rng, reserved | cliffs | passes, climate_map)
    walls = cliffs | pools | (river - bridges) | sea | forest
    reached = flood(geo, homes[0], walls | occupied | rim)
    # A stand may touch the coast or another ridge. Only exposed edge trees
    # are harvestable. Fill tiny interior voids, never hide inaccessible seams.
    pockets = set(range(geo.count)) - reached - walls - occupied - islands
    enclosed = {p for p in pockets if not any(q in reached for q in geo.adj[p])}
    forest.update(enclosed & rim)
    walls.update(enclosed)
    # Merge enclosed pockets into adjacent vegetation or basins instead of
    # turning every pinhole in the canopy into a freestanding mountain.
    pockets = enclosed - forest
    while pockets:
        patch = [pockets.pop()]
        touches_wood = touches_pool = touches_river = touches_sea = False
        for p in patch:
            for q in geo.adj[p]:
                if q in pockets:
                    patch.append(q)
                    pockets.remove(q)
                touches_wood |= q in forest
                touches_pool |= q in pools
                touches_river |= q in river
                touches_sea |= q in sea
        if not any(climate_map[p] == "s" for p in patch):
            if touches_wood:
                forest.update(patch)
            elif touches_pool:
                pools.update(patch)
            elif touches_river:
                river.update(patch)
            elif touches_sea:
                sea.update(patch)
    passes.intersection_update(reached)
    nodes.extend(("wood", p, TREE_YIELDS) for p in sorted(rim - enclosed))
    posts, lab = landmarks(geo, rng, reached, homes, post, ports, bridges | passes)
    if lab is None or len(posts) - len(ports) < (3 if ports else 2):
        return None
    # Legacy planners expect two lane coordinates even on dry land.
    gates = tuple(p//n for p in centers[:2]) if centers else (n//3, 2*n//3)
    board = Terrain(
        frozenset(walls), tuple(nodes), gates, homes, n,
        7, attempt, tuple(sorted(river)), tuple(sorted(pools)), tuple(sorted(bridges)),
        tuple(centers), climate_map, post, tuple(sorted(passes)), tuple(sorted(sea)),
        tuple(sorted(islands)), tuple(p for _, p, _ in core), profile,
        forest=tuple(sorted(forest)), posts=posts, laboratory=lab,
    )
    return transpose(board) if turned else board


def check(board):
    from .frontier import flood, opening

    geo = grid(board.size)
    resources = {p: k for k, p, _ in board.nodes}
    blocked = board.walls | set(board.homes) | resources.keys()
    if len(blocked) != len(board.walls) + len(board.homes) + len(board.nodes):
        return False
    if not valid_regions(geo, board, blocked, resources):
        return False
    if any(geo.square_distance(h, k) < 900 for i,h in enumerate(board.homes) for k in board.homes[:i]):
        return False
    forest = set(board.forest)
    if len(forest) < geo.count//25 or not forest <= board.walls or board.biomes.count("n") < geo.count//14:
        return False
    if not connected_sand(geo, board.biomes) or (not board.passes and board.geography != "lakes"):
        return False
    if not board.river and not board.lakes:
        return False
    if sum(board.biomes[p] == "n" for p in board.forest) < 12:
        return False
    reached = flood(geo, board.homes[0], blocked)
    islands = set(board.islands)
    if len(reached) + len(blocked) + len(islands) != geo.count:
        return False
    if not set(board.bridges + board.passes) <= reached:
        return False
    if not set(board.bridges) <= set(board.river) or not set(board.crossings) <= set(board.bridges):
        return False
    if any(board.biomes[p] == "s" for p in board.lakes + board.river + board.sea):
        return False
    if any(board.biomes[p] != "s" or min(geo.dist(h, p) for h in board.homes) < 19
           for p, k in resources.items() if k == "oil"):
        return False
    if any(not any(resources.get(q) == k for q in geo.adj[p])
           for p, k in resources.items() if k in ("ore", "gold", "oil")):
        return False
    if not any(k == "wood" and any(q in forest for q in geo.adj[p])
               and any(geo.dist(p, h) <= 24 for h in board.homes)
               for p, k in resources.items()):
        return False
    if any(not any(q in reached for q in geo.adj[p]) for p in resources):
        return False
    if len(board.posts) < 2 or board.posts[0] != board.post or board.laboratory not in reached:
        return False
    if not set(board.posts) <= reached | islands or board.post not in reached:
        return False
    if any(geo.dist(h, p) < 18 for h in board.homes for p in (*board.posts, board.laboratory)):
        return False
    if len(set((*board.posts, board.laboratory))) != len(board.posts) + 1:
        return False
    owners = catchments(geo, reached, board.homes)
    if len({owners[p] for p in board.posts if p in reached}) < 2:
        return False
    costs = [opening(geo, h, blocked, resources) for h in board.homes]
    for kind in (*DEPOSITS, "exit"):
        steps = [c.get(kind, 999) for c in costs]
        if max(steps) > (18 if kind == "exit" else 10) or max(steps) - min(steps) > 1:
            return False
    if board.sea:
        sea = set(board.sea)
        if not (islands.isdisjoint(reached | blocked) and islands.intersection(board.posts)):
            return False
        if len(board.posts) - len(islands.intersection(board.posts)) not in (3, 4):
            return False
        if flood(geo, 0, set(range(geo.count)) - sea) != sea:
            return False
        for r in routes(board, reached):
            if r["coast"] > 38 or r["partner"] > 115 or r["center"] > 156:
                return False
    return balanced(board, reached)
