"""One authoritative rulebook. Times in game seconds, five material wallets."""

from dataclasses import dataclass, replace
from functools import lru_cache

VERSION = "local-9"
SPEEDS = (0.5, 1, 2, 4, 8)
BUILD_RADIUS = {80: 14, 128: 18, 196: 26, 256: 32}
DISTRICT_RADII = (3, 5, 8)
MINE_PERIOD, MINE_YIELD = 8, 3
# Building -> (credited resource, output per staffed cycle).
WORKS = dict(mine=("ore", MINE_YIELD), goldmine=("gold", 1), crystalmine=("crystal", 2), sawmill=("wood", 4))
WORK_TECH = dict(mine="mining", goldmine="goldshafts", crystalmine="gemshafts", sawmill="sawing")
ANNEX_HP, ANNEX_FORCE = 1550, 2
HQ_PERIOD, HQ_ORE, HQ_WOOD = 60, 20, 8
UPKEEP_PERIOD = 30
UPKEEP = {"heavy": 2, "shooter": 1, "warden": 2, "specter": 2}
UNPAID_PERCENT = 60
LATE_CHARGES = ("sun", "fusion")
SUN_SLOTS = 3
SUN_STEP = dict(ore=32, crystal=10, oil=8)
# A late board action. It changes counters on highlighted tiles; there is no
# projectile, trajectory, real-world equipment or continuous tracking.
SUPPORT = dict(unlock=480, radius=2, points=44, cooldown=45)
SIZE = 64
MAX_POP = 100
MAX_QUEUE = 8
MAX_ORDERS = 12
REFUND = 0.75
INITIAL = (155, 55)
SUPPLY = {"hq": 12, "house": 8, "factory": 0, "depot": 0, "lab": 0}
NEW_BUILDINGS = ("academy", "well", "station", "airfield", "silo")
SUPPLY.update(dict.fromkeys(NEW_BUILDINGS, 0))
CIVIL_BUILDINGS = ("yard", "barracks", "tower", "port", "platform", *WORKS)
SUPPLY.update(dict.fromkeys(CIVIL_BUILDINGS, 0))
MODERN_SUPPLY = dict(SUPPLY, hq=0, house=0, barracks=6)
BASE_SLOTS = 8
START_WOOD = 90
SHIPPING = dict(pickup=7, seats=8, speed=5)
HELI_RADIUS = {80: 22, 128: 32, 196: 38, 256: 42}
MINING = {"crystal": "gemcraft", "gold": "goldcraft"}
YARD_REQUIRED = (*NEW_BUILDINGS, "lab", "barracks", "platform", *WORKS)
# Guaranteed starting deposits stay separate: surface oil requires exploration.
DEPOSITS = ("ore", "crystal", "wood", "gold")
RESOURCES = (*DEPOSITS, "oil")
WELL_PERIOD = 8
AIR = dict(droneCost=4, flightCost=8, seats=3, pickup=7, reveal=10,
           survey=18, travel=8, rest=16)
# Prices and durations are game values, not physical characteristics.
CHARGES = {"basic": "standard", "pulse": "disrupt", "sun": "nova", "fusion": "synthesis"}
AREAS = {
    "basic": dict(radius=3, warning=5, points=75, pause=0),
    "pulse": dict(radius=5, warning=6, points=0, pause=35),
    "sun": dict(radius=7, warning=14, points=580, pause=0),
    "fusion": dict(radius=10, warning=20, points=750, pause=0),
}
# Discrete board limits. Both the HUD and commanders consume the same radius.
REACH = {80: (20, 30, 40), 128: (32, 48, 64), 196: (49, 74, 98), 256: (64, 96, 128)}
LEGACY_HIRE = 15 * 60
HIRE_SECONDS = 5 * 60


def board_radius(size, upgrades):
    return REACH.get(size, (0, 0, 0))[2 if "reach2" in upgrades else 1 if "reach1" in upgrades else 0]


