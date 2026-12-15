import "./style.css";
import { menu, game, help } from "./layout";
import { Battlefield } from "./scene";
import type {
  Building,
  Command,
  Entity,
  Options,
  Order,
  Point,
  Product,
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
  valley: "Долина",
  islands: "Острова",
  ridge: "Гребень",
  spark: "Искра",
  bastion: "Бастион",
  ore: "Руда",
  crystal: "Кристалл",
};
const clock = (s: number) =>
  Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
const builds: Building[] = ["hq", "depot", "house", "factory", "lab"];
const mobile = (e: Entity) =>
  e.side >= 0 && !builds.includes(e.kind as Building);
const queues: Record<string, Product[]> = {
  hq: ["worker", "fortify"],
  factory: ["scout", "guard", "runner", "medic", "heavy"],
  lab: ["armor", "power", "tools"],
};
const upgrades = ["fortify", "armor", "tools", "power"];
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
  toastTimer = 0,
  audio: AudioContext | undefined,
  volume = Number(localStorage.getItem("rts.volume") ?? 35);
const waiting = new Map<
  string,
  { request: Request; timer: number; pos?: Point }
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
document.addEventListener("pointerdown", () => {
  try {
    audio ??= new AudioContext();
    void audio.resume().catch(() => {});
  } catch {
    /* optional */
  }
});
function beep(ok: boolean) {
  if (!audio || !volume) return;
  const at = audio.currentTime,
    o = audio.createOscillator(),
    g = audio.createGain();
  g.gain.setValueAtTime(volume / 1600, at);
  g.gain.exponentialRampToValueAtTime(0.001, at + 0.15);
  o.frequency.setValueAtTime(ok ? 550 : 225, at);
  o.frequency.exponentialRampToValueAtTime(ok ? 760 : 145, at + 0.12);
  o.connect(g);
  g.connect(audio.destination);
  o.start();
  o.stop(at + 0.16);
}
function send(request: Request, pos?: Point) {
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
  ws.send(JSON.stringify({ ...request, id }));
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
    let r: Response;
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
        beep(r.ok);
        if (r.ok && p.pos) scene?.mark(p.pos);
      }
      if (!r.ok) {
        say(r.message || "Действие отклонено");
        if (p.request.type === "resume") {
          showMenu();
          send({ type: "list" });
        }
      } else {
        if (p.request.type === "leave") showMenu();
        if (
          ["start", "save", "load", "leave", "surrender"].includes(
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
    } else if (r.type === "state" && !diag) showState(r);
  };
  socket.onclose = () => {
    clearTimeout(deadline);
    ready = false;
    status();
    for (const p of waiting.values()) clearTimeout(p.timer);
    waiting.clear();
    if (state && !state.result) {
      say("Связь потеряна. Восстанавливаем матч на паузе…");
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
}
function showMenu() {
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
  const fresh = state?.match !== s.match || !E("battle"),
    result = s.result && (fresh || !state?.result);
  state = s;
  if (fresh) {
    scene?.destroy();
    app.innerHTML = game;
    cached.clear();
    selected = [];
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
  sessionStorage.setItem(session, s.match);
  scene?.update(s);
  if (fresh) scene?.center(s.options.mode === "play" ? [9, 32] : [31, 32]);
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
  open(
    "new",
    `<h2>${watch ? "Наблюдать матч ИИ" : "Новая игра"}</h2><p>${watch ? "Запад и восток сыграют разными профилями. Выбор контрольного случая задаёт карту и профили автоматически." : "Вы начнёте на западе; соперник займёт восток."}</p><form id="newForm"><div class="form-grid"><label>Карта<select name="map"><option value="valley">Долина</option><option value="islands">Острова</option><option value="ridge">Гребень</option></select></label><label>${watch ? "Профиль востока" : "Профиль соперника"}<select name="opponent"><option value="spark">Искра — перехват инициативы</option><option value="bastion">Бастион — развитие базы</option></select></label><label>Сложность<select name="difficulty"><option value="easy">Лёгкая</option><option value="normal" selected>Средняя</option><option value="hard">Высокая</option></select></label><label>Шаг симуляции<select name="hz"><option value="10">10 Гц</option><option value="20">20 Гц</option></select></label><label>Начальное число карты<input required name="seed" type="number" min="0" max="2147483647" value="${crypto.getRandomValues(new Uint32Array(1))[0] >>> 1}"></label>${watch ? `<label>Контрольный случай<select name="scenario"><option value="">Не выбран</option>${[1, 2, 3, 4, 5, 6].map((i) => `<option value="${i}">А.${i}</option>`).join("")}</select></label>` : ""}</div><div class="dialog-actions"><button class="primary">Начать матч</button>${back}</div></form>`,
  );
}
function loadDialog() {
  open(
    "load",
    `<h2>Загрузить игру</h2><div class="save-list">${saves.length ? saves.map((s, i) => `<button data-load="${i}"><strong>${esc(s.name)}</strong><small>${esc(names[s.options.map])} · ${clock(s.seconds)} · ${esc(new Date(s.updated).toLocaleString("ru-RU"))}</small></button>`).join("") : "<p>Сохранений пока нет.</p>"}</div><div class="dialog-actions">${back}</div>`,
  );
}
function matchMenu() {
  open(
    "match",
    `<h2>Меню матча</h2><div class="dialog-actions"><button class="primary" data-ui="close">К полю</button><button data-ui="save">Сохранить</button><button data-ui="settings">Настройки</button><button data-ui="help">Как играть</button>${state?.options.mode === "play" && !state.result ? '<button data-ui="surrender">Сдаться</button>' : ""}<button data-ui="leave">В главное меню</button></div>`,
  );
}
function aiLog() {
  if (state?.options.mode !== "watch") return;
  const lines = state.events
    .filter((n) => n.text.includes(" · Utility AI · "))
    .slice()
    .reverse();
  open(
    "aiLog",
    `<h2>Решения ИИ</h2><p class="muted">Последние решения обоих профилей.</p><div class="save-list">${
      lines
        .map((n) =>
          n.pos
            ? `<button data-ai-event="${n.id}">${clock(n.tick / state!.hz)} · ${esc(n.text)}</button>`
            : `<p>${clock(n.tick / state!.hz)} · ${esc(n.text)}</p>`,
        )
        .join("") || "<p>Подходящих событий пока нет.</p>"
    }</div><div class="dialog-actions">${back}</div>`,
  );
}
function resultDialog() {
  if (!state?.result) return;
  const { winner, reason } = state.result;
  open(
    "result",
    `<h2>${winner < 0 ? "Ничья" : state.options.mode === "play" ? (winner === 0 ? "Победа" : "Поражение") : "Победа: " + esc(state.teams[winner]?.name)}</h2><p>${esc(reason)}</p>${state.teams.map((t) => (t ? `<p><b>${esc(t.name)}</b> · <span class="ore">◆ ${t.stats.ore}</span> <span class="crystal">✦ ${t.stats.crystal}</span><br>Подготовлено: ${t.stats.produced} · Потери: ${t.stats.lost} · Здания: ${t.stats.buildings} · Очки: ${t.stats.score}</p>` : "")).join("")}<div class="dialog-actions"><button class="primary" data-ui="retry">Повторить с теми же условиями</button><button data-ui="leave">В главное меню</button>${back}</div>`,
  );
}
function owned() {
  return state?.options.mode === "play" && !state.result
    ? state.entities.filter((e) => e.side === 0 && selected.includes(e.id))
    : [];
}
function choose(ids: number[], add = false) {
  selected = [...new Set(add ? selected.concat(ids) : ids)];
  scene?.select(selected);
  disarm();
  render();
}
function issue(action: Order, ids: number[], extra: Partial<Command> = {}) {
  if (!ids.length) return;
  send(
    { type: "command", command: { action, ids, ...extra } },
    extra.at ?? state?.entities.find((e) => e.id === extra.target)?.pos,
  );
}
function label(k: Entity["kind"] | Product) {
  return k === "ore" || k === "crystal"
    ? names[k]
    : esc(rules?.products[k]?.label ?? k);
}
function productButton(k: Product, e: Entity) {
  const p = rules.products[k];
  if (!p || !state) return "";
  const b = builds.includes(k as Building),
    u = upgrades.includes(k),
    t = state.teams[0];
  const reason =
    e.progress < 1
      ? "Здание строится"
      : t.ore < p.ore || t.crystal < p.crystal
        ? "Не хватает ресурсов"
        : !b && e.queue.length >= rules.maxQueue
          ? "Очередь заполнена"
          : p.pop > 0 && t.pop + p.pop > t.cap
            ? "Не хватает жилья"
            : u &&
                (t.upgrades.includes(k as never) ||
                  state.entities.some(
                    (i) => i.side === 0 && i.queue.some((q) => q.product === k),
                  ))
              ? "Уже исследуется или изучено"
              : "";
  return `<button data-product="${k}" title="${esc(p.description)}" ${reason ? "disabled" : ""} class="${build === k ? "armed" : ""}">${label(k)}<small><span class="ore">◆ ${p.ore}</span> <span class="crystal">✦ ${p.crystal}</span> · ${p.seconds} с</small>${reason ? `<small class="reason">${reason}</small>` : ""}</button>`;
}
function render() {
  if (!state || !E("economy")) return;
  const s = state;
  html(
    "economy",
    s.teams
      .map((t, i) =>
        t
          ? `<div class="team-stat"><b class="side${i}">${esc(t.name)}</b><span class="ore" title="Руда">◆ ${t.ore}<small>+${t.income[0]}/м</small></span><span class="crystal" title="Кристалл">✦ ${t.crystal}<small>+${t.income[1]}/м</small></span><span title="Население">◉ ${t.pop}/${t.cap}</span>${s.options.mode === "play" ? `<button data-ui="idle" title="Простаивающие рабочие · I">I · ${t.idle.length}</button>` : ""}</div>`
          : "",
      )
      .join(""),
  );
  E("pause").textContent = s.paused ? "Продолжить" : "Пауза";
  E<HTMLSelectElement>("speed").value = String(s.speed);
  html(
    "fieldInfo",
    `${esc(names[s.options.map])} · ${clock(s.tick / s.hz)} / ${clock(s.limit / s.hz)}${!ready ? " · Нет связи" : s.result ? " · Матч окончен" : s.paused ? " · Пауза" : ""}`,
  );
  html(
    "guide",
    s.result
      ? 'Матч окончен. <button data-ui="result">Показать итог</button>'
      : order === "build" && build
        ? `Размещение: ${label(build)}. ЛКМ подтвердить · Esc отменить`
        : order
          ? `Укажите цель: ${order === "advance" ? "движение с атакой" : order === "patrol" ? "патруль" : "точка сбора"} · Esc отменить`
          : s.options.mode === "watch"
            ? s.teams
                .map((t) =>
                  t
                    ? `<b>${esc(t.name)}:</b> ${esc(t.goal)} · ${esc(t.reason)}`
                    : "",
                )
                .join("<br>")
            : s.tick / s.hz < 100
              ? "Выберите рабочего, затем ПКМ по ◆ руде или ✦ кристаллу. Цель: уничтожить все штабы соперника.<br><small>WASD · камера I · рабочий Пробел · пауза</small>"
              : "WASD · камера ПКМ · приказ Shift + ПКМ · в очередь<br><small>F · атака с движением P · патруль Q · стоп H · удерживать</small>",
  );
  if (s.options.mode === "watch") {
    const overview = s.teams
      .map((team, side) => {
        const own = s.entities.filter((i) => i.side === side);
        const hq = own.filter((i) => i.kind === "hq" && i.progress === 1);
        const hp = hq.reduce((n, i) => n + i.hp, 0);
        const max = hq.reduce((n, i) => n + i.maxHp, 0);
        const force = own.filter(
          (i) => mobile(i) && i.kind !== "worker",
        ).length;
        return `<span class="side${side}">${esc(team?.name)} · Штабы ${hq.length} (${hp}/${max} ОЗ) · Отряды ${force}</span>`;
      })
      .join("<br>");
    html(
      "observer",
      overview + '<br><button data-ui="aiLog">Решения ИИ</button>',
    );
  }
  html(
    "events",
    s.events
      .slice(-6)
      .reverse()
      .map((n) =>
        n.pos
          ? `<button data-event="${n.id}"><time>${clock(n.tick / s.hz)}</time>${esc(n.text)}</button>`
          : `<p class="event"><time>${clock(n.tick / s.hz)}</time>${esc(n.text)}</p>`,
      )
      .join("") || '<span class="muted">Нет событий</span>',
  );
  const a = s.entities.filter((e) => selected.includes(e.id)),
    e = a[0];
  html(
    "inspect",
    e
      ? `<h3>${a.length > 1 ? `Выбрано: ${a.length}` : label(e.kind)}</h3><span>${a.length === 1 ? `Здоровье / запас: ${e.hp}/${e.maxHp}` : `Рабочих: ${a.filter((i) => i.kind === "worker").length}`}</span>${a.length === 1 ? `<br><progress max="${e.maxHp}" value="${e.hp}"></progress><small>${esc(e.order)}${e.waiting ? " · в очереди " + e.waiting : ""}${e.cargo ? " · несёт " + e.cargo.amount + " (" + esc(names[e.cargo.kind]) + ")" : ""}</small>${e.progress < 1 ? `<small>Строительство: ${Math.floor(e.progress * 100)}%</small>` : ""}${e.queue.length ? `<div class="queue">${e.queue.map((q, i) => `<button data-cancel="${i}" ${owned().length ? "" : "disabled"} title="Отменить · полный возврат">${label(q.product)} ${Math.floor(q.progress * 100)}% ×</button>`).join("")}</div>` : ""}` : ""}`
      : '<p class="muted">Нажмите на объект или обведите отряды рамкой.</p>',
  );
  const own = owned(),
    o = own[0],
    units = own.some(mobile),
    worker = own.find((i) => i.kind === "worker");
  const b = (action: Order, text: string) =>
    `<button data-order="${action}" class="${order === action ? "armed" : ""}">${text}</button>`;
  html(
    "orders",
    o
      ? units
        ? [
            b("advance", "Движение с атакой · F"),
            b("patrol", "Патруль · P"),
            b("stop", "Стоп · Q"),
            b("hold", "Удерживать · H"),
            ...(worker ? builds.map((k) => productButton(k, worker)) : []),
          ].join("")
        : own.length === 1
          ? o.progress < 1
            ? `<button data-cancel="" title="Возврат ${Math.round(rules.refund * 100)}%">Отменить стройку</button>`
            : [
                ...(o.kind === "hq" || o.kind === "factory"
                  ? [b("rally", "Точка сбора")]
                  : []),
                ...(queues[o.kind] ?? []).map((k) => productButton(k, o)),
              ].join("")
          : ""
      : '<p class="muted">Выберите свой отряд или здание.</p>',
  );
}
const cell = ([x, y]: Point) => y * 64 + x;
function adjacent(i: number) {
  const x = i % 64;
  return [x > 0 ? i - 1 : -1, x < 63 ? i + 1 : -1, i - 64, i + 64].filter(
    (n) => n >= 0 && n < 4096,
  );
}
let accessCache: { state: State; worker: number; reached: Uint8Array } | null =
  null;
function canBuild(p: Point) {
  const worker = owned().find((i) => i.kind === "worker");
  if (!state || !worker) return false;
  const goal = cell(p);
  if (
    state.fog[goal] !== "2" ||
    state.walls.includes(goal) ||
    state.entities.some((e) => cell(e.pos) === goal)
  )
    return false;
  if (accessCache?.state !== state || accessCache.worker !== worker.id) {
    // Match the server's known static blockers; moving units are not walls.
    const reached = new Uint8Array(4096);
    const blocked = new Set(state.walls);
    for (const e of state.entities) if (!mobile(e)) blocked.add(cell(e.pos));
    const q = [cell(worker.pos)];
    reached[q[0]] = 1;
    for (let cursor = 0; cursor < q.length; cursor++)
      for (const next of adjacent(q[cursor]))
        if (!reached[next] && !blocked.has(next)) {
          reached[next] = 1;
          q.push(next);
        }
    accessCache = { state, worker: worker.id, reached };
  }
  return adjacent(goal).some((i) => accessCache!.reached[i] === 1);
}
function bindField() {
  const canvas = E<HTMLCanvasElement>("battle"),
    field = E("field"),
    box = E("selection"),
    mini = E<HTMLCanvasElement>("mini");
  let drag: Point | null = null;
  let clickAt = 0,
    lastId = 0;
  canvas.addEventListener("pointerdown", (e) => {
    if (e.button === 0) {
      drag = [e.clientX, e.clientY];
      canvas.setPointerCapture(e.pointerId);
    }
  });
  canvas.addEventListener("pointermove", (e) => {
    const pick = scene?.pick(e.clientX, e.clientY);
    const object = state?.entities.find((i) => i.id === pick?.id);
    E("cursorCell").textContent = pick
      ? [
          object
            ? (rules.products[object.kind as Product]?.label ??
              names[object.kind as "ore" | "crystal"])
            : "",
          pick.pos.join(" : "),
        ]
          .filter(Boolean)
          .join(" · ")
      : "";
    if (build && scene)
      scene.preview(build, pick?.pos ?? null, !!pick && canBuild(pick.pos));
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
      if (order === "build" && build) {
        if (!canBuild(hit.pos)) {
          say(
            "Выберите свободную видимую клетку, к которой рабочий может подойти.",
          );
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
              (state?.options.mode === "watch" || i.side === 0),
          )
          .map((i) => i.id),
        e.shiftKey,
      );
      return;
    }
    const one = state.entities.find((i) => i.id === hit?.id);
    if (!one) {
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
    if (build) scene?.preview(build, null, false);
  });
  canvas.addEventListener("mousemove", (e) => {
    const r = field.getBoundingClientRect();
    edge = [
      e.clientX - r.left < 17 ? -1 : r.right - e.clientX < 17 ? 1 : 0,
      e.clientY - r.top < 17 ? -1 : r.bottom - e.clientY < 17 ? 1 : 0,
    ];
  });
  canvas.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    if (order) {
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
      if (target && target.side !== 0) {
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
      scene?.zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12);
    },
    { passive: false },
  );
  const center = (e: PointerEvent) => {
    const r = mini.getBoundingClientRect();
    scene?.center([
      Math.max(
        0,
        Math.min(63, Math.floor(((e.clientX - r.left) / r.width) * 64)),
      ),
      Math.max(
        0,
        Math.min(63, Math.floor(((e.clientY - r.top) / r.height) * 64)),
      ),
    ]);
  };
  mini.addEventListener("pointerdown", (e) => {
    mini.setPointerCapture(e.pointerId);
    center(e);
  });
  mini.addEventListener("pointermove", (e) => {
    if (mini.hasPointerCapture(e.pointerId)) center(e);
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
  if (!dlg.open) {
    const x = (keys.has("KeyD") ? 1 : 0) - (keys.has("KeyA") ? 1 : 0) + edge[0],
      y = (keys.has("KeyS") ? 1 : 0) - (keys.has("KeyW") ? 1 : 0) + edge[1];
    if (x || y) scene.pan(x * dt * 14, y * dt * 14);
  }
  if (now - lastMap < 90) return;
  lastMap = now;
  const c = E<HTMLCanvasElement>("mini")?.getContext("2d");
  if (!c) return;
  c.fillStyle = "#0c191d";
  c.fillRect(0, 0, 128, 128);
  const walls = new Set(state.walls);
  for (let i = 0; i < 4096; i++) {
    const f = state.fog[i];
    if (f === "0") continue;
    c.fillStyle =
      f === "2"
        ? walls.has(i)
          ? "#70887a"
          : "#3b5b51"
        : walls.has(i)
          ? "#384646"
          : "#243337";
    c.fillRect((i % 64) * 2, (i >> 6) * 2, 2, 2);
  }
  for (const e of state.entities) {
    c.fillStyle =
      e.side === 0
        ? "#84f5ce"
        : e.side === 1
          ? "#ffc09d"
          : e.kind === "ore"
            ? "#ffcf60"
            : "#c3a5ff";
    const size = e.kind === "hq" ? 6 : mobile(e) ? 2 : 3;
    c.fillRect(
      e.pos[0] * 2 + 1 - size / 2,
      e.pos[1] * 2 + 1 - size / 2,
      size,
      size,
    );
  }
  for (const n of state.events.slice(-6)) {
    if (n.pos && state.fog[n.pos[1] * 64 + n.pos[0]] === "2") {
      c.strokeStyle = "#ffe9ba";
      c.strokeRect(n.pos[0] * 2 - 2, n.pos[1] * 2 - 2, 6, 6);
    }
  }
  const [a, b] = scene.bounds();
  c.strokeStyle = "#f0fff2";
  c.strokeRect(a[0] * 2, a[1] * 2, (b[0] - a[0]) * 2, (b[1] - a[1]) * 2);
}
let lastFrame = 0,
  lastMap = 0;
requestAnimationFrame(frame);
function idleWorker() {
  const ids = state?.teams[0].idle;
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
    (e.target as HTMLElement).matches("input,select,textarea")
  )
    return;
  if (e.altKey || e.metaKey || (e.ctrlKey && !/^Digit[1-9]$/.test(e.code)))
    return;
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
    if (!state.result) send({ type: "pause", paused: !state.paused });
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
  if (d.order) arm(d.order as Order);
  if (d.product) {
    const k = d.product as Product;
    const own = owned();
    if (builds.includes(k as Building)) {
      order = "build";
      build = k as Building;
      render();
    } else if (own[0])
      issue(upgrades.includes(k) ? "research" : "train", [own[0].id], {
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
        `<h2>Настройки</h2><label>Громкость подтверждений <input type="range" id="volume" min="0" max="100" value="${volume}"> <output id="volLabel">${volume}%</output></label><div class="dialog-actions">${back}</div>`,
      );
      break;
    case "help":
      open("help", help + `<div class="dialog-actions">${back}</div>`);
      break;
    case "close":
      closeDialog();
      break;
    case "leave":
      open(
        "leave",
        `<h2>В главное меню?</h2><p>Текущий матч сохранится автоматически.</p><div class="dialog-actions"><button class="primary" data-ui="leaveYes">Выйти</button>${back}</div>`,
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
    case "surrender":
      open(
        "surrender",
        `<h2>Сдаться?</h2><p>Матч закончится поражением.</p><div class="dialog-actions"><button data-ui="surrenderYes">Сдаться</button>${back}</div>`,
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
  if (t.id === "volume") {
    volume = +t.value;
    localStorage.setItem("rts.volume", t.value);
    E("volLabel").textContent = volume + "%";
  }
});
document.addEventListener("change", (e) => {
  const t = e.target as HTMLSelectElement;
  if (t.id === "speed") send({ type: "speed", speed: +t.value });
});
document.addEventListener("submit", (e) => {
  const f = e.target as HTMLFormElement;
  const d = new FormData(f);
  e.preventDefault();
  if (f.id === "newForm") {
    const options = {
      mode,
      map: d.get("map") as Options["map"],
      difficulty: d.get("difficulty") as Options["difficulty"],
      opponent: d.get("opponent") as Options["opponent"],
      seed: Number(d.get("seed")),
      hz: Number(d.get("hz")),
      ...(d.get("scenario") ? { scenario: Number(d.get("scenario")) } : {}),
    };
    if (![...waiting.values()].some((p) => p.request.type === "start"))
      send({ type: "start", options });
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
