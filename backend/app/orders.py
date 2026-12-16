"""Only this module accepts commands. Validation precedes every debit or assignment."""

from .balance import (
    BARTER,
    BUILDINGS,
    DEPOSITS,
    JOBS,
    MATERIALS,
    MAX_ORDERS,
    MAX_QUEUE,
    PRODUCTS,
    REFUND,
    UNITS,
    UPGRADES,
)
from .model import Command
from .grid import bit


class Refused(ValueError):
    """Expected, safe to display in the local client."""


def require(ok, message):
    if not ok:
        raise Refused(message)


def spend(team, price):
    missing = [f"{MATERIALS[k]}: {getattr(price, k)}" for k in DEPOSITS
               if getattr(team, k) < getattr(price, k)]
    require(not missing, "Нужно: " + ", ".join(missing))
    for k in DEPOSITS:
        setattr(team, k, getattr(team, k) - getattr(price, k))


def cancel(game, side, building, index):
    team = game.teams[side]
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
    for k in DEPOSITS:
        count = int(getattr(PRODUCTS[kind], k) * factor)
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

    if action == "trade":
        require(len(group) == 1 and obj.kind == "depot" and not obj.remaining, "Нужен готовый склад")
        require(product in BARTER and game.board.version >= 2, "Нет такого обмена")
        cost, reward, count = BARTER[product]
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
        price = PRODUCTS[product]
        if action == "research":
            require(product in UPGRADES, "Выберите улучшение")
            require(
                product not in team.upgrades
                and not any(task["product"] == product for u in own for task in u.queue),
                "Уже изучено или исследуется",
            )
        else:
            require(product in UNITS, "Выберите отряд")
            pop, cap = team.capacity(own)
            require(pop + price.pop <= cap, "Не хватает мест. Постройте жильё")
        spend(team, price)
        obj.queue.append(dict(product=product, remaining=price.seconds * game.hz))
        return f"{price.label}: в очереди"

    require(all(u.unit for u in group), "Выберите отряды")
    if cmd.append:
        require(all(len(u.pending) < MAX_ORDERS for u in group), "Очередь приказов заполнена")
    if action == "build":
        require(product in BUILDINGS and all(u.kind == "worker" for u in group), "Нужны рабочие")
        require(game.eyes[side] & bit(dest), "Сначала разведайте место стройки")
        require(dest not in game.board.bridges, "Нельзя строить на переправе")
        require(dest not in game.board.walls, "Нельзя строить на воде или скалах")
        require(
            dest not in game.blocks and all(u.pos != dest for u in game.actors.values()),
            "Клетка занята",
        )
        blocks = game.known_blocks(side)
        require(game.geo.preserves_access(dest, blocks), "Стройка перекроет проход")
        require(
            all(game.geo.route(u.pos, dest, blocks, adjacent=True) is not None for u in group),
            "К стройке нет прохода",
        )
        spend(team, PRODUCTS[product])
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
            if target.kind in DEPOSITS:
                require(target.hp > 0, "Источник истощён")
                job = "gather"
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
