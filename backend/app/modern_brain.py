"""Public-view planning for Frontier v5. Older maps keep the old policy."""

from collections import Counter
from functools import lru_cache

from . import balance as rules
from .campaign_brain import CampaignPolicy


ECON = {
    # Early workshops and sustained fighting; conservative or specialized paths later.
    "spark":   dict(army=9, wood=2, crystals=170, gold=310),
    "bastion": dict(army=7, wood=3, crystals=150, gold=250),
    "kite":    dict(army=7, wood=2, crystals=100, gold=310),
    "forge":   dict(army=6, wood=3, crystals=80, gold=270),
    "reactor": dict(army=4, wood=2, crystals=60, gold=105),
    "cedar":   dict(army=12, wood=4, crystals=220, gold=135),
    "granite": dict(army=7, wood=2, crystals=55, gold=250),
    "amber":   dict(army=6, wood=2, crystals=100, gold=80),
}
@lru_cache(maxsize=24)
def water_distances(geo, sea, origin):
    """Shortest water paths from the public coast, cached per sea and port."""
    queue = [q for q in geo.adj[origin] if q in sea]
    distances = dict.fromkeys(queue, 0)
    for p in queue:
        for q in geo.adj[p]:
            if q in sea and q not in distances:
                distances[q] = distances[p] + 1
                queue.append(q)
    return distances


def beach_room(geo, dest, sea, blocks, occupied, count):
    if dest in blocks or dest in occupied:
        return False
    seen, queue, found = {dest}, [(dest, 0)], 0
    for p, steps in queue:
        if p not in blocks and p not in occupied and any(q in sea for q in geo.adj[p]):
            found += 1
            if found >= count:
                return True
        if steps < 10:
            for q in geo.adj[p]:
                if q not in seen and q not in blocks:
                    seen.add(q)
                    queue.append((q, steps+1))
    return False


