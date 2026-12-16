"""Deterministic local rules. Only integer ticks, no I/O, wall clocks or model APIs."""

from collections import defaultdict
import json

from pydantic import ValidationError

from .balance import (
    START_WOOD, LEVELS, AIR,
    ANNEX_HP, DOCTRINES, FORTRESS_HP, NAMES, PRODUCTS,
    REGROW_SECONDS, TRUCE_SECONDS, VERSION,
)
from .brain import Commander
from .adaptive_brain import refusal
from .campaign import ledgers, remember_hqs, resolve_support
from .economy import produce, regrow
from .field import contacts, movement, resolve_contacts
from .market import control, lose_control, new_market
from .shipping import update_ships
from .expeditions import air_vision, update_air, update_zones
from .model import Command, Entity, Options, Team, public_world, vision
from .orders import Refused, execute
from .frontier import frontier
from .grid import bit, grid
from .terrain import HOME, Terrain, cell, generate
from .wildlife import populate, update_wildlife
from .world_events import advance_weather, next_warning, original_board


class Game:
    def __init__(self, options=None, *, board=None):
        self.options = Options.model_validate(options or {})
        self.hz = self.options.hz
        self.tick = 0
        self.truce_until = 0 if self.options.scenario else TRUCE_SECONDS * self.hz
        self.regrow_seconds = REGROW_SECONDS
        self.saplings = {}
        self.paused = False
        self.speed = 4
        self.result = None
        # Only the six bounded classroom exercises have a time budget.
        self.limit = 900 * self.hz if self.options.scenario else 0
        self.board = board or (
            frontier(self.options.seed, self.options.layout)
            if self.options.map == "frontier"
            else generate(self.options.map, self.options.scenario == 4)
        )
        self.terrain_revision = 0
        self.world_event = None
        self.season = 0
        self.next_weather = next_warning(self)
        self.flashes = []
        self.support = []
        self.geo = grid(self.board.size)
        self.sea = frozenset(self.board.sea)
        self.islands = frozenset(self.board.islands)
        self.ridges = self.board.walls.difference(self.board.river, self.board.lakes, self.sea, self.board.forest)
        self.tower_masks = {}
        self.rng = self.options.seed
        self.events = []
        n = len(self.board.homes)
        self.alliances = [0, 1, 0, 1] if self.options.layout == "teams" else list(range(n))
        if self.options.layout == "pairs":
            self.alliances = [s // 2 for s in range(n)]
        self.effects = []
        self.market = new_market(self.board, n)
        self.eliminated = []
        self.serial = [0] * n
        self.log = []
        self.handled = set()
        self.stops = 0
        self.alerts = [0] * n
        self.objects = {}
        self.actors = {}
        self.resources = {}
        self._source_mask = 0
        self._visible_nodes = {}
        self.blocks = set(self.board.walls)
        self.next_ids = list(range(1, n + 2))
        other = "spark" if self.options.opponent == "bastion" else "bastion"
        defaults = [other, self.options.opponent, "kite", "forge", "reactor", "cedar", "granite", "amber"]
        profiles = self.options.profiles or defaults[:n]
        self.teams = [Team(p) for p in profiles]
        if self.board.version >= 5:
            for team in self.teams:
                team.modern, team.crystal, team.wood = True, 0, START_WOOD
                team.campaign = True
                team.industry = True
        if self.options.mode == "play":
            self.teams[0].profile = "human"
        self.start_position()
        self.wildlife = populate(self)
        self.observe()

    def start_position(self):
        scenario = self.options.scenario
        for s, home in enumerate(self.board.homes):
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
                x, y = self.geo.point(home)
                dx = 1 if x < self.board.size // 2 else -1
                self.spawn("guard", s, self.geo.cell(x + 2 * dx, y))
                if not scenario:
                    for i, j in ((1, -2), (2, -1), (2, 1), (1, 2)):
                        self.spawn("worker", s, self.geo.cell(x + i * dx, y + j))
        if not scenario:
            for kind, p, amount in self.board.nodes:
                self.spawn(kind, -1, p, stock=amount)

    def spawn(self, kind, side, pos, *, stock=None, building=False):
        identifier = self.next_ids[side]
        self.next_ids[side] += len(self.next_ids)
        hp = stock if stock is not None else PRODUCTS[kind].hp
        # The first entity of each side is its original HQ. Losing it never
        # promotes a surviving annex or changes the price/stats of later sites.
        annex = kind == "hq" and self.teams[side].industry and identifier != side + 1
        if annex:
            hp = ANNEX_HP
        if kind == "hq" and "fortify" in self.teams[side].upgrades:
            hp += FORTRESS_HP
        obj = Entity(identifier, kind, side, pos, hp, hp, annex=annex)
        if building:
            obj.remaining = PRODUCTS[kind].seconds * self.hz
            obj.hp -= obj.max_hp * 4 // 5
        self.index(obj)
        return obj

    def index(self, obj):
        self.objects[obj.id] = obj
        if obj.side < 0:
            self.resources[obj.pos] = obj
            self._source_mask |= bit(obj.pos)
            self._visible_nodes.clear()
        else:
            self.actors[obj.id] = obj
        if not obj.unit and not (obj.kind == "wood" and not obj.hp):
            self.blocks.add(obj.pos)

    def remove(self, obj):
        del self.objects[obj.id]
        if obj.side < 0:
            del self.resources[obj.pos]
            self._source_mask &= ~bit(obj.pos)
            self._visible_nodes.clear()
            self.saplings.pop(str(obj.id), None)
            for team in self.teams:
                team.nodes.pop(str(obj.id), None)
        else:
            del self.actors[obj.id]
        if not obj.unit and not (obj.kind == "wood" and not obj.hp):
            self.blocks.remove(obj.pos)

    def own(self, side):
        return [u for u in self.actors.values() if u.side == side]

    @property
    def truce(self):
        return self.tick < self.truce_until

    def known_blocks(self, side):
        eyes = self.eyes[side]
        known = {
            u.pos for u in self.actors.values() if not u.unit and eyes & bit(u.pos)
        }
        for key, stock in self.teams[side].nodes.items():
            obj = self.objects[int(key)]
            if stock or obj.kind != "wood":
                known.add(obj.pos)
        return self.board.walls | known

    def observe(self):
        self.eyes = vision(self.actors.values(), self.geo, self.alliances, self)
        air_vision(self)
        remember_hqs(self)
        for s, team in enumerate(self.teams):
            team.explored |= self.eyes[s]
            alliance = self.alliances[s]
            # Reuse the visible resource list until its membership changes.
            # Mask intersections are word-parallel, independent of forest density.
            visible = self.eyes[s] & self._source_mask
            old, nodes = self._visible_nodes.get(alliance, (-1, []))
            if old != visible:
                nodes = []
                remaining = visible
                while remaining:
                    p = remaining.bit_length() - 1
                    obj = self.resources[p]
                    nodes.append((str(obj.id), obj))
                    remaining ^= bit(p)
                self._visible_nodes[alliance] = (visible, nodes)
            for key, obj in nodes:
                team.nodes[key] = obj.hp

    def notice(self, side, text, pos=None, *, cue=None):
        for s in range(len(self.teams)):
            if side in (-1, s):
                self.serial[s] += 1
        entry = dict(
            tick=self.tick, side=side, text=text, id=len(self.events) + 1, serial=self.serial.copy()
        )
        if pos is not None:
            entry["pos"] = list(self.geo.point(pos))
        if cue:
            entry["cue"] = cue
        self.events.append(entry)

    def state(self):
        return public_world(self, 0 if self.options.mode == "play" and 0 not in self.eliminated else None)

    def issue(self, side, identifier, data):
        """One account for both paths, with idempotence scoped to (side, match)."""
        key = (side, identifier)
        if key in self.handled:
            return False, "Приказ уже обработан"
        if side in self.eliminated:
            return False, "Сторона выбыла"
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

    def planning_due(self, side, team):
        period = LEVELS[self.options.difficulty][0]
        if not team.industry:
            return not self.tick % self.hz and (
                not team.modern or team.profile in ("kite", "forge") or not (self.tick // self.hz) % period)
        # Spread full, redacted 256² snapshots across simulation ticks, not
        # animation frames. The weather system immediately clears affected
        # paths. Stagger the more expensive strategic refresh, one side per
        # tick, instead of launching eight searches on the same frame.
        mem = team.memory
        if not self.tick or mem.get("rethink"):
            return True
        if mem.get("terrainRevision", 0) != self.terrain_revision:
            return self.tick % len(self.teams) == side
        offset = side * self.hz // len(self.teams)
        if (self.tick - offset) % self.hz:
            return False
        if not (self.tick - offset) % (period * self.hz):
            return True
        if any(team.nodes.get(uid) == 0 for uid in mem.get("gathering", ())):
            return True
        if not mem.get("threatened"):
            # Only observations available to this side may trigger a decision.
            homes = [b.pos for b in self.own(side) if b.kind == "hq" and not b.remaining]
            return any(u.fighter and u.kind != "medic" and self.alliances[side] != self.alliances[u.side]
                       and self.eyes[side] & bit(u.pos) and any(self.geo.dist(u.pos, p) <= 14 for p in homes)
                       for u in self.actors.values())
        return False

    def plans(self):
        choices = {}
        for s, team in enumerate(self.teams):
            if team.profile != "human" and s not in self.eliminated and self.planning_due(s, team):
                memory = team.memory
                if team.industry and any(team.nodes.get(uid) == 0 for uid in memory.get("gathering", ())):
                    memory = dict(memory, rethink="источник истощён, перераспределяю рабочих")
                agent = Commander(public_world(self, s, planning=True), s, team.profile, memory, self.rng)
                choices[s] = agent.strategy()
        return choices

    def step(self, commands=(), *, by_side=None):
        """Gather human and all AI intentions before mutating this tick's world."""
        if self.paused or self.result:
            refused = (False, "Игра на паузе или завершена")
            if by_side is not None:
                return {side: [refused] * len(queue) for side, queue in by_side.items()}
            return [refused for _ in commands]
        choices = self.plans()
        answers = []
        # LAN passes an authenticated queue per seat; local callers still use
        # the original flat list for seat 0. No command contains a trusted seat.
        replies = {}
        for offset in range(len(self.teams)):
            s = (self.tick + offset) % len(self.teams)
            team = self.teams[s]
            if team.profile == "human":
                if by_side is not None:
                    replies[s] = [self.issue(s, uid, data) for uid, data in by_side.get(s, ())]
                elif s == 0:
                    answers = [self.issue(s, uid, data) for uid, data in commands]
            elif s in choices:
                orders, memory, goal, reason, label = choices[s]
                previous_status = team.memory.get("status")
                team.memory = memory
                if memory.get("status") and memory["status"] != previous_status:
                    self.notice(s, f'{NAMES[team.profile]} · Utility AI · {memory["status"]}')
                statuses = [self.issue(s, f"ai:{self.tick}:{i}", data) for i, data in enumerate(orders)]
                for order, (ok, message) in zip(orders, statuses):
                    if not ok:
                        if team.industry:
                            refusal(memory, order, message, self.tick, self.hz)
                        continue
                    key = order["action"] + ":" + order.get("product", "")
                    if why := memory.get("intent", {}).get(key):
                        self.notice(s, f"{NAMES[team.profile]} · Utility AI · {why}")
                if team.goal != goal:
                    previous = team.goal or "Старт"
                    if statuses and not statuses[0][0]:
                        label = "отказ: " + statuses[0][1]
                    intro = DOCTRINES[team.profile] + ". " if not team.goal else ""
                    marker = f"{s + 1} · " if len(self.teams) > 2 else ""
                    self.notice(
                        s,
                        f"{marker}{NAMES[team.profile]} · Utility AI · {previous} → {goal}: {reason}. {intro}"
                        f"Приказ: {label}",
                        memory.get("target"),
                    )
                team.goal, team.reason = goal, reason
        self.rng = (1664525 * self.rng + 1013904223) & 0xFFFFFFFF
        if self.flashes:
            # Keep short, anonymous sound cues through several wire frames at ×8.
            self.flashes = [f for f in self.flashes
                            if self.tick - f["tick"] < self.hz * (5 if f["side"] < 0 else 1)]
        if self.teams[0].campaign:
            ledgers(self)
        if self.saplings:
            regrow(self)
        produce(self)
        update_air(self)
        if self.sea:
            update_ships(self)
        engaged, effects = contacts(self)
        if self.support:
            resolve_support(self, effects)
        update_zones(self, effects)
        movement(self, engaged)
        resolve_contacts(self, effects)
        control(self)
        self.tick += 1
        if self.next_weather is not None and self.tick >= self.next_weather:
            advance_weather(self)
        update_wildlife(self)
        if self.tick == self.truce_until:
            self.notice(-1, "Перемирие закончилось. Атака доступна")
        self.observe()
        self.finish_if_needed()
        return replies if by_side is not None else answers

    def finish_if_needed(self):
        bases = {u.side for u in self.actors.values() if u.kind == "hq" and not u.remaining}
        alive = {self.alliances[s] for s in bases}
        if self.options.layout in ("ffa", "eight", "pairs"):
            before = len(self.eliminated)
            for s, team in enumerate(self.teams):
                if self.alliances[s] in alive or s in self.eliminated:
                    continue
                self.eliminated.append(s)
                team.drone = team.flight = team.ship = None
                team.lab_job = None
                lose_control(self, self.alliances[s])
                for obj in self.own(s):
                    self.remove(obj)
                team.goal, team.reason = "Выбыл", "Потерян последний штаб"
                self.notice(-1, f"Сторона {s + 1} ({NAMES[team.profile]}) выбыла")
            if len(self.eliminated) != before:
                self.observe()  # Discard stale allied vision before delivery or saving.
        if len(alive) < 2:
            winner = next(iter(alive), -1)
            reason = (
                "Последние штабы потеряны одновременно" if not alive else "Уничтожены все штабы соперника"
            )
        elif self.options.scenario and self.tick >= self.limit:
            winner, reason = -1, "Лимит контрольной позиции: 15 минут"
        else:
            return
        self.result = dict(winner=winner, reason=reason)
        self.notice(-1, reason)

    def end_by_host(self):
        if self.result:
            raise Refused("Матч окончен")
        self.result = dict(winner=-1, reason="Матч завершён организатором")
        self.notice(-1, self.result["reason"])

    def surrender(self):
        if self.options.mode != "play" or self.result or 0 in self.eliminated:
            raise Refused("Сейчас нельзя сдаться")
        # FFA still has independent rivals; do not crown a random opponent on exit.
        self.result = dict(winner=-2 if self.options.layout in ("ffa", "eight", "pairs") else 1, reason="Игрок сдался")
        self.notice(-1, self.result["reason"])

    def dump(self):
        """Versioned JSON, never pickle. Derived geometry/visibility are rebuilt."""
        state = vars(self).copy()
        for key in ("board", "geo", "blocks", "eyes", "handled", "actors", "resources",
                    "_source_mask", "_visible_nodes", "sea", "islands", "ridges", "tower_masks"):
            state.pop(key)
        state.update(
            version=VERSION,
            board=self.board.snapshot(),
            options=self.options.model_dump(),
            objects=[
                vars(o) if o.side >= 0 else
                dict(id=o.id, kind=o.kind, side=-1, pos=o.pos, hp=o.hp, max_hp=o.max_hp)
                for o in self.objects.values()
            ],
            teams=[dict(vars(t), explored=hex(t.explored)) for t in self.teams],
        )
        return json.dumps(state, separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def restore(cls, snapshot):
        fields = json.loads(snapshot)
        version = fields.pop("version")
        if version not in ("local-1", "local-2", "local-3", "local-4", "local-5", "local-6", "local-7", "local-8", VERSION):
            raise Refused("Сохранение создано другой версией правил")
        # local-1 predates procedural terrain. Reconstruct only its frozen 64×64 layouts.
        board = Terrain.load(fields.pop("board")) if version != "local-1" else None
        fields["options"].setdefault("events_enabled", False)
        game = cls(fields.pop("options"), board=board)
        game.objects.clear()
        game.actors.clear()
        game.resources.clear()
        game._source_mask = 0
        game._visible_nodes.clear()
        game.blocks = set(game.board.walls)
        for data in fields.pop("objects"):
            game.index(Entity(**data))
        teams = fields.pop("teams")
        # A match already in progress on older rules must not suddenly stop.
        fields.setdefault("truce_until", 0)
        for team in teams:
            team["stats"].setdefault("wood", 0)
            team["stats"].setdefault("gold", 0)
            team["stats"].setdefault("oil", 0)
        if version != "local-1":
            for team in teams:
                team["explored"] = int(team["explored"], 16)
        # Old slots stored a side-wide timer. In flight we know the origin;
        # after return, preserve the residual wait on existing stations only.
        for side, data in enumerate(teams):
            if "drones" in data:
                continue
            trip = data.pop("drone", None)
            data["drones"] = [trip] if trip else []
            ready = data.get("air_ready", {}).get("drone", 0)
            if trip:
                ready = max(ready, trip["end"] + AIR["rest"] * game.hz)
            if ready > fields["tick"]:
                for unit in game.own(side):
                    if unit.kind == "station" and (not trip or unit.pos == trip["origin"]):
                        unit.ready = ready
        game.teams = [Team(**data) for data in teams]
        vars(game).update(fields)
        if not game.options.scenario and not game.result:
            game.limit = 0  # Old active slots keep their elapsed time, not their old deadline.
        game.handled = {(entry["side"], entry["id"]) for entry in game.log}
        game.observe()
        return game

    def replay(self):
        """Reissue player requests at their original ticks. AI is recomputed, not trusted."""
        copy = Game(self.options.model_dump(), board=original_board(self))
        copy.truce_until = self.truce_until
        copy.limit = self.limit
        for src, dst in zip(self.teams, copy.teams):
            dst.campaign = src.campaign
            dst.industry = src.industry
            if not src.campaign:
                dst.known_hqs.clear()
        copy.regrow_seconds = self.regrow_seconds
        timeline = defaultdict(list)
        if self.options.mode == "play":
            for entry in self.log:
                if entry["side"] == 0:
                    timeline[entry["tick"]].append((entry["id"], entry["data"]))
        while copy.tick < self.tick and not copy.result:
            copy.step(timeline[copy.tick])
        if self.result and not copy.result:
            if self.result["reason"] == "Игрок сдался":
                copy.surrender()
            elif self.result["reason"] == "Матч завершён организатором":
                copy.end_by_host()
            elif self.result["reason"].startswith("Истекло время. Очки:"):
                # Preserve a completed historical match, including its legacy points.
                copy.result = self.result.copy()
                copy.notice(-1, copy.result["reason"])
        copy.paused, copy.speed = self.paused, self.speed
        return copy
