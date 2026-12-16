"""Whole-game acceptance checks: no sandbox scenario, money grants or teleports."""
from app.balance import HIRE_SECONDS
from app.simulation import Game
from app.storage import Store


def watch(seed, profiles=None, layout="duel"):
    options = dict(mode="watch", layout=layout, seed=seed, map="frontier")
    if profiles is not None:
        options["profiles"] = profiles
    return Game(options)


def ok_for(game, side, action, product=None):
    return [entry for entry in game.log if entry["ok"] and entry["side"] == side
            and entry["data"]["action"] == action
            and (product is None or entry["data"].get("product") == product)]


def test_reactor_reaches_late_stage_in_a_complete_duel():
    game = watch(17, ["reactor", "bastion"])
    while not game.result:
        game.step()
    team = game.teams[0]
    assert team.stats["gold"] and team.stats["oil"]
    assert {"gemcraft", "goldcraft", "nova"} <= set(team.upgrades)
    assert ok_for(game, 0, "prepare", "sun")
    assert not ok_for(game, 0, "prepare", "basic")
    assert not ok_for(game, 0, "prepare", "pulse")
    assert ok_for(game, 0, "activate")
    assert any("Реактор · Utility AI" in e["text"] and "поздн" in e["text"] for e in game.events)


def test_granite_researches_then_hires_at_opening():
    game = watch(91, ["reactor", "granite"])
    while game.tick <= (HIRE_SECONDS + 45) * game.hz and not game.result:
        game.step()
    assert "gemcraft" in game.teams[1].upgrades
    hires = ok_for(game, 1, "hire")
    assert hires and hires[0]["tick"] == HIRE_SECONDS * game.hz
    assert not ok_for(game, 1, "train", "shooter")


def test_commander_boards_and_lands_through_sqlite_reload(tmp_path):
    game = watch(42, layout="eight")
    # Default Cedar finds a shorter crossing in this ordinary ocean match.
    while game.tick < 270 * game.hz and not any(team.ship for team in game.teams):
        game.step()
    launched = [(i, t.ship) for i, t in enumerate(game.teams) if t.ship]
    assert launched, "No commander found a viable water shortcut"
    side, trip = launched[0]
    passed = {u["id"] for u in trip["passengers"]}
    assert len(passed) >= 2 and not passed.intersection(game.actors)
    assert trip["origin"] != trip["dest"] and set(trip["path"]) <= set(game.board.sea)
    end = trip["end"]
    store = Store(tmp_path / "commander.sqlite3")
    slot = store.save(game, "sea", name="В море")
    store.close()
    store = Store(tmp_path / "commander.sqlite3")
    _, reloaded = store.load(slot)
    store.close()

    assert reloaded.teams[side].ship == trip
    assert reloaded.teams[side].capacity(reloaded.own(side)) == game.teams[side].capacity(game.own(side))
    while reloaded.tick <= end:
        reloaded.step()
    assert passed <= set(reloaded.actors)
    assert all(reloaded.actors[uid].side == side for uid in passed)
    assert any(e["side"] == side and e["text"] == "Корабль высадил отряд" for e in reloaded.events)
