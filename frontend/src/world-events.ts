import type { Point, State } from "./types";

export const landscapes = {
  valley: "Речная долина",
  divide: "Водораздел",
  delta: "Дельта",
  archipelago: "Архипелаг",
  lakes: "Озёрный край",
};

export function riverLabel(s: State) {
  const change = s.worldEvent;
  if (!change || s.result) return "";
  const warning = change.phase === "warning";
  const seconds = Math.max(0, Math.ceil(((warning ? change.tick : change.end) - s.tick) / s.hz));
  const title = change.kind === "flood"
    ? warning ? "Паводок через" : "Переправа закрыта ещё"
    : warning ? "Брод откроется через" : "Брод открыт ещё";
  return `${title} ${seconds} с · ${change.pos % s.size}, ${Math.floor(change.pos / s.size)}`;
}

export function riverHUD(button: HTMLButtonElement, s: State) {
  const label = riverLabel(s);
  button.hidden = !label;
  if (!label || button.textContent === label) return;
  button.textContent = label;
  button.dataset.jump = String(s.worldEvent!.pos);
  button.dataset.phase = s.worldEvent!.phase;
  button.title = "Перейти к переправе. При затоплении отряды сойдут на ближайшую сушу.";
}

// Public, server-announced marker only. No drawing or querying unseen actors.
export function riverMarker(c: CanvasRenderingContext2D, s:State, location:number | Point, radius:number) {
  const event = s.worldEvent;
  if (!event || s.result) return;
  c.save();
  if (typeof location === "number") {
    c.translate((event.pos % s.size + .5)*location, (Math.floor(event.pos / s.size) + .5)*location);
  } else c.translate(...location);
  c.fillStyle = "#0f2834";
  c.strokeStyle = event.phase === "warning" ? "#ffd070" : "#7ff0db";
  c.lineWidth = radius > 6 ? 1.8 : 1.3;
  c.beginPath(); c.arc(0,0,radius,0,Math.PI*2); c.fill(); c.stroke();
  c.beginPath();
  const a = radius*.65;
  for (const y of [-a*.35, a*.35]) {
    c.moveTo(-a,y);
    c.bezierCurveTo(-a*.2,y-a, a*.2,y+a, a,y);
  }
  c.stroke();
  c.restore();
}
