"""Persistent match history. A manual slot is never overwritten by an autosave."""

from datetime import datetime, timezone
import json
import sqlite3
from uuid import uuid4
import zlib

from .orders import Refused
from .simulation import Game


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS local_saves (
                slot TEXT PRIMARY KEY, updated TEXT NOT NULL, meta TEXT NOT NULL, state BLOB NOT NULL
            )""")

    def close(self):
        self.db.close()

    def save(self, game: Game, match, name=None):
        slot = "manual-" + uuid4().hex if name else "auto-" + match
        stamp = datetime.now(timezone.utc).isoformat()
        meta = dict(
            slot=slot,
            name=name or ("Итог" if game.result else "Автосохранение"),
            updated=stamp,
            seconds=game.tick // game.hz,
            result=game.result,
            options=game.options.model_dump(exclude_none=True),
        )
        data = zlib.compress(game.dump().encode(), level=1)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO local_saves VALUES (?,?,?,?)",
                (slot, stamp, json.dumps(meta, ensure_ascii=False), data),
            )
        return slot

    def list(self):
        rows = self.db.execute("SELECT meta FROM local_saves ORDER BY updated DESC")
        return [json.loads(row[0]) for row in rows]

    def load(self, slot=None):
        if slot is None:
            row = self.db.execute("""SELECT slot, state FROM local_saves WHERE slot LIKE 'auto-%'
                                     ORDER BY updated DESC LIMIT 1""").fetchone()
        else:
            row = self.db.execute("SELECT slot, state FROM local_saves WHERE slot = ?", (slot,)).fetchone()
        if not row:
            raise Refused("Сохранение не найдено")
        try:
            return row[0], Game.restore(zlib.decompress(row[1]).decode())
        except Refused:
            raise
        except (ValueError, KeyError, TypeError, zlib.error, IndexError) as exc:
            raise Refused("Не удалось прочитать сохранение") from exc
