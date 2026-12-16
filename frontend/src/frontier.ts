// UI receives the same redacted world as the controller; never infer hidden occupants.
import type { State, Point, Rules, Entity, Team, Unit } from "./types";
import { icon } from "./icons";

export const coord = (s: State, p: number): Point => [p % s.size, Math.floor(p / s.size)];
const eta = (s: State, end: number) => Math.max(0, Math.ceil((end - s.tick) / s.hz));
const disabled = (why: string) => why ? `disabled title="${why}"` : "";
const hint = (why: string) => why ? `<small class="reason">${why}</small>` : "";

export function inPlaza(s: State, [x, y]: Point, rules: Rules) {
  if (!s.post) return false;
  const [a, b] = coord(s, s.post.pos);
  return (a - x) ** 2 + (b - y) ** 2 <= rules.market.radius ** 2;
}

export function postPanel(s: State, rules: Rules, opened: boolean, playing: boolean) {
  const market = s.post;
  if (!market) return "";
  const team = s.teams[0];
  const alliance = (id: number) => (s.options.layout === "teams" ? "Союз " : "Сторона ") + (id + 1);
  const owner = market.ours ? "Наш" : !market.visible ? "В тумане"
    : market.owner == null ? "Нейтральный" : alliance(market.owner);
  const seconds = rules.market.capture, spent = (market.held ?? 0) / s.hz;
  const wait = eta(s, market.ready ?? 0);
  const progress = market.claim == null ? "" : `<span>${alliance(market.claim)} · захват ${Math.floor(spent)} / ${seconds} с</span>
      <progress max="${seconds}" value="${spent.toFixed(1)}"></progress>`;
  const summary = `<button data-ui="post" aria-expanded="${opened}" title="Показать пост и условия торговли">
    ${icon("post",16)} Торговый пост · ${owner} ${opened ? "▴" : "▾"}</button>
    ${market.contested ? '<b class="contest"> Спорная зона</b>' : ""}${progress}`;
  if (!opened) return summary;
  const offers = (["ore", "gold"] as const).map(k => {
    const [cost, receive] = rules.market.offers[k];
    const why = s.tick < s.truceUntil ? "Откроется в 2:00"
      : !playing || !team ? "Только наблюдение"
      : market.contested ? "В зоне соперник"
      : !market.ours ? "Займите площадь"
      : !market.staffed ? "Нужен отряд на посту"
      : wait ? `Сделка через ${wait} с`
      : team.wood < cost ? `Не хватает ${cost-team.wood} древесины` : "";
    return `<button data-exchange="${k}" ${disabled(why)}><span class="wood">${icon("wood")} ${cost}</span> →
      <span class="${k}">${icon(k)} ${receive} ${k==="ore"?"железа":"золота"}</span>${hint(why)}</button>`;
  }).join("");
  const price = rules.products.shooter;
  const left = eta(s, rules.market.hire * s.hz);
  const countdown = Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
  const why = !playing || !team ? "Только наблюдение"
    : left ? "С 15:00 · осталось " + countdown
    : market.contested ? "В зоне соперник"
    : !market.ours ? "Займите площадь"
    : !market.staffed ? "Нужен свой или союзный отряд на посту"
    : !market.room ? "Освободите центр поста"
    : team.pop + price.pop > team.cap ? "Постройте жильё"
    : team.ore < price.ore ? "Не хватает железа: " + (price.ore - team.ore)
    : team.crystal < price.crystal ? "Не хватает кристаллов: " + (price.crystal - team.crystal) : "";
  const hire = `<button data-ui="hire" ${disabled(why)}>${icon("shooter")} Нанять стрелка
    <small>${icon("ore",14)} ${price.ore} · ${icon("crystal",14)} ${price.crystal} · мест: ${price.pop}</small>
    ${hint(why)}</button>`;
  return summary + `<div class="deals"><span>Удерживайте ${seconds} с · Обмен раз в ${rules.market.wait} с</span>${offers}${hire}</div>`;
}

