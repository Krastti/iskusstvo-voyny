"""Council decisions based on the same board projection as the player."""

from . import balance as rules

# Start of exploration, minimum presence and favoured central income.
INTEREST = {
    "spark":   (80, 2, "ore"),
    "bastion": (315, 5, "crystal"),
    "kite":    (50, 2, "oil"),
    "forge":   (225, 4, "ore"),
    "reactor": (540, 2, "oil"),
    "cedar":   (200, 4, "wood"),
    "granite": (305, 3, "crystal"),
    "amber":   (160, 3, "gold"),
}


class CampaignPolicy:
    def explore_sector(self):
        """Unseen HQs are not objectives. Explore open sectors of public terrain."""
        if self.geo.size == 80:
            aim = self.geo.count - 1 - self.home
        else:
            x, y = self.geo.point(self.home)
            # Explore a neighbouring quadrant, alternating clockwise and back.
            aim = self.geo.cell(self.geo.size - 1 - y, x)
            if (self.time // 180 + self.side) % 2:
                aim = self.geo.count - 1 - aim
        for p in self.geo.around(aim, 24):
            if self.view["fog"][p] == "0" and p not in self.islands and p not in self.blocks and self.geo.dist(p, aim) < 6:
                return p
        return min((p for p in range(0, self.geo.count, 23)
                    if self.view["fog"][p] == "0" and p not in self.islands and p not in self.blocks),
                   key=lambda p: self.geo.dist(p, aim), default=self.view["post"]["pos"] if self.view["post"] else self.home)

    def restore_workers(self):
        """Worker income must not be spent on a more urgent-looking upgrade."""
        if self.economy or not self.base:
            return False
        for trip in (self.team.get("flight"), self.team.get("ship")):
            if trip and any(u["kind"] == "worker" for u in trip["passengers"]):
                return False
        free = next((b for b in self.built if b["kind"] == "hq" and not b["queue"]), None)
        reason = "все рабочие потеряны, коплю доход штаба на первого рабочего"
        if self.done_or_queued("worker"):
            reason = "жду рабочего, остальные расходы отложены"
        elif free and self.afford("worker"):
            reason = "из дохода штаба нанимаю первого рабочего и возвращаю добычу"
            self.pay_order("train", free, "worker", reason)
        self.mem.update(goal="Восстановление", target=self.home)
        return self.orders, self.mem, "Восстановление", reason, "резерв на рабочего"

    def hold_budget(self):
        pending = sum(rules.UPKEEP.get(task["product"], 0) for b in self.structures for task in b["queue"])
        self.funds[3] = max(0, self.funds[3] - 2 * (self.team["upkeep"] + pending))
        # Reserve a slot group for an upcoming order, not an already paid one.
        if (not self.adaptive and self.profile == "reactor" and not self.team["sunReserved"]
                and ("nova" in self.upgrades or not self.mem.get("lateUsed"))):
            self.held_slots = rules.SUN_SLOTS
            self.places -= self.held_slots

    def sustainable(self, kind):
        if not self.campaign or kind not in rules.UPKEEP:
            return True
        return not self.team["unpaid"] and self.funds[3] >= self.prices[kind].gold + 2 * rules.UPKEEP[kind]

    def central_goal(self):
        """Survey the public post; commit only to deposits actually discovered."""
        delay, minimum, preferred = INTEREST[self.profile]
        if (not self.post or not self.friends or self.time < delay
                or self.profile == "reactor" and not self.mem.get("lateUsed")):
            return
        center = self.post["pos"]
        if self.time < self.mem.get("regroupUntil", 0):
            return "Отход из центра", "собираю новый отряд, не отправляю подкрепления по одному", self.home
        nearby = [u for u in self.rivals if self.geo.dist(self.position(u), center) <= 17]
        defenders = [u for u in self.friends if self.geo.dist(self.position(u), center) <= 17]
        if nearby:
            self.mem["contestedUntil"] = self.time + 80
        if defenders and len(nearby) > max(len(defenders) + 1, len(self.friends)):
            self.mem["regroupUntil"] = self.time + 40 + minimum * 5
            return "Отход из центра", "у залежей виден перевес соперника, сохраню отряд", self.home
        if not self.seams:
            if self.fog[center] != "2" and not self.view["heart"]:
                return "Разведка центра", "проверю богатые жилы рядом с торговым постом", center
            return
        if self.truce or len(self.friends) < minimum:
            return
        sources = sorted(self.seams, key=lambda u: (
            u["kind"] != preferred, self.funds[rules.RESOURCES.index(u["kind"])],
            self.geo.dist(self.home, self.position(u))))
        best = sources[0]
        if self.post["ours"] and not nearby and len(defenders) >= minimum:
            if self.time >= self.mem.setdefault("secureUntil", self.time + 55):
                return
        else:
            self.mem.pop("secureUntil", None)
        # Keep some variety: a prosperous or well-defended camp can move on.
        need = self.funds[rules.RESOURCES.index(best["kind"])] < 110
        if self.time > delay + 240 and not (need or nearby or self.ready["platform"]):
            return
        if nearby:
            enemy = min(nearby, key=lambda u: self.geo.dist(self.position(u), center))
            return "Борьба за центр", "соперник у богатой жилы: " + rules.MATERIALS[best["kind"]], self.position(enemy)
        square = self.position(best)
        place = min((p for p in self.geo.around(square, 3) if p not in self.blocks),
                    key=lambda p: self.geo.dist(p, center), default=center)
        return "Закрепление в центре", "важна центральная жила: " + rules.MATERIALS[best["kind"]], place

    def plan_settlement(self, yard):
        if self.profile not in ("cedar", "forge", "bastion") or self.stock["hq"] > 1:
            return
        if (self.time < 340 or self.danger or not self.seams
                or not {"gemcraft", "goldcraft"} <= self.techs):
            return
        if not self.done_or_queued("charter"):
            self.research(yard, "charter", "хочу принимать добычу рядом с центральными залежами")
        elif "charter" in self.techs:
            sites = [self.position(u) for u in self.seams if self.safe_deposit(u)]
            if sites:
                anchor = min(sites, key=lambda p: self.geo.dist(self.home, p))
                self.want_build(128, "hq", anchor, "разведка подтвердила доступ к центру, основываю второй штаб")

    def plan_signal(self, active):
        """Use only the currently shared board marks and visible pieces."""
        marker = active.get("platform")
        if not marker or marker.get("available", 0) > self.tick or self.truce:
            return
        center = self.post["pos"]
        seen = sorted((self.position(u) for u in self.enemy),
                      key=lambda p: self.geo.dist(p, center))
        for p in seen:
            if any(self.geo.square_distance(p, m["pos"]) <= m["radius"]**2 for m in self.team["marks"]):
                self.investment(self.command("support", [marker], p),
                                "дрон подсветил занятую клетку, использую артиллерию")
                return
        station = active.get("station")
        if (not station or self.team["drone"] or self.team["airReady"]["drone"] > self.tick
                or self.funds[4] < rules.AIR["droneCost"]):
            return
        if seen:
            point = seen[0]
            reason = "вижу сопротивление, прошу дрон подсветить спорную клетку"
        elif self.mem.get("contestedUntil", 0) > self.time or not self.post["ours"]:
            point = center
            reason = "проверяю, кто занял центр: нужен свежий обзор для поддержки"
        else:
            return
        self.investment(self.command("drone", [station], point), reason)
        self.funds[4] -= rules.AIR["droneCost"]
        self.mem["surveyAfter"] = self.time + 40
        active.pop("station")
