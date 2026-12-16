import type { Layout, Options, Profile } from "./types";

export const layouts: Record<Layout, string> = {
  duel: "Дуэль · 1 на 1",
  ffa: "Каждый за себя",
  teams: "Команды · 2 на 2",
};
export const sideColors = ["#84f5ce", "#ffc09d", "#8fd5ff", "#ff9eca"];
export const generals = {
  spark: { name: "Искра", motto: "Раннее давление", color: "#ffc09d", mark: "M20 3 6 18h8L11 29l15-17h-9z", strength: "Захватывает инициативу лёгкими отрядами.", weakness: "Первый натиск может оставить базу без защиты.", reaction: "При угрозе штабу возвращает отряды на оборону." },
  bastion: { name: "Бастион", motto: "Удержание позиций", color: "#84f5ce", mark: "M6 4h20v13l-10 10L6 17zM11 10h10v7l-5 5-5-5z", strength: "Строит экономику и держит сильную оборону.", weakness: "Даёт противнику время занять карту.", reaction: "Сначала защищает базу, затем контратакует собранными силами." },
  kite: { name: "Коршун", motto: "Разведка и обход", color: "#8fd5ff", mark: "M3 9 14 13l2-7 2 7 11-4-7 10-6 7-6-7z", strength: "Исследует карту, вкладывается в обзор и рейсы.", weakness: "Рискует потерять лёгкие отряды вдали от базы.", reaction: "Встретив заслон, меняет маршрут." },
  forge: { name: "Кузнец", motto: "Экономика и резерв", color: "#ff9eca", mark: "M4 8h24l-5 8h-6v6h6v5H9v-5h5v-6H9z", strength: "Рано строит склады, копит на исследования.", weakness: "Поздно выходит в наступление.", reaction: "После потерь восполняет рабочих и заново собирает силы." },
} satisfies Record<Profile, Record<string, string>>;

const profiles = Object.keys(generals) as Profile[];
export const profileFor = (options: Options, side: number): Profile =>
  options.profiles?.[side] ?? (side === 1 ? options.opponent : side === 0
    ? options.opponent === "spark" ? "bastion" : "spark"
    : side === 2 ? "kite" : "forge");

export function blazon(profile: Profile) {
  const g = generals[profile];
  return `<svg class="blazon" viewBox="0 0 32 32" width="32" height="32" aria-hidden="true" style="color:${g.color}"><path fill="currentColor" fill-rule="evenodd" d="${g.mark}"/></svg>`;
}

export function recruitForm(watch: boolean, back: string) {
  const playerNames = ["Сторона 1", "Сторона 2", "Сторона 3", "Сторона 4"];
  const defaults: Profile[] = ["bastion", "spark", "kite", "forge"];
  return `<h2>${watch ? "Наблюдать матч ИИ" : "Новая игра"}</h2><form id="newForm">
    <div class="form-grid match-setup">
      <label>Формат<select name="layout">${Object.entries(layouts).map(([id, title]) => `<option value="${id}">${title}</option>`).join("")}</select></label>
      <label>Карта<select name="map"><option value="frontier">Рубеж · новый мир</option><option value="valley">Долина</option><option value="islands">Острова</option><option value="ridge">Гребень</option></select></label>
      <label>Код карты (seed)<input required name="seed" type="number" min="0" max="2147483647" value="${crypto.getRandomValues(new Uint32Array(1))[0] >>> 1}"></label>
      <label>Сложность<select name="difficulty"><option value="easy">Лёгкая</option><option value="normal" selected>Средняя</option><option value="hard">Высокая</option></select></label>
      <label>Шаг симуляции<select name="hz"><option value="10">10 Гц</option><option value="20">20 Гц</option></select></label>
      ${watch ? `<label>Контрольный случай<select name="scenario"><option value="">Не выбран</option>${[1, 2, 3, 4, 5, 6].map((i) => `<option value="${i}">А.${i}</option>`).join("")}</select></label>` : ""}
    </div>
    <p class="match-summary" id="matchSummary"></p>
    <div class="general-grid">${playerNames.map((name, i) => `<article data-general="${i}" class="general-card side${i}">
      <div class="general-head"><span data-blazon></span><label><span data-side-title>${name}</span>${i === 0 && !watch ? "<strong>Вы командуете</strong>" : `<select name="${i === 1 ? "opponent" : "profile" + i}">${profiles.map((p) => `<option value="${p}"${p === defaults[i] ? " selected" : ""}>${generals[p].name}</option>`).join("")}</select>`}</label></div><div class="general-text" data-profile-copy></div>
    </article>`).join("")}</div>
    <div class="dialog-actions"><button class="primary">Начать матч</button>${back}</div>
    </form>`;
}

