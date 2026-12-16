"""Only this module accepts commands. Validation precedes every debit or assignment."""

from .balance import (
    BARTER, CAMPAIGN_NEEDS, CAMPAIGN_ONLY, INDUSTRY_ONLY, SUPPORT,
    CHARGES, LAB_UNITS, LATE_CHARGES,
    EXCHANGE_SECONDS,
    HIRE_SECONDS,
    LEGACY_HIRE,
    MINING,
    YARD_REQUIRED, WORKS,
    CIVIL_BUILDINGS,
    board_radius,
    OFFERS,
    MODERN_OFFERS,
    POST_RADIUS,
    BUILDINGS,
    RESOURCES,
    JOBS,
    MATERIALS,
    NEW_BUILDINGS,
    TECH,
    MAX_ORDERS,
    MAX_QUEUE,
    PRODUCTS,
    REFUND,
    UNITS,
    UPGRADES,
)
from .model import Command
from .campaign import highlighted
from .market import hiring_cell, landmarks, plaza, posts, refund_lab, self_study, site
from .expeditions import fly, return_home, start_zone
from .grid import bit
from .shipping import sail, coast


class Refused(ValueError):
    """Expected, safe to display in the local client."""


def require(ok, message):
    if not ok:
        raise Refused(message)


def unlocked(team, kind):
    if team.modern and kind in MINING:
        upgrade = MINING[kind]
        require(upgrade in team.upgrades, f"Нужно исследование «{PRODUCTS[upgrade].label}» в строительном дворе")


def spend(team, price):
    for kind in MINING:
        if getattr(price, kind):
            unlocked(team, kind)
    missing = [f"{MATERIALS[k]}: {getattr(price, k)}" for k in RESOURCES
               if getattr(team, k) < getattr(price, k)]
    require(not missing, "Нужно: " + ", ".join(missing))
    for k in RESOURCES:
        setattr(team, k, getattr(team, k) - getattr(price, k))


def cancel(game, side, building, index):
    team = game.teams[side]
    if team.campaign and building.charge in LATE_CHARGES and not building.queue and index is None:
        building.charge = None
        return "Готовый заряд списан, места освобождены. Материалы не возвращены"
    if building.remaining:
        kind, factor = building.kind, REFUND
        game.remove(building)
        for obj in game.own(side):
            if obj.order.get("target") == building.id:
                obj.finish()
    else:
        items = building.queue
        require(items and (index is None or index < len(items)), "В очереди нет такого заказа")
        kind, factor = items.pop(index if index is not None else -1)["product"], 1
    refunds = []
    for k in RESOURCES:
        count = int(getattr(team.prices[kind], k) * factor)
        if count:
            setattr(team, k, getattr(team, k) + count)
            refunds.append(f"{MATERIALS[k]}: {count}")
    return "Возврат: " + ", ".join(refunds)


def slots(game, target, units, blocked, occupied):
    """A compact formation; spatial ordering avoids crossed paths to the same point."""
    free = sorted(
        (p for p in game.geo.around(target, 12) if p not in blocked and p not in occupied),
        key=lambda p: (game.geo.dist(p, target), p),
    )
    require(len(free) >= len(units), "Вокруг точки не хватает места")
    positions = free[: len(units)]
    assigned = []
    for obj in sorted(units, key=lambda u: (game.geo.dist(u.pos, target), u.id)):
        dest = min(positions, key=lambda p: (game.geo.dist(p, obj.pos), p))
        positions.remove(dest)
        assigned.append((obj, dest))
    return assigned