class ModernPolicy(CampaignPolicy):
    def modern_strategy(self):
        if not self.adaptive:
            plan = ECON[self.profile]
            if self.campaign and self.profile == "granite":
                plan = dict(plan, gold=135)  # Make payroll before the market opens.
            reaction = self.profile_reaction()
            if self.time % self.period and reaction is None:
                return self.orders, self.mem, self.mem.get("goal", ""), self.team.get("reason", ""), ""
            if self.time % self.period:
                return self.tactical_reaction(reaction)
        self.stock = Counter(u["kind"] for u in self.structures)
        self.ready = Counter(u["kind"] for u in self.built)
        self.techs = set(self.team["upgrades"])
        self.places = self.team["cap"] - self.team["pop"]
        self.danger = [u for u in self.rivals if self.geo.dist(self.position(u), self.home) <= 16]
        self.post = self.view["post"]
        self.fog = self.view["fog"]
        self.targets = []
        self.economic_reason = None
        self.naval = None
        self.naval_stage = set()
        self.captain = next((u for u in self.built if u["kind"] == "port"), None)
        self.post_lost = self.mem.get("lostPostUntil", 0) > self.time
        if self.post:
            if self.mem.get("hasPost") and not self.post["ours"]:
                self.mem["lostPostUntil"] = self.time + 110
                self.post_lost = True
            self.mem["hasPost"] = self.post["ours"]
        self.gold_sites = [u for u in self.view["entities"] if u["kind"] == "gold" and u["hp"] > 0]
        self.visible_threats = [self.position(u) for u in self.rivals if u["kind"] != "medic"]

        self.held_slots = 0
        if self.campaign:
            if self.adaptive and not self.economy:
                self.mem.update(terrainRevision=self.view.get("terrainRevision", 0), gathering=[], plan=["worker"],
                                budget=self.cost("worker"), threatened=bool(self.danger))
                self.mem.pop("rethink", None)
            if recovering := self.restore_workers():
                return recovering
            self.hold_budget()
            seams = set(self.view["heart"])
            self.seams = [u for u in self.view["entities"] if u["kind"] in rules.RESOURCES
                          and u["hp"] and self.position(u) in seams]
        if self.adaptive:
            return self.adaptive_strategy()
        if self.base:
            self.exchange_wood()
            self.plan_technology(plan)
            self.plan_navies()
            self.plan_workers(plan)
            self.plan_recruits(plan)
            self.places += self.held_slots
            self.plan_abilities()
        if reaction:
            return self.tactical_reaction(reaction)
        return self.deploy(*self.modern_goal())

    def deploy(self, goal, reason, target):
        label = "без нового передвижения"
        reserved = {i for order in self.orders for i in order["ids"]} | self.naval_stage
        changed = (goal, target) != (self.mem.get("goal"), self.mem.get("target"))
        waiting = self.mem.pop("dispatch", ()) if self.adaptive else ()
        if target is not None:
            members = [u for u in self.friends if u["id"] not in reserved
                       and (changed or u["order"] == "Свободен" or u["id"] in waiting)]
            if self.adaptive:
                # A squad already at its destination does not need repeated path resets.
                members = [u for u in members if str(u["id"]) not in self.mem.get("resting", {})
                           and (self.geo.dist(self.position(u), target) > 2 or changed and u["order"] != "Свободен")]
            if goal in ("К торговому посту", "Береговая разведка"):
                members = members[:3 if self.profile == "granite" else 2] if changed else members[:1]
            elif goal == "Оборона штаба":
                members = members[:self.group]
            elif goal in ("Поздняя разведка", "Разведка центра", "Обход"):
                members = [min(members, key=lambda u: (u["kind"] != "scout", u["id"]))] if members else []
            elif goal == "Отход из центра" and not self.adaptive:
                members = [u for u in members if self.geo.dist(self.position(u), self.post["pos"]) < 23]
            elif goal == "Держу резерв" or (goal == "Изучение технологий" and self.truce):
                members = []
            else:
                members = sorted(members, key=lambda u: self.geo.dist(self.position(u), target))[:self.group]
            if members:
                action = "move" if self.truce or goal in ("Береговая разведка", "Поздняя разведка",
                                                        "Разведка центра", "Отход из центра") else "advance"
                if self.adaptive and self.geo.size >= 196:
                    # Each remote order invokes a full path check for each
                    # member. Keep nearby reactions immediate and spread only
                    # long trips across successive councils.
                    distant = [u for u in members if self.geo.dist(self.position(u), target) > 62]
                    if len(distant) > 2:
                        later = [u["id"] for u in distant[2:]]
                        self.mem["dispatch"] = later
                        members = [u for u in members if u["id"] not in later]
                self.orders.append(self.command(action, members, target))
                label = f"{action}: {len(members)}"
        self.mem.update(goal=goal, target=target)
        if self.economic_reason:
            # Logs state transitions, not every identical funding check.
            if self.economic_reason != self.mem.get("economicReason"):
                self.mem["economicReason"] = self.economic_reason
                self.mem["status"] = self.economic_reason
            if goal in ("Держу резерв", "Изучение технологий"):
                reason = self.economic_reason
        return self.orders, self.mem, goal, reason, label

    def profile_reaction(self):
        """Keep established openings and remembered, visible reactions on v5."""
        now, mem = self.time, self.mem
        post = self.view["post"]
        if self.profile in ("kite", "forge") and post:
            lost = (mem.get("owned") and not post["ours"])
            mem["owned"] = post["ours"]
            if lost:
                mem["tradeAfter"] = now + 110
                mem["legacyReaction"] = ["Поиск обхода" if self.profile == "kite" else "Своя добыча",
                                         "потерял пост, сохраняю доступ к собственным ресурсам", now + 24]
        if self.profile == "forge":
            crew = len(self.economy)
            if crew < mem.get("crew", crew):
                mem["restoreUntil"] = now + 50
            mem["crew"] = crew
            if mem.get("restoreUntil", 0) > now:
                return "Восстановление", "потеряны рабочие, возвращаю добычу", self.home
            if now == 0:
                return "Ближний склад", "сокращаю путь доставки с первой жилы", None
        if plan := mem.get("legacyReaction"):
            if now < plan[2]:
                return plan[0], plan[1], self.pass_at(self.alt) if self.profile == "kite" else None
            mem.pop("legacyReaction")
        if self.profile == "kite" and self.friends:
            lane = self.pass_at(self.main)
            seen = self.view["fog"][lane] == "2"
            busy = any(self.geo.dist(self.position(u), lane) <= 6 for u in self.rivals)
            if seen:
                if busy:
                    if not mem.get("busy"):
                        mem["switchUntil"] = now + 60
                    mem.pop("reopened", None)
                elif mem.get("busy"):
                    mem["reopened"] = now + 75
                mem["busy"] = busy
            if mem.get("switchUntil", 0) > now:
                return "Смена прохода", "разведка заметила соперника у первого прохода", self.pass_at(self.alt)
            if seen and not busy and mem.get("reopened", 0) > now:
                return "Открытый путь", "разведка видит свободную переправу", self.pass_at(self.main)
            if now == 0:
                return "Разведка проходов", "проверяю первый проход одним отрядом", self.pass_at(self.main)
        if self.profile == "bastion" and now == 0 and self.base and self.afford("fortify"):
            return "Укрепление", "есть железо, подготовлю базу к обороне", None
        return None

    def tactical_reaction(self, reaction):
        goal, reason, target = reaction
        label = "восстанавливаю хозяйство"
        changed = (goal, target) != (self.mem.get("goal"), self.mem.get("target"))
        if changed and target is not None and target not in self.blocks and self.friends:
            # One pathfinder on a change of crossing; separate from recruitment.
            unit = min(self.friends, key=lambda u: (u["kind"] != "scout", u["id"]))
            self.orders.insert(0, self.command("move" if self.truce or goal != "Открытый путь" else "advance", [unit], target))
            label = "проверить маршрут"
        self.mem.update(goal=goal, target=target)
        return self.orders, self.mem, goal, reason, label

    def modern_goal(self):
        if self.danger and not self.truce:
            target = min(map(self.position, self.danger), key=lambda p: self.geo.dist(p, self.home))
            reason = ("угроза штабу, часть резерва направляю на оборону" if self.profile == "reactor"
                      else "замечен отряд возле штаба")
            return "Оборона штаба", reason, target
        if self.profile == "granite" and self.post_lost:
            return "Базовые силы", "пост потерян, восстанавливаю обычные отряды вместо нового штурма", self.home
        if (self.profile == "amber" and "goldcraft" in self.techs and self.funds[3] < 14
                and not any(self.safe_deposit(u) for u in self.gold_sites)):
            return "Базовые силы", "нет безопасного золота, временно перехожу на дешёвые силы", self.home
        if self.naval is not None and not self.captain and not self.stock["port"]:
            scout_site = self.naval[0]
            if self.fog[scout_site] != "2":
                return "Береговая разведка", "проверю берег для транспортного порта", scout_site
        post = self.post
        if self.campaign and (decision := self.central_goal()):
            return decision
        gather = (self.profile == "granite" or self.profile in ("spark", "kite", "forge") and self.time < 400)
        if post and self.friends and gather and not self.truce:
            if not post["ours"] and (self.profile == "granite" or len(self.friends) >= 3):
                why = ("пост даёт доступ к дальним отрядам" if self.profile == "granite"
                       else "займу торговую площадь")
                return "К торговому посту", why, post["pos"]
        if self.profile == "reactor" and not self.mem.get("lateUsed"):
            ready_charge = any(b["kind"] == "silo" and b.get("charge") == "sun" for b in self.built)
            if ready_charge and not self.truce and self.friends:
                return "Поздняя разведка", "заряд готов, проверю допустимую игровую зону", self.foe
            return "Держу резерв", "не занимаю шахту обычным зарядом", self.home
        if self.truce:
            if self.profile == "spark" and self.friends:
                return "Сбор у переправы", "занимаю проход без боя до конца перемирия", self.pass_at(self.main)
            return "Изучение технологий", "собираю дерево и железо во время перемирия", None
        at_post = (post and post["ours"] and self.profile == "granite" and self.time < 900
                   and not self.post_lost and len(self.friends) <= 6)
        if at_post:
            return "К торговому посту", "удерживаю пост для найма стрелков", post["pos"]
        if len(self.friends) >= (3 if self.time >= 650 else max(3, self.weights.patience)):
            target = min(map(self.position, self.rivals), key=lambda p: self.geo.dist(p, self.home), default=self.foe)
            return "Наступление", f"готово отрядов: {len(self.friends)}", target
        return "Изучение технологий", "развиваю добычу и пополняю отряды", None

    def exchange_wood(self):
        # The long research route consumes more iron than an opening vein
        # can necessarily supply. Trade only collected wood at an active depot.
        # Keep a buffer for repairs and leave the reserve untouched at higher income.
        if (self.profile != "reactor" or self.time < 300 or self.funds[0] >= 175
                or self.funds[2] < 85 or self.team["income"][0] >= 39):
            return
        depot = next((b for b in self.built if b["kind"] == "depot"), None)
        if depot:
            cost, reward, amount = rules.BARTER["wood"]
            self.funds[2] -= cost
            self.funds[rules.RESOURCES.index(reward)] += amount
            self.investment(self.command("trade", [depot], product="wood"),
                            "сохраняю темп исследований: меняю лишнюю древесину на железо")

    def want_build(self, rank, kind, anchor=None, why=None):
        self.targets.append((rank, kind, self.home if anchor is None else anchor, why))

    def done_or_queued(self, kind):
        return kind in self.upgrades or any(order.get("product") == kind for order in self.orders)

    def pay_order(self, action, actor, product, why):
        if self.afford(product, True):
            self.investment(self.command(action, [actor], product=product), why)
            return True
        return False

    def research(self, actor, tech, why):
        if actor is None or actor["queue"] or any(actor["id"] in request["ids"] for request in self.orders):
            return False
        return self.pay_order("research", actor, tech, why)

    def plan_technology(self, plan):
        safe_time = self.time >= min(plan["crystals"], plan["gold"]) - 36
        if self.profile == "bastion" and self.time == 0:
            self.research(self.base, "fortify", "укрепляю штаб до наступления")
        if not self.stock["factory"]:
            self.want_build(140 if self.profile != "reactor" else 125, "factory")
        if not self.stock["yard"] and safe_time:
            self.want_build(132, "yard", why="строительный двор откроет самостоятельные исследования")
        yard = next((b for b in self.built if b["kind"] == "yard"), None)
        if yard:
            for unlock, delay, why in (
                ("gemcraft", plan["crystals"], "открываю добычу кристаллов" +
                 (" для стрелков на посту" if self.profile == "granite" else "")),
                ("goldcraft", plan["gold"], "открываю золотодобычу" +
                 (" для элитных отрядов" if self.profile == "amber" else
                  " для позднего игрового исследования" if self.profile == "reactor" else " и увеличение армии")),
            ):
                if self.time >= delay and not self.done_or_queued(unlock):
                    self.research(yard, unlock, why)
            if (self.places <= (4 if self.profile == "cedar" else 3) and "goldcraft" in self.techs
                    and (self.profile != "reactor" or self.danger or self.mem.get("lateUsed"))
                    and self.team["cap"] < rules.MAX_POP and self.stock["barracks"] == self.ready["barracks"]):
                self.want_build(143 if self.profile == "cedar" else 121, "barracks",
                                why="не хватает мест, расширяю личный лимит армии")
            if "gemcraft" in self.techs and self.profile != "reactor" and self.time > 245 and not self.stock["lab"]:
                self.want_build(75, "lab")
            if self.campaign:
                self.plan_settlement(yard)
        if self.danger and self.stock["tower"] < 2:
            self.want_build(157, "tower", why="вышка прикроет штаб и рабочих")
        elif self.profile in ("bastion", "cedar") and self.time >= 190 and not self.stock["tower"]:
            self.want_build(91, "tower", why="добавляю обзор у шахт")
        if self.time >= 380 and self.profile in ("spark", "cedar", "granite") and self.stock["factory"] < 2:
            self.want_build(65, "factory")
        if self.profile in ("reactor", "forge", "kite") and yard and "gemcraft" in self.techs:
            self.plan_academy()
        if self.profile == "reactor" and "nova" not in self.techs and self.economic_reason is None:
            self.economic_reason = "накапливаю материалы: позднее исследование ещё не завершено"

    def plan_academy(self):
        academy = next((u for u in self.built if u["kind"] == "academy"), None)
        if not self.stock["academy"]:
            self.want_build(127 if self.profile == "reactor" else 112, "academy")
        if not academy:
            return
        if academy["queue"]:
            self.economic_reason = "в академии идёт исследование: " + self.prices[academy["queue"][0]["product"]].label
        if not self.done_or_queued("drilling"):
            self.research(academy, "drilling", "нефть нужна для будущих вылетов и зарядов")
        if "drilling" in self.techs:
            wanted_wells = 1
            if self.stock["well"] < wanted_wells:
                self.want_build(123 if self.profile == "reactor" else 107, "well")
        if (self.campaign and self.profile in ("kite", "forge") and "drilling" in self.techs
                and "goldcraft" in self.techs and self.time >= rules.SUPPORT["unlock"]):
            if not self.stock["station"]:
                self.want_build(122, "station", why="для контроля центра нужен свежий обзор")
            if not self.done_or_queued("coordination"):
                self.research(academy, "coordination", "открою поддержку на клетках под обзором дрона")
            if "coordination" in self.techs and not self.stock["platform"]:
                self.want_build(132, "platform", why="сопровожу отряды в центре артиллерией")
        if self.profile == "kite":
            if self.time >= 160 and not self.stock["station"]:
                self.want_build(110, "station", why="отправлю дрон проверить маршрут")
            if self.time >= 230 and not self.stock["airfield"]:
                self.want_build(95, "airfield", why="перенесу небольшой отряд через препятствие")
            return
        specs = (
            ("standard", None, 100),
            ("disrupt", "standard", 0 if self.profile == "reactor" else 420),
            ("nova", "disrupt", 0 if self.profile == "reactor" else 840),
            ("reach1", "standard", 250),
            ("reach2", "reach1", 490),
        )
        for tech, need, delay in specs:
            if tech == "nova" and "goldcraft" not in self.techs:
                continue
            if self.time < delay or (need and need not in self.techs) or self.done_or_queued(tech):
                continue
            self.research(academy, tech, "вкладываюсь в «" + self.prices[tech].label + "»")
            if self.profile == "reactor" and tech in ("standard", "disrupt", "nova"):
                break
        if "standard" in self.techs and not self.stock["silo"]:
            forward = self.pass_at(self.main)
            sites = (p for p in self.geo.around(self.home, 13) if self.view["fog"][p] == "2"
                     and p not in self.blocks and self.geo.dist(p, forward) <= self.geo.dist(self.home, forward) - 6)
            anchor = min(sites, key=lambda p: (self.geo.dist(p, forward), p), default=self.home)
            # The forward edge of own public vision is enough; never place
            # from an opponent's obscured location.
            if self.profile != "reactor" or "nova" in self.techs:
                self.want_build(126 if self.profile == "reactor" else 115, "silo", anchor)


    def safe_deposit(self, obj):
        pos = self.position(obj)
        return self.fog[pos] == "2" and all(self.geo.dist(pos, p) > 6 for p in self.visible_threats)

    def plan_workers(self, plan):
        jobs = {u["id"] for u in self.economy if u["order"] in ("Строительство", "Ремонт")}
        quarry = [u for u in self.view["entities"] if u["kind"] in rules.RESOURCES and u["hp"] > 0
                  and (u["kind"] not in rules.MINING or rules.MINING[u["kind"]] in self.techs) and self.safe_deposit(u)]
        if self.profile not in ("reactor", "kite", "forge"):
            quarry = [u for u in quarry if u["kind"] != "oil"]
        depot = [u for u in self.built if u["kind"] in ("hq", "depot")]
        candidates = [u for u in self.economy if u["id"] not in jobs and not u.get("cargo")]
        if not candidates:
            return
        # Solo workers travel from the face to storage, so select a depot gain
        # based on several currently visible veins, not one isolated tree.
        opening_depot = self.profile == "forge" and self.time == 0 and self.funds[0]
        depot_delay = 0 if self.profile == "forge" and self.funds[0] else 42 if self.profile == "cedar" else 140
        if self.time >= depot_delay and self.stock["depot"] < (2 if self.profile == "cedar" else 1):
            gain = 5 if opening_depot else 10
            depot_sites = [self.position(b) for b in depot]
            remote = {self.position(u) for u in quarry
                      if min(self.geo.dist(self.position(u), p) for p in depot_sites) >= gain}
            if remote:
                nearby = lambda p: sum(q in remote for q in self.geo.around(p, 5))
                richest = max(sorted(remote), key=nearby)
                if nearby(richest) >= 2:
                    rank = 155 if opening_depot else 108 if self.profile in ("cedar", "forge") else 80
                    self.want_build(rank, "depot", richest, "сокращаю рабочим путь доставки")
        repairing = {self.geo.cell(*u["destination"]) for u in self.economy
                     if u["order"] == "Ремонт" and u.get("destination")}
        injured = sorted((u for u in self.built if u["hp"] < u["maxHp"] * .88 and self.position(u) not in repairing),
                         key=lambda u: (u["kind"] != "hq", u["hp"]/u["maxHp"]))
        if injured and self.funds[2] >= 5 and not self.danger:
            target = injured[0]
            worker = min(candidates, key=lambda u: self.geo.dist(self.position(u), self.position(target)))
            if self.geo.route(self.position(worker), self.position(target), self.blocks, adjacent=True, budget=2400) is not None:
                self.investment(self.command("interact", [worker], target=target["id"]), "древесина есть, восстанавливаю повреждённое здание")
                candidates.remove(worker)
        if not jobs and candidates:
            unfinished = next((u for u in self.structures if u["progress"] < 1 and not u.get("offline")), None)
            if unfinished:
                site = self.position(unfinished)
                worker = min(candidates, key=lambda u: self.geo.dist(self.position(u), site))
                if self.geo.route(self.position(worker), site, self.blocks, adjacent=True, budget=2400) is not None:
                    self.orders.append(self.command("interact", [worker], target=unfinished["id"]))
                    candidates.remove(worker)
            else:
                for _, kind, anchor, why in sorted(self.targets, key=lambda target: target[0], reverse=True):
                    if not self.afford(kind):
                        if (self.profile == "reactor" and kind in ("yard", "academy", "well", "silo")
                                or kind == "factory" and not self.stock["factory"]):
                            break
                        continue
                    worker = min(candidates, key=lambda u: self.geo.dist(self.position(u), anchor))
                    if self.build(worker, kind, anchor):
                        if why:
                            self.mem.setdefault("intent", {})["build:" + kind] = why
                        candidates.remove(worker)
                        break
        # One shared worker scheduler serves all people. Low income reassigns at
        # most one idle/gathering worker, avoiding repeated path resets.
        visible_by_cell = {self.position(u): u for u in quarry}
        assigned = Counter(self.geo.cell(*u["destination"]) for u in self.economy
                           if u["order"] in ("Добыча", "Доставка") and u.get("destination"))
        quota = dict(ore=4, wood=plan["wood"], crystal=2 if self.profile != "reactor" else 3,
                     gold=2 if self.profile in ("reactor", "amber", "cedar") else 1,
                     oil=1 if self.profile in ("reactor", "forge", "kite") else 0)
        if self.time < 65:
            quota.update(ore=2, wood=2)
        if self.funds[2] >= 115 and self.profile != "cedar":
            quota["wood"] = 1
        if self.funds[0] > 170:
            quota["ore"] = 2
        if self.funds[4] > 54:
            quota["oil"] = 0
        if self.campaign and (self.team["unpaid"] or self.profile in ("kite", "forge", "granite")):
            quota["gold"] = 2 if not self.team["unpaid"] else 4
        if self.funds[3] > 90:
            quota["gold"] = 1
        totals = Counter()
        for p, count in assigned.items():
            if p in visible_by_cell:
                totals[visible_by_cell[p]["kind"]] += count
        by_kind = {k: [] for k in rules.RESOURCES}
        for obj in quarry:
            by_kind[obj["kind"]].append(obj)
        priorities = ("ore", "wood", "gold", "crystal", "oil") if self.profile == "amber" else ("ore", "wood", "crystal", "gold", "oil")
        for worker in sorted(candidates, key=lambda u: u["order"] != "Свободен"):
            before = self.geo.cell(*worker["destination"]) if worker.get("destination") else None
            previous = visible_by_cell.get(before)
            if worker["order"] == "Свободен":
                pass
            elif worker["order"] != "Добыча":
                continue
            elif previous and (totals[previous["kind"]] <= quota[previous["kind"]]
                               or self.time < self.mem.get("reallocateAfter", 0)):
                continue
            want = sorted(priorities, key=lambda k: (not by_kind[k], totals[k] >= quota[k], totals[k] - quota[k]))
            for k in want:
                if worker["order"] == "Добыча" and totals[k] >= quota[k]:
                    continue
                if previous and previous["kind"] == k:
                    continue
                pos = self.position(worker)
                mines = sorted(by_kind[k], key=lambda node: (
                    10*assigned[self.position(node)] + self.geo.dist(pos, self.position(node)) +
                    min(self.geo.dist(self.position(node), self.position(b)) for b in depot), node["id"]))
                for node in mines[:12]:
                    target = self.position(node)
                    if assigned[target] >= 2:
                        continue
                    if self.geo.route(pos, target, self.blocks, adjacent=True, budget=3200) is None:
                        continue
                    self.orders.append(self.command("interact", [worker], target=node["id"]))
                    assigned[target] += 1
                    totals[k] += 1
                    if worker["order"] != "Свободен":
                        self.mem["reallocateAfter"] = self.time + 9
                    if previous:
                        totals[previous["kind"]] -= 1
                        assigned[before] -= 1
                    break
                else:
                    continue
                break
            else:
                if worker["order"] == "Свободен" and self.team["income"][:3] == [0, 0, 0]:
                    lane = self.pass_at(self.main)
                    if lane not in self.blocks and self.geo.dist(self.position(worker), lane) > 12:
                        self.orders.append(self.command("move", [worker], lane))
                        break

    def plan_recruits(self, plan):
        workers = min(13, self.workers + (3 if self.profile in ("reactor", "cedar") else 1))
        if self.base and not self.base["queue"] and not any(self.base["id"] in order["ids"] for order in self.orders):
            replacement = (self.profile != "reactor" or self.danger or self.time < 290
                           or len(self.economy) < 6 or self.funds[0] >= 200
                           or self.mem.get("lateUsed"))
            if len(self.economy) < workers and replacement:
                self.pay_order("train", self.base, "worker", "восполняю рабочих и поддерживаю добычу")
            elif not self.done_or_queued("fortify") and self.profile in ("bastion", "reactor") and self.danger:
                self.research(self.base, "fortify", "укрепляю штаб под угрозой")
            elif (self.profile in ("cedar", "forge") and self.time > 150 and self.funds[2] > 65
                  and not self.done_or_queued("carpentry")):
                self.research(self.base, "carpentry", "ускоряю стройку и расширение базы")
        post = self.post
        can_hire = (post and post.get("room") and post.get("visible") and not post.get("contested")
                    and post.get("hireReady", 0) <= self.tick)
        limit = 3 if self.profile == "granite" else (0 if self.profile == "reactor" else 1)
        if (can_hire and self.sustainable("shooter") and "gemcraft" in self.techs and self.time >= rules.HIRE_SECONDS
                and self.places >= self.prices["shooter"].pop and sum(u["kind"] == "shooter" for u in self.friends) < limit):
            if self.pay_order("hire", self.base, "shooter", "удерживаю пост, нанимаю стрелка за свой запас"):
                self.places -= self.prices["shooter"].pop
                if self.campaign:
                    self.funds[3] -= 2 * rules.UPKEEP["shooter"]
        target_army = plan["army"] + 4 * bool(self.danger) + max(0, self.team["cap"] - 14)
        already = len(self.friends) + sum(task["product"] in rules.UNITS[1:] for u in self.built for task in u["queue"])
        for building in self.built:
            if building["queue"]:
                continue
            kind = building["kind"]
            if kind == "factory" and already < target_army:
                if self.profile == "reactor" and not self.danger and already >= 3 and not self.mem.get("lateUsed"):
                    continue
                options = ["guard", "runner", "scout"]
                if self.profile != "cedar" and "goldcraft" in self.techs:
                    options += ["heavy", "medic"]
                product = self.modern_recruit(options)
                if product and self.afford(product, True):
                    self.orders.append(self.command("train", [building], product=product))
                    self.places -= self.prices[product].pop
                    if self.campaign:
                        self.funds[3] -= 2 * rules.UPKEEP.get(product, 0)
                    already += 1
            elif kind == "lab" and self.profile != "reactor" and self.funds[0] >= 90:
                choice = next((p for p in ("tools", "armor", "power") if not self.done_or_queued(p)), None)
                if choice and not (self.prices[choice].gold and "goldcraft" not in self.techs):
                    self.research(building, choice, "улучшаю эффективность готовых отрядов")

    def modern_recruit(self, options):
        existing = Counter(u["kind"] for u in self.friends)
        existing.update(t["product"] for u in self.built for t in u["queue"])
        weights = {"guard": 50 + self.weights.defence//5, "runner": 36 + self.weights.initiative//5,
                   "scout": 45 + 32*(self.profile == "kite"), "heavy": 70 + 45*(self.profile == "amber"),
                   "medic": 51 if len(self.friends) >= 4 else 20}
        if self.adaptive:
            weights["scout"] = 48 + 7*(self.profile == "kite")
            weights["heavy"] = 65 + 7*(self.profile == "amber")
        weights["medic"] -= existing["medic"] * 38
        weights["scout"] -= existing["scout"] * 33
        scores = {k: weights[k] - existing[k] * 6 for k in options
                  if self.prices[k].pop <= self.places and self.afford(k) and self.sustainable(k)}
        return max(scores, key=scores.get, default=None)

    def plan_abilities(self):
        active = {u["kind"]: u for u in self.built if not u["queue"]}
        if self.campaign:
            self.plan_signal(active)
        if self.profile == "kite":
            self.expeditions(active)
            return
        silo = active.get("silo")
        if silo is None:
            if self.stock["silo"] and self.profile == "reactor" and not self.ready["silo"]:
                self.economic_reason = "шахта ещё строится, сохраняю запас"
            return
        if charge := silo.get("charge"):
            if not self.truce:
                radius2 = self.team["radius"] ** 2
                targets = [u for u in self.enemy if (u["kind"] in rules.BUILDINGS or u in self.rivals)
                           and self.geo.square_distance(self.position(silo), self.position(u)) <= radius2]
                if targets:
                    target = min(targets, key=lambda u: (u["kind"] != "hq", u["kind"] not in rules.BUILDINGS, u["id"]))
                    self.investment(self.command("activate", [silo], self.position(target)), "есть видимая цель в игровой зоне")
                    if charge == "sun":
                        self.mem["lateUsed"] = True
                else:
                    self.economic_reason = "шахта занята: нет видимой цели в допустимой зоне"
        elif self.profile == "reactor":
            if "nova" not in self.techs:
                return
            if self.campaign and self.team["sunReserved"]:
                return
            if self.campaign and self.places < self.prices["sun"].pop:
                self.economic_reason = "не хватает свободных мест для заряда"
            elif self.funds[4] < self.prices["sun"].oil:
                self.economic_reason = "коплю нефть для позднего заряда"
            elif not self.pay_order("prepare", silo, "sun", "исследование завершено, нефтяной резерв накоплен"):
                self.economic_reason = "коплю оставшиеся материалы для позднего заряда"
        elif self.profile == "forge" and "standard" in self.techs:
            for kind in ("basic", "pulse", "sun"):
                if self.campaign and kind == "sun" and (self.team["sunReserved"] or self.places < self.prices[kind].pop):
                    continue
                if rules.CHARGES[kind] in self.techs and self.pay_order(
                    "prepare", silo, kind, "использую доступный заряд вместо долгого накопления"
                ):
                    break

    def plan_navies(self):
        sea = self.view.get("sea")
        if (not sea or not self.friends or self.time < 75
                or self.adaptive and self.time < self.mem.get("nextHarborCheck", 0)):
            return
        if self.team.get("ship"):
            return
        if self.captain:
            origin = self.position(self.captain)
            if self.captain["queue"]:
                return
        else:
            origin = self.mem.get("coast")
            if origin is None or self.time >= self.mem.get("coastAfter", 0):
                # Search only a local shoreline on the public terrain layer.
                nearest = sorted((p for p in self.geo.around(self.home, 36) if p not in self.blocks
                                  and any(q in sea for q in self.geo.adj[p])),
                                 key=lambda p: (self.geo.dist(p, self.home), p))[:26]
                reached = [(len(path), p) for p in nearest
                           if (path := self.geo.route(self.home, p, self.blocks, budget=1800)) is not None]
                if not reached:
                    if self.adaptive:
                        self.mem["nextHarborCheck"] = self.time + 60
                    return
                origin = min(reached)[1]
                self.mem.update(coast=origin, coastAfter=self.time + 50)
        # Re-evaluate the expensive comparison only when the tactical target
        # changes or after a short cooldown; old snapshots store plain lists.
        target = self.foe
        key = [origin, target]
        cached = self.mem.get("shippingPlan")
        if not cached or cached[0] != key or self.time >= cached[1]:
            dest = self.sea_shortcut(origin, target, sea)
            check_after = 85 if self.adaptive and dest is None else 30
            cached = [key, self.time + check_after, dest]
            self.mem["shippingPlan"] = cached
        else:
            dest = cached[2]
        if dest is None:
            return
        self.naval = (origin, dest)
        if not self.captain:
            if not self.stock["port"] and self.fog[origin] == "2" and self.time >= 130:
                self.want_build(113, "port", origin, "морской путь короче пешего обхода")
            return
        if not self.captain.get("shipReady"):
            self.pay_order("train", self.captain, "ship", "готовлю морской транспорт для дальнего маршрута")
            return
        if self.truce or self.danger:
            return
        # Stage a group once and wait rather than canceling its path every five seconds.
        seats = rules.SHIPPING["seats"]
        local = [u for u in self.friends if self.geo.dist(self.position(u), origin) <=
                 self.geo.dist(self.home, origin) + 18 or self.geo.dist(self.position(u), self.home) <= 15]
        nearby = sorted(local, key=lambda u: self.geo.dist(self.position(u), origin))[:seats]
        reserved = {uid for order in self.orders for uid in order["ids"]}
        aboard = []
        for u in nearby:
            pos = self.position(u)
            if self.geo.dist(pos, origin) > rules.SHIPPING["pickup"]:
                continue
            path = self.geo.route(pos, origin, self.blocks, adjacent=True, budget=240)
            if path is not None and len(path) < rules.SHIPPING["pickup"]:
                aboard.append(u)
        land = dest not in self.occupied and dest not in self.blocks
        enough = len(aboard) >= 2 and beach_room(self.geo, dest, sea, self.blocks, self.occupied, len(aboard))
        if land and enough:
            self.investment(self.command("sail", [self.captain, *aboard], dest),
                            "везу отряд кораблём: обход по суше заметно длиннее")
        elif land:
            scouts = nearby[:max(2, min(len(nearby), 4))]
            self.naval_stage = {u["id"] for u in scouts}
            gathering = [u for u in scouts if u["id"] not in reserved
                         and self.geo.dist(self.position(u), origin) > rules.SHIPPING["pickup"]
                         and (u["order"] != "Движение" or not u.get("destination")
                              or self.geo.dist(self.geo.cell(*u["destination"]), origin) > 5)]
            if gathering:
                slots = [p for p in self.geo.around(origin, 4) if p not in self.blocks and p not in self.occupied]
                if slots:
                    self.orders.append(self.command("move", gathering, slots[0]))

    def sea_shortcut(self, origin, target, sea):
        """Compare two complete routes, not just sea vs land point distance."""
        ground = self.geo.route(origin, target, self.blocks, adjacent=target in self.blocks, budget=12000)
        if ground is None:
            return None
        walking = len(ground)
        if walking < 42:
            return None
        navigation = water_distances(self.geo, sea if isinstance(sea, frozenset) else frozenset(sea), origin)
        if not navigation:
            return None
        # Coastline is public terrain. The route compares it with only known
        # obstacles. A change hidden in fog is discovered on arrival.
        shores = []
        for p in self.geo.around(target, 42):
            if p in self.blocks or p in self.occupied or self.geo.dist(origin, p) < 20:
                continue
            length = min((navigation[q] for q in self.geo.adj[p] if q in navigation), default=None)
            if length is not None:
                water_cost = length / rules.SHIPPING["speed"] / self.prices["guard"].stride
                lower = self.geo.dist(p, target) + water_cost
                if lower + 6 <= walking - 15:
                    shores.append((lower, p, water_cost))
        best, choice = walking - 15, None
        for lower, p, water_cost in sorted(shores)[:14]:
            if lower + 6 >= best:
                break
            onward = self.geo.route(p, target, self.blocks, adjacent=target in self.blocks, budget=4200)
            if onward is not None and (cost := len(onward) + water_cost + 6) < best:
                if beach_room(self.geo, p, sea, self.blocks, self.occupied, 3):
                    best, choice = cost, p
        return choice
