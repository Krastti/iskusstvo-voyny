"""Playwright on an isolated local production build: map codes, wildlife, saves and reloads.

Run with a Python including Playwright and a Chromium install. Only the server
imports backend dependencies. Old saves are created by the given trusted checkout.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tempfile
from time import sleep
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
BACKEND_PYTHON = ROOT / "backend/.venv/bin/python"


def serve(work):
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ["SQLITE_PATH"] = str(work / "worlds.sqlite3")
    import uvicorn
    from fastapi.staticfiles import StaticFiles
    from app.main import app

    app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        (work / "url").write_text(f"http://127.0.0.1:{sock.getsockname()[1]}")
        uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])


@contextmanager
def local_server(work):
    link = work / "url"
    link.unlink(missing_ok=True)
    proc = subprocess.Popen([BACKEND_PYTHON, __file__, "--serve", work])
    try:
        for _ in range(250):
            if proc.poll() is not None:
                raise RuntimeError(f"server exited: {proc.returncode}")
            if link.exists():
                url = link.read_text()
                try:
                    with urlopen(url + "/api/health", timeout=1):
                        pass
                except OSError:
                    pass
                else:
                    yield url
                    return
            sleep(.1)
        raise TimeoutError("local server not ready")
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def run(work, old, seed, photos):
    from playwright.sync_api import sync_playwright
    checks = runpy.run_path(str(ROOT / "scripts/browser-check.py"))
    errors = []
    if old:
        subprocess.run([BACKEND_PYTHON, ROOT/"scripts/check-world-save.py", old.resolve(),
                        "--produce", work / "worlds.sqlite3"], check=True)

    def visit(url):
        page = browser.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=1)
        page.set_default_timeout(90000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(checks["METERS"].replace("meter.tick = msg.tick;", """
            window.current = msg;
            if (!msg.delta) window.terrain = msg;
            meter.tick = msg.tick;"""))
        page.goto(url)
        page.wait_for_function("""document.querySelector("#status")?.textContent.includes("подключён")""")
        return page

    def snapshot():
        return page.evaluate("""() => [current.tick,current.options.seed,current.wildlife,current.posts,current.laboratory,
            terrain.homes,terrain.walls,terrain.forest,terrain.biomes,terrain.river,terrain.sea]""")

    def start(layout, code):
        page.locator("[data-ui=watch]").click()
        page.locator("[name=layout]").select_option(layout)
        field = page.locator("input[name=seed]")
        assert not field.input_value()
        if code is not None:
            field.fill(str(code))
        page.locator("#newForm .primary").click()
        page.wait_for_function("""() => document.querySelector('#battle')?.offsetWidth ||
            document.querySelector('.dialog-status')?.textContent""")
        if not page.locator("#battle").is_visible():
            raise AssertionError((page.locator("dialog").inner_text(), errors))
        page.wait_for_function("meter.tick>0 && meter.mode==='watch' && meter.frames>2")
        page.locator("#pause").click()
        page.wait_for_function("meter.paused")
        assert page.evaluate("terrain.forest.length>0 && current.wildlife.length>0 && current.posts.length>=2")
        assert page.evaluate("terrain.generator===7 && terrain.biomes.includes('n')")
        actual = page.evaluate("current.options.seed")
        assert 0 <= actual < 2**31 and (code is None or actual == code)
        assert f"Код карты: {actual}" in page.locator("#guide").inner_text()
        print(f"Start {layout} seed {actual}: OK", flush=True)
        return actual

    def capture(name, pos):
        if not photos:
            return
        size = page.evaluate("meter.size")
        box = page.locator("#mini").bounding_box()
        page.mouse.click(box["x"]+(pos%size+.5)*box["width"]/size,
                         box["y"]+(pos//size+.5)*box["height"]/size)
        page.mouse.move(650, 400)
        page.wait_for_timeout(650)
        page.screenshot(path=photos/f"{name}.jpg", type="jpeg", quality=89)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
                                     args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"])
        with local_server(work) as url:
            page = visit(url)
            generated = start("duel", None)
            assert page.evaluate("meter.size===80 && meter.visible===2")
            first = snapshot()
            page.locator("[data-ui=gameMenu]").click()
            page.locator("[data-ui=end]").click()
            page.locator("[data-ui=endYes]").click()
            panel = page.locator("dialog")
            panel.locator("[data-ui=retry]").wait_for()
            assert f"Код карты: {generated}" in panel.inner_text()
            previous = page.evaluate("current.match")
            panel.locator("[data-ui=retry]").click()
            page.wait_for_function("id => terrain.match!==id && meter.tick>0", arg=previous)
            repeat = snapshot()
            assert first[1] == repeat[1] and first[5:] == repeat[5:]
            checks["leave"](page)
            start("teams", 0)
            assert page.evaluate("meter.size===128 && meter.visible===4")
            checks["leave"](page)
            start("pairs", seed)
            assert page.evaluate("meter.size===196 && meter.visible===8")
            saved = snapshot()
            page.locator("#alliances").click()
            assert page.locator("#alliances").get_attribute("aria-pressed") == "true"
            if photos:
                page.wait_for_timeout(500)
                page.screenshot(path=photos/"alliances.jpg", type="jpeg", quality=88)
            page.locator("#alliances").click()
            capture("laboratory", saved[4]["pos"])
            capture("forest", next((p for p in saved[7] if saved[8][p]=="n"), saved[7][0]))
            for animal in saved[2]:
                if photos and not (photos/f"{animal['kind']}.jpg").exists():
                    capture(animal["kind"], animal["pos"])
            page.locator("[data-ui=gameMenu]").click()
            page.locator("[data-ui=save]").click()
            page.locator("#saveForm input").fill("Тайга с животными")
            page.locator("#saveForm .primary").click()
            page.locator("#saveForm").wait_for(state="hidden")
            checks["leave"](page)
            page.close()
        with local_server(work) as url:
            page = visit(url)
            checks["load"](page, "Тайга с животными")
            assert snapshot() == saved
            page.locator("#speed").select_option("8")
            page.locator("#pause").click()
            page.wait_for_function("start => meter.tick > start+50 && meter.speed===8", arg=saved[0])
            assert page.evaluate("current.wildlife") != saved[2]
            checks["leave"](page)
            if old:
                checks["load"](page, "Старый мир 256")
                assert page.evaluate("meter.size===256 && terrain.generator===6 && !current.wildlife.length")
                source = json.loads((work / "worlds.json").read_text())
                legacy = snapshot()
                assert legacy[0] == source["tick"] and legacy[6] == source["board"]["walls"]
                page.locator("#pause").click()
                page.wait_for_function("meter.tick>320")
                checks["leave"](page)
            page.close()
        browser.close()
    assert not errors, errors
    print(f"Chromium: random {generated} + retry, seed 0, pairs {seed}, {len(saved[2])} animals, "
          f"SQLite after restart, speed ×8; legacy={bool(old)}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--old", type=Path)
    cli.add_argument("--seed", type=int, default=91)
    cli.add_argument("--photos", type=Path)
    cli.add_argument("--serve", type=Path, help=argparse.SUPPRESS)
    args = cli.parse_args()
    if args.serve:
        serve(args.serve)
    else:
        if args.photos:
            args.photos.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.old, args.seed, args.photos)
