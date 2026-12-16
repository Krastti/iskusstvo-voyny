import "./style.css";
import { Lan, roomMenu, type LanReply, type LanRequest } from "./lan";
import { networkMenu, roomLink } from "./network";
import { asPlayer } from "./lan-view";
import { menu, game, help } from "./layout";
import { audio } from "./audio";
import { icon } from "./icons";
import { blazon, generals, layouts, profileFor, recruitForm, recruitOptions, sideColors, teamMode, updateRecruit } from "./match-ui";
import { alerts, coord, eligible, facility, inPlaza, landmarks, landing, modern, plazaAt, postPanel, products, research, shipping } from "./frontier";
import { activeBases, byForest, insideZone, litCell, needsDistrict, requiresMark, works } from "./board";
import { drawStandards, mapPoint } from "./alliances";
import { Battlefield } from "./scene";
import { landscapes, riverHUD, riverMarker } from "./world-events";
import type {
  Building,
  Charge,
  Command,
  Entity,
  Options,
  Order,
  Point,
  Product,
  Resource,
  Team,
  Upgrade,
  Request,
  Response,
  Rules,
  Save,
  State,
} from "./types";
const E = <T extends HTMLElement = HTMLElement>(id: string) =>
  document.getElementById(id) as T;
const app = E("app"),
  dlg = E<HTMLDialogElement>("dialog"),
  toast = E("toast");
const esc = (x: unknown) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ]!,
  );
const names = {
  frontier: "Рубеж",
  valley: "Долина",
  islands: "Острова",
  ridge: "Гребень",
  spark: "Искра",
  bastion: "Бастион",
  oil: "Нефть",
  ore: "Железо",
  wood: "Древесина",
  gold: "Золото",
  crystal: "Кристаллы",
};
const clock = (s: number) =>
  Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
const basic: Building[] = ["hq", "depot", "house", "factory", "lab"];
const advanced: Building[] = ["academy", "well", "station", "airfield", "silo"];
const modernBasic: Building[] = ["hq", "depot", "factory", "yard", "tower"];
const modernAdvanced: Building[] = [...works, ...advanced, "lab", "barracks", "port", "platform"];
const needsYard = new Set<Product>(["academy", "lab", "station", "airfield", "silo", "well", "barracks", ...works]);
const builds = [...new Set([...basic, ...advanced, ...modernBasic, ...modernAdvanced])];
const passengers = new Set<number>();
let development = false, postOpen = false;
let selectedSite: number | undefined;
const mobile = (e: Entity) =>
  e.side >= 0 && !builds.includes(e.kind as Building);
const queues: Record<string, Product[]> = {
  hq: ["worker", "fortify", "carpentry", "carts"],
  factory: ["scout", "guard", "runner", "medic", "heavy"],
  lab: ["armor", "power", "tools"],
  academy: ["drilling", "standard", "disrupt", "nova", "reach1", "reach2", "coordination", "synthesis"],
  silo: ["basic", "pulse", "sun", "fusion"],
  yard: ["gemcraft", "goldcraft", "mining", "goldshafts", "gemshafts", "sawing", "charter", "district1", "district2"],
  port: ["ship"],
};
const upgrades = new Set<Product>(["fortify", "armor", "tools", "power", "carpentry", "carts", "drilling", "standard", "disrupt", "nova", "reach1", "reach2", "gemcraft", "goldcraft", "charter", "coordination", "mining", "goldshafts", "gemshafts", "sawing", "district1", "district2", "synthesis"]);
const isUpgrade = (k: Product): k is Upgrade => upgrades.has(k);
const materials: Resource[] = ["ore", "crystal", "wood", "gold", "oil"];
const available = (s: State) => materials.slice(0, s.generator >= 3 ? 5 : s.generator >= 2 ? 4 : 2);
const truce = (s: State) => s.tick < s.truceUntil;
const stock = (k: Resource, amount: number, title = false) =>
  `<span class="material ${k}" title="${names[k]}">${icon(k)}${title ? names[k] + " " : ""}${amount}</span>`;
const loadColor = {ore: "#d0effe", crystal: "#cb91ff", wood: "#83bc4c", gold: "#ffbf22", oil: "#3de7f5"};

const session = "rts.match",
  diag = new URLSearchParams(location.search).has("diagnostics");
let ws: WebSocket,
  ready = false,
  rules: Rules,
  state: State | null = null,
  scene: Battlefield | null = null,
  saves: Save[] = [];
let selected: number[] = [],
  groups = new Map<number, number[]>(),
  lastGroup = 0,
  lastRecall = 0,
  order: Order | null = null,
  build: Building | null = null;
let dmode = "",
  mode: Options["mode"] = "play",
  toastTimer = 0;
type Outgoing = Request | LanRequest;
const lan = new Lan(app, send, say, showMenu);
const waiting = new Map<
  string,
  { request: Outgoing; timer: number; pos?: Point }
>();
const cached = new Map<string, string>();
function html(id: string, value: string) {
  if (cached.get(id) !== value && E(id)) {
    E(id).innerHTML = value;
    cached.set(id, value);
  }
}
function say(s: string) {
  const area = dlg.open
    ? (dlg.querySelector<HTMLElement>(".dialog-status") ??
      dlg.appendChild(
        Object.assign(document.createElement("p"), {
          className: "dialog-status",
          role: "status",
        }),
      ))
    : toast;
  area.textContent = s;
  area.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => (area.hidden = true), 3700);
}
document.addEventListener("pointerdown", () => audio.unlock());
document.addEventListener("keydown", () => audio.unlock());
function send(request: Outgoing, pos?: Point) {
  if (!ready || ws.readyState !== WebSocket.OPEN) {
    say("Связь с локальной игрой не установлена.");
    return false;
  }
  const id = crypto.randomUUID?.() ?? Math.random().toString(36);
  waiting.set(id, {
    request,
    pos,
    timer: window.setTimeout(() => {
      waiting.delete(id);
      say("Нет подтверждения от сервера. Проверьте состояние перед повтором.");
    }, 6000),
  });
  const compact = ["start", "load", "resume", "create", "join", "recover"].includes(request.type);
  ws.send(JSON.stringify({ ...request, id, ...(compact ? { compact } : {}) }));
  return true;
}
function status() {
  if (E("status"))
    E("status").textContent = ready
      ? "●  Локальный сервер подключён"
      : "○  Подключение к локальному серверу…";
  const cont = app.querySelector<HTMLButtonElement>("[data-ui=continue]");
  if (cont) cont.disabled = !ready || !saves.length;
}
function reconnect() {
  const socket = new WebSocket(
    (location.protocol === "https:" ? "wss:" : "ws:") +
      "//" +
      location.host +
      "/api/ws",
  );
  ws = socket;
  const deadline = setTimeout(() => socket.close(), 6500);
  socket.onmessage = (e) => {
    let r: Response | LanReply;
    try {
      r = JSON.parse(e.data);
    } catch {
      return;
    }
    if (r.type === "ready") {
      clearTimeout(deadline);
      if (!r.rules && !diag) {
        say("Локальный сервер не вернул правила матча.");
        return;
      }
      ready = true;
      rules = r.rules;
      status();
      if (diag) E("diagWs").textContent = "Подключён";
      else if (r.lan) lan.start(r.lan);
      else {
        const match = sessionStorage.getItem(session);
        send(match ? { type: "resume", match } : { type: "list" });
      }
    } else if (r.type === "ack") {
      const p = waiting.get(r.id);
      if (!p) return;
      clearTimeout(p.timer);
      waiting.delete(r.id);
      if (p.request.type === "command") {
        audio.command(r.ok, p.request.command);
        if (r.ok && p.pos) scene?.mark(p.pos);
      }
      if (!r.ok) {
        say(r.message || "Действие отклонено");
        if (p.request.type === "resume") {
          if (lan.info) lan.failedResume();
          else {
            showMenu();
            send({ type: "list" });
          }
        }
      } else {
        if (p.request.type === "leave" && !lan.info) showMenu();
        if (
          ["start", "create", "save", "load", "leave", "surrender", "end"].includes(
            p.request.type,
          )
        )
          closeDialog();
        if (p.request.type === "save") say(r.message || "Сохранено");
      }
    } else if (r.type === "saves") {
      saves = r.saves;
      status();
      if (dmode === "load") loadDialog();
    } else if (r.type === "state") {
      if (!diag) showState(asPlayer(r, state));
    } else if (!diag && lan.info) {
      // A new seat can follow a previous room's closure before its toast expires.
      if (r.type === "lan-seat") toast.hidden = true;
      lan.receive(r);
    }
  };
  socket.onclose = () => {
    clearTimeout(deadline);
    ready = false;
    status();
    for (const p of waiting.values()) clearTimeout(p.timer);
    waiting.clear();
    if (state && !state.result) {
      say(lan.info ? "Связь потеряна. Возвращаемся в свой слот…" : "Связь потеряна. Восстанавливаем матч на паузе…");
      render();
    }
    if (diag) E("diagWs").textContent = "Переподключение…";
    setTimeout(reconnect, 1100);
  };
}
function disarm() {
  order = null;
  build = null;
  scene?.preview(null, null, false);
  scene?.boundary(null);
  scene?.construction(false);
}
function showMenu() {
  audio.leave();
  scene?.destroy();
  scene = null;
  state = null;
  edge = [0, 0];
  keys.clear();
  cached.clear();
  sessionStorage.removeItem(session);
  disarm();
  closeDialog();
  app.innerHTML = menu;
  status();
}
function showState(s: State) {
  // Large spectator maps only. A new match or socket starts with a full frame.
  if (s.delta) {
    if (!state || s.match !== state.match) return;
    const updated = new Set(s.removed);
    for (const e of s.entities) if (e.side < 0) updated.add(e.id);
    for (const e of state.entities) if (e.side < 0 && !updated.has(e.id)) s.entities.push(e);
    s.sea = state.sea;
    s.walls = state.walls;
    s.fog = state.fog;
    s.biomes = state.biomes;
    s.forest = state.forest;
  }
  const fresh = state?.match !== s.match || !E("battle"),
    result = s.result && (fresh || !state?.result);
  state = s;
  if (s.eliminated.includes(0) && s.options.mode === "play") disarm();
  if (fresh) {
    scene?.destroy();
    app.innerHTML = game;
    cached.clear();
    selected = [];
    passengers.clear();
    postOpen = development = false;
    selectedSite = undefined;
    groups.clear();
    disarm();
    try {
      scene = new Battlefield(E<HTMLCanvasElement>("battle"));
    } catch {
      scene = null;
      say("Не удалось создать WebGL 2. Проверьте диагностику.");
    }
    bindField();
  }
  if (!s.lan) sessionStorage.setItem(session, s.match);
  if (s.lan) {
    const guest = s.lan.side !== 0;
    E<HTMLSelectElement>("speed").disabled = guest;
    E<HTMLButtonElement>("pause").disabled = guest && !s.result;
    if (guest) E("pause").title = E("speed").title = "Игровым временем управляет организатор";
  }
  scene?.update(s);
  riverHUD(E<HTMLButtonElement>("riverEvent"), s);
  audio.update(s);
  const keep = selected.filter((id) => s.entities.some((e) => e.id === id));
  if (keep.length !== selected.length) {
    selected = keep;
    scene?.select(keep);
  }
  render();
  if (result) resultDialog();
}
const back = '<button type="button" data-ui="close">Назад</button>';
function open(kind: string, body: string) {
  dmode = kind;
  dlg.innerHTML = body;
  if (!dlg.open) dlg.showModal();
}
function closeDialog() {
  dmode = "";
  if (dlg.open) dlg.close();
}
dlg.addEventListener("close", () => {
  if (!dlg.open) dmode = "";
});
function newDialog(watch: boolean) {
  mode = watch ? "watch" : "play";
  open("new", recruitForm(watch, back));
  updateRecruit(E<HTMLFormElement>("newForm"), watch);
  if (lan.info) {
    dlg.querySelector("h2")!.textContent = "Новая комната LAN";
    dlg.querySelector("button.primary")!.textContent = "Перейти в лобби";
    dlg.querySelector("h2")!.insertAdjacentHTML("afterend",
      '<p class="muted">Выберите генералов для свободных мест. До старта вместо них могут присоединиться друзья.</p>');
  }
}

