"""Public v7 landmarks, district utility and the post-40:00 economic transition.

There is no Game reference here. The islands, like the sea, are static map
geometry; the council never gets a list of the objects on an unexplored island.
Only small, serializable decisions (not searches or references) enter memory.
"""

from . import balance as rules
from .modern_brain import beach_room, water_distances


LATE_SECONDS = 40 * 60


def staffed(site):
    return (site and site.get("ours") and site.get("visible") and site.get("staffed")
            and not site.get("contested"))


class RegionalPolicy:
    def late_council(self):
        """A project competes for the wallet, not an instruction to spend at 40:00."""
        self.late_message = None
        self.late = self.time >= LATE_SECONDS
        if not self.late:
            return
        if self.danger or len(self.economy) <= 2 or self.team["unpaid"]:
            self.late = False
            state, message = "recover", "откладываю позднюю ветку: сначала защита штаба, рабочие и выплаты"
        elif "nova" not in self.techs:
            state, message = "research", "с 40:00 резервирую сырьё на исследования поздней ветки"
        elif self.team["sunReserved"]:
            state, message = "funded", "поздний заказ уже занимает места, не оплачиваю его дважды"
        elif self.places < self.prices["sun"].pop:
            state, message = "capacity", "для позднего заказа не хватает места, расширяю лимит армии"
        else:
            state, message = "save", "резервирую места и средства по текущей цене позднего заказа"
        if self.mem.get("lateStage") != state:
            resumed = self.mem.get("lateStage") == "recover"
            if resumed:
                message = "восстановление завершено, " + message
            self.mem["lateStage"] = state
            # Repeated sightings near the edge of vision should not flood the
            # log. Resume spending immediately; rate-limit only the explanation.
            key = "resume" if resumed else state
            notices = self.mem.get("lateNotices", {})
            if self.time >= notices.get(key, 0):
                self.mem["lateNotices"] = {**notices, key: self.time + 60}
                self.late_message = message

    def regional_district(self):
        """Rank usable new catchments, not just another HQ on a free tile."""
        if len(self.economy) < 3 or self.team["unpaid"]:
            return
        # The project can save towards a useful site before it can buy it.
        # Large deficits and distant sites lower its value; a visible danger
        # near the construction site is a veto, not simply a lower score.
        price = self.cost("hq")
        if "charter" not in self.techs:
            price = [a + b for a, b in zip(price, self.cost("charter"))]
        short = sum(max(0, c - f) for c, f in zip(price, self.funds))
        expense = sum(price) // 12 + short // 9
        locations = []

        def offer(p, value, reason):
            if (self.fog[p] != "2" or p in self.islands or self.in_district(p)
                    or any(self.geo.dist(p, t) <= 11 for t in self.visible_threats)):
                return
            distance = min(self.geo.dist(p, h) for h in self.bases)
            score = value - expense - distance // 3
            if score > 0:
                locations.append((score, p, reason))

        if self.naval and not self.stock["port"]:
            offer(self.naval[0], 135, "берег вне зоны стройки: новый штаб откроет место для порта")
        for site in [*self.posts, self.laboratory]:
            if staffed(site) and all(self.geo.dist(site["pos"], h) >= 13 for h in self.bases):
                near = "у захваченной лаборатории" if site is self.laboratory else "у захваченного торгового поста"
                offer(site["pos"], 85, "нужна зона строительства " + near)

        stores = [self.position(b) for b in self.built if b["kind"] in ("hq", "depot")]
        cramped = self.time < self.mem.get("crampedUntil", 0)
        # Bucket visible remaining stock, rather than compare every pair of
        # trees in a forest. One representative per patch is enough.
        patches = {}
        for node in self.sources:
            p = self.position(node)
            if p in self.islands:
                continue
            distance = min(self.geo.dist(p, h) for h in stores)
            if distance < (8 if cramped else 13):
                continue
            x, y = self.geo.point(p)
            key = x // 8, y // 8
            sites = patches.setdefault(key, [p, distance, 0])
            sites[2] += node["hp"]
        for p, distance, amount in patches.values():
            if cramped:
                offer(p, 95, "в старом районе тесно, расширяю стройку рядом с добычей")
            elif amount >= 28:
                offer(p, min(80, 2 * distance + amount // 5),
                      f"до склада не менее {distance} клеток: переношу приём сырья к залежам")
        if locations:
            _, site, why = max(locations)
            return site, why

    def annex_fits(self, p, anchor):
        if (p in self.islands or any(self.geo.dist(p, t) <= 8 for t in self.visible_threats)
                or any(self.geo.dist(p, h) < 6 for h in self.bases)):
            return False
        return not (self.naval and self.naval[0] == anchor) or (
            self.geo.square_distance(p, anchor) <= self.team["buildRadius"]**2)

    def manage_landmarks(self):
        """Split off a small local delegation; the main objective remains independent."""
        if self.truce or self.danger or self.time < self.mem.get("regroupUntil", 0):
            return
        free = [u for u in self.friends if u["id"] not in self.naval_stage and not self.reserved(u)]
        if len(free) < 4:
            return
        lab = self.laboratory
        options = [s for s in [lab, *self.posts[1:]]
                   if s and s["pos"] not in self.islands and not s.get("contested")
                   and all(self.geo.dist(t, s["pos"]) > 7 for t in self.visible_threats)]
        if not options:
            return
        def value(site):
            p = site["pos"]
            return (min(self.geo.dist(p, b) for b in self.bases)
                    - 21 * (lab is site and "gemcraft" in self.techs)
                    - 24 * (p == self.mem.get("delegation")))
        site = min(options, key=value)
        p = site["pos"]
        self.mem["delegation"] = p
        crew = sorted(free, key=lambda u: self.geo.dist(self.position(u), p))[:1 if staffed(site) else 2]
        reason = ("направляю часть отряда к лаборатории ради особого найма" if site is lab
                  else "проверяю второй пост для найма и обмена")
        self.send_group(crew, p, reason)

    def send_group(self, group, p, why):
        """Do not interrupt a walking group, or re-order a group already there."""
        self.naval_stage.update(u["id"] for u in group)
        moving = [
            u for u in group
            if self.geo.square_distance(self.position(u), p) > rules.POST_RADIUS**2
            and (u["order"] != "Движение" or not u.get("destination")
                 or self.geo.dist(self.geo.cell(*u["destination"]), p) > 3)
            and str(u["id"]) not in self.mem["resting"] and not self.reserved(u)
        ]
        if moving and self.tick >= self.mem.get("detourUntil", 0):
            # Several groups can move on one tick. An action-level intent
            # would incorrectly label unrelated movements as the same trip.
            self.orders.append(self.command("move", moving, p))
            self.economic_reason = why

    def island_traders(self, posts):
        """A market on a separate land mass cannot be reached by a shorter walk."""
        island = [u for u in self.friends if self.position(u) in self.islands]
        if island:
            # Keep passengers ashore. An ordinary mainland order is impossible.
            self.naval_stage.update(u["id"] for u in island)
            dest = self.mem.get("islandMarket")
            if dest is not None:
                self.send_group(island, dest, "высадка состоялась, занимаю островной торговый пост")
            return
        if (self.danger or self.team.get("ship") or self.time < 75 or self.deferred("sail", "ship")
                or self.time < max(self.mem.get(k, 0) for k in ("regroupUntil", "nextHarborCheck"))
                or len(self.economy) < 3 or len(self.friends) < 2):
            return
        available = [post["pos"] for post in posts if not post["ours"]]
        if not available:
            return
        goal = min(available, key=lambda p: self.geo.dist(self.home, p))
        self.mem["islandMarket"] = goal
        if self.captain:
            shore = self.position(self.captain)
        else:
            shore = self.mem.get("coast")
            if shore is None or shore in self.blocks and not self.stock["port"]:
                shore = self.find_harbor(goal)
                if shore is None:
                    self.mem["nextHarborCheck"] = self.time + 80
                    return
                self.mem["coast"] = shore
        self.naval = shore, goal
        crew = sorted(self.friends, key=lambda u: self.geo.dist(self.position(u), shore))[:2]
        if not self.captain:
            if not self.stock["port"]:
                if self.fog[shore] != "2":
                    self.send_group(crew[:1], shore, "на острове есть пост: проверяю место для порта")
                else:
                    self.naval_stage.add(crew[0]["id"])
                    if self.in_district(shore):
                        self.want_build(140, "port", shore, "до островного поста нет сухопутного пути, строю порт")
            return
        if self.captain["queue"]:
            self.naval_stage.update(u["id"] for u in crew)
        elif not self.captain.get("shipReady"):
            self.pay_order("train", self.captain, "ship", "корабль откроет торговлю на отдельном острове")
        elif not self.truce:
            for u in crew:
                walk = self.geo.route(self.position(u), shore, self.blocks, adjacent=True, budget=240)
                if walk is None or len(walk) >= rules.SHIPPING["pickup"]:
                    self.send_group(crew, shore, "собираю пассажиров для рейса к островному посту")
                    return
            beach = self.island_beach(shore, goal)
            if beach is not None:
                self.investment(self.command("sail", [self.captain, *crew], beach),
                                "везу отряд к островному торговому посту: по суше пути нет")
            self.mem["nextHarborCheck"] = self.time + 65

    def find_harbor(self, goal):
        """One bounded mainland flood instead of many long speculative A* trips."""
        sea = self.view["sea"]
        queue = [(self.home, 0)]
        seen, docks = {self.home}, []
        for p, steps in queue:
            if len(seen) > 7000 or (docks and steps > docks[0][1] + 8):
                break
            if (p != self.home and p not in self.view["bridges"] and any(q in sea for q in self.geo.adj[p])
                    and all(self.geo.square_distance(p, c) > rules.POST_RADIUS**2 for c in self.landmarks)
                    and all(self.geo.dist(p, self.position(u)) > 1 for u in self.structures)
                    and self.geo.preserves_access(p, self.blocks)):
                docks.append((p, steps))
            for q in self.geo.adj[p]:
                if q not in seen and q not in self.blocks:
                    seen.add(q)
                    queue.append((q, steps + 1))
        if docks:
            choice = min(docks, key=lambda pair: pair[1] * 4 + self.geo.dist(pair[0], goal)
                         - 32 * self.in_district(pair[0]))
            return choice[0]

    def island_beach(self, shore, goal):
        sea = self.view["sea"]
        water = water_distances(self.geo, frozenset(sea), shore)
        queue, seen = [goal], {goal}
        for p in queue:
            if any(q in water for q in self.geo.adj[p]) and beach_room(
                    self.geo, p, sea, self.blocks, self.occupied, 2):
                return p
            for q in self.geo.adj[p]:
                if q in self.islands and q not in self.blocks and q not in seen:
                    queue.append(q)
                    seen.add(q)

    def lab_contract(self):
        lab = self.laboratory
        if (self.danger or self.truce or self.team.get("labJob") or not lab or self.reserved(self.base)
                or not {"gemcraft", "goldcraft"} <= self.techs):
            return
        if ("nova" in self.techs and not self.done_or_queued("synthesis") and not self.deferred("synthesis")):
            if staffed(lab):
                if self.afford("archive", True):
                    self.investment(self.command("research", [self.base], lab["pos"], product="synthesis"),
                                    "удерживаю лабораторию, использую её архив вместо дорогого исследования")
                    return
            elif self.profile == "reactor" and self.producer("academy") and self.afford("synthesis"):
                self.research(self.producer("academy"), "synthesis",
                              "лаборатория недоступна, накопил кристаллы на собственное исследование")
                return
        if not staffed(lab) or not lab.get("room") or any(u["kind"] in rules.LAB_UNITS for u in self.friends):
            return
        scarce = "crystal" if self.funds[1] < self.funds[0] else "ore"
        for kind in sorted(rules.LAB_UNITS, key=lambda k: getattr(self.prices[k], scarce)):
            if (self.places >= self.prices[kind].pop and self.sustainable(kind)
                    and not self.deferred(kind) and self.afford(kind, True)):
                self.places -= self.prices[kind].pop
                self.funds[3] -= 2 * rules.UPKEEP[kind]
                self.investment(self.command("hire", [self.base], lab["pos"], product=kind),
                                "в лаборатории есть место, хватит золота на содержание")
                return

    def trade_surplus(self):
        """Use an occupied island even when a recruit there would be stranded."""
        if self.truce or self.reserved(self.base) or self.funds[2] < 42:
            return
        site = next((p for p in self.posts if staffed(p) and p["ready"] <= self.tick), None)
        if not site:
            return
        targets = self.mem.get("budget", [72, 30, 42, 24, 0])
        offers = [k for k in rules.MODERN_OFFERS if not self.deferred(k)
                  and (k not in rules.MINING or rules.MINING[k] in self.techs)]
        kind = max(offers, key=lambda k: targets[rules.RESOURCES.index(k)] - self.team[k], default=None)
        if kind is not None and self.team[kind] < targets[rules.RESOURCES.index(kind)]:
            cost, amount = rules.MODERN_OFFERS[kind]
            self.funds[2] -= cost
            self.funds[rules.RESOURCES.index(kind)] += amount
            self.investment(self.command("exchange", [self.base], site["pos"], product=kind),
                            "на удерживаемом посту меняю лишнее дерево на дефицитное сырьё")
