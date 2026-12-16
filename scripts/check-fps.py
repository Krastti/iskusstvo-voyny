"""Observe an actual local game. Use a disposable SQLite server; this starts a match."""
from playwright.sync_api import sync_playwright
from statistics import median
import json
import os
from urllib.parse import urlsplit

site = os.getenv("SITE", "http://127.0.0.1:8080")
assert urlsplit(site).hostname in ("127.0.0.1", "localhost")

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), args=["--enable-unsafe-swiftshader"])
    page=browser.new_page(viewport={"width":1366,"height":768},device_scale_factor=1)
    errors=[]
    page.on("pageerror",lambda e: (errors.append(str(e)),print("ERROR",e,flush=True)))
    page.add_init_script("""(() => {
      const Ws=WebSocket;
      window.WebSocket=class extends Ws {
        constructor(...args){ super(...args);
          this.addEventListener('message',e=>{
            let s;
            try{s=JSON.parse(e.data)}catch{return}
            if(s.type==='state'){
              if(s.delta) s.sea=window.lastWorld?.sea??[];
              window.lastWorld=s;
              (window.snapshotRx??=[]).push([performance.now(), e.data.length, s.tick]);
            }
          });
        }
      };
      const count=fn=>function(...args){window.webGlDraws=(window.webGlDraws??0)+1; return fn.apply(this,args)};
      for(const k of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced'])
        WebGL2RenderingContext.prototype[k]=count(WebGL2RenderingContext.prototype[k]);
      window.fpsTrace=[];
      let prev,stamp;
      const frame=now=>{
        let next=window.webGlDraws??0;
        if(stamp!==undefined)fpsTrace.push([now,now-stamp,next!==prev]);
        stamp=now; prev=next; requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    })()""")
    page.goto(site,wait_until="networkidle")
    page.locator('[data-ui="watch"]').click()
    page.locator('select[name="layout"]').select_option("pairs")
    page.locator('input[name="seed"]').fill(os.getenv("MAP_SEED", "0"))
    page.get_by_role("button",name="Начать матч").click()
    page.wait_for_function("window.lastWorld?.size===196 && document.querySelector('#speed')",timeout=60000)
    page.wait_for_timeout(2000)
    # Coast and a populated coastal start in one isometric view.
    state=page.evaluate("window.lastWorld")
    print("first state",state["tick"],len(state["entities"]),flush=True)
    x,y=state["homes"][2]
    sea=state["sea"] or [y*state["size"] + x]
    size=state["size"]
    q=min(sea,key=lambda p:(p%size-x)**2+(p//size-y)**2)
    cx,cy=round(.67*x+.33*(q%size)),round(.67*y+.33*(q//size))
    mini=page.locator("#mini").bounding_box()
    page.mouse.click(mini["x"]+(cx+.5)*mini["width"]/size,mini["y"]+(cy+.5)*mini["height"]/size)
    print("camera done",flush=True)
    page.mouse.move(660,320)
    page.mouse.wheel(0,320)
    page.wait_for_timeout(1000)
    page.locator("#speed").select_option("4")
    page.wait_for_function("window.lastWorld?.speed===4")
    page.wait_for_function("window.lastWorld?.tick>=800",timeout=120000)
    def take(speed):
        print("starting",speed,page.evaluate("lastWorld.tick"),flush=True)
        page.locator("#speed").select_option(str(speed))
        page.wait_for_function("window.lastWorld?.speed==="+str(speed))
        page.wait_for_timeout(2000)
        start=page.evaluate("({now:performance.now(),tick:lastWorld.tick,units:lastWorld.entities.filter(x=>x.side>=0 && ['worker','scout','guard','runner','medic','heavy','shooter','warden','specter'].includes(x.kind)).length})")
        page.wait_for_timeout(15000)
        end=page.evaluate("({now:performance.now(),tick:lastWorld.tick,units:lastWorld.entities.filter(x=>x.side>=0 && ['worker','scout','guard','runner','medic','heavy','shooter','warden','specter'].includes(x.kind)).length})")
        data=page.evaluate("([a,b])=>fpsTrace.filter(([t])=>a<=t&&t<=b)",[start["now"],end["now"]])
        snapshots=page.evaluate("([a,b])=>snapshotRx.filter(([t])=>a<=t&&t<=b)",[start["now"],end["now"]])
        secs=(end["now"]-start["now"])/1000
        print(json.dumps(dict(speed=speed, start=start,end=end,secs=secs,medianWsChars=median(x[1] for x in snapshots), snapshotCount=len(snapshots),rafFps=len(data)/secs,drawFps=sum(x[2] for x in data)/secs,ticksPerSec=(end["tick"]-start["tick"])/secs,medianFrameMs=median(x[1] for x in data),p95FrameMs=sorted(x[1] for x in data)[int(len(data)*.95)])),flush=True)
    take(1)
    take(4)
    take(8)

    print("errors="+repr(errors))
    assert not errors
    browser.close()
