"""One private, live room per LAN process. No access to single-player slots."""

import asyncio
from collections import deque
from contextlib import suppress
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network
import json
from secrets import token_urlsafe
from time import monotonic

from fastapi import WebSocketDisconnect

from .balance import SPEEDS, rules
from .grid import bit
from .model import Options, public_world
from .orders import Refused, require
from .simulation import Game

NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


# Ordered socket only. Resources and visibility are *never* borrowed from
# another player, including after a reconnect, sudden event, or surrender.
TERRAIN_KEYS = ("crossings", "biomes", "river", "lakes", "bridges", "sea", "passes", "walls")


class Peer:
    """One bounded control queue and one *replaceable* snapshot per socket.

    A slow browser never owns the simulation clock or another player's writes.
    Build a fresh filtered frame only when its previous write is complete.
    """

    def __init__(self, socket):
        self.socket = socket
        self.host = socket.headers.get("x-rts-listener") == "8081"
        self.seat = None
        self.invited = False
        self.controls = deque()
        self.changed = asyncio.Event()
        self.dirty = False
        self.seen = set()
        self.compact = False
        self.terrain_revision = None

    def queue(self, message):
        if len(self.controls) < 128:
            self.controls.append(message)
        self.changed.set()

    def ack(self, uid, ok, message=""):
        self.queue(dict(type="ack", id=uid, ok=ok, message=message))

    def refresh(self):
        self.dirty = True
        self.changed.set()

    async def write(self, room):
        while True:
            await self.changed.wait()
            self.changed.clear()
            if len(self.controls) >= 128:
                await self.socket.close(code=1013)
                return
            while self.controls:
                await asyncio.wait_for(self.socket.send_json(self.controls.popleft()), 8)
            if self.dirty:
                self.dirty = False
                frame = room.view(self)
                if frame:
                    await asyncio.wait_for(self.socket.send_json(frame), 8)


@dataclass
class Seat:
    peer: Peer | None
    name: str
    ready: bool = False
    token: str = field(default_factory=lambda: token_urlsafe(24))
    pending: list = field(default_factory=list)


