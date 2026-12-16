import "./lan.css";
import { menu } from "./layout";
import { layouts, profileFor, generals, blazon, teamMode, sideColors } from "./match-ui";
import type { Options, State } from "./types";

export type RoomInfo = { host: boolean; occupied: boolean };
type Slot = { name: string; online: boolean; ready: boolean };
type Lobby = {
  type: "lobby"; side: number | null; link: string | null;
  options: Options; slots: (Slot | null)[];
};
export type LanReply = Lobby
  | { type: "lan-home"; occupied: boolean }
  | { type: "lan-seat"; side: number; token: string }
  | { type: "lan-ended"; message: string };

export type LanRequest =
  | { type: "create"; options: Options }
  | { type: "join"; slot: number; name: string }
  | { type: "ready-up"; ready: boolean }
  | { type: "remove"; slot: number }
  | { type: "peek"; invite: string }
  | { type: "resume"; token: string }
  | { type: "begin" | "end" | "close" | "recover" | "leave" };

const key = "rts.lan.seat";
const invitation = () => new URLSearchParams(location.hash.slice(1)).get("join");
const escape = (name: string) => {
  const span = document.createElement("span");
  span.textContent = name;
  return span.innerHTML;
};

export function roomMenu(s: State) {
  const room = s.lan!;
  return `<p class="muted">Локальная сеть · вы на месте ${room.side + 1} · пауза и скорость у организатора</p>
  <div class="lan-online">${Object.entries(room.players).map(([id, name]) =>
    `<span>${+id + 1}. ${escape(name)} · ${room.offline.includes(+id) ? "нет связи" : "в игре"}</span>`).join("")}</div>`;
}

export class Lan {
  info?: RoomInfo;
  private lobby?: Lobby;

  constructor(
    private root: HTMLElement,
    private send: (msg: LanRequest) => boolean,
    private say: (text: string) => void,
    private reset: () => void,
  ) {
    window.addEventListener("hashchange", () => {
      // Reusing a tab for the next match may only change #join=... .
      const invite = invitation();
      if (invite && this.info && !this.info.host && !sessionStorage.getItem(key))
        this.send({type: "peek", invite});
    });
    root.addEventListener("click", event => {
      const button = (event.target as HTMLElement).closest<HTMLButtonElement>("[data-lan]");
      if (button && !button.disabled) this.click(button);
    });
  }

  private click(button: HTMLButtonElement) {
    const action = button.dataset.lan!;
    const index = Number(button.dataset.index);
    if (action === "join") {
      const name = this.root.querySelector<HTMLInputElement>("#lanName")!.value.trim();
      this.send({ type: "join", name, slot: index });
    } else if (action === "ready") {
      const mine = this.lobby?.slots[this.lobby.side!];
      this.send({type: "ready-up", ready: !mine?.ready});
    } else if (action === "remove") this.send({type: "remove", slot: index});
    else if (action === "copy") {
      const field = this.root.querySelector<HTMLInputElement>("#lanLink")!;
      field.select();
      if (navigator.clipboard) {
        navigator.clipboard.writeText(field.value)
          .then(() => this.say("Ссылка скопирована"))
          .catch(() => this.say("Ссылка выделена. Нажмите Ctrl+C."));
      } else this.say("Ссылка выделена. Нажмите Ctrl+C.");
    } else if (action === "resume") {
      const token = sessionStorage.getItem(key);
      if (token) this.send({type: "resume", token});
    } else if (action === "peek" && invitation()) this.send({type: "peek", invite: invitation()!});
    else if (action === "begin" || action === "close" || action === "recover" || action === "leave")
      this.send({type: action});
  }

  start(info: RoomInfo) {
    this.info = info;
    if (!info.occupied) sessionStorage.removeItem(key);
    const token = sessionStorage.getItem(key);
    if (token) this.send({type: "resume", token});
    else {
      this.home();
      if (!info.host && invitation()) this.send({type: "peek", invite: invitation()!});
    }
  }

  private home() {
    this.reset();
    this.lobby = undefined;
    this.root.innerHTML = menu;
    const host = this.info!.host;
    const resume = !!sessionStorage.getItem(key);
    const action = resume ? '<button data-lan="resume">Вернуться в матч →</button>'
      : host ? this.info!.occupied ? '<button data-lan="recover">Вернуться к управлению →</button>'
      : '<button data-ui="new">Создать комнату →</button>'
      : invitation() ? '<button data-lan="peek">Показать места →</button>' : "";
    this.root.querySelector(".menu .eyebrow")!.textContent = host ? "ЛОКАЛЬНАЯ СЕТЬ / ХОСТ" : "ЛОКАЛЬНАЯ СЕТЬ / ГОСТЬ";
    this.root.querySelector(".intro")!.textContent = resume ? "Ваше место в комнате сохранено."
      : host ? "Создайте матч и передайте ссылку друзьям в своей сети."
      : "Для входа нужна ссылка из комнаты организатора.";
    this.root.querySelector(".menu-actions")!.innerHTML = action;
    this.root.querySelector(".menu-actions button")?.classList.add("primary");
    this.root.querySelector("#status")!.textContent = "●  Сервер LAN подключён";
  }

