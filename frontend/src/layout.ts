import { icon } from "./icons";

export const menu = `
<section class="menu">
<svg class="landscape" viewBox="0 0 1366 768" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
<defs>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#102023"/><stop offset="1" stop-color="#698984"/></linearGradient>
<linearGradient id="sundisk" x2="0" y2="1"><stop stop-color="#ffd38d"/><stop offset="1" stop-color="#e48a59"/></linearGradient>
<pattern id="grid" width="72" height="42" patternUnits="userSpaceOnUse"><path d="M0 21 36 0 72 21 36 42Z" fill="none" stroke="#adf5be" stroke-opacity=".14"/></pattern>
</defs>
<path fill="url(#sky)" d="M0 0h1366v768H0z"/>
<circle cx="1051" cy="254" r="151" fill="none" stroke="#ffe0a2" stroke-opacity=".35"/>
<circle cx="1051" cy="254" r="127" fill="url(#sundisk)"/>
<path d="M0 380 147 338 193 355 260 316 369 341 480 283 541 300 651 238 744 270 799 300 860 290 903 315 950 296 997 333 1070 309 1147 332 1258 297 1366 331V768H0z" fill="#466a6e"/>
<path d="M0 500 171 441 255 463 344 417 449 460 615 352 656 374 740 338 823 395 913 351 996 399 1047 369 1163 420 1257 379 1366 440V768H0z" fill="#254749"/>
<path d="m477 581 235-137 205 119 89-51 108 62 205-119 47 27v286H477z" fill="#152e31"/>
<path d="m521 557 204-118 174 101 179-103 140 81-321 185-158-92-118 68z" fill="#45675c"/>
<path d="m521 557 100 122 118-68 158 92 321-185v68L897 768 739 677l-118 68-100-61z" fill="#253b3c"/>
<path d="m521 557 204-118 174 101 179-103 140 81-321 185-158-92-118 68z" fill="url(#grid)"/>
<g transform="translate(811 403)"><path d="m-72 80 72-42 85 48-72 42z" fill="#345950"/><path d="M-39-79 0-102l39 23L0-56z" fill="#b5dac2"/><path d="M-39-79 0-56V92l-39-22z" fill="#4a8f83"/><path d="m0-56 39-23V69L0 92z" fill="#286960"/><path d="m-30-49 14 8v22l-14-8zM-30-13l14 8v22l-14-8z" fill="#78fbd3"/><path d="M0-102v-36" stroke="#c3ffe9" stroke-width="2"/></g>
<g transform="translate(1107 444)"><path d="m-32-53 34-19 38 22-35 21z" fill="#dbb190"/><path d="m-32-53 37 24V91l-37-22z" fill="#a16b56"/><path d="m5-29 35-21V71L5 91z" fill="#633e3b"/><path d="m-23-29 13 8v25l-13-8zM-23 13l13 8v25l-13-8z" fill="#ffb57d"/></g>
<g fill="#c6a9ff"><path d="m909 627 12-36 18 23-11 20zM951 625l13-27 4 25-8 9z"/></g>
</svg>
<header class="brand"><span class="emblem">◈</span> ИСКУССТВО ВОЙНЫ <span class="brand-detail">ЛОКАЛЬНАЯ СТРАТЕГИЯ</span></header>
<div class="menu-content"><p class="eyebrow"><span></span> ПОЛЕВОЙ ТЕРМИНАЛ / 01</p><h1>Искусство<br>войны<span class="accent">.</span></h1>
<p class="intro">Разведайте местность, наладьте добычу<br>и лишите соперника последнего штаба.</p>
<nav class="menu-actions"><button class="primary" data-ui="new"><b>Новая игра</b>${icon("play",20)}</button><button data-ui="continue"><b>Продолжить</b>${icon("clock",20)}</button><button data-ui="load"><b>Загрузить</b>${icon("load",20)}</button><button data-ui="watch"><b>Наблюдать матч ИИ</b>${icon("scout",20)}</button>
<div class="utility"><button data-ui="settings">${icon("settings")} Настройки</button><button data-ui="help">${icon("help")} Как играть</button></div></nav></div>
<footer class="menu-footer"><span id="status"></span><a href="/?diagnostics">Диагностика →</a></footer>
<aside class="landscape-label"><span>■</span> СЕКТОРЫ 64–128 КЛЕТОК</aside></section>`;

export const game = `
<section class="game">
<header class="topbar">
  <button class="game-brand" data-ui="leave" aria-label="В главное меню" title="В главное меню">${icon("home",20)}</button>
  <div id="economy"></div>
  <div class="game-controls">
    <button id="pause" data-ui="pause" title="Пауза · Пробел"></button>
    <label class="sr" for="speed">Скорость</label>
    <select id="speed" title="Скорость игры. Перемирие и добыча идут в игровом времени">
      <option value="0.5">0,5×</option><option value="1">1×</option><option value="2">2×</option><option value="4">4×</option>
    </select>
    <button data-ui="gameMenu" title="Меню матча · Esc">${icon("menu")} Меню</button>
  </div>
</header>
<section class="field" id="field">
  <canvas id="battle" aria-label="Поле матча"></canvas>
  <div id="selection" hidden></div>
  <div class="field-info"><div id="fieldInfo"></div><div id="truce"></div><div id="post"></div></div>
  <div id="alerts" aria-live="polite"></div>
  <div class="guide" id="guide"></div>
  <small id="cursorCell" class="cursor-cell"></small>
  <details class="events" open><summary class="eyebrow">ЖУРНАЛ</summary><div id="events"></div></details>
</section>
<footer class="hud">
  <section class="map-panel"><p class="eyebrow">ОБЗОР <span>↑ С</span></p><canvas id="mini" width="128" height="128" aria-label="Мини-карта" title="ЛКМ: камера · ПКМ: подтвердить выбранный вылет или область"></canvas></section>
  <section class="info-panel"><p class="eyebrow">ВЫБРАНО <button data-ui="home" title="Показать штаб">${icon("hq",14)} Штаб</button></p><div id="inspect"></div></section>
  <section class="orders-panel">
    <p class="eyebrow"><span id="ordersLabel">ПРИКАЗЫ</span><button data-ui="help">${icon("help",14)} Управление</button></p>
    <div id="orders"></div><div id="observer"></div>
  </section>
</footer></section>`;

