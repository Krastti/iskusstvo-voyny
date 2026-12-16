"""Follow up to one hour of play through ordinary commands, optionally saving near the end."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from itertools import product
from pathlib import Path
import sys

from measure import Commander, Game, Store, public_world


def run(settings):
    mode, layout, seed = settings
    profiles = ["kite", "forge", "spark", "bastion"]
    if seed % 2:
        profiles = ["forge", "kite", "bastion", "spark"]
    if layout == "duel":
        profiles = profiles[:2]
    opts = dict(mode=mode, seed=seed, layout=layout, map="frontier", profiles=profiles)
    game = Game(opts)
    memory = {}
    snapshots = []
    while not game.result and game.tick < 3601 * game.hz:
        requests = []
        if game.tick % game.hz == 0:
            # A felled tree has no footprint; a worker or building may be on its cell.
            on_map = [o for o in game.objects.values() if o.kind != "wood" or o.hp]
            assert len({o.pos for o in on_map}) == len(on_map)
            if game.tick % (20 * game.hz) == 0:
                snapshots = (snapshots + [game.dump()])[-2:]
            if mode == "play" and 0 not in game.eliminated:
                # The human slot is driven through the public player view, never via state edits.
                agent = Commander(public_world(game, 0), 0, profiles[0], memory, game.rng)
                commands, memory, *_ = agent.strategy()
                requests = [(f"player-{game.tick}-{i}", c) for i, c in enumerate(commands)]
        game.step(requests)
        if game.tick == game.hz * 65:
            snapshot = game.dump()
            game = Game.restore(snapshot)
            assert game.dump() == snapshot
    result = game.result
    assert 0 < game.tick <= 3601 * game.hz
    assert all(t.stats["ore"] + t.stats["crystal"] > 0 for t in game.teams)
    assert all(t.stats["produced"] > 0 for t in game.teams)
    last = Game.restore(snapshots[0])
    timeline = {}
    if mode == "play":
        for entry in game.log:
            if entry["tick"] >= last.tick and entry["side"] == 0:
                timeline.setdefault(entry["tick"], []).append((entry["id"], entry["data"]))
    while not last.result and last.tick < game.tick:
        last.step(timeline.get(last.tick, []))
    assert game.dump() == last.dump()
    row = [
        mode,
        layout,
        seed,
        game.board.size,
        game.board.version,
        game.board.attempt,
        "/".join(profiles),
        game.tick,
        result["winner"] if result else "",
        "hq" if result else "playing",
        game.stops,
        sum(not e["ok"] for e in game.log),
        "/".join(str(t.stats["produced"]) for t in game.teams),
        "/".join(str(t.stats["wood"]) for t in game.teams),
        "/".join(str(t.stats["gold"]) for t in game.teams),
        sum(e["data"]["action"] == "trade" and e["ok"] for e in game.log),
        "/".join(str(t.stats["oil"]) for t in game.teams),
        *(sum(e["data"]["action"] == action and e["ok"] for e in game.log)
          for action in ("exchange", "drone", "transport", "prepare", "activate", "hire")),
        *(sum(e["data"]["action"] == "prepare" and e["data"]["product"] == k and e["ok"]
              for e in game.log) for k in ("basic", "pulse", "sun")),
        len({e["tick"] for e in game.events if "Ядерный заряд: действие завершено" in e["text"]}),
    ]
    return row, snapshots[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="New empty file for observer saves only")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 91])
    args = parser.parse_args()
    if args.db and args.db.exists():
        parser.error("Use a new database path; existing saves will never be overwritten")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "mode",
            "layout",
            "seed",
            "size",
            "version",
            "attempt",
            "profiles",
            "ticks",
            "winner",
            "end",
            "stops",
            "rejections",
            "trained",
            "wood",
            "gold",
            "trades",
            "oil",
            "exchange",
            "drone",
            "transport",
            "prepare",
            "activate",
            "hire",
            "basic",
            "pulse",
            "sun",
            "sun_effect_ticks",
        ]
    )
    db = Store(str(args.db)) if args.db else None
    try:
        cases = product(("watch", "play"), ("duel", "ffa", "teams"), args.seeds)
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for row, snapshot in pool.map(run, cases):
                writer.writerow(row)
                sys.stdout.flush()
                if db and row[0] == "watch":
                    db.save(Game.restore(snapshot), "final", name=f"Контроль {row[1]} {row[2]}")
    finally:
        if db:
            db.close()


if __name__ == "__main__":
    main()
