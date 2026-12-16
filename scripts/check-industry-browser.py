"""Verify a staffed mine in an ordinary local match, without altering a game or the clock."""
import argparse
import os
from pathlib import Path
import runpy
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def exercise(page, checks, out):
    read, wait = page.evaluate, page.wait_for_function

    def click(selector):
        page.locator(selector).first.click()

    def tile(x, y, button="left"):
        checks["field_click"](page, x, y, button)

    def gather(kind):
        click(".topbar [data-ui=idle]")
        tile(*read(f"meter.deposits.{kind}.pos"), "right")
        wait("board.entities.some(e=>e.side===0 && e.order==='Добыча')")

    x, y = checks["start"](page, "duel")
    assert read("board.teams[0].buildRadius") == 3
    page.locator("#speed").select_option("4")
    wait("meter.speed===4")
    gather("wood")
    click(".topbar [data-ui=idle]")
    click("[data-product=yard]")
    tile(x-4, y)
    wait("document.getElementById('toast').textContent.includes('Вне зоны стройки')")
    assert not read("board.entities.some(e=>e.kind==='yard')")
    tile(x-3, y)
    wait("meter.yard")
    tile(x-3, y)
    assert page.locator("[data-product=mining]").is_disabled()
    checks["check_hud"](page)
    click("[data-product=gemcraft]")
    wait("meter.research.includes('gemcraft')")
    gather("crystal")
    wait("board.teams[0].crystal>=24")
    tile(x-3, y)
    click("[data-product=mining]")
    wait("meter.research.includes('mining')")
    wait("board.teams[0].crystal>=14 && meter.timber>=42")
    click(".topbar [data-ui=idle]")
    click("[data-ui=projects]")
    click("[data-product=mine]")
    # A worker returning from a deposit may temporarily occupy a valid tile.
    for dx, dy in [(-2,2), (-2,-2), (2,2), (2,-2)]:
        mine = x+dx, y+dy
        tile(*mine)
        page.wait_for_timeout(600)
        if read("board.entities.some(e=>e.side===0 && e.kind==='mine')"):
            break
        if not read("document.querySelector('[data-product=mine].armed')!==null"):
            click("[data-product=mine]")
    wait("board.entities.some(e=>e.side===0 && e.kind==='mine' && e.progress===1)")
    tile(*mine)
    assert read("meter.mined") == 0
    click("[data-assign-miner]")
    wait("board.entities.some(e=>e.mineId && e.mineTicks>0)")
    wait("meter.mined>=3")
    click("#pause")
    wait("meter.paused")
    assert read("Object.values(meter.replies).every(r=>r.ok)")
    before = read("[meter.tick,meter.mined,board.entities.find(e=>e.mineId)]")
    assert before[1] % 3 == 0
    checks["check_hud"](page)
    page.screenshot(path=str(out / "mine.png"))
    page.reload()
    wait("window.board && meter.paused && board.entities.some(e=>e.mineId)")
    assert read("[meter.tick,meter.mined,board.entities.find(e=>e.mineId)]") == before
    tile(*mine)
    click("#pause")
    wait("!meter.paused")
    click("[data-release-miner]")
    wait("!board.entities.some(e=>e.mineId)")
    tick, ore = read("[meter.tick,meter.mined]")
    wait("t=>meter.tick>=t+9*board.hz", arg=tick)
    assert read("meter.mined") == ore and read("Object.values(meter.replies).every(r=>r.ok)")
    print(f"Seed 42: staffed mine +{ore} ore, reloaded tick {before[0]}, no additional yield after unassigning.", flush=True)
    tile(x-3, y)
    for level, radius in [(1,5), (2,8)]:
        click(f"[data-product=district{level}]")
        wait("r=>board.teams[0].buildRadius===r", arg=radius)
    click(".topbar [data-ui=idle]")
    click("[data-product=depot]")
    wait("document.getElementById('guide').textContent.includes('8 кл.')")
    # Prefer the exact cardinal border; allow for variable coasts and resources.
    spot = read("""(() => {
        const [x,y] = meter.home, size=board.size;
        for (const r of [8,7,6]) for (const [a,b] of [[x-r,y],[x,y-r],[x+r,y],[x,y+r]]) {
          const p=a+b*size;
          if (a>=0 && b>=0 && a<size && b<size && board.fog[p]==='2' &&
              !board.walls.includes(p) && !board.bridges.includes(p) &&
              !board.entities.some(e=>e.pos[0]===a && e.pos[1]===b)) return [a,b];
        }
    })()""")
    assert spot, "no free edge in this seed"
    page.screenshot(path=str(out / "district.png"))
    tile(*spot)
    wait("meter.finished")
    assert read("Object.values(meter.replies).every(r=>r.ok)")
    print(f"Radius 3 → 5 → 8: depot completed at {spot} from {[x,y]}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    args = parser.parse_args()
    assert urlsplit(args.url).hostname in ("127.0.0.1", "localhost")
    args.out.mkdir(exist_ok=True, parents=True)
    checks = runpy.run_path(str(Path(__file__).with_name("browser-check.py")))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
                                     args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width":1366, "height":768})
        page.set_default_timeout(45000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(checks["METERS"].replace("meter.tick = msg.tick;", "window.board=msg;meter.tick=msg.tick;"))
        page.goto(args.url)
        try:
            exercise(page, checks, args.out)
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(args.out / "failure.png"))
            print(errors, page.evaluate("({replies:meter.replies, tick:meter.tick, ore:meter.ore, wood:meter.timber})"))
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
