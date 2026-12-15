"""Deterministic local rules. Only integer ticks, no I/O, wall clocks or model APIs."""

from collections import defaultdict
import json

from pydantic import ValidationError

from .balance import FORTRESS_HP, LIMIT, NAMES, PRODUCTS, VERSION
from .brain import Commander
from .economy import produce
from .field import contacts, movement, resolve_contacts
from .model import Command, Entity, Options, Team, public_world, vision
from .orders import Refused, execute
from .terrain import BITS, HOME, cell, generate, mirror, point


class Game:
    def __init__(self, options=None):
        self.options = Options.model_validate(options or {})
        self.hz = self.options.hz
        self.tick = 0
        self.paused = False
        self.speed = 1
        self.result = None
        self.limit = (900 if self.options.scenario else LIMIT) * self.hz
        self.board = generate(self.options.map, self.options.scenario == 4)
        self.rng = self.options.seed
        self.events = []
        self.serial = [0, 0]
        self.log = []
        self.handled = set()
        self.stops = 0
        self.alerts = [0, 0]
        self.objects = {}
        self.blocks = set(self.board.walls)
        self.next_ids = [1, 2, 3]
        other = "spark" if self.options.opponent == "bastion" else "bastion"
        self.teams = [Team("human" if self.options.mode == "play" else other), Team(self.options.opponent)]
        self.start_position()
        self.observe()

    def start_position(self):
        scenario = self.options.scenario
        for s, home in enumerate(HOME):
            hq = self.spawn("hq", s, home)
            if scenario:
                self.teams[s].ore, self.teams[s].crystal = 10, 0
            if scenario in (3, 4):
                if s == 0:
                    self.teams[s].stats["lost"] = 1
                    self.teams[s].goal = "Наступление"
                    for x, y in ((28, 20), (27, 21)):
                        self.spawn("guard", s, cell(x, y)).assign(dict(action="advance", pos=HOME[1]))
                else:
                    for y in (19, 20, 21):
                        self.spawn("guard", s, cell(34, y))
            elif scenario in (5, 6):
                if s == 0:
                    self.teams[s].upgrades.append("fortify")
                    hq.max_hp += FORTRESS_HP
                    hq.hp = hq.max_hp
                    for y in (30, 32, 34):
                        self.spawn("guard", s, cell(5, y))
                else:
                    unit = self.spawn("guard", s, cell(9 if scenario == 6 else 55, 32))
                    if scenario == 6:
                        unit.assign(dict(action="focus", target=1, pos=HOME[0]))
            else:
                self.spawn("guard", s, cell(55 if s else 8, 32))
                if not scenario:
                    for x, y in ((7, 30), (8, 31), (8, 33), (7, 34)):
                        self.spawn("worker", s, mirror(cell(x, y)) if s else cell(x, y))
        if not scenario:
            for kind, p, amount in self.board.nodes:
                self.spawn(kind, -1, p, stock=amount)

    def spawn(self, kind, side, pos, *, stock=None, building=False):
        identifier = self.next_ids[side]
        self.next_ids[side] += 3
        hp = stock if stock is not None else PRODUCTS[kind].hp
        if kind == "hq" and "fortify" in self.teams[side].upgrades:
            hp += FORTRESS_HP
        obj = Entity(identifier, kind, side, pos, hp, hp)
        if building:
            obj.remaining = PRODUCTS[kind].seconds * self.hz
            obj.hp -= obj.max_hp * 4 // 5
        self.objects[obj.id] = obj
        if not obj.unit:
            self.blocks.add(pos)
        return obj

    def remove(self, obj):
        del self.objects[obj.id]
        if not obj.unit:
            self.blocks.remove(obj.pos)

    def own(self, side):
        return [u for u in self.objects.values() if u.side == side]

    def known_blocks(self, side):
        eyes = self.eyes[side]
        return self.board.walls | {
            u.pos
            for u in self.objects.values()
            if not u.unit and (eyes & BITS[u.pos] or str(u.id) in self.teams[side].nodes)
        }

    def observe(self):
        self.eyes = vision(self.objects.values())
        for s, team in enumerate(self.teams):
            team.explored |= self.eyes[s]
            for obj in self.objects.values():
                if obj.side == -1 and self.eyes[s] & BITS[obj.pos]:
                    team.nodes[str(obj.id)] = obj.hp

    def notice(self, side, text, pos=None):
        for s in (0, 1):
            if side in (-1, s):
                self.serial[s] += 1
        entry = dict(
            tick=self.tick, side=side, text=text, id=len(self.events) + 1, serial=self.serial.copy()
        )
        if pos is not None:
            entry["pos"] = list(point(pos))
        self.events.append(entry)

    def state(self):
        return public_world(self, 0 if self.options.mode == "play" else None)

    def issue(self, side, identifier, data):
        """One account for both paths, with idempotence scoped to (side, match)."""
        key = (side, identifier)
        if key in self.handled:
            return False, "Приказ уже обработан"
        if self.paused or self.result:
            return False, "Игра на паузе или завершена"
        self.handled.add(key)
        try:
            cmd = Command.model_validate(data)
            message = execute(self, side, cmd)
            ok = True
        except ValidationError:
            message, ok = "Проверьте тип приказа, цель и координаты", False
        except Refused as exc:
            message, ok = str(exc), False
        self.log.append(dict(tick=self.tick, side=side, id=identifier, data=data, ok=ok, message=message))
        return ok, message

    def plans(self):
        choices = {}
        if self.tick % self.hz == 0:
            for s, team in enumerate(self.teams):
                if team.profile != "human":
                    agent = Commander(public_world(self, s), s, team.profile, team.memory, self.rng)
                    choices[s] = agent.strategy()
        return choices

    def step(self, commands=()):
        """Gather human and both AI intentions before mutating this tick's world."""
        if self.paused or self.result:
            return [(False, "Игра на паузе или завершена") for _ in commands]
        choices = self.plans()
        answers = []
        for s in (self.tick % 2, 1 - self.tick % 2):
            team = self.teams[s]
            if team.profile == "human":
                answers = [self.issue(s, uid, data) for uid, data in commands]
            elif s in choices:
                orders, memory, goal, reason, label = choices[s]
                team.memory = memory
                statuses = [self.issue(s, f"ai:{self.tick}:{i}", data) for i, data in enumerate(orders)]
                if team.goal != goal:
                    previous = team.goal or "Старт"
                    if statuses and not statuses[0][0]:
                        label = "отказ: " + statuses[0][1]
                    self.notice(
                        s,
                        f"{NAMES[team.profile]} · Utility AI · {previous} → {goal}: {reason}. "
                        f"Приказ: {label}",
                        memory.get("target"),
                    )
                team.goal, team.reason = goal, reason
        self.rng = (1664525 * self.rng + 1013904223) & 0xFFFFFFFF
        produce(self)
        engaged, effects = contacts(self)
        movement(self, engaged)
        resolve_contacts(self, effects)
        self.tick += 1
        self.observe()
        self.finish_if_needed()
        return answers

    def finish_if_needed(self):
        bases = {u.side for u in self.objects.values() if u.kind == "hq" and not u.remaining}
        if len(bases) < 2:
            winner = next(iter(bases), -1)
            reason = (
                "Оба последних штаба потеряны одновременно"
                if not bases
                else "Уничтожены все штабы соперника"
            )
        elif self.tick >= self.limit:
            if self.options.scenario:
                winner, reason = -1, "Лимит контрольной позиции: 15 минут"
            else:
                a, b = [t.score(self.own(s)) for s, t in enumerate(self.teams)]
                winner = -1 if a == b else int(b > a)
                reason = f"Истекло время. Очки: {a} : {b}"
        else:
            return
        self.result = dict(winner=winner, reason=reason)
        self.notice(-1, reason)

    def surrender(self):
        if self.options.mode != "play" or self.result:
            raise Refused("Сейчас нельзя сдаться")
        self.result = dict(winner=1, reason="Игрок сдался")
        self.notice(-1, self.result["reason"])

    def dump(self):
        """Versioned JSON, never pickle. Derived geometry/visibility are rebuilt."""
        state = vars(self).copy()
        for key in ("board", "blocks", "eyes", "handled"):
            state.pop(key)
        state.update(
            version=VERSION,
            options=self.options.model_dump(),
            objects=[vars(o) for o in self.objects.values()],
            teams=[vars(t) for t in self.teams],
        )
        return json.dumps(state, separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def restore(cls, snapshot):
        fields = json.loads(snapshot)
        if fields.pop("version") != VERSION:
            raise Refused("Сохранение создано другой версией правил")
        game = cls(fields.pop("options"))
        game.objects = {data["id"]: Entity(**data) for data in fields.pop("objects")}
        game.teams = [Team(**data) for data in fields.pop("teams")]
        vars(game).update(fields)
        game.blocks = set(game.board.walls) | {u.pos for u in game.objects.values() if not u.unit}
        game.handled = {(entry["side"], entry["id"]) for entry in game.log}
        game.observe()
        return game

    def replay(self):
        """Reissue player requests at their original ticks. AI is recomputed, not trusted."""
        copy = Game(self.options.model_dump())
        timeline = defaultdict(list)
        if self.options.mode == "play":
            for entry in self.log:
                if entry["side"] == 0:
                    timeline[entry["tick"]].append((entry["id"], entry["data"]))
        while copy.tick < self.tick and not copy.result:
            copy.step(timeline[copy.tick])
        if self.result and not copy.result:
            copy.surrender()
        copy.paused, copy.speed = self.paused, self.speed
        return copy
