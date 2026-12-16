"""Small public-view decision boundaries. For ordinary matches run check-regional-ai.py."""

import pytest

from app import balance as rules
from app.brain import Commander, PROFILES
from app.grid import grid
from app.market import site
from app.model import public_world
from app.regional_brain import LATE_SECONDS
from app.simulation import Game
from app.terrain import Terrain


def council_game(profile="forge", *, ocean=False):
    """A fixed split board isolates the planning tests from terrain heuristics."""
    geo = grid(80)
    cell = geo.cell
    sea = tuple(p for p in range(geo.count) if ocean and 40 <= p % 80 < 42)
    isles = tuple(p for p in range(geo.count) if ocean and p % 80 >= 42)
    posts = (cell(28, 38), cell(30, 20)) + ((cell(62, 22),) if ocean else ())
    board = Terrain(size=80, version=7, walls=frozenset(sea), sea=sea, islands=isles,
                    homes=(cell(14, 20), cell(18, 67)), gates=(10, 52), nodes=(),
                    post=posts[0], posts=posts, laboratory=cell(23, 11), biomes="g" * geo.count)
    game = Game(dict(mode="watch", seed=9, map="frontier", events_enabled=False, profiles=[profile, "spark"]), board=board)
    team = game.teams[0]
    team.upgrades.extend(["gemcraft", "goldcraft", "standard", "disrupt"])
    for material in rules.RESOURCES:
        setattr(team, material, 300)
    for i, kind in enumerate(("factory", "yard", "academy")):
        game.spawn(kind, 0, cell(12 + i * 2, 17))
    for i in range(3):
        game.spawn("worker", 0, cell(12, 19 + i))
    game.spawn("guard", 0, cell(16, 23))
    game.tick = game.hz * 360
    return game


def think(game, memory=None):
    game.observe()
    council = Commander(public_world(game, 0, planning=True), 0, game.teams[0].profile, memory or {}, game.rng)
    return council.strategy()[:2]


@pytest.mark.parametrize("profile", PROFILES)
def test_40_minute_plan_banks_resources_yields_to_recovery_then_resumes(profile):
    game = council_game(profile)
    team = game.teams[0]
    team.ore = team.crystal = 50
    game.tick = LATE_SECONDS * game.hz - 1
    _, early = think(game)
    assert "lateStage" not in early
    game.tick += 1
    orders, saving = think(game, early)
    assert saving["lateStage"] == "research" and saving["plan"][0] == "nova"
    assert "40:00" in saving["status"]
    assert saving["budget"][0] >= team.prices["nova"].ore
    assert not any(o["action"] in ("hire", "train", "prepare") for o in orders)

    rival = game.spawn("guard", 1, game.geo.cell(14, 22))
    team.ore = team.crystal = 230
    orders, recovery = think(game, saving)
    assert recovery["lateStage"] == "recover"
    assert not any(o.get("product") == "nova" for o in orders)
    game.remove(rival)
    orders, resumed = think(game, recovery)
    assert "восстановление завершено" in resumed["status"]
    project = next(o for o in orders if o.get("product") == "nova")
    assert game.issue(0, "funded-study", project)[0]


def test_coastal_expansion_requires_a_useful_safe_site():
    game = council_game(ocean=True)
    team = game.teams[0]
    team.upgrades.append("charter")
    scout = game.spawn("scout", 0, game.geo.cell(38, 20))
    orders, mem = think(game)
    hq = next(o for o in orders if o.get("product") == "hq")
    p = game.geo.cell(*hq["at"])
    assert "порт" in mem["intent"]["build:hq"]
    assert game.geo.square_distance(p, mem["coast"]) <= team.build_radius(game.board.size)**2
    assert game.geo.dist(p, game.board.homes[0]) >= 6
    game.spawn("guard", 1, scout.pos + 80)
    assert not any(o.get("product") == "hq" for o in think(game)[0])


def test_port_delivers_the_same_passengers_to_an_inaccessible_market():
    game = council_game(ocean=True)
    cell = game.geo.cell
    port = game.spawn("port", 0, cell(39, 22))
    port.ship_ready = True
    crew = {game.spawn("guard", 0, cell(38, y)).id for y in (22, 23)}
    goal = game.board.posts[-1]
    assert game.geo.route(game.board.homes[0], goal, game.board.walls) is None
    game.observe()
    game.step()
    trip = game.teams[0].ship
    assert trip["dest"] in game.islands and {u["id"] for u in trip["passengers"]} == crew
    loaded = Game.restore(game.dump())
    for board in (game, loaded):
        deadline = board.tick + 40 * board.hz
        while site(board, goal)["owner"] is None and board.tick < deadline:
            board.step()
        assert site(board, goal)["owner"] == 0
        assert all(board.actors[uid].pos in board.islands for uid in crew)
        assert all(row["ok"] for row in board.log)
    assert game.dump() == loaded.dump()


@pytest.mark.parametrize("lab", [False, True])
def test_staffed_secondary_site_is_addressed_explicitly(lab):
    game = council_game()
    p = game.board.laboratory if lab else game.board.posts[1]
    game.spawn("scout", 0, p)
    site(game, p)["owner"] = 0
    orders, _ = think(game)
    order = next(o for o in orders if o["action"] == "hire")
    assert order["at"] == list(game.geo.point(p))
    assert order["product"] in (rules.LAB_UNITS if lab else ("shooter",))
    assert game.issue(0, "special-hire", order)[0]


def test_knowledge_of_an_unseen_market_does_not_confer_control_or_reveal_visitors():
    game = council_game()
    before = think(game)
    game.spawn("guard", 1, game.board.laboratory)
    site(game, game.board.laboratory)["owner"] = 1
    assert think(game) == before


def test_visible_islander_cannot_draw_a_mainland_group_across_the_strait():
    game = council_game(ocean=True)
    # Across a narrow strait, the coast can be visible without a land route.
    game.spawn("hq", 0, game.geo.cell(38, 22))
    rival = game.spawn("guard", 1, game.geo.cell(42, 22))
    game.observe()
    view = public_world(game, 0, planning=True)
    assert rival.pos in view["islands"] and view["fog"][rival.pos] == "2"
    orders, memory, goal, *_ = Commander(view, 0, "forge", {}, game.rng).strategy()
    assert memory["threatened"] and goal != "Оборона штаба"
    assert not any(o.get("at") == list(game.geo.point(rival.pos)) for o in orders)