export function updateRecruit(form: HTMLFormElement, watch: boolean) {
  const layout = form.elements.namedItem("layout") as HTMLSelectElement;
  const map = form.elements.namedItem("map") as HTMLSelectElement;
  const scenario = watch && (form.elements.namedItem("scenario") as HTMLSelectElement).value;
  layout.disabled = !!scenario;
  map.disabled = !!scenario;
  const four = !scenario && layout.value !== "duel";
  for (const opt of Array.from(map.options)) opt.disabled = four && opt.value !== "frontier";
  if (four) map.value = "frontier";
  form.querySelector("#matchSummary")!.textContent = scenario ? "Контрольный случай сам задаёт карту и профили."
    : (four ? "256 × 256" : map.value === "frontier" ? "128 × 128" : "64 × 64") + " · " +
      (layout.value === "teams" ? "Союзники делятся обзором и побеждают вместе." : layout.value === "ffa" ? "Четыре независимые стороны." : "Две стороны.");
  if(!scenario) form.querySelector("#matchSummary")!.textContent +=
    " Перемирие 2:00." + (map.value==="frontier" ? " Лес, пустыня, нефть и торговый пост." : " Классическая карта: железо и кристаллы.");
  for (const card of Array.from(form.querySelectorAll<HTMLElement>("[data-general]"))) {
    const i = Number(card.dataset.general);
    card.hidden = !!scenario || (i >= 2 && !four);
    const title = layout.value === "teams" ? ` · Команда ${i % 2 + 1}` : "";
    card.querySelector("[data-side-title]")!.textContent = `Сторона ${i + 1}${title}`;
    const select = card.querySelector("select");
    if (select) {
      select.disabled = card.hidden;
      const p = select.value as Profile, g = generals[p];
      card.querySelector("[data-blazon]")!.innerHTML = blazon(p);
      card.querySelector("[data-profile-copy]")!.innerHTML = `<b>${g.motto}</b><span><b>Сила:</b> ${g.strength}</span><span><b>Риск:</b> ${g.weakness}</span><span><b>Реакция:</b> ${g.reaction}</span>`;
    } else {
      card.querySelector("[data-blazon]")!.textContent = "◈";
      card.querySelector("[data-profile-copy]")!.textContent = "Ваши отряды и постройки отмечены бирюзовым.";
    }
  }
}

export function recruitOptions(data: FormData, mode: Options["mode"]): Options {
  const scenario = Number(data.get("scenario"));
  const layout = scenario ? "duel" : data.get("layout") as Layout;
  const opponent = (data.get("opponent") ?? "spark") as Profile;
  return {
    mode, layout, map: scenario ? "valley" : data.get("map") as Options["map"],
    opponent, seed: Number(data.get("seed")), hz: Number(data.get("hz")),
    difficulty: data.get("difficulty") as Options["difficulty"],
    ...(scenario ? { scenario } : {
      profiles: [
        mode === "play" ? "spark" : data.get("profile0") as Profile, opponent,
        ...(layout === "duel" ? [] : [data.get("profile2") as Profile, data.get("profile3") as Profile]),
      ],
    }),
  };
}
