"""Measure a normal ×8 match from tick zero, including a real event and reload.

Run from repository root with backend/.venv/bin/python. No commands, starting
budgets, weather timers, unit positions or results are supplied by the script.
A process restart is represented by closing and reopening a temporary SQLite.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.simulation import Game
from app.storage import Store


def reopen(g, path):
    store = Store(path)
    try:
        slot = store.save(g, "continuous", name="Контрольный шаг")
    finally:
        store.close()
    store = Store(path)
    try:
        copy = store.load(slot)[1]
    finally:
        store.close()
    assert copy.dump() == g.dump()
    return copy


def check(config, path):
    g = Game(dict(mode="watch", seed=config.seed, layout=config.layout, map="frontier"))
    assert g.speed == 4 and g.limit == 0
    g.speed = 8
    print("Roster", g.board.geography, g.board.size, [t.profile for t in g.teams], flush=True)
    warning = actual = saved = replay_until = None
    reactions = {}
    elapsed = perf_counter()
    for _ in range(config.seconds * g.hz):
        if g.result:
            break
        start = len(g.events)
        g.step()
        event = g.world_event
        if not warning and event and event["phase"] == "warning":
            warning = g.tick
            print("Forecast", warning / g.hz, event["kind"], event["tick"] / g.hz, flush=True)
        if not actual and event and event["phase"] == "active":
            actual = g.tick
            advertised = {"tick": actual, "event": event.copy(), "revision": g.terrain_revision}
            assert actual - warning == 45 * g.hz
            print("Active", json.dumps(advertised, ensure_ascii=False), flush=True)
        if actual and not saved:
            for item in g.events[start:]:
                if item["side"] >= 0 and "переправ" in item["text"] and "пут" in item["text"]:
                    side = item["side"]
                    if side not in reactions:
                        reactions[side] = (item["tick"], item["text"])
            if event and g.tick == (actual + event["end"]) // 2:
                saved = g.tick
                compare = g
                g = reopen(g, path)
                replay_until = event["end"] + 2 * g.hz
                print("Reopened SQLite at", saved / g.hz, "responses", reactions, flush=True)
        elif saved and replay_until:
            compare.step()
            if g.tick == replay_until or g.result:
                assert g.dump() == compare.dump(), "Continuation differs after weather/reload"
                assert not g.world_event and g.terrain_revision >= 2
                print("Restored terrain, exact continuation at", g.tick / g.hz, flush=True)
                replay_until = None
        if g.tick % (300 * g.hz) == 0:
            print("At", g.tick / g.hz, "s:", len(g.actors), "units/buildings;",
                  len(g.log), "orders;", round(perf_counter()-elapsed, 2), "wall seconds", flush=True)
        if g.tick == 3600 * g.hz:
            assert not g.result and g.limit == 0
            g = reopen(g, path)
    rejected = Counter(x["message"] for x in g.log if not x["ok"])
    print("Observed", g.tick/g.hz, "s. Result:", g.result, "rejected:", rejected, flush=True)
    assert saved and reactions and replay_until is None
    if config.require_hour:
        assert g.tick > 3600 * g.hz, "This match ended naturally; choose an enduring fixture"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--layout", choices=("duel", "teams", "ffa", "eight", "pairs"), default="pairs")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--seconds", type=int, default=3601)
    p.add_argument("--require-hour", action="store_true")
    with tempfile.TemporaryDirectory() as work:
        check(p.parse_args(), Path(work) / "probe.sqlite3")
