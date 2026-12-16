"""Generate genuine pre-update slots and verify them in a separate Python process.

backend/.venv/bin/python scripts/check-migration.py ../old/backend
Uses only a temporary SQLite. Does not read the user's database.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def previous(backend, db):
    sys.path.insert(0, str(backend))
    from app.balance import VERSION
    from app.simulation import Game
    from app.storage import Store

    assert VERSION == "local-7", "Use the backend checkout from PR #7"
    store = Store(db)
    try:
        g = Game(dict(mode="watch", seed=17, map="frontier", profiles=["kite", "bastion"]))
        live = None
        for _ in range(1800 * g.hz):
            if g.result:
                break
            if g.tick == 1799 * g.hz:
                live = store.save(g, "run", name="Партия до обновления")
                Path(db).with_suffix(".json").write_text(g.dump())
            g.step()
        assert live and g.result and g.result["reason"].startswith("Истекло время")
        completed = store.save(g, "outcome", name="Итог до обновления")
        print(json.dumps([live, completed, g.result]))
    finally:
        store.close()


def current(backend, db):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.storage import Store

    live, completed, result = json.loads(subprocess.check_output(
        [sys.executable, __file__, str(backend), "--produce", str(db)], text=True,
    ))
    snapshot = json.loads(db.with_suffix(".json").read_text())
    store = Store(db)
    try:
        _, g = store.load(live)
        assert not g.result and g.tick == snapshot["tick"] and g.speed == snapshot["speed"]
        assert not g.limit and not g.options.events_enabled and not g.next_weather
        assert g.board.version == 5 and not any(team.industry for team in g.teams)
        new = json.loads(g.dump())
        for key, value in snapshot["board"].items():
            assert new["board"][key] == value, key
        for field in ("objects", "teams"):
            assert len(new[field]) == len(snapshot[field])
            for old, loaded in zip(snapshot[field], new[field]):
                assert all(loaded[k] == v for k, v in old.items()), (field, old.get("id"))
        for _ in range(10 * g.hz):
            g.step()
        assert not g.result and g.tick == snapshot["tick"] + 10 * g.hz
        print("local-7 → local-8: terrain, objects and wallets preserved; continued", g.tick)
        _, finished = store.load(completed)
        assert finished.result == result
        final = finished.dump()
        finished.step()
        assert finished.dump() == final
        print("Original result unchanged:", finished.result)
    finally:
        store.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original", type=Path)
    p.add_argument("--produce", type=Path, help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.produce:
        if args.produce.exists():
            raise FileExistsError("Use an empty temporary path")
        previous(args.original.resolve(), args.produce)
    else:
        with tempfile.TemporaryDirectory() as work:
            current(args.original.resolve(), Path(work) / "check.sqlite3")
