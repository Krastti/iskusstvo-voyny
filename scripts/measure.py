"""Reproducible, disposable fixtures. Run from repository root with backend Python."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.brain import Commander
from app.model import public_world
from app.simulation import Game
from app.storage import Store
from app.terrain import MAPS


def trial(options):
    terrain, opponent, seed = options
    game = Game(dict(mode="watch", map=terrain, opponent=opponent, seed=seed))
    while not game.result and game.tick < 3601 * game.hz:
        game.step()
        if game.tick % game.hz == 0:
            active = [o.pos for o in game.objects.values() if o.hp > 0]
            assert len(set(active)) == len(active)
    left, right = game.teams

    def first_attack(side):
        return next(
            (
                e["tick"] / game.hz
                for e in game.events
                if e["side"] == side and "→ Наступление:" in e["text"]
            ),
            "",
        )

    winner = game.result and game.result["winner"]
    name = "" if winner is None else "draw" if winner == -1 else game.teams[winner].profile
    end = "hq" if game.result else "playing"
    return (
        terrain,
        seed,
        left.profile,
        right.profile,
        game.tick / game.hz,
        name,
        end,
        game.stops,
        sum(not entry["ok"] for entry in game.log),
        left.stats["produced"],
        right.stats["produced"],
        first_attack(0),
        first_attack(1),
    )


def benchmark(count):
    """Isolate motion/rendering: one two-tile patrol per worker, no free production."""
    game = Game(dict(seed=17, layout="teams", map="frontier"))
    for u in list(game.objects.values()):
        if u.kind != "hq" and u.side >= 0:
            game.remove(u)
    for team in game.teams:
        team.ore = team.crystal = 0
    geo = game.geo
    home = game.board.homes[0]
    hx, hy = geo.point(home)
    slots = []
    # Keep both legal rally destinations and the HQ click target clear.
    clear = {geo.cell(hx - 3, hy + offset) for offset in (-1, 1)}
    for y in range(hy - 12, hy + 12, 2):
        for x in range(hx - 12, hx + 13):
            a, b = geo.cell(x, y), geo.cell(x, y + 1)
            if a in game.blocks or b in game.blocks or a in clear or b in clear:
                continue
            if min(geo.dist(home, a), geo.dist(home, b)) <= 1:
                continue
            slots.append((a, b))
    slots.sort(key=lambda pair: geo.square_distance(home, pair[0]))
    assert len(slots) >= count
    for i, (a, b) in enumerate(slots[:count]):
        u = game.spawn("worker", (i % 2) * 2, a)
        ok, why = game.issue(
            u.side, f"patrol-{i}", dict(action="patrol", ids=[u.id], at=list(geo.point(b)))
        )
        assert ok, why
    game.observe()
    assert sum(e["kind"] == "worker" for e in game.state()["entities"]) == count
    return game


def measure_steps(game, speed):
    """One wall minute of work per rate, without sleeping or transport costs."""
    game = Game.restore(game.dump())
    game.speed = speed
    ticks = game.hz * 60 * speed
    samples = []
    for _ in range(ticks):
        start = time.perf_counter_ns()
        game.step()
        samples.append((time.perf_counter_ns() - start) / 1e6)
    count = sum(u.unit and u.order.get("action") == "patrol" for u in game.objects.values())
    assert count == len([u for u in game.objects.values() if u.unit])
    print(
        f"speed={speed} ticks={ticks} sources={len(game.objects)-len(game.actors)} patrols=",
        count,
        "step ms (mean/p95/max):",
        *(
            round(v, 3)
            for v in (statistics.mean(samples), statistics.quantiles(samples, n=20)[18], max(samples))
        ),
    )


def final_position(opponent, seed):
    """Derive a near-end checkpoint from *legal* play commands, never setting HP or a result."""
    game = Game(dict(mode="play", map="valley", opponent=opponent, seed=seed))
    profile = "spark" if opponent == "bastion" else "bastion"
    memory = {}
    snapshots = []
    while not game.result and game.tick < 3601 * game.hz:
        requests = []
        if game.tick % game.hz == 0:
            if game.tick % (game.hz * 3) == 0:
                snapshots = (snapshots + [game.dump()])[-2:]
            controller = Commander(public_world(game, 0), 0, profile, memory, game.rng)
            commands, memory, *_ = controller.strategy()
            requests = [(f"player-{game.tick}-{i}", c) for i, c in enumerate(commands)]
        game.step(requests)
    print("legal match:", opponent, seed, game.tick / game.hz, game.result, flush=True)
    assert game.dump() == game.replay().dump(), "input replay diverged"
    return Game.restore(snapshots[0]), game.result["winner"] if game.result else None


def fixtures(path, include_results):
    if path.exists():
        raise ValueError("Specify a new, empty test database path")
    db = Store(str(path))
    try:
        for count in (100, 200):
            g = benchmark(count)
            db.save(g, "bench" + str(count), name=f"Патруль {count}")
            for speed in (1, 4):
                measure_steps(g, speed)
            assert sum(bool(u.order) for u in g.objects.values()) == count
        if include_results:
            cases = set()
            for opponent, seed in (("bastion", 17), ("spark", 17), ("bastion", 91), ("spark", 91)):
                g, winner = final_position(opponent, seed)
                if winner is not None and winner not in cases and winner >= 0:
                    db.save(g, str(winner), name=f"Финиш {winner}")
                    cases.add(winner)
                if cases == {0, 1}:
                    break
            assert cases == {0, 1}
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="Create disposable saves for browser tests (new path only)")
    parser.add_argument("--finals", action="store_true", help="Also generate play-mode endgame saves")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.db:
        fixtures(args.db, args.finals)
    else:
        print(
            "map,seed,west,east,seconds,winner,end,blocked_orders,rejected_orders,produced_w,produced_e,first_attack_w_s,first_attack_e_s"
        )
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            jobs = product(MAPS, ("spark", "bastion"), (17, 91, 807))
            for row in pool.map(trial, jobs):
                print(*row, sep=",", flush=True)