POST_RADIUS, CAPTURE_SECONDS, EXCHANGE_SECONDS = 3, 8, 30
# One-way offers, no profitable reverse cycles (even with depot barter).
OFFERS = {"ore": (14, 18), "gold": (14, 7)}
MODERN_OFFERS = {**OFFERS, "crystal": (14, 9)}
TREE_YIELDS, REGROW_SECONDS = 5, 90
TRUCE_SECONDS = 120
# Repeatable at a finished depot. Exchange never awards gathering points.
BARTER = {"wood": (21, "ore", 14), "gold": (14, "crystal", 10)}
UNITS = ("worker", "scout", "guard", "runner", "medic", "heavy")
BUILDINGS = tuple(SUPPLY)
UPGRADES = ("fortify", "tools", "armor", "power", "carpentry", "carts")
JOBS = {"hq": ("worker", "fortify", "carpentry", "carts"), "factory": UNITS[1:], "lab": UPGRADES[1:4]}
LAB_UNITS = ("warden", "specter")
UNITS += ("shooter", *LAB_UNITS)  # Exclusive to neutral plazas; never factory jobs.
TECH = {"drilling": None, "standard": None, "disrupt": "standard", "nova": "disrupt",
        "reach1": "standard", "reach2": "reach1", "synthesis": "nova"}
JOBS["academy"] = (*TECH, "coordination")
JOBS["yard"] = (*MINING.values(), "charter", *WORK_TECH.values(), "district1", "district2")
INDUSTRY_ONLY = (*WORKS, *WORK_TECH.values(), "district1", "district2")
CAMPAIGN_ONLY = ("coordination", "charter", "platform")
CAMPAIGN_NEEDS = dict(hq="charter", charter="gemcraft", coordination="drilling", platform="coordination",
                      mining="gemcraft", goldshafts="goldcraft", gemshafts="gemcraft",
                      **WORK_TECH, district1="gemcraft", district2="district1")
JOBS["port"] = ("ship",)
UPGRADES += JOBS["yard"]
UPGRADES += JOBS["academy"]
HARVEST_SECONDS, PACK, TOOL_BONUS = 3, 7, 3
REPAIR_HP, REPAIR_COST = 8, 1
FORTRESS_HP = 550
SIGHT = 8
# Profile independent pacing. (strategy period, coordinated group size, workers)
LEVELS = {"easy": (10, 4, 5), "normal": (5, 10, 7), "hard": (3, 16, 9)}


@dataclass(frozen=True)
class Price:
    label: str
    ore: int
    crystal: int
    seconds: int
    description: str
    hp: int = 0
    pop: int = 0
    stride: float = 0
    reach: int = 0
    force: int = 0
    cooldown: float = 0
    sight: int = SIGHT
    wood: int = 0
    gold: int = 0
    oil: int = 0


