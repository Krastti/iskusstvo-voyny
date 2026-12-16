"""Paired trials: same layout, profiles and seed; only public post is removed."""

import csv
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.frontier import frontier
from app.simulation import Game


def trial(args):
    layout, seed, enabled = args
    board = frontier(seed, layout)
    profiles = ["kite", "forge", "bastion", "spark"][:len(board.homes)]
    g = Game(dict(mode="watch", layout=layout, map="frontier", profiles=profiles, seed=seed),
             board=board if enabled else replace(board, post=None))
    changes, actors = [], [[] for _ in profiles]
    goals = [""] * len(profiles)
    owner, captures = None, 0
    while not g.result and g.tick < 3601 * g.hz:
        g.step()
        if owner != g.market["owner"]:
            owner = g.market["owner"]
            if owner is not None:
                captures += 1
        if g.tick % g.hz == 1:
            for i, t in enumerate(g.teams):
                if goals[i] != t.goal:
                    # Exclude setup and immediate one-second queue bookkeeping.
                    if g.tick > 10 * g.hz and t.goal not in ("Укрепление", "Ближний склад", "Выбыл"):
                        actors[i].append(g.tick // g.hz)
                        changes.append(g.tick // g.hz)
                    goals[i] = t.goal
    intervals = [y-x for timeline in actors for x,y in zip(timeline, timeline[1:])]
    return [layout, seed, int(enabled), min(changes, default="-"), len(changes),
            statistics.median(intervals) if intervals else "-", captures,
            sum(e["data"]["action"] == "exchange" and e["ok"] for e in g.log),
            g.tick / g.hz, g.result["winner"] if g.result else "playing", sum(not e["ok"] for e in g.log),
            "/".join("+".join(t.upgrades) for t in g.teams),
            "/".join(str(sum(e["side"] == i and e["ok"] and e["data"]["action"] in
                            ("drone", "transport", "prepare") for e in g.log)) for i in range(len(profiles)))]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["layout", "seed", "post", "first_change_s", "changes", "median_gap_s", "captures",
                     "deals", "duration_s", "winner", "rejections", "tech", "oil_orders"])
    with ProcessPoolExecutor(max_workers=4) as pool:
        for record in pool.map(trial, product(sys.argv[1:] or ("duel", "teams", "ffa"), (42, 91), (False, True))):
            writer.writerow(record)
            sys.stdout.flush()
