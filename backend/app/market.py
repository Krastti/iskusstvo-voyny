"""One open plaza, team control, individual wallets; no periodic free income."""

from .balance import CAPTURE_SECONDS, POST_RADIUS
from .grid import bit


def occupants(game):
    if game.board.post is None or game.truce:
        return set()
    return {game.alliances[u.side] for u in game.actors.values()
            if u.unit and game.geo.square_distance(u.pos, game.board.post) <= POST_RADIUS ** 2}


def control(game):
    state = game.market
    if game.board.post is None or game.truce:
        return
    present = occupants(game)
    if len(present) > 1:
        return  # A disputed capture is suspended, not reset or completed.
    side = next(iter(present), None)
    if side is None or side == state["owner"]:
        state.update(claim=None, held=0)
        return
    if side != state["claim"]:
        state.update(claim=side, held=0)
    state["held"] += 1
    if state["held"] >= CAPTURE_SECONDS * game.hz:
        previous = state["owner"]
        state.update(owner=side, held=0, claim=None)
        for player, alliance in enumerate(game.alliances):
            if alliance == side:
                game.notice(player, "Торговый пост под нашим контролем", game.board.post)
            elif alliance == previous:
                game.notice(player, "Потерян торговый пост", game.board.post)


def hiring_cell(game):
    """The plaza stays walkable. Never overlap a unit, building or resource."""
    busy = game.blocks | {u.pos for u in game.actors.values()}
    return next((p for p in (game.board.post, *game.geo.adj[game.board.post]) if p not in busy), None)


def plaza(game, side):
    pos = game.board.post
    if pos is None:
        return None
    state = game.market
    alliance = game.alliances[side] if side is not None else None
    # Position is a public landmark. Ownership, presence, timer and deals are not.
    visible = side is None or bool(game.eyes[side] & bit(pos))
    ours = side is not None and state["owner"] == alliance
    data = dict(pos=pos, visible=visible, ours=ours, radius=POST_RADIUS)
    if visible:
        present = occupants(game)
        data.update(owner=state["owner"], claim=state["claim"], held=state["held"],
                    contested=len(present) > 1, staffed=present == {state["owner"]})
    if ours:
        data["ready"] = state["ready"][side]
        data["hireReady"] = state.get("hire", {}).get(str(side), 0)
        if data.get("staffed"):
            data["room"] = hiring_cell(game) is not None
    return data
