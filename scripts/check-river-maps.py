"""Reproduce the v6 geography sweep. Skip time between events, not terrain validation."""

import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.balance import DEPOSITS
from app.frontier import candidate, flood, frontier
from app.heartland import opening_budget
from app.simulation import Game
from app.world_events import original_board


def transition(game):
    game.tick = game.next_weather - 1
    game.step()


def inspect(layout, count):
    styles, events = Counter(), Counter()
    retries = stock_gap = delivery_gap = 0
    for seed in range(count):
        b = frontier(seed, layout)
        assert b == candidate(seed, b.attempt, layout), (layout, seed)
        styles[b.geography, b.transposed] += 1
        retries = max(retries, b.attempt)
        accounts = opening_budget(b)
        for k in DEPOSITS:
            stocks = [s[k] for s, _ in accounts]
            times = [d[k] for _, d in accounts]
            stock_gap = max(stock_gap, max(stocks) / min(stocks) - 1)
            delivery_gap = max(delivery_gap, max(times) - min(times))

        game = Game(dict(map="frontier", seed=seed, layout=layout))
        for team in game.teams:
            team.profile = "human"  # Isolate water and path changes from the economy.
        for j in range(2):
            transition(game)
            assert game.world_event["phase"] == "warning"
            transition(game)
            assert game.world_event and game.world_event["phase"] == "active", (layout, seed)
            events[game.world_event["kind"]] += 1
            assert original_board(game) == b
            assert Game.restore(game.dump()).dump() == game.dump()
            reached = flood(game.geo, b.homes[0], game.blocks)
            assert len(reached) + len(game.board.islands) + len(game.blocks) == game.geo.count
            assert b.post in reached
            assert all(any(q in reached for q in game.geo.adj[p]) for _, p, _ in b.nodes)
            transition(game)
            assert not game.world_event and game.board == b and game.terrain_revision == 2*(j+1)
    print(f"{layout}: {count} seeds; {dict(styles)}; {dict(events)}; max retries {retries}, "
          f"stock +{stock_gap:.2%}, delivery Δ{delivery_gap:.2f} s", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=60, help="check the first N seeds in each format")
    args = parser.parse_args()
    for mode in ("duel", "ffa", "teams", "eight", "pairs"):
        inspect(mode, args.count)
