"""Round-trip a real v6 SQLite game and a new v7 world through separate processes.

backend/.venv/bin/python scripts/check-world-save.py ../main-before-update/backend
The previous checkout must use the local-8 rules. No player database is opened.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch


def produce(backend, db):
    sys.path.insert(0, str(backend))
    from app.balance import VERSION
    from app.simulation import Game
    from app.storage import Store

    assert VERSION == "local-8" and not db.exists()
    game = Game(dict(mode="watch", layout="pairs", seed=17))
    assert game.board.version == 6 and game.board.size == 256
    for _ in range(30 * game.hz):
        game.step()
    with closing(Store(db)) as store:
        store.save(game, "v6", name="Старый мир 256")
    db.with_suffix(".json").write_text(game.dump())


def compare(previous, loaded, path="save"):
    """New fields are allowed. Every pre-existing coordinate, wallet and order stays."""
    if isinstance(previous, dict):
        for key, value in previous.items():
            if path == "save" and key == "version":
                continue
            assert key in loaded, (path, key)
            compare(value, loaded[key], f"{path}.{key}")
    elif isinstance(previous, list):
        assert len(previous) == len(loaded), path
        for index, value in enumerate(previous):
            compare(value, loaded[index], f"{path}[{index}]")
    else:
        assert previous == loaded, (path, previous, loaded)


def verify(backend, db, only_old):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.simulation import Game
    from app.storage import Store

    subprocess.run([sys.executable, __file__, str(backend), "--produce", str(db)], check=True)
    old = json.loads(db.with_suffix(".json").read_text())
    with patch("app.simulation.frontier", side_effect=AssertionError("regenerated v6")), closing(Store(db)) as store:
        _, loaded = store.load(store.list()[0]["slot"])
        compare(old, json.loads(loaded.dump()))
        assert not loaded.wildlife and not loaded.board.laboratory and not loaded.board.forest
        for _ in range(10 * loaded.hz):
            loaded.step()
        assert loaded.tick == old["tick"] + 10 * loaded.hz
        print(f"v6 restored: {loaded.board.size}², {len(loaded.board.nodes)} deposits; resumed at {loaded.tick}")
    if only_old:
        return
    game = Game(dict(mode="watch", layout="pairs", seed=17))
    assert game.board.version == 7 and game.board.size == 196
    for _ in range(107 * game.hz + 1):
        game.step()
    assert game.wildlife and game.market["sites"] and game.board.forest
    with closing(Store(db)) as store:
        slot = store.save(game, "v7", name="Популяция и лес")
    with patch("app.simulation.frontier", side_effect=AssertionError("regenerated v7")), closing(Store(db)) as store:
        _, loaded = store.load(slot)
        assert game.dump() == loaded.dump()
        for _ in range(45 * game.hz):
            game.step()
            loaded.step()
        assert game.dump() == loaded.dump()
        print(f"v7 restored: {loaded.board.size}², {len(game.wildlife)} animals; identical at {loaded.tick}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("--produce", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--legacy-only", action="store_true")
    args = parser.parse_args()
    if args.produce:
        produce(args.original.resolve(), args.produce)
    else:
        with tempfile.TemporaryDirectory() as work:
            verify(args.original.resolve(), Path(work) / "check.sqlite3", args.legacy_only)
