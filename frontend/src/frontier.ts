// UI receives the same redacted world as the controller; never infer hidden occupants.
import type { State, Point, Rules, Entity, Team, Unit } from "./types";
import { surveys } from "./flights";
import { requiresMark } from "./board";
import { teamMode } from "./match-ui";
import { icon } from "./icons";

export const coord = (s: State, p: number): Point => [p % s.size, Math.floor(p / s.size)];
const eta = (s: State, end: number) => Math.max(0, Math.ceil((end - s.tick) / s.hz));
const disabled = (why: string) => why ? `disabled title="${why}"` : "";
export const modern = (s?: State | null) => !!s && s.generator >= 5;
export const products = (s: State | null, rules: Rules) =>
  (s?.teams[0]?.industry ? rules?.industryProducts : null) ??
  (modern(s) ? rules?.modernProducts : null) ?? rules?.products;
export const research = (resource: string): "gemcraft" | "goldcraft" | null => resource === "crystal" ? "gemcraft" : resource === "gold" ? "goldcraft" : null;
export const shipping = (rules: Rules) => rules.shipping ?? { seats: 8, pickup: 7 };
const hint = (why: string) => why ? `<small class="reason">${why}</small>` : "";

export const allPosts = (s: State) => s.posts ?? (s.post ? [s.post] : []);
export const landmarks = (s: State) => s.laboratory ? [...allPosts(s), s.laboratory] : allPosts(s);

export function plazaAt(s: State, [x, y]: Point, rules: Rules) {
  return landmarks(s).find(site => {
    const [a, b] = coord(s, site.pos);
    return (a - x) ** 2 + (b - y) ** 2 <= rules.market.radius ** 2;
  });
}
export const inPlaza = (s: State, point: Point, rules: Rules) => !!plazaAt(s, point, rules);

function laboratoryPanel(s: State, rules: Rules, playing: boolean) {
  const lab = s.laboratory!, team = playing ? s.teams[0] : null;
  const prices = products(s, rules), job = team?.labJob;
  const ready = s.entities.some(e => e.side === 0 && e.kind === "hq" && e.progress >= 1);
  const remaining = job ? eta(s, job.end) : 0;
  const delivery = lab.contested ? "Спорная зона" : !lab.staffed ? "Верните отряд"
    : job?.product !== "synthesis" && !lab.room ? "Освободите центр" : "Готово";
  const banner = job ? `<span class="lab-queue">${prices[job.product].label} · ${remaining ? remaining + " с" : delivery}
    <button data-lab="cancel" title="Вернуть материалы и освободить места">Отменить</button></span>` : "";
  const access = !team ? "Только наблюдение" : s.tick < s.truceUntil ? "Откроется в 2:00"
    : !lab.ours ? "Займите лабораторию" : lab.contested ? "В зоне соперник"
    : !lab.staffed ? "Нужен свой или союзный отряд" : !ready ? "Нужен готовый штаб"
    : job ? "Заказ в работе" : !team.upgrades.includes("gemcraft") ? "Нужна обработка кристаллов"
    : !team.upgrades.includes("goldcraft") ? "Нужна обработка золота" : "";
  const actions = (["warden", "specter", "synthesis"] as const).map(k => {
    const tech = k === "synthesis", p = prices[tech ? "archive" : k];
    const why = tech && team?.upgrades.includes(k) ? "Изучено"
      : tech && team && s.entities.some(e => e.side === 0 && e.queue.some(q => q.product === k))
      ? "Исследуется на базе"
      : access || !team ? access
      : tech && !team.upgrades.includes("nova") ? "Нужно: " + prices.nova.label
      : !tech && !lab.room ? "Освободите центр"
      : team.pop + p.pop > team.cap ? "Нет мест в армии"
      : team.ore < p.ore ? "Не хватает железа"
      : team.crystal < p.crystal ? "Не хватает кристаллов"
      : team.gold < p.gold ? "Не хватает золота" : "";
    const price = (["ore","crystal","gold"] as const).filter(m => p[m])
      .map(m => `<span class="${m}">${icon(m,14)} ${p[m]}</span>`).join(" ");
    return `<button data-lab="${k}" title="${p.description}" ${disabled(why)}>
      <b>${icon(k)} ${tech ? "Изучить: " : ""}${p.label}</b>
      <small>${price} · ${p.seconds} с</small>
      ${tech ? "" : `<small>${k === "warden" ? "Защита" : "Скорость и обзор"} · мест: ${p.pop}</small>
        <small>Содержание: ${rules.campaign.upkeep[k]} зол. / ${rules.campaign.period} с</small>`}
      ${hint(why)}</button>`;
  }).join("");
  return `<div class="deals laboratory"><span>Заброшенная лаборатория · захват ${rules.market.capture} с</span>
      ${banner}${actions}
      <span>После исследования «${prices.nova.label}» Реактор может обойтись без захвата: в своём центре за ${prices.synthesis.crystal} крист. · ${prices.synthesis.seconds} с.</span></div>`;
}