def lab_order(game, side, cmd, group, own, dest):
    team, product = game.teams[side], cmd.product
    require(dest is not None and dest == game.board.laboratory,
            "Укажите заброшенную лабораторию")
    require(len(group) == 1 and group[0].kind == "hq" and not group[0].remaining,
            "Нужен готовый штаб")
    if cmd.action == "cancel":
        require(team.lab_job, "В лаборатории нет заказа")
        refund_lab(team)
        return "Заказ отменён · материалы возвращены"
    square = plaza(game, side, dest)
    require(not game.truce, "До 2:00 лаборатория закрыта")
    require(square["ours"], "Сначала займите заброшенную лабораторию")
    require(square.get("staffed"), "Удерживайте лабораторию без соперников")
    require(not team.lab_job, "Лаборатория выполняет ваш предыдущий заказ")
    if cmd.action == "research":
        require("nova" in team.upgrades, "Сначала завершите предыдущее исследование")
        require(product not in team.upgrades and
                not any(q["product"] == product for u in own for q in u.queue),
                "Уже изучено или исследуется")
        price = team.prices["archive"]
    else:
        price = team.prices[product]
        pop, cap = team.capacity(own)
        require(pop + price.pop <= cap, f"Нужно свободных мест в армии: {price.pop}")
        require(square.get("room"), "Освободите центр лаборатории")
    spend(team, price)
    team.lab_job = dict(product=product, end=game.tick + game.hz * price.seconds)
    game.notice(side, "Лаборатория: " + price.label + " · заказ принят", dest)
    return price.label + ": в очереди лаборатории"


