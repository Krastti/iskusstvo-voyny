"""Optional Playwright verification against an isolated local server, not a player's DB.

Generate temporary browser saves with measure.py --db <new path> --finals.
Run that database's backend with scripts/dev.sh or behind the normal same-port proxy.
"""

import argparse
import json
import os
import re
import statistics
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


# Count rAF intervals with actual instanced WebGL drawing, not static menu frames.
# Measure the application's own command frames without generating any commands here.
METERS = """
window.meter = { frames: 0, times: [], replies: {}, tick:0, units:0, paused:true };
const sent = new Map(), gl = WebGL2RenderingContext.prototype;
let drew = false;
const original = gl.drawElementsInstanced;
gl.drawElementsInstanced = function(...args) {
  drew = true;
  return original.apply(this, args);
};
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
          meter.units = msg.entities.filter(x => x.order === 'Патруль').length;
          meter.actors = msg.entities.filter(x => x.kind === 'worker').length;
          meter.ore = msg.teams[0].ore;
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


def field_click(page, x, y, button="left", scale=5.8):
    rect = page.locator("#battle").bounding_box()
    tile = rect["height"] / (2 * scale)
    center = max(9, scale * rect["width"] / rect["height"] - 0.5)
    px = rect["x"] + rect["width"] / 2 + (x - center) * tile
    py = rect["y"] + rect["height"] / 2 + (y - 32) * 0.8 * tile
    for _ in range(5):
        page.mouse.move(px, py)
        cursor = page.locator("#cursorCell").inner_text()
        if cursor.endswith(f"{x} : {y}"):
            page.mouse.click(px, py, button=button)
            return
        coords = re.search(r"(\d+) : (\d+)$", cursor)
        if not coords:
            break
        # A low frame rate can merge consecutive wheel events. Reacquire the
        # cell using the displayed coordinates, never a private game API.
        px += (x - int(coords[1])) * tile
        py += (y - int(coords[2])) * tile * 0.8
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


def verify_player(page):
    page.locator("[data-ui=new]").click()
    page.locator("input[name=seed]").fill("42")
    page.get_by_role("button", name="Начать матч").click()
    page.locator("#battle").wait_for()
    page.locator("[data-ui=idle]").click()
    field_click(page, 11, 29, "right")
    page.locator("#speed").select_option("2")
    page.wait_for_function("meter.mined >= 7", timeout=20000)
    page.locator("[data-ui=idle]").click()
    page.locator("[data-product=depot]").click()
    field_click(page, 10, 33)
    page.wait_for_function("meter.depot")
    field_click(page, 8, 32)
    page.keyboard.press("Control+1")
    field_click(page, 6, 32)
    page.locator("[data-product=worker]").click()
    page.wait_for_function("meter.queue===1")
    page.keyboard.press("1")
    assert "Страж" in page.locator("#inspect").inner_text()
    field_click(page, 11, 31, "right")
    page.wait_for_function("meter.times.length >= 4")
    assert all(m["ok"] for m in page.evaluate("meter.replies").values())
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
    page.locator("[data-ui=gameMenu]").click()
    page.locator("[data-ui=surrender]").click()
    page.locator("[data-ui=surrenderYes]").click()
    page.get_by_role("heading", name="Поражение").wait_for()
    leave(page, True)
    print(
        "New game, delivery, depot, group, production, move, pause, save, reload, load, resume, surrender: OK",
        flush=True,
    )


def verify_finals(page):
    for winner, headline in [(0, "Победа"), (1, "Поражение")]:
        load(page, f"Финиш {winner}")
        page.locator('[data-ui="pause"]').click()
        page.get_by_role("heading", name=headline, exact=True).wait_for(timeout=20000)
        assert "штаб" in page.locator("dialog").inner_text()
        print(headline, page.evaluate("meter.tick"), flush=True)
        leave(page, True)


def performance(page, count, duration):
    load(page, f"Патруль {count}")
    field_click(page, 6, 32)
    assert "Штаб" in page.locator("#inspect").inner_text()
    page.locator('[data-ui="pause"]').click()
    page.wait_for_function("!meter.paused && meter.tick>8")
    page.wait_for_timeout(800)
    # Zoom out to include the full formation. Six wheel detents from 5.8.
    r = page.locator("#battle").bounding_box()
    page.mouse.move(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
    for _ in range(6):
        page.mouse.wheel(0, 100)
        page.wait_for_timeout(120)
    scale = 5.8 * 1.12**6
    snapshot = "()=>({now:performance.now(),frames:meter.frames,tick:meter.tick,units:meter.actors})"
    page.evaluate("meter.times=[];meter.replies={}")
    start = page.evaluate(snapshot)
    deadline = time.monotonic() + duration
    n = 0
    while time.monotonic() < deadline:
        field_click(page, 3, 31 + 2 * (n % 2), "right", scale)
        n += 1
        page.wait_for_function("n=>meter.times.length >= n", arg=n, timeout=8000)
        remaining = deadline - time.monotonic()
        if remaining > 0:
            page.wait_for_timeout(min(1500, remaining * 1000))
    end = page.evaluate(snapshot)
    data = page.evaluate("meter")
    assert start["units"] == end["units"] == count, data
    assert n == len(data["times"]) and all(ack["ok"] for ack in data["replies"].values()), data
    seconds = (end["now"] - start["now"]) / 1000
    print(
        json.dumps(
            dict(
                workers=count,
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
    args = parser.parse_args()
    if args.seconds != 0 and args.seconds < 5:
        parser.error("Use --seconds 0 or a value of at least five seconds")
    assert urlsplit(args.url).hostname in ("127.0.0.1", "localhost")
    with sync_playwright() as driver:
        flags = ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"] if args.swiftshader else []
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
        page.goto(args.url)
        verify_player(page)
        verify_finals(page)
        if args.seconds:
            for count in (100, 200):
                performance(page, count, args.seconds)
        assert not errors and not external, (errors, external)
        print("No off-host requests, no page errors.", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
