"""Frontier v7 contracts that apply to both the simulation and the network map."""

from dataclasses import replace
from itertools import combinations
import json
from random import Random

import pytest

from app.frontier import candidate, flood, frontier, validate
from app.grid import grid
from app.heartland import opening_budget
from app.shipping import landings, sea_route
from app.simulation import Game
from app.terrain import Terrain
from app.world_events import _ford


@pytest.mark.parametrize("layout", ["duel", "ffa", "teams", "eight", "pairs"])
def test_wild_landscape_and_economy_on_every_layout(layout):
    b = frontier(42, layout)
    geo = grid(b.size)
    assert b.version == 7 and b == candidate(42, b.attempt, layout)
    assert b == Terrain.load(json.loads(json.dumps(b.snapshot())))
    assert min(geo.square_distance(a, c) for a, c in combinations(b.homes, 2)) >= 30**2
    assert b.posts[0] == b.post and len(set(b.posts)) >= 2
    assert b.laboratory not in b.posts
    assert len({tuple(sorted(stock.items())) for stock, _ in opening_budget(b)}) == 1
    forest = set(b.forest)
    assert tuple(sorted(forest)) == b.forest and forest < b.walls
    assert len(forest) >= geo.count // 25
    assert b.biomes.count("n") >= geo.count // 14
    assert sum(b.biomes[p] == "n" for p in forest) >= 12
    assert not forest.intersection(p for _, p, _ in b.nodes)
    edge = {p for k, p, _ in b.nodes if k == "wood" and forest.intersection(geo.adj[p])}
    assert edge and min(geo.dist(h, p) for h in b.homes for p in edge) <= 24
    blocked = b.walls | set(b.homes) | {p for _, p, _ in b.nodes}
    land = flood(geo, b.homes[0], blocked)
    assert all(land.intersection(geo.adj[p]) for p in edge)
    assert b.post in land and b.laboratory in land and set(b.passes) <= land
    assert set(b.posts) <= land | set(b.islands)
    assert not validate(replace(b, posts=(b.post, b.post)))
    assert not validate(replace(b, laboratory=b.homes[0]))
    assert not validate(replace(b, homes=(b.homes[1] + 4, *b.homes[1:])))


def test_lake_belts_are_playable_without_inventing_a_river_or_forecast():
    g = Game(dict(mode="watch", layout="pairs", seed=2))
    b = g.board
    assert b.geography == "lakes" and b.lakes
    assert not (b.river or b.bridges or b.crossings)
    assert g.next_weather is None and _ford(g, Random(0)) is None
    for _ in range(12):
        g.step()
    assert all(t.memory for t in g.teams)
    assert g.world_event is None and g.terrain_revision == 0
    assert Game.restore(g.dump()).dump() == g.dump() == g.replay().dump()


def test_macro_profiles_change_paths_not_only_colours():
    dry, wet = frontier(17, "pairs"), frontier(1, "pairs")
    geo = grid(dry.size)
    assert dry.geography == "divide" and not dry.lakes
    assert wet.geography == "valley" and wet.lakes and wet.river
    paths = []
    for board in (dry, wet):
        blocked = board.walls | set(board.homes) | {p for _, p, _ in board.nodes}
        paths.append(len(geo.route(board.homes[0], board.laboratory, blocked)))
    assert paths[0] != paths[1]


@pytest.mark.parametrize("seed", [91, 107])
def test_inner_archipelagos_have_working_docks_and_real_sea_routes(seed):
    game = Game(dict(mode="watch", layout="pairs", seed=seed))
    board, geo = game.board, game.geo
    assert board.geography == "archipelago" and board.size == 196
    # The former eight fixed anchors had jitter of just three cells.
    radii = [geo.square_distance(p, geo.cell(98, 98)) ** .5 for p in board.homes]
    assert max(radii) - min(radii) > 15
    sea, islands = set(board.sea), set(board.islands)
    land = flood(geo, board.homes[0], game.blocks)
    assert islands.isdisjoint(land | game.blocks)
    overseas = islands.intersection(board.posts)
    assert 2 <= len(overseas) <= 3
    assert any(min(x, y, geo.size-1-x, geo.size-1-y) >= 35 for x, y in map(geo.point, overseas))
    shore = {q for p in sea for q in geo.adj[p] if q in land}
    # A worker can stand next to the port and land troops on its own coast.
    ports = [p for p in shore if len(landings(game, p, game.blocks, 6)) == 6]
    for home in board.homes:
        assert any(geo.route(home, dock, game.blocks) for dock in
                   sorted(ports, key=lambda p: geo.dist(home, p))[:10])
    for market in overseas:
        patch = flood(geo, market, game.blocks)
        assert patch <= islands
        beach = next(p for p in patch if any(q in sea for q in geo.adj[p])
                     and len(landings(game, p, game.blocks, 6)) == 6)
        assert geo.route(beach, market, game.blocks) is not None
        trip = sea_route(geo, sea, ports[0], beach)
        assert trip and set(trip) <= sea
        assert trip[0] in geo.adj[ports[0]] and trip[-1] in geo.adj[beach]


def test_v6_terrain_before_the_new_layers_keeps_its_original_size():
    board = next(b for i in range(64) if validate(b := candidate(42, i, "pairs", version=6)))
    snapshot = json.loads(json.dumps(board.snapshot()))
    for name in ("forest", "posts", "laboratory"):
        snapshot.pop(name)
    restored = Terrain.load(snapshot)
    assert restored == board and restored.size == 256
    assert restored.posts == restored.forest == () and restored.laboratory is None
