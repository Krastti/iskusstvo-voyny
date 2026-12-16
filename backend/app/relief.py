"""Frontier v7: form the land and drain it before looking for settlement sites."""

from math import sin

from .highlands import connected_ridges


def oval(geo, x, y, w, h):
    """Integer spans, clipped before indexing; shallow ellipses can touch an edge."""
    for j in range(max(-h, -y), min(h + 1, geo.size - y)):
        width = int(w * (1 - (j / h) ** 2) ** .5)
        yield from range(geo.cell(max(0, x-width), y+j), geo.cell(min(geo.size, x+width+1), y+j))


def _shoal(geo, rng, x, y, r):
    # Overlapping lobes keep a wide, connected beach on every island.
    patch = set(oval(geo, x, y, r, r-1))
    for _ in range(rng.randint(2, 5)):
        a, b = rng.randint(-r+1, r-1), rng.randint(-r+1, r-1)
        if a*a + b*b < r*r:
            patch.update(oval(geo, x+a, y+b, r//2, r//2))
    return patch


def coastlines(geo, rng, archipelago):
    """An ocean with peninsulas and long gulfs cut INTO the land mass.

    A reach is stamped from its mouth to its head, not behind a pre-set spawn.
    Place islands in the actual sea, checking the entire surrounding channel.
    """
    n = geo.size
    sea, islands, ports = set(), set(), []
    if n < 196:
        return sea, islands, ports
    for side in range(4):
        phase, phase2 = rng.random()*6, rng.random()*6
        depth = rng.randint(8, 18)
        for t in range(n):
            width = max(4, round(depth + 4*sin(t/10+phase) + 2*sin(t/4+phase2)))
            for d in range(width):
                p = d if side < 2 else n-1-d
                sea.add(geo.cell(p, t) if side % 2 else geo.cell(t, p))
    # Unrelated lengths, angles and widths across and along the coast. Some
    # channels contain multiple skerries, others a single large island.
    arms = [(sign, offset) for sign in (-1, 1) for offset in (-1, 1)]
    rng.shuffle(arms)
    arms = arms[:rng.randint(2, 4) if archipelago else rng.randint(1, 2)]
    for index, (sign, offset) in enumerate(arms):
        end = (rng.randint(64, 77) if not index else rng.randint(42, 69)) if archipelago else rng.randint(29, 48)
        y = n//2 + offset*rng.randint(30, 55)
        radius = rng.randint(19, 26) if archipelago else rng.randint(10, 15)
        slip = rng.uniform(-.34, .34)
        phase = rng.random()*6
        path = []
        for d in range(0, end+1, 2):
            x = d if sign == 1 else n-1-d
            b = round(y + slip*d + 8*sin(d/13+phase))
            b = max(23, min(n-24, b))
            width = radius + round(2*sin(d/8+phase))
            sea.update(oval(geo, x, b, min(width, 10), width))
            path.append((x, b))
        scale = rng.randint(9, 14) if archipelago else rng.randint(4, 6)
        for i in range(len(path)-5, 6, -rng.randint(12, 16)):
            x, y = path[i]
            island = _shoal(geo, rng, x, y, scale)
            if all(p in sea and all(q in sea for q in geo.adj[p]) for p in island):
                islands.update(island)
                sea.difference_update(island)
                ports.append((len(island), geo.cell(x, y)))
            scale = rng.randint(4, 7)
    anchors = [p for _, p in sorted(ports, reverse=True)[:3]]
    return sea, islands, anchors


def streams(geo, rng, profile, sea, islands):
    """Channels may run across both shores, drain a massif or split into arms.

    The market uses one dry crossing with open approaches. Other decks are
    laid on local stretches of river; their spacing and width are independent.
    """
    n = geo.size
    x0 = n//2 + rng.randint(-n//13, n//13)
    y0 = n//2 + rng.randint(-n//13, n//13)
    extent = 6 if n < 196 else 27
    steps = 1 if n == 80 or profile == "divide" else rng.choice((1, 2, 2, 3))
    if profile == "delta":
        steps = 2 if n == 80 else 3
    step = (min(y0, n-1-y0)-extent)//steps
    gates = [y0 + sign*(i*step - rng.randint(0, step//4))
             for sign in (-1, 1) for i in range(1, steps+1)] + [y0]
    gates.sort()
    river, decks, banks, centers, course = set(), set(), set(), [], []
    # In a mountain basin a spring may start inland instead of spanning the
    # entire map; delta and valley courses can change width along their length.
    source = rng.randint(2, gates[0]-3) if profile == "divide" and n == 196 else 0
    x, width = x0, 2
    for y in range(n):
        d = abs(y-y0)
        if y % 9 == 0:
            limit = n//5 if n != 196 else n//11
            target = x0 + rng.randint(-limit, limit)
            breadth = rng.randint(2, 5) if profile == "valley" else rng.randint(1, 3)
        if min(abs(y-g) for g in gates) > 3:
            x += (x < target) - (x > target)
            width += (width < breadth) - (width > breadth)
        deviation = max(0, d-12)
        x = max(x0-deviation, min(x0+deviation, x))
        if not deviation:
            width = 2
        course.append((x, width))
        if y < source:
            continue
        strip = {geo.cell(i, y) for i in range(x-width, x+width+1)}
        river.update(strip)
        for side in (-1, 1):
            margin = 1 + round(1.5 + 1.5*sin((y+side*x)/5))
            banks.update(geo.cell(x+side*(width+i), y) for i in range(1, margin+1))
        if y in gates:
            centers.append(geo.cell(x, y))
        if any(-2 <= y-g <= 1 for g in gates):
            decks.update(strip)
            banks.update(geo.cell(i, y) for i in range(x-width-3, x+width+4))
    # Meandering tributaries, some with a lake head and some curving back
    # into the stem. Never overwrite a bridge or the central deposits.
    limits = {"divide": (0, 1), "delta": (2, 5), "valley": (1, 3), "archipelago": (0, 3)}
    candidates = [i for i in range(source+3, n-3)
                  if abs(i-y0) > 14 and all(abs(i-g) > 4 for g in gates)]
    rng.shuffle(candidates)
    used = []
    count = rng.randint(*limits[profile])
    for y in candidates:
        if len(used) >= count:
            break
        sign = rng.choice((-1, 1))
        if any(abs(y-u) < 11 and sign == s for u, s in used):
            continue
        x = course[y][0]
        span = min(rng.randint(n//8, n//3), (x if sign < 0 else n-1-x)-5)
        branch = set()
        b = y
        for i in range(span):
            a = x + sign*i
            b = min(n-5, max(4, b + rng.choice((-1, 0, 0, 1))))
            branch.update(geo.cell(a, k) for k in range(b-1, b+2))
        r = rng.randint(2, 5)
        branch.update(oval(geo, a, b, r, r))
        if branch & (decks | islands) or any(abs(p%n-x0) <= 14 and abs(p//n-y0) <= 12 for p in branch):
            continue
        river.update(branch)
        used.append((y, sign))
    if profile == "delta":
        # Split the stream around a broad sandbar, inland of the mouth.
        # The companion channel can be crossed by walking around its head;
        # it is not an invisible second deck at every main-stem bridge.
        into = rng.choice((-1, 1))
        sign = rng.choice((-1, 1))
        join = y0 + 15*into
        length = n-join if into == 1 else join+1
        x = course[join][0]
        offset = rng.randint(n//8, n//5)
        for i in range(length):
            y = join + i*into
            target = course[y][0] + sign*min(offset, i*2)
            x += max(-2, min(2, target-x))
            x = max(3, min(n-4, x))
            river.update(geo.cell(j, y) for j in range(x-1, x+2))
    river.difference_update(sea, islands)
    return river, decks, centers, banks, course


def lakes(geo, rng, forbidden, profile):
    """Separate basins and elongated chains occupy unclaimed catchments."""
    n = geo.size
    water = set()
    if profile == "divide":
        count = rng.randint(0, 2)
    elif profile == "lakes":
        count = rng.randint(n//5, n//3)
    else:
        count = rng.randint(1, n//9) if profile != "valley" else rng.randint(n//12, n//6)
    for _ in range(count * 4):
        if not count:
            break
        x, y = rng.randrange(6, n-6), rng.randrange(6, n-6)
        r = rng.randint(3, max(5, n//12))
        pool = set(oval(geo, x, y, r, rng.randint(3, r)))
        for _ in range(rng.randint(0, 4)):
            x += rng.randint(-r, r)
            y += rng.randint(-r, r)
            pool.update(oval(geo, x, y, r//2+1, r//2+1))
        if pool.isdisjoint(forbidden):
            water.update(pool)
            count -= 1
    return water


def ranges(geo, rng, reserved, profile):
    """Choose free, winding ridgelines in either orientation, then cut passes."""
    n = geo.size
    cliffs, passes = set(), set()
    scale = {"valley": 1, "delta": 1, "divide": 4, "archipelago": 2, "lakes": 1}[profile]
    count = rng.randint(1, n//40+1) + scale
    if profile == "lakes" and rng.randrange(2):
        return cliffs, passes
    for _ in range(count):
        options = []
        for _ in range(25):
            turned = rng.randrange(2)
            step, perp = (n, 1) if turned else (1, n)
            length = rng.randint(n//4, n//2)
            a, b = rng.randint(3, n-length-3), rng.randint(6, n-7)
            mid = rng.randint(length//3, 2*length//3)
            ridge = []
            for i in range(length):
                if not i % 4:
                    drift = rng.choice((-1, 0, 0, 1))
                b = min(n-7, max(6, b+drift))
                ridge.append((a+i)*step + b*perp)
            cut = {ridge[mid] + da*step + db*perp for da in (0, 1) for db in range(-4, 5)}
            if not cut.isdisjoint(reserved) or not cut.isdisjoint(cliffs) or not cut.isdisjoint(passes):
                continue
            score = sum(p not in reserved and p not in cliffs and p not in passes for p in ridge)
            options.append((score, ridge, cut))
        if options:
            _, ridge, cut = max(options, key=lambda a: a[0])
            spine = {q for p in ridge for q in geo.around(p, rng.choice((1, 2, 2, 3)))}
            cliffs.update(spine - reserved)
            passes.update(cut)
    return connected_ridges(geo, cliffs-passes), passes
