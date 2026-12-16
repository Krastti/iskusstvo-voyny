"""Play/observer weather HUD against the built app and a disposable FastAPI/SQLite.

Build frontend first. Run with the Playwright Python; the backend uses its own
.venv. Only loopback is bound, the temporary saves come from ordinary matches.
"""
import argparse
from contextlib import contextmanager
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
CASES = ((42, "watch", "flood"), (17, "play", "ford"))


def serve(work):
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ["SQLITE_PATH"] = str(work / "river.sqlite3")
    import uvicorn
    from fastapi.staticfiles import StaticFiles
    from app.main import app
    from app.simulation import Game
    from app.storage import Store

    store = Store(os.environ["SQLITE_PATH"])
    for seed, mode, kind in CASES:
        g = Game(dict(mode=mode, seed=seed, map="frontier"))
        while not g.world_event and not g.result:
            g.step()
        assert g.world_event and g.world_event["kind"] == kind
        while not g.result and g.tick < g.world_event["tick"] - 12*g.hz:
            g.step()
        assert not g.result and g.world_event["phase"] == "warning"
        g.paused = True
        store.save(g, str(seed), name=f"Предупреждение {seed}")
    store.close()
    app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        (work / "url").write_text(f"http://127.0.0.1:{sock.getsockname()[1]}")
        uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])


@contextmanager
def local_server(python):
    with tempfile.TemporaryDirectory() as name:
        work = Path(name)
        proc = subprocess.Popen([python, __file__, "--serve", name])
        try:
            for _ in range(600):
                if proc.poll() is not None:
                    raise RuntimeError(f"server exited: {proc.returncode}")
                if (work / "url").exists():
                    url = (work / "url").read_text()
                    try:
                        with urlopen(url + "/api/health", timeout=1):
                            pass
                    except OSError:
                        pass
                    else:
                        yield url
                        return
                sleep(.25)
            raise TimeoutError("local server not ready")
        finally:
            proc.terminate()
            proc.wait(timeout=15)


def verify(url, photos):
    from playwright.sync_api import sync_playwright
    checks = runpy.run_path(str(Path(__file__).with_name("browser-check.py")))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
                                     args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_default_timeout(60000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(checks["METERS"].replace("meter.tick = msg.tick;", "window.board=msg;meter.tick=msg.tick;"))
        page.goto(url)
        panel = page.locator("#riverEvent")
        snapshot = "JSON.stringify([board.tick,board.worldEvent,board.terrainRevision,board.bridges,board.walls,board.fog])"
        try:
            for seed, mode, kind in CASES:
                checks["load"](page, f"Предупреждение {seed}")
                checks["check_hud"](page)
                assert page.evaluate("meter.visible") == (1 if mode == "play" else 2)
                assert page.evaluate("board.worldEvent.phase==='warning' && board.terrainRevision===0")
                assert page.evaluate("board.worldEvent.kind") == kind and panel.is_visible()
                panel.click()
                print(mode, seed, panel.inner_text(), flush=True)
                if photos:
                    page.screenshot(path=photos / f"{seed}-warning.png")
                if page.locator("#speed option[value='8']").count():
                    page.locator("#speed").select_option("8")
                page.locator("#pause").click()
                page.wait_for_function("board.worldEvent?.phase==='active'")
                page.locator("#pause").click()
                page.wait_for_function("meter.paused")
                assert page.evaluate("""board.terrainRevision===1 &&
                  board.worldEvent.tiles.every(p=>board.walls.includes(p)===(board.worldEvent.kind==='flood'))""")
                assert panel.get_attribute("data-phase") == "active"
                print(mode, seed, panel.inner_text(), "×", page.evaluate("meter.speed"), flush=True)
                if photos:
                    page.screenshot(path=photos / f"{seed}-active.png")
                saved = page.evaluate(snapshot)
                page.locator("[data-ui=gameMenu]").click()
                page.locator("[data-ui=save]").click()
                page.get_by_role("textbox", name="Название").fill(f"Переправа {seed}")
                page.get_by_role("button", name="Сохранить").click()
                page.locator("dialog").wait_for(state="hidden")
                checks["leave"](page)
                checks["load"](page, f"Переправа {seed}")
                assert saved == page.evaluate(snapshot)
                assert panel.is_visible() and panel.get_attribute("data-phase") == "active"
                checks["leave"](page)
            assert not errors, errors
            print("Chromium", browser.version, "both matches restored with terrain, clocks, visibility and events")
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--backend-python", type=Path, default=ROOT / "backend/.venv/bin/python")
    parser.add_argument("--photos", type=Path)
    args = parser.parse_args()
    if args.serve:
        serve(args.serve)
    else:
        with local_server(args.backend_python) as origin:
            verify(origin, args.photos)
