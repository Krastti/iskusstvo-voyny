"""One authoritative rulebook. Times in game seconds, four material wallets."""

from dataclasses import dataclass

VERSION = "local-3"
SIZE = 64
LIMIT = 30 * 60
MAX_POP = 100
MAX_QUEUE = 8
MAX_ORDERS = 12
REFUND = 0.75
INITIAL = (155, 55)
SUPPLY = {"hq": 12, "house": 8, "factory": 0, "depot": 0, "lab": 0}
DEPOSITS = ("ore", "crystal", "wood", "gold")
TREE_YIELDS, REGROW_SECONDS = 5, 90
TRUCE_SECONDS = 120
# Repeatable at a finished depot. Exchange never awards gathering points.
BARTER = {"wood": (21, "ore", 14), "gold": (14, "crystal", 10)}
UNITS = ("worker", "scout", "guard", "runner", "medic", "heavy")
BUILDINGS = tuple(SUPPLY)
UPGRADES = ("fortify", "tools", "armor", "power", "carpentry", "carts")
JOBS = {"hq": ("worker", "fortify", "carpentry", "carts"), "factory": UNITS[1:], "lab": UPGRADES[1:4]}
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
NAMES = {"spark": "Искра", "bastion": "Бастион", "kite": "Коршун", "forge": "Кузнец", "human": "Игрок"}
DOCTRINES = {
    "spark": "Ранний натиск оставляет мало защиты. При угрозе вернусь к штабу",
    "bastion": "Укрепляюсь, теряя темп. При численном перевесе выдвинусь",
    "kite": "Разведчики видят далеко, но уязвимы. Встречу заслон — сменю проход",
    "forge": "Ставлю склады и медленно наращиваю силы. После потерь восстановлю хозяйство",
}
MATERIALS = {"ore": "Железо", "crystal": "Кристаллы", "wood": "Древесина", "gold": "Золото"}
ORDERS = {
    "move": "Движение",
    "advance": "Движение с атакой",
    "hold": "Удержание",
    "gather": "Добыча",
    "repair": "Ремонт",
    "build": "Строительство",
    "patrol": "Патруль",
    "focus": "Атака",
    "deliver": "Доставка",
}


def rules():
    return dict(
        products={name: vars(item) for name, item in PRODUCTS.items()},
        supply=SUPPLY,
        maxQueue=MAX_QUEUE,
        maxPop=MAX_POP,
        refund=REFUND,
        barter=BARTER,
    )
