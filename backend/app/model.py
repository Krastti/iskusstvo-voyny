"""Game data and the two public views. Neither the browser nor an AI gets the world."""

from dataclasses import dataclass, field
from itertools import chain
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .balance import (
    AREAS,
    board_radius,
    RESOURCES,
    INITIAL,
    MAX_POP,
    NAMES,
    ORDERS,
    PRODUCTS,
    SUPPLY,
    UNITS,
)
from .grid import bit
from .market import plaza


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


ProfileName = Literal["spark", "bastion", "kite", "forge"]


class Options(Strict):
    mode: Literal["play", "watch"] = "play"
    map: Literal["valley", "islands", "ridge", "frontier"] = "valley"
    seed: int = Field(default=1, ge=0, lt=2**31)
    difficulty: Literal["easy", "normal", "hard"] = "normal"
    layout: Literal["duel", "ffa", "teams"] = "duel"
    profiles: list[ProfileName] | None = Field(default=None, min_length=2, max_length=4)
    opponent: ProfileName = "spark"
    hz: int = Field(default=10, ge=10, le=20)
    scenario: int | None = Field(default=None, ge=1, le=6)

    @model_validator(mode="after")
    def check_position(self):
        n = 2 if self.layout == "duel" else 4
        if self.profiles:
            if len(self.profiles) != n:
                raise ValueError("Нужен профиль для каждой стороны")
            self.opponent = self.profiles[1]
        if n == 4:
            self.map = "frontier"
        if self.scenario and (n != 2 or self.profiles):
            raise ValueError("У позиции фиксированные стороны")
        if self.scenario and self.mode != "watch":
            raise ValueError("Контрольные позиции доступны только при наблюдении")
        if self.scenario:
            self.opponent = "spark" if self.scenario in (2, 5, 6) else "bastion"
            self.map = "valley"
        return self


class Command(Strict):
    action: Literal[
        "move",
        "advance",
        "patrol",
        "stop",
        "hold",
        "interact",
        "build",
        "train",
        "research",
        "cancel",
        "rally",
        "trade",
        "exchange",
        "hire",
        "drone",
        "transport",
        "recall",
        "prepare",
        "activate",
    ]
    ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=MAX_POP)
    at: list[Annotated[int, Field(ge=0, lt=256)]] | None = Field(default=None, min_length=2, max_length=2)
    target: int | None = Field(default=None, gt=0)
    product: str | None = Field(default=None, max_length=25)
    append: bool = False
    index: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_shape(self):
        if len(set(self.ids)) != len(self.ids):
            raise ValueError("Повтор объекта")
        if self.action in ("move", "advance", "patrol", "rally", "build", "drone", "transport", "activate") and self.at is None:
            raise ValueError("Нужна точка")
        if self.action in ("build", "train", "research") and self.product not in PRODUCTS:
            raise ValueError("Нужен тип")
        if self.action == "interact" and self.target is None:
            raise ValueError("Нужна цель")
        return self