export function postPanel(s: State, rules: Rules, opened: boolean, playing: boolean, selected?: number) {
  const posts = allPosts(s), market = landmarks(s).find(p => p.pos === selected) ?? posts[0];
  if (!market) return "";
  const lab = market === s.laboratory;
  const team = s.teams[0];
  const alliance = (id: number) => (teamMode(s.options.layout) ? "Союз " : "Сторона ") + (id + 1);
  const owner = market.ours ? "Наш контроль" : !market.visible ? "В тумане"
    : market.owner == null ? "Без контроля" : alliance(market.owner);
  const seconds = rules.market.capture, spent = (market.held ?? 0) / s.hz;
  const wait = eta(s, market.ready ?? 0);
  const progress = market.claim == null ? "" : `<span>${alliance(market.claim)} · захват ${Math.floor(spent)} / ${seconds} с</span>
      <progress max="${seconds}" value="${spent.toFixed(1)}"></progress>`;
  const name = lab ? "Лаборатория" : "Торговый пост" + (posts.length > 1 ? " " + (posts.indexOf(market) + 1) : "");
  const tabs = landmarks(s).map((p, i) => {
    const isLab = p === s.laboratory, title = isLab ? "Лаборатория" : "Пост " + (i + 1);
    const status = p.ours ? "наш контроль" : !p.visible ? "в тумане" : p.owner == null ? "без контроля" : alliance(p.owner);
    return `<button data-site="${p.pos}" aria-pressed="${p === market}"
      title="${title} · ${status} · ${coord(s,p.pos).join(", ")}">${title}${p.ours ? " ✓" : ""}</button>`;
  }).join("");
  const summary = `<button data-ui="post" aria-expanded="${opened}" title="Нейтральные объекты и условия захвата">
    ${icon(lab ? "lab" : "post",16)} ${name} · ${owner} ${opened ? "▴" : "▾"}</button>
    ${!opened && s.laboratory && !lab ? `<button data-site="${s.laboratory.pos}">${icon("lab",16)} Лаборатория</button>` : ""}
    ${opened && (lab || posts.length > 1) ? `<div class="site-tabs">${tabs}</div>` : ""}
    ${market.contested ? '<b class="contest"> Спорная зона</b>' : ""}${progress}`;
  if (!opened) return summary;
  if (lab) return summary + laboratoryPanel(s, rules, playing);
  const offers = (Object.entries(rules.market.offers) as ["ore" | "gold" | "crystal", [number, number]][]).map(([k, [cost, receive]]) => {
    if (!modern(s) && k === "crystal") return "";
    const tech = research(k);
    const why = s.tick < s.truceUntil ? "Откроется в 2:00"
      : !playing || !team ? "Только наблюдение"
      : market.contested ? "В зоне соперник"
      : !market.ours ? "Займите площадь"
      : !market.staffed ? "Нужен отряд на посту"
      : modern(s) && tech && !team.upgrades.includes(tech) ? "Сначала: " + products(s,rules)[tech].label
      : wait ? `Сделка через ${wait} с`
      : team.wood < cost ? `Не хватает ${cost-team.wood} древесины` : "";
    return `<button data-exchange="${k}" ${disabled(why)}><span class="wood">${icon("wood")} ${cost}</span> →
      <span class="${k}">${icon(k)} ${receive} ${k==="ore"?"железа":k==="crystal"?"кристаллов":"золота"}</span>${hint(why)}</button>`;
  }).join("");
  const price = products(s, rules).shooter;
  const start = modern(s) ? rules.market.hire : rules.market.legacyHire ?? 900;
  const left = eta(s, start * s.hz);
  const hiring = eta(s, market.hireReady ?? 0);
  const countdown = Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
  const why = !playing || !team ? "Только наблюдение"
    : left ? "С " + (start / 60) + ":00 · осталось " + countdown
    : market.contested ? "В зоне соперник"
    : !market.ours ? "Займите площадь"
    : !market.staffed ? "Нужен свой или союзный отряд на посту"
    : !market.room ? "Освободите центр поста"
    : modern(s) && !team.upgrades.includes("gemcraft") ? "Изучите обработку кристаллов"
    : hiring ? `Следующий наём через ${hiring} с`
    : team.pop + price.pop > team.cap ? modern(s) ? "Нет мест в армии" : "Постройте жильё"
    : team.ore < price.ore ? "Не хватает железа: " + (price.ore - team.ore)
    : team.crystal < price.crystal ? "Не хватает кристаллов: " + (price.crystal - team.crystal) : "";
  const hire = `<button data-ui="hire" ${disabled(why)}>${icon("shooter")} Нанять стрелка
    <small>${icon("ore",14)} ${price.ore} · ${icon("crystal",14)} ${price.crystal} · мест: ${price.pop}</small>
    ${team?.campaign ? `<small>Содержание: ${rules.campaign.upkeep.shooter} зол. / ${rules.campaign.period} с</small>` : ""}
    ${hint(why)}</button>`;
  return summary + `<div class="deals"><span>Удерживайте ${seconds} с · Обмен раз в ${rules.market.wait} с</span>${offers}${hire}</div>`;
}

