"""Single-player sessions freeze on disconnect. An opt-in LAN instance has its own clock."""

import asyncio
from contextlib import asynccontextmanager, suppress
import json
import os
import sqlite3
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from .balance import SPEEDS, VERSION, rules
from .orders import Refused, require
from .model import public_world
from .lan import Room
from .simulation import Game
from .storage import Store


@asynccontextmanager
async def lifespan(app):
    lan_ip = os.environ.get("RTS_LAN_IP")
    app.state.room = Room(lan_ip, mode=os.getenv("RTS_LAN_MODE", "lan")) if lan_ip is not None else None
    app.state.store = Store(":memory:" if app.state.room else os.environ.get("SQLITE_PATH", "game.sqlite3"))
    app.state.owner = None
    try:
        yield
    finally:
        if app.state.room:
            await app.state.room.shutdown()
        app.state.store.close()


app = FastAPI(title="Искусство войны", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/api/health")
async def health():
    (version,) = app.state.store.db.execute("SELECT sqlite_version()").fetchone()
    return dict(status="ok", game="iskusstvo-voyny", rules=VERSION, sqlite=version, lan=app.state.room is not None)


class Session:
    def __init__(self, socket):
        self.socket = socket
        self.store = app.state.store
        self.game = None
        self.match = None
        self.pending = []
        self.seen = set()
        self.updated = 0
        self.last = monotonic()
        self.accumulated = 0.0
        self.delta = False
        self.stock = None
        self.terrain_revision = None

    def snapshot(self):
        # A regular 256² observer frame repeats ~1 MB of coast, walls and
        # thousands of unchanged trees. The bundled client opts in; always
        # start/load/reconnect from a full snapshot on this ordered socket.
        game = self.game
        if not self.delta:
            return dict(game.state(), match=self.match)
        if self.terrain_revision != game.terrain_revision:
            self.stock = None  # Ship changed crossings in a fresh base frame.
            self.terrain_revision = game.terrain_revision
        stock = {u.id: u.hp for u in game.resources.values() if u.kind != "wood" or u.hp}
        previous, self.stock = self.stock, stock
        if previous is None:
            return dict(game.state(), match=self.match)
        frame = public_world(game, None, observer_delta=True)
        for key, hp in stock.items():
            if previous.get(key) != hp:
                frame["entities"].append(game.objects[key].show(game.hz, game.tick, None, False, game.geo.point))
        return dict(frame, match=self.match, delta=True, removed=sorted(previous.keys() - stock.keys()))

    def listings(self):
        return dict(type="saves", saves=self.store.list())

    def preserve(self):
        if self.game:
            self.game.paused = True
            self.store.save(self.game, self.match)

    def begin(self, data):
        require(app.state.owner in (None, self), "Уже открыта другая партия. Закройте её вкладку")
        if data["type"] == "start":
            require(isinstance(data.get("options"), dict), "Проверьте параметры новой игры")
            game = Game(data["options"])
            identifier = uuid4().hex
        else:
            resume = data["type"] == "resume"
            slot = data.get("slot")
            if resume:
                slot = "auto-" + data["match"] if isinstance(data.get("match"), str) else None
            else:
                require(isinstance(slot, str) and slot, "Выберите сохранение")
            slot, game = self.store.load(slot)
            identifier = slot[5:] if slot.startswith("auto-") else uuid4().hex
            game.paused = True
        self.preserve()
        self.store.save(game, identifier)
        self.game, self.match = game, identifier
        self.stock = None
        self.delta = (data.get("compact") is True and game.options.mode == "watch"
                      and (game.board.version >= 7 or game.board.version >= 5 and bool(game.sea)))
        app.state.owner = self
        self.last = monotonic()
        self.accumulated = 0.0
        return "Матч готов", self.snapshot()

    def accrue(self, now):
        # Account for the previous interval at its original speed even if the
        # host changes speed or pauses between two simulation wakeups.
        if not self.game.paused:
            self.accumulated += (now - self.last) * (self.game.hz * self.game.speed)
        self.last = now

    def handle(self, data):
        kind = data.get("type")
        if kind == "list":
            return "", self.listings()
        if kind in ("start", "resume", "load"):
            return self.begin(data)
        game = self.game
        require(game is not None, "Сначала откройте матч")
        if kind == "leave":
            self.preserve()
            self.game = None
            app.state.owner = None
            return "Партия сохранена", self.listings()
        if kind == "save":
            name = data.get("name")
            require(
                isinstance(name, str) and 1 <= len(name.strip()) <= 80, "Укажите название до 80 символов"
            )
            self.store.save(game, self.match, name.strip())
            return "Сохранено: " + name.strip(), self.listings()
        require(not game.result, "Матч окончен")
        if kind == "command":
            require(game.options.mode == "play", "В режиме наблюдения нельзя отдавать приказы")
            require(not game.paused, "Снимите игру с паузы")
            require(isinstance(data.get("command"), dict), "Некорректный приказ")
            require(len(self.pending) < 64, "Дождитесь следующего шага")
            self.pending.append((data["id"], data["command"]))
            return None
        if kind in ("surrender", "end"):
            if kind == "end":
                game.end_by_host()
            else:
                game.surrender()
            self.store.save(game, self.match)
        elif kind == "pause":
            require(type(data.get("paused")) is bool, "Выберите режим паузы")
            self.accrue(monotonic())
            game.paused = data["paused"]
            if game.paused:
                self.preserve()
        elif kind == "speed":
            require(
                type(data.get("speed")) in (float, int) and data["speed"] in SPEEDS,
                "Поддерживается скорость 0,5×, 1×, 2×, 4× или 8×",
            )
            self.accrue(monotonic())
            game.speed = data["speed"]
        else:
            raise Refused("Неизвестный запрос")
        return "", self.snapshot()

    async def ack(self, uid, ok, message):
        await self.socket.send_json(dict(type="ack", id=uid, ok=ok, message=message))

    async def receive(self, raw):
        uid = ""
        try:
            require(isinstance(raw, str) and len(raw) <= 8192, "Слишком длинный запрос")
            data = json.loads(raw)
            require(
                isinstance(data, dict) and isinstance(data.get("id"), str) and 1 <= len(data["id"]) <= 100,
                "Нужен идентификатор запроса",
            )
            uid = data["id"]
            require(uid not in self.seen, "Запрос уже обработан")
            self.seen.add(uid)
            if data.get("type") in ("pause", "start", "load", "surrender", "end", "leave", "resume"):
                for identifier, _ in self.pending:
                    await self.ack(identifier, False, "Приказ снят при смене состояния матча")
                self.pending.clear()
            result = self.handle(data)
        except Refused as exc:
            return await self.ack(uid, False, str(exc))
        except (ValueError, ValidationError, RecursionError):
            return await self.ack(uid, False, "Проверьте параметры запроса")
        except sqlite3.Error:
            return await self.ack(uid, False, "Ошибка SQLite. Проверьте свободное место и доступ к тому")
        if result is not None:
            message, reply = result
            await self.ack(uid, True, message)
            await self.socket.send_json(reply)

    async def advance(self):
        now = monotonic()
        game = self.game
        if not game or game.paused or game.result:
            return None
        rate = game.hz * game.speed
        self.accrue(now)
        changed = False
        # Service incoming commands and pause/speed changes even if the
        # machine falls behind at ×8. Carry time debt, never skip a game tick.
        steps = 0
        while self.accumulated >= 1 and not game.result and steps < 8:
            steps += 1
            requests, self.pending = self.pending, []
            answers = game.step(requests)
            for (uid, _), (ok, message) in zip(requests, answers):
                await self.ack(uid, ok, message)
            if requests or game.result or now - self.updated >= 0.15:
                changed = True
            if game.result or game.tick % (game.hz * 20) == 0:
                try:
                    self.store.save(game, self.match)
                except sqlite3.Error:
                    game.paused = True
                    game.notice(-1, "Автосохранение недоступно. Проверьте диск и том SQLite")
                    changed = True
                    break
            self.accumulated -= 1
        if changed:
            await self.socket.send_json(self.snapshot())
            self.updated = now
        if game.result or game.paused:
            return None
        return max(0, (1 - self.accumulated) / rate - (monotonic() - now))

    async def run(self):
        await self.socket.send_json(dict(type="ready", rules=rules()))
        incoming = asyncio.create_task(self.socket.receive())
        try:
            while True:
                timeout = await self.advance()
                done, _ = await asyncio.wait((incoming,), timeout=timeout)
                if done:
                    event = incoming.result()
                    if event["type"] == "websocket.disconnect":
                        break
                    await self.receive(event.get("text"))
                    incoming = asyncio.create_task(self.socket.receive())
        finally:
            incoming.cancel()
            with suppress(asyncio.CancelledError, WebSocketDisconnect):
                await incoming
            if app.state.owner is self:
                app.state.owner = None
                self.preserve()


@app.websocket("/api/ws")
async def play(ws: WebSocket):
    origin = ws.headers.get("origin")
    host = ws.headers.get("host")
    try:
        source = urlsplit(origin) if origin else None
        allowed = not origin or (source.scheme in {"http", "https"} and source.netloc == host)
    except ValueError:
        allowed = False
    room = app.state.room
    if not allowed or room and not room.allow(ws):
        await ws.close(code=1008)
        return
    await ws.accept()
    with suppress(WebSocketDisconnect):
        if room:
            await room.serve(ws)
        else:
            await Session(ws).run()
