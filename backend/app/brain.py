"""Local Utility AI. This module has no reference to a Game or enemy internals.

The only inputs are a redacted world (as sent to a player), the side's own
memory, and a deterministic tie-breaker. Outputs are ordinary command requests.
"""

from collections import Counter
from dataclasses import dataclass

from .balance import BARTER, BUILDINGS, DEPOSITS, LEVELS, PRODUCTS, UNITS
from .grid import grid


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
}


class Commander:
    def position(self, obj):
        return self.geo.cell(*obj["pos"])

    def command(self, action, units, dest=None, **kwargs):
        data = {"action": action, "ids": [u["id"] for u in units], **kwargs}
        if dest is not None:
            data["at"] = list(self.geo.point(dest))
        return data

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
        if profile == "forge":
            self.workers += 2
        self.mem = memory.copy()
        self.own = [u for u in view["entities"] if u["side"] == side]
        allies = view["alliances"]
        rivals = [i for i, a in enumerate(allies) if a != allies[side] and i not in view["eliminated"]]
        self.enemy = [u for u in view["entities"] if u["side"] in rivals]
        self.friends = [u for u in self.own if u["kind"] in UNITS[1:]]
        self.rivals = [u for u in self.enemy if u["kind"] in UNITS[1:]]
        self.economy = [u for u in self.own if u["kind"] == "worker"]
        self.structures = [u for u in self.own if u["kind"] in BUILDINGS]
        self.built = [u for u in self.structures if u["progress"] == 1]
        self.base = next((u for u in self.built if u["kind"] == "hq"), None)
        self.home = self.position(self.base) if self.base else homes[side]
        starts = [homes[s] for s in rivals]
        self.foe = min(starts, key=lambda p: self.geo.dist(p, self.home), default=self.home)
        self.funds = [self.team[k] for k in DEPOSITS]
        self.upgrades = self.team["upgrades"] + [t["product"] for u in self.built for t in u["queue"]]
        self.occupied = {self.position(u) for u in view["entities"]}
        self.blocks = set(view["walls"]) | {
            self.position(u) for u in view["entities"] if u["kind"] not in UNITS
        }
        self.orders = []
        self.main, self.alt = view["gates"]
        self.crossings = {p // self.geo.size: p for p in view["crossings"]}
        if self.crossings:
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
        else:
            # Search unexplored ground after discovering that the original base is gone.
            unseen = [
                p for p in range(0, self.geo.count, 13) if view["fog"][p] == "0" and p not in self.blocks
            ]
            if unseen:
                self.foe = unseen[(self.time // 55) % len(unseen)]

    def afford(self, kind, pay=False):
        price = PRODUCTS[kind]
        costs = [getattr(price, k) for k in DEPOSITS]
        if any(f < c for f, c in zip(self.funds, costs)):
            return False
        if pay:
            self.funds = [f - c for f, c in zip(self.funds, costs)]
        return True

    def pass_at(self, y):
        return self.crossings.get(y, self.geo.cell(self.geo.size // 2 - 1, y))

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

    def strategy(self):
        goal, reason = self.choose()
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
        if goal not in ("Развитие", "Укрепление", "Ближний склад") and (
            changed or self.time % self.period == 0
        ):
            members = [u for u in self.friends if changed or u["order"] == "Свободен"]
            members = sorted(members, key=lambda u: self.geo.dist(self.position(u), target))[: self.group]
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

    def build(self, worker, kind, anchor):
        slots = [
            p
            for p in self.geo.around(anchor, 6)
            if p not in self.occupied
            and p not in self.blocks
            and p not in self.view["bridges"]
            and self.view["fog"][p] == "2"
            and self.geo.dist(p, anchor) >= 2
            and all(self.geo.dist(p, self.position(u)) > 1 for u in self.structures)
        ]
        for p in sorted(
            slots, key=lambda p: (self.geo.dist(p, anchor), self.geo.dist(self.position(worker), p), p)
        ):
            if (
                self.geo.preserves_access(p, self.blocks)
                and self.geo.route(self.position(worker), p, self.blocks, adjacent=True) is not None
            ):
                self.orders.append(self.command("build", [worker], p, product=kind))
                self.afford(kind, True)
                return True
        return False

    def develop(self):
        stock = Counter(u["kind"] for u in self.structures)
        ready = Counter(u["kind"] for u in self.built)
        workers = self.economy
        free = [u for u in workers if u["order"] == "Свободен"]
        builders = [u for u in workers if u["order"] in ("Строительство", "Ремонт")]
        places = self.team["cap"] - self.team["pop"]
        needs = []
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
            if u["kind"] in DEPOSITS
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
            if depot and len(workers) >= 5:
                for k, (cost, reward, _) in BARTER.items():
                    if required[k] not in self.upgrades or self.team[reward] >= (75 if reward == "ore" else 35):
                        continue
                    if self.team[k] >= cost:
                        self.orders.append(self.command("trade", [depot], product=k))
                    else:
                        done.discard(k)
            busy = {uid for order in self.orders for uid in order["ids"]}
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
                for k, quota in (("ore", 2), ("crystal", 1), ("gold", 1), ("wood", 1)):
                    if k in available and assignments[k] < quota:
                        want = k
                        break

            def cost(u):
                p = self.position(u)
                return (
                    (32 if self.view["generator"] >= 2 else 18) * (u["kind"] != want)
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