export function alerts(s: State, rules: Rules, playing: boolean) {
  const warnings = s.effects.map(e => `<button data-jump="${e.pos}" class="alarm">${icon(e.kind)} ${rules.products[e.kind].label} · ${eta(s,e.end)} с</button>`);
  const t = s.teams[0];
  if (playing && t?.campaign && t.upkeep && (t.unpaid || t.gold < 2*t.upkeep)) {
    const warning = t.unpaid ? `Содержание не оплачено · сила элиты ${rules.campaign.unpaid}%`
      : `Мало золота · через ${eta(s,t.upkeepDue)} с нужно ${t.upkeep}`;
    warnings.push(`<span class="pay-warning">${icon("gold")} ${warning}</span>`);
  }
  if (playing && t?.flight) {
    const trip = t.flight;
    const people = trip.passengers.map(u => rules.products[u.kind].label + " №" + u.id).join(", ");
    warnings.push(`<span title="${people}"><button data-jump="${trip.returning ? trip.origin : trip.pos}">${icon("airfield")}
      ${trip.returning ? "Возврат" : "Рейс"} · ${trip.passengers.length} чел. · ${eta(s,trip.end)} с</button>
      ${trip.returning ? "" : '<button data-ui="recall" title="Вернуться к аэродрому без возврата нефти">Отозвать</button>'}</span>`);
  }
  if (playing && t?.ship)
    warnings.push(`<button data-jump="${t.ship.dest}">${icon("ship")} ${t.ship.returning ? "Возврат в порт" : "Морской рейс"} · ${t.ship.passengers.length} на борту · ${eta(s,t.ship.end)} с</button>`);
  if (playing) for (const drone of surveys(t))
    warnings.push(`<button data-jump="${drone.pos}">${icon("station")} Обзор · ${eta(s,drone.end)} с</button>`);
  return warnings.join("");
}

export function eligible(s: State, rules: Rules, pad: Entity) {
  return s.entities.filter((u): u is Entity & {kind:Unit} => u.side === 0 && !(u.kind in rules.supply)
    && Math.abs(u.pos[0] - pad.pos[0]) + Math.abs(u.pos[1] - pad.pos[1]) <= (pad.kind === "port" ? shipping(rules).pickup : rules.air.pickup));
}

