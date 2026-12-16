"""Frontier v6: a watershed, independently seeded starts and connected resource seams."""

from functools import lru_cache
from random import Random

from .balance import DEPOSITS, TREE_YIELDS
from .biomes import delivery_times, populate
from .grid import grid
from .terrain import Terrain
from .highlands import basin, connected_ridges, connected_sand, ridges, starts

from .heartland import LARGE, balanced, heartland, island_starts, ocean

from .landforms import bankside_woods, channels, coastline, local_woods, style, transpose, valid_regions

GENERATOR = 7


def flood(geo, home, blocked):
    start = next((p for p in geo.adj[home] if p not in blocked), None)
    if start is None:
        return set()
    reached = {start}
    visit = [start]
    for p in visit:
        for q in geo.adj[p]:
            if q not in blocked and q not in reached:
                reached.add(q)
                visit.append(q)
    return reached


def opening(geo, home, blocked, resources):
    """Shortest walking distances to a work tile and the second distinct way out."""
    queue = [(home, 0)]
    visited = {home}
    exits, distances = {}, {}
    x, y = geo.point(home)
    for p, steps in queue:
        if geo.dist(p, home) >= 14:
            dx, dy = p % geo.size - x, p // geo.size - y
            direction = ("E" if dx > 0 else "W") if abs(dx) > abs(dy) else ("N" if dy < 0 else "S")
            exits.setdefault(direction, steps)
            continue
        if steps > 18:
            continue
        for q in geo.adj[p]:
            if q in resources:
                distances.setdefault(resources[q], steps)
            if q not in visited and q not in blocked:
                visited.add(q)
                queue.append((q, steps + 1))
    distances["exit"] = sorted(exits.values())[1] if len(exits) >= 2 else 999
    return distances


def validate(board: Terrain):
    """Require actual walkable approaches, including the landing of each crossing."""
    if board is None:
        return False
    if board.version >= 7:
        from .wilderness import check
        return check(board)
    geo = grid(board.size)
    resources = {p: k for k, p, _ in board.nodes}
    blocked = board.walls | set(board.homes) | resources.keys()
    if len(blocked) != len(board.walls) + len(board.homes) + len(board.nodes):
        return False
    if board.version >= 6 and not valid_regions(geo, board, blocked, resources):
        return False
    approaches = [set(geo.adj[p]) - blocked for p in board.homes]
    if not all(approaches):
        return False
    reached = flood(geo, board.homes[0], blocked)
    if len(reached) + len(blocked) + len(board.islands) != geo.count:
        return False
    if not board.lakes or not board.river or not board.crossings:
        return False
    if not set(board.bridges) <= reached:
        return False
    if board.version >= 6:
        # Without the temporary crossings there must be exactly two connected
        # banks. A cul-de-sac served by only one bridge would flood in isolation.
        high_water = blocked | set(board.bridges)
        crossing = board.crossings[0]
        stride = board.size if board.transposed else 1
        banks = set()
        for direction in (stride, -stride):
            p = crossing
            while p + direction in board.bridges:
                p += direction
            banks.update(flood(geo, p, high_water))
        if banks != reached - set(board.bridges):
            return False
    if any(not any(q in reached for q in geo.adj[p]) for p in resources):
        return False
    if board.version >= 3:
        if board.post not in reached or len(board.biomes) != geo.count:
            return False
        if not {"f", "s"} <= {board.biomes[h] for h in board.homes}:
            return False
        if min(geo.dist(board.post, h) for h in board.homes) < 18:
            return False
        if board.version >= 5 and any(geo.dist(h, p) < 19 for p, k in resources.items() if k == "oil"
                                      for h in board.homes):
            return False
        if not any(k == "oil" for k in resources.values()):
            return False
        if board.version >= 4:
            # Filling a pocket after adding groves can otherwise create a lone
            # cliff disconnected from every crest. Retry the full seed instead.
            mountains = board.walls.difference(board.lakes, board.river, board.sea)
            if not mountains or connected_ridges(geo, mountains) != mountains:
                return False
            if not connected_sand(geo, board.biomes) or not board.passes or not set(board.passes) <= reached:
                return False
            if any(board.biomes[p] == "s" for p in (*board.river, *board.lakes, *board.sea)):
                return False
            if not all(any(resources.get(q) == kind for q in geo.adj[p])
                       for p, kind in resources.items() if kind in ("ore", "gold", "oil")):
                return False
        times = [delivery_times(geo, h, blocked, resources) for h in board.homes]
        if any(max(t[k] for t in times) - min(t[k] for t in times) > 3.61 for k in DEPOSITS):
            return False
    costs = [opening(geo, home, blocked, resources) for home in board.homes]
    for kind in (*DEPOSITS, "exit"):
        distances = [entry.get(kind, 999) for entry in costs]
        if max(distances) > (18 if kind == "exit" else 10):
            return False
        if max(distances) - min(distances) > (2 if kind == "exit" else 1):
            return False
    return board.version < 5 or balanced(board, reached)


