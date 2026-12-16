"""Fresh Chromium game, no fixtures: collect, build, fly, save and resume.

Run against an isolated server only. We observe the game's public messages and tap
the existing audio mix for the recording; every command goes through the HUD.
"""
from pathlib import Path
import argparse
import base64
from math import ceil, floor
import os
import runpy
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

checks = runpy.run_path(str(Path(__file__).with_name("browser-check.py")))
TAP = """
const wire = AudioNode.prototype.connect;
AudioNode.prototype.connect = function(target,...a) {
  if(target===this.context.destination) {
    window.mix ??= this.context.createMediaStreamDestination();
    wire.call(this,mix);
  }
  return wire.call(this,target,...a);
};
window.record = () => {
  const view=document.querySelector("#battle").captureStream(24);
  view.addTrack(mix.stream.getAudioTracks()[0]);
  const recorder = new MediaRecorder(view, {mimeType:'video/webm;codecs=vp8,opus',videoBitsPerSecond:1300000});
  const chunks=[];
  recorder.ondataavailable=e=>chunks.push(e.data);
  window.stopClip=()=>new Promise(resolve=>{
    recorder.onstop=()=>{
      const reader=new FileReader();
      reader.onload=()=>resolve(reader.result.split(',')[1]);
      reader.readAsDataURL(new Blob(chunks,{type:'video/webm'}));
    };
    recorder.stop();
  });
  recorder.start(400);
};
"""