def execute(game, side: int, cmd: Command):
    group = [game.objects.get(i) for i in cmd.ids]
    require(all(obj is not None and obj.side == side for obj in group), "Выберите свои объекты")
    team = game.teams[side]
    action, product = cmd.action, cmd.product
    obj = group[0]
    if game.truce and action == "advance":
        raise Refused("Действует перемирие. До 2:00 доступно обычное движение")
    if cmd.at:
        require(max(cmd.at) < game.board.size, "Точка за пределами карты")
    dest = game.geo.cell(*cmd.at) if cmd.at else None
    own = game.own(side)

    if action not in ("cancel", "exchange", "hire", "recall"):
        require(not any(u.offline > game.tick for u in group), "Здание временно отключено")
    if product in INDUSTRY_ONLY:
        require(team.industry, "Это доступно только в новой партии на Рубеже")
    if product in CAMPAIGN_ONLY:
        require(team.campaign, "Нужна новая партия на Рубеже")
    if team.campaign and action in ("research", "build"):
        need = CAMPAIGN_NEEDS.get(product)
        if need:
            require(need in team.upgrades, f"Нужно исследование «{PRODUCTS[need].label}»")
        if product == "coordination":
            require(game.tick >= SUPPORT["unlock"] * game.hz, "Изучение доступно с 8:00")
    if (action == "hire" and product in LAB_UNITS or
            action == "research" and product == "synthesis" and dest is not None or
            action == "cancel" and dest is not None):
        return lab_order(game, side, cmd, group, own, dest)
    if action == "support":
        require(team.campaign and len(group) == 1 and obj.kind == "platform"
                and not obj.remaining, "Выберите готовую артиллерию")
        require("coordination" in team.upgrades, "Нужно исследование «Связь с дроном»")
        require(not game.truce, "До 2:00 действует перемирие")
        require(obj.ready <= game.tick, "Поддержка ещё не готова")
        require(highlighted(game, side, dest), "Эту клетку не подсвечивает дружественный дрон")
        obj.ready = game.tick + SUPPORT["cooldown"] * game.hz
        game.support.append([side, dest])
        game.notice(side, "Артиллерия: поддержка на подсвеченной клетке", dest)
        return "Поддержка принята"
    if action == "sail":
        return sail(game, side, group, dest, require)
    if action in ("drone", "transport", "recall", "prepare", "activate"):
        require(game.board.version >= 3, "Нужен Рубеж с биомами")
        if action == "recall":
            require(team.flight and not team.flight["returning"], "Нет рейса для отзыва")
            return_home(game, side)
            return "Пассажиры возвращаются"
        require(not obj.remaining, "Здание ещё строится")
        if action in ("drone", "transport"):
            return fly(game, side, group, action, dest, require)
        require(len(group) == 1 and obj.kind == "silo", "Выберите пусковую шахту")
        if action == "prepare":
            require(product in CHARGES and CHARGES[product] in team.upgrades, "Сначала изучите эту ступень")
            require(not obj.charge and not obj.queue, "В шахте уже есть заряд")
            price = team.prices[product]
            if team.campaign and product in LATE_CHARGES:
                require(not team.sun_reserved(own), "У стороны уже есть ядерный заряд или его заказ")
                pop, cap = team.capacity(own)
                require(pop + price.pop <= cap, f"Нужно свободных мест в армии: {price.pop}")
            spend(team, price)
            obj.queue.append(dict(product=product, remaining=price.seconds * game.hz))
            return price.label + ": начата подготовка"
        require(not game.truce, "До 2:00 действует перемирие")
        require(obj.charge in CHARGES, "Сначала подготовьте заряд")
        require(game.eyes[side] & bit(dest), "Сначала разведайте область")
        if team.industry and obj.charge in LATE_CHARGES:
            require(highlighted(game, side, dest), "Эту клетку не подсвечивает дружественный дрон")
        radius = board_radius(game.board.size, team.upgrades)
        require(game.geo.square_distance(obj.pos, dest) <= radius ** 2,
                f"Вне границы: дальность {radius} кл. Укажите точку ближе или изучите дальность")
        start_zone(game, side, dest, obj.charge, obj.pos)
        if team.campaign and obj.charge in LATE_CHARGES:
            team.sun_uses += 1
        obj.charge = None
        return "Область отмечена"
    if action in ("exchange", "hire"):
        pos = dest if dest is not None else game.board.post
        require(pos in posts(game.board), "На этой карте нет торгового поста в указанной клетке")
        square = plaza(game, side, pos)
        if action == "hire":
            threshold = HIRE_SECONDS if team.modern else LEGACY_HIRE
            require(game.tick >= threshold * game.hz, f"Стрелок доступен с {threshold // 60}:00")
            require(not product or product == "shooter", "На посту доступен только стрелок")
        else:
            offers = MODERN_OFFERS if team.modern else OFFERS
            require(product in offers, "Нет такого обмена на посту")
        require(not game.truce, "До 2:00 торговый пост закрыт")
        require(square["ours"], "Сначала займите торговый пост")
        require(square["visible"] and not square["contested"], "Удерживайте пост без соперников")
        require(square["staffed"], "Нужен свой или союзный отряд на посту")
        if action == "hire":
            require(game.tick >= square["hireReady"], "Дождитесь следующего найма")
            unlocked(team, "crystal")
            price = team.prices["shooter"]
            pop, cap = team.capacity(own)
            require(not price.pop or pop + price.pop <= cap, "Не хватает мест. Постройте " +
                    ("казармы" if team.modern else "жильё"))
            pos = hiring_cell(game, pos)
            require(pos is not None, "Освободите центр торгового поста")
            spend(team, price)
            game.spawn("shooter", side, pos)
            team.stats["produced"] += 1
            game.notice(side, "На торговом посту нанят стрелок", pos)
            return "Стрелок нанят"
        require(game.tick >= square["ready"], "Подождите до следующей сделки")
        unlocked(team, product)
        cost, count = offers[product]
        require(team.wood >= cost, f"Нужно древесины: {cost}")
        team.wood -= cost
        setattr(team, product, getattr(team, product) + count)
        site(game, pos)["ready"][side] = game.tick + EXCHANGE_SECONDS * game.hz
        message = f"Пост: −{cost} древесины, +{count} ({MATERIALS[product]})"
        game.notice(side, message, pos)
        return message
    if action == "trade":
        require(len(group) == 1 and obj.kind == "depot" and not obj.remaining, "Нужен готовый склад")
        require(product in BARTER and game.board.version >= 2, "Нет такого обмена")
        cost, reward, count = BARTER[product]
        unlocked(team, reward)
        unlocked(team, product)
        require(getattr(team, product) >= cost, f"Нужно: {MATERIALS[product]}: {cost}")
        setattr(team, product, getattr(team, product) - cost)
        setattr(team, reward, getattr(team, reward) + count)
        message = f"Обмен: −{cost} ({MATERIALS[product]}), +{count} ({MATERIALS[reward]})"
        game.notice(side, message, obj.pos)
        return message
    if action in ("train", "research", "cancel", "rally"):
        require(len(group) == 1 and obj.kind in BUILDINGS, "Выберите одно здание")
        if action == "cancel":
            return cancel(game, side, obj, cmd.index)
        require(not obj.remaining, "Здание ещё строится")
        if action == "rally":
            require(obj.kind in ("hq", "factory"), "Здесь нет точки сбора")
            blocks = game.known_blocks(side)
            require(
                dest not in blocks and game.geo.route(obj.pos, dest, blocks) is not None, "Место недоступно"
            )
            obj.rally = dest
            return "Точка сбора изменена"
        require(len(obj.queue) < MAX_QUEUE, "Очередь заполнена")
        require(product in JOBS.get(obj.kind, ()), "Нужен другой тип здания")
        if product in ("carpentry", "carts"):
            require(game.board.version >= 2, "Улучшение доступно на новом Рубеже")
        if product in TECH:
            require(game.board.version >= 3, "Нужен Рубеж с биомами")
            need = TECH[product]
            require(not need or need in team.upgrades, "Сначала завершите предыдущее исследование")
        price = team.prices[product]
        if action == "research":
            require(product in UPGRADES, "Выберите улучшение")
            if product == "synthesis":
                require(self_study(game, side), "Только Реактор изучает это без захвата лаборатории")
                require(not team.lab_job or team.lab_job["product"] != product, "Уже исследуется в лаборатории")
            require(
                product not in team.upgrades
                and not any(task["product"] == product for u in own for task in u.queue),
                "Уже изучено или исследуется",
            )
        else:
            require(product in UNITS or product == "ship", "Выберите отряд")
            if product == "ship":
                require(not obj.ship_ready and not obj.queue
                        and not (team.ship and team.ship["port"] == obj.id), "В порту уже есть корабль")
            pop, cap = team.capacity(own)
            require(not price.pop or pop + price.pop <= cap, "Не хватает мест. Постройте " +
                    ("казармы" if team.modern else "жильё"))
        spend(team, price)
        obj.queue.append(dict(product=product, remaining=price.seconds * game.hz))
        return f"{price.label}: в очереди"

    require(all(u.unit for u in group), "Выберите отряды")
    if cmd.append:
        require(all(len(u.pending) < MAX_ORDERS for u in group), "Очередь приказов заполнена")
    if action == "build":
        require(product in BUILDINGS and all(u.kind == "worker" for u in group), "Нужны рабочие")
        if product in CIVIL_BUILDINGS:
            require(team.modern, "Нужно новое поколение Рубежа")
        if team.modern:
            require(product != "house", "Лимит армии теперь расширяют казармы")
            if product in YARD_REQUIRED:
                require(any(u.kind == "yard" and not u.remaining for u in own),
                        "Сначала постройте строительный двор")
        if product == "port":
            require(coast(game, dest), "Порту нужен свободный берег моря")
        if product in NEW_BUILDINGS:
            require(game.board.version >= 3, "Новые здания доступны на Рубеже с биомами")
            if product == "well":
                require("drilling" in team.upgrades, "Изучите бурение в исследовательском центре")
        require(game.eyes[side] & bit(dest), "Сначала разведайте место стройки")
        require(all(game.geo.square_distance(dest, p) > POST_RADIUS ** 2 for p in landmarks(game.board)),
                "Оставьте торговую площадь и лабораторию свободными")
        require(dest not in game.board.bridges, "Нельзя строить на переправе")
        require(dest not in game.board.walls, "Нельзя строить на воде или скалах")
        if product == "sawmill":
            require(any(game.geo.square_distance(dest, p) <= 2 for p in game.board.forest),
                    "Лесопилке нужна соседняя клетка густого леса")
        if team.campaign and product not in ("hq", "depot"):
            radius = team.build_radius(game.board.size)
            bases = [u for u in own if u.kind == "hq" and not u.remaining and u.offline <= game.tick]
            require(any(game.geo.square_distance(u.pos, dest) <= radius ** 2 for u in bases),
                    f"Вне зоны стройки: нужен свой действующий штаб в пределах {radius} кл.")
            if product in WORKS:
                require(sum(u.kind == product for u in own) < len(bases),
                        "На каждый действующий штаб можно построить одно здание этого типа")
        require(
            dest not in game.blocks and all(u.pos != dest for u in game.actors.values()),
            "Клетка занята",
        )
        blocks = game.known_blocks(side)
        if team.industry:
            for building in own:
                if building.kind in ("hq", "factory", *WORKS) and building.pos in game.geo.adj[dest]:
                    require(any(p != dest and p not in blocks for p in game.geo.adj[building.pos]),
                            "Стройка перекроет последний выход из здания")
        require(game.geo.preserves_access(dest, blocks), "Стройка перекроет проход")
        require(
            all(game.geo.route(u.pos, dest, blocks, adjacent=True) is not None for u in group),
            "К стройке нет прохода",
        )
        spend(team, team.prices[product])
        foundation = game.spawn(product, side, dest, building=True)
        for u in group:
            u.assign(dict(action="build", target=foundation.id, pos=dest), cmd.append)
        game.notice(side, "Начата стройка: " + PRODUCTS[product].label, dest, cue="foundation")
        return "Стройка начата"
    if action in ("move", "patrol", "advance"):
        blocks = game.known_blocks(side)
        require(dest not in game.board.walls, "Непроходимая местность")
        busy = {
            u.pos
            for u in game.actors.values()
            if u.unit and u.id not in cmd.ids and (u.side == side or bit(u.pos) & game.eyes[side])
        }
        tasks = []
        for u, p in slots(game, dest, group, blocks, busy):
            path = game.geo.route(u.pos, p, blocks, busy=busy)
            require(path is not None, "Нет пути к точке")
            tasks.append((u, dict(action=action, pos=p, home=u.pos), path))
        for u, order, path in tasks:
            queued = cmd.append and bool(u.order)
            u.assign(order, cmd.append)
            if not queued:
                u.path, u.path_goal = path, order["pos"]
        return "Маршрут принят"
    if action == "interact":
        target = game.objects.get(cmd.target)
        require(target is not None and bit(target.pos) & game.eyes[side], "Цель вне видимости")
        if target.side >= 0 and target.side != side:
            require(game.alliances[target.side] != game.alliances[side], "Это союзник")
            require(not game.truce, "Действует перемирие. Атака станет доступна в 2:00")
            require(all(u.fighter and u.kind != "medic" for u in group), "Выберите боевые отряды")
            job = "focus"
        else:
            require(all(u.kind == "worker" for u in group), "Выберите рабочих")
            if target.kind in RESOURCES:
                unlocked(team, target.kind)
                require(target.hp > 0, "Источник истощён")
                job = "gather"
            elif target.kind in WORKS and not target.remaining and target.hp == target.max_hp:
                require(team.industry and target.side == side, "Выберите своё производство")
                unlocked(team, WORKS[target.kind][0])
                require(target.offline <= game.tick, "Производство временно отключено")
                require(len(group) == 1, "Выберите одного рабочего")
                require(not cmd.append or not obj.order, "Назначьте рабочего без очереди приказов")
                require(not any(u.order.get("action") == "mine" and u.order["target"] == target.id for u in own),
                        "Сюда уже назначен рабочий")
                job = "mine"
            elif target.kind in ("hq", "depot") and not target.remaining and all(u.cargo for u in group):
                job = "deliver"
            else:
                require(
                    target.kind in BUILDINGS and (target.remaining or target.hp < target.max_hp),
                    "Здание не нуждается в ремонте",
                )
                job = "build" if target.remaining else "repair"
        blocks = game.known_blocks(side)
        require(
            all(game.geo.route(u.pos, target.pos, blocks, adjacent=True) is not None for u in group),
            "Нет пути к цели",
        )
        for u in group:
            u.assign(dict(action=job, target=target.id, pos=target.pos), cmd.append)
        return "Приказ принят"
    for u in group:
        u.assign({} if action == "stop" else dict(action="hold"), cmd.append)
    return "Остановка" if action == "stop" else "Удержание позиции"