export function landing(s: State, [x, y]: Point, count: number, ship = false) {
  const p = y * s.size + x;
  if (!count || (!ship && s.fog[p] === "0")) return false;
  const walls = new Set(s.walls);
  const busy = new Set(walls);
  for (const e of s.entities) busy.add(e.pos[1] * s.size + e.pos[0]);
  if (busy.has(p)) return false;
  if (ship) {
    const neighbors = (i: number) => [i % s.size > 0 ? i-1 : -1,
      i % s.size < s.size-1 ? i+1 : -1, i-s.size, i+s.size]
      .filter(q => q >= 0 && q < s.size ** 2);
    const sea = new Set(s.sea ?? []);
    const beach = (i: number) => neighbors(i).some(q => sea.has(q));
    if (!beach(p)) return false;
    const visited = new Set([p]), queue: [number, number][] = [[p, 0]];
    let seats = 0;
    for (const [q, steps] of queue) {
      if (!busy.has(q) && beach(q) && ++seats === count) return true;
      if (steps < 10) for (const next of neighbors(q))
        if (!visited.has(next) && !walls.has(next)) {
          visited.add(next);
          queue.push([next, steps+1]);
        }
    }
    return false;
  }
  let free = 0;
  for (let i = -2; i <= 2; i++) for (let j = -2; j <= 2; j++) {
    if (Math.abs(i) + Math.abs(j) > 2 || x+i < 0 || y+j < 0 || x+i >= s.size || y+j >= s.size) continue;
    if (!busy.has((y+j)*s.size+x+i)) free++;
  }
  return free >= count;
}

