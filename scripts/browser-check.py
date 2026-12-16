"""Optional Playwright verification against an isolated local server, not a player's DB.

Generate temporary browser saves with measure.py --db <new path> --finals.
Run that database's backend with scripts/dev.sh or behind the normal same-port proxy.
"""

import argparse
import json
from math import sqrt
import os
import re
import statistics
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


# Count animation intervals with actual WebGL draws, not static menu frames.
# Measure the application's own command frames without generating any commands here.
METERS = """
window.meter = { frames: 0, times: [], replies: {}, tick:0, units:0, paused:true, notes:[], wind:0 };
// Read the actual biome AudioParams feeding the output, not the mixer formula.
const createGain = AudioContext.prototype.createGain;
const gains = [];
AudioContext.prototype.createGain = function(...args) {
  const node = createGain.apply(this, args);
  if(gains.length < 6) gains.push(node.gain);
  return node;
};
window.layers = () => gains.map(gain=>gain.value);
const newOsc = AudioContext.prototype.createOscillator;
AudioContext.prototype.createOscillator = function(...args) {
  const osc = newOsc.apply(this, args);
  const set = osc.frequency.setValueAtTime.bind(osc.frequency);
  osc.frequency.setValueAtTime = (value, at) => {meter.notes.push(value); return set(value,at);};
  return osc;
};
const startWind = AudioBufferSourceNode.prototype.start;
AudioBufferSourceNode.prototype.start = function(...args) {
  meter.wind++;
  return startWind.apply(this, args);
};
const sent = new Map(), gl = WebGL2RenderingContext.prototype;
let drew = false;
for(const kind of ["drawElements","drawElementsInstanced"]) {
  const original = gl[kind];
  gl[kind] = function(...args) {
    drew = true;
    return original.apply(this, args);
  };
}
requestAnimationFrame(function count() {
  if (drew) meter.frames++;
  drew = false;
  requestAnimationFrame(count);
});
const send = WebSocket.prototype.send;
WebSocket.prototype.send = function(raw) {
  if(this.url.endsWith('/api/ws')) {
    if(!this.counted) {
      this.counted = true;
      this.addEventListener('message', e => {
        const msg = JSON.parse(e.data);
        if(msg.type === 'state') {
          meter.tick = msg.tick; meter.paused = msg.paused;
          meter.home = msg.homes[0]; meter.size = msg.size; meter.layout = msg.options.layout;
          meter.visible = msg.teams.filter(Boolean).length; meter.result = msg.result;
          meter.alliances = msg.alliances; meter.mode = msg.options.mode;
          meter.profiles = msg.options.profiles; meter.homes = msg.homes;
          meter.yard = msg.entities.some(e=>e.side === 0 && e.kind === 'yard' && e.progress === 1);
          meter.finished = msg.entities.some(e=>e.side === 0 && e.kind === 'depot' && e.progress === 1);
          meter.units = msg.entities.filter(x => x.order === 'Патруль').length;
          meter.actors = msg.entities.filter(x => x.kind === 'worker').length;
          if (meter.moves) {
            for (const e of msg.entities) if (e.kind === 'worker') {
              const previous = meter.moves[e.id];
              const cell = e.pos[1]*msg.size + e.pos[0];
              if (previous === undefined) meter.moves[e.id] = cell;
              else if (previous !== cell) meter.moves[e.id] = -1;
            }
          }
          meter.ore = msg.teams[0].ore;
          meter.speed = msg.speed; meter.until = msg.truceUntil;
          meter.treasury = msg.teams[0].gold; meter.timber = msg.teams[0].wood;
          meter.research = msg.teams[0].upgrades;
          meter.crossings = msg.crossings;
          meter.lake = msg.lakes[Math.floor(msg.lakes.length / 2)];
          const [x,y] = meter.home;
          meter.deposits = {};
          for (const e of msg.entities) {
            if(e.side !== -1) continue;
            const d = Math.abs(e.pos[0]-x)+Math.abs(e.pos[1]-y);
            if(!meter.deposits[e.kind] || meter.deposits[e.kind].d>d) {
              meter.deposits[e.kind] = { d, pos:e.pos };
            }
          }
          meter.match = msg.match;
          meter.depot = msg.entities.some(e=>e.side === 0 && e.kind === 'depot');
          meter.mined = msg.teams[0].stats.ore;
          meter.queue = msg.entities.find(e=>e.side===0 && e.kind==='hq')?.queue.length;
        }
        if(msg.type === 'ack' && sent.has(msg.id)) {
          meter.times.push(performance.now()-sent.get(msg.id)); sent.delete(msg.id);
          meter.replies[msg.id] = msg;
        }
      });
    }
    const msg = JSON.parse(raw);
    if(msg.type === 'command') sent.set(msg.id, performance.now());
  }
  return send.call(this,raw);
};
"""


