"""Real HUD on three seeded, accelerated SQLite fixtures (not autonomous matches).

Build frontend first. Launch with a Playwright Python and, if necessary,
CHROMIUM_PATH. The server uses backend/.venv, a temporary database and loopback.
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


def flag_fixture():
    """Only initial orders and movement timers are staged, never site ownership."""
    from app.simulation import Game
    g = Game(dict(mode="play", map="frontier", seed=42, events_enabled=False))
    g.teams[1].profile = "human"
    g.tick, g.speed = 300 * g.hz, 4

    def send(side, start, delay, *destinations):
        unit = g.spawn("worker", side, start)
        g.observe()
        for i, dest in enumerate(destinations):
            ok, msg = g.issue(side, f"{unit.id}:{i}", dict(action="move", ids=[unit.id],
                              at=list(g.geo.point(dest)), append=bool(i)))
            assert ok, msg
        unit.move_at = g.tick + delay * g.hz

    for p in (g.board.post, g.board.laboratory):
        # A first worker holds and leaves; a rival crosses and lingers inside;
        # the worker outside the circle keeps sight and then returns.
        busy = g.blocks | {u.pos for u in g.actors.values()}
        axis = next(a for a in (g.board.size, 1)
                    if all(p+i*a not in busy and g.geo.dist(p+i*a, p) == abs(i) for i in range(-4, 5)))
        backup = next(q for q in g.geo.around(p, 4)
                      if g.geo.square_distance(q, p) == 16 and q not in busy and abs(q-p) != 4*axis)
        send(0, p+axis, 15, p+4*axis)
        send(1, p-4*axis, 22, *([p+2*axis, p-2*axis] * 4), p-4*axis)
        send(0, backup, 50, p)
    g.paused = True
    return g


def serve(work):
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ["SQLITE_PATH"] = str(work / "neutral.sqlite3")
    import uvicorn
    from fastapi.staticfiles import StaticFiles
    from app.balance import CAPTURE_SECONDS
    from app.main import app
    from app.simulation import Game
    from app.storage import Store

    store = Store(os.environ["SQLITE_PATH"])
    for profile in ("spark", "reactor"):
        g = Game(dict(mode="play", map="frontier", seed=42, events_enabled=False, profiles=[profile, "forge"]))
        # The point here is the command path, not whether a bot can reach the lab.
        g.teams[1].profile = "human"
        team = g.teams[0]
        team.upgrades = ["gemcraft", "goldcraft", "standard", "disrupt", "nova"]
        team.ore = team.crystal = team.gold = team.oil = 600
        g.tick = 300 * g.hz
        g.speed = 8
        home = g.board.homes[0]
        for kind in ("academy", "silo", "barracks"):
            busy = g.blocks | {u.pos for u in g.actors.values()}
            cell = next(p for p in g.geo.around(home, 3) if p not in busy and g.geo.dist(p, home) >= 2)
            g.spawn(kind, 0, cell)
        if profile == "spark":
            for pos in (*g.board.posts[:2], g.board.laboratory):
                g.spawn("worker", 0, next(p for p in g.geo.adj[pos] if p not in g.blocks))
        g.observe()
        for _ in range(CAPTURE_SECONDS * g.hz):
            g.step()
        assert g.state()["laboratory"]["ours"] == (profile == "spark")
        g.paused = True
        store.save(g, profile, name=f"Площади {profile}")
    store.save(flag_fixture(), "flags", name="Смена флагов")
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
            for _ in range(240):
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


def exercise(page, checks, photos):
    def click(selector):
        page.locator(selector).click()

    def photo(name):
        checks["check_hud"](page)
        if photos:
            page.screenshot(path=photos / f"{name}.png")

    def building(kind):
        click(".info-panel [data-ui=home]")
        point = read(f"board.entities.find(e=>e.side===0 && e.kind==='{kind}').pos")
        checks["field_click"](page, *point)

    read, wait = page.evaluate, page.wait_for_function
    checks["load"](page, "Площади spark")
    assert read("meter.speed===8 && board.posts.length>=2 && !board.teams[0].canSelfStudy")
    click("[data-ui=post]")
    second, lab = read("[board.posts[1].pos,board.laboratory.pos]")
    click(f"[data-site='{second}']")
    click("#pause")
    wait("!meter.paused")
    click("[data-exchange=gold]")
    wait("board.posts[1].ready>board.tick")
    assert read("board.posts[0].ready===0 && board.teams[0].gold===607")
    print("Selected second post: its owner, deal and independent timer verified.", flush=True)
    click(f"[data-site='{lab}']")
    assert "450" in page.locator(".laboratory").inner_text()
    photo("laboratory")
    # Leave enough time for a slow software-WebGL browser to click pause.
    page.locator("#speed").select_option("1")
    wait("meter.speed===1")
    click("[data-lab=warden]")
    wait("board.teams[0].labJob?.product==='warden'")
    click("#pause")
    wait("meter.paused")
    reserved = read("board.teams[0].labJob")
    assert read("board.teams[0].reserved===3")
    click("[data-ui=gameMenu]")
    click("[data-ui=save]")
    page.get_by_role("textbox", name="Название").fill("Заказ Оплота")
    page.get_by_role("button", name="Сохранить").click()
    page.locator("dialog").wait_for(state="hidden")
    checks["leave"](page)
    checks["load"](page, "Заказ Оплота")
    assert read("board.teams[0].labJob") == reserved
    page.locator("#speed").select_option("8")
    wait("meter.speed===8")
    click(f"[data-site='{lab}']")
    click("#pause")
    wait("board.entities.some(e=>e.side===0 && e.kind==='warden')")
    click("[data-lab=specter]")
    wait("board.entities.some(e=>e.side===0 && e.kind==='specter')")
    photo("laboratory-roster")
    click("[data-lab=synthesis]")
    wait("board.teams[0].labJob?.product==='synthesis'")
    assert read("board.teams[0].crystal") == 600 - 42 - 56 - 75
    wait("meter.research.includes('synthesis')")
    assert page.locator("[data-lab=synthesis]").is_disabled()
    print("Lab: stored and restored contract, both units, public research path verified.", flush=True)
    click("[data-ui=post]")
    building("academy")
    assert page.locator("[data-product=synthesis]").count() == 0
    building("silo")
    assert page.locator("[data-product=fusion]").is_enabled()
    checks["leave"](page)

    checks["load"](page, "Площади reactor")
    assert read("!board.laboratory.ours && board.teams[0].canSelfStudy")
    building("academy")
    assert "450" in page.locator("[data-product=synthesis]").inner_text()
    photo("reactor")
    click("#pause")
    wait("!meter.paused")
    click("[data-product=synthesis]")
    wait("board.teams[0].crystal===150")
    wait("meter.research.includes('synthesis')")
    building("silo")
    assert page.locator("[data-product=fusion]").is_enabled()
    assert read("!board.laboratory.ours && Object.values(meter.replies).every(r=>r.ok)")
    print("Reactor: private research without laboratory control, public HUD verified.", flush=True)


def flags(page, checks, photos):
    checks["load"](page, "Смена флагов")
    page.locator("[data-ui=post]").click()
    lab = page.evaluate("board.laboratory.pos")
    page.locator(f"[data-site='{lab}']").click()
    # Read actual changes in the rendered tabs. A fast match may cross a
    # boundary between separate Playwright round trips under software WebGL.
    page.evaluate("""() => {
      const root = document.querySelector('#post');
      const nodes = [board.posts[0].pos, board.laboratory.pos];
      window.changes = [[], []];
      const read = () => nodes.forEach((p, i) => {
        const owner = root.querySelector('[data-site="' + p + '"]')?.title.split(" · ")[1];
        if (owner && changes[i].at(-1) !== owner) changes[i].push(owner);
      });
      read();
      new MutationObserver(read).observe(root, {childList:true, subtree:true});
    }""")
    page.locator("#pause").click()
    page.wait_for_function("changes.every(log=>log.length>=4)", timeout=90000)
    page.locator("#pause").click()
    page.wait_for_function("meter.paused")
    owners = ["без контроля", "наш контроль", "Сторона 2", "наш контроль"]
    assert page.evaluate("changes") == [owners, owners], page.evaluate("changes")
    assert page.evaluate("board.posts[0].ours && board.laboratory.ours")
    if photos:
        page.screenshot(path=photos / "recaptured.png")
    print("Both HUD tabs at ×4:", page.evaluate("changes"), flush=True)
    checks["leave"](page)


def verify(url, photos, flags_only):
    from playwright.sync_api import sync_playwright
    checks = runpy.run_path(str(Path(__file__).with_name("browser-check.py")))
    if photos:
        photos.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
                                     args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_default_timeout(90000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.add_init_script(checks["METERS"].replace("meter.tick = msg.tick;", "window.board=msg;meter.tick=msg.tick;"))
        page.goto(url)
        try:
            flags(page, checks, photos)
            if not flags_only:
                exercise(page, checks, photos)
            assert not errors, errors
            print("PASS Chromium", browser.version, "1366×768, ×4" if flags_only else "1366×768, ×4 + ×8")
        except Exception:
            if photos:
                page.screenshot(path=photos / "failure.png")
            print(errors, page.evaluate("({replies:meter.replies,tick:meter.tick,paused:meter.paused})"))
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--backend-python", type=Path, default=ROOT / "backend/.venv/bin/python")
    parser.add_argument("--photos", type=Path)
    parser.add_argument("--flags-only", action="store_true")
    args = parser.parse_args()
    if args.serve:
        serve(args.serve)
    else:
        with local_server(args.backend_python) as origin:
            verify(origin, args.photos, args.flags_only)