@dataclass
class Entity:
    id: int
    kind: str
    side: int
    pos: int
    hp: int
    max_hp: int
    remaining: int = 0  # construction ticks
    rally: int | None = None
    queue: list[dict] = field(default_factory=list)
    order: dict = field(default_factory=dict)
    pending: list[dict] = field(default_factory=list)
    cargo: dict = field(default_factory=dict)
    path: list[int] = field(default_factory=list)
    path_goal: int | None = None
    move_at: int = 0
    retry: int = 0
    work: int = 0
    ready: int = 0
    last_hit: int = -100
    hit_pos: int | None = None
    offline: int = 0
    charge: str | None = None

    @property
    def unit(self):
        return self.kind in UNITS

    @property
    def fighter(self):
        return self.unit and self.kind != "worker"

    def assign(self, order, append=False):
        if append and self.order:
            self.pending.append(order)
            return
        if not append:
            self.pending.clear()
        self.order = order
        self.work = self.retry = 0
        self.path.clear()
        self.path_goal = None

    def finish(self):
        next_order = self.pending.pop(0) if self.pending else {}
        self.order = {}
        self.assign(next_order, append=True)

    def show(self, hz: int, tick: int, eyes: int | None, private: bool, point) -> dict:
        progress = 1 - self.remaining / (PRODUCTS[self.kind].seconds * hz) if self.remaining else 1
        data = dict(
            id=self.id,
            kind=self.kind,
            side=self.side,
            pos=list(point(self.pos)),
            hp=self.hp,
            maxHp=self.max_hp,
            progress=round(progress, 4),
            queue=[],
            order="",
        )
        if self.offline > tick:
            data["offline"] = self.offline
        if private and self.side >= 0:
            if self.charge:
                data["charge"] = self.charge
            action = self.order.get("action")
            data["order"] = (
                "Доставка" if self.cargo and action == "gather" else ORDERS.get(action, "Свободен")
            )
            data["waiting"] = len(self.pending)
            for item in self.queue:
                part = 1 - item["remaining"] / (PRODUCTS[item["product"]].seconds * hz)
                data["queue"].append(dict(product=item["product"], progress=round(part, 4)))
            if self.rally is not None:
                data["rally"] = list(point(self.rally))
            if self.cargo:
                data["cargo"] = self.cargo.copy()
            if "pos" in self.order:
                data["destination"] = list(point(self.order["pos"]))
        if (
            self.hit_pos is not None
            and tick - self.last_hit <= hz * 0.35
            and (eyes is None or bit(self.hit_pos) & eyes)
        ):
            data["hit"] = list(point(self.hit_pos))
        return data


@dataclass
class Team:
    profile: str
    ore: int = INITIAL[0]
    crystal: int = INITIAL[1]
    wood: int = 0
    gold: int = 0
    oil: int = 0
    upgrades: list[str] = field(default_factory=list)
    drone: dict | None = None
    flight: dict | None = None
    air_ready: dict = field(default_factory=lambda: dict(drone=0, transport=0))
    explored: int = 0
    nodes: dict[str, int] = field(default_factory=dict)
    deliveries: list[list[int]] = field(default_factory=list)
    stats: dict = field(default_factory=lambda: dict(ore=0, crystal=0, wood=0, gold=0, oil=0, produced=0, lost=0, buildings=0))
    goal: str = ""
    reason: str = ""
    memory: dict = field(default_factory=dict)

    def capacity(self, own):
        used = cap = 0
        for obj in own:
            used += PRODUCTS[obj.kind].pop
            if not obj.remaining:
                cap += SUPPLY.get(obj.kind, 0)
            for item in obj.queue:
                used += PRODUCTS[item["product"]].pop
        if self.flight:
            used += sum(PRODUCTS[u["kind"]].pop for u in self.flight["passengers"])
        return used, min(MAX_POP, cap)

    def show(self, own, tick, hz):
        pop, cap = self.capacity(own)
        idle = [u.id for u in own if u.kind == "worker" and not u.order]
        income = [
            sum(x[i] for x in self.deliveries if x[0] > tick - 60 * hz and len(x) > i)
            for i in range(1, len(RESOURCES) + 1)
        ]
        return dict(
            name=NAMES[self.profile],
            ore=self.ore,
            crystal=self.crystal,
            wood=self.wood,
            gold=self.gold,
            oil=self.oil,
            income=income,
            drone=self.drone.copy() if self.drone else None,
            flight=(dict(self.flight, passengers=[dict(id=u["id"], kind=u["kind"])
                                                 for u in self.flight["passengers"]])
                    if self.flight else None),
            airReady=self.air_ready.copy(),
            pop=pop,
            cap=cap,
            idle=idle,
            upgrades=self.upgrades.copy(),
            goal=self.goal,
            reason=self.reason,
            stats=dict(self.stats, score=self.score(own)),
        )

    def score(self, own):
        value = sum(
            (PRODUCTS[u.kind].ore + PRODUCTS[u.kind].crystal) * u.hp // u.max_hp
            for u in own
            if not u.remaining
        )
        if self.flight:
            value += sum((PRODUCTS[u["kind"]].ore + PRODUCTS[u["kind"]].crystal) * u["hp"] // u["max_hp"]
                         for u in self.flight["passengers"])
        return value + sum(self.stats[k] for k in RESOURCES) // 10