function loadDialog() {
  open(
    "load",
    `<h2>Загрузить игру</h2><div class="save-list">${saves.length ? saves.map((s, i) => `<button data-load="${i}"><strong>${esc(s.name)}</strong><small>${esc(names[s.options.map])} · ${layouts[s.options.layout ?? "duel"]} · seed ${s.options.seed} · ${clock(s.seconds)} · ${esc(new Date(s.updated).toLocaleString("ru-RU"))}</small></button>`).join("") : "<p>Сохранений пока нет.</p>"}</div><div class="dialog-actions">${back}</div>`,
  );
}
function matchMenu() {
  open(
    "match",
    `<h2>Меню матча</h2><p class="muted">${state?.options.seed == null ? "Код карты откроется после матча" : "Seed: " + state.options.seed}</p>${state?.lan ? roomMenu(state) : ""}<div class="dialog-actions"><button class="primary" data-ui="close">К полю</button>${state?.lan ? state.lan.side === 0 && !state.result ? '<button data-ui="lanFinish">Завершить матч</button>' : "" : '<button data-ui="save">Сохранить</button>'}<button data-ui="settings">Настройки</button><button data-ui="help">Как играть</button>${state && canControl(state) ? '<button data-ui="surrender">Сдаться</button>' : ""}${state && !state.lan && !state.result ? '<button data-ui="end">Завершить матч</button>' : ""}<button data-ui="leave">В главное меню</button></div>`,
  );
}
function insignia(s: State, side?: number) {
  return side == null ? "" : `<span class="event-seal" style="--army:${sideColors[s.alliances[side]]}">${blazon(profileFor(s.options,side))}</span>`;
}
function aiLog() {
  if (state?.options.mode !== "watch") return;
  const s = state;
  const lines = state.events
    .filter((n) => n.text.includes(" · Utility AI · "))
    .slice()
    .reverse();
  open(
    "aiLog",
    `<h2>Решения ИИ</h2><div class="general-grid log-generals">${s.teams.map((t, i) => {
        const p = profileFor(s.options, i), g = generals[p];
        return `<article class="general-card side${i}"><strong>${blazon(p)} ${i+1} · ${esc(t?.name ?? g.name)} · ${g.motto}</strong><div class="general-text"><span>${g.strength} ${g.weakness} ${g.reaction}</span></div></article>`;
      }).join("")}</div><p class="muted">Последние решения генералов. Нажмите на запись, чтобы перейти к месту события.</p><div class="save-list">${
      lines
        .map((n) =>
          n.pos
            ? `<button data-ai-event="${n.id}">${insignia(s,n.commander)}${clock(n.tick / state!.hz)} · ${esc(n.text)}</button>`
            : `<p>${insignia(s,n.commander)}${clock(n.tick / state!.hz)} · ${esc(n.text)}</p>`,
        )
        .join("") || "<p>Подходящих событий пока нет.</p>"
    }</div><div class="dialog-actions">${back}</div>`,
  );
}
function resultDialog() {
  if (!state?.result) return;
  const s = state, { winner, reason } = s.result!;
  const won = winner === s.alliances[0] && (teamMode(s.options.layout) || !s.eliminated.includes(0));
  const title = reason === "Матч завершён организатором" ? "Матч завершён"
    : winner === -1 ? "Ничья" : winner === -2 ? "Поражение: вы сдались"
    : s.options.mode === "play" ? (won ? "Победа" : "Поражение")
    : teamMode(s.options.layout) ? "Победа команды " + (winner + 1)
    : "Победа: " + esc(s.teams.find((_, i) => s.alliances[i] === winner)?.name);
  open(
    "result",
    `<h2>${title}</h2><p>${esc(reason)}</p>${s.options.map === "frontier" && s.options.seed != null ? `<p>Код карты: <strong>${s.options.seed}</strong> · генератор v${s.generator}</p>` : ""}${state.teams.map((t) => (t ? `<p><b>${esc(t.name)}</b> · ${available(s).map(k => stock(k,t.stats[k],true)).join(" ")}<br>Подготовлено: ${t.stats.produced} · Потери: ${t.stats.lost} · Здания: ${t.stats.buildings} · Очки: ${t.stats.score}</p>` : "")).join("")}<div class="dialog-actions">${s.lan ? s.lan.side === 0 ? '<button data-ui="lanClose">Закрыть комнату</button>' : '<button data-ui="leaveYes">Выйти</button>' : '<button class="primary" data-ui="retry">Повторить с теми же условиями</button><button data-ui="leave">В главное меню</button>'}${back}</div>`,
  );
}
function canControl(s: State) {
  return s.options.mode === "play" && !s.result && !s.eliminated.includes(0);
}
function spectator(s: State) {
  return s.options.mode === "watch" || !s.lan && s.eliminated.includes(0);
}
function owned() {
  return state && canControl(state)
    ? state.entities.filter((e) => e.side === 0 && selected.includes(e.id))
    : [];
}
function choose(ids: number[], add = false) {
  passengers.clear();
  development = false;
  selected = [...new Set(add ? selected.concat(ids) : ids)];
  if (ids.length) audio.select();
  scene?.select(selected);
  disarm();
  render();
}
function issue(action: Order, ids: number[], extra: Partial<Command> = {}) {
  if (!ids.length || !state || !canControl(state)) return;
  send(
    { type: "command", command: { action, ids, ...extra } },
    extra.at ?? state?.entities.find((e) => e.id === extra.target)?.pos,
  );
}
function label(k: Entity["kind"] | Product) {
  return k === "ore" || k === "crystal" || k === "wood" || k === "gold" || k === "oil"
    ? names[k] : esc(products(state,rules)?.[k]?.label ?? k);
}
function productButton(k: Product, e: Entity) {
  const owner = state?.teams[0];
  if (k === "synthesis" && !owner?.canSelfStudy) return "";
  if (k === "fusion" && !state?.laboratory && !owner?.canSelfStudy) return "";
  const p = k === "sun" && owner?.campaign ? owner.sunPrice
    : k === "fusion" && owner?.campaign ? owner.fusionPrice : products(state,rules)[k];
  if (!owner?.industry && [...works, "mining", "goldshafts", "gemshafts", "sawing", "district1", "district2"].includes(k)) return "";
  if (!owner?.campaign && ["platform", "charter", "coordination"].includes(k)) return "";
  if (!p || !state || (state.generator < 2 && (p.gold || p.wood))) return "";
  const b = builds.includes(k as Building), u = isUpgrade(k), t = state.teams[0];
  if (!t) return "";
  const missing = materials.find(r => t[r] < p[r]);
  const charge = k in rules.charges;
  const campaignNeed = t.campaign && rules.campaign.requires[k];
  const need = campaignNeed || (k === "well" ? "drilling" : charge ? rules.charges[k as Charge] : u ? rules.tech[k] : null);
  if (k === "port" && !state.sea?.length) return "";
  const latest = modern(state);
  const missingResearch = latest && (p.gold && !t.upgrades.includes("goldcraft") ? "goldcraft"
    : p.crystal && !t.upgrades.includes("gemcraft") ? "gemcraft" : null);
  const yard = state.entities.some(i => i.side === 0 && i.kind === "yard" && i.progress >= 1);
  const reason = e.progress < 1 ? "Стройка"
    : latest && (rules.yardRequired?.includes(k) ?? needsYard.has(k)) && !yard ? "Постройте строительный двор"
    : missingResearch ? "Сначала: " + label(missingResearch)
      + (need && need !== missingResearch && !t.upgrades.includes(need) ? " → " + label(need) : "")
    : k === "ship" && (e.shipReady || t.ship?.port === e.id || e.queue.length) ? "Судно уже заказано"
    : k === "fusion" && !t.upgrades.includes("synthesis")
      ? t.canSelfStudy ? "Изучите в центре или захваченной лаборатории" : "Изучите в захваченной лаборатории"
    : need && !t.upgrades.includes(need) ? "Нужно: " + label(need)
    : works.some(kind => kind === k) && state.entities.filter(i => i.side === 0 && i.kind === k).length >= activeBases(state).length
      ? "Одно здание этого типа на действующий штаб"
    : k === "coordination" && state.tick < rules.campaign.support.unlock*state.hz ? "Доступно с " + clock(rules.campaign.support.unlock)
    : (k === "sun" || k === "fusion") && t.sunReserved ? "Места уже заняты зарядом"
    : charge && e.queue.length ? "Идёт подготовка"
    : u && (t.upgrades.includes(k) || t.labJob?.product === k ||
       state.entities.some(i => i.side === 0 && i.queue.some(q => q.product === k)))
      ? t.upgrades.includes(k) ? "Изучено" : "В очереди"
    : missing ? `${names[missing]}: ещё ${p[missing] - t[missing]}`
    : !b && e.queue.length >= rules.maxQueue ? "Очередь заполнена"
    : p.pop > 0 && t.pop + p.pop > t.cap ? latest ? "Нет мест в армии" : "Нужно жильё" : "";
  const price = materials.filter(r => p[r]).map(r => stock(r,p[r])).join(" ");
  const slots = latest && p.pop ? ` · мест: ${p.pop}` : "";
  const fee = t.campaign && rules.campaign.upkeep[k];
  const seconds = b && t.upgrades.includes("carpentry") ? p.seconds / 2 : p.seconds;
  return `<button data-product="${k}" title="${label(k)} · ${esc(p.description)}${reason ? " · " + reason : ""}"
    ${reason ? "disabled" : ""} class="${build === k ? "armed" : ""}">
    <b>${icon(k)} ${k === "academy" ? "Исслед. центр" : label(k)}</b><small>${price} · ${seconds} с${slots}</small>
    ${k === "synthesis" ? "<small>Реактор · без захвата</small>" : ""}
    ${fee ? `<small>Содержание: ${fee} зол. / ${rules.campaign.period} с</small>` : ""}
    ${reason ? `<small class="reason">${reason}</small>` : ""}</button>`;
}
function tradeButtons(s: State) {
  if (s.generator < 2 || !s.teams[0]) return "";
  return (["wood", "gold"] as const).map(k => {
    const [cost, receive, amount] = rules.barter[k];
    const short = cost - s.teams[0]![k];
    const tech = modern(s) ? [research(k), research(receive)].find(need => need && !s.teams[0]!.upgrades.includes(need)) : null;
    const why = tech ? "Сначала: " + label(tech) : short > 0 ? names[k] + ": ещё " + short : "";
    return `<button data-trade="${k}" ${why?"disabled":""} title="Обменять ${names[k]} на ${names[receive]}">
      <b>${icon("trade")} Обмен</b><small>${stock(k,cost,true)} → ${stock(receive,amount,true)}</small>
      ${why?`<small class="reason">${why}</small>`:""}</button>`;
  }).join("");
}
function wallet(t:Team, i:number, s:State) {
  const watch = spectator(s);
  const payroll = t.campaign && t.upkeep ? `<small class="payroll${t.unpaid?" late":""}">−${t.upkeep}/${rules.campaign.period}с${t.unpaid?" !":""}</small>` : "";
  const items = available(s).map((k,j) => `<span class="wallet-item ${k}" title="${names[k]} · За минуту: +${t.income[j]}">
    ${icon(k,watch ? 15:20)} <span>${watch ? "" : `<small>${names[k]}</small>`}<b>${t[k]}</b>${k==="gold" ? payroll : ""}${watch ? "" : `<small class="rate">+${t.income[j]}/м</small>`}</span></span>`);
  const reserved = t.reserved ?? 0, free = Math.max(0, t.cap - t.pop);
  const army = modern(s)
    ? `<span class="army-limit" title="Бойцы: ${t.pop-reserved}. Резерв очередей и зарядов: ${reserved}. Свободно: ${free} из ${t.cap}.">${icon("people")} ${watch ? t.pop + "/" + t.cap : "Армия " + t.pop + "/" + t.cap + (reserved ? " · резерв " + reserved : "") + (t.sunReserved ? " (заряд " + t.sunPrice.pop + ")" : "")}</span>`
    : `<span title="Население: занято / доступно">${icon("people")} ${t.pop}/${t.cap}</span>`;
  return `<div class="team-stat">${watch ? `<b class="side${i}">${i+1} · ${esc(t.name)}</b>` : ""}
      ${items.join("")}${army}
      ${canControl(s) && i === 0 ? `<button data-ui="idle" title="Выбрать свободного рабочего · I">${icon("worker")} Свободно: ${t.idle.length} <kbd>I</kbd></button>` : ""}</div>`;
}
function resourceDetails(e: Entity, s:State) {
  const k = e.kind as Resource;
  const known = s.fog[cell(e.pos)] === "2";
  const amount = k === "wood" ? `Сборов осталось: ${e.hp} из ${e.maxHp}` : `Запас в клетке: ${e.hp} / ${e.maxHp}`;
  const cactus = s.biomes[cell(e.pos)] === "s";
  const usage = {
    oil: "Конечная залежь. Нефть нужна для рейсов, разведки и подготовки зарядов.",
    wood: `Плотники в штабе или обмен на железо. Рост от ${s.regrowSeconds} с рядом с двумя ${cactus ? "кактусами" : "деревьями"}.`,
    gold: modern(s) ? "Для титанов, казарм и поздних исследований." : "Повозки в штабе или обмен на кристаллы на складе.",
    ore: modern(s) ? "Для строительства, найма и исследований." : "Для строительства, найма и ремонта.",
    crystal: modern(s) ? "Для стрелков, технологий и продвинутых зданий." : "Для мастерской, найма и улучшений.",
  }[k];
  const tech = research(k);
  const lock = modern(s) && canControl(s) && tech && !s.teams[0]?.upgrades.includes(tech);
  return `<h3 class="${k}">${icon(k,20)} ${k === "wood" ? cactus ? "Кактус" : "Дерево" : label(e.kind)}</h3>
    <div>${known ? amount : "Последние данные · " + amount}</div>
    <progress max="${e.maxHp}" value="${e.hp}"></progress><small>${lock && tech ? "Добыча закрыта. Сначала изучите: " + label(tech) + "." : modern(s) && k === "wood" ? "Стройка, ремонт зданий, исследования и торговля." : usage}</small>`;
}
function render() {
  if (!state || !E("economy")) return;
  const s = state;
  html("post", postPanel(s, rules, postOpen, canControl(s), selectedSite));
  html("alerts", alerts(s, rules, canControl(s)));
  E("economy").classList.toggle("economy-wide", s.teams.length > 2 && spectator(s));
  E("economy").classList.toggle("economy-eight", s.teams.length === 8 && spectator(s));
  html("economy", s.teams.map((t, i) => t && (i === 0 || spectator(s)) ? wallet(t,i,s) : "").join(""));
  html("pause", s.paused ? icon("play") + " Продолжить" : icon("pause") + " Пауза");
  E("truce").hidden = !truce(s) || !!s.result;
  html("truce", `${icon("hold",15)} Перемирие · ${clock(Math.ceil((s.truceUntil-s.tick)/s.hz))}`);
  E("truce").title = "Стройка и разведка доступны. До 2:00 нельзя атаковать.";
  E<HTMLSelectElement>("speed").value = String(s.speed);
  E("fieldInfo").title = s.options.seed == null ? "Код карты откроется после матча" : `Seed: ${s.options.seed}`;
  E("fieldInfo").dataset.room = s.lan ? `LAN · место ${s.lan.side + 1} · ${s.lan.side ? "скорость у хоста" : "организатор"}${s.lan.offline.length ? " · нет связи: " + s.lan.offline.map(i=>i+1).join(", ") : ""}` : "";
  html(
    "fieldInfo",
    `${esc(s.geography ? landscapes[s.geography] : names[s.options.map])} · ${s.size} × ${s.size} · ${layouts[s.options.layout ?? "duel"]} · ${clock(s.tick / s.hz)}${s.limit ? " / " + clock(s.limit / s.hz) : ""}${!ready ? " · Нет связи" : s.result ? " · Матч окончен" : s.paused ? " · Пауза" : ""}`,
  );
  const workerSelected = owned().some(u => u.kind === "worker");
  html(
    "guide",
    s.result
      ? 'Матч окончен. <button data-ui="result">Показать итог</button>'
      : order === "build" && build
        ? `${label(build)} · ${s.teams[0]?.campaign ? !needsDistrict(build) ? "Можно строить вне зоны штаба" : build === "sawmill" ? "В зоне штаба, вплотную к густому лесу" : "Зелёная граница: " + s.teams[0].buildRadius + " кл. от штаба" : "ЛКМ подтвердить"} · Esc отменить`
        : order === "support" || (order === "activate" && requiresMark(s.teams[0], owned()[0])) ? "Выберите клетку в бирюзовой подсветке дрона · Esc отменить"
        : order === "drone" ? "Обзор: ЛКМ или ПКМ по карте · Esc отменить"
        : order === "activate" ? `ЛКМ или ПКМ по видимой области · Дальность ${s.teams[0]?.radius} кл. · Esc отменить`
        : order === "transport" || order === "sail" ? "Высадка: ЛКМ или ПКМ по зелёной метке · Esc отменить"
        : order
          ? `Укажите цель: ${order === "advance" ? "движение с атакой" : order === "patrol" ? "патруль" : "точка сбора"} · Esc отменить`
          : s.options.mode === "play" && s.eliminated.includes(0)
            ? s.lan ? "Вы выбыли. Матч продолжается без доступа к чужому обзору." : "Вы выбыли. Матч продолжается в режиме наблюдения."
            : s.options.mode === "watch" ? `WASD · камера M · карта альянсов${s.options.map === "frontier" && s.options.seed != null ? " Код карты: " + s.options.seed : ""}`
            : workerSelected
              ? "ПКМ по источнику: добывать · ПКМ по земле: идти"
              : !selected.length && truce(s)
                ? "Нажмите <kbd>I</kbd>, чтобы выбрать свободного рабочего"
                : s.lan?.side ? "WASD · камера ПКМ · приказ Пауза у организатора" : "WASD · камера ПКМ · приказ Пробел · пауза",
  );
  E("ordersLabel").textContent = spectator(s) ? "СТОРОНЫ МАТЧА" : "ПРИКАЗЫ";
  E("orders").hidden = spectator(s);
  E("aiLog").hidden = s.options.mode !== "watch";
  if (spectator(s)) {
    const overview = s.teams
      .map((team, side) => {
        const own = s.entities.filter((i) => i.side === side);
        const hq = own.filter((i) => i.kind === "hq" && i.progress === 1);
        const hp = hq.reduce((n, i) => n + i.hp, 0);
        const max = hq.reduce((n, i) => n + i.maxHp, 0);
        const force = own.filter(
          (i) => mobile(i) && i.kind !== "worker",
        ).length;
        const p = profileFor(s.options, side);
        return `<div class="observer-side side${side}">${side === 0 && s.options.mode === "play" ? '<span class="player-blazon">◈</span>' : blazon(p)} <span><b>${side+1} · ${esc(team?.name)}</b>${teamMode(s.options.layout) ? " · К" + (s.alliances[side] + 1) : ""} · ${s.eliminated.includes(side) ? "Выбыл" : `Штабы ${hq.length} · Бойцы ${force}`}<small title="${hp}/${max} ОЗ штабов">${esc(team?.goal)}${team?.reason ? " · " + esc(team.reason) : ""}</small></span></div>`;
      })
      .join("");
    html("observer", overview);
  }
  html(
    "events",
    s.events
      .slice(-6)
      .reverse()
      .map((n) =>
        n.pos
          ? `<button data-event="${n.id}"><time>${clock(n.tick / s.hz)}</time>${insignia(s,n.commander)}${esc(n.text)}</button>`
          : `<p class="event"><time>${clock(n.tick / s.hz)}</time>${insignia(s,n.commander)}${esc(n.text)}</p>`,
      )
      .join("") || '<span class="muted">Нет событий</span>',
  );
  const a = s.entities.filter((e) => selected.includes(e.id)),
    e = a[0];
  const status = e && works.some(kind => kind === e.kind) && e.side === 0 && e.progress === 1
    ? s.entities.some(u => u.mineId === e.id) ? "Рабочий назначен" : "Нет рабочего"
    : e?.order ?? "";
  html(
    "inspect",
    e && a.length === 1 && e.side < 0 ? resourceDetails(e, s) : e
      ? `<h3>${a.length > 1 ? `Выбрано: ${a.length}` : icon(e.kind,20) + " " + label(e.kind)}</h3><span>${a.length === 1 ? `Здоровье: ${e.hp}/${e.maxHp}` : `Рабочих: ${a.filter((i) => i.kind === "worker").length}`}</span>${a.length === 1 ? `<br><progress max="${e.maxHp}" value="${e.hp}"></progress><small>${e.offline ? "Отключено: "+Math.ceil((e.offline-s.tick)/s.hz)+" с" : esc(status)}${e.waiting ? " · в очереди " + e.waiting : ""}${e.cargo ? " · несёт " + e.cargo.amount + " (" + esc(names[e.cargo.kind]) + ")" : ""}</small>${e.progress < 1 ? `<small>Строительство: ${Math.floor(e.progress * 100)}%</small>` : ""}${e.queue.length ? `<div class="queue">${e.queue.map((q, i) => `<button data-cancel="${i}" ${owned().length ? "" : "disabled"} title="Отменить · полный возврат">${label(q.product)} ${Math.floor(q.progress * 100)}% ×</button>`).join("")}</div>` : ""}` : ""}`
      : !canControl(s) ? '<p class="muted">Нажмите на объект, чтобы узнать его запас или состояние.</p>'
      : '<p class="muted">ЛКМ по объекту или рамкой по отрядам. Правой кнопкой отдайте приказ.</p>',
  );
  const own = owned(),
    o = own[0],
    units = own.some(mobile),
    worker = own.find((i) => i.kind === "worker");
  const b = (action: Order, text: string, key="") => {
    const waiting = action==="advance" && truce(s);
    return `<button data-order="${action}" class="${order===action?"armed":""}" ${waiting?"disabled":""}>
      ${icon(action)} ${text} ${key?`<kbd>${key}</kbd>`:""}
      ${waiting ? '<small class="reason">Перемирие до 2:00</small>' : ""}</button>`;
  };
  if (spectator(s)) return;
  if (o?.kind === "airfield" || o?.kind === "port") {
    const nearby = eligible(s, rules, o);
    for (const id of passengers) if (!nearby.some(u => u.id === id)) {
      passengers.delete(id);
      // Do not silently dispatch a different group if somebody walked away.
      if (order === "transport" || order === "sail") {
        disarm();
        say("Пассажир отошёл. Проверьте состав рейса.");
      }
    }
  }
  const inspectSource = e?.side === -1 && s.fog[cell(e.pos)] === "2";
  const idle = s.teams[0]?.idle.length;
  const tech = e && research(e.kind);
  const locked = modern(s) && tech && !s.teams[0]?.upgrades.includes(tech);
  const empty = inspectSource
    ? `<button data-gather="${e.id}" ${idle && e.hp && !locked ? "" : "disabled"}>${icon("worker")} Отправить рабочего
       ${locked && tech ? `<small>Сначала: ${label(tech)}</small>` : !e.hp ? '<small>Запас исчерпан</small>' : idle ? "" : "<small>Нет свободных рабочих</small>"}</button>`
    : `<button data-ui="idle" title="Следующий свободный рабочий">${icon("worker")} Выбрать рабочего <kbd>I</kbd></button>`;
  html("orders", o ? units ? [
      ...(own.some(i => mobile(i) && i.kind!=="worker" && i.kind!=="medic") ? [b("advance","С атакой","F")] : []),
      b("patrol","Патруль","P"), b("stop","Стоп","Q"), b("hold","Удерживать","H"),
      ...(worker && s.generator >= 3 ? [`<button data-ui="projects" class="projects">${icon(development?"house":"academy")} ${development?"Базовые здания":"Развитие"}<small>${development?"← Назад":"Технологии и транспорт →"}</small></button>`] : []),
      ...(worker ? (modern(s) ? development ? modernAdvanced : modernBasic : development ? advanced : basic).map(k => productButton(k,worker)) : []),
    ].join("") : own.length === 1 ? o.progress < 1
      ? `<button data-cancel="" title="Возврат ${Math.round(rules.refund * 100)}%">Отменить стройку</button>`
      : o.offline || o.charge ? facility(s,rules,o,s.teams[0]!,passengers)
      : [
          facility(s,rules,o,s.teams[0]!,passengers),
          ...(o.kind === "hq" || o.kind === "factory" ? [b("rally","Точка сбора")] : []),
          ...(queues[o.kind] ?? []).map(k => productButton(k,o)),
          ...(o.kind==="depot" ? [tradeButtons(s)] : []),
          ...(o.kind==="house" ? ['<p class="muted">Жильё увеличивает лимит населения.</p>'] : []),
        ].join("") : "" : canControl(s) ? empty + `<button data-ui="home">${icon("hq")} К штабу</button>` : "");
}
const cell = ([x, y]: Point) => y * (state?.size ?? 64) + x;
function adjacent(i: number) {
  const size = state?.size ?? 64, x = i % size;
  return [x > 0 ? i - 1 : -1, x < size - 1 ? i + 1 : -1, i - size, i + size].filter(
    (n) => n >= 0 && n < size * size,
  );
}
let accessCache: { match: string; key: string; reached: Uint8Array; blocked: Set<number> } | null =
  null;