PRODUCTS = {
    "hq": Price(
        "Штаб",
        240,
        100,
        75,
        "Принимает добычу, обучает рабочих. Потеря всех штабов завершает матч.",
        2650,
        reach=5,
        force=4,
        cooldown=2.0,
        sight=11,
    ),
    "depot": Price("Склад", 45, 5, 18, "Короткий путь доставки от дальних залежей.", 285),
    "house": Price("Жильё", 35, 0, 20, "+8 мест населения.", 185),
    "factory": Price("Мастерская", 75, 20, 32, "Подготовка пяти видов отрядов.", 430),
    "lab": Price("Лаборатория", 65, 30, 35, "Разблокирует инструменты, защиту и усиление.", 305),
    "academy": Price("Исследовательский центр", 55, 20, 26, "Открывает скважины, заряды и два уровня дальности.", 325),
    "well": Price("Скважина", 75, 20, 32, f"Добывает 1 нефть за {WELL_PERIOD} с на любой разрешённой суше.", 260),
    "drilling": Price("Бурение", 40, 15, 24, "Открывает строительство скважины без начального запаса нефти."),
    "station": Price("Станция дронов", 40, 12, 24, "Открывает временный обзор выбранной области.", 205),
    "airfield": Price("Аэродром", 65, 20, 32, "Перевозит до трёх соседних отрядов через воду и лес.", 340),
    "silo": Price("Пусковая шахта", 95, 30, 42, "Одно место для подготовки и хранения заряда.", 380),
    "standard": Price("Обычная ракета", 45, 15, 28, "Открывает первую ступень шахты."),
    "disrupt": Price("Подавление", 75, 35, 40, "Временно приостанавливает работу зданий."),
    "nova": Price("Ядерная ракета", 160, 70, 90, "Открывает поздний заряд с длительным предупреждением.", gold=21),
    "synthesis": Price("Термоядерный заряд", 0, 450, 120,
                       "Реактор: собственное исследование без захвата лаборатории."),
    "archive": Price("Термоядерный заряд", 0, 75, 60,
                     "Доступ всем генералам после захвата заброшенной лаборатории.", gold=20),
    "fusion": Price("Термоядерный заряд", 185, 135, 125,
                    "Расширенная область эффекта. Общий резерв и рост цены с ядерным зарядом.", oil=60),
    "warden": Price("Оплот", 72, 42, 48, "Прочный защитник лаборатории. Медленно перемещается.",
                    210, 3, 0.9, 3, 16, 2.5, gold=35),
    "specter": Price("Призрак", 46, 56, 38, "Быстрый разведчик с обширным обзором. Менее вынослив.",
                     76, 2, 0.32, 4, 10, 1.6, 15, gold=28),
    "basic": Price("Обычный заряд", 22, 8, 24, "Небольшая отмеченная область.", oil=8),
    "pulse": Price("Импульс", 30, 10, 32, "Временная остановка зданий без потери прочности.", oil=12),
    "sun": Price("Ядерный заряд", 130, 45, 90, "Большая область, заметное предупреждение.", oil=42),
    "reach1": Price("Дальность I", 50, 20, 30, "Расширяет игровую границу всех ваших шахт на 50% от исходной."),
    "reach2": Price("Дальность II", 85, 30, 45, "Удваивает исходную дальность всех ваших шахт."),
    "shooter": Price("Стрелок", 85, 25, 0, "После 15:00 на посту. Дальняя поддержка, мало здоровья.",
                     47, 2, 0.75, 7, 9, 2.5),
    "worker": Price(
        "Рабочий", 20, 0, 16, "Добыча, стройка и ремонт. Не участвует в столкновениях.", 35, 1, 0.6
    ),
    "scout": Price(
        "Разведчик", 18, 5, 20, "Дальний обзор и разведка. Мало здоровья.", 38, 1, 0.35, 3, 4, 2.2, 13
    ),
    "guard": Price(
        "Страж", 35, 5, 36, "Прочен и силён против рывков, медленно перемещается.", 94, 1, 0.8, 3, 7, 2.4
    ),
    "runner": Price(
        "Спринтер",
        28,
        12,
        28,
        "Быстрый, эффективен против поддержки и разведки, уязвим перед стражами.",
        52,
        1,
        0.4,
        2,
        5,
        1.4,
    ),
    "medic": Price(
        "Хранитель",
        32,
        24,
        39,
        "Восстанавливает соседние отряды. Сам не наносит урона.",
        51,
        1,
        0.65,
        5,
        6,
        2.0,
    ),
    "heavy": Price(
        "Титан", 62, 32, 52, "Силен против зданий и стражей, медленный и дорогой.", 145, 2, 1, 4, 13, 3.4
    ),
    "carpentry": Price("Плотники", 0, 0, 18, "Рабочие строят здания вдвое быстрее.", wood=28),
    "carts": Price("Повозки", 0, 0, 22, "С грузом рабочие едут в полтора раза быстрее.", gold=21),
    "fortify": Price("Укрепление", 10, 0, 28, "Всем штабам +550 прочности и +3 силы."),
    "tools": Price("Инструменты", 45, 15, 30, "Рабочие несут на 3 единицы больше."),
    "armor": Price("Защита", 70, 40, 40, "Отряды получают на 1 урон меньше за контакт."),
    "power": Price("Усиление", 75, 45, 40, "Отряды наносят на 2 урона больше за контакт."),
}
PRODUCTS.update(
    mining=Price("Шахтное дело", 30, 24, 32, "Позволяет строить железные шахты у штабов.", wood=28),
    mine=Price("Железная шахта", 20, 14, 30,
               f"Одна на действующий штаб. Один рабочий даёт {MINE_YIELD} железа каждые {MINE_PERIOD} с.",
               275, wood=42),
    goldshafts=Price("Золотые жилы", 45, 0, 40, "Открывает строительство золотых шахт.", wood=35),
    gemshafts=Price("Кристальные жилы", 40, 0, 36, "Открывает строительство кристальных шахт.", wood=35),
    sawing=Price("Лесопильное дело", 24, 0, 24, "Открывает лесопилки на опушках густого леса.", wood=14),
    goldmine=Price("Золотая шахта", 35, 0, 36, "Одно рабочее место. Одна на действующий штаб.", 275, wood=56),
    crystalmine=Price("Кристальная шахта", 30, 0, 32, "Одно рабочее место. Одна на действующий штаб.", 275, wood=49),
    sawmill=Price("Лесопилка", 28, 0, 24, "Только вплотную к густому лесу. Одна на действующий штаб.", 245, wood=21),
    district1=Price("Застройка I", 15, 20, 25, f"Радиус стройки у каждого штаба: {DISTRICT_RADII[1]} кл.", wood=35),
    district2=Price("Застройка II", 25, 42, 40, f"Радиус стройки у каждого штаба: {DISTRICT_RADII[2]} кл.", wood=56),
    charter=Price("Новые штабы", 55, 14, 45, "Разрешает основать ещё один штаб вне зоны первой базы.", wood=28),
    coordination=Price("Связь с дроном", 60, 30, 55, "С 8:00 открывает артиллерию. Нужны бурение и золото.", gold=14),
    platform=Price("Артиллерия", 85, 25, 45, "Поздняя поддержка только на подсвеченных дроном клетках.",
                   280, wood=24, gold=14),
    yard=Price("Строительный двор", 40, 0, 27, "Открывает исследования добычи и сложные здания.", 330, wood=35),
    barracks=Price("Казармы", 0, 0, 32, "Добавляют шесть мест в личной армии.", 360, wood=48, gold=28),
    tower=Price("Сторожевая вышка", 18, 0, 22, "Обзор до 15 клеток, прикрытие до 6. Хребты закрывают обзор.",
                220, reach=6, force=5, cooldown=2.2, sight=15, wood=32),
    port=Price("Порт", 0, 0, 30, "Нужен берег моря. Принимает один транспортный корабль.", 345, wood=55),
    ship=Price("Транспортный корабль", 0, 0, 26, "До восьми пассажиров. Нефть не расходуется.", wood=42),
    gemcraft=Price("Обработка кристаллов", 35, 0, 32, "Открывает добычу и обмен кристаллов.", wood=21),
    goldcraft=Price("Золотодобыча", 48, 0, 42, "Открывает добычу и обмен золота.", wood=28),
)
# Keep prices and population of the original tutorial and v1–v4 saves.
MODERN_PRODUCTS = {
    **PRODUCTS,
    "worker": replace(PRODUCTS["worker"], pop=0),
    "depot": replace(PRODUCTS["depot"], label="Полевой склад", ore=0, crystal=0, wood=28,
                     description="Сокращает путь доставки. Можно строить вне зоны штаба."),
    "factory": replace(PRODUCTS["factory"], crystal=0, wood=35),
    "hq": replace(PRODUCTS["hq"], crystal=0, wood=85,
                  description="Принимает добычу, обучает рабочих. Первый штаб даёт восемь мест в армии."),
    "guard": replace(PRODUCTS["guard"], crystal=0),
    "runner": replace(PRODUCTS["runner"], crystal=0),
    "scout": replace(PRODUCTS["scout"], crystal=0),
    "heavy": replace(PRODUCTS["heavy"], gold=21, pop=3),
    "shooter": replace(PRODUCTS["shooter"], description="С 5:00 на своём посту после обработки кристаллов."),
    "lab": replace(PRODUCTS["lab"], wood=21),
    "well": replace(PRODUCTS["well"], wood=28),
    "academy": replace(PRODUCTS["academy"], wood=28),
    "armor": replace(PRODUCTS["armor"], gold=14),
    "power": replace(PRODUCTS["power"], gold=21),
    "reach2": replace(PRODUCTS["reach2"], gold=21),
}

