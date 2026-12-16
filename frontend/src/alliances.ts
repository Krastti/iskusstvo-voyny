import { riverMarker } from "./world-events";
import { seatOf } from "./lan-view";
import type { Battlefield } from "./scene";
import type { State, Point } from "./types";
import { influence, knownBases } from "./board";
import { generals, profileFor, sideColors, teamMode } from "./match-ui";

const paths = new Map<string, Path2D>();
const playerMark = {name:"Игрок", color:"#f2ffdd", mark:"M16 1 30 16 16 31 2 16zm0 7-7 8 7 8 7-8z"};
type Context = CanvasRenderingContext2D;

function emblem(ctx: Context, s: State, side: number, x: number, y: number, size: number) {
  const who = (side === 0 && s.options.mode === "play" || s.lan?.players[seatOf(s,side)]) ? playerMark : generals[profileFor(s.options,side)];
  const mark = paths.get(who.mark) ?? new Path2D(who.mark);
  paths.set(who.mark, mark);
  ctx.save();
  ctx.translate(x-size/2,y-size/2);
  ctx.scale(size / 32,size / 32);
  ctx.fillStyle = who.color;
  ctx.fill(mark, "evenodd");
  ctx.restore();
}

function standard(ctx: Context, s: State, side: number, x: number, y: number) {
  // The trim is the alliance; the centre always carries the commander's crest.
  ctx.save();
  ctx.translate(Math.round(x), Math.round(y));
  ctx.strokeStyle = sideColors[s.alliances[side]];
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(0,0); ctx.lineTo(0,-26); ctx.stroke();
  ctx.fillStyle = "#0a1921";
  ctx.beginPath();
  ctx.moveTo(0,-26); ctx.lineTo(30,-26); ctx.lineTo(25,-16); ctx.lineTo(30,-6);
  ctx.lineTo(0,-6); ctx.closePath();
  ctx.fill(); ctx.stroke();
  emblem(ctx,s,side,12,-16,19);
  ctx.restore();
}

function gridBox(width:number, height:number) {
  const sidebar = width >= 735 ? 260 : width >= 550 ? 195 : 0;
  const span = Math.max(50, Math.min(height-50, width-sidebar-22));
  const left = Math.round((width-span-sidebar)/2);
  return {span, left, top:Math.round((height-span)/2), sidebar};
}

export function mapPoint(r: DOMRect, size: number, cx: number, cy: number): Point | null {
  const box = gridBox(r.width,r.height);
  const x = Math.floor((cx-r.left-box.left)*size/box.span);
  const y = Math.floor((cy-r.top-box.top)*size/box.span);
  return x>=0 && y>=0 && x<size && y<size ? [x,y] : null;
}

const tint = document.createElement("canvas");
let tintKey = "", previousFog = "";
function allianceLayer(s: State, bases: ReturnType<typeof knownBases>) {
  const key = s.match + ":" + s.alliances.join(",") + ":" + bases.map(b=>b.side+"."+b.pos).join("/");
  if (key === tintKey && previousFog === s.fog) return tint;
  tintKey = key;
  previousFog = s.fog;
  tint.width = tint.height = s.size;
  const areas = influence(s,bases);
  const teamRGB = sideColors.map(c=>parseInt(c.slice(1),16));
  const ctx = tint.getContext("2d")!, pixels = ctx.createImageData(s.size,s.size);
  for (let p = 0; p < areas.length; p++) {
    const team = areas[p];
    if (team < 0) continue;
    const edge = (p%s.size > 0 && team !== areas[p-1]) || (p >= s.size && team !== areas[p-s.size]) ||
      (p%s.size < s.size-1 && team !== areas[p+1]) || (p+s.size < areas.length && team !== areas[p+s.size]);
    const rgb = teamRGB[team], at = 4*p;
    pixels.data[at] = rgb >> 16;
    pixels.data[at+1] = rgb >> 8 & 255;
    pixels.data[at+2] = rgb & 255;
    pixels.data[at+3] = edge ? 202 : s.fog[p] === "2" ? 65 : 35;
  }
  ctx.putImageData(pixels,0,0);
  return tint;
}

