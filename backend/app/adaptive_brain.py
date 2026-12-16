"""Public-view council for new Frontier games. No Game or hidden state here."""

from . import balance as rules
from .industry_brain import IndustryPolicy
from .modern_brain import ModernPolicy
from .regional_brain import RegionalPolicy


# A refusal changes the *next* plan. Do not retry the same item every tick.
def refusal(memory, order, message, tick, hz):
    memory["rethink"] = "приказ не принят: " + message + "; выбираю другой шаг"
    if "target" in order:
        memory.setdefault("blocked", {})[str(order["target"])] = tick + 25 * hz
    elif order["action"] in ("move", "advance"):
        memory["detourUntil"] = tick + 25 * hz
    else:
        key = order.get("product", order["action"])
        memory.setdefault("deferred", {})[key] = tick + 20 * hz


class AdaptivePolicy(RegionalPolicy, IndustryPolicy, ModernPolicy):
    def adaptive_strategy(self):
        mem = self.mem
        revision = self.view.get("terrainRevision", 0)
        changed = revision != mem.get("terrainRevision", 0)
        reason = mem.pop("rethink", None)
        if changed:
            reason = f"изменились переправы (этап {revision}), заново проверяю пути"
            for key in ("shippingPlan", "coast", "blocked", "detourUntil", "nextHarborCheck", "resting", "walk"):
                mem.pop(key, None)
        if reason:
            mem["status"] = reason
        self.bases = [self.position(b) for b in self.built if b["kind"] == "hq"]
        nearby = [p for p in self.visible_threats if any(self.geo.dist(p, h) <= 14 for h in self.bases)]
        # Nearby figures on another island cannot reach an HQ on foot.
        # Acknowledge the sighting once without recalling mainland units
        # across open water on every council tick.
        self.danger = [p for p in nearby if p not in self.islands]
        mem.update(terrainRevision=revision, threatened=bool(nearby))
        for key in ("deferred", "blocked", "resting"):
            mem[key] = {k: t for k, t in mem.get(key, {}).items() if t > self.tick}
        if not self.base:
            return self.recover_headquarters()

        self.sources = [u for u in self.view["entities"] if u["kind"] in rules.RESOURCES and u["hp"]
                        and str(u["id"]) not in mem["blocked"] and self.position(u) not in self.islands
                        and self.safe_deposit(u)]
        if not self.post:
            # The paired trials remove the trading post. Reconnaissance of
            # the terrain still makes sense; do not grant trading rights.
            middle = self.geo.cell(self.geo.size // 2, self.geo.size // 2)
            center = min((p for p in self.geo.around(middle, 12) if p not in self.blocks),
                         key=lambda p: self.geo.dist(p, middle), default=self.home)
            present = sum(self.geo.dist(self.position(u), center) < 10 for u in self.friends)
            self.post = dict(pos=center, ours=present >= 2, visible=False)
        if "walk" not in mem:
            route = self.geo.route(self.home, self.post["pos"], self.blocks, budget=2200)
            mem["walk"] = len(route) if route is not None else self.geo.size
        island_posts = [post for post in self.posts if post["pos"] in self.islands]
        if island_posts:
            self.island_traders(island_posts)
        elif not self.danger and not self.deferred("sail", "ship") and self.time >= mem.get("regroupUntil", 0):
            self.plan_navies()
        if self.regional:
            self.manage_landmarks()
            self.late_council()
        self.expansion_site = self.new_district()
        goal, why, target = self.choose_objective()
        self.invest(goal)
        self.assign_workers()
        self.specials(target)
        if (mem.get("detourUntil", 0) > self.tick and not self.danger and self.time >= mem.get("regroupUntil", 0)
                and goal not in ("Развитие", "Расширение", "Восстановление")):
            goal, why, target = "Обход", "путь закрыт, проверю соседний переход", self.pass_at(self.alt)
        # Terrain changes invalidate affected paths in the field itself.
        # Do not cancel everyone's still-valid destination on the same tick.
        result = self.deploy(goal, why, target)
        if changed:
            self.mem["status"] = reason
        elif self.regional and self.late_message:
            self.mem["status"] = self.late_message
        return result

    def recover_headquarters(self):
        """A teammate can keep the side alive after the last own HQ falls."""
        self.mem.update(gathering=[], plan=["hq"], budget=self.cost("hq"))
        sites = [u for u in self.structures if u["kind"] == "hq"]
        why = "нет рабочих для восстановления штаба"
        if sites:
            for site in sites:
                if site["progress"] == 1 or any(w["order"] == "Строительство" and
                                                w.get("destination") == site["pos"] for w in self.economy):
                    why = "жду возвращения штаба в строй"
                    break
                p = self.position(site)
                if str(site["id"]) in self.mem["blocked"] or self.fog[p] != "2":
                    continue
                workers = sorted(self.economy, key=lambda w: self.geo.dist(self.position(w), p))
                for worker in workers:
                    if self.geo.route(self.position(worker), p, self.blocks, adjacent=True, budget=2400) is not None:
                        why = "достраиваю оставленный фундамент штаба"
                        self.investment(self.command("interact", [worker], target=site["id"]), why)
                        break
                else:
                    continue
                break
            else:
                if self.economy:
                    why = "пока нет прохода к фундаменту штаба"
        elif self.economy:
            if "charter" not in self.techs:
                why = "нет исследования для нового штаба"
            elif not self.afford("hq"):
                why = "сохраняю ресурсы для нового штаба"
            elif self.deferred("hq"):
                why = "перепроверю место для нового штаба"
            else:
                why = "ищу разведанное безопасное место для штаба"
                def safe(p):
                    return all(self.geo.dist(p, t) > 8 for t in self.visible_threats)
                for worker in sorted(self.economy, key=lambda w: (
                        self.geo.dist(self.position(w), self.home), w["id"]))[:3]:
                    if self.build(worker, "hq", self.position(worker), site_allowed=safe):
                        why = "союзник ещё держится, закладываю новый штаб"
                        self.mem.setdefault("intent", {})["build:hq"] = why
                        break
        return self.deploy("Восстановление штаба", why, None)

    def deferred(self, *keys):
        return any(k in self.mem["deferred"] for k in keys)

    def choose_objective(self):
        """One shared utility table. Biases are smaller than a change in circumstances."""
        m, center = self.mem, self.post["pos"]
        pressure = sum(self.geo.dist(p, center) <= 18 for p in self.visible_threats)
        army = len(self.friends)
        lost = self.team["stats"]["lost"]
        losses = lost - m.get("losses", lost)
        m["losses"] = lost
        if pressure:
            m["contestedUntil"] = self.time + 80
        if not self.danger and (losses >= 2 or (losses and army < 3)
                                or pressure > army + 1 and self.time >= m.get("regroupUntil", 0)):
            # Repeated losses lengthen the cooldown and raise the minimum
            # party size; don't send the same survivors straight back in.
            m["setbacks"] = min(3, m.get("setbacks", 0) + 1)
            m["regroupUntil"] = self.time + 24 + 12*m["setbacks"]
            m["setbackUntil"] = self.time + 115
        elif self.time >= m.get("setbackUntil", 0):
            m["setbacks"] = 0
        if self.post["ours"]:
            m.setdefault("heldSince", self.time)
        else:
            m.pop("heldSince", None)

        options = []
        def offer(score, goal, reason, target=None):
            options.append((score + 7 * (goal == m.get("goal")), goal, reason, target))

        if self.danger:
            point = min(self.danger, key=lambda p: min(self.geo.dist(p, h) for h in self.bases))
            offer(200, "Оборона штаба", "замечаю угрозу у штаба, откладываю дальний поход", point)
        if len(self.economy) <= 2:
            offer(155, "Восстановление", "не хватает рабочих, защищаю экономику", self.home)
        if self.time < m.get("regroupUntil", 0):
            offer(135, "Отход из центра", "потери или перевес соперника, дождусь пополнения", self.home)
        offer(30 + self.weights.industry // 5 + 13 * (army <= 2), "Развитие",
              "сначала обеспечу производство и добычу", self.home if self.danger else None)
        if self.expansion_site and self.time >= 100:
            _, why = self.expansion_site
            offer(53 + self.weights.industry // 5, "Расширение", why)
        if self.naval and not self.islands and not self.captain and self.fog[self.naval[0]] != "2" and army > 2:
            offer(63 + 4*(self.profile == "cedar"), "Береговая разведка",
                  "морской путь короче, проверю берег для порта", self.naval[0])
        if army and self.time >= (40 if m["walk"] <= self.geo.size * .44 else 55) and self.fog[center] == "0":
            offer(68 + self.weights.initiative // 10, "Разведка центра",
                  "центр ещё не виден, проверю доступ к сырью", center)
        if army >= 2 + m["setbacks"] and not self.truce:
            need = any(self.funds[rules.RESOURCES.index(u["kind"])] < 70 for u in self.seams)
            if pressure or not self.post["ours"]:
                offer(60 + 10 * need + min(pressure, 3)*4 + 5*(self.profile == "granite"),
                      "Борьба за центр", "у богатых жил есть соперник" if pressure else
                      "у домашней добычи есть предел, нужен доступ к центральным жилам", center)
            elif self.time < m["heldSince"] + 40:
                offer(69, "Закрепление в центре", "занял центр, закрепляю добычу", center)
            if army >= 4:
                score = 44 + min(army, 10)*3 + self.weights.initiative // 10 + 16*bool(self.cores)
                if self.mem["bases"]:
                    offer(score, "Наступление", "есть отряд и сведения о чужом штабе", self.foe)
                else:
                    offer(score - 4, "Поиск базы", "есть резерв, проверю неизведанный сектор", self.foe)
        return max(options, key=lambda o: o[0])[1:]

    def new_district(self):
        """Only expand to a visible, useful site, never just after a fixed delay."""
        if (self.danger or self.stock["hq"] != len(self.bases) or len(self.bases) >= 3
                or self.deferred("hq")):
            return
        if self.regional:
            return self.regional_district()
        if self.naval and not self.stock["port"]:
            shore = self.naval[0]
            if self.fog[shore] == "2" and not self.in_district(shore):
                return shore, "берег вне зоны, нужен штаб у порта"
        if len(self.friends) >= 3:
            central = [self.position(u) for u in self.seams if self.safe_deposit(u)
                       and all(self.geo.dist(self.position(u), h) >= 18 for h in self.bases)]
            if central and self.post["ours"]:
                return min(central, key=lambda p: self.geo.dist(p, self.home)), "сокращаю путь к центральным залежам"
        if self.time < self.mem.get("crampedUntil", 0):
            new = [self.position(u) for u in self.sources if not self.in_district(self.position(u))
                   and min(self.geo.dist(self.position(u), h) for h in self.bases) >= 8]
            if new:
                return min(new, key=lambda p: self.geo.dist(p, self.home)), "у штаба нет места для новых построек"

    def in_district(self, p):
        return any(self.geo.square_distance(p, h) <= self.team["buildRadius"]**2 for h in self.bases)

    def specials(self, target):
        active = {u["kind"]: u for u in self.built if not u["queue"] and not self.reserved(u)
                  and (u["kind"] != "station" or u.get("available", 0) <= self.tick)}
        if self.truce:
            return
        if self.deferred("drone"):
            active.pop("station", None)

        # Only a genuinely visible structure on an active, shared board mark
        # can consume the expensive tile effect. Never use last-seen markers.
        silo = active.get("silo")
        if silo and silo.get("charge") in rules.LATE_CHARGES and not self.deferred("activate"):
            visible = [u for u in self.enemy if u["kind"] in rules.BUILDINGS
                       and self.fog[self.position(u)] == "2"
                       and self.geo.square_distance(self.position(silo), self.position(u)) <= self.team["radius"]**2]
            visible.sort(key=lambda u: (u["kind"] == "hq", sum(self.cost(u["kind"]))), reverse=True)
            for u in visible:
                p = self.position(u)
                if any(m["end"] > self.tick and self.geo.square_distance(p, m["pos"]) <= m["radius"]**2
                       for m in self.team["marks"]):
                    self.investment(self.command("activate", [silo], p), "на отмеченной клетке видна ценная постройка")
                    break
            else:
                if visible:
                    self.survey(active, self.position(visible[0]), "нужно подтвердить обзор занятой клетки")
                self.economic_reason = "сохраняю дорогой заряд: нет видимой постройки на отмеченной клетке"

        if not self.deferred("support") and "coordination" in self.techs:
            self.plan_signal(active)
        if not self.danger and target is not None and self.time >= self.mem.get("regroupUntil", 0) and target not in self.islands:
            self.airlift(active.get("airfield"), target)
        if self.time >= self.mem.get("surveyAfter", 0) and self.funds[4] >= 2 * rules.AIR["droneCost"]:
            self.survey(active, self.foe, "проверяю сведения о дальнем секторе")

    def survey(self, active, pos, why):
        if ("station" in active
                and self.funds[4] >= rules.AIR["droneCost"]):
            self.investment(self.command("drone", [active.pop("station")], pos), why)
            self.funds[4] -= rules.AIR["droneCost"]
            self.mem["surveyAfter"] = self.time + 65

    def airlift(self, pad, target):
        if (not pad or self.team["flight"] or self.team["airReady"]["transport"] > self.tick
                or self.deferred("transport") or self.funds[4] < rules.AIR["flightCost"]):
            return
        origin = self.position(pad)
        group = [u for u in self.friends if not self.reserved(u) and u["id"] not in self.naval_stage
                 and self.geo.dist(self.position(u), origin) <= rules.AIR["pickup"]][:rules.AIR["seats"]]
        saving = 9 if self.profile == "swift" else 13
        if not group or self.geo.dist(origin, target) < saving:
            return
        room = lambda p: p not in self.occupied and p not in self.blocks
        # Sample explored squares along the journey, not the entire map.
        distance = self.geo.dist(origin, target)
        x, y = self.geo.point(origin)
        tx, ty = self.geo.point(target)
        radius = self.team["heliRadius"]
        for step in range(min(radius, distance), saving - 1, -3):
            point = self.geo.cell(x + (tx-x)*step//distance, y + (ty-y)*step//distance)
            for p in self.geo.around(point, 3):
                if (room(p) and p not in self.islands and self.fog[p] != "0" and self.geo.square_distance(origin, p) <= radius**2
                        and distance - self.geo.dist(p, target) >= saving
                        and sum(map(room, self.geo.around(p, 2))) >= len(group)):
                    self.investment(self.command("transport", [pad, *group], p),
                                    "разведана свободная площадка, экономлю путь отряду")
                    self.funds[4] -= rules.AIR["flightCost"]
                    return