class Room:
    def __init__(self, address, *, mode="lan"):
        ip = IPv4Address(address)
        if mode == "lan":
            # 127.0.0.2 is reserved here for the two-loopback smoke test.
            if address != "127.0.0.2" and not any(ip in block for block in NETWORKS):
                raise ValueError("LAN_IP должен быть частным IPv4-адресом")
        elif mode == "radmin":
            # 26/8 is NOT private. Only the single address explicitly selected
            # by the host is published by Compose and accepted by allow().
            network = IPv4Network("26.0.0.0/8")
            if ip not in network or ip in (network.network_address, network.broadcast_address):
                raise ValueError("Укажите IPv4 адаптера Radmin VPN (26.x.x.x)")
        else:
            raise ValueError("LAN_MODE должен быть lan или radmin")
        self.address = str(ip)
        self.peers = set()
        self.seats = {}
        self.options = None
        self.invite = None
        self.match = None
        self.game = None
        self.task = None
        self.last = self.debt = 0

    def allow(self, ws):
        # Nginx overwrites this header from the actual receiving port. Both
        # ports are unpublished on the backend, only the web service is bound.
        host = ws.headers.get("host")
        if ws.headers.get("x-rts-listener") == "8081":
            return host in ("127.0.0.1:8081", "localhost:8081")
        return ws.headers.get("x-rts-listener") == "8080" and host == self.address + ":8081"

    def refresh(self):
        for peer in self.peers:
            if peer.seat is not None or not self.game and (peer.invited or peer.host):
                peer.refresh()

    def view(self, peer):
        side = peer.seat
        if not self.invite:
            return dict(type="lan-home", occupied=False)
        if side is None and (not peer.invited or self.game):
            return dict(type="lan-home", occupied=True)
        if not self.game:
            options = self.options.model_dump(exclude_none=True)
            if side != 0:
                options.pop("seed")
            return dict(
                type="lobby", side=side, options=options,
                link=f"http://{self.address}:8081/#join={self.invite}" if side == 0 else None,
                slots=[
                    dict(name=s.name, ready=s.ready, online=s.peer is not None)
                    if (s := self.seats.get(i)) else None
                    for i in range(len(self.options.profiles))
                ],
            )
        # Never use Game.state() here: it intentionally offers spectators the
        # full world after local elimination. LAN always keeps a private view.
        game = self.game
        frame = public_world(game, side)
        for i in range(len(game.teams)):
            if side != i and not game.eyes[side] & bit(game.board.homes[i]):
                frame["homes"][i] = [-1, -1]
            if i != side:
                frame["teams"][i] = None
        frame["teams"][side]["name"] = self.seats[side].name
        if side != 0 and not game.result:
            frame["options"].pop("seed")
            frame.pop("attempt")
        frame["match"] = self.match
        frame["lan"] = dict(
            side=side, players={i: seat.name for i, seat in self.seats.items()},
            offline=[i for i, seat in self.seats.items() if not seat.peer],
        )
        if peer.compact:
            revision = frame.get("terrainRevision", getattr(game, "terrain_revision", 0))
            if peer.terrain_revision == revision:
                frame["lan"]["sameTerrain"] = True
                for field in TERRAIN_KEYS:
                    frame.pop(field)
            peer.terrain_revision = revision
        return frame

    def attach(self, peer, side):
        seat = self.seats[side]
        if seat.peer and seat.peer is not peer:
            old = seat.peer
            old.seat = None
            old.invited = False
            old.queue(dict(type="lan-ended", message="Место открыто в другой вкладке"))
        peer.terrain_revision = None
        peer.seat, seat.peer = side, peer
        peer.invited = True
        peer.queue(dict(type="lan-seat", token=seat.token, side=side))

    def detach(self, peer):
        if peer.seat is not None:
            seat = self.seats[peer.seat]
            seat.peer = None
            seat.ready = False
            peer.seat = None
        peer.invited = False

    def discard(self, side):
        seat = self.seats.pop(side)
        if seat.peer:
            seat.peer.seat = None
            seat.peer.invited = False
            seat.peer.queue(dict(type="lan-ended", message="Место освобождено"))

    def close(self):
        for p in self.peers:
            if p.invited:
                p.queue(dict(type="lan-ended", message="Организатор закрыл комнату"))
            p.seat = None
            p.invited = False
            p.refresh()  # Invalidate the stored key even for a player who left the field.
        self.seats.clear()
        if self.task:
            self.task.cancel()
        self.invite = self.options = self.game = self.match = self.task = None

    def accrue(self, now):
        # Account for the previous interval at its original speed even if the
        # host changes speed or pauses between two simulation wakeups.
        if not self.game.paused:
            self.debt += (now - self.last) * (self.game.hz * self.game.speed)
        self.last = now

    def handle(self, peer, data):
        kind = data.get("type")
        side = peer.seat
        if side is None:
            peer.compact = data.get("compact") is True
            if kind == "create":
                require(peer.host and not self.invite, "Комнату создаёт организатор на своём компьютере")
                options = Options.model_validate(data.get("options"))
                require(options.mode == "play" and options.profiles and not options.scenario,
                        "Нужны профили для всех мест без контрольного сценария")
                self.options = options
                self.invite = token_urlsafe(18)
                self.match = token_urlsafe(16)
                self.seats[0] = Seat(peer, "Организатор", True)
                self.attach(peer, 0)
            elif kind == "peek":
                require(not peer.host and self.invite and data.get("invite") == self.invite and not self.game,
                        "Приглашение недействительно или матч уже начался")
                peer.invited = True
            elif kind == "join":
                require(peer.invited and not peer.host and not self.game, "Откройте ссылку из лобби")
                target = data.get("slot")
                require(type(target) is int and 0 < target < len(self.options.profiles)
                        and target not in self.seats, "Место недоступно")
                name = data.get("name")
                require(isinstance(name, str) and name.isprintable() and 1 <= len(name.strip()) <= 24,
                        "Введите имя до 24 символов")
                self.seats[target] = Seat(peer, name.strip())
                self.attach(peer, target)
            elif kind == "resume":
                token = data.get("token")
                target = next((i for i, s in self.seats.items() if token == s.token), None)
                require(target is not None and peer.host == (target == 0), "Это место больше недоступно")
                self.attach(peer, target)
            elif kind == "recover":
                require(peer.host and 0 in self.seats and not self.seats[0].peer,
                        "Организатор уже подключён или комната закрыта")
                self.seats[0].token = token_urlsafe(24)
                self.attach(peer, 0)
            else:
                raise Refused("Сначала войдите в комнату")
            return

        seat = self.seats[side]
        if kind == "close":
            require(side == 0 and (not self.game or self.game.result), "Сначала завершите матч")
            self.close()
        elif kind == "leave":
            if self.game:
                # The seat remains reserved even when the browser leaves.
                self.detach(peer)
                if self.game.result and side != 0:
                    peer.queue(dict(type="lan-ended", message="Вы вышли из завершённого матча"))
                else:
                    peer.queue(dict(type="lan-home", occupied=True))
            else:
                require(side != 0, "Используйте кнопку закрытия комнаты")
                self.discard(side)
        elif not self.game:
            if kind == "ready-up":
                require(type(data.get("ready")) is bool, "Выберите готовность")
                seat.ready = data["ready"]
            elif kind == "remove":
                target = data.get("slot")
                require(side == 0 and type(target) is int and target > 0 and target in self.seats,
                        "Выберите игрока в лобби")
                self.discard(target)
            elif kind == "begin":
                require(side == 0, "Матч начинает организатор")
                require(len(self.seats) > 1 and all(s.ready and s.peer for i, s in self.seats.items() if i),
                        "Дождитесь готовности всех участников")
                game = Game(self.options.model_dump())
                for i in self.seats:
                    game.teams[i].profile = "human"
                self.game = game
                for visitor in self.peers:
                    if visitor.invited and visitor.seat is None:
                        visitor.invited = False
                        visitor.queue(dict(type="lan-home", occupied=True))
                        visitor.queue(dict(type="lan-ended", message="Матч начался. Вы не заняли место."))
                self.last, self.debt = monotonic(), 0
                self.task = asyncio.create_task(self.run(game))
            else:
                raise Refused("Матч ещё не начался")
        else:
            game = self.game
            require(not game.result, "Матч окончен")
            if kind == "command":
                require(side not in game.eliminated and not game.paused, "Приказы недоступны")
                require(isinstance(data.get("command"), dict), "Некорректный приказ")
                require(len(seat.pending) < 64, "Дождитесь следующего шага")
                seat.pending.append((data["id"], data["command"]))
                return "pending"
            if kind == "surrender":
                require(side not in game.eliminated, "Вы уже выбыли")
                self.cancel(seat)
                game.eliminated.append(side)
                team = game.teams[side]
                team.drone = team.flight = team.ship = None
                for unit in game.own(side):
                    game.remove(unit)
                game.notice(-1, f"Игрок {side + 1} сдался")
                alliance = game.alliances[side]
                if not any(other == alliance and i not in game.eliminated
                           for i, other in enumerate(game.alliances)):
                    if game.market["owner"] == alliance:
                        game.market["owner"] = None
                    if game.market["claim"] == alliance:
                        game.market.update(claim=None, held=0)
                game.observe()
                game.finish_if_needed()
            else:
                require(side == 0, "Только организатор управляет матчем")
                if kind == "pause":
                    require(type(data.get("paused")) is bool, "Выберите режим паузы")
                    for s in self.seats.values():
                        self.cancel(s)
                    self.accrue(monotonic())
                    game.paused = data["paused"]
                elif kind == "speed":
                    require(type(data.get("speed")) in (float, int) and data["speed"] in SPEEDS,
                            "Неподдерживаемая скорость")
                    self.accrue(monotonic())
                    game.speed = data["speed"]
                elif kind == "end":
                    game.end_by_host()
                else:
                    raise Refused("В сетевой игре этот запрос недоступен")
            if game.result:
                for s in self.seats.values():
                    self.cancel(s)

    @staticmethod
    def cancel(seat):
        if seat.peer:
            for uid, _ in seat.pending:
                seat.peer.ack(uid, False, "Приказ снят при смене состояния матча")
        seat.pending.clear()

    def receive(self, peer, raw):
        uid = ""
        try:
            require(isinstance(raw, str) and len(raw) <= 8192, "Слишком длинный запрос")
            data = json.loads(raw)
            require(isinstance(data, dict) and isinstance(data.get("id"), str)
                    and 1 <= len(data["id"]) <= 100, "Нужен идентификатор запроса")
            uid = data["id"]
            require(uid not in peer.seen, "Этот запрос уже обработан")
            peer.seen.add(uid)
            if self.handle(peer, data) != "pending":
                peer.ack(uid, True)
                self.refresh()
        except Refused as exc:
            peer.ack(uid, False, str(exc))
        except (ValueError, RecursionError):
            peer.ack(uid, False, "Проверьте параметры запроса")

    async def run(self, game):
        updated = 0
        while self.game is game and not game.result:
            now = monotonic()
            if game.paused:
                await asyncio.sleep(.05)
                continue
            rate = game.hz * game.speed
            self.accrue(now)
            # At ×8 limit work per event loop pass, never discard simulation ticks.
            steps = 0
            changed = False
            while self.debt >= 1 and steps < 8 and not game.result:
                commands = {side: seat.pending for side, seat in self.seats.items() if seat.pending}
                replies = game.step(by_side=commands)
                for side, batch in commands.items():
                    seat = self.seats[side]
                    if seat.peer:
                        for (uid, _), (ok, message) in zip(batch, replies[side], strict=True):
                            seat.peer.ack(uid, ok, message)
                    seat.pending = []
                self.debt -= 1
                steps += 1
                changed |= bool(commands)
            if steps and (changed or game.result or now - updated >= .15):
                self.refresh()
                updated = now
            await asyncio.sleep(max(0, (1 - self.debt) / rate - (monotonic() - now)))

    async def shutdown(self):
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task

    async def serve(self, ws):
        peer = Peer(ws)
        self.peers.add(peer)
        peer.queue(dict(type="ready", rules=rules(), lan=dict(host=peer.host, occupied=bool(self.invite))))

        async def read():
            while True:
                event = await ws.receive()
                if event["type"] == "websocket.disconnect":
                    return
                self.receive(peer, event.get("text"))

        readers = [asyncio.create_task(read()), asyncio.create_task(peer.write(self))]
        try:
            await asyncio.wait(readers, return_when=asyncio.FIRST_COMPLETED)
        finally:
            self.detach(peer)
            self.peers.remove(peer)
            self.refresh()
            for task in readers:
                task.cancel()
            for task in readers:
                with suppress(asyncio.CancelledError, WebSocketDisconnect, TimeoutError, OSError):
                    await task