export function alerts(s: State, rules: Rules, playing: boolean) {
  const warnings = s.effects.map(e => `<button data-jump="${e.pos}" class="alarm">${icon(e.kind)} ${rules.products[e.kind].label} · ${eta(s,e.end)} с</button>`);
  const t = s.teams[0];
  if (playing && t?.flight) {
    const trip = t.flight;
    const people = trip.passengers.map(u => rules.products[u.kind].label + " №" + u.id).join(", ");
    warnings.push(`<span title="${people}"><button data-jump="${trip.returning ? trip.origin : trip.pos}">${icon("airfield")}
      ${trip.returning ? "Возврат" : "Рейс"} · ${trip.passengers.length} чел. · ${eta(s,trip.end)} с</button>
      ${trip.returning ? "" : '<button data-ui="recall" title="Вернуться к аэродрому без возврата нефти">Отозвать</button>'}</span>`);
  }
  if (playing && t?.drone)
    warnings.push(`<button data-jump="${t.drone.pos}">${icon("station")} Обзор · ${eta(s,t.drone.end)} с</button>`);
  return warnings.join("");
}

export function eligible(s: State, rules: Rules, pad: Entity) {
  return s.entities.filter((u): u is Entity & {kind:Unit} => u.side === 0 && !(u.kind in rules.supply)
    && Math.abs(u.pos[0] - pad.pos[0]) + Math.abs(u.pos[1] - pad.pos[1]) <= rules.air.pickup);
}

export function landing(s: State, [x, y]: Point, count: number) {
  const p = y * s.size + x;
  if (!count || s.fog[p] === "0") return false;
  const busy = new Set(s.walls);
  for (const e of s.entities) busy.add(e.pos[1] * s.size + e.pos[0]);
  if (busy.has(p)) return false;
  let free = 0;
  for (let i = -2; i <= 2; i++) for (let j = -2; j <= 2; j++) {
    if (Math.abs(i) + Math.abs(j) > 2 || x+i < 0 || y+j < 0 || x+i >= s.size || y+j >= s.size) continue;
    if (!busy.has((y+j)*s.size+x+i)) free++;
  }
  return free >= count;
}

export function facility(s: State, rules: Rules, e: Entity, t: Team, selected: Set<number>) {
  if (e.offline) return `<p>Временно отключено · ${eta(s,e.offline)} с</p>`;
  if (e.charge) {
    const spec = rules.areas[e.charge];
    const why = s.tick < s.truceUntil ? "Перемирие до 2:00" : "";
    return `<button data-ability="activate" ${disabled(why)}><b>${icon(e.charge)} ${rules.products[e.charge].label} · Указать область</b>
      <small>Дальность: ${t.radius} кл. · Радиус: ${spec.radius} · Предупреждение: ${spec.warning} с · ${spec.pause ? "Остановка на "+spec.pause+" с" : "Урон: "+spec.points}</small>${hint(why)}</button>`;
  }
  if (e.kind === "silo") return `<small>Дальность: ${t.radius} кл. · Улучшения в исследовательском центре</small>`;
  if (e.kind === "well") return `<p>${icon("oil")} ${rules.products.well.description}</p>`;
  if (e.kind !== "airfield" && e.kind !== "station") return "";
  const trip = t.flight, air = rules.air, survey = e.kind === "station";
  const action = survey ? "drone" : "transport", cost = survey ? air.droneCost : air.flightCost;
  const wait = eta(s, t.airReady[action]);
  const why = wait ? `Готовность через ${wait} с` : cost > t.oil ? `Не хватает ${cost-t.oil} нефти`
    : !survey && !selected.size ? "Выберите пассажиров" : "";
  const command = `<button data-ability="${action}" ${disabled(why)}><b>${icon(action)}
    ${survey ? "Разведка" : "Выбрать высадку"} · <span class="oil">${icon("oil")} ${cost}</span></b>
    <small>${survey ? "Обзор "+air.survey+" с" : "Рейс "+air.travel+" с"} · Отдых ${air.rest} с</small>${hint(why)}</button>`;
  if (survey) return command;
  if (trip) return `<div class="passengers">На борту: ${trip.passengers.map(p => rules.products[p.kind].label+" №"+p.id).join(", ")}.
    ${trip.returning ? "Возвращаются" : "До высадки"}: ${eta(s,trip.end)} с</div>`;
  const list = eligible(s, rules, e).map(u => `<button data-passenger="${u.id}" aria-pressed="${selected.has(u.id)}"
    ${selected.size >= air.seats && !selected.has(u.id) ? "disabled" : ""}>${icon(u.kind, 14)} ${rules.products[u.kind].label} №${u.id}</button>`);
  return command + `<div class="passengers"><small>Мест: ${selected.size} / ${air.seats} · До ${air.pickup} шагов от аэродрома</small>
    ${list.join("") || "Подведите отряд к аэродрому."}</div>`;
}
