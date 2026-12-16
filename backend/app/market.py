"""Public landmarks. Alliances capture together; orders and wallets are private."""

from functools import lru_cache

from .balance import CAPTURE_SECONDS, POST_RADIUS, RESOURCES
from .grid import bit


def posts(board):
    if board.post is None:
        return ()
    return board.posts or (board.post,)


def landmarks(board):
    lab = board.laboratory
    return (*posts(board), lab) if lab is not None else posts(board)


def new_market(board, count):
    def record():
        return dict(owner=None, claim=None, held=0, ready=[0] * count)

    # Keep the original record at the root for old SQLite games. Extra
    # positions use string keys so saving through JSON preserves the state.
    state = record()
    extra = [p for p in landmarks(board) if p != board.post]
    if extra:
        state["sites"] = {str(p): record() for p in extra}
    return state


def site(game, pos):
    return game.market if pos == game.board.post else game.market["sites"][str(pos)]


def lose_control(game, alliance):
    for pos in landmarks(game.board):
        state = site(game, pos)
        if state["owner"] == alliance:
            state["owner"] = None
        if state["claim"] == alliance:
            state.update(claim=None, held=0)


def self_study(game, side):
    # Manual and LAN seats are marked 'human' for the AI dispatcher, but a
    # human can also choose Reactor at match creation.
    team = game.teams[side]
    profile = (game.options.profiles[side] if team.profile == "human" and game.options.profiles
               else team.profile)
    return profile == "reactor" and game.board.version >= 7


def occupants(game, pos=None):
    if pos is None:
        pos = game.board.post
    if pos is None or game.truce:
        return set()
    return {game.alliances[u.side] for u in game.actors.values()
            if u.unit and game.geo.square_distance(u.pos, pos) <= POST_RADIUS ** 2}


def refund_lab(team):
    product = team.lab_job["product"]
    price = team.prices["archive" if product == "synthesis" else product]
    for k in RESOURCES:
        setattr(team, k, getattr(team, k) + getattr(price, k))
    team.lab_job = None


def deliver_lab(game, pos, owner):
    # Finish on the same tick as a normal building queue. If the plaza is
    # empty, disputed or blocked, await the garrison rather than dropping a unit.
    for player, team in enumerate(game.teams):
        job = team.lab_job
        if not job or game.alliances[player] != owner or game.tick + 1 < job["end"]:
            continue
        product = job["product"]
        if product == "synthesis":
            team.upgrades.append(product)
        else:
            cell = hiring_cell(game, pos)
            if cell is None:
                continue
            game.spawn(product, player, cell)
            team.stats["produced"] += 1
        team.lab_job = None
        game.notice(player, "Лаборатория: " + team.prices[product].label + " · готово", pos)


@lru_cache(maxsize=32)
def _plazas_by_tile(geo, locations):
    # The static footprints are tiny. A single actor pass per tick now suffices
    # even with eight armies; overlapping plazas (if any) remain independent.
    tiles = {}
    for pos in locations:
        for p in geo.around(pos, POST_RADIUS * 2):
            if geo.square_distance(p, pos) <= POST_RADIUS ** 2:
                tiles.setdefault(p, []).append(pos)
    return tiles


def control(game):
    locations = landmarks(game.board)
    if game.truce or not locations:
        return
    lab = game.board.laboratory
    tiles = _plazas_by_tile(game.geo, locations)
    here = {pos: set() for pos in locations}
    for obj in game.actors.values():
        if obj.pos in tiles and obj.unit:
            for pos in tiles[obj.pos]:
                here[pos].add(game.alliances[obj.side])
    for pos, present in here.items():
        state = site(game, pos)
        if len(present) > 1:
            continue  # Disputes suspend capture for this plaza only.
        side = next(iter(present), None)
        if side is None or side == state["owner"]:
            state.update(claim=None, held=0)
            if pos == lab and side is not None:
                deliver_lab(game, pos, side)
            continue
        if side != state["claim"]:
            state.update(claim=side, held=0)
        state["held"] += 1
        if state["held"] < CAPTURE_SECONDS * game.hz:
            continue
        previous = state["owner"]
        state.update(owner=side, held=0, claim=None)
        for player, alliance in enumerate(game.alliances):
            if alliance == side:
                title = "Заброшенная лаборатория" if pos == lab else "Торговый пост"
                game.notice(player, title + " под нашим контролем", pos)
            elif alliance == previous:
                text = "Потеряна лаборатория" if pos == lab else "Потерян торговый пост"
                if pos == lab and game.teams[player].lab_job:
                    refund_lab(game.teams[player])
                    text += " · незавершённый заказ возвращён"
                game.notice(player, text, pos)


def hiring_cell(game, pos=None):
    """The plaza stays walkable. Never overlap a unit, building or resource."""
    if pos is None:
        pos = game.board.post
    busy = game.blocks | {u.pos for u in game.actors.values()}
    # Prefer the camera-facing side so the archive roof does not conceal
    # recruits. Existing trade-post spawn order is part of the replay format.
    adjacent = game.geo.adj[pos]
    order = (*reversed(adjacent), pos) if pos == game.board.laboratory else (pos, *adjacent)
    return next((p for p in order if p not in busy), None)


def plaza(game, side, pos=None):
    if pos is None:
        pos = game.board.post
    if pos is None:
        return None
    state = site(game, pos)
    alliance = game.alliances[side] if side is not None else None
    # Position is a public landmark. Ownership, presence, timer and deals are not.
    visible = side is None or bool(game.eyes[side] & bit(pos))
    ours = side is not None and state["owner"] == alliance
    data = dict(pos=pos, visible=visible, ours=ours, radius=POST_RADIUS)
    if visible:
        present = occupants(game, pos)
        data.update(owner=state["owner"], claim=state["claim"], held=state["held"],
                    contested=len(present) > 1, staffed=present == {state["owner"]})
    if ours:
        data["ready"] = state["ready"][side]
        data["hireReady"] = state.get("hire", {}).get(str(side), 0)
        if data.get("staffed"):
            data["room"] = hiring_cell(game, pos) is not None
    return data
