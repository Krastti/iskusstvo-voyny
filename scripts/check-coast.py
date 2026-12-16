"""Chromium check for a controlled *local* coastal position. Use a disposable SQLite only.

Run --prepare with the backend Python and no running server. Then start the game on that
SQLite and use the same directory without --prepare with the Playwright Python.
The coastal HQ, prerequisites, unit positions, wood balance and ×1 are preset.
"""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
NAME = "Тест берега"


def prepare(out):
    sys.path.insert(0, str(ROOT / "backend"))
    from app.simulation import Game
    from app.shipping import coast, landings, sea_route
    from app.storage import Store

    database = out / "coast.sqlite3"
    if database.exists():
        raise FileExistsError("Use a new empty directory for a new test")
    game = Game(dict(layout="pairs", seed=9))
    geo = game.geo
    # This fixture starts with a completed outpost. Building the annex itself
    # from a second worker is covered by the industry tests.
    home = game.board.homes[0]
    dock, annex = next((p, q) for p in geo.around(home, 64)
                       if coast(game, p) and p not in game.blocks and geo.preserves_access(p, game.blocks)
                       and sum(c not in game.blocks for c in geo.adj[p]) >= 2
                       for q in geo.around(p, 3) if 4 <= geo.square_distance(q, p) <= 9
                       and q not in game.blocks and q not in game.board.bridges
                       and geo.preserves_access(q, game.blocks | {p}))
    game.teams[0].upgrades.extend(("gemcraft", "charter"))
    game.spawn("hq", 0, annex)
    game.speed = 1
    # Put the worker selected by the idle-worker button at the free shoreline.
    # Otherwise this controlled cluster can trap the builder behind its own passengers.
    group = sorted((u for u in game.own(0) if u.unit), key=lambda u: (u.kind != "worker", u.id))
    for index, u in enumerate(group):
        plots = geo.adj[dock] if not index else geo.around(dock, 5)
        u.pos = next(p for p in plots if p != dock and p not in game.blocks
                     and p not in {a.pos for a in game.actors.values()}
                     and geo.route(p, dock, game.blocks, adjacent=True) is not None)
    game.teams[0].wood = 250
    dest = next(p for p in geo.around(dock, 45) if geo.dist(dock, p) >= 40 and coast(game, p)
                and landings(game, p, game.blocks, 2) and len(sea_route(geo, game.sea, dock, p)) >= 45)
    game.observe()
    store = Store(database)
    store.save(game, "port-ui", NAME)
    store.close()
    (out / "port-ui.json").write_text(json.dumps([geo.point(dock), geo.point(dest)]))
    print("SQLITE_PATH:", database)


def verify(browser, out):
    checks = runpy.run_path(str(ROOT / "scripts/browser-check.py"))
    player = runpy.run_path(str(ROOT / "scripts/aviation-browser.py"))["Player"](browser, out)
    page = player.page
    dock, dest = json.loads((out / "port-ui.json").read_text())
    checks["load"](page, NAME)
    game_size = page.evaluate("meter.size")

    def tile(pos):
        mini = page.locator("#mini").bounding_box()
        page.mouse.click(mini["x"]+(pos[0]+.5)*mini["width"]/game_size, mini["y"]+(pos[1]+.5)*mini["height"]/game_size)
        # A new frame refreshes meter.home; the camera is now at the dock, not the HQ.
        checks["field_click"](page, *pos, center=pos)

    assert page.evaluate("document.querySelector('.hud').getBoundingClientRect().right") <= 1366
    assert page.locator(".army-limit").is_visible()
    player.click(".topbar [data-ui=idle]")
    player.click("[data-ui=projects]")
    player.click("#pause")
    player.click("[data-product=port]")
    tile(dock)
    player.wait("board.entities.some(e=>e.side===0 && e.kind==='port')")
    player.speed(4)
    player.done("port")
    tile(dock)
    player.click("[data-product=ship]")
    player.wait("board.entities.some(e=>e.side===0 && e.kind==='port' && e.shipReady)")
    player.speed(1)
    for _ in range(2):
        page.locator("[data-passenger]:not([aria-pressed=true])").first.click()
    player.click("[data-ability=sail]")
    tile(dest)
    player.wait("board.teams[0].ship?.passengers.length===2")
    ids = page.evaluate("board.teams[0].ship.passengers.map(u=>u.id)")
    assert page.evaluate("board.teams[0].oil") == 0
    player.save("Рейс с пассажирами")
    player.load("Рейс с пассажирами")
    assert page.evaluate("board.teams[0].ship.passengers.map(u=>u.id)") == ids
    player.speed(4)
    player.click("#pause")
    player.wait("board.teams[0].ship?.returning && board.teams[0].ship.passengers.length===0")
    assert page.evaluate("ids=>ids.every(id=>board.entities.some(e=>e.id===id))", ids)
    player.wait("!board.teams[0].ship && board.entities.some(e=>e.side===0 && e.kind==='port' && e.shipReady)")
    assert not player.errors, player.errors
    print("Chromium: port, ship, SQLite with two passengers, landing and return without oil OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    if args.prepare:
        prepare(args.directory.resolve())
    else:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
                                         args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            verify(browser, args.directory.resolve())
            browser.close()