function overview(ctx:Context,s:State,scene:Battlefield,ground:HTMLCanvasElement,w:number,h:number) {
  const {left,top,span,sidebar} = gridBox(w,h);
  const bases = knownBases(s), scale = span/s.size;
  const loc = (p:number):Point => [(p%s.size+.5)*scale, (Math.floor(p/s.size)+.5)*scale];
  ctx.fillStyle = "#0a151a"; ctx.fillRect(0,0,w,h);
  ctx.save(); ctx.translate(left,top);
  ctx.imageSmoothingEnabled=false;
  ctx.drawImage(ground,0,0,span,span);
  ctx.drawImage(allianceLayer(s,bases),0,0,span,span);
  ctx.lineWidth=1;
  for(let i=0;i<9;i++){
    ctx.strokeStyle=i===0||i===8?"#719598":"#9ceee21a";
    ctx.beginPath();
    ctx.moveTo(i*span/8,0); ctx.lineTo(i*span/8,span);
    ctx.moveTo(0,i*span/8); ctx.lineTo(span,i*span/8); ctx.stroke();
  }
  ctx.save(); ctx.beginPath(); ctx.rect(0,0,span,span); ctx.clip();
  const seams = new Set(s.heart);
  for (const e of s.entities) {
    const p=e.pos[1]*s.size+e.pos[0];
    if(s.fog[p]==="0" || e.kind==="hq") continue;
    const [x,y]=loc(p);
    if(e.side>=0 && s.fog[p]==="2") {
      ctx.fillStyle=sideColors[s.alliances[e.side]];
      ctx.fillRect(x-1.6,y-1.6,3.2,3.2);
    } else if (e.side<0 && seams.has(p)) {
      ctx.fillStyle="#ffcc5e"; ctx.fillRect(x-1.3,y-1.3,2.6,2.6);
    }
  }
  ctx.strokeStyle="#f1fbff91"; ctx.setLineDash([5,4]); ctx.beginPath();
  scene.corners().forEach(([x,y],i) => i ? ctx.lineTo(x*scale,y*scale) : ctx.moveTo(x*scale,y*scale));
  ctx.closePath(); ctx.stroke(); ctx.restore();
  for (const post of s.posts ?? (s.post ? [s.post] : [])) {
    // The trade post itself is a public landmark; its owner is not.
    const [x,y]=loc(post.pos);
    ctx.save(); ctx.translate(x,y); ctx.rotate(Math.PI/4); ctx.fillStyle="#152632";
    ctx.strokeStyle=post.visible && post.owner!=null ? sideColors[post.owner] : "#ffe590";
    ctx.lineWidth=2; ctx.fillRect(-5,-5,10,10); ctx.strokeRect(-5,-5,10,10); ctx.restore();
  }
  const lab=s.laboratory;
  if (lab) {
    const [x,y]=loc(lab.pos);
    ctx.save(); ctx.translate(x,y);
    ctx.fillStyle="#332955"; ctx.strokeStyle=lab.visible && lab.owner!=null ? sideColors[lab.owner] : "#c5a5ff";
    ctx.lineWidth=2; ctx.fillRect(-7,-7,14,14); ctx.strokeRect(-7,-7,14,14);
    ctx.fillStyle="#f1e7ff"; ctx.fillRect(-1,-5,2,10); ctx.fillRect(-5,-1,10,2); ctx.restore();
  }
  riverMarker(ctx,s,scale,8);
  for(const b of bases) {
    const [x,y] = loc(b.pos);
    ctx.save(); ctx.translate(x,y);
    ctx.fillStyle="#0a1823";ctx.strokeStyle=sideColors[s.alliances[b.side]];
    ctx.lineWidth=2.2;
    if(b.stale) {ctx.setLineDash([3,3]);ctx.globalAlpha=.72;}
    ctx.beginPath(); ctx.arc(0,0,11,0,Math.PI*2); ctx.fill();ctx.stroke();
    emblem(ctx,s,b.side,0,0,18);
    ctx.restore();
  }
  ctx.restore();
  ctx.fillStyle="#dafff1";ctx.font="bold 12px system-ui";
  ctx.fillText("КАРТА АЛЬЯНСОВ",left,top-8);
  ctx.font="11px system-ui";ctx.fillStyle="#abc9c7";
  ctx.fillText("M  к полю    ·    ЛКМ  перейти к точке",left,top+span+17,span);
  if (!sidebar) return;
  const x = left+span+25, y = top+14;
  ctx.fillStyle="#cfe5df"; ctx.font="bold 13px system-ui";
  const allied = teamMode(s.options.layout);
  ctx.fillText(allied ? "СОЮЗЫ" : s.teams.length === 2 ? "ДУЭЛЬ" : "КАЖДЫЙ ЗА СЕБЯ",x,y);
  const row = Math.min(34,Math.max(17,(span-116)/s.teams.length));
  s.alliances.forEach((team,i)=>{
    const line=y+row*(i+1);
    ctx.fillStyle=sideColors[team]; ctx.fillRect(x,line-10,4,14);
    emblem(ctx,s,i,x+18,line-3,18);
    ctx.font="bold 12px system-ui";
    const name = i===0 && s.options.mode==="play" ? "Вы" : s.lan?.players[seatOf(s,i)] ?? generals[profileFor(s.options,i)].name;
    ctx.fillText((allied?"К"+(team+1)+"  ·  ":"")+(seatOf(s,i)+1)+"  "+name+(s.eliminated.includes(i)?"  ×":""),x+34,line,sidebar-55);
  });
  const help = ["◇  Торговый пост   ·   ▪  Жилы", ...(lab ? ["✚  Заброшенная лаборатория"] : []), "Пунктир у штаба: замечен ранее", "Границы — оценка по штабам", "Тёмные клетки — вне обзора"];
  ctx.font="11.5px system-ui";ctx.fillStyle="#99b7b9";
  const start = y + row*s.teams.length+30;
  help.forEach((label,i)=>{if(start+i*17<h-4)ctx.fillText(label,x,start+i*17,sidebar-28);});
}