  receive(reply: LanReply) {
    if (reply.type === "lan-seat") {
      sessionStorage.setItem(key, reply.token);
      this.info!.occupied = true;
    } else if (reply.type === "lan-ended") {
      sessionStorage.removeItem(key);
      this.home();
      this.say(reply.message);
    } else if (reply.type === "lan-home") {
      this.info!.occupied = reply.occupied;
      if (!reply.occupied) sessionStorage.removeItem(key);
      this.home();
    } else {
      this.lobby = reply;
      this.show(reply);
    }
  }

  failedResume() {
    sessionStorage.removeItem(key);
    this.home();
    if (!this.info?.host && invitation()) this.send({type: "peek", invite: invitation()!});
  }

  private show({side, slots, options, link}: Lobby) {
    const layout = options.layout ?? "duel";
    const host = side === 0;
    const ready = slots.some((s, i) => i > 0 && s) &&
      slots.every((s, i) => !s || !i || s.ready && s.online);
    const me = side == null ? null : slots[side];
    const oldName = this.root.querySelector<HTMLInputElement>("#lanName");
    const focus = !!oldName && document.activeElement === oldName;
    const name = oldName?.value ?? "Игрок " + (slots.findIndex(s => !s) + 1);
    const cards = slots.map((slot, i) => {
      const team = layout === "teams" ? i % 2 : layout === "pairs" ? Math.floor(i / 2) : i;
      const profile = profileFor(options, i);
      const note = !slot ? "Займёт ИИ, если место свободно" : !slot.online ? "Нет связи"
        : !i ? "Управляет временем" : slot.ready ? "Готов" : "Выбирает готовность";
      const choice = !slot && !me ? `<button data-lan="join" data-index="${i}">Занять место</button>`
        : slot && i > 0 && host ? `<button data-lan="remove" data-index="${i}" title="Вернуть место ИИ">Освободить</button>` : "";
      return `<article style="--seat:${sideColors[team]}" class="lan-seat${me && i===side ? " mine" : ""}">
        <div class="lan-crest">${slot ? "◇" : blazon(profile)}</div>
        <div><small>Место ${i+1}${teamMode(layout) ? " · Команда " + (team+1) : ""}</small>
          <strong>${slot ? escape(slot.name) : "ИИ · " + generals[profile].name}${side===i ? " (вы)" : ""}</strong>
          <span>${note}</span></div>${choice}</article>`;
    }).join("");
    this.root.innerHTML = `<section class="lan"><div class="lan-shell">
      <header class="brand"><span class="emblem">◈</span> ИСКУССТВО ВОЙНЫ <span class="brand-detail">ЛОКАЛЬНАЯ СЕТЬ</span></header>
      <section class="lan-lead"><div><p class="eyebrow">ЛОББИ / ${host ? "ОРГАНИЗАТОР" : "УЧАСТНИК"}</p>
      <h2>${layouts[layout]}</h2><p class="muted">${host ? "Seed " + options.seed + " · " : ""}Пауза и скорость у организатора</p></div>
      ${host ? `<div class="lan-invite"><label for="lanLink">Ссылка для друзей в вашей сети</label>
        <div><input id="lanLink" readonly value="${link}"><button data-lan="copy">Копировать</button></div></div>`
          : !me ? '<label>Ваше имя<input id="lanName" maxlength="24" autocomplete="off"></label>' : ""}
      </section>
      <div class="lan-slots">${cards}</div>
      <footer><span role="status" id="status">${!me ? slots.every(Boolean) ? "Свободных мест нет" : "Нажмите «Занять место» вместо одного из ботов."
        : host ? ready ? "Все подключённые игроки готовы." : "Дождитесь готовности ещё хотя бы одного игрока и всех гостей."
        : me.ready ? "Ждём старта матча." : "Подтвердите готовность."}</span>
      ${host ? `<button data-lan="close">Закрыть комнату</button><button class="primary" data-lan="begin" ${ready ? "" : "disabled"}>Начать матч</button>`
        : me ? `<button data-lan="leave">Выйти</button><button class="primary" data-lan="ready">${me.ready ? "Не готов" : "Я готов"}</button>` : ""}
      </footer></div></section>`;
    const field = this.root.querySelector<HTMLInputElement>("#lanName");
    if (field) {
      field.value = name;
      if (focus) field.focus();
    }
  }
}
