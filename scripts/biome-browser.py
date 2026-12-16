"""Opt-in Chromium checks for a disposable server. Never run against player saves."""

import argparse
import json
import os
from pathlib import Path
import runpy
import sys

here = Path(__file__).resolve().parent
FLIGHT = "Проверка рейса"
SETUP = "Учебный аэродром"


def fixtures(path):
    if path.exists():
        raise FileExistsError("Specify a fresh temporary path")
    sys.path.insert(0, str(here.parent / "backend"))
    from app.simulation import Game
    from app.storage import Store

    # A training position, not a claim of progression through normal production.
    g = Game(dict(layout="duel", map="frontier", seed=42))
    h = g.board.homes[0]
    for kind, dx, dy in (("airfield",-2,0), ("academy",-2,-2), ("station",0,2), ("silo",-2,2)):
        site = h + dx + dy * g.board.size
        assert site not in g.blocks and not any(u.pos == site for u in g.actors.values())
        g.spawn(kind, 0, site)
    g.tick = g.truce_until
    g.own(0)[1].pos = g.board.post + 1
    g.teams[0].ore, g.teams[0].crystal = 500, 300
    g.teams[0].wood, g.teams[0].oil = 90, 80
    g.teams[0].upgrades = ["standard", "disrupt", "nova"]
    g.observe()
    db = Store(str(path))
    try:
        db.save(g, "training", name=SETUP)
    finally:
        db.close()


def browser(phase, path):
    from playwright.sync_api import sync_playwright

    check = runpy.run_path(str(here / "browser-check.py"))
    with sync_playwright() as driver:
        b = driver.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"],
        )
        page = b.new_page(viewport={"width": 1366, "height": 768})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.add_init_script(check["METERS"].replace("meter.tick = msg.tick;", "window.board = msg; meter.tick = msg.tick;"))
        page.goto("http://127.0.0.1:8080")
        page.set_default_timeout(10000)
        if phase == "photos":
            check["start"](page, "duel", True)
            page.locator("#pause").click()
            page.wait_for_function("meter.paused")
            page.locator(".events summary").click()
            mini = page.locator("#mini").bounding_box()
            path.mkdir(exist_ok=True)
            for name, x, y in (("forest",19,110), ("desert",101,21), ("trading-post", 62,66)):
                if name == "trading-post":
                    page.locator("[data-ui=post]").click()
                    page.mouse.move(650, 50)
                    for _ in range(3):
                        page.mouse.move(600, 340)
                        page.mouse.wheel(0,-110)
                        page.wait_for_timeout(80)
                    page.mouse.move(650, 50)
                else:
                    page.mouse.click(mini["x"] + x + .5, mini["y"] + y + .5)
                if name == "forest":
                    page.mouse.move(600, 340)
                    page.mouse.wheel(0, -100)
                    page.mouse.move(650, 50)
                if name == "desert":
                    page.mouse.move(600, 340)
                    page.mouse.wheel(0, 100)
                    page.mouse.move(650, 50)
                page.wait_for_timeout(500)
                page.screenshot(path=path/f"{name}.jpg", quality=88)
            print("Forest, cactus grove and post captures, seed 42", flush=True)
        elif phase == "legacy":
            check["load"](page, "Старый Рубеж")
            assert page.evaluate("board.generator===2 && !board.post && !board.biomes && board.teams[0].oil===0")
            assert not page.locator("#economy .oil").count()
            tick = page.evaluate("board.tick")
            page.locator("#pause").click()
            page.wait_for_function("t=>board.tick>t", arg=tick)
            print("Continued legacy v2 map, no retroactive post or oil", flush=True)
        elif phase == "save":
            check["load"](page, SETUP)
            x, y = page.evaluate("meter.home")
            page.locator("#pause").click()
            page.wait_for_function("!meter.paused")
            page.locator(".topbar [data-ui=idle]").click()
            page.locator("[data-ui=projects]").click()
            check["check_hud"](page)
            assert page.locator("[data-product=well]").is_disabled()
            page.locator("[data-ui=home]").last.click()
            check["field_click"](page, x-2,y-2)
            page.locator("[data-product=drilling]").click()
            page.wait_for_function("board.entities.some(e=>e.kind==='academy' && e.queue.length===1)")
            check["field_click"](page, x,y+2)
            page.locator("[data-ability=drone]").click()
            check["field_click"](page, x+5,y)
            page.wait_for_function("board.teams[0].drone && board.teams[0].oil===76")
            check["field_click"](page, x-2,y)
            page.locator("[data-passenger]").first.click()
            page.locator("[data-passenger]").nth(1).click()
            page.locator("[data-ability=transport]").click()
            check["field_click"](page, x+4,y)
            page.wait_for_function("board.teams[0].flight && board.teams[0].oil===68")
            page.locator("#pause").click()
            page.wait_for_function("meter.paused")
            assert "На борту" in page.locator("#orders").inner_text()
            path.write_text(json.dumps(page.evaluate("[board.tick,board.teams[0].flight]")))
            page.locator("[data-ui=gameMenu]").click()
            page.locator("[data-ui=save]").click()
            page.get_by_role("textbox", name="Название").fill(FLIGHT)
            page.get_by_role("button", name="Сохранить").click()
            page.locator("dialog").wait_for(state="hidden")
            print("Saved active survey, research and two passengers", flush=True)
        elif phase == "load":
            check["load"](page, FLIGHT)
            tick, flight = json.loads(path.read_text())
            assert page.evaluate("[board.tick,board.teams[0].flight]") == [tick,flight]
            assert page.evaluate("board.teams[0].oil===68 && !!board.teams[0].drone")
            x,y = page.evaluate("meter.home")
            page.locator("#speed").select_option("4")
            page.locator("#pause").click()
            page.wait_for_function("!meter.paused && !board.teams[0].flight")
            for u in flight["passengers"]:
                assert page.evaluate("id=>board.entities.filter(e=>e.id===id).length", u["id"]) == 1
            check["field_click"](page,x-2,y+2)
            page.locator("[data-product=sun]").click()
            page.wait_for_function("board.teams[0].oil===26")
            page.wait_for_function("board.post.ours")
            page.locator("[data-ui=post]").click()
            page.locator("[data-exchange=gold]").click()
            page.wait_for_function("board.teams[0].gold===7")
            assert page.locator("[data-exchange=ore]").is_disabled()
            page.locator("[data-ui=post]").click()
            page.locator("[data-ui=home]").last.click()
            page.wait_for_function("board.entities.some(e=>e.charge==='sun')",timeout=35000)
            assert "drilling" in page.evaluate("board.teams[0].upgrades")
            check["field_click"](page,x-2,y+2)
            page.locator("[data-ability=activate]").click()
            check["field_click"](page,x+4,y)
            page.wait_for_function("board.effects.some(e=>e.kind==='sun')")
            assert "Ядерный заряд" in page.locator("#alerts").inner_text()
            page.wait_for_function("!board.effects.length")
            assert page.evaluate("board.teams[0].oil===26")
            assert all(ack["ok"] for ack in page.evaluate("Object.values(meter.replies)"))
            print("Restored, landed once, traded, research finished, warning counted down at ×4",flush=True)
        assert not errors, errors
        b.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["fixtures","save","load","photos","legacy"])
    parser.add_argument("path", type=Path, help="Fresh DB, temporary flight record or screenshot directory")
    args = parser.parse_args()
    if args.phase == "fixtures":
        fixtures(args.path)
    else:
        browser(args.phase,args.path)