export const help = `<h2>Как играть</h2><p>В дуэли и режиме «Каждый за себя» побеждает последняя сторона со штабом. В «Командах» побеждает союз, у которого остался хотя бы один штаб, когда противник потерял все свои. Если штабов не осталось ни у кого, объявляется ничья.</p>
<p><b>Лимит обычного матча: 30 минут.</b> Если остались штабы нескольких сторон или команд, сравниваются очки: стоимость уцелевших отрядов и завершённых зданий с учётом доли оставшегося здоровья, плюс 10% добытых ресурсов. Равный счёт означает ничью.</p>
<p>Первые две игровые минуты идут без боя. Стройте и исследуйте карту. На скорости 4× перемирие длится 30 реальных секунд без паузы. У старых сохранений и контрольных позиций перемирия нет.</p>
<p><b>I</b> выберет свободного рабочего. Нажмите ПКМ по источнику. Когда рабочий донесёт груз до штаба или склада, запас увеличится. Для ремонта выберите рабочего и нажмите ПКМ по повреждённому своему зданию. На новом Рубеже ремонт расходует древесину и ненадолго останавливается после урона; на старых картах тратится железо.</p>
<p><span class="ore">${icon("ore")} Железо</span> и <span class="crystal">${icon("crystal")} кристаллы</span> нужны для строительства и найма. На новом «Рубеже» важны и другие ресурсы:</p>
<p><span class="wood">${icon("wood")} Древесина</span> ускоряет стройку после изучения «Плотников» в штабе. Пять сборов с дерева, затем на свободной клетке оно может вырасти рядом с двумя деревьями по сторонам.</p>
<p><span class="gold">${icon("gold")} Золото</span> открывает «Повозки» для быстрой доставки. На старом Рубеже на складе можно обменять древесину на железо, золото на кристаллы. На новом Рубеже полевой склад только принимает добычу. Через реку ведут деревянные переправы.</p>
<p><b>Торговый пост</b> отмечен ромбом. Нажмите на его название вверху слева. С 2:00 удерживайте площадь восемь секунд и оставьте там отряд. Противник на площади приостанавливает захват и обмен. У союзников общая зона и отдельные кошельки.</p>
<p><b>Новый Рубеж.</b> Начните с дерева и железа. Строительный двор открывает обработку кристаллов, золотодобычу и продвинутые здания. Стрелков нанимают с 5:00 на своём или союзном посту, после обработки кристаллов; на старом Рубеже наём начинается в 15:00. Штаб даёт личные места в армии, казармы расширяют лимит. Отряды в очереди и на борту занимают места, рабочие не учитываются. Сторожевая вышка видит дальше, чем атакует, и молчит во время перемирия.</p>
<p><b>Море · восемь сторон.</b> В режимах «Каждый за себя» и «2×2×2×2» карта 256×256. Постройте порт на берегу за древесину и закажите транспортное судно. Выберите отряды рядом с портом, затем берег высадки на том же море. Корабль вмещает восемь отрядов и не тратит нефть за рейс. У вертолёта на новом Рубеже есть предел дальности: он виден при выборе высадки.</p>
<p><b>Биомы.</b> В пустыне кактусы заменяют деревья. Для восстановления рядом нужны два растения того же вида. Камни и травинки на земле проходимы, крупные скалы, деревья и кактусы занимают клетку.</p>
<p><span class="oil">${icon("oil")} Нефть</span> можно добывать в пустыне или получать из скважин после изучения «Бурения». Выберите рабочего и нажмите «Развитие». Постройте станцию дронов для обзора или аэродром для переброски. Выберите пассажиров рядом с аэродромом, затем разведанное место высадки. Если оно занято, рейс вернётся. Отзыв не возвращает нефть.</p>
<p>Исследуйте три ступени в центре. В шахте можно подготовить один заряд. Расход нефти только при подготовке. С 2:00 укажите видимую клетку, зона и время до срабатывания появятся на карте. Союзники не затрагиваются.</p>
<ul><li><b>Камера:</b> WASD, края поля, колесо мыши и мини-карта.</li><li><b>Выбор:</b> ЛКМ или рамка; Shift добавляет; двойной клик выбирает видимые отряды того же типа.</li><li><b>Группы:</b> Ctrl + 1…9 запоминает выбор (если браузер перехватывает сочетание, используйте Shift + 1…9). Цифра вызывает группу; повторное нажатие переносит камеру.</li><li><b>ПКМ:</b> приказ по цели; для штаба и мастерской на земле задаёт точку сбора. Shift добавляет приказ в очередь.</li><li><b>F</b> выбирает движение с атакой, <b>P</b> патруль, <b>Q</b> остановку, <b>H</b> удержание позиции; <b>I</b> выбирает простаивающего рабочего.</li><li><b>Пробел:</b> пауза. <b>Esc:</b> отмена выбора приказа или открытие меню матча.</li></ul>`;