SCALE = 7.8


def field_click(page, x, y, button="left", scale=SCALE, *, center=None):
    """Project a tile centre onto the isometric ground; recover after keyboard focus changes."""
    rect = page.locator("#battle").bounding_box()
    tile = rect["height"] / (2 * scale)
    cx, cy = center if center is not None else page.evaluate("meter.home")
    px, py = rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2
    for _ in range(6):
        dx, dy = x - cx, y - cy
        px += (dx - dy) * tile / sqrt(2)
        py += (dx + dy) * tile / sqrt(6)
        page.mouse.move(px, py)
        cursor = page.locator("#cursorCell").inner_text()
        if cursor.endswith(f"{x} : {y}"):
            page.mouse.click(px, py, button=button)
            return
        coords = re.search(r"(\d+) : (\d+)$", cursor)
        if not coords:
            break
        cx, cy = int(coords[1]), int(coords[2])
    raise AssertionError((x, y, cursor))


def load(page, name):
    page.locator("[data-ui=load]").click()
    page.locator("[data-load]").filter(has_text=name).first.click()
    page.locator("#battle").wait_for()
    page.wait_for_function("meter.paused")


def leave(page, result=False):
    if not result:
        page.locator('[data-ui="gameMenu"]').click()
    page.locator('dialog [data-ui="leave"]').click()
    page.locator('[data-ui="leaveYes"]').click()
    page.locator('[data-ui="new"]').wait_for()


def settings(page):
    page.locator('[data-ui="settings"]').click()
    sliders = [page.locator(f'input[data-volume="{name}"]') for name in ("effects", "ambience")]
    for slider, value in zip(sliders, ("47", "13")):
        slider.fill(value)
    page.locator("#audioMute").check()
    page.reload()
    page.locator('[data-ui="settings"]').click()
    assert [s.input_value() for s in sliders] == ["47", "13"]
    assert page.locator("#audioMute").is_checked()
    page.locator("#audioMute").uncheck()
    page.locator('dialog [data-ui="close"]').click()


def start(page, layout, watch=False):
    page.locator("[data-ui=watch]" if watch else "[data-ui=new]").click()
    page.locator("[name=layout]").select_option(layout)
    page.locator("input[name=seed]").fill("42")
    if watch:
        page.locator("[name=profile0]").select_option("kite")
    page.locator("[name=opponent]").select_option("forge")
    page.get_by_role("button", name="Начать матч").click()
    page.locator("#battle").wait_for()
    expected = 2 if layout == "duel" else 8 if layout in ("eight", "pairs") else 4
    page.wait_for_function("l => meter.layout === l && meter.tick > 0", arg=layout)
    assert page.evaluate("meter.size") == {2:80, 4:128, 8:196}[expected]
    assert len(page.evaluate("meter.homes")) == expected
    assert page.evaluate("meter.visible") == (expected if watch else 1)
    assert page.evaluate("meter.alliances") == (
        [0, 1, 0, 1] if layout == "teams" else [0, 0, 1, 1, 2, 2, 3, 3] if layout == "pairs" else list(range(expected))
    )
    assert page.evaluate("meter.profiles[1]") == "forge"
    return page.evaluate("meter.home")


def check_hud(page):
    """The normal 1366×768 economy, selection and orders all fit without a scrollbar."""
    clipped = page.evaluate("""
        [...document.querySelectorAll('.game,.topbar,#economy,.hud section')].filter(e=>
          e.scrollHeight>e.clientHeight+1 || e.scrollWidth>e.clientWidth+1).map(e=>e.id || e.className)
    """)
    assert not clipped, clipped


