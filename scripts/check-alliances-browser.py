"""Black-box checks at 1366x768; use a temporary SQLite and the production client."""
import argparse
import os
from pathlib import Path
import runpy
import traceback
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("out", type=Path)
parser.add_argument("--url", default="http://127.0.0.1:8080")
parser.add_argument("--legacy", action="store_true", help="Include a local-6 slot named «До обновления»")
parser.add_argument("--battle", action="store_true", help="Watch a normal duel through the first use of support")
args = parser.parse_args()
assert urlsplit(args.url).hostname in ("127.0.0.1", "localhost")
args.out.mkdir(exist_ok=True, parents=True)
checks = runpy.run_path(str(Path(__file__).with_name("browser-check.py")))

# Record only public observations: the normal wire stream and labels actually drawn.
METERS = checks["METERS"].replace("meter.tick = msg.tick;", """
if (!msg.delta) window.board = msg;
else window.board = {...msg, fog:board.fog};
meter.effects ??= {};
for (const f of msg.flashes ?? []) meter.effects[f.kind] ??= f.tick / msg.hz;
meter.tick = msg.tick;""") + """
window.labels = [];
const text = CanvasRenderingContext2D.prototype.fillText;
CanvasRenderingContext2D.prototype.fillText = function(...args) {
  if (this.canvas.id === "standards") {
    if(args[0]==="КАРТА АЛЬЯНСОВ") window.labels = [];
    labels.push(args[0]);
  }
  return text.apply(this,args);
};
"""


