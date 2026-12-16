"""Reproduce AI milestones in ordinary games; no custom board or clock jumps.

Run with backend/.venv/bin/python scripts/check-regional-ai.py. Prints journal
excerpts and factual verification from accepted orders and completed actions.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.balance import NAMES
from app.regional_brain import LATE_SECONDS
from app.simulation import Game


def observe(layout, seed, minutes, debug=False):
    game = Game(dict(mode="watch", map="frontier", layout=layout, seed=seed))
    board, geo = game.board, game.geo
    print(f"{layout}/{seed} · {board.geography}, {board.size}×{board.size}, v{board.version}, {game.hz} Hz")
    milestones, building, aboard = set(), {}, {}
    log = events = 0

    def report(key, side, tick, details):
        if key in milestones:
            return
        milestones.add(key)
        clock = f"{tick // game.hz // 60:02}:{tick / game.hz % 60:04.1f}"
        print(f"{clock} · {NAMES[game.teams[side].profile]} · {key}: {details}", flush=True)

    while game.tick < game.hz * minutes * 60 and not game.result:
        game.step()
        for row in game.log[log:]:
            side, data, tick = row["side"], row["data"], row["tick"]
            if not row["ok"]:
                if debug:
                    positions = [(geo.point(game.actors[uid].pos), game.actors[uid].pos in game.islands)
                                 for uid in data["ids"] if uid in game.actors]
                    print(tick / game.hz, side, row["message"], data, positions, game.teams[side].goal, flush=True)
                continue
            action, product = data["action"], data.get("product")
            if action == "build" and product == "hq":
                p = geo.cell(*data["at"])
                why = game.teams[side].memory["intent"]["build:hq"]
                site = next((u for u in game.own(side) if u.pos == p and u.annex), None)
                if site:
                    building[site.id] = (tick / game.hz, why)
            if action == "sail":
                p = geo.cell(*data["at"])
                if p in game.islands and "остров" not in milestones:
                    aboard[side] = tick, p, data["ids"][1:]
            if action == "research" and product in ("standard", "disrupt", "nova") and tick >= LATE_SECONDS * game.hz:
                report(product, side, tick, game.teams[side].memory["intent"]["research:" + product])
            if action == "exchange" and geo.cell(*data["at"]) in game.islands:
                report("островная сделка", side, tick, row["message"])
            if action == "hire" and product in ("warden", "specter"):
                report("особый найм", side, tick, row["message"])
        log = len(game.log)
        for event in game.events[events:]:
            msg = event["text"]
            if "Utility AI" in msg and "40:00" in msg:
                report("переход", event["side"], event["tick"], msg.split("Utility AI · ")[1])
            if "Торговый пост под нашим контролем" in msg and geo.cell(*event["pos"]) in game.islands:
                report("островной пост", event["side"], event["tick"], str(event["pos"]))
        events = len(game.events)
        for uid, (started, why) in list(building.items()):
            hq = game.actors.get(uid)
            if hq and not hq.remaining:
                report("штаб", hq.side, game.tick, f"{geo.point(hq.pos)}, заложен на {started:g} с: {why}")
            if not hq or not hq.remaining:
                del building[uid]
        # Concurrent voyages can finish out of departure order. Report the
        # first completed journey with its own start tick and passenger IDs.
        for side, (start, p, crew) in list(aboard.items()):
            if all(uid in game.actors and game.actors[uid].pos in game.islands for uid in crew):
                assert geo.route(board.homes[side], p, board.walls) is None
                report("рейс", side, start, f"пункт {geo.point(p)}, пассажиры {crew}, сушей пути нет")
                report("остров", side, game.tick, f"высадка тех же пассажиров {crew}")
                aboard.clear()
                break
            elif not game.teams[side].ship:
                del aboard[side]
    print(json.dumps(dict(seconds=game.tick / game.hz, outcome=game.result, orders=len(game.log),
                          refused=Counter(row["message"] for row in game.log if not row["ok"])), ensure_ascii=False))
    return milestones


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", choices=["duel", "teams", "ffa", "eight", "pairs"], default="pairs")
    parser.add_argument("--seed", type=int, default=91)
    parser.add_argument("--minutes", type=int, default=12)
    parser.add_argument("--debug", action="store_true", help="include declined orders and observed unit positions")
    parser.add_argument("--expect", nargs="+", help="milestones that must occur before the observation ends")
    args = parser.parse_args()
    seen = observe(args.layout, args.seed, args.minutes, args.debug)
    if missing := set(args.expect or ()) - seen:
        raise SystemExit(f"Не наблюдались: {sorted(missing)}")