const stamps = new WeakMap<HTMLCanvasElement, string>();
export function drawStandards(canvas:HTMLCanvasElement,s:State,scene:Battlefield,ground:HTMLCanvasElement) {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = Math.min(2,window.devicePixelRatio || 1);
  const {center, scale}=scene.listener();
  // Do not upload a full transparent layer on every simulation tick. In the
  // isometric view it only changes with the camera, a visible HQ or a public forecast.
  const flags = scene.overview ? [] : s.entities.filter(e => e.kind === "hq" &&
    e.progress === 1 && s.fog[e.pos[1]*s.size + e.pos[0]] === "2");
  const content = scene.overview ? s.tick : flags.map(e => e.side + "." + e.pos).join("/");
  const event = s.result ? null : s.worldEvent;
  const key = [s.match,w,h,ratio,...center,scale,scene.overview,content,event?.pos,event?.phase].join(":");
  if (stamps.get(canvas) === key) return;
  stamps.set(canvas,key);
  if (canvas.width!==Math.round(w*ratio) || canvas.height!==Math.round(h*ratio)) {
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
  }
  const c=canvas.getContext("2d")!;
  c.setTransform(ratio,0,0,ratio,0,0);
  c.clearRect(0,0,w,h);
  if(scene.overview) {
    canvas.setAttribute("aria-label","Карта альянсов");
    overview(c,s,scene,ground,w,h);
    return;
  }
  canvas.setAttribute("aria-label","Знамёна штабов");
  if (event) {
    const location = scene.banner([event.pos%s.size, Math.floor(event.pos/s.size)]);
    riverMarker(c,s,location,11);
  }
  for (const e of flags) {
    const [x,y]=scene.banner(e.pos);
    if(x>-32&&y>0&&x<w&&y<h+28)standard(c,s,e.side,x,y);
  }
}