function canBuild(p: Point) {
  const worker = owned().find((i) => i.kind === "worker");
  if (!state || !worker) return false;
  const goal = cell(p);
  if (
    state.fog[goal] !== "2" || !insideZone(state, build, p) ||
    (build === "sawmill" && !byForest(state,p)) ||
    (build === "port" && !adjacent(goal).some(q => state!.sea?.includes(q))) ||
    inPlaza(state, p, rules) || state.walls.includes(goal) || state.bridges.includes(goal) ||
    state.entities.some((e) => cell(e.pos) === goal)
  )
    return false;
  const fixed = state.entities.filter((e) => !mobile(e)).map((e) => cell(e.pos));
  const key = [state.terrainRevision, cell(worker.pos), ...fixed].join(",");
  if (accessCache?.match !== state.match || accessCache.key !== key) {
    // Match the server's known static blockers; moving units are not walls.
    const reached = new Uint8Array(state.size ** 2);
    const blocked = new Set(state.walls);
    for (const i of fixed) blocked.add(i);
    const q = [cell(worker.pos)];
    reached[q[0]] = 1;
    for (let cursor = 0; cursor < q.length; cursor++)
      for (const next of adjacent(q[cursor]))
        if (!reached[next] && !blocked.has(next)) {
          reached[next] = 1;
          q.push(next);
        }
    accessCache = { match: state.match, key, reached, blocked };
  }
  if (state.teams[0]?.industry) {
    const neighbours = adjacent(goal), {blocked} = accessCache;
    if (state.entities.some(e => e.side === 0 && ["hq","factory",...works].includes(e.kind)
        && neighbours.includes(cell(e.pos)) && adjacent(cell(e.pos)).every(q => q === goal || blocked.has(q))))
      return false;
  }
  return adjacent(goal).some((i) => accessCache!.reached[i] === 1);
}
function describeCell(p:Point) {
  if(!state || state.fog[cell(p)]==="0")return "";
  const i=cell(p);
  const plaza = plazaAt(state, p, rules);
  if (plaza) return plaza === state.laboratory ? "Заброшенная лаборатория" : "Торговый пост";
  if(state.bridges.includes(i))return "Переправа";
  if(state.river.includes(i))return "Река";
  if(state.lakes.includes(i))return "Озеро";
  if(state.sea?.includes(i))return "Море";
  if (state.forest?.includes(i)) return "Густой лес · нельзя рубить или пройти";
  return state.walls.includes(i) ? "Скала" : ({s:"Пустыня", f:"Лес", e:"Опушка", n:"Снег"} as Record<string,string>)[state.biomes[i]] ?? "";
}
let drag: Point | null = null;
function toggleAlliances() {
  if (!scene || !state) return;
  keys.clear();
  edge = [0, 0];
  drag = null;
  E("selection").hidden = true;
  scene.overview = !scene.overview;
  E("alliances").setAttribute("aria-pressed", String(scene.overview));
  lastMap = -Infinity;
}
function bindField() {
  const canvas = E<HTMLCanvasElement>("battle"),
    field = E("field"),
    box = E("selection"),
    mini = E<HTMLCanvasElement>("mini");
  drag = null;
  // Standard RTS right-click and the prompted left-click confirm the same order.
  // Never silently cancel it or pick a different group of moving passengers.
  function confirmAbility(pos: Point): boolean {
    if (order !== "drone" && order !== "transport" && order !== "sail" && order !== "activate" && order !== "support") return false;
    const source = owned()[0], team = state?.teams[0];
    if (!source || !state || !team) {
      disarm();
      say("Выберите своё здание.");
      return true;
    }
    const fog = state.fog[cell(pos)];
    const marine = order === "sail", transport = marine || order === "transport";
    if (order === "transport" && team.heliRadius &&
        Math.hypot(source.pos[0]-pos[0],source.pos[1]-pos[1]) > team.heliRadius) {
      say(`Дальность вертолёта: ${team.heliRadius} кл. от аэродрома.`);
      return true;
    }
    if (transport && !landing(state, pos, passengers.size, marine)) {
      say(!passengers.size ? "Выберите пассажиров."
        : fog === "0" ? "Сначала разведайте место высадки."
        : marine ? "Для высадки нужен свободный берег." : "Нет места для группы. Выберите свободную сушу.");
      return true;
    }
    if (requiresMark(team, source) && !litCell(state, team, pos)) {
      say("Клетка без подсветки. Выберите область активного дружественного дрона.");
      return true;
    }
    if (order === "activate") {
      const d = Math.hypot(source.pos[0] - pos[0], source.pos[1] - pos[1]);
      if (d > team.radius || fog !== "2") {
        say(d > team.radius ? `Вне границы: дальность ${team.radius} кл.` : "Сначала разведайте область.");
        return true;
      }
    }
    issue(order, [source.id, ...(transport ? passengers : [])], {at:pos});
    passengers.clear();
    disarm();
    render();
    return true;
  }
  let clickAt = 0,
    lastId = 0;
  canvas.addEventListener("pointerdown", (e) => {
    if (scene?.overview && state) {
      if (e.button === 0) {
        const pos = mapPoint(canvas.getBoundingClientRect(), state.size, e.clientX, e.clientY);
        if (pos) { scene.center(pos); toggleAlliances(); }
      }
      return;
    }
    if (e.button === 0) {
      drag = [e.clientX, e.clientY];
      canvas.setPointerCapture(e.pointerId);
    }
  });
  canvas.addEventListener("pointermove", (e) => {
    if (scene?.overview) {edge = [0,0]; return;}
    const pick = scene?.pick(e.clientX, e.clientY);
    const object = state?.entities.find((i) => i.id === pick?.id);
    E("cursorCell").textContent = pick
      ? [
          object?.kind === "wood" ? state?.biomes[cell(pick.pos)] === "s" ? "Кактус" : "Дерево"
            : object ? label(object.kind) : describeCell(pick.pos),
          pick.pos.join(" : "),
        ]
          .filter(Boolean)
          .join(" · ")
      : "";
    if (build && scene)
      scene.preview(build, pick?.pos ?? null, !!pick && canBuild(pick.pos));
    if (scene && state && (order === "transport" || order === "sail")) {
      const source = owned()[0], radius = state.teams[0]?.heliRadius;
      const inReach = pick && (!source || order === "sail" || !radius ||
        Math.hypot(source.pos[0]-pick.pos[0],source.pos[1]-pick.pos[1]) <= radius);
      scene.preview(order === "sail" ? "port" : "airfield", pick?.pos ?? null,
        !!inReach && !!pick && landing(state,pick.pos,passengers.size,order === "sail"));
    }
    if (!drag || order) return;
    const rect = field.getBoundingClientRect();
    const [x, y] = drag;
    const w = Math.abs(e.clientX - x),
      h = Math.abs(e.clientY - y);
    box.hidden = Math.hypot(w, h) < 7;
    Object.assign(box.style, {
      left: Math.min(x, e.clientX) - rect.left + "px",
      top: Math.min(y, e.clientY) - rect.top + "px",
      width: w + "px",
      height: h + "px",
    });
  });
  canvas.addEventListener("pointercancel", () => {
    drag = null;
    box.hidden = true;
  });
  canvas.addEventListener("pointerup", (e) => {
    const begin = drag;
    drag = null;
    box.hidden = true;
    if (!begin || e.button !== 0 || !state || !scene) return;
    const hit = scene.pick(e.clientX, e.clientY),
      own = owned();
    if (order) {
      if (!hit) return;
      if (confirmAbility(hit.pos)) return;
      if (order === "build" && build) {
        if (!canBuild(hit.pos)) {
          const terrain = describeCell(hit.pos);
          say(!insideZone(state,build,hit.pos) ? "Вне зоны стройки. Подведите рабочего ближе к действующему штабу."
            : state.fog[cell(hit.pos)]!=="2" ? "Сначала разведайте место стройки."
            : build === "sawmill" && !byForest(state, hit.pos) ? "Выберите клетку вплотную к густому лесу."
            : terrain ? terrain + ": здесь нельзя строить."
            : hit.id ? "Клетка занята. Выберите свободное место."
            : "Рабочий не может подойти к этой клетке.");
          return;
        }
        const worker = own.find((i) => i.kind === "worker");
        if (worker)
          issue("build", [worker.id], {
            product: build,
            at: hit.pos,
            append: e.shiftKey,
          });
      } else
        issue(
          order,
          own
            .filter((i) =>
              order === "rally"
                ? i.kind === "hq" || i.kind === "factory"
                : mobile(i),
            )
            .map((i) => i.id),
          { at: hit.pos, append: e.shiftKey },
        );
      disarm();
      render();
      return;
    }
    if (Math.hypot(e.clientX - begin[0], e.clientY - begin[1]) >= 7) {
      const got = scene.box(begin[0], begin[1], e.clientX, e.clientY);
      choose(
        state.entities
          .filter(
            (i) =>
              got.includes(i.id) &&
              mobile(i) &&
              (state && spectator(state) || i.side === 0),
          )
          .map((i) => i.id),
        e.shiftKey,
      );
      return;
    }
    const one = state.entities.find((i) => i.id === hit?.id);
    if (!one) {
      const site = hit && plazaAt(state, hit.pos, rules);
      if (site) {
        selectedSite = site.pos;
        postOpen = true;
        render();
        return;
      }
      if (!e.shiftKey) choose([]);
      return;
    }
    const now = performance.now();
    if (one.id === lastId && now - clickAt < 330 && mobile(one)) {
      const [a, b] = scene.bounds();
      choose(
        state.entities
          .filter(
            (i) =>
              i.kind === one.kind &&
              i.side === one.side &&
              i.pos[0] >= a[0] &&
              i.pos[0] <= b[0] &&
              i.pos[1] >= a[1] &&
              i.pos[1] <= b[1],
          )
          .map((i) => i.id),
        e.shiftKey,
      );
      lastId = 0;
    } else {
      choose([one.id], e.shiftKey);
      lastId = one.id;
      clickAt = now;
    }
  });
  canvas.addEventListener("pointerleave", () => {
    E("cursorCell").textContent = "";
    edge = [0, 0];
    if (build || order === "transport" || order === "sail") scene?.preview(null, null, false);
  });
  canvas.addEventListener("mousemove", (e) => {
    if (scene?.overview) return;
    const r = field.getBoundingClientRect();
    edge = [
      e.clientX - r.left < 17 ? -1 : r.right - e.clientX < 17 ? 1 : 0,
      e.clientY - r.top < 17 ? -1 : r.bottom - e.clientY < 17 ? 1 : 0,
    ];
  });
  canvas.addEventListener("contextmenu", (e) => {
    if (scene?.overview) {e.preventDefault();return;}
    e.preventDefault();
    if (order) {
      const pick = scene?.pick(e.clientX, e.clientY);
      if (pick && confirmAbility(pick.pos)) return;
      disarm();
      render();
      return;
    }
    const hit = scene?.pick(e.clientX, e.clientY),
      own = owned(),
      units = own.filter(mobile);
    if (!hit || !own.length) return;
    const target = state?.entities.find((i) => i.id === hit.id);
    if (units.length) {
      if (target && (target.side < 0 || state?.alliances[target.side] !== state?.alliances[0])) {
        const active = units.filter((i) =>
          target.side < 0
            ? i.kind === "worker"
            : i.kind !== "worker" && i.kind !== "medic",
        );
        if (!active.length) {
          say(
            target.side < 0
              ? "Для добычи выберите рабочего."
              : "Выберите боевые отряды.",
          );
          return;
        }
        issue(
          "interact",
          active.map((i) => i.id),
          { target: target.id, append: e.shiftKey },
        );
      } else if (
        target &&
        !mobile(target) &&
        units.some((i) => i.kind === "worker")
      )
        issue(
          "interact",
          units.filter((i) => i.kind === "worker").map((i) => i.id),
          { target: target.id, append: e.shiftKey },
        );
      else
        issue(
          "move",
          units.map((i) => i.id),
          { at: hit.pos, append: e.shiftKey },
        );
    } else if (!target) {
      const buildings = own.filter(
        (i) => i.kind === "hq" || i.kind === "factory",
      );
      if (buildings.length === 1)
        issue("rally", [buildings[0].id], { at: hit.pos });
      else if (buildings.length > 1)
        say("Выберите одно здание для точки сбора.");
    }
  });
  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      if (!scene?.overview) scene?.zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12);
    },
    { passive: false },
  );
  const miniCell = (e: MouseEvent): Point => {
    const r = mini.getBoundingClientRect(), size = state?.size ?? 64;
    return [
      Math.max(
        0,
        Math.min(size - 1, Math.floor(((e.clientX - r.left) / r.width) * size)),
      ),
      Math.max(
        0,
        Math.min(size - 1, Math.floor(((e.clientY - r.top) / r.height) * size)),
      ),
    ];
  };
  mini.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    if (!scene?.overview) confirmAbility(miniCell(e));
  });
  mini.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    if (scene?.overview) toggleAlliances();
    mini.setPointerCapture(e.pointerId);
    scene?.center(miniCell(e));
  });
  mini.addEventListener("pointermove", (e) => {
    if (mini.hasPointerCapture(e.pointerId)) scene?.center(miniCell(e));
  });
}
let edge: Point = [0, 0],
  idle = 0;
