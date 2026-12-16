"""Plan a short, affordable dependency chain, then assign jobs from one wallet."""

from collections import Counter

from . import balance as rules
from .regional_brain import LATE_SECONDS, staffed


WORKSHOP = {k: b for b, tasks in rules.JOBS.items() for k in tasks if k in rules.UPGRADES}


class IndustryPolicy:
    def cost(self, kind):
        return [getattr(self.prices[kind], k) for k in rules.RESOURCES]

    def reserved(self, u):
        return any(u["id"] in order["ids"] for order in self.orders)

    def producer(self, kind):
        return next((u for u in self.built if u["kind"] == kind and not u["queue"] and not self.reserved(u)), None)

    def chain(self, product):
        """Postorder over genuine prerequisites, not a fixed sequence of purchases."""
        steps = []
        def add(kind, root=False):
            if not kind or kind in steps or (not root and (self.ready[kind] or kind in self.techs)):
                return
            if kind in rules.YARD_REQUIRED:
                add("yard")
            add(WORKSHOP.get(kind))
            add(rules.CAMPAIGN_NEEDS.get(kind) or rules.TECH.get(kind))
            if kind == "well":
                add("drilling")
            for resource, research in rules.MINING.items():
                if getattr(self.prices[kind], resource):
                    add(research)
            steps.append(kind)
        add(product, True)
        return steps

    def projects(self, goal):
        wanting = []
        def offer(score, kind, why, anchor=None, repeat=False):
            if not repeat and (self.stock[kind] or kind in self.upgrades):
                return
            if self.deferred(kind):
                return
            steps = self.chain(kind)
            first = steps[0]
            if ((len(steps) > 1 and (self.stock[first] or first in self.upgrades))
                    or self.deferred(first) or first == "coordination" and self.time < rules.SUPPORT["unlock"]):
                return
            if first in WORKSHOP and not self.producer(WORKSHOP[first]):
                return
            wanting.append((score, steps, why, anchor if first == kind else None))

        # What can be reached locally changes the opening, before any profile bonus.
        def nearest(kind):
            return min((self.geo.dist(self.position(u), self.home) for u in self.sources if u["kind"] == kind),
                       default=30)
        close = self.mem["walk"] <= self.geo.size * .44
        offer(152 if self.danger or close else 143, "factory",
              "до центра короткий путь, раньше подготовлю отряд" if close else "нужно пополнение отрядов")
        offer(146, "yard", "открою исследования и стройку" if close else "до центра далеко, начну с экономики")
        if self.danger:
            offer(151, "tower", "нужна защита у штаба")
            offer(135, "fortify", "укрепляю базу")
        offer(133 + 6*(not close and nearest("crystal") <= nearest("gold")), "gemcraft", "нужны кристаллы для развития")
        offer(130 + 6*(nearest("gold") < nearest("crystal") or close) + 4*(self.profile == "amber"),
              "goldcraft", "открою золото для казарм и содержания")
        if self.places <= 2 and self.stock["barracks"] == self.ready["barracks"] and self.team["cap"] < 32:
            offer(130, "barracks", "свободных мест почти не осталось", repeat=True)
        if self.stock["mine"] < len(self.bases):
            offer(125 if nearest("ore") > 7 else 103, "mine", "нужно стабильное железо", repeat=True)
        if self.time < self.mem.get("crampedUntil", 0):
            offer(150, "district2" if "district1" in self.techs else "district1", "не хватает доступных клеток")
        if self.expansion_site and self.time >= 100:
            anchor, reason = self.expansion_site
            priority = 129 if self.regional else (124 if goal == "Расширение" else 110)
            offer(priority, "hq", reason, anchor, repeat=True)
        for score, kind, p, why in self.targets:
            if self.in_district(p):
                offer(score, kind, why, p)
        if self.time >= 80:
            offer(104 + 6*(self.profile == "forge"), "tools", "повышаю отдачу от рабочих")
            offer(96 + 5*(self.profile == "bastion"), "tower", "улучшаю обзор при нехватке отрядов")
            offer(105 if len(self.structures) >= 6 else 90, "district1", "нужен запас клеток для крупных построек")
            offer(106 if nearest("ore") > 8 else 86, "depot", "обменяю излишки дерева, если не хватит железа")
            offer(94, "carpentry", "ускорю строительство")
        if self.time >= 140:
            offer(93 + 4*(self.profile == "spark"), "power", "поддержу уже нанятые отряды")
            offer(92 + 4*(self.profile == "bastion"), "armor", "снижу потери")
            offer(88, "carts", "ускорю доставку")
            offer(99 if nearest("oil") > 10 else 78, "well", "на дальние поездки нужна нефть")
            offer(97 + 5*(self.profile in ("echo", "kite")), "station", "не хватает обзора за пределами базы")
            if self.friends and (self.geo.dist(self.home, self.foe) > 24 or self.naval):
                offer(94 + 8*(self.profile == "swift"), "airfield", "есть дальний маршрут для высадки")
        if self.time >= 360:
            if self.time >= rules.SUPPORT["unlock"]:
                contested = self.time < self.mem.get("contestedUntil", 0)
                offer(97 + 7*contested + 7*(self.profile == "echo"), "platform", "нужна поддержка на спорных клетках")
            if self.regional and self.time >= LATE_SECONDS:
                if self.late:
                    offer(149, "nova", "после 40:00 приоритет у исследований поздней ветки")
                    if "nova" in self.techs:
                        offer(148, "silo", "после 40:00 готовлю площадку для позднего заказа", self.bases[-1])
                        if self.funds[4] < self.prices["sun"].oil and not self.team["sunReserved"]:
                            offer(146, "well", "нужно обеспечить поздний заказ нефтью")
                        offer(91, "reach2", "расширяю игровую зону")
            elif self.mem["bases"] or self.time > 600:
                # Earlier, a costly new branch competes with the rest of the
                # economy only out of surplus, unless it is our speciality.
                if (not self.regional or self.profile == "reactor" or "standard" in self.techs
                        or self.afford("nova") and self.funds[0] >= self.prices["nova"].ore * 2):
                    offer(91 + 7*(self.profile == "reactor"), "nova", "есть запас на позднюю ветку")
                if "nova" in self.techs:
                    offer(100, "silo", "открыта поздняя ветка", self.bases[-1])
                    offer(91, "reach2", "расширяю игровую зону")
        return sorted(wanting, key=lambda x: -x[0])

    def invest(self, goal):
        # hold_budget() already set aside the next two payrolls.
        desired = min(9, self.workers + (len(self.bases) - 1))
        if (len(self.economy) < desired and not self.done_or_queued("worker") and not self.deferred("worker")
                and (hq := self.producer("hq"))):
            self.pay_order("train", hq, "worker", "нужны рабочие для добычи и строительства")
        if (self.danger or len(self.friends) < 2) and len(self.economy) >= 3:
            self.hire_team()

        # After 40:00, reserve the current tariff before optional spending.
        # Recovery, wages and the first pair of units still take precedence.
        late = self.regional and self.late
        saving = self.late_order() if late else None
        candidates = self.projects(goal)
        plan = []
        for _, chain, why, anchor in candidates:
            step = chain[0]
            if step in plan:
                continue
            if not plan:
                plan = chain[:]
            if self.afford(step):
                if step in WORKSHOP:
                    paid = self.research(self.producer(WORKSHOP[step]), step, why)
                else:
                    paid = self.construct(step, anchor, why)
                if paid:
                    if step == plan[0]:
                        plan.pop(0)
                    break
            else:
                # Reserve only the immediate step. Other modules can use the remainder.
                self.funds = [max(0, f - c) for f, c in zip(self.funds, self.cost(step))]
                break
        for _, chain, _, _ in candidates:
            if len(plan) >= 3:
                break
            for kind in chain:
                if kind not in plan and not self.done_or_queued(kind):
                    plan.append(kind)
        self.mem["plan"] = plan[:3]
        if (self.time >= 240 and not self.deferred("wood") and self.funds[0] < 45
                and self.funds[2] >= 55 and (depot := self.producer("depot"))):
            cost, reward, amount = rules.BARTER["wood"]
            self.funds[2] -= cost
            self.funds[rules.RESOURCES.index(reward)] += amount
            self.investment(self.command("trade", [depot], product="wood"), "меняю избыток дерева на недостающее железо")

        if not self.regional or self.time < LATE_SECONDS:
            saving = self.late_order()
        if saving:
            self.mem["plan"] = [saving, *plan[:2]]
        if self.regional:
            self.lab_contract()
            self.trade_surplus()
        self.hire_team()
        # Working capital plus three concrete next costs. This is demand, not
        # a second wallet and never a grant of resources or a reservation twice.
        budget = [72, 30, 42, 24 + 3*self.team["upkeep"], 12 if self.ready["station"] else 0]
        if self.places >= 3 and "goldcraft" in self.techs:
            budget = [a + b for a, b in zip(budget, self.cost("heavy"))]
        for kind in self.mem["plan"]:
            budget = [a + b for a, b in zip(budget, self.cost(kind))]
        if self.ready["depot"] and self.team["ore"] < 60:
            budget[2] += 42
        self.mem["budget"] = budget

    def late_order(self):
        if (self.danger or "nova" not in self.techs or self.team["sunReserved"]
                or self.deferred("sun") or not (silo := self.producer("silo")) or silo.get("charge")):
            return
        kind = ("fusion" if self.regional and "synthesis" in self.techs and self.afford("fusion")
                and not self.deferred("fusion") else "sun")
        if self.places < self.prices[kind].pop:
            if self.regional and self.late:
                self.places = 0  # Keep a partial reserve while expanding capacity.
            return
        self.places -= self.prices[kind].pop
        if not self.pay_order("prepare", silo, kind, "есть свободные места и средства на поздний заказ"):
            self.funds = [max(0, f - c) for f, c in zip(self.funds, self.cost(kind))]
            return kind

    def hire_team(self):
        post = next((p for p in self.posts if staffed(p) and p.get("room") and p["pos"] not in self.islands
                     and p.get("hireReady", 0) <= self.tick), {})
        if (post and self.time >= rules.HIRE_SECONDS
                and "gemcraft" in self.techs and self.sustainable("shooter") and self.places >= self.prices["shooter"].pop
                and not self.reserved(self.base) and not self.deferred("shooter")
                and sum(u["kind"] == "shooter" for u in self.friends) < 1 + (self.profile == "granite")
                and self.afford("shooter", True)):
            self.investment(self.command("hire", [self.base], post["pos"] if self.regional else None, product="shooter"),
                            "удерживаю пост и могу оплачивать содержание")
            self.places -= self.prices["shooter"].pop
            self.funds[3] -= 2 * rules.UPKEEP["shooter"]
        if self.places < 1 or not (factory := self.producer("factory")):
            return
        options = [kind for kind in rules.JOBS["factory"] if not self.deferred(kind)
                   and all(not getattr(self.prices[kind], resource) or research in self.techs
                           for resource, research in rules.MINING.items())]
        kind = self.modern_recruit(options)
        if kind and self.afford(kind, True):
            self.orders.append(self.command("train", [factory], product=kind))
            self.places -= self.prices[kind].pop
            self.funds[3] -= 2 * rules.UPKEEP.get(kind, 0)

    def available_workers(self):
        return [u for u in self.economy if u["order"] in ("Свободен", "Добыча") and not u.get("cargo")
                and not u.get("waiting") and not self.reserved(u)]

    def construct(self, kind, anchor, why):
        centers = [anchor] if anchor is not None else self.bases
        workers = self.available_workers()
        if not workers:
            return False
        for p in centers:
            builder = min(workers, key=lambda u: (u["order"] != "Свободен", self.geo.dist(self.position(u), p)))
            allowed = (lambda site: self.annex_fits(site, p)) if self.regional and kind == "hq" else None
            if self.build(builder, kind, p, site_allowed=allowed):
                self.mem.setdefault("intent", {})["build:" + kind] = why
                return True
        if kind not in ("port", "hq"):
            self.mem["crampedUntil"] = self.time + 80
        self.mem["deferred"][kind] = self.tick + 18*self.hz
        self.mem["status"] = "нет подходящего места для «" + self.prices[kind].label + "», ищу расширение"
        return False

    def assign_workers(self):
        # Complete abandoned foundations and repair before assigning the mine.
        workers = self.available_workers()
        stores = [b for b in self.built if b["kind"] in ("hq", "depot") and str(b["id"]) not in self.mem["blocked"]]
        for worker in self.economy:
            if worker["order"] == "Свободен" and worker.get("cargo"):
                # A cancelled return path leaves a real cargo stack. Bring
                # it home before starting a new job, rather than losing it.
                pos = self.position(worker)
                for store in sorted(stores, key=lambda b: self.geo.dist(self.position(b), pos)):
                    if self.geo.route(pos, self.position(store), self.blocks, adjacent=True, budget=3200) is not None:
                        self.orders.append(self.command("interact", [worker], target=store["id"]))
                        break
            if worker.get("mineId") and self.team["ore"] >= self.mem["budget"][0] + 15:
                self.orders.append(self.command("stop", [worker]))
        busy = {self.geo.cell(*u["destination"]) for u in self.economy if u.get("destination")
                and u["order"] in ("Ремонт", "Строительство", rules.ORDERS["mine"])}
        jobs = [b for b in self.structures if b["progress"] < 1 or b["hp"] < b["maxHp"] and self.funds[2] > 4]
        if len(self.economy) >= 4 and self.team["ore"] < self.mem["budget"][0]:
            jobs.extend(b for b in self.built if b["kind"] == "mine" and b["hp"] == b["maxHp"]
                        and not any(u.get("mineId") == b["id"] for u in self.economy))
        for job in jobs:
            p = self.position(job)
            if not workers or p in busy or str(job["id"]) in self.mem["blocked"] or self.fog[p] != "2":
                continue
            w = min(workers, key=lambda u: (u["order"] != "Свободен", self.geo.dist(self.position(u), p)))
            if self.geo.route(self.position(w), p, self.blocks, adjacent=True, budget=2400) is not None:
                self.orders.append(self.command("interact", [w], target=job["id"]))
                workers.remove(w)
                busy.add(p)
        self.harvest(workers)

    def harvest(self, workers):
        by_kind = {k: [] for k in rules.RESOURCES}
        cells = {}
        for u in self.sources:
            k = u["kind"]
            if k not in rules.MINING or rules.MINING[k] in self.techs:
                by_kind[k].append(u)
                cells[self.position(u)] = u

        assigned = Counter(self.geo.cell(*w["destination"]) for w in self.economy if w.get("destination")
                           and w["order"] in ("Добыча", "Доставка") and not self.reserved(w))
        totals = Counter()
        for p, count in assigned.items():
            if p in cells:
                totals[cells[p]["kind"]] += count
        gaps = {k: need - self.team[k] for k, need in zip(rules.RESOURCES, self.mem["budget"])}
        stores = [self.position(b) for b in self.built if b["kind"] in ("hq", "depot")]
        # Don't spend an entire turn searching for a source on the far
        # side of the ocean. Build a local receiving point before sending
        # more than one worker on a long trip.
        distant = sum(n for p, n in assigned.items() if all(self.geo.dist(p, store) > 40 for store in stores))
        searches = 3
        for w in sorted(workers, key=lambda u: u["order"] != "Свободен"):
            before = self.geo.cell(*w["destination"]) if w.get("destination") else None
            previous = cells.get(before)
            if previous:
                k = previous["kind"]
                if gaps[k] > 7 * (totals[k] - 1):
                    continue
                totals[k] -= 1
                assigned[before] -= 1
            needed = sorted((k for k in gaps if by_kind[k] and gaps[k] > 7*totals[k]),
                            key=lambda k: gaps[k] / (1 + totals[k]) + 25*(k == "gold" and self.team["unpaid"]),
                            reverse=True)
            pos = self.position(w)
            for k in needed:
                ranked = sorted(by_kind[k], key=lambda u: (
                    12 * assigned[self.position(u)] + self.geo.dist(pos, self.position(u))
                    + min(self.geo.dist(self.position(u), p) for p in stores), u["id"]))
                for node in ranked[:8]:
                    p = self.position(node)
                    if assigned[p] >= 2:
                        continue
                    remote = all(self.geo.dist(p, store) > 40 for store in stores)
                    if remote and (distant or searches <= 0):
                        continue
                    if remote:
                        searches -= 1
                    if self.geo.route(pos, p, self.blocks, adjacent=True, budget=3000) is None:
                        continue
                    distant += remote
                    self.orders.append(self.command("interact", [w], target=node["id"]))
                    assigned[p] += 1
                    totals[k] += 1
                    break
                else:
                    continue
                break
            else:
                if w["order"] == "Добыча":
                    self.orders.append(self.command("stop", [w]))
        self.mem["gathering"] = [str(cells[p]["id"]) for p in assigned if assigned[p] and p in cells]