def _legacy_channels(geo, homes, rng, modern):
    n = geo.size
    # Row spans overlap even through bends. The river continues *under* bridges.
    count = 3 if len(homes) == 2 else 5
    gates = [((2 * i + 1) * n) // (2 * count) + rng.randint(-7, 7) for i in range(count)]
    if modern:
        gates[count//2] = n//2 + rng.randint(-2, 2)
        if len(homes) == 8:
            gates = gates[1:-1]
    river, bridges, banks, centers = set(), set(), set(), []
    x, offset = n // 2, 0
    width = rng.randint(2, 3)
    for y in range(n):
        if y % 9 == 0:
            offset = rng.randint(-n // 9, n // 9)
        if y % 7 == 0:
            width = rng.randint(2, 3)
        if all(abs(y - g) > 3 for g in gates):
            x += (x < n // 2 + offset) - (x > n // 2 + offset)
        if modern:
            distance = abs(y - gates[len(gates)//2])
            span = max(0, distance - 12) + 2
            x = max(n//2-span, min(n//2+span, x))
            if distance <= 12:
                x = n//2
                width = 2
        strip = {geo.cell(i, y) for i in range(x - width, x + width + 1)}
        river.update(strip)
        if y in gates:
            centers.append(geo.cell(x, y))
        if any(-2 <= y - g <= 1 for g in gates):
            bridges.update(strip)
            banks.update(geo.cell(i, y) for i in range(x - 6, x + 7))
    return river, bridges, centers, banks


def watershed(geo, homes, rng, modern=False, profile=""):
    n = geo.size
    river, bridges, centers, banks = (channels(geo, rng, profile) if profile
                                      else _legacy_channels(geo, homes, rng, modern))
    lakes = set()

    def pool(cx, cy, r):
        # Unions of touching basins make coves, never isolated pixels of water.
        dx, dy = rng.choice(((1, 0), (0, 1), (-1, 0), (0, -1)))
        water = set()
        for i in range(3):
            radius = max(2, r - i)
            a, b = cx + i * (r // 2) * dx, cy + i * (r // 2) * dy
            if min(a, b, n - 1 - a, n - 1 - b) <= radius:
                return
            for x in range(-radius, radius + 1):
                for y in range(-radius, radius + 1):
                    if x * x + y * y <= radius * radius + rng.randrange(radius):
                        water.add(geo.cell(a + x, b + y))
        if any(geo.dist(h, p) < 11 for h in homes for p in water):
            return
        if any(q in river or q in banks for p in water for q in geo.adj[p]):
            return
        lakes.update(water)

    for h in homes:
        x, y = geo.point(h)
        # Some openings overlook water; the facing and shoreline vary by start.
        pool(x + rng.randint(-5, 5), y + rng.choice((-15, 15)), 4)
    for _ in range(n // 10):
        pool(rng.randrange(8, n - 8), rng.randrange(8, n - 8), rng.randint(3, 8))
    return river, lakes, bridges, centers, banks


def candidate(seed, attempt, layout, version=GENERATOR):
    if version >= 7:
        from .wilderness import trial
        return trial(seed, attempt, layout)
    modern = version >= 5
    n = 256 if layout in LARGE else (80 if layout == "duel" else 128)
    if version < 4:
        n = 128 if layout == "duel" else 256
    geo = grid(n)
    salt = {"duel": 0, "ffa": 1, "teams": 2, "eight": 3, "pairs": 4}[layout]
    rng = Random(f"{seed}:{version}:{salt}:{attempt}" if modern else
                 (seed << 16) | (version << 8) | (salt << 6) | attempt)
    # Choose one start independently in each region. No copied quadrant or reflected features.
    homes = island_starts(geo, rng) if layout in LARGE else starts(geo, rng) if version >= 4 else tuple(
        geo.cell(
            rng.randint(18, 30) if n == 128 and i == 0 else
            rng.randint(97, 109) if n == 128 else
            rng.randint(59, 79) if i % 2 == 0 else rng.randint(176, 196),
            rng.randint(45, 82) if n == 128 else
            rng.randint(59, 79) if i < 2 else rng.randint(176, 196),
        )
        for i in range(2 if n == 128 else 4)
    )
    if modern and n == 80:
        ys = [rng.randint(23, 28), rng.randint(51, 56)]
        rng.shuffle(ys)
        homes = (geo.cell(rng.randint(14, 16), ys[0]), geo.cell(rng.randint(63, 65), ys[1]))
    profile, turned = style(seed, layout, n) if version >= 6 else ("", False)
    river, lakes, bridges, centers, banks = watershed(geo, homes, rng, modern, profile)
    sea, islands = ocean(geo, rng, homes) if layout in LARGE else (set(), set())
    if profile == "archipelago":
        coastline(geo, rng, sea, islands, homes)
    core, square, reserve = [], None, set()
    if modern:
        core, square, reserve = heartland(geo, rng, centers[len(centers)//2])
        if version >= 6:
            woods = bankside_woods(geo, centers[len(centers)//2])
            core.extend(woods)
            reserve.update(p for _, c, _ in woods for p in geo.around(c, 2))
        lakes.difference_update(reserve, islands, sea)
        for h in homes:
            lakes.difference_update(geo.around(h, 14))
    passes = set()
    slopes = set()
    for _ in range(0 if version >= 4 else n * n // 330):
        center = rng.randrange(geo.count)
        radius = rng.randint(2, 6)
        for p in geo.around(center, radius):
            if geo.dist(p, center) < radius or rng.randrange(3):
                slopes.add(p)
    openings = {p for h in homes for p in geo.around(h, 14 if modern else 13)}
    if version >= 4:
        reserved = openings | banks | lakes | river | sea | islands | reserve
        slopes, passes = ridges(geo, rng, reserved)
        if profile == "divide":
            # Additional longitudinal spurs force detours between the narrow
            # crossing lanes. Preserve the landings of every existing pass.
            def turn(p):
                return p % n * n + p // n

            scars, notches = ridges(geo, rng, set(map(turn, reserved | slopes | passes)))
            slopes.update(map(turn, scars))
            passes.update(map(turn, notches))
    slopes.difference_update(openings, banks, lakes, river)
    walls = slopes | lakes | (river - bridges) | sea
    nodes = list(core)
    occupied = walls | banks | set(homes) | passes | reserve | islands

    def vein(kind, start, dx, dy, sign, length, near=False):
        # A bending, ragged spine. Each new column touches the previous one;
        # at most two tiles per column keeps an exposed working face on each.
        x, y = geo.point(start)
        tiles, bend = [], 0
        for i in range(length):
            edge = bend + rng.choice((-1, 0, 1)) if i else 1
            if near:
                edge = max(0, min(2, edge))
                if modern and kind == "wood":
                    edge = (1, 1, 2, 2)[i]
            for j in range(min(bend, edge), max(bend, edge) + 1):
                a, b = x + dx * i - dy * sign * j, y + dy * i + dx * sign * j
                if not 1 <= a < n - 1 or not 1 <= b < n - 1:
                    return False
                p = geo.cell(a, b)
                if any(p + shift in occupied for shift in (-n-1, -n, -n+1, -1, 0, 1, n-1, n, n+1)):
                    return False
                if not near and p in openings:
                    return False
                tiles.append(p)
            bend = edge
        stock = {"ore": 270, "crystal": 190, "gold": 85, "wood": TREE_YIELDS}[kind]
        if modern and near and kind != "wood":
            total = {"ore": 1080, "crystal": 760, "gold": 340}[kind]
            stock, extra = divmod(total, len(tiles))
            nodes.extend((kind, p, stock + (i < extra)) for i, p in enumerate(tiles))
        else:
            nodes.extend((kind, p, stock) for p in tiles)
        occupied.update(tiles)
        return True

    directions = [(1, 0), (-1, 0), (0, -1), (0, 1)]
    for h in homes:
        hx, hy = geo.point(h)
        rng.shuffle(directions)
        for (dx, dy), kind in zip(directions, DEPOSITS):
            length = {"ore": 3, "crystal": 2, "gold": 2, "wood": 4 if modern else 5}[kind]
            for _ in range(12):
                # Vary the approach angle without changing the walking budget.
                sign = rng.choice((-1, 1))
                offset = rng.randint(0, 2)
                distance = (7 if kind != "gold" else 8) - offset
                start = geo.cell(hx + dx * distance - dy * sign * offset,
                                 hy + dy * distance + dx * sign * offset)
                if vein(kind, start, dx, dy, sign, length, True):
                    break
        if version >= 6:
            local_woods(geo, rng, h, nodes, occupied)
            continue
        for kind in (("wood",) if version >= 4 else DEPOSITS):
            for _ in range(30):
                dx, dy = rng.choice(directions)
                a, b = rng.randint(14, 21), rng.randint(-10, 10)
                x, y = hx + a * dx - b * dy, hy + a * dy + b * dx
                if 0 < x < n - 1 and 0 < y < n - 1:
                    if vein(kind, geo.cell(x, y), dx, dy, 1, rng.randint(3, 6)):
                        break
    # Wild seams are only part of historical generator versions 2–5.
    seams = ["ore", "crystal", "gold"] * (1 if n == 80 else 2) + ["wood"] * (geo.count // 530)
    wild_seams = len(seams) if version >= 4 else geo.count // 265
    for i in range(wild_seams if version < 6 else 0):
        kind = seams[i] if version >= 4 else rng.choice(("wood", "wood", "wood", "ore", "crystal", "gold"))
        length = rng.randint(4, 9) if kind == "wood" else rng.randint(4 if version >= 4 else 2, 5)
        for _ in range(10):
            dx, dy = rng.choice(directions)
            if vein(kind, rng.randrange(geo.count), dx, dy, rng.choice((-1, 1)), length):
                break
    biomes, post = "", None
    if version >= 6:
        biomes = basin(geo, rng, homes, river | lakes | sea, [p for k,p,_ in core if k == "oil"])
        post = square
    elif version >= 3:
        biomes, post = populate(geo, rng, homes, centers, banks, walls, nodes, occupied, openings,
                                 water=river | lakes | sea if version >= 4 else None, square=square)
    blocked = walls | set(homes) | {p for _, p, _ in nodes}
    reached = flood(geo, homes[0], blocked)
    walls.update(p for p in range(geo.count) if p not in blocked and p not in reached and p not in islands)
    if version >= 3:
        # Keep the new canopy edible even beside a previously disconnected pocket.
        # Removing an inaccessible tree cannot leave an isolated walkable cell:
        # turn it into non-harvestable terrain instead and preserve connectivity.
        for kind, p, _ in nodes:
            if kind == "wood" and not any(q in reached for q in geo.adj[p]):
                walls.add(p)
        nodes = [node for node in nodes if node[1] not in walls]
    if sea:
        # A tiny land pocket cut off by a cliff at the coast belongs to the
        # inlet, not to an isolated one-cell mountain.
        fragments = walls - lakes - river - sea
        fragments -= connected_ridges(geo, fragments)
        for water in (sea, lakes):
            queue = [p for p in fragments if any(q in water for q in geo.adj[p])]
            for p in queue:
                if p in fragments:
                    water.add(p)
                    fragments.remove(p)
                    queue.extend(geo.adj[p])
        # Tidal pools completely surrounded by an island are lakes, not ports.
        navigable = flood(geo, 0, set(range(geo.count)) - sea)
        lakes.update(sea - navigable)
        sea = navigable
    board = Terrain(
        frozenset(walls), tuple(nodes), tuple(p // n for p in centers[:2]), homes, n,
        version, attempt, tuple(sorted(river)), tuple(sorted(lakes)), tuple(sorted(bridges)),
        tuple(centers), biomes, post, tuple(sorted(passes)),
        tuple(sorted(sea)), tuple(sorted(islands)), tuple(p for _, p, _ in core), profile,
    )
    return transpose(board) if turned else board


@lru_cache(maxsize=6)
def frontier(seed, layout="duel"):
    for attempt in range(64):
        board = candidate(seed, attempt, layout)
        if validate(board):
            return board
    raise ValueError("Не удалось построить связанную карту")
