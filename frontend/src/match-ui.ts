import type { Layout, Options, Profile } from "./types";

export const layouts: Record<Layout, string> = {
  duel: "Дуэль · 1 на 1",
  ffa: "Четыре · каждый за себя",
  teams: "Команды · 2 на 2",
  eight: "Восемь · каждый за себя",
  pairs: "Восемь · 2×2×2×2",
};
export const sideColors = ["#84f5ce", "#ffc09d", "#8fd5ff", "#ff9eca", "#dec1ff", "#f8e983", "#9cf078", "#ff8177"];
export const generals = {
  spark: { name: "Искра", motto: "Раннее давление", color: "#ffc09d", mark: "M20 3 6 18h8L11 29l15-17h-9z", strength: "Захватывает инициативу лёгкими отрядами.", weakness: "Первый натиск может оставить базу без защиты.", reaction: "При угрозе штабу возвращает отряды на оборону." },
  bastion: { name: "Бастион", motto: "Удержание позиций", color: "#84f5ce", mark: "M6 4h20v13l-10 10L6 17zM11 10h10v7l-5 5-5-5z", strength: "Укрепляет штаб, строит вышки и вторую базу у залежей.", weakness: "Даёт противнику время занять карту.", reaction: "Сначала защищает базу, затем контратакует собранными силами." },
  kite: { name: "Коршун", motto: "Разведка и обход", color: "#8fd5ff", mark: "M3 9 14 13l2-7 2 7 11-4-7 10-6 7-6-7z", strength: "Разведывает проходы и открывает артиллерию для контроля центра.", weakness: "Рискует потерять лёгкие отряды вдали от базы.", reaction: "Встретив заслон, меняет маршрут." },
  forge: { name: "Кузнец", motto: "Экономика и резерв", color: "#ff9eca", mark: "M4 8h24l-5 8h-6v6h6v5H9v-5h5v-6H9z", strength: "Раньше расширяет добычу и снабжение базы.", weakness: "Поздно выходит в наступление.", reaction: "После потерь восполняет рабочих и заново собирает силы." },
  reactor: { name: "Реактор", motto: "Поздняя технология", color: "#dec1ff", mark: "M16 3 28 10v12l-12 7-12-7V10zm0 7-6 4v5l6 4 6-4v-5z", strength: "Может изучить термоядерный заряд без захвата лаборатории за 450 кристаллов.", weakness: "Может отвлечь ресурсы от раннего развития.", reaction: "При угрозе штабу тратит часть резерва на оборону." },
  cedar: { name: "Кедр", motto: "Много обычных отрядов", color: "#f8e983", mark: "M16 2 7 12h4L4 22h9v7h6v-7h9l-7-10h4z", strength: "Вкладывается в древесину, склады и казармы.", weakness: "Позже осваивает дорогие технологии.", reaction: "Восполняет потери недорогими отрядами." },
  granite: { name: "Гранит", motto: "Контроль торгового поста", color: "#9cf078", mark: "M5 10 16 3l11 7-5 16H10zM9 11l7 11 7-11-7-4z", strength: "Рано открывает кристаллы и золото для найма и содержания стрелков.", weakness: "Зависит от контроля торгового поста.", reaction: "Если пост потерян, собирает базовый отряд." },
  amber: { name: "Янтарь", motto: "Золото и элита", color: "#ff8177", mark: "M16 2 28 16 16 30 4 16zm0 8-5 6 5 6 5-6z", strength: "Выходит в золотодобычу и готовит элитные отряды.", weakness: "Дорогие отряды требуют надёжных поставок золота.", reaction: "При нехватке золота переходит на дешёвые силы." },
  echo: { name: "Эхо", motto: "Поддержка центра", color: "#f6a858", mark: "M3 16 16 3 29 16 16 29zM8 16l8 8 8-8-8-8zM12 16l4-4 4 4-4 4z", strength: "Чаще открывает артиллерию, если за центр идёт спор.", weakness: "Исследования требуют запаса кристаллов.", reaction: "При нехватке материалов сначала восстанавливает добычу." },
  swift: { name: "Стриж", motto: "Перевозка по воздуху", color: "#74dbe8", mark: "M2 5l14 7 14-7-8 12 4 10-10-6-10 6 4-10z", strength: "При длинных обходах чаще выбирает вертолётную высадку.", weakness: "На открытой карте аэродром не окупается.", reaction: "Если путь короткий, направляет отряды по суше." },
} satisfies Record<Profile, Record<string, string>>;

const profiles = Object.keys(generals) as Profile[];
const defaults: Profile[] = ["bastion", "spark", "kite", "forge", "reactor", "cedar", "granite", "amber"];
export const sideCount = (layout?: Layout) => layout === "pairs" || layout === "eight" ? 8 : layout === "ffa" || layout === "teams" ? 4 : 2;
export const teamMode = (layout?: Layout) => layout === "pairs" || layout === "teams";
export const profileFor = (options: Options, side: number): Profile =>
  options.profiles?.[side] ?? (side === 1 ? options.opponent : side === 0
    ? options.opponent === "bastion" ? "spark" : "bastion"
    : defaults[side] ?? "forge");

export function blazon(profile: Profile) {
  const g = generals[profile];
  return `<svg class="blazon" viewBox="0 0 32 32" width="32" height="32" aria-hidden="true" style="color:${g.color}"><path fill="currentColor" fill-rule="evenodd" d="${g.mark}"/></svg>`;
}

