"""Local Utility AI. This module has no reference to a Game or enemy internals.

The only inputs are a redacted world (as sent to a player), the side's own
memory, and a deterministic tie-breaker. Outputs are ordinary command requests.
"""

from collections import Counter
from dataclasses import dataclass

from .balance import (
    AIR, BARTER, BUILDINGS, CHARGES, DEPOSITS, HIRE_SECONDS, LEVELS, OFFERS, POST_RADIUS, PRODUCTS, RESOURCES, UNITS,
)
from . import balance as rules
from .grid import grid
from .adaptive_brain import AdaptivePolicy


@dataclass(frozen=True)
class Profile:
    initiative: int
    defence: int
    patience: int
    industry: int


PROFILES = {
    "spark": Profile(83, 48, 3, 5),
    "bastion": Profile(42, 87, 5, 15),
    "kite": Profile(71, 45, 4, 8),
    "forge": Profile(51, 74, 6, 28),
    "reactor": Profile(43, 82, 7, 33),
    "cedar": Profile(68, 61, 7, 31),
    "granite": Profile(78, 63, 5, 16),
    "amber": Profile(58, 65, 5, 21),
    "echo": Profile(61, 69, 5, 22),
    "swift": Profile(75, 58, 4, 17),
}


class Commander(AdaptivePolicy):
    def position(self, obj):
        return self.geo.cell(*obj["pos"])

    def command(self, action, units, dest=None, **kwargs):
        data = {"action": action, "ids": [u["id"] for u in units], **kwargs}
        if dest is not None:
            data["at"] = list(self.geo.point(dest))
        return data

    def investment(self, data, why):
        """Record motivation at the decision point, not by guessing from the outcome."""
        self.mem.setdefault("intent", {})[data["action"] + ":" + data.get("product", "")] = why
        self.orders.append(data)

    def __init__(self, view, side, profile, memory, roll):
        self.geo = grid(view["size"])
        homes = [self.geo.cell(*p) for p in view["homes"]]
        self.side = side
        self.roll = roll
        self.view = view
        self.team = view["teams"][side]
        self.tick, self.hz = view["tick"], view["hz"]
        self.time = self.tick // self.hz
        self.truce = self.tick < view["truceUntil"]
        self.period, self.group, self.workers = LEVELS[view["options"]["difficulty"]]
        self.profile = profile
        self.weights = PROFILES[profile]
        self.adaptive = self.team.get("industry", False)
        self.regional = self.adaptive and view["generator"] >= 7
        self.islands = view.get("islands", frozenset()) if self.regional else frozenset()
        self.posts = view.get("posts") or ([view["post"]] if view["post"] else [])
        self.laboratory = view.get("laboratory")
        self.landmarks = [site["pos"] for site in self.posts]
        if self.laboratory:
            self.landmarks.append(self.laboratory["pos"])
        if profile == "forge" and not self.adaptive:
            self.workers += 2
        self.mem = memory.copy()
        self.mem.pop("intent", None)
        self.own = [u for u in view["entities"] if u["side"] == side]
        allies = view["alliances"]
        rivals = [i for i, a in enumerate(allies) if a != allies[side] and i not in view["eliminated"]]
        self.enemy = [u for u in view["entities"] if u["side"] in rivals]
        self.friends = [u for u in self.own if u["kind"] in UNITS[1:]]
        self.rivals = [u for u in self.enemy if u["kind"] in UNITS[1:]]
        self.economy = [u for u in self.own if u["kind"] == "worker"]
        self.structures = [u for u in self.own if u["kind"] in BUILDINGS]
        self.built = [u for u in self.structures if u["progress"] == 1 and not u.get("offline")]
        self.base = next((u for u in self.built if u["kind"] == "hq"), None)
        self.home = self.position(self.base) if self.base else homes[side]
        self.campaign = self.team.get("campaign", False)
        starts = [homes[s] for s in rivals if homes[s] >= 0]
        if self.campaign:
            starts = [m["pos"] for m in view["remembered"] if m["side"] in rivals]
        self.foe = min(starts, key=lambda p: self.geo.dist(p, self.home), default=self.home)
        self.funds = [self.team[k] for k in RESOURCES]
        self.modern = view["generator"] >= 5
        self.prices = rules.MODERN_PRODUCTS if self.modern else PRODUCTS
        if self.campaign:
            self.prices = (rules.campaign_products(self.team["sunUses"], True) if self.adaptive
                           else rules.campaign_products(self.team["sunUses"]))
        self.pioneer = view["generator"] >= 3 and profile in ("kite", "forge")
        self.upgrades = self.team["upgrades"] + [t["product"] for u in self.built for t in u["queue"]]
        self.occupied = {self.position(u) for u in view["entities"]}
        self.blocks = set(view["walls"])
        self.blocks.update(self.position(u) for u in view["entities"] if u["kind"] not in UNITS)
        self.orders = []
        self.main, self.alt = view["gates"]
        self.transposed = view.get("transposed", False)
        self.crossings = {(p % self.geo.size if self.transposed else p // self.geo.size): p
                          for p in view["crossings"]}
        if len(self.crossings) >= 2:
            self.main, self.alt = sorted(
                self.crossings, key=lambda y: self.geo.dist(self.home, self.crossings[y])
            )[:2]
        elif side > 1:
            self.main, self.alt = (self.geo.size - 1 - y for y in (self.main, self.alt))
        self.cores = [self.position(u) for u in self.enemy if u["kind"] == "hq"]
        gone = {homes[s] for s in view["eliminated"]}
        known = [
            c
            for c in self.mem.get("bases", starts)
            if c not in gone and (view["fog"][c] != "2" or c in self.cores)
        ]
        self.mem["bases"] = list(dict.fromkeys(self.cores + known))
        if self.mem["bases"]:
            self.foe = min(self.mem["bases"], key=lambda p: self.geo.dist(p, self.home))
        elif self.campaign:
            self.foe = self.explore_sector()
        else:
            # Search unexplored ground after discovering that the original base is gone.
            unseen = [
                p for p in range(0, self.geo.count, 13) if view["fog"][p] == "0" and p not in self.blocks
            ]
            if unseen:
                self.foe = unseen[(self.time // 55) % len(unseen)]

    def afford(self, kind, pay=False):
        price = self.prices[kind]
        costs = [getattr(price, k) for k in RESOURCES]
        if any(f < c for f, c in zip(self.funds, costs)):
            return False
        if pay:
            self.funds = [f - c for f, c in zip(self.funds, costs)]
        return True

    def pass_at(self, y):
        mid = self.geo.size // 2 - 1
        p = self.crossings.get(y, self.geo.cell(y, mid) if self.transposed else self.geo.cell(mid, y))
        if self.regional and not self.crossings:
            # Lake districts have no named ford. Prefer open public terrain.
            return min((q for q in self.geo.around(p, 12) if q not in self.blocks and q not in self.islands),
                       key=lambda q: self.geo.dist(q, p), default=self.home)
        return p

    def scout_choice(self):
        """One scout maps a pass; redirect the force when that pass is contested."""
        lane = self.pass_at(self.main)
        seen = any(self.geo.dist(self.position(u), lane) <= 9 for u in self.rivals)
        if seen and self.mem.get("switchUntil", -1) <= self.time:
            self.mem["switchUntil"] = self.time + 60
        if self.mem.get("switchUntil", -1) > self.time:
            if self.pass_at(self.alt) not in self.blocks:
                return 174, "Смена прохода", "разведка заметила соперника у первого прохода"
            return 174, "Отступление", "второй проход закрыт, сохраняю разведчиков"
        if len(self.friends) < 4 and self.time < 100 and not self.cores:
            return 97, "Разведка проходов", "проверю путь одним отрядом, остальных оставлю у базы"
        return 0, "", ""

    def industry_choice(self):
        """Track setbacks from our own roster; avoid waiting forever after a lost mine."""
        crew = len(self.economy)
        depots = sum(u["kind"] == "depot" for u in self.structures)
        if crew < self.mem.get("crew", crew) or depots < self.mem.get("depots", depots):
            self.mem["restoreUntil"] = self.time + 50
        self.mem.update(crew=crew, depots=depots)
        if self.mem.get("restoreUntil", -1) > self.time and (crew < self.workers or not depots):
            return 175, "Восстановление", "потеряны рабочие или склад, верну добычу и соберу резерв"
        if crew and self.base and self.base["hp"] < self.base["maxHp"] * 0.8 and self.funds[0] > 45:
            return 175, "Восстановление", "мастера займутся повреждённым штабом до следующего выхода"
        if crew and not depots and self.afford("depot") and self.time < 100:
            return 105, "Ближний склад", "сокращаю путь от первой залежи до разгрузки"
        return 0, "", ""

    def choose(self):
        troops = len(self.friends)
        losses = self.team["stats"]["lost"]
        danger = [u for u in self.rivals if self.geo.dist(self.position(u), self.home) <= 8]
        near_pass = [u for u in self.rivals if abs(u["pos"][1] - self.main) <= 5]
        if near_pass and len(near_pass) > troops and losses > 0:
            self.mem["pressureUntil"] = self.time + 45
        pressure = self.mem.get("pressureUntil", 0) > self.time
        fortified = "fortify" in self.team["upgrades"]
        ready = self.base and not self.base["queue"]
        w = self.weights
        # Numeric priorities plus stable insertion order make equal scores reproducible.
        choices = [(35, "Развитие", "пополняю запасы и готовлю отряды")]
        if self.profile == "kite" and troops:
            choices.append(self.scout_choice())
        if self.profile == "forge":
            choices.append(self.industry_choice())
        if danger and troops:
            choices.append((200, "Защита базы", f"рядом со штабом отрядов соперника: {len(danger)}"))
        if troops and pressure:
            alt = self.pass_at(self.alt)
            if alt not in self.blocks and self.geo.route(self.home, alt, self.blocks) is not None:
                choices.append((165, "Обход", f"потери: {losses}, первый путь сдерживают, второй открыт"))
            else:
                choices.append((165, "Отступление", "после потерь второй путь перекрыт"))
        if "fortify" not in self.upgrades and ready and self.afford("fortify"):
            choices.append(
                (w.defence + min(60, self.time // 3), "Укрепление", "есть железо, база без усиления")
            )
        if troops and self.truce and self.profile == "spark":
            choices.append((104, "Сбор у переправы", "до конца перемирия займу проход без боя"))
        if troops and not self.truce:
            ratio = troops - len(self.rivals)
            opening = self.profile == "spark" and self.tick < self.view["truceUntil"] + 65 * self.hz and not losses
            wave = self.mem.get("advanceUntil", 0) > self.time
            if (
                opening
                or wave
                or troops >= w.patience
                or (fortified and ratio >= 2 and troops >= 3)
                or (self.time > 720 and troops >= 2)
                or (not self.economy and (self.profile == "spark" or losses > 0))
            ):
                score = w.initiative + 6 * ratio + 40 * fortified + (30 if wave else 0)
                choices.append(
                    (score, "Наступление", f"своих отрядов: {troops}, в поле зрения: {len(self.rivals)}")
                )
        return max(choices, key=lambda a: a[0])[1:]

    def adapt(self, goal, reason):
        """React only to changes in the public view. Preserve urgent defensive choices."""
        if self.view["generator"] < 3:
            return goal, reason
        now, mem = self.time, self.mem
        post = self.view["post"]
        loss = post and not post["ours"] and mem.get("owned", False)
        mem["owned"] = bool(post and post["ours"])
        # Remember only actual visible work sites. A deposit disappearing in fog
        # must not trigger a response before the next visit.
        active = {str(self.position(u)): u["kind"] for u in self.view["entities"]
                  if u["kind"] in DEPOSITS and u["hp"] and self.view["fog"][self.position(u)] == "2"}
        old = mem.get("sources", {})
        depleted = next((k for p, k in old.items()
                         if p not in active and self.view["fog"][int(p)] == "2"), None)
        mem["sources"] = {p: k for p, k in old.items() if self.view["fog"][int(p)] != "2"} | active
        primary = self.pass_at(self.main)
        seen = self.view["fog"][primary] == "2"
        busy = any(self.geo.dist(self.position(u), primary) <= 6 for u in self.rivals)
        reopened = seen and not busy and mem.get("busy", False)
        if seen:
            mem["busy"] = busy
            if busy:
                mem.pop("reopened", None)
            elif reopened:
                mem["reopened"] = now + 75
        if goal in ("Защита базы", "Восстановление", "Смена прохода", "Обход", "Отступление"):
            mem.pop("reaction", None)
            return goal, reason
        if loss:
            mem["tradeAfter"] = now + 110
            if self.profile == "kite" and self.friends:
                mem["reaction"] = ["Поиск обхода", "потерял пост, проверю соседнюю переправу", now + 24]
            else:
                mem["reaction"] = ["Своя добыча", "потерял пост, направлю рабочего к железу", now + 25]
        elif now >= mem.get("rethink", 0):
            if depleted and self.profile == "forge" and self.economy:
                mem["reaction"] = ["Своя добыча", "источник иссяк, перераспределяю рабочих", now + 20]
            elif (seen and mem.get("reopened", -1) > now and self.profile == "kite"
                  and self.friends and now >= 60):
                mem.pop("reopened")
                mem["reaction"] = ["Открытый путь", "разведка видит свободную переправу", now + 20]
            elif (post and self.friends and self.profile in ("kite", "forge")
                  and not post["ours"] and now >= mem.get("tradeAfter", 48 if self.profile == "kite" else 115)
                  and (self.team["ore"] < 150 or self.team["wood"] >= 14)):
                mem["reaction"] = ["К торговому посту", "проверю обмен древесины вне базы", now + 110]
                mem["tradeAfter"] = now + 270
        plan = mem.get("reaction")
        if plan:
            if plan[2] > now and (self.friends or plan[0] == "Своя добыча"):
                mem["rethink"] = plan[2] + 30
                return plan[0], plan[1]
            mem.pop("reaction")
        return goal, reason

    def strategy(self):
        if self.modern:
            return self.modern_strategy()
        goal, reason = self.adapt(*self.choose())
        target, label = self.foe, "к базе соперника"
        if goal == "Укрепление":
            self.afford("fortify", True)
            self.orders.append(self.command("research", [self.base], product="fortify"))
            label = "укрепить штаб, оставить отряды у базы"
            target = self.home
        elif goal in ("Защита базы", "Отступление"):
            target = self.home
            if goal == "Защита базы" and self.rivals:
                target = min(map(self.position, self.rivals), key=lambda p: self.geo.dist(p, self.home))
            label = "к своему штабу"
        elif goal == "К торговому посту":
            target, label = self.view["post"]["pos"], "занять зону обмена"
        elif goal == "Своя добыча":
            target, label = self.home, "вернуть приоритет местной добыче"
        elif goal == "Поиск обхода":
            target, label = self.pass_at(self.alt), "проверить другой берег"
        elif goal == "Открытый путь":
            target, label = self.pass_at(self.main), "занять освободившийся проход"
        elif goal == "Сбор у переправы":
            target, label = self.pass_at(self.main), "двигаться к проходу"
        elif goal == "Разведка проходов":
            target, label = self.pass_at(self.main), "разведать первый проход"
        elif goal == "Восстановление":
            target, label = self.home, "собраться у штаба, восстановить производство"
        elif goal == "Ближний склад":
            target, label = self.home, "выделить строителя к ближайшей залежи"
        elif goal in ("Обход", "Смена прохода"):
            target = self.pass_at(self.alt)
            label = "через второй проход"
        elif goal == "Развитие":
            label = "нарастить добычу и производство"
            target = self.home
        changed = goal != self.mem.get("goal") or self.mem.get("target") != target
        if goal == "Наступление" and changed:
            self.mem["advanceUntil"] = self.time + 100
        if goal == "Защита базы":
            self.mem["advanceUntil"] = 0
        if goal not in ("Развитие", "Укрепление", "Ближний склад", "Своя добыча") and (
            changed or self.time % self.period == 0
        ):
            members = [u for u in self.friends if changed or u["order"] == "Свободен"]
            members = sorted(members, key=lambda u: self.geo.dist(self.position(u), target))[: self.group]
            if goal == "К торговому посту":
                members = members[:2] if changed else []
            if goal == "Разведка проходов":
                # One pathfinder only; do not dispatch the rest on every planning tick.
                probe = self.mem.get("probe")
                if any(u["id"] == probe for u in self.friends) and not changed:
                    members = []
                elif members:
                    members = [min(members, key=lambda u: u["kind"] != "scout")]
                    self.mem["probe"] = members[0]["id"]
            if members:
                action = (
                    "move"
                    if self.truce or goal
                    in ("Отступление", "Обход", "Разведка проходов", "Смена прохода", "Восстановление")
                    else "advance"
                )
                self.orders.append(self.command(action, members, target))
                if not self.truce and (goal == "Обход" or (goal == "Смена прохода" and len(self.friends) > 2)):
                    self.orders.append(self.command("advance", members, self.foe, append=True))
                label += f" ({len(members)})"
        if goal == "Развитие" and self.time % self.period == 0:
            idle = [u for u in self.friends if u["kind"] == "scout" and u["order"] == "Свободен"]
            if idle:
                self.orders.append(
                    self.command("move", idle[:1], self.pass_at(self.alt))
                )
        self.mem.update(goal=goal, target=target)
        if self.time % self.period == 0 and not self.view["options"].get("scenario"):
            self.develop()
        return self.orders, self.mem, goal, reason, label

    def build(self, worker, kind, anchor, *, site_allowed=None):
        slots = [
            p
            for p in self.geo.around(anchor, 6)
            if p not in self.occupied
            and p not in self.blocks
            and p not in self.view["bridges"]
            and all(self.geo.square_distance(p, center) > POST_RADIUS**2 for center in self.landmarks)
            and self.view["fog"][p] == "2"
            and (not self.campaign or kind == "hq" or any(
                u["kind"] == "hq" and self.geo.square_distance(self.position(u), p) <= self.team["buildRadius"]**2
                for u in self.built))
            and (kind == "port" or self.geo.dist(p, anchor) >= 2)
            and (kind != "port" or any(q in self.view["sea"] for q in self.geo.adj[p]))
            and all(self.geo.dist(p, self.position(u)) > 1 for u in self.structures)
            and (site_allowed is None or site_allowed(p))
        ]
        def priority(p):
            distance = self.geo.dist(p, anchor)
            if self.adaptive and kind not in ("port", "hq"):
                # An HQ ring of Manhattan distance two traps returning workers.
                # Prefer the district rim and leave busy access lanes open.
                distance = (9 * (distance <= 2) + distance
                            + 3 * sum(q in self.occupied for q in self.geo.adj[p]))
            return distance, self.geo.dist(self.position(worker), p), p

        for p in sorted(slots, key=priority):
            if (
                self.geo.preserves_access(p, self.blocks)
                and self.geo.route(self.position(worker), p, self.blocks, adjacent=True) is not None
            ):
                self.orders.append(self.command("build", [worker], p, product=kind))
                if self.campaign:
                    # Later workers in this batch already see the new foundation.
                    self.blocks.add(p)
                self.afford(kind, True)
                return True
        return False

    def expansion(self, stock, needs):
        """One affordable investment at a time; the other two profiles need no oil."""
        if not self.pioneer or self.time < 135 or not self.base:
            return False
        active = {u["kind"]: u for u in self.built if not u["queue"]}
        academy = active.get("academy")
        techs = self.team["upgrades"]
        goal = None
        if not stock["academy"]:
            goal = "academy"
        elif "drilling" not in self.upgrades:
            goal = "drilling"
        elif "drilling" in techs and not stock["well"]:
            goal = "well"
        elif self.profile == "kite":
            goal = next((k for k in ("station", "airfield") if not stock[k]), None)
        elif "standard" not in self.upgrades:
            goal = "standard"
        elif not stock["silo"]:
            goal = "silo"
        elif "standard" in techs and "reach1" not in self.upgrades and self.time >= 300:
            goal = "reach1"
        elif "reach1" in techs and "reach2" not in self.upgrades and self.time >= 600:
            goal = "reach2"
        elif "standard" in techs and "disrupt" not in self.upgrades and self.time >= 420:
            goal = "disrupt"
        elif "disrupt" in techs and "nova" not in self.upgrades and self.time >= 830 and self.team["gold"] >= 21:
            goal = "nova"
        if goal in BUILDINGS:
            needs.append((110, goal))
        elif goal and academy and self.afford(goal, True):
            reason = ("нет скважины, освою стабильную добычу" if goal == "drilling"
                      else "есть резерв на исследование: " + PRODUCTS[goal].label)
            self.investment(self.command("research", [academy], product=goal), reason)
        if self.profile == "kite":
            self.expeditions(active)
        elif "silo" in active:
            silo = active["silo"]
            if silo.get("charge") and not self.truce:
                def in_circle(u):
                    return self.geo.square_distance(self.position(silo), self.position(u)) <= self.team["radius"] ** 2

                candidates = [u for u in self.enemy if u["kind"] in BUILDINGS and in_circle(u)]
                if not candidates and silo["charge"] != "pulse":
                    candidates = [u for u in self.rivals if in_circle(u)]
                if candidates:
                    self.orders.append(self.command("activate", [silo], self.position(candidates[0])))
            elif not silo.get("charge"):
                # Once the late upgrade is funded, allow one limited savings window.
                # Do not spend each arriving drop on the first unlocked option.
                reserve = ("nova" in techs and stock["well"] and not self.mem.get("lateUsed")
                           and self.mem["goal"] != "Защита базы" and self.time < 1560)
                if reserve and not self.afford("sun"):
                    return self.funds[4] >= PRODUCTS["sun"].oil - 4 and self.time % 90 < 60
                for kind in reversed(CHARGES):
                    if CHARGES[kind] in techs and self.afford(kind, True):
                        if kind == "sun":
                            self.mem["lateUsed"] = True
                        self.investment(self.command("prepare", [silo], product=kind),
                                        f"накоплено {self.team['oil']} нефти, выбираю «{PRODUCTS[kind].label}»")
                        break
        # A limited savings window avoids both permanent hoarding and spending
        # the last iron on a recruit every time a new shipment arrives.
        return bool(goal and not self.afford(goal) and self.time % 90 < 60 and len(self.economy) >= 4
                    and self.mem["goal"] != "Защита базы")

    def expeditions(self, active):
        team = self.team
        pad = active.get("airfield")
        if pad and not team["flight"] and team["airReady"]["transport"] <= self.tick and self.funds[4] >= AIR["flightCost"]:
            reserved = {i for cmd in self.orders for i in cmd["ids"]}
            people = [u for u in self.friends if u["id"] not in reserved
                      and self.geo.dist(self.position(pad), self.position(u)) <= AIR["pickup"]]
            post = self.view["post"]
            point = post["pos"] if post and not post["ours"] else self.pass_at(self.main)
            site = next((p for p in self.geo.around(point, 4)
                         if self.view["fog"][p] != "0" and p not in self.occupied and p not in self.blocks
                         and (not self.modern or self.geo.square_distance(self.position(pad), p)
                              <= team["heliRadius"]**2)
                         and (not self.modern or sum(q not in self.occupied and q not in self.blocks
                                                    for q in self.geo.around(p, 2)) >= min(len(people), AIR["seats"]))), None)
            if people and site is not None:
                reason = "пост не наш, отправлю группу на разведанную площадку" if post and not post["ours"] else "путь разведан, переброшу резерв к проходу"
                self.investment(self.command("transport", [pad, *people[:AIR["seats"]]], site), reason)
                self.funds[4] -= AIR["flightCost"]
        station = active.get("station")
        if (station and not team["drone"] and team["airReady"]["drone"] <= self.tick
                and self.funds[4] >= AIR["droneCost"] and self.time >= self.mem.get("surveyAfter", 0)):
            areas = [self.pass_at(self.main), self.pass_at(self.alt), self.foe]
            if self.view["post"]:
                areas.insert(0, self.view["post"]["pos"])
            point = next((p for p in areas if self.view["fog"][p] == "0"), self.foe)
            reason = ("на карте есть белые пятна, расширю обзор" if self.view["fog"][point] == "0"
                      else "обновлю сведения о ранее разведанной области")
            self.investment(self.command("drone", [station], point), reason)
            self.mem["surveyAfter"] = self.time + 80
            self.funds[4] -= AIR["droneCost"]

    def develop(self):
        stock = Counter(u["kind"] for u in self.structures)
        ready = Counter(u["kind"] for u in self.built)
        workers = self.economy
        free = [u for u in workers if u["order"] == "Свободен"]
        builders = [u for u in workers if u["order"] in ("Строительство", "Ремонт")]
        places = self.team["cap"] - self.team["pop"]
        needs = []
        saving = self.expansion(stock, needs)
        if not stock["factory"]:
            needs.append((140, "factory"))
        if places <= 3 and self.team["cap"] < 100 and stock["house"] == ready["house"]:
            needs.append((150, "house"))
        if self.time > 110 and not stock["lab"]:
            needs.append((60 + self.weights.industry, "lab"))
        if self.time > 240 and stock["factory"] < 2:
            needs.append((55, "factory"))
        nodes = [
            u
            for u in self.view["entities"]
            if (u["kind"] in DEPOSITS or (self.pioneer and u["kind"] == "oil"
                    and self.geo.dist(self.home, self.position(u)) <= 40))
            and u["hp"] > 0
            and self.mem.get("blocked", {}).get(str(u["id"]), -1) <= self.tick
        ]
        far = [u for u in nodes if 10 <= self.geo.dist(self.home, self.position(u)) <= 32]
        anchor = self.home
        if self.profile == "forge" and not stock["depot"] and nodes:
            far = [u for u in nodes if self.view["fog"][self.position(u)] == "2"]
            if far:
                needs.append((155, "depot"))
        elif far and self.time >= 210 and not stock["depot"]:
            needs.append((75, "depot"))
        if self.profile == "forge" and not stock["hq"] and self.afford("hq"):
            needs.append((180, "hq"))
        if workers and not builders:
            unfinished = next((u for u in self.structures if u["progress"] < 1), None)
            worker = min(free or workers, key=lambda u: self.geo.dist(self.position(u), self.home))
            if unfinished:
                self.orders.append(self.command("interact", [worker], target=unfinished["id"]))
            elif (
                self.mem["goal"] == "Восстановление"
                and self.base
                and self.base["hp"] < self.base["maxHp"] * 0.8
                and self.funds[0] > 45
            ):
                self.orders.append(self.command("interact", [worker], target=self.base["id"]))
            elif needs:
                _, kind = max(needs)
                if kind == "depot":
                    anchor = self.position(
                        min(far, key=lambda u: self.geo.dist(self.position(u), self.home))
                    )
                if not self.afford(kind) or not self.build(worker, kind, anchor):
                    worker = None
            elif (
                self.base
                and self.base["hp"] < self.base["maxHp"] * 0.8
                and self.team["ore"] > 65
                and self.mem["goal"] != "Защита базы"
            ):
                self.orders.append(self.command("interact", [worker], target=self.base["id"]))
            else:
                worker = None
            if worker in free:
                free.remove(worker)
        if self.view["generator"] >= 2:
            # Release optional gatherers once their one-off upgrade is funded.
            by_cell = {self.position(u): u["kind"] for u in nodes}
            required = {"wood": "carpentry", "gold": "carts"}
            done = {k for k, item in required.items()
                    if item in self.upgrades or self.team[k] >= getattr(PRODUCTS[item], k)}
            depot = next((o for o in self.built if o["kind"] == "depot"), None)
            post = self.view["post"]
            if (post and post.get("room") and self.base and self.time >= getattr(rules, "LEGACY_HIRE", HIRE_SECONDS)
                    and places >= PRODUCTS["shooter"].pop and sum(u["kind"] == "shooter" for u in self.friends) < 2
                    and self.afford("shooter", True)):
                self.investment(self.command("hire", [self.base]), "гарнизон держит пост, усилю дальнюю поддержку")
                places -= PRODUCTS["shooter"].pop
            can_trade = (post and post["ours"] and post.get("staffed")
                         and post["ready"] <= self.tick and self.base)
            if can_trade and "carpentry" in self.upgrades:
                cost, amount = OFFERS["ore"]
                if self.funds[2] >= cost:
                    self.orders.append(self.command("exchange", [self.base], product="ore"))
                    self.funds[2] -= cost
                    self.funds[0] += amount
                else:
                    done.discard("wood")
            elif depot and len(workers) >= 5:
                for k, (cost, reward, _) in BARTER.items():
                    if required[k] not in self.upgrades or self.team[reward] >= (75 if reward == "ore" else 35):
                        continue
                    if self.team[k] >= cost:
                        self.orders.append(self.command("trade", [depot], product=k))
                    else:
                        done.discard(k)
            if self.pioneer and self.profile == "forge" and self.time >= 600 and self.team["gold"] < 21:
                done.discard("gold")
            if self.team["oil"] > 30:
                done.add("oil")
            busy = {uid for order in self.orders for uid in order["ids"]}
            if self.mem["goal"] == "Своя добыча" and self.time >= self.mem.get("reassign", 0):
                reserve = next((u for u in workers if u["id"] not in busy and u["order"] == "Добыча"
                                and by_cell.get(self.geo.cell(*u["destination"])) != "ore"), None)
                if reserve:
                    free.append(reserve)
                    busy.add(reserve["id"])
                    self.mem["reassign"] = self.time + 30
            for u in workers:
                if (u["id"] not in busy and u["order"] == "Добыча"
                        and by_cell.get(self.geo.cell(*u["destination"])) in done):
                    free.append(u)
            nodes = [u for u in nodes if u["kind"] not in done]
        self.allocate(free, nodes)
        if self.base and not self.base["queue"] and self.mem["goal"] != "Укрепление":
            upgrade = next((name for name in ("carts", "carpentry")
                            if name not in self.upgrades and self.afford(name)), None)
            if upgrade and len(workers) >= 4:
                self.afford(upgrade, True)
                self.orders.append(self.command("research", [self.base], product=upgrade))
            elif places > 0 and len(workers) < self.workers and self.afford("worker", True):
                self.orders.append(self.command("train", [self.base], product="worker"))
                places -= 1
        if saving:
            return
        for building in self.built:
            if building["queue"]:
                continue
            if building["kind"] == "lab":
                for upgrade in ("tools", "power", "armor"):
                    if upgrade not in self.upgrades and self.afford(upgrade, True):
                        self.orders.append(self.command("research", [building], product=upgrade))
                        break
            if building["kind"] == "factory" and places > 0:
                if (
                    self.mem["goal"] == "Восстановление"
                    and len(workers) < self.workers
                    and self.funds[0] < 65
                ):
                    continue
                product = self.recruit(places)
                if product:
                    self.afford(product, True)
                    places -= PRODUCTS[product].pop
                    self.orders.append(self.command("train", [building], product=product))

    def allocate(self, free, nodes):
        # Recover from depletion: remember a previously seen source, or send
        # a worker towards a still-unexplored, reachable part of the near lane.
        assigned = Counter()
        for u in self.economy:
            if u.get("destination"):
                assigned[self.geo.cell(*u["destination"])] += 1
        assignments = Counter()
        for u in nodes:
            assignments[u["kind"]] += assigned[self.position(u)]
        available = {u["kind"] for u in nodes}
        near = [(self.home, 0)] + [(self.position(u), 6) for u in self.built if u["kind"] == "depot"]
        for index, worker in enumerate(free):
            want = "crystal" if (index + worker["id"] // (len(self.view["teams"]) + 1)) % 3 == 2 else "ore"
            if self.funds[1] < 15 and self.funds[0] > 45:
                want = "crystal"
            if self.funds[1] > self.funds[0] * 0.9:
                want = "ore"

            if self.view["generator"] >= 2:
                # A base can always grow on just iron and crystals. Use spare
                # workers on each optional resource through the regular order API.
                for k, quota in (("ore", 2), ("crystal", 1), ("gold", 1), ("wood", 1), ("oil", 1)):
                    if k in available and assignments[k] < quota:
                        want = k
                        break

            if self.mem["goal"] == "Своя добыча" and index == 0 and "ore" in available:
                want = "ore"

            def cost(u):
                p = self.position(u)
                return (
                    (90 if want == "oil" else 32 if self.view["generator"] >= 2 else 18) * (u["kind"] != want)
                    + 4 * assigned[p]
                    + self.geo.dist(self.position(worker), p)
                    + min(self.geo.dist(q, p) - bonus for q, bonus in near)
                )

            for node in sorted(nodes, key=cost):
                p = self.position(node)
                if (
                    assigned[p] >= 3
                    or self.geo.route(self.position(worker), p, self.blocks, adjacent=True) is None
                ):
                    continue
                if self.view["fog"][p] == "2":
                    self.orders.append(self.command("interact", [worker], target=node["id"]))
                else:
                    self.orders.append(self.command("move", [worker], p))
                assigned[p] += 1
                assignments[node["kind"]] += 1
                break
            else:
                # Explore a public crossing; never use concealed deposit coordinates.
                lane = self.main if (self.time // 40 + index) % 2 == 0 else self.alt
                self.orders.append(
                    self.command(
                        "move",
                        [worker],
                        self.pass_at(lane) if self.crossings else
                        self.geo.cell(self.geo.size // 2 + (-8 if not self.side % 2 else 7), lane),
                    )
                )

    def recruit(self, places):
        friendly = Counter(u["kind"] for u in self.friends)
        rivals = Counter(u["kind"] for u in self.rivals)
        weights = {
            "scout": 55 - friendly["scout"] * 50 - min(22, self.time // 12),
            "runner": self.weights.initiative // 2 + 5 * rivals["medic"],
            "guard": self.weights.defence // 2 + 9 * rivals["runner"] + 15,
            "medic": 13 + 13 * min(4, len(self.friends)) - 40 * friendly["medic"],
            "heavy": 22 + 10 * rivals["guard"] + (36 if self.time > 175 else 0),
        }
        if self.profile == "kite" and friendly["scout"] < 2:
            weights["scout"] = 120
        possible = {
            k: v - friendly[k] * 7 + ((self.roll >> (i * 4)) & 15)
            for i, (k, v) in enumerate(weights.items())
            if PRODUCTS[k].pop <= places and self.afford(k)
        }
        return max(possible, key=possible.get) if possible else None