# Keep pre-industry wallets and cancellation refunds on their original tariff.
# Replace only the named costs; population, gold, duration and unit stats are shared.
INDUSTRY_PRODUCTS = {
    **MODERN_PRODUCTS,
    "hq": replace(MODERN_PRODUCTS["hq"], ore=120, crystal=42, wood=119,
                  description=f"Новый штаб вне зоны стройки: {ANNEX_HP} прочности, сила {ANNEX_FORCE} до укрепления."),
    "charter": replace(PRODUCTS["charter"], ore=35, crystal=28, wood=35),
    "guard": replace(MODERN_PRODUCTS["guard"], ore=30, wood=7),
    "runner": replace(MODERN_PRODUCTS["runner"], ore=24, wood=6),
    "scout": replace(MODERN_PRODUCTS["scout"], ore=16, wood=4),
    "medic": replace(MODERN_PRODUCTS["medic"], ore=24, crystal=28, wood=7),
    "heavy": replace(MODERN_PRODUCTS["heavy"], ore=48, crystal=42, wood=14),
    "lab": replace(MODERN_PRODUCTS["lab"], ore=40, crystal=35, wood=35),
    "academy": replace(MODERN_PRODUCTS["academy"], ore=35, crystal=28, wood=42),
    "well": replace(MODERN_PRODUCTS["well"], ore=45, crystal=28, wood=42),
    "station": replace(MODERN_PRODUCTS["station"], ore=25, crystal=20, wood=21),
    "airfield": replace(MODERN_PRODUCTS["airfield"], ore=40, crystal=32, wood=42),
    "silo": replace(MODERN_PRODUCTS["silo"], ore=60, crystal=45, wood=49),
    "platform": replace(MODERN_PRODUCTS["platform"], ore=55, crystal=36, wood=42),
    "tools": replace(MODERN_PRODUCTS["tools"], ore=28, crystal=28, wood=14),
    "armor": replace(MODERN_PRODUCTS["armor"], ore=45, crystal=56),
    "power": replace(MODERN_PRODUCTS["power"], ore=48, crystal=63),
    "drilling": replace(MODERN_PRODUCTS["drilling"], ore=25, crystal=28),
    "coordination": replace(MODERN_PRODUCTS["coordination"], ore=38, crystal=49),
}