def vision(objects, geo, alliances):
    masks = [0] * len(alliances)
    for obj in objects:
        if obj.side >= 0:
            masks[alliances[obj.side]] |= geo.disk(
                obj.pos, 2 if obj.remaining else PRODUCTS[obj.kind].sight
            )
    return [masks[a] for a in alliances]


def fog(explored: int, visible: int, count: int):
    # Least-significant bit corresponds to the north-west corner.
    # Convert the two packed integer planes in C. For a known visible cell
    # ASCII '1' + 1 = '2'; one byte per cell so carries can never cross a cell.
    known = f"{explored:0{count}b}".encode()
    seen = f"{visible:0{count}b}".encode().translate(_BINARY)
    combined = int.from_bytes(known) + int.from_bytes(seen)
    return combined.to_bytes(count).decode()[::-1]


_BINARY = bytes.maketrans(b"01", b"\x00\x01")


def public_world(game, side: int | None, *, planning=False):
    eyes = game.eyes[side] if side is not None else None
    teams = [None] * len(game.teams)
    for s, team in enumerate(game.teams):
        if side is None or side == s or game.result:
            teams[s] = team.show(game.own(s), game.tick, game.hz)
            teams[s]["radius"] = board_radius(game.board.size, team.upgrades)
    entities = []
    # Static deposits are often thousands of cells. Players and planners only
    # enumerate discovered nodes. A harvested tree stays in memory under fog.
    known = game.teams[side].nodes if side is not None else {}
    sources = (game.objects[int(key)] for key in known) if side is not None else game.resources.values()
    for obj in chain(game.actors.values(), sources):
        if obj.side < 0:
            stock = obj.hp if side is None else known[str(obj.id)]
            if obj.kind == "wood" and not stock:
                continue
            data = obj.show(game.hz, game.tick, eyes, False, game.geo.point)
            data["hp"] = stock
        elif eyes is None or eyes & bit(obj.pos):
            data = obj.show(game.hz, game.tick, eyes, side is None or side == obj.side, game.geo.point)
        else:
            continue
        entities.append(data)
    plane = "2" * game.geo.count if eyes is None else fog(game.teams[side].explored, eyes, game.geo.count)
    events = []
    for entry in () if planning else reversed(game.events):
        if side is None or entry["side"] in (side, -1):
            notice = {k: v for k, v in entry.items() if k != "side"}
            notice["id"] = entry["serial"][side] if side is not None else entry["id"]
            notice.pop("serial")
            events.append(notice)
            if len(events) == 30:
                if side is None:
                    # Keep older plan changes in observer history, never in the play feed.
                    for old in reversed(game.events[: entry["id"] - 1]):
                        if " · Utility AI · " in old["text"]:
                            events.append({k: v for k, v in old.items() if k not in ("side", "serial")})
                break
    return dict(
        type="state",
        tick=game.tick,
        hz=game.hz,
        options=game.options.model_dump(exclude_none=True),
        limit=game.limit,
        speed=game.speed,
        paused=game.paused,
        result=game.result,
        size=game.board.size,
        homes=[list(game.geo.point(p)) for p in game.board.homes],
        alliances=game.alliances.copy(),
        eliminated=game.eliminated.copy(),
        gates=list(game.board.gates),
        crossings=list(game.board.crossings),
        post=plaza(game, side),
        effects=[dict(kind=e["kind"], pos=e["pos"], end=e["end"], radius=AREAS[e["kind"]]["radius"],
                      **({k: e[k] for k in ("origin", "start") if k in e}
                         if side is None or side == e["side"] else {}))
                 for e in game.effects
                 if side is None or side in e["audience"]],
        biomes="" if planning else game.board.biomes,
        river=[] if planning else list(game.board.river),
        lakes=[] if planning else list(game.board.lakes),
        bridges=list(game.board.bridges),
        passes=[] if planning else list(game.board.passes),
        truceUntil=game.truce_until,
        regrowSeconds=game.regrow_seconds,
        generator=game.board.version,
        attempt=game.board.attempt,
        walls=game.board.walls if planning else sorted(game.board.walls),
        entities=entities,
        fog=plane,
        teams=teams,
        events=events[::-1],
    )
