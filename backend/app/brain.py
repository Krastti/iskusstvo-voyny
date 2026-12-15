"""Local Utility AI. This module has no reference to a Game or enemy internals.

The only inputs are a redacted world (as sent to a player), the side's own
memory, and a deterministic tie-breaker. Outputs are ordinary command requests.
"""

from collections import Counter
from dataclasses import dataclass

from .balance import BUILDINGS, DEPOSITS, LEVELS, PRODUCTS, UNITS
from .terrain import HOME, around, cell, dist, generate, point, preserves_access, route


@dataclass(frozen=True)
class Profile:
    initiative: int
    defence: int
    patience: int
    industry: int


PROFILES = {
    "spark": Profile(83, 48, 3, 5),
    "bastion": Profile(42, 87, 5, 15),
}


def position(obj):
    return cell(*obj["pos"])


def command(action, units, dest=None, **kwargs):
    data = {"action": action, "ids": [u["id"] for u in units], **kwargs}
    if dest is not None:
        data["at"] = list(point(dest))
    return data


class Commander:
    def __init__(self, view, side, profile, memory, roll):
        self.side = side
        self.roll = roll
        self.view = view
        self.team = view["teams"][side]
        self.tick, self.hz = view["tick"], view["hz"]
        self.time = self.tick // self.hz
        self.period, self.group, self.workers = LEVELS[view["options"]["difficulty"]]
        self.profile = profile
        self.weights = PROFILES[profile]
        self.mem = memory.copy()
        self.own = [u for u in view["entities"] if u["side"] == side]
        self.enemy = [u for u in view["entities"] if u["side"] == 1 - side]
        self.friends = [u for u in self.own if u["kind"] in UNITS[1:]]
        self.rivals = [u for u in self.enemy if u["kind"] in UNITS[1:]]
        self.economy = [u for u in self.own if u["kind"] == "worker"]
        self.structures = [u for u in self.own if u["kind"] in BUILDINGS]
        self.built = [u for u in self.structures if u["progress"] == 1]
        self.base = next((u for u in self.built if u["kind"] == "hq"), None)
        self.home = position(self.base) if self.base else HOME[side]
        self.foe = HOME[1 - side]
        self.funds = [self.team["ore"], self.team["crystal"]]
        self.upgrades = self.team["upgrades"] + [t["product"] for u in self.built for t in u["queue"]]
        self.occupied = {position(u) for u in view["entities"]}
        self.blocks = set(view["walls"]) | {position(u) for u in view["entities"] if u["kind"] not in UNITS}
        self.orders = []
        self.main, self.alt = generate(view["options"]["map"]).gates
        self.cores = [position(u) for u in self.enemy if u["kind"] == "hq"]
        known = [c for c in self.mem.get("bases", [self.foe]) if view["fog"][c] != "2" or c in self.cores]
        self.mem["bases"] = list(dict.fromkeys(self.cores + known))
        if self.mem["bases"]:
            self.foe = min(self.mem["bases"], key=lambda p: dist(p, self.home))
        else:
            # Search unexplored ground after discovering that the original base is gone.
            unseen = [p for p in range(0, 4096, 13) if view["fog"][p] == "0" and p not in self.blocks]
            if unseen:
                self.foe = unseen[(self.time // 55) % len(unseen)]

    def afford(self, kind, pay=False):
        price = PRODUCTS[kind]
        if self.funds[0] < price.ore or self.funds[1] < price.crystal:
            return False
        if pay:
            self.funds[0] -= price.ore
            self.funds[1] -= price.crystal
        return True

    def choose(self):
        troops = len(self.friends)
        losses = self.team["stats"]["lost"]
        danger = [u for u in self.rivals if dist(position(u), self.home) <= 8]
        near_pass = [u for u in self.rivals if abs(u["pos"][1] - self.main) <= 5]
        if near_pass and len(near_pass) > troops and losses > 0:
            self.mem["pressureUntil"] = self.time + 45
        pressure = self.mem.get("pressureUntil", 0) > self.time
        fortified = "fortify" in self.team["upgrades"]
        ready = self.base and not self.base["queue"]
        w = self.weights
        # Numeric priorities plus stable insertion order make equal scores reproducible.
        choices = [(35, "Развитие", "пополняю запасы и готовлю отряды")]
        if danger and troops:
            choices.append((200, "Защита базы", f"рядом со штабом отрядов соперника: {len(danger)}"))
        if troops and pressure:
            alt = cell(31, self.alt)
            if alt not in self.blocks and route(self.home, alt, self.blocks) is not None:
                choices.append((165, "Обход", f"потери: {losses}, первый путь сдерживают, второй открыт"))
            else:
                choices.append((165, "Отступление", "после потерь второй путь перекрыт"))
        if "fortify" not in self.upgrades and ready and self.afford("fortify"):
            choices.append(
                (w.defence + min(60, self.time // 3), "Укрепление", "есть руда, база без усиления")
            )
        if troops:
            ratio = troops - len(self.rivals)
            opening = self.profile == "spark" and self.time < 65 and not losses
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
            self.orders.append(command("research", [self.base], product="fortify"))
            label = "укрепить штаб, оставить отряды у базы"
            target = self.home
        elif goal in ("Защита базы", "Отступление"):
            target = self.home
            if goal == "Защита базы" and self.rivals:
                target = min(map(position, self.rivals), key=lambda p: dist(p, self.home))
            label = "к своему штабу"
        elif goal == "Обход":
            target = cell(31, self.alt)
            label = "через второй проход"
        elif goal == "Развитие":
            label = "нарастить добычу и производство"
            target = self.home
        changed = goal != self.mem.get("goal") or self.mem.get("target") != target
        if goal == "Наступление" and changed:
            self.mem["advanceUntil"] = self.time + 100
        if goal == "Защита базы":
            self.mem["advanceUntil"] = 0
        if goal not in ("Развитие", "Укрепление") and (changed or self.time % self.period == 0):
            members = [u for u in self.friends if changed or u["order"] == "Свободен"]
            members = sorted(members, key=lambda u: dist(position(u), target))[: self.group]
            if members:
                action = "move" if goal in ("Отступление", "Обход") else "advance"
                self.orders.append(command(action, members, target))
                if goal == "Обход":
                    self.orders.append(command("advance", members, self.foe, append=True))
                label += f" ({len(members)})"
        if goal == "Развитие" and self.time % self.period == 0:
            idle = [u for u in self.friends if u["kind"] == "scout" and u["order"] == "Свободен"]
            if idle:
                self.orders.append(command("move", idle[:1], cell(31, self.alt)))
        self.mem.update(goal=goal, target=target)
        if self.time % self.period == 0 and not self.view["options"].get("scenario"):
            self.develop()
        return self.orders, self.mem, goal, reason, label

    def build(self, worker, kind, anchor):
        slots = [
            p
            for p in around(anchor, 6)
            if p not in self.occupied
            and p not in self.blocks
            and self.view["fog"][p] == "2"
            and dist(p, anchor) >= 2
            and all(dist(p, position(u)) > 1 for u in self.structures)
        ]
        for p in sorted(slots, key=lambda p: (dist(p, anchor), dist(position(worker), p), p)):
            if (
                preserves_access(p, self.blocks)
                and route(position(worker), p, self.blocks, adjacent=True) is not None
            ):
                self.orders.append(command("build", [worker], p, product=kind))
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
        far = [u for u in nodes if 10 <= dist(self.home, position(u)) <= 32]
        anchor = self.home
        if far and self.time >= 210 and not stock["depot"]:
            needs.append((75, "depot"))
        if workers and not builders:
            unfinished = next((u for u in self.structures if u["progress"] < 1), None)
            worker = min(free or workers, key=lambda u: dist(position(u), self.home))
            if unfinished:
                self.orders.append(command("interact", [worker], target=unfinished["id"]))
            elif needs:
                _, kind = max(needs)
                if kind == "depot":
                    anchor = position(min(far, key=lambda u: dist(position(u), self.home)))
                if not self.afford(kind) or not self.build(worker, kind, anchor):
                    worker = None
            elif (
                self.base
                and self.base["hp"] < self.base["maxHp"] * 0.8
                and self.team["ore"] > 65
                and self.mem["goal"] != "Защита базы"
            ):
                self.orders.append(command("interact", [worker], target=self.base["id"]))
            else:
                worker = None
            if worker in free:
                free.remove(worker)
        self.allocate(free, nodes)
        if self.base and not self.base["queue"] and self.mem["goal"] != "Укрепление" and places > 0:
            if len(workers) < self.workers and self.afford("worker", True):
                self.orders.append(command("train", [self.base], product="worker"))
                places -= 1
        for building in self.built:
            if building["queue"]:
                continue
            if building["kind"] == "lab":
                for upgrade in ("tools", "power", "armor"):
                    if upgrade not in self.upgrades and self.afford(upgrade, True):
                        self.orders.append(command("research", [building], product=upgrade))
                        break
            if building["kind"] == "factory" and places:
                product = self.recruit(places)
                if product:
                    self.afford(product, True)
                    places -= PRODUCTS[product].pop
                    self.orders.append(command("train", [building], product=product))

    def allocate(self, free, nodes):
        # Recover from depletion: remember a previously seen source, or send
        # a worker towards a still-unexplored, reachable part of the near lane.
        assigned = Counter()
        for u in self.economy:
            if u.get("destination"):
                assigned[cell(*u["destination"])] += 1
        near = [(self.home, 0)] + [(position(u), 6) for u in self.built if u["kind"] == "depot"]
        for index, worker in enumerate(free):
            want = "crystal" if (index + worker["id"] // 3) % 3 == 2 else "ore"
            if self.funds[1] < 15 and self.funds[0] > 45:
                want = "crystal"
            if self.funds[1] > self.funds[0] * 0.9:
                want = "ore"

            def cost(u):
                p = position(u)
                return (
                    18 * (u["kind"] != want)
                    + 4 * assigned[p]
                    + dist(position(worker), p)
                    + min(dist(q, p) - bonus for q, bonus in near)
                )

            for node in sorted(nodes, key=cost):
                p = position(node)
                if assigned[p] >= 3 or route(position(worker), p, self.blocks, adjacent=True) is None:
                    continue
                if self.view["fog"][p] == "2":
                    self.orders.append(command("interact", [worker], target=node["id"]))
                else:
                    self.orders.append(command("move", [worker], p))
                assigned[p] += 1
                break
            else:
                # The same public, symmetric geographical landmarks are available to both sides.
                lane = self.main if (self.time // 40 + index) % 2 == 0 else self.alt
                self.orders.append(command("move", [worker], cell(24 if not self.side else 39, lane)))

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
        possible = {
            k: v - friendly[k] * 7 + ((self.roll >> (i * 4)) & 15)
            for i, (k, v) in enumerate(weights.items())
            if PRODUCTS[k].pop <= places and self.afford(k)
        }
        return max(possible, key=possible.get) if possible else None
