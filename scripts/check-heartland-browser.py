"""Public Chromium clicks against a disposable SQLite created by check-heartland.py."""
import argparse
import json
import os
from pathlib import Path
import runpy

from playwright.sync_api import sync_playwright


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("phase", choices=("save", "load", "duel", "modes"))
parser.add_argument("snapshot", type=Path)
parser.add_argument("--url", default="http://127.0.0.1:8080")
args = parser.parse_args()
checks = runpy.run_path(str(Path(__file__).with_name("browser-check.py")))
name = "Архипелаг · перезапуск"
with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.getenv("CHROMIUM_PATH"),
        args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"],
    )
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    page.set_default_timeout(25000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(checks["METERS"].replace("meter.tick = msg.tick;", "window.board=msg;meter.tick=msg.tick;"))
    page.goto(args.url)
    click = lambda selector: page.locator(selector).first.click()
    wait = page.wait_for_function
    read = page.evaluate

    def snapshot():
        return read("""([board.tick,board.homes,board.alliances,board.teams[0],board.fog,
                         board.entities,board.options,board.sea,board.walls,board.biomes])""")

    try:
        if args.phase == "save":
            checks["load"](page, "Рубеж · PR 5")
            assert read("board.generator===4 && board.size===80 && !board.teams[0].modern")
            tick = read("board.tick")
            click("#pause")
            wait("t=>meter.tick>t", arg=tick)
            checks["leave"](page)
            print("Continued the PR #5 save in Chromium, initial tick", tick, flush=True)
            x, y = checks["start"](page, "pairs")
            assert read("board.generator===5 && board.sea.length>0 && meter.visible===1")
            click(".topbar [data-ui=idle]")
            click("[data-product=yard]")
            checks["field_click"](page, x-3, y)
            wait("board.entities.some(e=>e.kind==='yard' && e.progress<1)")
            click("#pause")
            wait("meter.paused")
            args.snapshot.write_text(json.dumps(snapshot()))
            click("[data-ui=gameMenu]")
            click("[data-ui=save]")
            page.get_by_role("textbox", name="Название").fill(name)
            page.get_by_role("button", name="Сохранить").click()
            page.locator("dialog").wait_for(state="hidden")
            print("Saved a manual 2×2×2×2 match with a yard under construction", flush=True)
        elif args.phase == "load":
            checks["load"](page, name)
            assert snapshot() == json.loads(args.snapshot.read_text())
            page.locator("#speed").select_option("4")
            click("#pause")
            wait("meter.yard")
            x, y = read("meter.home")
            checks["field_click"](page, x-3, y)
            click("[data-product=gemcraft]")
            wait("meter.research.includes('gemcraft')")
            assert all(m["ok"] for m in read("meter.replies").values())
            print("Same map, fog, teams, actors and queue; study completed after a process restart", flush=True)
        elif args.phase == "duel":
            checks["verify_player"](page)
        else:
            for layout in ("eight", "pairs"):
                checks["start"](page, layout, watch=True)
                page.locator("#speed").select_option("4")
                wait("board.delta && board.speed===4")
                assert page.locator("#observer .observer-side").count() == 8
                click("#pause")
                wait("meter.paused")
                checks["leave"](page)
            print("Both eight-player spectator formats served incremental frames", flush=True)
        assert not errors, errors
    except Exception:
        page.screenshot(path=args.snapshot.with_suffix(".png"))
        print(page.locator("body").inner_text()[:1000], flush=True)
        raise
    finally:
        browser.close()