NAMES = {"reactor": "Реактор", "cedar": "Кедр", "granite": "Гранит", "amber": "Янтарь",
         "echo": "Эхо", "swift": "Стриж",
         "spark": "Искра", "bastion": "Бастион", "kite": "Коршун", "forge": "Кузнец", "human": "Игрок"}
DOCTRINES = {
    "echo": "Предпочитаю поддержку на спорных клетках, но сначала проверю запасы и сохраню рабочих",
    "swift": "Сравниваю сухопутный путь с высадкой; на коротких маршрутах оставляю отряд на земле",
    "reactor": "Коплю золото и нефть для поздней ветки. При угрозе штабу отложу исследования ради защиты",
    "cedar": "Охотнее расширяю базу и запас мест; если пост спорный, не оставлю центр без разведки",
    "granite": "Иду к кристаллам и посту за стрелками. Потеряю пост — перейду на стражей",
    "amber": "Развиваю золотодобычу и нанимаю титанов. Если жила недоступна, соберу дешёвый отряд",
    "spark": "Ранний натиск оставляет мало защиты. При угрозе вернусь к штабу",
    "bastion": "Укрепляюсь, теряя темп. При численном перевесе выдвинусь",
    "kite": "Разведчики видят далеко, но уязвимы. Встречу заслон — сменю проход",
    "forge": "Ставлю склады и медленно наращиваю силы. После потерь восстановлю хозяйство",
}
MATERIALS = {"ore": "Железо", "crystal": "Кристаллы", "wood": "Древесина", "gold": "Золото", "oil": "Нефть"}
ORDERS = {
    "move": "Движение",
    "advance": "Движение с атакой",
    "hold": "Удержание",
    "gather": "Добыча",
    "mine": "На производстве",
    "repair": "Ремонт",
    "build": "Строительство",
    "patrol": "Патруль",
    "focus": "Атака",
    "deliver": "Доставка",
}


@lru_cache(maxsize=32)
def campaign_products(uses, industry=False):
    catalog = INDUSTRY_PRODUCTS if industry else MODERN_PRODUCTS
    prices = catalog.copy()
    for kind in LATE_CHARGES:
        base = catalog[kind]
        extra = {key: getattr(base, key) + step * uses for key, step in SUN_STEP.items()}
        prices[kind] = replace(base, pop=SUN_SLOTS, **extra)
    return prices


def rules():
    return dict(
        products={name: vars(item) for name, item in PRODUCTS.items()},
        campaign=dict(requires=CAMPAIGN_NEEDS, support=SUPPORT, upkeep=UPKEEP,
                      period=UPKEEP_PERIOD, unpaid=UNPAID_PERCENT, income=[HQ_ORE, HQ_WOOD, HQ_PERIOD]),
        industryProducts={name: vars(item) for name, item in INDUSTRY_PRODUCTS.items()},
        mine=dict(period=MINE_PERIOD, yieldPerWorker=MINE_YIELD, outputs=WORKS),
        modernProducts={name: vars(item) for name, item in MODERN_PRODUCTS.items()},
        supply=SUPPLY,
        modernSupply=dict(MODERN_SUPPLY, hq=BASE_SLOTS),
        shipping=SHIPPING,
        yardRequired=YARD_REQUIRED,
        mining=MINING,
        maxQueue=MAX_QUEUE,
        maxPop=MAX_POP,
        refund=REFUND,
        barter=BARTER,
        tech=TECH,
        air=AIR,
        charges=CHARGES,
        areas=AREAS,
        market=dict(hire=HIRE_SECONDS, legacyHire=LEGACY_HIRE, offers=MODERN_OFFERS, radius=POST_RADIUS, capture=CAPTURE_SECONDS, wait=EXCHANGE_SECONDS),
    )
