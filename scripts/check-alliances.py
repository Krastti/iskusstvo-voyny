"""Trace unmodified matches for a bounded observation period. No test economy, seeded scenarios or extra vision."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.simulation import Game
from app.storage import Store


def snapshot(game, path):
    store = Store(path)
    slot = store.save(game, "campaign", name="Контрольный перезапуск")
    store.close()
    store = Store(path)
    _, loaded = store.load(slot)
    store.close()
    assert loaded.dump() == game.dump()
    return loaded


def trace(seed, layout, profiles, path, seconds=3601):
    g = Game(dict(mode="watch", seed=seed, layout=layout, profiles=profiles, map="frontier"))
    actions = Counter()
    seen = set()
    log = []
    errors = Counter()
    orders = events = 0
    recovering = set()

    def note(label, side, detail=None, repeat=False):
        if not repeat and (label, side) in seen:
            return False
        seen.add((label, side))
        log.append([round((g.tick-1)/g.hz, 1), g.teams[side].profile, label, detail])
        return True

    while not g.result and g.tick < seconds * g.hz:
        g.step()
        save = False
        for item in g.log[orders:]:
            side, data = item["side"], item["data"]
            team = g.teams[side]
            if not item["ok"]:
                errors[team.profile + " " + data["action"] + ": " + item["message"]] += 1
                continue
            key = data.get("product") or data["action"]
            actions[key] += 1
            if key in ("drone", "platform", "coordination", "hq", "heavy", "shooter", "charter", "sail"):
                note(key, side)
            if key == "sun":
                price = team.prices["sun"]
                assert team.sun_reserved(g.own(side))
                save |= note(key, side, dict(uses=team.sun_uses, ore=price.ore, crystal=price.crystal, oil=price.oil,
                                             slots=price.pop, pop=team.capacity(g.own(side))), True)
            if key == "activate" and team.sun_uses:
                save |= note(key, side, dict(uses=team.sun_uses, ore=team.prices["sun"].ore), True)
            if key == "support":
                assert any(f["tick"] == item["tick"] and f["kind"] == key and f["side"] == side for f in g.flashes)
                assert any(t.drone and g.alliances[s] == g.alliances[side]
                           for s, t in enumerate(g.teams))
                save |= note(key, side, data["at"])
        orders = len(g.log)
        for event in g.events[events:]:
            side, text = event["side"], event["text"]
            if side < 0:
                continue
            for key in ("→ Борьба за центр", "→ Закрепление в центре", "→ Отход из центра",
                        "не хватает золота", "Содержание оплачено", "нанимаю первого рабочего",
                        "дрон подсветил", "прошу дрон", "Основан штаб"):
                if key.lower() in text.lower():
                    if note(key, side, text) and key in ("не хватает золота", "нанимаю первого рабочего"):
                        save = True
        events = len(g.events)
        for f in reversed(g.flashes):
            if f["tick"] < g.tick - 1:
                break
            if f["kind"] in ("melee", "ranged") and g.geo.dist(f["pos"], g.board.post) <= 17:
                note("contact", f["side"], g.geo.point(f["pos"]))
        if g.tick % g.hz == 0:
            for i, t in enumerate(g.teams):
                roster = g.own(i)
                bases = sum(u.kind == "hq" and not u.remaining for u in roster)
                workers = [u for u in roster if u.kind == "worker"]
                if not workers and bases and i not in recovering:
                    recovering.add(i)
                    save |= note("no workers", i, dict(ore=t.ore,wood=t.wood))
                if i in recovering and any(w.order.get("action") == "gather" for w in workers):
                    recovering.remove(i)
                    save |= note("working again", i)
                if bases > 1:
                    save |= note("second HQ", i)
        if save or g.tick == seconds * g.hz - 1:
            g = snapshot(g, path)
            actions["restart"] += 1
    return dict(seed=seed, layout=layout, profiles=[t.profile for t in g.teams], end=g.tick/g.hz,
                result=g.result, orders=orders, rejected=errors, actions=actions, journal=log,
                upgrades=[t.upgrades for t in g.teams])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("layout", choices=["duel", "teams", "ffa", "eight", "pairs"])
    p.add_argument("seed", type=int)
    p.add_argument("profiles", nargs="*")
    p.add_argument("--seconds", type=int, default=3601, help="Observation only; null result means still playing")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        result = trace(args.seed, args.layout, args.profiles or None, Path(work) / "probe.sqlite3", args.seconds)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if result["rejected"]:
            sys.exit(1)
