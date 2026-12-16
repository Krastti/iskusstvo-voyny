"""Public river changes. One clock per match, independent of AI or draw order."""

from dataclasses import replace
from random import Random

WARNING = 45  # game seconds


def next_warning(game):
    """Absolute ticks are saved: loading, pausing and ×8 never reroll weather."""
    if game.board.version < 6 or not game.options.events_enabled or not game.board.crossings:
        return None
    clock = Random(f"calendar:6:{game.options.seed}:{game.options.layout}:{game.season}")
    gap = clock.randint(180, 300) if not game.season else clock.randint(300, 480)
    return game.tick + gap * game.hz


def _axis(board, p):
    return p % board.size if board.transposed else p // board.size


def _ford(game, rng):
    """Find a two-row landing on real dry ground on BOTH sides of the river."""
    b, n = game.board, game.board.size
    rows = {}
    for p in b.river:
        rows.setdefault(_axis(b, p), []).append(p)
    gates = [_axis(b, p) for p in b.crossings]
    if len(gates) < 2:
        return None
    stride = n if b.transposed else 1
    # Prefer the two gaps on either side of the central market.
    lanes = list(range(gates[0]+5, gates[-1]-4))
    rng.shuffle(lanes)
    middle = gates[len(gates)//2]
    lanes.sort(key=lambda i: abs(i-middle) > n//6)
    sea = set(b.sea)
    for i in lanes:
        if min(abs(i-y) for y in gates) < 5:
            continue
        a, c = rows.get(i), rows.get(i+1)
        if not a or not c:
            continue
        if b.version >= 7:
            # One ford cannot open two distinct channels, or turn the
            # length of a tributary into a road. Require two touching spans.
            if any(len(row) > 11 or row[-1] - row[0] != (len(row)-1) * stride for row in (a, c)):
                continue
            # Compare the perpendicular coordinates, not packed cell IDs:
            # the offset of every horizontal row is different.
            lo, hi = ((row[0] // stride % n, row[-1] // stride % n) for row in (a, c))
            if min(lo[0], hi[0]) == 0 or max(lo[1], hi[1]) == n-1:
                continue
            if lo[1] < hi[0] or hi[1] < lo[0]:
                continue
        if any(p in game.blocks for row in (a, c) for p in (row[0]-stride, row[-1]+stride)):
            continue
        if not sea.isdisjoint(a+c):
            continue
        return a[len(a)//2], sorted(a+c)
    return None


def _forecast(game):
    b = game.board
    if not b.crossings:
        game.next_weather = None
        return
    rng = Random(f"river:6:{game.options.seed}:{game.options.layout}:{game.season}")
    # Alternate kinds from a seeded first event. A cliff-bound river may
    # legitimately have no place to open a ford, so use a flood instead.
    landing = _ford(game, rng) if (game.season + game.options.seed) % 2 else None
    if landing:
        pos, tiles = landing
        kind, text = "ford", "Уровень воды упадёт: откроется новый брод"
    else:
        pos = rng.choice(b.crossings)
        tiles = [p for p in b.bridges if -2 <= _axis(b, p) - _axis(b, pos) <= 1]
        kind, text = "flood", "Паводок закроет переправу: выберите обход"
    tick = game.tick + WARNING * game.hz
    game.world_event = dict(kind=kind, phase="warning", pos=pos, tiles=tiles,
                            tick=tick, end=tick + rng.randint(100, 160) * game.hz)
    game.notice(-1, f"Через {WARNING} с · {text}", pos)
    game.next_weather = tick


def _reshape(board, event, opening):
    # Terrain instances come from the shared frontier cache. Never mutate one.
    cells = set(event["tiles"])
    points, bridges = set(board.crossings), set(board.bridges)
    if opening:
        points.add(event["pos"])
        bridges.update(cells)
    else:
        points.discard(event["pos"])
        bridges.difference_update(cells)
    crossings = tuple(sorted(points, key=lambda p: _axis(board, p)))
    return replace(board, walls=board.walls - cells if opening else board.walls | cells,
                   bridges=tuple(sorted(bridges)), crossings=crossings,
                   gates=tuple(_axis(board, p) for p in crossings[:2]))


def original_board(game):
    """Replays start before the first event, even when saved in a flood."""
    event = game.world_event
    if event and event["phase"] == "active":
        return _reshape(game.board, event, event["kind"] == "flood")
    return game.board


def _safe_banks(game, cells):
    """Check every free neighbour of the cut, not only the two starting HQs.

    If the banks are still connected without these cells, removing the deck
    cannot split any existing route. Do this at activation, after construction.
    """
    adj = game.geo.adj
    border = {q for p in cells for q in adj[p]} - cells - game.blocks
    if len(border) < 2:
        return False
    todo = [border.pop()]
    seen = game.blocks | cells | set(todo)
    for p in todo:
        for q in adj[p]:
            if q not in seen:
                seen.add(q)
                border.discard(q)
                if not border:
                    return True
                todo.append(q)
    return False


def _evacuate(game, cells):
    """Reserve distinct nearest dry cells first; no drowned or stacked actors."""
    occupied = {u.pos for u in game.actors.values()}
    moves = []
    for u in game.actors.values():
        if u.pos not in cells:
            continue
        if not u.unit:
            return False
        todo, seen = [u.pos], {u.pos}
        for p in todo:
            if p not in cells and p not in occupied:
                moves.append((u, p))
                occupied.add(p)
                break
            for q in game.geo.adj[p]:
                if q not in seen and q not in game.blocks:
                    todo.append(q)
                    seen.add(q)
        else:
            return False
    for u, p in moves:
        u.pos = p
        u.path.clear()
    return True


def _apply(game, opening):
    event = game.world_event
    cells = set(event["tiles"])
    if opening:
        game.blocks.difference_update(cells)
    else:
        if not _safe_banks(game, cells) or not _evacuate(game, cells):
            return False
        game.blocks.update(cells)
    # A shorter way can only replace an existing river crossing. Do not send
    # unrelated local workers back through A* on the same simulation tick.
    affected = set(game.board.bridges) if opening else cells
    for u in game.actors.values():
        if u.path and not affected.isdisjoint(u.path):
            u.path.clear()
            u.retry = 0
    game.board = _reshape(game.board, event, opening)
    game.terrain_revision += 1
    return True


def advance_weather(game):
    event = game.world_event
    if not event:
        _forecast(game)
        return
    start = event["phase"] == "warning"
    flood = event["kind"] == "flood"
    if _apply(game, start != flood):
        if start:
            event["phase"] = "active"
            game.next_weather = event["end"]
            text = "Паводок · переправа закрыта" if flood else "Межень · брод открыт"
            game.notice(-1, text, event["pos"])
            return
        text = "Паводок отступил · переправа открыта" if flood else "Вода вернулась · брод закрыт"
    elif start:
        text = "Паводок миновал переправу · путь остался открыт"
    else:
        # A player may have built on the last detour. Keep a safe crossing
        # rather than sealing a region; retry at low frequency, including on load.
        game.next_weather = event["end"] = game.tick + game.hz * 30
        return
    game.notice(-1, text, event["pos"])
    game.world_event = None
    game.season += 1
    game.next_weather = next_warning(game)