class Player:
    def __init__(self, browser, directory):
        self.out = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.page = page = browser.new_page(viewport={"width": 1366, "height": 768})
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.add_init_script(checks["METERS"].replace(
            "meter.tick = msg.tick;", "window.board=msg;meter.tick = msg.tick;") + TAP)
        url = os.getenv("SITE", "http://127.0.0.1:8080")
        assert urlsplit(url).hostname in ("127.0.0.1", "localhost")
        page.goto(url)
        page.set_default_timeout(12000)
        self.js = page.evaluate

    def wait(self, expression, timeout=52000):
        self.page.wait_for_function(expression, timeout=timeout)

    def click(self, selector):
        self.page.locator(selector).first.click()

    def photo(self, name):
        self.page.screenshot(path=self.out / (name+".jpg"), quality=88)

    def field(self, dx, dy, button="left"):
        checks["field_click"](self.page, self.x+dx, self.y+dy, button)

    def speed(self, n):
        self.page.locator("#speed").select_option(str(n))
        self.wait(f"meter.speed==={n}")

    def home(self):
        self.click(".info-panel [data-ui=home]")

    def build(self, k, dx, dy):
        self.wait("board.teams[0].idle.length")
        self.click(".topbar [data-ui=idle]")
        self.click("[data-ui=projects]")
        self.click(f"[data-product={k}]")
        self.field(dx, dy)
        self.wait(f"board.entities.some(e=>e.side===0 && e.kind==='{k}')")
        print("placed", k, self.js("meter.tick"), flush=True)

    def done(self, k):
        self.wait(f"board.entities.some(e=>e.side===0 && e.progress===1 && e.kind==='{k}')")
        print("ready", k, self.js("meter.tick"), flush=True)

    def save(self, name):
        self.click("[data-ui=gameMenu]")
        self.click("[data-ui=save]")
        self.page.get_by_role("textbox", name="Название").fill(name)
        self.page.get_by_role("button", name="Сохранить").click()
        self.page.locator("dialog").wait_for(state="hidden")

    def load(self, name):
        checks["leave"](self.page)
        checks["load"](self.page, name)

    def opening(self):
        self.x, self.y = checks["start"](self.page, "duel")
        for kind in ("ore", "crystal"):
            self.click(".topbar [data-ui=idle]")
            checks["field_click"](self.page, *self.js("meter.deposits."+kind+".pos"), "right")
            self.page.wait_for_timeout(350)
        self.build("academy", -3, -2)
        self.speed(4)
        self.done("academy")
        self.field(-3, -2)
        self.click("[data-product=drilling]")
        self.wait("meter.research.includes('drilling')")
        self.wait("meter.ore>=75 && board.teams[0].crystal>=20")
        self.build("well", -3, 1)
        self.wait("meter.ore>=40 && board.teams[0].crystal>=12")
        self.build("station", 0, 3)
        self.wait("meter.ore>=65 && board.teams[0].crystal>=20")
        self.build("airfield", 0, -3)
        for k in ("station", "well", "airfield"):
            self.done(k)
        self.wait("board.teams[0].oil>=12")
        self.speed(1)
        print("earned", self.js("board.teams[0].stats"), flush=True)
        self.save("Своя скважина")

    def departures(self, button):
        self.field(0, 3)
        self.click("[data-ability=drone]")
        self.field(5, -2, button)
        self.wait("board.teams[0].drone", 2500)
        self.field(0, -3)
        self.click("[data-passenger]")
        self.page.locator("[data-passenger]").nth(1).click()
        self.click("[data-ability=transport]")
        self.field(5, 1, button)
        self.wait("board.teams[0].flight?.passengers.length===2", 2500)
        assert self.js("board.teams[0].stats.oil-board.teams[0].oil") == 12
        print("accepted", button, self.js("[meter.tick,board.teams[0].flight]"), flush=True)

    def flights(self):
        self.js("record()")
        self.departures("right")
        self.page.wait_for_timeout(2300)
        self.photo("voxel-flight")
        self.wait("!board.teams[0].flight")
        self.page.wait_for_timeout(450)
        clip = self.js("stopClip()")
        (self.out / "flight.webm").write_bytes(base64.b64decode(clip))
        self.wait("!board.teams[0].drone")
        assert self.js("[290,71,193,1280].every(n=>meter.notes.includes(n))")
        print("Flight audio: 4/4 cues and clip captured", flush=True)
        self.load("Своя скважина")
        self.click("#pause")
        self.wait("!meter.paused")
        self.departures("left")
        self.click("#pause")
        self.wait("meter.paused")
        query = "[meter.tick,board.teams[0].drone,board.teams[0].flight,board.teams[0].oil]"
        original = self.js(query)
        assert original[2]
        self.save("В небе")
        self.load("В небе")
        assert self.js(query) == original
        self.speed(4)
        self.click("#pause")
        self.wait("!meter.paused && !board.teams[0].flight")
        for person in original[2]["passengers"]:
            self.wait(f"board.entities.filter(e=>e.id==={person['id']}).length===1", 1500)
        self.wait("!board.teams[0].drone")
        print("Verified paid once, paused snapshot, restored passengers and return at ×4", flush=True)

    def economy(self, fortify=False):
        """Start a regular duel with three gatherers and one builder."""
        p = self.page
        self.click("[data-ui=new]")
        p.locator("input[name=seed]").fill("42")
        p.locator("[name=opponent]").select_option("forge")
        p.locator("[name=difficulty]").select_option("easy")
        p.get_by_role("button", name="Начать матч").click()
        p.locator("#battle").wait_for()
        self.wait("meter.tick>0")
        self.x, self.y = self.js("meter.home")
        if fortify:
            self.home()
            self.click("[data-product=fortify]")
        for x, y, kind in [(1, -2, "ore"), (2, -1, "crystal"), (2, 1, "ore")]:
            self.field(x, y)
            checks["field_click"](p, *self.js(f"meter.deposits.{kind}.pos"), "right")

    def buy(self, name, ore, crystal, y=-2):
        self.wait(f"meter.ore>={ore} && board.teams[0].crystal>={crystal}")
        self.home()
        self.field(-3, y)
        self.click(f"[data-product={name}]")

    def minimap(self, x, y):
        rect = self.page.locator("#mini").bounding_box()
        size = self.js("meter.size")
        point = []
        for off, span, cell in (("x", "width", x), ("y", "height", y)):
            pixel = ceil(rect[off] + (cell + .05) * rect[span] / size)
            assert floor((pixel - rect[off]) * size / rect[span]) == cell
            point.append(pixel)
        self.page.mouse.click(*point, button="right")

    def borders(self):
        self.economy()
        self.build("academy", -3, -2)
        self.speed(4)
        self.done("academy")
        self.buy("drilling", 40, 15)
        self.wait("meter.research.includes('drilling')")
        self.wait("meter.ore>=75 && board.teams[0].crystal>=20")
        self.build("well", -3, 1)
        self.buy("standard", 45, 15)
        self.wait("meter.research.includes('standard')")
        self.wait("meter.ore>=95 && board.teams[0].crystal>=30")
        self.build("silo", -3, 3)
        self.wait("meter.ore>=40 && board.teams[0].crystal>=12")
        self.build("station", 0, 3)
        for k in ("station", "well", "silo"):
            self.done(k)
        for edge in (20, 30):
            self.speed(4)
            if edge == 30:
                self.buy("reach1", 50, 20)
                self.wait("meter.research.includes('reach1')")
            self.wait("board.teams[0].oil>=12 && board.teams[0].airReady.drone<=meter.tick")
            self.buy("basic", 22, 8, y=3)
            ready = "board.entities.some(e=>e.side===0 && e.charge==='basic')"
            self.wait(ready)
            self.speed(1)
            assert self.js("board.teams[0].radius") == edge
            x, y = self.x - 3 + edge, self.y + 3
            self.home()
            self.field(0, 3)
            self.click("[data-ability=drone]")
            self.minimap(x, y)
            self.wait("board.teams[0].drone", 2500)
            self.field(-3, 3)
            self.click("[data-ability=activate]")
            self.minimap(x+1, y)
            self.page.get_by_text("Вне границы:", exact=False).first.wait_for(timeout=2000)
            assert self.js(ready + " && !board.effects.length")
            self.photo(f"edge-{edge}")
            self.minimap(x, y)
            self.wait(f"board.effects.some(e=>e.pos==={x}+{y}*meter.size)", 2500)
            self.page.wait_for_timeout(800)
            self.photo(f"arc-{edge}")
            if edge == 20:
                self.click("#pause")
                self.wait("meter.paused")
                query = "[meter.tick, board.effects]"
                before = self.js(query)
                assert before[1]
                self.save("На дуге")
                self.load("На дуге")
                assert self.js(query) == before
                self.speed(4)
                self.click("#pause")
            self.wait("!board.effects.length", 7500)
            print("Boundary OK:", edge, flush=True)

    def hire(self):
        def at(seconds):
            self.wait(f"meter.tick>={10 * seconds} || meter.result", timeout=250000)
            assert not self.js("meter.result")

        self.economy(fortify=True)
        self.field(1, 2)
        self.click("[data-product=factory]")
        self.field(-2, 2)
        self.speed(4)
        self.done("factory")
        self.field(-2, 2)
        for kind, seconds in [("guard", 50), ("guard", 60), ("medic", 90), ("heavy", 130),
                              ("guard", 170), ("house", 180), ("heavy", 220)]:
            at(seconds)
            if kind == "house":
                self.click(".topbar [data-ui=idle]")
                self.click("[data-product=house]")
                self.field(-2, -2)
                self.home()
                self.field(-2, 2)
            else:
                self.click(f"[data-product={kind}]")
        at(600)
        at(790)
        self.home()
        rect = self.page.locator("#battle").bounding_box()
        mouse = self.page.mouse
        mouse.move(rect["width"]*.31, rect["y"]+rect["height"]*.24)
        mouse.down()
        mouse.move(rect["width"]*.67, rect["y"]+rect["height"]*.79, steps=6)
        mouse.up()
        self.click("[data-ui=post]")
        mouse.click(rect["width"]*.5, rect["y"]+rect["height"]*.5, button="right")
        at(876)
        self.save("Перед наймом")
        at(892)
        self.speed(1)
        at(899)
        assert self.js("meter.tick<9000") and self.page.locator("[data-ui=hire]").is_disabled()
        self.photo("1459")
        at(900)
        self.click("[data-ui=hire]")
        self.wait("board.entities.some(e=>e.kind==='shooter'&&e.side===0)", 2000)
        print("Hired", self.js("board.events.at(-1)"), flush=True)
        self.photo("1500")
        self.speed(4)
        self.wait("!!meter.result", timeout=300000)
        print("Result:", self.js("meter.result"), flush=True)

    def report(self):
        self.photo("last")
        print("orders", self.js("Object.values(meter.replies).map(v=>v.message)"))
        print("actors", self.js("board.entities.filter(e=>e.side===0).map(e=>[e.kind,e.pos,e.order])"))
        print("time", self.js("meter.tick"), "errors", self.errors, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--case", choices=["flights", "borders", "hire"], default="flights")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
                                     args=["--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"])
        p = Player(browser, args.directory)
        try:
            if args.case == "flights":
                p.opening()
                p.flights()
            elif args.case == "borders":
                p.borders()
            else:
                p.hire()
            assert not p.errors
        finally:
            p.report()
            browser.close()
