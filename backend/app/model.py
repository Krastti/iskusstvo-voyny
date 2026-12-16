"""Game data and the two public views. Neither the browser nor an AI gets the world."""

from dataclasses import dataclass, field
from itertools import chain
from secrets import randbits
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .balance import (
    AREAS, AIR, BUILD_RADIUS, DISTRICT_RADII, campaign_products, UPKEEP, UPKEEP_PERIOD,
    board_radius,
    RESOURCES,
    INITIAL,
    MAX_POP,
    MODERN_PRODUCTS,
    MODERN_SUPPLY,
    BASE_SLOTS,
    HELI_RADIUS,
    NAMES,
    ORDERS,
    PRODUCTS,
    SUPPLY,
    UNITS, LATE_CHARGES,
)
from .grid import bit
from .market import plaza, posts, self_study
from .wildlife import visible_wildlife


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


ProfileName = Literal["spark", "bastion", "kite", "forge", "reactor", "cedar", "granite", "amber", "echo", "swift"]


class Options(Strict):
    mode: Literal["play", "watch"] = "play"
    map: Literal["valley", "islands", "ridge", "frontier"] = "valley"
    seed: int = Field(default=1, ge=0, lt=2**31)
    difficulty: Literal["easy", "normal", "hard"] = "normal"
    layout: Literal["duel", "ffa", "teams", "eight", "pairs"] = "duel"
    profiles: list[ProfileName] | None = Field(default=None, min_length=2, max_length=8)
    opponent: ProfileName = "spark"
    hz: int = Field(default=10, ge=10, le=20)
    events_enabled: bool = True
    scenario: int | None = Field(default=None, ge=1, le=6)

    @model_validator(mode="after")
    def check_position(self):
        n = 2 if self.layout == "duel" else 8 if self.layout in ("eight", "pairs") else 4
        if self.profiles:
            if len(self.profiles) != n:
                raise ValueError("Нужен профиль для каждой стороны")
            self.opponent = self.profiles[1]
        if n > 2:
            self.map = "frontier"
        if self.scenario and (n != 2 or self.profiles):
            raise ValueError("У позиции фиксированные стороны")
        if self.scenario and self.mode != "watch":
            raise ValueError("Контрольные позиции доступны только при наблюдении")
        if self.scenario:
            self.opponent = "spark" if self.scenario in (2, 5, 6) else "bastion"
            self.map = "valley"
        # Draw once, before the room/snapshot is created. Zero is an explicit seed.
        if self.map == "frontier" and "seed" not in self.model_fields_set:
            self.seed = randbits(31)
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
        "sail",
        "recall",
        "prepare",
        "activate",
        "support",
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
        if self.action in ("move", "advance", "patrol", "rally", "build", "drone", "transport", "sail", "activate", "support") and self.at is None:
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
    hit_audience: int | None = None
    offline: int = 0
    charge: str | None = None
    ship_ready: bool = False
    damaged_at: int = -1000
    repaired_at: int = -1000
    repair_credit: int = 0
    annex: bool = False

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

    def show(self, hz: int, tick: int, eyes: int | None, private: bool, point, viewer=None) -> dict:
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
        if self.annex:
            data["annex"] = True
        if self.offline > tick:
            data["offline"] = self.offline
        if private and self.side >= 0:
            if self.kind in ("platform", "station"):
                data["available"] = self.ready
            if self.kind == "port":
                data["shipReady"] = self.ship_ready
            if self.charge:
                data["charge"] = self.charge
            action = self.order.get("action")
            if action == "mine":
                data["mineId"] = self.order["target"]
                data["mineTicks"] = self.work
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
            and tick - self.last_hit <= hz * 0.8
            and (viewer is None or self.hit_audience is None or bit(viewer) & self.hit_audience)
            and (eyes is None or bit(self.hit_pos) & eyes)
        ):
            data["hit"] = list(point(self.hit_pos))
            data["hitTick"] = self.last_hit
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
    modern: bool = False
    campaign: bool = False  # False for local-6 and earlier, irrespective of terrain.
    industry: bool = False  # Absent on local-7 slots; preserve prices, HQ and placement rules.
    grants: int = 0
    sun_uses: int = 0
    lab_job: dict | None = None
    unpaid: bool = False
    known_hqs: dict[str, int] = field(default_factory=dict)
    ship: dict | None = None
    drones: list[dict] = field(default_factory=list)
    flight: dict | None = None
    air_ready: dict = field(default_factory=lambda: dict(drone=0, transport=0))
    explored: int = 0
    nodes: dict[str, int] = field(default_factory=dict)
    deliveries: list[list[int]] = field(default_factory=list)
    stats: dict = field(default_factory=lambda: dict(ore=0, crystal=0, wood=0, gold=0, oil=0, produced=0, lost=0, buildings=0))
    goal: str = ""
    reason: str = ""
    memory: dict = field(default_factory=dict)

    @property
    def drone(self):
        """Compatibility view of the first active survey for single-flight clients."""
        return self.drones[0] if self.drones else None

    @drone.setter
    def drone(self, trip):
        self.drones = [trip] if trip else []

    @property
    def prices(self):
        if self.campaign:
            return campaign_products(self.sun_uses, self.industry)
        return MODERN_PRODUCTS if self.modern else PRODUCTS

    def build_radius(self, size):
        if not self.campaign:
            return 0
        if not self.industry:
            return BUILD_RADIUS.get(size, 0)
        return DISTRICT_RADII[2 if "district2" in self.upgrades else 1 if "district1" in self.upgrades else 0]

    def upkeep(self, own):
        if not self.campaign:
            return 0
        # A passenger is still on the roster. Orders are not yet employees.
        return sum(UPKEEP.get(u.kind, 0) for u in own) + sum(
            UPKEEP.get(u["kind"], 0) for trip in (self.flight, self.ship) if trip
            for u in trip["passengers"]
        )

    @staticmethod
    def sun_reserved(own):
        return any(u.charge in LATE_CHARGES or any(q["product"] in LATE_CHARGES for q in u.queue) for u in own)

    def lab_slots(self):
        return self.prices[self.lab_job["product"]].pop if self.lab_job else 0

    def capacity(self, own):
        used, cap = self.lab_slots(), 0
        prices = self.prices
        supply = MODERN_SUPPLY if self.modern else SUPPLY
        has_hq = False
        for obj in own:
            used += prices[obj.kind].pop
            if obj.charge in LATE_CHARGES:
                used += prices[obj.charge].pop
            if not obj.remaining:
                cap += supply.get(obj.kind, 0)
                has_hq |= obj.kind == "hq"
            for item in obj.queue:
                used += prices[item["product"]].pop
        if has_hq and self.modern:
            cap += BASE_SLOTS  # Extra HQs cannot bypass the gold requirement.
        for trip in (self.flight, self.ship):
            if trip:
                used += sum(prices[u["kind"]].pop for u in trip["passengers"])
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
            drones=[d.copy() for d in self.drones],
            flight=(dict(self.flight, passengers=[dict(id=u["id"], kind=u["kind"])
                                                 for u in self.flight["passengers"]])
                    if self.flight else None),
            airReady=dict(self.air_ready, drone=min((u.ready for u in own if u.kind == "station"
                                                      and not u.remaining and u.offline <= tick), default=0)),
            modern=self.modern,
            ship=(dict(self.ship, passengers=[dict(id=u["id"], kind=u["kind"])
                                             for u in self.ship["passengers"]])
                  if self.ship else None),
            campaign=self.campaign,
            industry=self.industry,
            sunUses=self.sun_uses,
            labJob=self.lab_job.copy() if self.lab_job else None,
            fusionPrice=vars(self.prices["fusion"]).copy(),
            sunPrice=vars(self.prices["sun"]).copy(),
            sunReserved=self.campaign and self.sun_reserved(own),
            upkeep=self.upkeep(own),
            upkeepDue=(tick // (hz * UPKEEP_PERIOD) + 1) * hz * UPKEEP_PERIOD,
            unpaid=self.unpaid,
            reserved=(sum(self.prices[item["product"]].pop for u in own for item in u.queue)
                      + sum(self.prices[u.charge].pop for u in own if u.charge in LATE_CHARGES)
                      + self.lab_slots()),
            pop=pop,
            cap=cap,
            idle=idle,
            upgrades=self.upgrades.copy(),
            goal=self.goal,
            reason=self.reason,
            stats=dict(self.stats, score=self.score(own)),
        )

    def score(self, own):
        def cost(kind):
            price = self.prices[kind]
            return price.ore + price.crystal + (price.wood + price.gold if self.modern else 0)

        value = sum(
            cost(u.kind) * u.hp // u.max_hp
            for u in own
            if not u.remaining
        )
        for trip in (self.flight, self.ship):
            if trip:
                value += sum(cost(u["kind"]) * u["hp"] // u["max_hp"] for u in trip["passengers"])
        return value + sum(self.stats[k] for k in RESOURCES) // 10


def tower_sight(game, pos):
    """Cache static terrain shadows by tower tile, never by team visibility."""
    if pos in game.tower_masks:
        return game.tower_masks[pos]
    geo, radius = game.geo, PRODUCTS["tower"].sight
    x, y = geo.point(pos)
    mask = geo.disk(pos, radius)
    for p in geo.around(pos, 2 * radius):
        if not (mask & bit(p)):
            continue
        a, b = geo.point(p)
        dx, dy = a - x, b - y
        steps = max(abs(dx), abs(dy))
        for i in range(1, steps):
            sample = geo.cell(x + round(dx * i / steps), y + round(dy * i / steps))
            if sample in game.ridges:
                mask &= ~bit(p)
                break
    game.tower_masks[pos] = mask
    return mask


def vision(objects, geo, alliances, game=None):
    masks = [0] * len(alliances)
    for obj in objects:
        if obj.side >= 0:
            if game is not None and obj.kind == "tower" and not obj.remaining:
                masks[alliances[obj.side]] |= tower_sight(game, obj.pos)
                continue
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


def visible_ships(game, side):
    visible = []
    for index, team in enumerate(game.teams):
        trip = team.ship
        if index == side or not trip:
            continue
        path = trip["path"]
        step = (len(path) - 1) * (game.tick - trip["start"]) // (trip["end"] - trip["start"])
        p = path[min(len(path)-1, max(0, step))]
        if bit(p) & game.eyes[side]:
            visible.append(p)
    return visible


def public_world(game, side: int | None, *, planning=False, observer_delta=False):
    # A delta may only follow a full spectator frame, never a private view.
    if observer_delta and (side is not None or planning):
        raise ValueError("Разностный кадр доступен только наблюдателю")
    eyes = game.eyes[side] if side is not None else None
    teams = [None] * len(game.teams)
    for s, team in enumerate(game.teams):
        if side is None or side == s or game.result:
            teams[s] = team.show(game.own(s), game.tick, game.hz)
            teams[s]["heliRadius"] = HELI_RADIUS.get(game.board.size, 0) if team.modern else 0
            teams[s]["radius"] = board_radius(game.board.size, team.upgrades)
            teams[s]["buildRadius"] = team.build_radius(game.board.size)
            teams[s]["canSelfStudy"] = self_study(game, s)
            teams[s]["marks"] = [
                dict(pos=d["pos"], end=d["end"], radius=AIR["reveal"])
                for i, ally in enumerate(game.teams)
                if team.campaign and game.alliances[s] == game.alliances[i]
                for d in ally.drones if d["end"] > game.tick
            ]
    entities = []
    # Static deposits are often thousands of cells. Players and planners only
    # enumerate discovered nodes. A harvested tree stays in memory under fog.
    known = game.teams[side].nodes if side is not None else {}
    sources = (game.objects[int(key)] for key in known) if side is not None else game.resources.values()
    for obj in chain(game.actors.values(), () if observer_delta else sources):
        if obj.side < 0:
            stock = obj.hp if side is None else known[str(obj.id)]
            if obj.kind == "wood" and not stock:
                continue
            data = obj.show(game.hz, game.tick, eyes, False, game.geo.point)
            data["hp"] = stock
        elif eyes is None or eyes & bit(obj.pos):
            data = obj.show(game.hz, game.tick, eyes, side is None or side == obj.side, game.geo.point, side)
        else:
            continue
        entities.append(data)
    plane = "" if observer_delta else "2" * game.geo.count
    if eyes is not None:
        plane = fog(game.teams[side].explored, eyes, game.geo.count)
    events = []
    for entry in () if planning else reversed(game.events):
        if side is None or entry["side"] in (side, -1):
            notice = {k: v for k, v in entry.items() if k != "side"}
            notice["id"] = entry["serial"][side] if side is not None else entry["id"]
            notice.pop("serial")
            if side is None and entry["side"] >= 0:
                notice["commander"] = entry["side"]
            events.append(notice)
            if len(events) == 30:
                if side is None:
                    # Unlimited games retain the full log for save/replay, but
                    # do not retransmit it in every spectator frame. Avoid
                    # copying the entire history just to scan backwards.
                    for index in range(entry["id"] - 2, -1, -1):
                        old = game.events[index]
                        if " · Utility AI · " in old["text"]:
                            events.append(dict({k: v for k, v in old.items() if k not in ("side", "serial")},
                                               commander=old["side"]))
                            if len(events) == 150:
                                break
                break
    # Do not expose start markers or the locations of unseen rich veins.
    # Known enemy outposts are last-seen markers, not live object references.
    private = side is not None and game.teams[side].campaign
    memory = game.teams[side].known_hqs if private else {}
    headquarters = [dict(pos=int(p), side=i) for p, i in memory.items()
                    if not eyes & bit(int(p))]
    flashes = []
    if not planning:
        for f in game.flashes:
            if side is not None and (not f["audience"] & bit(side) or not eyes & bit(f["pos"])
                                     or "from" in f and not eyes & bit(f["from"])):
                continue
            flashes.append({key: value for key, value in f.items() if key != "audience"})
    markets = [plaza(game, side, p) for p in posts(game.board)]
    laboratory = game.board.laboratory
    return dict(
        type="state",
        flashes=flashes,
        wildlife=[] if planning else visible_wildlife(game, eyes),
        remembered=sorted(headquarters, key=lambda mark: mark["pos"]),
        tick=game.tick,
        hz=game.hz,
        options=game.options.model_dump(exclude_none=True),
        limit=game.limit,
        speed=game.speed,
        paused=game.paused,
        result=game.result,
        size=game.board.size,
        homes=[list(game.geo.point(p)) if not private or i == side or eyes & bit(p) else [-1, -1]
               for i, p in enumerate(game.board.homes)],
        alliances=game.alliances.copy(),
        eliminated=game.eliminated.copy(),
        gates=list(game.board.gates),
        crossings=list(game.board.crossings),
        post=markets[0] if markets else None,
        posts=markets,
        laboratory=plaza(game, side, laboratory) if laboratory is not None else None,
        effects=[dict(kind=e["kind"], pos=e["pos"], end=e["end"], radius=AREAS[e["kind"]]["radius"],
                      **({k: e[k] for k in ("origin", "start") if k in e}
                         if side is None or side == e["side"] else {}))
                 for e in game.effects
                 if side is None or side in e["audience"]],
        forest=[] if planning or observer_delta else list(game.board.forest),
        **({"islands": game.islands} if planning else {}),
        biomes="" if planning or observer_delta else game.board.biomes,
        river=[] if planning else list(game.board.river),
        lakes=[] if planning else list(game.board.lakes),
        bridges=list(game.board.bridges),
        sea=game.sea if planning else [] if observer_delta else list(game.board.sea),
        otherShips=visible_ships(game, side) if side is not None else [],
        heart=[p for p in game.board.heart if not private or game.teams[side].explored & bit(p)],
        passes=[] if planning else list(game.board.passes),
        truceUntil=game.truce_until,
        regrowSeconds=game.regrow_seconds,
        generator=game.board.version,
        terrainRevision=game.terrain_revision,
        worldEvent=(dict(game.world_event, tiles=game.world_event["tiles"].copy()) if game.world_event else None),
        geography=game.board.geography,
        transposed=game.board.transposed,
        attempt=game.board.attempt,
        walls=game.board.walls if planning else [] if observer_delta else sorted(game.board.walls),
        entities=entities,
        fog=plane,
        teams=teams,
        events=events[::-1],
    )