def verify_water(page):
    """Visit a seed-42 bridge and lake through the UI, read the live water bus."""
    mini = page.locator("#mini").bounding_box()
    size, home, bridge, lake = page.evaluate(
        "[meter.size,meter.home,meter.crossings[3],meter.lake]"
    )
    assert size == 128 and bridge and lake

    def visit(x, y, near):
        page.mouse.click(mini["x"] + (x + .5) * mini["width"] / size,
                         mini["y"] + (y + .5) * mini["height"] / size)
        page.wait_for_function("layers()[4] > .70" if near else "layers()[4] < .25", timeout=8000)
        page.wait_for_timeout(600)
        return round(page.evaluate("layers()[4]"), 3)

    actual = [visit(*home, False)]
    for p in (bridge, lake):
        actual.extend((visit(p % size, p // size, True), visit(*home, False)))
    assert page.evaluate("layers()[1] > 0 && layers()[2] > 0 && layers()[3] > 0")
    page.locator("#pause").click()
    page.wait_for_function("meter.paused && layers()[1] < .001")
    print("Web Audio: home, bridge, home, lake, home:", actual, flush=True)


def verify_player(page):
    settings(page)
    x, y = start(page, "duel")
    page.locator(".topbar [data-ui=idle]").click()
    check_hud(page)
    # Ask for an unnecessary repair: the server must refuse with a different cue.
    field_click(page, x, y, "right")
    page.wait_for_function("meter.notes.includes(230)")
    assert any(not item["ok"] for item in page.evaluate("meter.replies").values())
    page.evaluate("meter.times=[];meter.replies={}")
    field_click(page, *page.evaluate("meter.deposits.ore.pos"), "right")
    page.locator("#speed").select_option("4")
    page.wait_for_function("meter.speed === 4 && meter.until === 1200")
    assert page.locator("#truce").is_visible()
    page.wait_for_function("meter.mined >= 7", timeout=20000)
    page.locator(".topbar [data-ui=idle]").click()
    page.locator("[data-product=depot]").click()
    field_click(page, x + 4, y + 1)
    page.wait_for_function("meter.depot")
    field_click(page, x + 2, y)
    assert page.locator("[data-order=advance]").is_disabled()
    page.keyboard.press("Control+1")
    field_click(page, x, y)
    check_hud(page)
    assert "Золотодобыча" in page.locator("[data-product=carts]").inner_text()
    page.locator("[data-product=worker]").click()
    page.wait_for_function("meter.queue===1")
    page.keyboard.press("1")
    assert "Страж" in page.locator("#inspect").inner_text()
    field_click(page, x + 5, y - 1, "right")
    page.wait_for_function("meter.times.length >= 4")
    assert all(m["ok"] for m in page.evaluate("meter.replies").values())
    assert page.evaluate("meter.wind >= 3 && [740,470,230,155].every(n=>meter.notes.includes(n))")
    page.keyboard.press("Space")
    page.wait_for_function("meter.paused")
    tick, match = page.evaluate("[meter.tick,meter.match]")
    page.locator("[data-ui=gameMenu]").click()
    page.locator("[data-ui=save]").click()
    page.get_by_role("textbox", name="Название").fill("Проверка браузера")
    page.get_by_role("button", name="Сохранить").click()
    page.locator("dialog").wait_for(state="hidden")
    page.reload()
    page.locator("#battle").wait_for()
    page.wait_for_function("meter.paused && meter.depot")
    assert [tick, match] == page.evaluate("[meter.tick,meter.match]")
    leave(page)
    load(page, "Проверка браузера")
    assert page.evaluate("meter.tick") == tick
    page.locator("[data-ui=pause]").click()
    page.wait_for_function("tick=>meter.tick>tick", arg=tick)
    page.wait_for_function("meter.finished && meter.notes.includes(523)", timeout=23000)
    # No resource may be acquired through the UI before its independent research.
    field_click(page, *page.evaluate("meter.deposits.gold.pos"))
    assert page.locator("[data-gather]").is_disabled()
    field_click(page, *page.evaluate("meter.deposits.wood.pos"))
    assert "Сборов осталось: 5 из 5" in page.locator("#inspect").inner_text()
    page.locator("[data-gather]").click()
    page.wait_for_function("meter.timber >= 63", timeout=25000)
    page.locator(".topbar [data-ui=idle]").click()
    page.locator("[data-product=yard]").click()
    field_click(page, x - 3, y)
    page.wait_for_function("meter.yard", timeout=25000)
    field_click(page, x - 3, y)
    page.locator("[data-product=goldcraft]").click()
    page.wait_for_function("meter.research.includes('goldcraft')", timeout=30000)
    field_click(page, *page.evaluate("meter.deposits.gold.pos"))
    assert "Запас в клетке" in page.locator("#inspect").inner_text()
    page.locator("[data-gather]").click()
    page.wait_for_function("meter.treasury >= 21 && meter.timber > 0", timeout=25000)
    page.locator(".info-panel [data-ui=home]").click()
    page.locator("[data-product=carts]").click()
    page.wait_for_function("meter.research.includes('carts')", timeout=25000)
    page.wait_for_function("meter.tick >= meter.until", timeout=35000)
    assert page.locator("#truce").is_hidden()
    assert all(m["ok"] for m in page.evaluate("meter.replies").values())
    page.locator("[data-ui=gameMenu]").click()
    page.locator("[data-ui=surrender]").click()
    page.locator("[data-ui=surrenderYes]").click()
    page.get_by_role("heading", name="Поражение").wait_for()
    assert page.evaluate("meter.notes.includes(294)")
    leave(page, True)
    print(
        "Manual duel, ×4, truce, iron/wood/gold, carts, production, sound, save, reload, surrender OK",
        flush=True,
    )


def verify_modes(page):
    for layout in ("ffa", "teams"):
        x, y = start(page, layout)
        page.evaluate("meter.times=[];meter.replies={}")
        field_click(page, x + 2, y)
        field_click(page, x + 4, y, "right")
        page.wait_for_function("meter.times.length >= 1")
        assert all(m["ok"] for m in page.evaluate("meter.replies").values())
        page.keyboard.press("Space")
        page.wait_for_function("meter.paused")
        before = page.evaluate("[meter.tick,meter.match,meter.homes,meter.alliances]")
        page.reload()
        page.wait_for_function("meter.paused && meter.match")
        assert before == page.evaluate("[meter.tick,meter.match,meter.homes,meter.alliances]")
        leave(page)
    for layout in ("duel", "ffa", "teams"):
        start(page, layout, True)
        check_hud(page)
        if layout == "teams":
            verify_water(page)
        page.locator("[data-ui=aiLog]").click()
        text = page.locator("dialog").inner_text()
        assert "Коршун" in text and "Кузнец" in text and "Разведка проходов" in text
        page.locator('dialog [data-ui="close"]').click()
        leave(page)
    # Visible contacts in the pinned A.6 state; a newly loaded game itself has no sound.
    page.evaluate("meter.notes=[]")
    page.locator("[data-ui=watch]").click()
    page.locator("[name=scenario]").select_option("6")
    page.get_by_role("button", name="Начать матч").click()
    page.wait_for_function("meter.size===64 && meter.notes.includes(175)", timeout=10000)
    leave(page)
    print("Three watch layouts, human FFA & teams, resume, journal, A.6 contact sound OK", flush=True)


def observer_finals(page):
    for layout in ("duel", "ffa", "teams"):
        load(page, f"Финиш {layout} 42")
        assert page.evaluate("meter.layout") == layout
        page.locator("#speed").select_option("4")
        page.locator('[data-ui="pause"]').click()
        page.wait_for_function("!!meter.result", timeout=18000)
        page.get_by_role("heading", name=re.compile("Победа|Ничья")).wait_for()
        print(layout, page.evaluate("meter.tick"), page.evaluate("meter.result"), flush=True)
        leave(page, True)


def verify_finals(page):
    for winner, headline in [(0, "Победа"), (1, "Поражение")]:
        load(page, f"Финиш {winner}")
        page.locator('[data-ui="pause"]').click()
        page.get_by_role("heading", name=headline, exact=True).wait_for(timeout=20000)
        assert "штаб" in page.locator("dialog").inner_text()
        print(headline, page.evaluate("meter.tick"), flush=True)
        leave(page, True)


def performance(page, count, duration, speed):
    load(page, f"Патруль {count}")
    x, y = page.evaluate("meter.home")
    assert page.evaluate("meter.size") == 128
    field_click(page, x, y)
    assert "Штаб" in page.locator("#inspect").inner_text()
    page.locator("#speed").select_option(str(speed))
    page.wait_for_function("s=>meter.speed===s", arg=speed)
    page.locator('[data-ui="pause"]').click()
    page.wait_for_function("!meter.paused && meter.tick>8")
    page.wait_for_timeout(800)
    # Zoom out to include the full formation. Six wheel detents from the opening view.
    r = page.locator("#battle").bounding_box()
    page.mouse.move(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
    for _ in range(6):
        page.mouse.wheel(0, 100)
        page.wait_for_timeout(120)
    scale = SCALE * 1.12**6
    snapshot = "()=>({now:performance.now(),frames:meter.frames,tick:meter.tick,units:meter.actors})"
    page.evaluate("meter.times=[];meter.replies={}")
    page.evaluate("meter.moves={}")
    start = page.evaluate(snapshot)
    deadline = time.monotonic() + duration
    n = 0
    while time.monotonic() < deadline:
        field_click(page, x - 3, y - 1 + 2 * (n % 2), "right", scale)
        n += 1
        page.wait_for_function("n=>meter.times.length >= n", arg=n, timeout=8000)
        remaining = deadline - time.monotonic()
        if remaining > 0:
            page.wait_for_timeout(min(1500, remaining * 1000))
    end = page.evaluate(snapshot)
    data = page.evaluate("meter")
    assert start["units"] == end["units"] == count, data
    # Allied order labels are private. Track actual position changes for
    # both players; the UI is only allowed to read our half of the orders.
    assert data["speed"] == speed and data["units"] == count // 2, data
    assert sum(p == -1 for p in data["moves"].values()) == count, data["moves"]
    page.evaluate("meter.moves=null")
    assert n == len(data["times"]) and all(ack["ok"] for ack in data["replies"].values()), data
    seconds = (end["now"] - start["now"]) / 1000
    print(
        json.dumps(
            dict(
                workers=count,
                speed=speed,
                duration=round(seconds, 2),
                commands=n,
                fps=round((end["frames"] - start["frames"]) / seconds, 2),
                game_seconds=(end["tick"] - start["tick"]) / 10,
                median_ack_ms=round(statistics.median(data["times"]), 2),
                p95_ack_ms=round(statistics.quantiles(data["times"], n=20, method="inclusive")[18], 2),
            ),
            ensure_ascii=False,
        ),
        flush=True,
    )
    leave(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--browser", default=os.environ.get("CHROMIUM_PATH"))
    parser.add_argument("--swiftshader", action="store_true")
    parser.add_argument(
        "--observer-finals", action="store_true", help="Use frontier-check.py --db fixtures only"
    )
    parser.add_argument("--benchmark-only", action="store_true")
    args = parser.parse_args()
    if args.seconds != 0 and args.seconds < 5:
        parser.error("Use --seconds 0 or a value of at least five seconds")
    assert urlsplit(args.url).hostname in ("127.0.0.1", "localhost")
    with sync_playwright() as driver:
        flags = (
            ["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"]
            if args.swiftshader
            else []
        )
        browser = driver.chromium.launch(executable_path=args.browser, args=flags)
        print("Chromium", browser.version, "1366x768", flush=True)
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.add_init_script(METERS)
        external, errors = [], []

        def check(url):
            if urlsplit(url).hostname not in (None, "localhost", "127.0.0.1"):
                external.append(url)

        page.on("request", lambda request: check(request.url))
        page.on("websocket", lambda socket: check(socket.url))
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda m: errors.append(m.text) if "Shader Error" in m.text else None)
        page.goto(args.url)
        page.locator("[data-ui=load]").click()
        expected = "Финиш duel 42" if args.observer_finals else "Патруль 100"
        page.locator("[data-load]").filter(has_text=expected).first.wait_for(timeout=5000)
        page.locator('dialog [data-ui="close"]').click()
        if args.observer_finals:
            observer_finals(page)
        else:
            if not args.benchmark_only:
                verify_player(page)
                verify_modes(page)
                verify_finals(page)
            if args.seconds:
                for count in (100, 200):
                    for speed in (1, 4):
                        performance(page, count, args.seconds, speed)
        assert not errors and not external, (errors, external)
        print("No off-host requests, no page errors.", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