const keys = new Set<string>();
function frame(now: number) {
  requestAnimationFrame(frame);
  const dt = Math.min(0.05, (now - lastFrame) / 1000);
  lastFrame = now;
  if (!scene || !state) return;
  if (!dlg.open && !scene.overview) {
    const x = (keys.has("KeyD") ? 1 : 0) - (keys.has("KeyA") ? 1 : 0) + edge[0],
      y = (keys.has("KeyS") ? 1 : 0) - (keys.has("KeyW") ? 1 : 0) + edge[1];
    if (x || y) scene.pan(x * dt * 14, y * dt * 14);
  }
  const chart = scene.overview;
  E("field").classList.toggle("overview", chart);
  if (!chart) drawStandards(E<HTMLCanvasElement>("standards"), state, scene, miniGround);
  if (now - lastMap < 90) return;
  lastMap = now;
  const c = E<HTMLCanvasElement>("mini")?.getContext("2d");
  if (!c) return;
  const listener = scene.listener();
  audio.listen(state, listener.center, listener.scale);
  drawMini(c, state, scene);
  if (chart) drawStandards(E<HTMLCanvasElement>("standards"), state, scene, miniGround);
}
const miniGround = document.createElement("canvas");
let miniMatch = "", miniFog = "", miniTerrain: Uint8Array;
function drawMini(c: CanvasRenderingContext2D, s: State, battle: Battlefield) {
  const size = s.size, scale = c.canvas.width / size;
  const g = miniGround.getContext("2d")!;
  const terrainKey = s.match + ":" + s.terrainRevision;
  if (miniMatch !== terrainKey || miniGround.width !== size) {
    miniMatch = terrainKey;
    miniGround.width = miniGround.height = size;
    miniTerrain = new Uint8Array(size ** 2);
    for (const w of s.walls) miniTerrain[w] = 1;
    for (const w of s.forest ?? []) miniTerrain[w] = 4;
    for (const w of s.river) miniTerrain[w] = 2;
    for (const w of s.lakes) miniTerrain[w] = 2;
    for (const w of s.sea ?? []) miniTerrain[w] = 2;
    for (const w of s.bridges) miniTerrain[w] = 3;
    miniFog = "";
  }
  if (miniFog !== s.fog) {
    const data = g.createImageData(size, size), colors = [[12,25,29], [36,51,55], [56,70,70], [28,75,99], [128,101,63], [59,91,81], [112,136,122], [36,139,175], [242,196,116]];
    for (let i = 0; i < miniTerrain.length; i++) {
      const f = s.fog.charCodeAt(i);
      const rgb = !miniTerrain[i] && f !== 48 && s.biomes[i] === "s" ? (f === 50 ? [199,148,82] : [98,79,53])
        : !miniTerrain[i] && f !== 48 && s.biomes[i] === "n" ? (f === 50 ? [210,232,238] : [104,121,133])
        : miniTerrain[i] === 4 && f !== 48 ? (f === 50 ? s.biomes[i] === "n" ? [52,102,98] : [25,78,64] : [21,44,38])
        : !miniTerrain[i] && f !== 48 && s.biomes[i] === "e" ? (f === 50 ? [150,151,82] : [72,74,41])
        : colors[f === 50 ? 5 + miniTerrain[i] : f === 49 ? 1 + miniTerrain[i] : 0];
      const p = 4 * i;
      data.data[p] = rgb[0]; data.data[p + 1] = rgb[1]; data.data[p + 2] = rgb[2]; data.data[p + 3] = 255;
    }
    g.putImageData(data, 0, 0);
    miniFog = s.fog;
  }
  c.imageSmoothingEnabled = false;
  c.drawImage(miniGround, 0, 0, c.canvas.width, c.canvas.height);
  for (const e of s.entities) {
    c.fillStyle = sideColors[e.side] ?? loadColor[e.kind as Resource];
    const dot = e.kind === "hq" ? 6 : e.side < 0 ? (e.kind==="wood" ? 1:1.55) : mobile(e) ? 2 : 3;
    c.fillRect((e.pos[0] + .5) * scale - dot / 2, (e.pos[1] + .5) * scale - dot / 2, dot, dot);
  }
  for (const pos of s.otherShips ?? []) {
    const [x,y] = coord(s,pos);
    c.fillStyle = "#ffb87c"; c.fillRect((x+.5)*scale-2,(y+.5)*scale-1,4,2);
  }
  for (const site of landmarks(s)) {
    const [x, y] = coord(s, site.pos);
    c.save();
    c.translate((x + .5) * scale, (y + .5) * scale);
    if (site === s.laboratory) {
      c.fillStyle = "#241735"; c.fillRect(-5,-2,10,4); c.fillRect(-2,-5,4,10);
      c.fillStyle = "#bb95ff"; c.fillRect(-4,-1,8,2); c.fillRect(-1,-4,2,8);
    } else {
      c.rotate(Math.PI/4);
      c.fillStyle = "#30231a"; c.fillRect(-3,-3,6,6);
      c.fillStyle = "#fff6ac"; c.fillRect(-2,-2,4,4);
    }
    c.restore();
  }
  if ((order === "activate" || order === "transport") && s.teams[0]) {
    const site = owned()[0];
    if (site) {
      c.beginPath();
      c.arc((site.pos[0]+.5)*scale, (site.pos[1]+.5)*scale, (order === "transport" ? s.teams[0].heliRadius ?? 0 : s.teams[0].radius)*scale, 0, Math.PI*2);
      c.strokeStyle = "#ffde68";
      c.stroke();
    }
  }
  if (s.teams[0]?.campaign) {
    const circles = order === "build" && needsDistrict(build)
      ? activeBases(s).map(e => ({pos:cell(e.pos),radius:s.teams[0]!.buildRadius}))
      : requiresMark(s.teams[0], owned()[0]) ? s.teams[0].marks : [];
    c.strokeStyle = order === "build" ? "#b3ff7e" : "#6afff8";
    for (const mark of circles) {
      const [x,y]=coord(s,mark.pos);
      c.beginPath(); c.arc((x+.5)*scale,(y+.5)*scale,mark.radius*scale,0,Math.PI*2); c.stroke();
    }
  }
  for (const e of s.effects) {
    const [x,y]=coord(s,e.pos);
    c.beginPath(); c.arc((x+.5)*scale,(y+.5)*scale,Math.max(3,e.radius*scale),0,Math.PI*2);
    c.strokeStyle="#ff735a"; c.stroke();
  }
  c.strokeStyle = "#ffe9ba";
  for (const n of s.events.slice(-6)) {
    if (n.pos && s.fog[cell(n.pos)] === "2")
      c.strokeRect((n.pos[0] + .5) * scale - 3, (n.pos[1] + .5) * scale - 3, 6, 6);
  }
  riverMarker(c, s, scale, 4.5);
  const corner = battle.corners();
  c.strokeStyle = "#f0fff2";
  if (corner.length === 4) {
    c.beginPath();
    corner.forEach(([x, y], i) => i ? c.lineTo(x * scale, y * scale) : c.moveTo(x * scale, y * scale));
    c.closePath();
    c.stroke();
  } else {
    const [a, b] = battle.bounds();
    c.strokeRect(a[0] * scale, a[1] * scale, (b[0] - a[0]) * scale, (b[1] - a[1]) * scale);
  }
}