def examine(page, case):
    read, wait = page.evaluate, page.wait_for_function
    click = lambda sel: page.locator(sel).first.click()

    def photo(name):
        page.screenshot(path=str(args.out / (name + ".jpg")), type="jpeg", quality=92)

    def verify_chart(mode, watch, count):
        if watch:
            click("[data-ui=watch]")
            page.locator("[name=layout]").select_option(mode)
            page.locator("input[name=seed]").fill("42")
            page.get_by_role("button", name="Начать матч").click()
            page.locator("#battle").wait_for()
            wait("l=>meter.layout===l && meter.tick>0", arg=mode)
            assert read("new Set(board.options.profiles).size") == count
        else:
            x, y = checks["start"](page, mode, watch)
        click("#pause")
        wait("meter.paused")
        assert read("board.limit/board.hz") == (3600 if count == 8 else 1800)
        if watch:
            assert read("!board.fog.includes('0') && board.entities.filter(e=>e.kind==='hq').length") == count
        else:
            assert read("board.homes.slice(1).every(p=>p[0]===-1 && p[1]===-1)")
            assert read("board.entities.filter(e=>e.kind==='hq').length===1 && board.fog.includes('0')")
            assert read("board.heart.length===0 && board.remembered.length===0")
        area = page.locator("#battle").bounding_box()
        cx, cy = area["x"]+area["width"]/2, area["y"]+area["height"]/2
        page.mouse.move(cx, cy)
        wait("document.getElementById('standards').width > 301")
        checks["check_hud"](page)
        if not watch:
            photo("headquarters")
            click(".topbar [data-ui=idle]")
            assert page.locator("[data-product=hq]").is_disabled()
            assert "Новые штабы" in page.locator("[data-product=hq]").inner_text()
            click("[data-product=yard]")
            page.mouse.move(cx+48, cy+15)
            photo("build-zone")
            page.keyboard.press("Escape")
        page.mouse.move(cx, cy)
        page.wait_for_timeout(120)
        original = page.locator("#cursorCell").inner_text()
        for _ in range(24):
            if read("document.querySelector('.field.overview')!==null"):
                break
            page.mouse.wheel(0, 170)
            page.wait_for_timeout(70)
        wait("document.querySelector('.field.overview') && labels.includes('КАРТА АЛЬЯНСОВ')")
        assert {"pairs":"СОЮЗЫ", "duel":"ДУЭЛЬ", "ffa":"КАЖДЫЙ ЗА СЕБЯ"}[mode] in read("labels")
        assert read("new Set(board.alliances).size") == (4 if mode == "pairs" else count)
        photo(mode+"-chart")
        print(mode, "chart opened", flush=True)
        page.mouse.wheel(0,-120)
        wait("!document.querySelector('.field.overview') && document.querySelector('#standards').ariaLabel==='Знамёна штабов'")
        page.mouse.move(cx,cy)
        page.wait_for_timeout(150)
        print(mode,"after zoom", page.locator("#cursorCell").inner_text(), original, flush=True)
        assert page.locator("#cursorCell").inner_text() == original, "The camera jumped at the zoom boundary"
        if watch:
            click("[data-ui=aiLog]")
            assert page.locator(".log-generals .blazon").count() == count
            assert page.locator("dialog .event-seal").count() >= count
            if count == 8:
                photo("journal")
            click("dialog [data-ui=close]")
        if not watch:
            click("#pause")
            wait("!meter.paused")
            page.locator("#speed").select_option("4")
            wait("meter.speed===4")
            click(".topbar [data-ui=idle]")
            click("[data-product=yard]")
            # Recenter through the public minimap without changing the order.
            mini = page.locator("#mini").bounding_box()
            page.mouse.click(mini["x"]+(x+.5)*mini["width"]/80,mini["y"]+(y+.5)*mini["height"]/80)
            checks["field_click"](page,x-3,y,scale=80*.39/1.12)
            wait("board.entities.some(e=>e.kind==='yard')")
            assert read("Object.values(meter.replies).every(ack=>ack.ok)")
            click("#pause")
            wait("meter.paused")
            tick = read("meter.tick")
            page.reload()
            wait("meter.paused && window.board && board.entities.some(e=>e.kind==='yard')")
            assert read("meter.tick") == tick
        print(mode, "watch" if watch else "play", "OK", flush=True)
        checks["leave"](page)

    if case == "battle":
        # Ordinary public match, no clock manipulation or artificial budgets.
        checks["start"](page, "duel", True)
        page.locator("#speed").select_option("4")
        click("[data-ui=post]")
        click("[data-ui=post]")
        page.mouse.move(685, 308)
        wait("meter.speed===4 && board.tick>154*board.hz", timeout=120000)
        page.locator("#speed").select_option("1")
        wait("board.flashes.some(f=>['melee','ranged'].includes(f.kind))")
        page.keyboard.press("Space")
        wait("meter.paused")
        photo("contact")
        print("Duel, first contact:", read("meter.effects"), flush=True)
        page.locator("#speed").select_option("4")
        click("#pause")
        wait("meter.speed===4 && !meter.paused")
        wait("meter.effects.support>0", timeout=210000)
        click("#pause")
        wait("meter.paused")
        assert read("meter.effects.fall>0")
        assert read("board.teams.some(t=>t.marks.length>0)")
        checks["check_hud"](page)
        print("Duel, public animations:", read("meter.effects"), flush=True)
        photo("midgame")
        checks["leave"](page)
    elif case == 'legacy':
        checks["load"](page, "До обновления")
        assert read("board.generator===5 && !board.teams[0].campaign && board.limit===board.hz*1800")
        click("#pause")
        wait("t=>meter.tick>t", arg=read("meter.tick"))
        checks["leave"](page)
        print("local-6 continued", flush=True)

    else:
        verify_chart(*case)


def run(pw, case):
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
                                 args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"])
    page = browser.new_page(viewport={"width":1366,"height":768})
    page.set_default_timeout(60000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if "Shader Error" in m.text else None)

    def verify_local(request):
        if urlsplit(request.url).hostname not in (None, "127.0.0.1", "localhost"):
            errors.append("Unexpected remote request")

    page.on("request", verify_local)
    page.on("websocket", verify_local)
    page.on("crash", lambda _: print("Page crashed", flush=True))
    page.add_init_script(METERS)
    page.goto(args.url)
    try:
        examine(page, case)
        assert not errors, errors
        print("Chromium", browser.version, "no page errors")
    except Exception:
        traceback.print_exc()
        print("Errors:", errors, flush=True)
        raise
    finally:
        browser.close()


with sync_playwright() as pw:
    if args.legacy:
        run(pw, 'legacy')
    if args.battle:
        run(pw, "battle")
    for case in [('pairs', True, 8), ('duel', False, 2), ('ffa', True, 4)]:
        run(pw, case)
