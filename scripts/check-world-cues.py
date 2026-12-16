"""Instrument a real Chromium audio graph against controlled, redacted wire frames.

Run after a production build. Uses a loopback-only static server and Playwright's
local WebSocket fixture; no real user's match, DB, LAN or site is modified.
Requires Playwright, Chromium and the game's backend/.venv. Use --capture FILE.wav
to save the post-effects-bus signal (not the raw synthesizer buffers).
"""

import argparse
import base64
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
from threading import Thread
import wave

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
OBSERVE = """
localStorage.setItem("rts.audio.v1",JSON.stringify({effects:45,ambience:0,muted:false}));
window.probe={started:[],peaks:[],samples:[]};
const start=AudioBufferSourceNode.prototype.start;
AudioBufferSourceNode.prototype.start=function(...args) {
  if(!this.loop)probe.started.push(this.buffer.duration);
  return start.apply(this,args);
};
const connect=AudioNode.prototype.connect;
AudioNode.prototype.connect=function(destination,...args){
  if(destination===this.context.destination && !probe.context) {
    // The first bus is game effects. Tap it in parallel; the tap is silent.
    const ctx=this.context, tap=ctx.createScriptProcessor(1024,1,1);
    probe.context=ctx;
    connect.call(this,tap);
    connect.call(tap,destination);
    tap.onaudioprocess=e=>{
      let max=0;
      const raw=e.inputBuffer.getChannelData(0), pcm=new Int16Array(raw.length);
      raw.forEach((v,i)=>{max=Math.max(max,Math.abs(v));pcm[i]=Math.round(32767*Math.min(1,Math.max(-1,v)));});
      if(probe.record)probe.samples.push(btoa(String.fromCharCode(...new Uint8Array(pcm.buffer))));
      probe.peaks.push(max);
    };
  }
  return connect.call(this,destination,...args);
};
"""

FIXTURE = """
import json
from app.balance import rules
from app.simulation import Game
g=Game(dict(mode="watch",map="frontier",seed=7))
print(json.dumps([rules(),dict(g.state(),match="local-audio-test",speed=8)]))
"""


def run(url, browser_path, capture):
    rules, state = json.loads(subprocess.check_output(
        [ROOT / "backend/.venv/bin/python", "-c", FIXTURE], cwd=ROOT / "backend",
    ))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=browser_path, args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_default_timeout(45000)
        page.add_init_script(OBSERVE)
        errors, sockets = [], []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def on_open(socket):
            sockets.append(socket)
            socket.send(json.dumps(dict(type="ready", rules=rules)))

        page.route_web_socket("**/api/ws", on_open)
        page.goto(url)
        page.wait_for_function("document.querySelector('#status')?.textContent.includes('подключён')")
        page.keyboard.press("Control")
        page.wait_for_function("probe.context?.state==='running' && probe.peaks.length>2")
        pos = state["homes"][0][1] * state["size"] + state["homes"][0][0]
        clear = state["fog"]

        def display(tick, effect=None, *, paused=False, visible=True):
            flashes = [] if not effect else [dict(kind=effect, tick=tick-1, pos=pos, side=-1)]
            fog = clear if visible else clear[:pos]+"1"+clear[pos+1:]
            sockets[0].send(json.dumps(dict(state, tick=tick, flashes=flashes, paused=paused, fog=fog)))
            page.wait_for_timeout(175)

        display(0)
        page.locator("#battle").wait_for()
        display(9, "sun", paused=True)
        display(18, "fusion", visible=False)
        assert not page.evaluate("probe.started")
        page.evaluate("probe.record=true; probe.peaks=[]")
        display(30, "sun")
        display(30, "sun")  # repeated packet
        page.wait_for_function("probe.peaks.some(v=>v>.015)")
        page.wait_for_function("probe.peaks.length > 10 && probe.peaks.slice(-8).every(v=>v===0)")
        peak1 = page.evaluate("Math.max(...probe.peaks)")
        page.evaluate("probe.peaks=[]")
        display(53, "fusion")
        display(53, "fusion")
        page.wait_for_function("probe.peaks.some(v=>v>.015)")
        page.wait_for_function("probe.peaks.length > 10 && probe.peaks.slice(-8).every(v=>v===0)")
        peak2 = page.evaluate("Math.max(...probe.peaks)")
        durations = page.evaluate("probe.started")
        assert [round(v, 2) for v in durations] == [1.48, 2.85], durations
        assert .015 < min(peak1, peak2) <= max(peak1, peak2) < .24
        page.evaluate("probe.record=false; probe.peaks=[]")
        page.locator('[data-ui="gameMenu"]').click()
        page.locator('dialog [data-ui="settings"]').click()
        page.locator("#audioMute").check()
        display(64, "sun")
        page.locator("#audioMute").uncheck()
        page.locator('input[data-volume="effects"]').fill("0")
        display(71, "fusion")
        assert page.evaluate("probe.started") == durations
        assert page.evaluate("Math.max(...probe.peaks)") == 0
        assert not errors, errors
        print(dict(chromium=browser.version, rate=page.evaluate("probe.context.sampleRate"),
                   audible_durations=durations, peaks=[peak1, peak2], errors=errors))
        if capture:
            with wave.open(str(capture), "wb") as out:
                out.setparams((1, 2, page.evaluate("probe.context.sampleRate"), 0, "NONE", ""))
                for chunk in page.evaluate("probe.samples"):
                    out.writeframesraw(base64.b64decode(chunk))
        browser.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--browser", default=os.getenv("CHROMIUM_PATH") or shutil.which("chromium"))
    cli.add_argument("--capture", type=Path)
    args = cli.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(
        SimpleHTTPRequestHandler, directory=ROOT / "frontend/dist"
    )) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            run(f"http://127.0.0.1:{server.server_port}", args.browser, args.capture)
        finally:
            server.shutdown()
