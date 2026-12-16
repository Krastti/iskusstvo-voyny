"""Reproducible, offline game observations; timings measure Game.step, not rendering.

For the exact comparison with PR #5, set --engine to its backend directory.
The optional SQLite output must be a new path; no player state is opened.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import sys
import time

current = Path(__file__).resolve().parent.parent / "backend"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--engine", type=Path, default=current)
parser.add_argument("--seeds", nargs="+", type=int, default=[17, 42, 91])
parser.add_argument("--modes", nargs="+", default=["duel", "ffa", "teams", "eight", "pairs"])
parser.add_argument("--legacy-slot", type=Path)
parser.add_argument("--measure", action="store_true")
parser.add_argument("--seconds", type=int, default=3601, help="Observation only; no result is inferred")
parser.add_argument("--maps-only", action="store_true")
parser.add_argument("--legacy-hire", action="store_true", help="Control: only delay hire to 15:00, in this process")
parser.add_argument("--profiles", nargs="+", help="A fixed roster, in player order")
args = parser.parse_args()
sys.path.insert(0, str(args.engine))
from app.simulation import Game
from app.storage import Store
from app.frontier import frontier, validate

if args.legacy_hire:
    from app import balance, orders
    orders.HIRE_SECONDS = balance.HIRE_SECONDS = balance.LEGACY_HIRE

# The same measurement, independent of generator version.
if args.engine != current:
    from app import __path__ as engine_paths
    engine_paths.append(str(current / "app"))
from app.heartland import opening_budget


def benchmark(game):
    snapshot = game.dump()
    samples = {}
    final = None
    for speed in (1, 4, 8):
        clone = Game.restore(snapshot)
        clone.speed = speed
        costs = []
        for _ in range(60 * clone.hz):
            if clone.result:
                raise RuntimeError("The chosen match ended before the required 60 simulated seconds")
            start = time.perf_counter_ns()
            clone.step()
            costs.append((time.perf_counter_ns() - start) / 1e6)
        clone.speed = game.speed
        if final is None:
            final = clone.dump()
        else:
            assert final == clone.dump(), "Changing playback speed must not change simulation"
        ordered = sorted(costs)
        samples[speed] = dict(mean=round(statistics.mean(costs), 2),
                              median=round(statistics.median(costs), 2),
                              p95=round(ordered[int(.95 * len(costs))], 2),
                              p99=round(ordered[int(.99 * len(costs))], 2), worst=round(max(costs), 2),
                              samples=len(costs), over_budget=sum(t > 1000 / (speed * game.hz) for t in costs))
    samples["units"] = sum(u.unit for u in game.actors.values())
    return samples


def trial(seed, layout):
    b = frontier(seed, layout)
    assert validate(b)
    summary = dict(seed=seed, layout=layout, attempt=b.attempt, generator=b.version,
                   budgets=[(dict(stock), {k: round(v, 2) for k, v in times.items()})
                            for stock, times in opening_budget(b)])
    if args.maps_only:
        return summary
    game = Game(dict(mode="watch", seed=seed, map="frontier", layout=layout, profiles=args.profiles), board=b)
    summary.update(profiles=[t.profile for t in game.teams], delayed_hire=args.legacy_hire)
    first, orders = {}, Counter()
    seen = 0
    while not game.result and game.tick < args.seconds * game.hz:
        game.step()
        if game.tick == game.hz * 30 and args.legacy_slot and layout == "duel" and seed == args.seeds[0]:
            if args.legacy_slot.exists():
                raise FileExistsError("Use a fresh SQLite path")
            db = Store(args.legacy_slot)
            db.save(game, "baseline", name="Рубеж · PR 5")
            db.close()
        if game.market["owner"] is not None:
            first.setdefault("post", [game.tick / game.hz, game.market["owner"]])
        for item in game.log[seen:]:
            detail = item["data"]
            if not item["ok"]:
                orders["rejected"] += 1
                continue
            action = detail["action"]
            if action in ("hire", "sail") or detail.get("product") in ("heavy", "ship", "tower", "port"):
                kind = detail.get("product") or action
                orders[kind] += 1
                first.setdefault(kind, [item["tick"] / game.hz, item["side"]])
        seen = len(game.log)
        if not game.tick % game.hz:
            for i, t in enumerate(game.teams):
                for tech in t.upgrades:
                    first.setdefault(tech, [game.tick // game.hz, i])
        if args.measure and game.tick == 300 * game.hz and b.size in (196, 256):
            summary["step_ms"] = benchmark(game)
    summary.update(first=first, orders=dict(orders), seconds=game.tick / game.hz,
                   ruler=game.result and game.result["winner"], reason=game.result and game.result["reason"])
    return summary


for mode in args.modes:
    for seed in args.seeds:
        print(json.dumps(trial(seed, mode), ensure_ascii=False), flush=True)