let lastFrame = 0,
  lastMap = 0;
requestAnimationFrame(frame);
function idleWorker() {
  if (!state || !canControl(state)) return;
  const ids = state.teams[0]?.idle;
  if (!ids?.length) {
    say("Все рабочие заняты.");
    return;
  }
  const id = ids[idle++ % ids.length];
  choose([id]);
  const e = state?.entities.find((i) => i.id === id);
  if (e) scene?.center(e.pos);
}
function arm(a: Order) {
  if (a==="advance" && state && truce(state)) {
    say("Перемирие до 2:00. Для перемещения нажмите ПКМ по земле.");
    return;
  }
  const own = owned();
  if (
    a === "rally"
      ? !own.some((i) => i.kind === "hq" || i.kind === "factory")
      : !own.some(mobile)
  )
    return;
  disarm();
  if (a === "stop" || a === "hold")
    issue(
      a,
      own.filter(mobile).map((i) => i.id),
    );
  else order = a;
  render();
}
document.addEventListener("keydown", (e) => {
  if (
    !state ||
    dlg.open ||
    e.isComposing ||
    (e.target as HTMLElement).isContentEditable ||
    (e.target as HTMLElement).matches("input,select,textarea,[role=textbox]")
  )
    return;
  if (e.altKey || e.metaKey || (e.ctrlKey && !/^Digit[1-9]$/.test(e.code)))
    return;
  if (e.code === "KeyM" || (scene?.overview && e.code === "Escape")) {
    e.preventDefault();
    if (!e.repeat) toggleAlliances();
    return;
  }
  if (scene?.overview && e.code !== "Space") return;
  if (["KeyA", "KeyW", "KeyS", "KeyD"].includes(e.code)) {
    keys.add(e.code);
    return;
  }
  if (e.repeat) return;
  if (/^Digit[1-9]$/.test(e.code)) {
    e.preventDefault();
    const n = Number(e.code[5]);
    if (e.ctrlKey || e.shiftKey) {
      groups.set(
        n,
        owned().map((i) => i.id),
      );
      say("Группа " + n + " сохранена.");
    } else {
      const ids = (groups.get(n) ?? []).filter((id) =>
        state?.entities.some((i) => i.id === id),
      );
      if (ids.length) {
        choose(ids);
        const first = state.entities.find((i) => i.id === ids[0]);
        if (first && lastGroup === n && performance.now() - lastRecall < 400)
          scene?.center(first.pos);
        lastGroup = n;
        lastRecall = performance.now();
      }
    }
    return;
  }
  if (e.code === "Escape") {
    if (order) {
      disarm();
      render();
    } else matchMenu();
  } else if (e.code === "Space") {
    e.preventDefault();
    if (!state.result && !state.lan?.side) send({ type: "pause", paused: !state.paused });
  } else if (e.code === "KeyI") idleWorker();
  else {
    const a = (
      { KeyF: "advance", KeyP: "patrol", KeyQ: "stop", KeyH: "hold" } as Record<
        string,
        Order
      >
    )[e.code];
    if (a) arm(a);
  }
});
document.addEventListener("keyup", (e) => keys.delete(e.code));
window.addEventListener("blur", () => {
  keys.clear();
  edge = [0, 0];
});
document.addEventListener("click", (e) => {
  const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button");
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (d.load !== undefined) {
    const save = saves[+d.load];
    if (save) send({ type: "load", slot: save.slot });
  }
  if (d.event || d.aiEvent) {
    const id = Number(d.event ?? d.aiEvent);
    const pos = state?.events.find((i) => i.id === id)?.pos;
    if (d.aiEvent) closeDialog();
    if (pos) {
      scene?.center(pos);
      scene?.mark(pos);
    }
  }
  if (state && d.jump !== undefined) scene?.center(coord(state,Number(d.jump)));
  if (state && (d.ui === "post" || d.site !== undefined)) {
    selectedSite = d.site !== undefined ? Number(d.site) : selectedSite ?? state.post?.pos;
    postOpen = d.site !== undefined || !postOpen;
    if (postOpen && selectedSite !== undefined) scene?.center(coord(state, selectedSite));
    render();
  }
  if (state && d.ui === "projects") {
    disarm();
    development = !development;
    render();
  }
  if (state && (d.exchange || d.ui === "recall" || d.ui === "hire" || d.lab)) {
    const home = state.entities.find(u => u.kind === "hq" && u.side === 0 && u.progress >= 1 && !u.offline)
      ?? state.entities.find(u => u.kind === "hq" && u.side === 0 && u.progress >= 1);
    const pos = selectedSite ?? state.post?.pos;
    if (home && pos !== undefined) {
      const at = coord(state, pos);
      if (d.exchange === "ore" || d.exchange === "gold" || d.exchange === "crystal")
        issue("exchange", [home.id], {product: d.exchange, at});
      else if (d.ui === "hire") issue("hire", [home.id], {at});
      else if (d.lab === "cancel") issue("cancel", [home.id], {at});
      else if (d.lab === "synthesis") issue("research", [home.id], {at, product: d.lab});
      else if (d.lab === "warden" || d.lab === "specter") issue("hire", [home.id], {at, product: d.lab});
    }
    if (home && d.ui === "recall") issue("recall", [home.id]);
  }
  if (d.passenger) {
    const id = Number(d.passenger);
    if (!passengers.delete(id) && passengers.size < (owned()[0]?.kind === "port" ? shipping(rules).seats : rules.air.seats)) passengers.add(id);
    render();
  }
  if (d.ability) {
    disarm();
    order = d.ability as Order;
    if (order === "activate") scene?.boundary(owned()[0]?.pos ?? null);
    if (order === "transport" && state?.teams[0]?.heliRadius)
      scene?.boundary(owned()[0]?.pos ?? null, [state.teams[0].heliRadius]);
    render();
  }
  if (d.order) arm(d.order as Order);
  if (d.trade && (d.trade === "gold" || d.trade === "wood")) {
    const depot = owned()[0];
    if (depot) issue("trade", [depot.id], {product:d.trade});
  }
  if (d.assignMiner && state && canControl(state)) {
    const worker = state.teams[0]?.idle[0];
    if (worker) issue("interact", [worker], {target:Number(d.assignMiner)});
  }
  if (d.releaseMiner && state && canControl(state)) issue("stop", [Number(d.releaseMiner)]);
  if (d.gather && state && canControl(state)) {
    const worker=state.teams[0]?.idle[0];
    if(worker) {choose([worker]);issue("interact",[worker],{target:Number(d.gather)});}
  }
  if (d.product) {
    const k = d.product as Product;
    const own = owned();
    if (builds.includes(k as Building)) {
      order = "build";
      build = k as Building;
      scene?.construction(needsDistrict(build));
      render();
    } else if (own[0])
      issue(k in rules.charges ? "prepare" : isUpgrade(k) ? "research" : "train", [own[0].id], {
        product: k,
      });
  }
  if (d.cancel !== undefined) {
    const own = owned();
    if (own[0])
      issue("cancel", [own[0].id], d.cancel === "" ? {} : { index: +d.cancel });
  }
  switch (d.ui) {
    case "new":
      newDialog(false);
      break;
    case "network":
      open("network", networkMenu + `<div class="dialog-actions">${back}</div>`);
      break;
    case "watch":
      newDialog(true);
      break;
    case "continue": {
      const slot = saves.find((s) => !s.result)?.slot ?? saves[0]?.slot;
      if (slot) send({ type: "load", slot });
      break;
    }
    case "load":
      loadDialog();
      send({ type: "list" });
      break;
    case "settings":
      open(
        "settings",
        `<h2>Звук</h2><div class="sound-settings">${(["effects", "ambience"] as const).map((key) => `<label>${key === "effects" ? "Эффекты" : "Окружение"} <input type="range" data-volume="${key}" min="0" max="100" value="${audio.settings[key]}"><output id="vol-${key}">${audio.settings[key]}%</output></label>`).join("")}<label class="mute"><input id="audioMute" type="checkbox" ${audio.settings.muted ? "checked" : ""}> Отключить звук</label></div><div class="dialog-actions">${back}</div>`,
      );
      break;
    case "help":
      open("help", help + `<div class="dialog-actions">${back}</div>`);
      break;
    case "close":
      closeDialog();
      break;
    case "lanFinish":
      open("lanFinish", `<h2>Завершить матч для всех?</h2><p>Партия завершится без победителя.</p><div class="dialog-actions"><button data-ui="lanFinishYes">Завершить</button>${back}</div>`);
      break;
    case "lanFinishYes":
      send({ type: "end" });
      break;
    case "lanClose":
      send({ type: "close" });
      break;
    case "leave":
      open(
        "leave",
        `<h2>В главное меню?</h2><p>${state?.lan ? "Другие игроки останутся в матче. Возвращайтесь в этой же вкладке." : "Текущий матч сохранится автоматически."}</p><div class="dialog-actions"><button class="primary" data-ui="leaveYes">Выйти</button>${back}</div>`,
      );
      break;
    case "leaveYes":
      send({ type: "leave" });
      break;
    case "gameMenu":
      matchMenu();
      break;
    case "pause":
      if (state?.result) resultDialog();
      else if (state) send({ type: "pause", paused: !state.paused });
      break;
    case "alliances":
      toggleAlliances();
      break;
    case "home": {
      if (scene?.overview) toggleAlliances();
      const hq = state?.entities.find(e => e.side===0 && e.kind==="hq" && e.progress===1);
      if (hq) { scene?.center(hq.pos); choose([hq.id]); }
      else if (state) scene?.center(state.homes[0]);
      break;
    }
    case "idle":
      idleWorker();
      break;
    case "aiLog":
      aiLog();
      break;
    case "result":
      resultDialog();
      break;
    case "save":
      open(
        "save",
        `<h2>Сохранить матч</h2><form id="saveForm"><label>Название <input name="name" required maxlength="80" placeholder="Например, База в долине"></label><div class="dialog-actions"><button class="primary">Сохранить</button>${back}</div></form>`,
      );
      break;
    case "end":
      open(
        "end",
        `<h2>Завершить матч?</h2><p>Победителя не будет. Чтобы продолжить позже, выберите «В главное меню».</p><div class="dialog-actions"><button data-ui="endYes">Завершить</button>${back}</div>`,
      );
      break;
    case "endYes":
      send({ type: "end" });
      break;
    case "surrender":
      open(
        "surrender",
        `<h2>Сдаться?</h2><p>${state?.lan ? "Ваши отряды и здания покинут матч. Это не остановит игру союзника." : "Матч закончится поражением."}</p><div class="dialog-actions"><button data-ui="surrenderYes">Сдаться</button>${back}</div>`,
      );
      break;
    case "surrenderYes":
      send({ type: "surrender" });
      break;
    case "retry":
      if (state) send({ type: "start", options: state.options });
      break;
  }
});
document.addEventListener("input", (e) => {
  const t = e.target as HTMLInputElement;
  const key = t.dataset.volume;
  if (key === "effects" || key === "ambience") {
    audio.set({ [key]: Number(t.value) });
    E("vol-" + key).textContent = t.value + "%";
  }
});
document.addEventListener("change", (e) => {
  const t = e.target as HTMLInputElement;
  if (t.id === "audioMute") audio.set({ muted: t.checked });
  if (t.form?.id === "newForm") updateRecruit(t.form, mode === "watch");
  if (t.id === "speed") {
    send({ type: "speed", speed: +t.value });
    t.blur(); // Return Space and WASD to the field after using the dropdown.
  }
});
document.addEventListener("submit", (e) => {
  const f = e.target as HTMLFormElement;
  const d = new FormData(f);
  e.preventDefault();
  if (f.id === "networkJoin") {
    const link = roomLink(String(d.get("invite")));
    if (link) location.assign(link);
    else say("Вставьте полную ссылку из лобби, включая #join=…");
    return;
  }
  if (f.id === "newForm") {
    const options = recruitOptions(d, mode);
    if (![...waiting.values()].some((p) => ["start", "create"].includes(p.request.type)))
      send({ type: lan.info ? "create" : "start", options });
  }
  if (f.id === "saveForm") {
    const name = String(d.get("name")).trim();
    if (name) send({ type: "save", name });
  }
});
if (diag) {
  app.innerHTML =
    '<section class="diagnostics"><h1>Диагностика</h1><p>Локальный API: <b id="diagApi">Проверяется…</b></p><p>WebSocket: <b id="diagWs">Подключение…</b></p><p>WebGL 2: <b id="diagGL"></b></p><a href="/">← В главное меню</a></section>';
  const gl = document.createElement("canvas").getContext("webgl2");
  E("diagGL").textContent = gl ? "Доступен" : "Недоступен";
  gl?.getExtension("WEBGL_lose_context")?.loseContext();
  void fetch("/api/health", { signal: AbortSignal.timeout(6000) })
    .then((r) => {
      if (!r.ok) throw Error();
      return r.json();
    })
    .then(
      (r) =>
        (E("diagApi").textContent =
          r.status === "ok"
            ? "Доступен · SQLite: " + r.sqlite
            : "Ответ с ошибкой"),
    )
    .catch(() => (E("diagApi").textContent = "Нет ответа"));
} else {
  app.innerHTML = menu;
  status();
}
reconnect();
