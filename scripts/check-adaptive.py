"""Reproducible, read-only accounting across engine versions (run once per version).

backend/.venv/bin/python scripts/check-adaptive.py --engine ../previous/backend
backend/.venv/bin/python scripts/check-adaptive.py --engine backend
No timing or outcome limit is applied to the game itself.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

MATERIALS = ("ore", "crystal", "wood", "gold", "oil")
RESERVE = dict(zip(MATERIALS, (100, 60, 65, 30, 16)))
SEEDS = (17, 42, 57, 91, 115)


def wallet(team):
    return {k: getattr(team, k) for k in MATERIALS}


def trial(Game, Team, seed, profiles, terrain):
    from app.frontier import candidate, validate

    board = None
    if terrain:
        board = next(b for i in range(64) if validate(b := candidate(seed, i, "duel", version=terrain)))
    game = Game(dict(mode="watch", layout="duel", map="frontier", seed=seed, profiles=profiles), board=board)
    # Check the same geometry, including the distribution of materials, in v5 controls.
    base = game.board.snapshot()
    for key in ("geography", "transposed"):
        if not base.get(key):
            base.pop(key, None)
    fingerprint = hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest()
    sides = {id(t): i for i, t in enumerate(game.teams)}
    rows = [dict(profile=t.profile, start=wallet(t), income=Counter(), expense=Counter(),
                 idle=0, workers=0, decisions=[], captures=[], rejects=Counter()) for t in game.teams]
    original = Team.__setattr__

    def observe(team, key, value):
        # Record both movements in a single tick (e.g. delivery and purchase).
        # Exclude starting stock and any temporary copies used for planning.
        if key in MATERIALS and id(team) in sides:
            difference = value - getattr(team, key)
            if difference:
                rows[sides[id(team)]]["income" if difference > 0 else "expense"][key] += abs(difference)
        return original(team, key, value)

    with patch.object(Team, "__setattr__", observe):
        for _ in range(600 * game.hz):
            previous = [team.goal for team in game.teams]
            previous_owner = game.market["owner"]
            game.step()
            for s, (team, row) in enumerate(zip(game.teams, rows)):
                if team.goal and previous[s] != team.goal:
                    row["decisions"].append(dict(t=game.tick - 1, goal=team.goal, reason=team.reason))
                if previous_owner != s and game.market["owner"] == s:
                    row["captures"].append(game.tick)
                if game.tick % game.hz == 0:
                    workers = [u for u in game.own(s) if u.kind == "worker"]
                    row["workers"] += len(workers)
                    row["idle"] += sum(not u.order and not u.pending for u in workers)
                if game.tick == 480 * game.hz:
                    row["at8"] = wallet(team)
                    row["spent8"] = row["expense"].copy()
                    row["budget8"] = team.memory.get("budget")
            if game.result:
                break
    for s, (team, row) in enumerate(zip(game.teams, rows)):
        row["balance"] = wallet(team)
        for k in MATERIALS:
            assert row["start"][k] + row["income"][k] - row["expense"][k] == row["balance"][k]
        actions = [x for x in game.log if x["side"] == s]
        row["orders"] = len(actions)
        row["rejects"].update(x["message"] for x in actions if not x["ok"])
        # Comparable proxy, not a claim to know the player's intentions:
        # stock at 08:00 not needed to pay ANY of the following 2 min's
        # expenses after allowing the same emergency reserve in both builds.
        if game.tick >= 600 * game.hz:
            row["unspent"] = {
                k: max(0, row["at8"][k] - (row["expense"][k] - row["spent8"][k]) - RESERVE[k])
                for k in MATERIALS
            }
        # A new goal stuck for >=5 s and produced an accepted order within 5 s.
        # Exclude opening, rapid oscillations, and changes at end of observation.
        stable = 0
        decisions = row["decisions"]
        for i, decision in enumerate(decisions[1:], 1):
            t = decision["t"]
            end = decisions[i+1]["t"] if i+1 < len(decisions) else game.tick
            if end - t >= 5 * game.hz and any(x["ok"] and t <= x["tick"] < t + 5 * game.hz for x in actions):
                stable += 1
                decision["followed"] = True
        row["followed"] = stable
        # A separate, concrete result: control actually changed after a goal
        # change. Match each capture to a distinct decision (at most once).
        open_changes = [d for d in decisions[1:] if d["goal"] in ("К торговому посту", "Борьба за центр")]
        row["won_post"] = 0
        for when in row["captures"]:
            eligible = [d for d in open_changes if 0 < when - d["t"] <= game.hz * 60]
            if eligible:
                eligible[-1]["captured"] = when
                row["won_post"] += 1
                open_changes = [d for d in open_changes if d["t"] >= when]
    return dict(seed=seed, generator=game.board.version, initial_world=fingerprint, ticks=game.tick, teams=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=Path(__file__).resolve().parents[1] / "backend")
    parser.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    parser.add_argument("--terrain", type=int, choices=[5], help="Optional same-geometry control")
    parser.add_argument("--profiles", nargs=2, default=["kite", "forge"])
    args = parser.parse_args()
    sys.path.insert(0, str(args.engine.resolve()))
    from app.balance import VERSION
    from app.model import Team
    from app.simulation import Game

    runs = [trial(Game, Team, seed, args.profiles, args.terrain) for seed in args.seeds]
    teams = [row for run in runs for row in run["teams"]]
    summary = {k: sum(row[k] for row in teams) for k in ("idle", "workers", "orders", "followed", "won_post")}
    summary["rejected"] = sum(sum(row["rejects"].values()) for row in teams)
    summary["changes"] = sum(max(0, len(row["decisions"]) - 1) for row in teams)
    summary["full_windows"] = sum("unspent" in row for row in teams)
    for k in ("start", "income", "expense", "balance", "unspent"):
        summary[k] = {m: sum(row.get(k, {}).get(m, 0) for row in teams) for m in MATERIALS}
    print(json.dumps(dict(version=VERSION, summary=summary, runs=runs), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