export function recruitForm(watch: boolean, back: string) {
  const playerNames = defaults.map((_, i) => "Сторона " + (i + 1));
  return `<h2>${watch ? "Наблюдать матч ИИ" : "Новая игра"}</h2><form id="newForm">
    <div class="form-grid match-setup">
      <label>Формат<select name="layout">${Object.entries(layouts).map(([id, title]) => `<option value="${id}">${title}</option>`).join("")}</select></label>
      <label>Карта<select name="map"><option value="frontier">Рубеж · новый мир</option><option value="valley">Долина</option><option value="islands">Острова</option><option value="ridge">Гребень</option></select></label>
      <label>Код карты (seed)<input name="seed" placeholder="Случайный" type="number" min="0" max="2147483647"></label>
      <label>Сложность<select name="difficulty"><option value="easy">Лёгкая</option><option value="normal" selected>Средняя</option><option value="hard">Высокая</option></select></label>
      <label>Шаг симуляции<select name="hz"><option value="10">10 Гц</option><option value="20">20 Гц</option></select></label>
      <label>События на карте<select name="events_enabled"><option value="yes">Включены</option><option value="no">Без событий</option></select></label>
      ${watch ? `<label>Контрольный случай<select name="scenario"><option value="">Не выбран</option>${[1, 2, 3, 4, 5, 6].map((i) => `<option value="${i}">А.${i}</option>`).join("")}</select></label>` : ""}
    </div>
    <p class="match-summary" id="matchSummary"></p>
    <div class="general-grid">${playerNames.map((name, i) => `<article data-general="${i}" class="general-card side${i}">
      <div class="general-head"><span data-blazon></span><label><span data-side-title>${name}</span><select name="${i === 1 ? "opponent" : "profile" + i}">${profiles.map((p) => `<option value="${p}"${p === (!watch && i === 0 ? "spark" : defaults[i]) ? " selected" : ""}>${generals[p].name}</option>`).join("")}</select></label></div><div class="general-text" data-profile-copy></div>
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
  const mode = layout.value as Layout, count = sideCount(mode);
  const four = !scenario && count > 2;
  for (const opt of Array.from(map.options)) opt.disabled = four && opt.value !== "frontier";
  if (four) map.value = "frontier";
  const events = form.elements.namedItem("events_enabled") as HTMLSelectElement;
  events.disabled = !!scenario || map.value !== "frontier";
  events.closest("label")!.hidden = events.disabled;
  form.querySelector("#matchSummary")!.textContent = scenario ? "Контрольный случай сам задаёт карту и профили."
    : (count === 8 ? "196 × 196 · морские маршруты" : four ? "128 × 128" : map.value === "frontier" ? "80 × 80" : "64 × 64") + " · " +
      (teamMode(mode) ? "Союзники делятся обзором и побеждают вместе." : count > 2 ? count + " независимых сторон." : "Две стороны.");
  if(!scenario) form.querySelector("#matchSummary")!.textContent +=
    " Без лимита времени. Перемирие 2:00." + (map.value==="frontier" ? " Леса, снег, пустыня, торговые посты и лаборатория." : " Классическая карта: железо и кристаллы.");
  for (const card of Array.from(form.querySelectorAll<HTMLElement>("[data-general]"))) {
    const i = Number(card.dataset.general);
    card.hidden = !!scenario || i >= count;
    const title = teamMode(mode) ? ` · Команда ${(mode === "pairs" ? Math.floor(i / 2) : i % 2) + 1}` : "";
    card.querySelector("[data-side-title]")!.textContent = `Сторона ${i + 1}${i === 0 && !watch ? " · Вы" : ""}${title}`;
    const select = card.querySelector("select")!;
    select.disabled = card.hidden;
    const p = select.value as Profile, g = generals[p];
    card.style.setProperty("--crest", g.color);
    card.querySelector("[data-blazon]")!.innerHTML = blazon(p);
    card.querySelector("[data-profile-copy]")!.innerHTML = i === 0 && !watch
      ? `<b>Вы командуете · ${g.name}</b><span>Ваши отряды и постройки отмечены бирюзовым.</span>` +
        (p === "reactor" && map.value === "frontier" ? `<span>${g.strength}</span>` : "")
      : `<b>${g.motto}</b><span><b>Сила:</b> ${g.strength}</span><span><b>Риск:</b> ${g.weakness}</span><span><b>Реакция:</b> ${g.reaction}</span>`;
  }
}

export function recruitOptions(data: FormData, mode: Options["mode"]): Options {
  const scenario = Number(data.get("scenario"));
  const layout = scenario ? "duel" : data.get("layout") as Layout;
  const opponent = (data.get("opponent") ?? "spark") as Profile;
  return {
    mode, layout, map: scenario ? "valley" : data.get("map") as Options["map"],
    events_enabled: !scenario && data.get("map") === "frontier" && data.get("events_enabled") !== "no",
    opponent, ...(data.get("seed") ? { seed: Number(data.get("seed")) } : {}), hz: Number(data.get("hz")),
    difficulty: data.get("difficulty") as Options["difficulty"],
    ...(scenario ? { scenario } : {
      profiles: [
        (data.get("profile0") ?? "spark") as Profile, opponent,
        ...defaults.slice(2, sideCount(layout)).map((p,i) => (data.get("profile" + (i + 2)) ?? p) as Profile),
      ],
    }),
  };
}