export function facility(s: State, rules: Rules, e: Entity, t: Team, selected: Set<number>) {
  if (e.offline) return `<p>Временно отключено · ${eta(s,e.offline)} с</p>`;
  const output = rules.mine.outputs[e.kind];
  if (t.industry && output) {
    const [resource, count] = output;
    const units = {ore:"железа", crystal:"кристалла", gold:"золота", wood:"древесины", oil:"нефти"};
    const worker = s.entities.find(u => u.side === e.side && u.mineId === e.id);
    const rate = `+${count} ${units[resource]} / ${rules.mine.period} с`;
    if (worker) {
      const here = Math.abs(e.pos[0] - worker.pos[0]) + Math.abs(e.pos[1] - worker.pos[1]) === 1;
      const wait = Math.ceil(rules.mine.period - (worker.mineTicks ?? 0) / s.hz);
      return `<small class="rule-note">${icon(resource)} ${rate} · Рабочий №${worker.id} · ${here ? "До выдачи: " + wait + " с" : "В пути"}</small>
        <button data-release-miner="${worker.id}">${icon("stop")} Снять рабочего</button>`;
    }
    const why = e.hp < e.maxHp ? "Сначала отремонтируйте здание" : !t.idle.length ? "Нет свободных рабочих" : "";
    return `<button data-assign-miner="${e.id}" ${disabled(why)}><b>${icon("worker")} Назначить рабочего</b>
      <small>${rate} · Одно рабочее место</small>${hint(why)}</button>`;
  }
  if (t.campaign && e.kind === "hq") {
    const [ore, wood, seconds] = rules.campaign.income;
    return `<small class="rule-note">${e.annex ? "Доп. штаб · " : ""}Зона стройки: ${t.buildRadius} кл. · Доход стороны за ${seconds} с: ${icon("ore")} +${ore} ${icon("wood")} +${wood}. Не суммируется.</small>`;
  }
  if (t.campaign && e.kind === "platform") {
    const spec = rules.campaign.support;
    const wait = eta(s, e.available ?? 0);
    const why = wait ? `Подготовка ещё ${wait} с` : !t.marks.length ? "Запросите обзор на станции дронов" : "";
    const marks = t.marks.map(m => `<button data-jump="${m.pos}">${icon("station")} К метке · ${eta(s,m.end)} с</button>`);
    return `<button data-ability="support" ${disabled(why)}><b>${icon("platform")} Поддержка</b>
      <small>Только в подсветке дрона · ${spec.points} очков · радиус ${spec.radius} · пауза ${spec.cooldown} с</small>${hint(why)}</button>${marks.join("")}`;
  }
  if (e.charge) {
    const spec = rules.areas[e.charge];
    const marked = requiresMark(t, e);
    const why = s.tick < s.truceUntil ? "Перемирие до 2:00"
      : marked && !t.marks.length ? "Нужна активная подсветка дружественного дрона" : "";
    return `<button data-ability="activate" ${disabled(why)}><b>${icon(e.charge)} ${rules.products[e.charge].label} · Указать область</b>
      <small>${marked ? "Только в подсветке дрона · " : ""}Дальность: ${t.radius} кл. · Радиус: ${spec.radius} · Предупреждение: ${spec.warning} с · ${spec.pause ? "Остановка на "+spec.pause+" с" : "Урон: "+spec.points}</small>${hint(why)}</button>` +
      (t.campaign && (e.charge === "sun" || e.charge === "fusion") ? `<button data-cancel="">Отменить заряд · +${t.sunPrice.pop} места<small>Без возврата ресурсов</small></button>` : "");
  }
  if (e.kind === "silo" && t.campaign) return `<small class="rule-note">Дальность: ${t.radius} кл. · Применений: ${t.sunUses}. Общий резерв: один поздний заряд на сторону.</small>`;
  if (e.kind === "silo") return `<small>Дальность: ${t.radius} кл. · Улучшения в исследовательском центре</small>`;
  if (e.kind === "well") return `<p>${icon("oil")} ${rules.products.well.description}</p>`;
  if (e.kind === "tower") {
    const p = products(s,rules).tower;
    return `<p>Обзор: ${p.sight} кл. · Охрана: ${p.reach} кл. Хребты закрывают обзор. В перемирие вышка не атакует.</p>`;
  }
  if (e.kind === "port") {
    if (t.ship) return `<div class="passengers">На борту: ${t.ship.passengers.length} · До высадки: ${eta(s,t.ship.end)} с</div>`;
    if (!e.shipReady) return "<p>Закажите судно для морской перевозки.</p>";
    const spec = shipping(rules);
    const list = eligible(s, rules, e).map(u => `<button data-passenger="${u.id}" aria-pressed="${selected.has(u.id)}"
      ${selected.size >= spec.seats && !selected.has(u.id) ? "disabled" : ""}>${icon(u.kind, 14)} ${products(s,rules)[u.kind].label} №${u.id}</button>`);
    return `<button data-ability="sail" ${disabled(selected.size ? "" : "Выберите пассажиров")}>${icon("ship")} Выбрать берег высадки</button>
      <div class="passengers"><small>Мест: ${selected.size} / ${spec.seats} · До ${spec.pickup} шагов от порта</small>
      ${list.join("") || "Подведите отряд к порту."}</div>`;
  }
  if (e.kind !== "airfield" && e.kind !== "station") return "";
  const trip = t.flight, air = rules.air, survey = e.kind === "station";
  const action = survey ? "drone" : "transport", cost = survey ? air.droneCost : air.flightCost;
  const wait = eta(s, survey ? e.available ?? t.airReady.drone : t.airReady.transport);
  const why = wait ? `Готовность через ${wait} с` : cost > t.oil ? `Не хватает ${cost-t.oil} нефти`
    : !survey && !selected.size ? "Выберите пассажиров" : "";
  const command = `<button data-ability="${action}" ${disabled(why)}><b>${icon(action)}
    ${survey ? "Разведка" : "Выбрать высадку"} · <span class="oil">${icon("oil")} ${cost}</span></b>
    <small>${survey ? "Обзор "+air.survey+" с" : "Рейс "+air.travel+" с"+(t.heliRadius ? " · Дальность "+t.heliRadius+" кл." : "")} · Отдых ${air.rest} с</small>${hint(why)}</button>`;
  if (survey) return command;
  if (trip) return `<div class="passengers">На борту: ${trip.passengers.map(p => rules.products[p.kind].label+" №"+p.id).join(", ")}.
    ${trip.returning ? "Возвращаются" : "До высадки"}: ${eta(s,trip.end)} с</div>`;
  const list = eligible(s, rules, e).map(u => `<button data-passenger="${u.id}" aria-pressed="${selected.has(u.id)}"
    ${selected.size >= air.seats && !selected.has(u.id) ? "disabled" : ""}>${icon(u.kind, 14)} ${rules.products[u.kind].label} №${u.id}</button>`);
  return command + `<div class="passengers"><small>Мест: ${selected.size} / ${air.seats} · До ${air.pickup} шагов от аэродрома</small>
    ${list.join("") || "Подведите отряд к аэродрому."}</div>`;
}
