/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
(function () {
  var sectionsDoc = JSON.parse(document.getElementById("sectionsData").textContent);
  var page = JSON.parse(document.getElementById("pageData").textContent);
  var pageId = window.__ATLAS_PAGE || "home";
  // База путей: пусто на своём сервере, "/atlas" когда атлас открыт через сайт.
  var BASE = window.__ATLAS_BASE || "";

  // Языки приходят из стандарта (Standards\i18n\index.json): код ничего не знает про их число.
  var LANGUAGES = sectionsDoc.languages || [{ code: "ru", title: "Русский" }];
  var DEFAULT_LANG = sectionsDoc.default_language || "ru";
  var LANGS_BOX = document.getElementById("langs");

  var lang = "ru";
  lang = DEFAULT_LANG;
  // Язык храним как тему, но надёжнее для телефонов: localStorage + две
  // first-party cookie (atlas_lang и общая с сайтом sia_lang). Диагностика
  // ниже остаётся в DOM/истории, чтобы с телефона можно было прислать лог.
  var LANG_STORE_KEY = "atlas-lang";
  var LANG_LOG_KEY = "atlas-lang-log";
  var LANG_DIAG = { events: [] };
  function langCookie(name) {
    try {
      var m = document.cookie.match(new RegExp("(?:^|;\\s*)" + name + "=([^;]+)"));
      return m ? decodeURIComponent(m[1]) : "";
    } catch (e) { return ""; }
  }
  function writeLangCookie(name, code) {
    try {
      document.cookie = name + "=" + encodeURIComponent(code) + "; Path=/; Max-Age=31536000; SameSite=Lax" +
        (location.protocol === "https:" ? "; Secure" : "");
      return langCookie(name) === code ? "ok" : "not-readback";
    } catch (e) { return "ERR " + (e && e.name || e); }
  }
  function rememberLanguage(code, origin) {
    var r = { at: new Date().toISOString(), event: origin, code: code, ls: "", cookieAtlas: "", cookieSite: "" };
    try {
      localStorage.setItem(LANG_STORE_KEY, code);
      r.ls = localStorage.getItem(LANG_STORE_KEY) === code ? "ok" : "mismatch";
    } catch (e) { r.ls = "ERR " + (e && e.name || e); }
    r.cookieAtlas = writeLangCookie("atlas_lang", code);
    r.cookieSite = writeLangCookie("sia_lang", code);
    LANG_DIAG.events.push(r);
    try {
      var hist = JSON.parse(localStorage.getItem(LANG_LOG_KEY) || "[]");
      if (!Array.isArray(hist)) hist = [];
      hist.push(r);
      localStorage.setItem(LANG_LOG_KEY, JSON.stringify(hist.slice(-12)));
    } catch (e) {}
    return r;
  }
  var query = "";
  var activeGroup = "";
  var activeChapter = chapterFromPath();

  var navBox = document.getElementById("nav");
  var sideBox = document.getElementById("side");
  var content = document.getElementById("content");
  var layout = document.getElementById("layout");
  var searchBox = document.getElementById("search");
  var searchWrap = document.getElementById("searchWrap");
  var searchGo = document.getElementById("searchGo");
  var metaBox = document.getElementById("meta");
  var themeBox = document.getElementById("themeSelect");
  var serverTheme = window.__ATLAS_THEME || "";
  var themeIds = themeBox ? Array.prototype.map.call(themeBox.options, function (option) { return option.value; }) : [];

  /// Оформление страницы Atlas: четыре темы приходят из ThemeManager (web/themes/*.json).
  /// Выбор хранится в браузере; смена темы в нативном окне сбрасывает старое веб-предпочтение.
  function applyAtlasTheme(themeId, persist) {
    if (themeIds.length && themeIds.indexOf(themeId) < 0) themeId = themeIds[0];
    if (!themeId) return;
    document.documentElement.setAttribute("data-atlas-theme", themeId);
    document.documentElement.style.colorScheme = (themeId === "qubit-11" || themeId === "vectra-9") ? "dark" : "light";
    if (themeBox) themeBox.value = themeId;
    if (persist) {
      try { localStorage.setItem("atlas-theme-web", themeId); } catch (e) {}
    }
  }
  function syncThemeToApp(themeId) {
    // В нативном Atlas тема должна стать общей до следующего открытия окна.
    // На публичном сайте/обычном браузере сообщения нет — работает localStorage.
    try {
      if (window.chrome && window.chrome.webview && window.chrome.webview.postMessage) {
        window.chrome.webview.postMessage({ type: "atlas-theme", theme: themeId });
      }
    } catch (e) {}
  }
  if (themeBox) {
    var initialTheme = serverTheme;
    try {
      var lastServerTheme = localStorage.getItem("atlas-theme-server");
      var savedTheme = localStorage.getItem("atlas-theme-web");
      if (lastServerTheme !== serverTheme) {
        // Настройка приложения изменилась — её выбор важнее старого сохранения страницы.
        if (savedTheme) localStorage.removeItem("atlas-theme-web");
        savedTheme = "";
        localStorage.setItem("atlas-theme-server", serverTheme);
      }
      if (savedTheme && themeIds.indexOf(savedTheme) >= 0) initialTheme = savedTheme;
    } catch (e) {}
    applyAtlasTheme(initialTheme, false);
    // Миграция старых сохранённых предпочтений (например LUMA-1 при serverTheme=qubit-11):
    // сообщаем теме ядру, чтобы она сохранилась и нативное окно стартовало уже в ней.
    if (initialTheme && initialTheme !== serverTheme) syncThemeToApp(initialTheme);
    themeBox.addEventListener("change", function () {
      applyAtlasTheme(themeBox.value, true);
      syncThemeToApp(themeBox.value);
    });
  }

  function chapterFromPath() {
    // На публичном сайте Атлас живёт под BASE="/atlas": прямой адрес /atlas/help/hmi-key
    // должен открывать ту же главу, что и /help/hmi-key на локальном сервере.
    var path = location.pathname;
    if (BASE && path.indexOf(BASE + "/") === 0) path = path.slice(BASE.length);
    var match = path.match(/^\/help\/([a-z0-9_-]+)/i);
    return match ? match[1] : "";
  }

  function t(value) {
    if (value == null) return "";
    if (typeof value === "string") return value;
    // Никакого отката на русский в других языках: показываем только перевод этого языка.
    return value[lang] || (lang === DEFAULT_LANG ? (value[DEFAULT_LANG] || "") : "") || "";
  }

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function words(n) {
    if (lang === "en") return n === 1 ? "item" : "items";
    if (lang === "zh") return "项";
    if (lang !== DEFAULT_LANG) return n === 1 ? "item" : "items";
    var m = Math.abs(n) % 100, d = m % 10;
    if (m > 10 && m < 20) return "материалов";
    if (d > 1 && d < 5) return "материала";
    if (d === 1) return "материал";
    return "материалов";
  }

  var L = {
    ru: { all: "Все", search: "Поиск: имя, назначение, id…", inputs: "Входы", outputs: "Выходы",
          terminals: "Терминалы", passport: "паспорт", found: "Найдено", more: "Открыть →", chapters: "Глав",
          files: "файлов", templates: "Шаблоны кода", external: "Внешние библиотеки",
          parts: "Части стандарта", version: "версия", missing: "место под картинку",
          widget: "виджет", code: "код", parameter: "Параметр", type: "Тип", default: "По умолчанию",
          snapshot: "СНИМОК", source: "источник", built: "собран", observed: "источник изменён", licenseLabel: "Лицензия MIT",
          noPreview: "нет актуального превью", translationRu: "перевод: RU",
          imageMissing: "изображение отсутствует · временный статус missing",
          translationOk: "перевод: полный", templateAvailable: "шаблон есть",
          templateOverridden: "шаблон USER-STANDART", templateMissing: "шаблон отсутствует",
          templateNotRequired: "без кодогенерации", usedIn: "Где применяется",
          exampleCount: "Примеров", withExamples: "С примерами", withoutExamples: "Без примеров",
          blockExamplesHint: "Сколько опубликованных проверенных примеров используют этот блок.",
          widgetExamplesHint: "Сколько опубликованных примеров используют FBD-блок, привязанный к этому виджету (поле widget в паспорте блока).",
          noExamples: "Опубликованных проверенных примеров для этого блока пока нет.",
          back: "← Все примеры", backUserExamples: "← Примеры Пользователей", userAuthor: "Пользователь",
          userExamplesLead: "Отобранные проекты пользователей FBD. Это живые папки авторов, а не учебные заготовки.",
          userExamplesShortNote: "Кураторская подборка реальных проектов пользователей. Проверка — компиляция без прошивки.",
          userUniqueBlocks: "Типов блоков",
          userVerification: "Проверка", userVerifiedCompile: "компиляция без прошивки",
          userNotHardwareTested: "Работа на реальной плате и оборудовании не проверялась.",
          blocksTitle: "Блоки в схеме", difficulty: "Сложность",
          learn: "Чему учит", description: "Описание", examplesEmpty: "Опубликованных примеров пока нет: импортёр не выдумывает схемы.",
          examplesSearch: "Поиск примеров: тема, блок, id…", examplesSearchHelp: "Ищем одновременно по названию, описанию, чему учит пример, сложности, id и названиям FBD-блоков. Несколько слов — все должны встретиться.", examplesReset: "Очистить поиск",
          sourceNote: "Источник примера — канонический каталог FBD; связи взяты из blocks[].passport.",
          related: "Связанные блоки", template: "Шаблон", translation: "Перевод",
          backToBlocks: "← Все блоки", blockNotFound: "Блок не найден", group: "Группа",
          technical: "Технические данные паспорта", codegen: "Кодогенерация", layer: "Слой",
          status: "Статус", options: "Варианты", min: "Минимум", max: "Максимум", step: "Шаг",
          examplesHere: "Примеры, где встречается", blocksInScheme: "Блоков в схеме",
          sourceDetails: "Источник и происхождение", none: "нет", widget: "Виджет",
          binding: "Привязка", passportId: "Паспорт", value: "Значение", librariesShort: "Библиотеки",
          purpose: "Назначение", problem: "Описание", how: "Как работает", tip: "Подсказка", constraints: "Ограничения",
          visualBadge: "VISUAL · ТОЛЬКО ДЛЯ ПЛАКАТА", visualTitle: "Визуальные блоки — только для плаката",
          visualLead: "Это декоративные элементы для плаката или схемы оборудования. Они не выполняют логику, не управляют железом и не генерируют код — на холсте просто пропускают сигнал для наглядности. Не путайте их с рабочими блоками.",
          visualExamplesHere: "Где встречается в примерах", backToVisual: "← Все визуальные блоки",
          visualNoExamples: "Это плакатный элемент: он может встречаться в декоративных примерах, но не является рабочим FBD-блоком.",
          openVisualPage: "Открыть страницу визуального блока →", visualSearch: "Поиск визуального блока…",
          deprecatedBadge: "АНТИПРИМЕР · УСТАРЕЛ",
          deprecatedLead: "Устаревший монолитный блок. Не используйте его в новых схемах: он заменён системным веб-сервером и однозадачными веб-кубиками.",
          replacedBy: "Чем заменить", widgetsAll: "Все виджеты",
          helpSearch: "Поиск по руководству: Wi-Fi, key, прошивка…", sources: "источники",
          helpSearchEmpty: "Ничего не найдено. Попробуйте другое слово или откройте главу слева.",
          themeChoice: "Тема оформления", searchAction: "Искать в атласе" },
    en: { all: "All", search: "Search: name, purpose, id…", inputs: "Inputs", outputs: "Outputs",
          terminals: "Terminals", passport: "passport", found: "Found", more: "Open →", chapters: "chapters",
          files: "files", templates: "Code templates", external: "External libraries",
          parts: "Standard parts", version: "version", missing: "picture slot",
          widget: "widget", code: "code", parameter: "Parameter", type: "Type", default: "Default",
          snapshot: "SNAPSHOT", source: "source", built: "built", observed: "source modified", licenseLabel: "MIT License",
          noPreview: "no current preview", translationRu: "translation: RU",
          imageMissing: "image unavailable · temporary missing status",
          translationOk: "translation: complete", templateAvailable: "template present",
          templateOverridden: "USER-STANDART template", templateMissing: "template missing",
          templateNotRequired: "no code generation", usedIn: "Used in",
          exampleCount: "Examples", withExamples: "With examples", withoutExamples: "Without examples",
          blockExamplesHint: "How many published, verified examples use this block.",
          widgetExamplesHint: "How many published examples use an FBD block linked to this widget through the widget field of the block passport.",
          noExamples: "No published verified examples for this block yet.",
          back: "← All examples", backUserExamples: "← User Examples", userAuthor: "User",
          userExamplesLead: "Curated FBD user projects from the authors' real folders, not teaching templates.",
          userExamplesShortNote: "A curated selection of real user projects. Verification: compile only, no flashing.",
          userUniqueBlocks: "Block types",
          userVerification: "Verification", userVerifiedCompile: "compile only, no flashing",
          userNotHardwareTested: "Operation on real hardware was not tested.",
          blocksTitle: "Blocks in the scheme", difficulty: "Difficulty",
          learn: "What it teaches", description: "Description", examplesEmpty: "No published examples yet; the importer does not invent schemes.",
          examplesSearch: "Search examples: topic, block, id…", examplesSearchHelp: "Searches title, summary, what the example teaches, difficulty, id and FBD block names at once. With several words, all must match.", examplesReset: "Clear search",
          sourceNote: "Example source is the canonical FBD catalogue; links come from blocks[].passport.",
          related: "Related blocks", template: "Template", translation: "Translation",
          backToBlocks: "← All blocks", blockNotFound: "Block not found", group: "Group",
          technical: "Passport technical data", codegen: "Code generation", layer: "Layer",
          status: "Status", options: "Options", min: "Minimum", max: "Maximum", step: "Step",
          examplesHere: "Examples where it appears", blocksInScheme: "Blocks in scheme",
          sourceDetails: "Source and provenance", none: "none", widget: "Widget",
          binding: "Binding", passportId: "Passport", value: "Value", librariesShort: "Libraries",
          purpose: "Purpose", problem: "Description", how: "How it works", tip: "Hint", constraints: "Constraints",
          visualBadge: "VISUAL · POSTER ONLY", visualTitle: "Visual blocks — poster only",
          visualLead: "These are decorative elements for a hardware poster or illustrative scheme. They perform no logic, control no hardware and generate no code — on the canvas they only pass a signal through for visual clarity. Do not confuse them with functional blocks.",
          visualExamplesHere: "Where it appears in examples", backToVisual: "← All visual blocks",
          visualNoExamples: "This is a poster-only visual element: it may appear in illustrative examples, but it is not a functional FBD block.",
          openVisualPage: "Open the visual block page →", visualSearch: "Search visual blocks…",
          deprecatedBadge: "ANTI-PATTERN · DEPRECATED",
          deprecatedLead: "Obsolete monolithic block. Do not use it in new schemes: replace it with the system web server and single-purpose web blocks.",
          replacedBy: "Replace with", widgetsAll: "All widgets",
          helpSearch: "Search the manual: Wi-Fi, key, flashing…", sources: "sources",
          helpSearchEmpty: "Nothing found. Try another word or open a chapter on the left.",
          themeChoice: "Appearance theme", searchAction: "Search the atlas" },
    zh: { all: "全部", search: "搜索：名称、用途、ID…", inputs: "输入", outputs: "输出",
          terminals: "端子", passport: "护照", found: "找到", more: "打开 →", chapters: "章",
          files: "个文件", templates: "代码模板", external: "外部库",
          parts: "标准部分", version: "版本", missing: "图片位置",
          widget: "组件", code: "代码", parameter: "参数", type: "类型", default: "默认",
          snapshot: "快照", source: "来源", built: "构建", observed: "来源修改", licenseLabel: "MIT 许可证",
          noPreview: "暂无当前预览", translationRu: "翻译：仅 RU",
          imageMissing: "图片缺失 · 临时 missing 状态",
          translationOk: "翻译：完整", templateAvailable: "模板存在",
          templateOverridden: "USER-STANDART 模板", templateMissing: "模板缺失",
          templateNotRequired: "不生成代码", usedIn: "用于",
          exampleCount: "示例", withExamples: "有示例", withoutExamples: "无示例",
          blockExamplesHint: "有多少个已发布的已验证示例使用了该模块。",
          widgetExamplesHint: "有多少个已发布示例使用了通过模块护照 widget 字段关联到该控件的 FBD 模块。",
          noExamples: "该模块暂无已发布的已验证示例。",
          back: "← 全部示例", backUserExamples: "← 用户示例", userAuthor: "用户",
          userExamplesLead: "精选的 FBD 用户项目，来自作者的真实文件夹，而不是教学模板。",
          userExamplesShortNote: "精选的真实用户项目；验证范围为仅编译、未烧录。",
          userUniqueBlocks: "模块种类",
          userVerification: "验证", userVerifiedCompile: "仅编译，未烧录",
          userNotHardwareTested: "未在真实硬件上测试。",
          blocksTitle: "电路图中的模块", difficulty: "难度",
          learn: "学习要点", description: "描述", examplesEmpty: "暂无已发布示例；导入器不会虚构电路图。",
          examplesSearch: "搜索示例：主题、模块、id…", examplesSearchHelp: "同时按标题、说明、学习要点、难度、id 和 FBD 模块名称搜索；多个词需全部匹配。", examplesReset: "清除搜索",
          sourceNote: "示例来自 FBD 标准目录；关联来自 blocks[].passport。",
          related: "相关模块", template: "模板", translation: "翻译",
          backToBlocks: "← 全部模块", blockNotFound: "未找到模块", group: "分组",
          technical: "护照技术数据", codegen: "代码生成", layer: "层",
          status: "状态", options: "选项", min: "最小", max: "最大", step: "步长",
          examplesHere: "出现的示例", blocksInScheme: "电路图中的模块",
          sourceDetails: "来源与出处", none: "无", widget: "组件",
          binding: "绑定", passportId: "护照", value: "值", librariesShort: "库",
          purpose: "用途", problem: "说明", how: "工作原理", tip: "提示", constraints: "限制",
          visualBadge: "VISUAL · 仅用于海报", visualTitle: "视觉模块 — 仅用于海报",
          visualLead: "这些是用于设备海报或示意图的装饰元素：不执行逻辑、不控制硬件、不生成代码；在画布上仅用于直观展示信号通过。请勿与工作模块混淆。",
          visualExamplesHere: "在示例中的出现位置", backToVisual: "← 全部视觉模块",
          visualNoExamples: "这是仅用于海报的视觉元素：可出现在示意示例中，但不是可工作的 FBD 模块。",
          openVisualPage: "打开视觉模块页面 →", visualSearch: "搜索视觉模块…",
          deprecatedBadge: "反例 · 已弃用",
          deprecatedLead: "已过时的整体式模块。请勿在新的电路图中使用：应改用系统 Web 服务器和单一职责的 Web 模块。",
          replacedBy: "替代模块", widgetsAll: "全部组件",
          helpSearch: "搜索手册：Wi-Fi、key、烧录…", sources: "来源",
          helpSearchEmpty: "没有找到。请尝试其他词，或在左侧打开章节。",
          themeChoice: "外观主题", searchAction: "在图集中搜索" }
  };

  function lt(key) {
    // Подписи интерфейса: для новых языков берём английские (данные при этом свои).
    return (L[lang] || L[DEFAULT_LANG] || L.en)[key];
  }

  function shortTime(value) {
    return String(value || "").replace("T", " ").replace(/\+.*$/, "");
  }

  function shot(item) {
    if (item.image) {
      return '<span class="shot"><img loading="lazy" decoding="async" src="' + BASE + "/" + esc(item.image) +
        '" alt="' + esc(t(item.name)) + '"></span>';
    }
    return '<span class="shot shot-missing"><span class="ph-note">' + esc(lt("imageMissing")) + "</span></span>";
  }

  function templateTag(tpl) {
    var status = (tpl || {}).status || "";
    if (status === "available") return '<span class="tag ok">' + esc(lt("templateAvailable")) + "</span>";
    if (status === "overridden") return '<span class="tag ok">' + esc(lt("templateOverridden")) + "</span>";
    if (status === "missing") return '<span class="tag bad">' + esc(lt("templateMissing")) + "</span>";
    if (status === "not_required") return '<span class="tag">' + esc(lt("templateNotRequired")) + "</span>";
    return "";
  }

  function renderFreshness() {
    var box = document.getElementById("freshness");
    if (!box) return;
    var m = (page && page.meta) || {};
    var parts = ['<span class="tag snapshot">' + esc(lt("snapshot")) + "</span>"];
    if (Array.isArray(m.source_programs) && m.source_programs.length) {
      parts.push("<span>" + esc(lt("sources")) + ": <b>" + m.source_programs.map(function (source) {
        return esc(source.program + " " + (source.version || ""));
      }).join(" · ") + "</b></span>");
    } else if (m.source_program) parts.push("<span>" + esc(lt("source")) + ": <b>" + esc(m.source_program) + "</b> " + esc(m.source_version || "") + "</span>");
    if (m.built_at) parts.push("<span>" + esc(lt("built")) + ": " + esc(shortTime(m.built_at)) + "</span>");
    if (m.updated_at) parts.push("<span>" + esc(lt("observed")) + ": " + esc(shortTime(m.updated_at)) + "</span>");
    if (m.count) parts.push("<span>" + m.count + "</span>");
    box.innerHTML = parts.join(" · ");
  }

  /// Переключатель языков строится из списка стандарта: добавили язык — появилась кнопка.
  function renderLangs() {
    if (!LANGS_BOX) return;
    LANGS_BOX.innerHTML = LANGUAGES.map(function (language) {
      var title = language.title || language.code;
      var short = language.code === "zh" ? title : language.code.toUpperCase();
      return '<button type="button" data-lang="' + esc(language.code) + '" class="' +
        (language.code === lang ? "on" : "") + '" title="' + esc(title) + '">' + esc(short) + "</button>";
    }).join("");

    Array.prototype.forEach.call(LANGS_BOX.querySelectorAll("button"), function (button) {
      button.addEventListener("click", function () {
        lang = button.getAttribute("data-lang");
        Array.prototype.forEach.call(LANGS_BOX.querySelectorAll("button"), function (other) {
          other.classList.toggle("on", other === button);
        });
        rememberLanguage(lang, "button");
        try {
          if (window.chrome && window.chrome.webview && window.chrome.webview.postMessage) {
            window.chrome.webview.postMessage({ type: "atlas-language", lang: lang });
          }
        } catch (e) {}
        render();
      });
    });
  }

  /* ── Навигация и подвал ─────────────────────────────────────────── */

  function renderNav() {
    // Открыт через сайт — показываем дорогу назад, чтобы человек не «уезжал» с сайта.
    if (BASE) {
      var brand = document.querySelector(".brand");
      if (brand && !document.querySelector(".back-site")) {
        brand.insertAdjacentHTML("afterend",
          '<a class="back-site" href="/">← siaplc.ru</a>');
      }
    }

    navBox.innerHTML = (sectionsDoc.sections || []).map(function (section) {
      var count = section.count ? '<span class="n">' + section.count + "</span>" : "";
      var cls = section.id === pageId ? ' class="on"' : "";
      return '<a href="' + BASE + section.path + '"' + cls + ">" + esc(t(section.title)) + count + "</a>";
    }).join("");
  }

  function renderFooter() {
    var m = (page && page.meta) || {};
    metaBox.className = "meta";
    var footerSource = Array.isArray(m.source_programs) && m.source_programs.length
      ? m.source_programs.map(function (source) { return source.program + " " + (source.version || ""); }).join(" · ")
      : (m.source_path || "");
    metaBox.textContent = [m.id || pageId, footerSource, m.built_at ? lt("built") + ": " + shortTime(m.built_at) : ""]
      .filter(Boolean).join(" · ");
  }

  function setSearch(placeholder) {
    if (placeholder) {
      // Не сбрасываем уже набранный запрос при перерисовке того же раздела:
      // иначе каждое нажатие клавиши очищало бы поиск. Сброс нужен только при
      // переходе в другой раздел с другим placeholder.
      var sectionChanged = searchBox.hidden || searchBox.placeholder !== placeholder;
      searchBox.hidden = false;
      if (searchWrap) searchWrap.hidden = false;
      searchBox.placeholder = placeholder;
      if (sectionChanged) {
        searchBox.value = "";
        query = "";
      }
    } else {
      searchBox.hidden = true;
      if (searchWrap) searchWrap.hidden = true;
    }
  }

  function readUrlSearch() {
    try { return new URLSearchParams(location.search).get("q") || ""; } catch (e) { return ""; }
  }

  function writeUrlSearch(raw) {
    try {
      var url = new URL(location.href);
      var value = String(raw == null ? "" : raw).trim();
      if (value) url.searchParams.set("q", value);
      else url.searchParams.delete("q");
      history.replaceState(history.state || {}, "", url.pathname + url.search + url.hash);
    } catch (e) {}
  }

  // На страницах с деревом слева поиск живёт прямо над списком: его невозможно не заметить.
  // Перемещаем один и тот же реальный input (без дублей), сохраняя фокус, значение и обработчики.
  function mountSearchInSide() {
    if (!searchWrap || !sideBox) return null;
    var list = document.getElementById("sideList");
    if (!list || list.parentNode !== sideBox) {
      sideBox.innerHTML = '<div class="side-search-host" id="sideSearchHost"></div><div class="side-list" id="sideList"></div>';
      list = document.getElementById("sideList");
    }
    var host = document.getElementById("sideSearchHost");
    if (host && searchWrap.parentNode !== host) host.appendChild(searchWrap);
    return list;
  }

  function restoreSearchToHeader() {
    var tools = document.querySelector(".tools");
    if (searchWrap && tools && searchWrap.parentNode !== tools) tools.insertBefore(searchWrap, tools.firstChild);
  }

  /* ── Главная ────────────────────────────────────────────────────── */

  function renderHome(data) {
    layout.classList.add("wide");
    sideBox.hidden = true;

    var intro = data.intro || {};
    var points = (intro.points || []).map(function (point) {
      return "<li>" + esc(t(point)) + "</li>";
    }).join("");

    var counts = {};
    (sectionsDoc.sections || []).forEach(function (section) { counts[section.id] = section.count || 0; });

    var doors = (data.doors || []).map(function (door) {
      var target = BASE + "/" + door.section;
      return '<a class="door" href="' + target + '">' +
        '<div class="door-top"><h3>' + esc(t(door.title)) + "</h3>" +
        '<span class="door-count">' + (door.count || 0) + "</span></div>" +
        "<p>" + esc(t(door.text)) + "</p>" +
        '<span class="more">' + lt("more") + "</span></a>";
    }).join("");

    var route = data.route || {};
    var steps = (route.steps || []).map(function (step) {
      return '<a class="route-step" href="' + BASE + '/help/' + esc(step.chapter) + '">' +
        '<span class="route-n">' + step.n + "</span><div><h4>" + esc(t(step.title)) + "</h4>" +
        "<p>" + esc(t(step.text)) + "</p></div></a>";
    }).join("");
    var roadmap = data.roadmap || {};
    var roadmapItems = (roadmap.items || []).map(function (item) {
      return "<article class=\"roadmap-item\"><h3>" + esc(t(item.title)) + "</h3>" +
        "<p>" + esc(t(item.text)) + "</p><ul>" +
        (item.points || []).map(function (point) { return "<li>" + esc(t(point)) + "</li>"; }).join("") +
        "</ul></article>";
    }).join("");
    var roadmapHtml = roadmap.title
      ? '<section class="roadmap-note" aria-label="' + esc(t(roadmap.title)) + '">' +
          '<p class="roadmap-status">' + esc(t(roadmap.status)) + "</p>" +
          "<h2>" + esc(t(roadmap.title)) + "</h2>" +
          '<p class="roadmap-lead">' + esc(t(roadmap.lead)) + "</p>" +
          roadmapItems + "</section>"
      : "";
    var showcase = "";
    var scDoc = data.showcase || {};
    var sc = (scDoc.by_lang || {})[lang] || (scDoc.by_lang || {}).ru;
    if (sc && sc.themes && sc.themes.length) {
      var theme = sc.themes[0];
      if (theme.screen && theme.screen.exists) {
        showcase = '<figure class="home-showcase"><img src="' + BASE + "/" + esc(theme.screen.url) +
          '" alt="' + esc(sc.title || "SiaPLC-Atlas") + '"><figcaption><b>' + esc(theme.title || sc.title || "") +
          "</b><br>" + esc(sc.summary || "") + "</figcaption></figure>";
      }
    }

    content.innerHTML =
      '<section class="home-hero">' +
        '<p class="eyebrow">SiaPLC · ' + esc(lang === "ru" ? "атлас и справка" : lang === "en" ? "atlas and manual" : "图集与手册") + "</p>" +
        "<h1>" + esc(t(intro.title)) + "</h1>" +
        '<p class="lead">' + esc(t(intro.lead)) + "</p>" +
        '<ul class="home-points">' + points + "</ul>" +
      "</section>" +
      '<div class="doors">' + doors + "</div>" +
      showcase +
      roadmapHtml +
      '<section class="route"><p class="eyebrow">' + esc(t(route.title)) + "</p>" +
        '<div class="route-list">' + steps + "</div></section>";
  }

  /* ── Блоки ──────────────────────────────────────────────────────── */

  function renderBlocks(data) {
    var detailMatch = location.pathname.match(/\/blocks\/([^/]+)\/?$/);
    if (detailMatch) {
      var detailId = detailMatch[1];
      try { detailId = decodeURIComponent(detailId); } catch (e) {}
      renderBlockDetail(data, detailId, "blocks");
      return;
    }
    layout.classList.remove("wide");
    sideBox.hidden = false;
    setSearch(lt("search"));
    if (!searchBox.value) searchBox.value = readUrlSearch();
    query = String(searchBox.value || "").trim().toLowerCase();

    var groups = data.groups || [];
    var total = groups.reduce(function (sum, group) { return sum + (group.items || []).length; }, 0);

    function matches(item, group) {
      if (!query) return true;
      var hay = [item.id, t(item.name), t(item.desc), t(item.how), t(item.purpose), t(item.tip),
                 group ? t(group.title) : "",
                 (item.inputs || []).map(function (p) { return p.id + " " + p.type + " " + t(p.title || ""); }).join(" "),
                 (item.outputs || []).map(function (p) { return p.id + " " + p.type + " " + t(p.title || ""); }).join(" "),
                 (item.terminals || []).map(function (p) { return p.id + " " + (p.kind || "") + " " + t(p.title || ""); }).join(" "),
                 (item.parameters || []).map(function (p) {
                   return p.name + " " + t(p.title) + " " + (p.type || "") +
                     (p.options !== undefined ? " " + JSON.stringify(p.options) : "");
                 }).join(" ")]
        .join(" ").toLowerCase();
      return hay.indexOf(query) >= 0;
    }

    function renderSide() {
      var visibleByGroup = {};
      var allFound = 0;
      groups.forEach(function (group) {
        var n = (group.items || []).filter(function (item) { return matches(item, group); }).length;
        visibleByGroup[group.slug] = n;
        allFound += n;
      });
      var html = '<button type="button" data-group="" class="' + (activeGroup === "" ? "on" : "") + '">' +
        esc(lt("all")) + '<span class="n">' + allFound + "</span></button>";
      groups.forEach(function (group) {
        html += '<button type="button" data-group="' + esc(group.slug) + '" class="' +
          (activeGroup === group.slug ? "on" : "") + '">' + esc(t(group.title)) +
          '<span class="n">' + visibleByGroup[group.slug] + "</span></button>";
      });
      var sideList = mountSearchInSide();
      if (!sideList) return;
      sideList.innerHTML = html;
      Array.prototype.forEach.call(sideList.querySelectorAll("button"), function (button) {
        button.addEventListener("click", function () {
          activeGroup = button.getAttribute("data-group");
          render();
        });
      });
    }

    function renderCards() {
      var shown = [];
      groups.forEach(function (group) {
        if (activeGroup && group.slug !== activeGroup) return;
        (group.items || []).forEach(function (item) {
          if (matches(item, group)) shown.push({ group: group, item: item });
        });
      });

      var group = null;
      groups.forEach(function (entry) { if (entry.slug === activeGroup) group = entry; });

      var head = group
        ? "<h1>" + esc(t(group.title)) + "</h1><p class=\"lead\">" + esc(t(group.desc)) + "</p>"
        : "<h1>" + esc(t(data.meta.title)) + "</h1><p class=\"lead\">" + esc(t(data.meta.desc)) + "</p>";

      function cardHtml(item) {
        var io = [];
        var ins = (item.inputs || []).map(function (p) { return p.id + (p.type ? " · " + p.type : ""); }).join(", ");
        var outs = (item.outputs || []).map(function (p) { return p.id + (p.type ? " · " + p.type : ""); }).join(", ");
        if (ins) io.push("<b>" + esc(lt("inputs")) + ":</b> " + esc(ins));
        if (outs) io.push("<b>" + esc(lt("outputs")) + ":</b> " + esc(outs));
        var badges = [];
        if (item.deprecated) badges.push('<span class="tag bad">' + esc(lt("deprecatedBadge")) + "</span>");
        if (!(item.translation || {}).complete) badges.push('<span class="tag warn">' + esc(lt("translationRu")) + "</span>");
        var tplTag = templateTag(item.template);
        if (tplTag) badges.push(tplTag);
        var exampleCount = item.examples_count !== undefined ? Number(item.examples_count) || 0 : (item.examples || []).length;
        badges.push(exampleCountBadge(exampleCount, "blockExamplesHint"));
        return '<a class="card" href="' + BASE + "/blocks/" + encodeURIComponent(item.id) + '">' +
          shot(item) + "<h3>" + esc(t(item.name)) + "</h3>" +
          '<p class="desc">' + esc(t(item.desc)) + "</p>" +
          (badges.length ? '<p class="badges">' + badges.join("") + "</p>" : "") +
          (io.length ? '<p class="io">' + io.join("<br>") + "</p>" : "") + "</a>";
      }

      // При простом листании разделы должны читаться как отдельные полки, а не как один
      // бесконечный поток карточек. Каждая непустая группа получает цветную плашку-заголовок.
      // При поиске/выборе раздела выводятся только группы, где действительно есть совпадения.
      var sections = [];
      shown.forEach(function (pair) {
        var last = sections.length ? sections[sections.length - 1] : null;
        if (!last || last.group.slug !== pair.group.slug) {
          last = { group: pair.group, items: [] };
          sections.push(last);
        }
        last.items.push(pair.item);
      });
      var cards = sections.map(function (section, index) {
        var tone = index % 2 === 0 ? "blue" : "orange";
        return '<section class="block-group" data-group="' + esc(section.group.slug) + '">' +
          '<h2 class="group-banner group-banner-' + tone + '">' +
            '<span class="group-banner-title">' + esc(t(section.group.title)) + "</span>" +
            '<span class="group-banner-count">' + section.items.length + "</span>" +
          "</h2>" +
          '<div class="grid">' + section.items.map(cardHtml).join("") + "</div></section>";
      }).join("");

      var shownWithExamples = shown.filter(function (pair) {
        var item = pair.item;
        return (item.examples_count !== undefined ? Number(item.examples_count) || 0 : (item.examples || []).length) > 0;
      }).length;
      content.innerHTML = head + '<div class="block-groups">' + cards + "</div>" +
        '<p class="empty">' + lt("found") + ": " + shown.length + " · " + total +
        " · " + esc(lt("withExamples")) + ": " + shownWithExamples +
        " · " + esc(lt("withoutExamples")) + ": " + (shown.length - shownWithExamples) + "</p>";

    }

    renderSide();
    renderCards();
  }

  function plainValue(value) {
    if (value === null || value === undefined || value === "") return "—";
    return typeof value === "object" ? JSON.stringify(value) : String(value);
  }

  function exampleCountBadge(count, hintKey) {
    var n = Number(count) || 0;
    return '<span class="tag ex example-count' + (n === 0 ? " zero" : "") + '" title="' + esc(lt(hintKey)) +
      '" data-examples-count="' + n + '">' + esc(lt("exampleCount")) + ": <b>" + n + "</b></span>";
  }

  function blockDetailPorts(list, title) {
    if (!list || !list.length) {
      return '<div class="data-block"><h3>' + esc(title) + '</h3><p class="muted">' + esc(lt("none")) + "</p></div>";
    }
    return '<div class="data-block"><h3>' + esc(title) + '</h3><table class="data-table"><tbody>' +
      list.map(function (port) {
        var titleText = t(port.title || "");
        var extra = port.voltage !== undefined && port.voltage !== null ? ' <span class="type">' + esc(String(port.voltage)) + ' В</span>' : "";
        return "<tr><td><b>" + esc(port.id) + "</b>" + (titleText ? ' <span class="muted">' + esc(titleText) + "</span>" : "") +
          '</td><td><span class="tag">' + esc(port.type || port.kind || "—") + "</span>" + extra + "</td></tr>";
      }).join("") + "</tbody></table></div>";
  }

  function blockDetailKv(rows) {
    return '<dl class="kv">' + rows.map(function (row) {
      return '<div class="kv-row"><dt>' + esc(row[0]) + "</dt><dd>" + row[1] + "</dd></div>";
    }).join("") + "</dl>";
  }

  function renderBlockDetail(data, id, route) {
    layout.classList.add("wide");
    sideBox.hidden = true;
    setSearch("");
    var back = '<p><a class="back-link" href="' + BASE + (route === "visual" ? "/visual" : "/blocks") + '">' +
      esc(lt(route === "visual" ? "backToVisual" : "backToBlocks")) + "</a></p>";
    var found = null;
    (data.groups || []).forEach(function (group) {
      (group.items || []).forEach(function (item) { if (item.id === id) found = { group: group, item: item }; });
    });
    (data.visuals || []).forEach(function (item) {
      if (item.id === id) found = { group: null, item: item };
    });
    if (!found) {
      content.innerHTML = back + "<h1>" + esc(lt("blockNotFound")) + '</h1><p class="lead"><code>' + esc(id) + "</code></p>";
      document.title = lt("blockNotFound") + " — Атлас SiaPLC";
      return;
    }
    var group = found.group;
    var item = found.item;
    var isVisual = !!item.visual_only;
    var groupLabel = group ? t(group.title) : lt("visualBadge");
    var tpl = item.template || {};
    var cg = item.codegen || {};
    document.title = (isVisual ? "VISUAL · " : "") + t(item.name) + " — " + t(data.meta.title) + " — Атлас SiaPLC";

    var visualImage = item.image
      ? '<figure class="block-figure"><img src="' + BASE + "/" + esc(item.image) + '" alt="' + esc(t(item.name)) + '"></figure>'
      : '<div class="block-figure block-figure-missing"><span>' + esc(lt("imageMissing")) + "</span></div>";

    var narrative = "";
    [["purpose", item.purpose], ["problem", item.desc], ["how", item.how], ["tip", item.tip]].forEach(function (pair) {
      var value = t(pair[1]);
      if (value) narrative += '<section class="data-prose"><h2>' + esc(lt(pair[0])) + "</h2><p>" + esc(value) + "</p></section>";
    });

    var params = item.parameters || [];
    var paramHtml = params.length
      ? '<div class="table-scroll"><table class="data-table params-table"><thead><tr><th>' + esc(lt("parameter")) + "</th><th>" + esc(lt("type")) +
        "</th><th>" + esc(lt("default")) + "</th><th>" + esc(lt("constraints")) + "</th></tr></thead><tbody>" +
        params.map(function (param) {
          var limits = [];
          if (param.min !== undefined) limits.push(lt("min") + ": " + plainValue(param.min));
          if (param.max !== undefined) limits.push(lt("max") + ": " + plainValue(param.max));
          if (param.step !== undefined) limits.push(lt("step") + ": " + plainValue(param.step));
          if (param.options !== undefined) limits.push(lt("options") + ": " + plainValue(param.options));
          if (param.unit !== undefined) limits.push("unit: " + plainValue(param.unit));
          var name = t(param.title) || param.name;
          return "<tr><td><b>" + esc(name) + "</b>" + (param.title && name !== param.name ? ' <span class="type">' + esc(param.name) + "</span>" : "") +
            "</td><td>" + esc(param.type || "—") + "</td><td><code>" + esc(plainValue(param.default)) + "</code></td><td>" +
            esc(limits.length ? limits.join(" · ") : "—") + "</td></tr>";
        }).join("") + "</tbody></table></div>"
      : '<p class="muted">' + esc(lt("none")) + "</p>";

    var libs = cg.libraries;
    var libsText = Array.isArray(libs)
      ? (libs.length ? libs.join(", ") : lt("none"))
      : (libs && Object.keys(libs).length ? JSON.stringify(libs) : lt("none"));
    var codegenKv = blockDetailKv([
      ["class", "<code>" + esc(plainValue(cg.class)) + "</code>"],
      ["init", "<code>" + esc(plainValue(cg.init)) + "</code>"],
      ["update", "<code>" + esc(plainValue(cg.update)) + "</code>"],
      ["constructor", "<code>" + esc(plainValue(cg.constructor)) + "</code>"],
      ["snippet", "<code>" + esc(plainValue(cg.snippet)) + "</code>"],
      [lt("librariesShort"), "<code>" + esc(libsText) + "</code>"]
    ]);

    var technical = [];
    technical.push(["id", "<code>" + esc(item.id) + "</code>"]);
    technical.push([lt("version"), esc(item.version || "—")]);
    technical.push([lt("passportId"), "<code>" + esc(item.passport || "—") + "</code>"]);
    technical.push(["category / kind", esc((item.category || "—") + " / " + (item.kind || "—"))]);
    technical.push([lt("group"), esc(groupLabel)]);
    technical.push([lt("widget"), esc(item.widget || lt("none"))]);
    technical.push([lt("binding"), item.binding && Object.keys(item.binding).length ? "<code>" + esc(JSON.stringify(item.binding)) + "</code>" : esc(lt("none"))]);
    technical.push([lt("status"), templateTag(tpl) || esc(lt("none"))]);
    technical.push([lt("layer"), esc(tpl.layer || "—")]);
    technical.push([lt("template"), tpl.path ? "<code>" + esc(tpl.path) + "</code>" : esc(lt("none"))]);
    technical.push(["template SHA-256", tpl.sha256 ? "<code>" + esc(tpl.sha256) + "</code>" : "—"]);
    technical.push(["image", esc(item.image_status || "—") + (item.image_source ? ' <code>' + esc(item.image_source) + "</code>" : "") +
      (item.image_sha256 ? ' · <code>' + esc(item.image_sha256) + "</code>" : "")]);
    technical.push([lt("source"), esc((item.source_program || "—") + " " + (item.source_version || ""))]);
    technical.push(["source_path", "<code>" + esc(item.source_path || "—") + "</code>"]);
    technical.push(["source_sha256", "<code>" + esc(item.source_sha256 || "—") + "</code>"]);
    technical.push(["source_mtime", esc(item.source_mtime || "—")]);
    var tr = item.translation || {};
    var trText = tr.complete ? lt("translationOk") : lt("translationRu") +
      (tr.fallback_to_ru && tr.fallback_to_ru.length ? " (" + tr.fallback_to_ru.join(", ") + ")" : "");
    technical.push([lt("translation"), esc(trText)]);

    var links = item.examples || [];
    var examplesHtml = links.length ? '<div class="related-examples">' + links.map(function (ex) {
      var thumb = ex.screenshot && ex.screenshot.exists && ex.screenshot.url
        ? '<div class="example-thumb"><img loading="lazy" src="' + BASE + "/" + esc(ex.screenshot.url) + '" alt="' + esc(t(ex.title)) + '"></div>'
        : "";
      return '<a class="related-example" href="' + BASE + "/examples/" + encodeURIComponent(ex.slug) + '">' + thumb +
        "<h3>" + esc(t(ex.title)) + "</h3>" +
        '<p class="badges"><span class="tag">' + esc(lt("difficulty")) + ": " + esc(ex.difficulty || "—") + "</span>" +
        '<span class="tag">' + esc(lt("blocksInScheme")) + ": " + esc(plainValue(ex.blocks_count)) + "</span></p>" +
        '<p class="ex-summary">' + esc(t(ex.summary || {})) + "</p>" +
        '<span class="more">' + esc(lt("more")) + "</span></a>";
    }).join("") + "</div>" : '<p class="empty-inline">' + esc(lt(isVisual ? "visualNoExamples" : "noExamples")) + "</p>";

    var roleBanner = "";
    if (isVisual) {
      roleBanner = '<section class="visual-role-banner" role="note"><div class="visual-badge">' + esc(lt("visualBadge")) + "</div>" +
        "<p>" + esc(t(item.visual_notice || {})) + "</p>" +
        (route === "blocks" ? '<p><a class="visual-page-link" href="' + BASE + "/visual/" + encodeURIComponent(item.id) + '">' +
          esc(lt("openVisualPage")) + "</a></p>" : "") + "</section>";
    } else if (item.deprecated) {
      var replacements = (item.replaced_by || []).map(function (rid) {
        return '<a class="chip" href="' + BASE + "/blocks/" + encodeURIComponent(rid) + '"><code>' + esc(rid) + "</code></a>";
      }).join(" ");
      roleBanner = '<section class="deprecated-role-banner" role="note"><div class="deprecated-badge">' +
        esc(lt("deprecatedBadge")) + "</div><p>" + esc(lt("deprecatedLead")) + "</p>" +
        (replacements ? '<p><b>' + esc(lt("replacedBy")) + ":</b></p><div class=\"chips\">" + replacements + "</div>" : "") + "</section>";
    }
    content.innerHTML = back +
      '<div class="block-detail-head"><p class="eyebrow">' + esc(groupLabel) + " · id " + esc(item.id) + "</p><h1>" + esc(t(item.name)) + "</h1></div>" +
      roleBanner +
      '<div class="block-detail"><div class="block-detail-main">' +
        visualImage + narrative +
        '<section class="data-section"><h2>' + esc(lt("inputs")) + ", " + esc(lt("outputs")) + ", " + esc(lt("terminals")) + "</h2>" +
          blockDetailPorts(item.inputs, lt("inputs")) + blockDetailPorts(item.outputs, lt("outputs")) + blockDetailPorts(item.terminals, lt("terminals")) + "</section>" +
        '<section class="data-section"><h2>' + esc(lt("parameter")) + "</h2>" + paramHtml + "</section>" +
        '<section class="data-section"><h2>' + esc(lt("technical")) + "</h2>" + blockDetailKv(technical) +
          '<h3>' + esc(lt("codegen")) + "</h3>" + codegenKv + "</section>" +
      "</div>" +
      '<aside class="block-detail-side"><h2>' + esc(lt(isVisual ? "visualExamplesHere" : "examplesHere")) + "</h2>" + examplesHtml + "</aside></div>";
  }

  /* ── Визуальные блоки: только для плаката ───────────────────────── */

  function renderVisuals(data) {
    var detailMatch = location.pathname.match(/\/visual\/([^/]+)\/?$/);
    if (detailMatch) {
      var detailId = detailMatch[1];
      try { detailId = decodeURIComponent(detailId); } catch (e) {}
      renderBlockDetail({ groups: [], visuals: data.items || [], meta: data.meta }, detailId, "visual");
      return;
    }
    layout.classList.remove("wide");
    sideBox.hidden = true;
    restoreSearchToHeader();
    setSearch(lt("visualSearch"));
    var items = data.items || [];
    function draw() {
      var shown = items.filter(function (item) {
        if (!query) return true;
        return (item.id + " " + t(item.name) + " " + t(item.desc)).toLowerCase().indexOf(query) >= 0;
      });
      var cards = shown.map(function (item) {
        return '<a class="card visual-card" href="' + BASE + "/visual/" + encodeURIComponent(item.id) + '">' +
          shot(item) + '<p class="visual-card-badge">' + esc(lt("visualBadge")) + "</p>" +
          "<h3>" + esc(t(item.name)) + "</h3>" +
          '<p class="desc">' + esc(t(item.desc)) + "</p>" +
          '<p class="io"><code>' + esc(item.id) + "</code></p></a>";
      }).join("");
      content.innerHTML = '<div class="visual-list-head"><p class="eyebrow">VISUAL ONLY</p><h1>' +
        esc(lt("visualTitle")) + '</h1><div class="visual-banner-strong"><span class="visual-badge">' +
        esc(lt("visualBadge")) + "</span><p>" + esc(lt("visualLead")) + "</p></div></div>" +
        '<div class="grid visual-grid">' + cards + "</div>" +
        '<p class="empty">' + esc(lt("found")) + ": " + shown.length + " · " + items.length + "</p>";
    }
    draw();
    searchBox.oninput = function (event) {
      query = String(event.target.value || "").trim().toLowerCase();
      draw();
    };
  }

  /* ── Руководство ────────────────────────────────────────────────── */

  function renderHelp(data) {
    layout.classList.remove("wide");
    sideBox.hidden = false;
    setSearch(lt("helpSearch"));

    var chapters = data.chapters || [];
    var top = chapters.filter(function (chapter) { return chapter.depth === 0; });
    if (!activeChapter) activeChapter = top.length ? top[0].id : "";
    if (!searchBox.value) searchBox.value = readUrlSearch();
    var helpQuery = String(searchBox.value || "").trim().toLowerCase();

    function chapterTitle(chapter) { return t(chapter.title); }
    function chapterLines(chapter) {
      var raw = chapter.text;
      if (Array.isArray(raw)) return raw;
      if (raw && typeof raw === "object") return raw[lang] || raw[DEFAULT_LANG] || [];
      return [];
    }
    function chapterMatches(chapter) {
      if (!helpQuery) return true;
      return (chapterTitle(chapter) + " " + chapterLines(chapter).join(" ")).toLowerCase().indexOf(helpQuery) >= 0;
    }

    var shownChapters = chapters.filter(chapterMatches);
    var side = shownChapters.map(function (chapter) {
      var cls = "lvl" + Math.min(2, chapter.depth + 1) + (chapter.id === activeChapter ? " on" : "");
      return '<button type="button" data-chapter="' + esc(chapter.id) + '" class="' + cls + '">' +
        esc(chapterTitle(chapter)) + "</button>";
    }).join("");
    var sideList = mountSearchInSide();
    if (sideList) sideList.innerHTML = side;

    Array.prototype.forEach.call((sideList || sideBox).querySelectorAll("button"), function (button) {
      button.addEventListener("click", function () {
        activeChapter = button.getAttribute("data-chapter");
        searchBox.value = "";
        writeUrlSearch("");
        history.pushState({}, "", BASE + "/help/" + activeChapter);
        renderHelp(data);
      });
    });

    if (helpQuery) {
      var results = shownChapters.map(function (entry) {
        var lines = chapterLines(entry);
        var hit = lines.filter(function (line) { return line.toLowerCase().indexOf(helpQuery) >= 0; })[0] || lines[0] || "";
        if (hit.length > 260) hit = hit.slice(0, 257) + "…";
        return '<button type="button" class="help-result" data-result="' + esc(entry.id) + '"><h3>' +
          esc(chapterTitle(entry)) + '</h3><p class="help-result-id">' + esc(entry.id) + "</p><p>" + esc(hit) + "</p></button>";
      }).join("");
      content.innerHTML = '<h1>' + esc(t(data.meta.title)) + '</h1><p class="lead">' + esc(lt("found")) +
        ": " + shownChapters.length + '</p><div class="help-results">' +
        (results || '<p class="empty">' + esc(lt("helpSearchEmpty")) + "</p>") + "</div>";
      Array.prototype.forEach.call(content.querySelectorAll("[data-result]"), function (button) {
        button.addEventListener("click", function () {
          activeChapter = button.getAttribute("data-result");
          searchBox.value = "";
          writeUrlSearch("");
          history.pushState({}, "", BASE + "/help/" + activeChapter);
          renderHelp(data);
        });
      });
      searchBox.oninput = function (event) {
        searchBox.value = String(event.target.value || "");
        writeUrlSearch(searchBox.value);
        renderHelp(data);
      };
      return;
    }

    var chapter = null;
    chapters.forEach(function (entry) { if (entry.id === activeChapter) chapter = entry; });

    if (!chapter) {
      content.innerHTML = "<h1>" + esc(t(data.meta.title)) + "</h1><p class=\"lead\">" +
        esc(t(data.meta.desc)) + "</p>";
      return;
    }

    var parts = [];
    parts.push('<p class="eyebrow">' + esc(data.meta.title ? t(data.meta.title) : "") + "</p>");
    parts.push("<h1>" + esc(chapterTitle(chapter)) + "</h1>");

    chapterLines(chapter).forEach(function (line) {
      parts.push("<p>" + esc(line) + "</p>");
    });

    (chapter.figures || []).forEach(function (figure) {
      if (figure.image) {
        parts.push('<figure><img src="' + BASE + "/" + esc(figure.image) + '" alt="' + esc(t(figure.caption)) +
          '" loading="lazy"><figcaption>' + esc(t(figure.caption)) + "</figcaption></figure>");
      }
    });

    content.innerHTML = '<article class="chapter">' + parts.join("") + "</article>";
    searchBox.oninput = function (event) {
      searchBox.value = String(event.target.value || "");
      writeUrlSearch(searchBox.value);
      renderHelp(data);
    };
  }

  /* ── Виджеты ────────────────────────────────────────────────────── */

  function renderWidgets(data) {
    layout.classList.remove("wide");
    sideBox.hidden = false;
    setSearch("Поиск виджета…");
    if (!searchBox.value) searchBox.value = readUrlSearch();
    query = String(searchBox.value || "").trim().toLowerCase();

    var items = data.items || [];
    var tree = Array.isArray(data.tree) ? data.tree : [];
    var activeCategory = "";
    var activeGroup = "";
    var collapsed = {};
    var queryCollapsed = {};
    var renderedQuery = null;
    // Как проводник на ПК: сначала видно всё дерево верхних папок; ветка раскрывается
    // треугольником или автоматически при выборе её раздела.
    tree.forEach(function (cat) { collapsed[cat.name] = true; });

    function itemPath(item) {
      if (Array.isArray(item.tree_path) && item.tree_path.length) return item.tree_path;
      return [item.category || "", item.group || ""];
    }
    function queryMatches(item) {
      if (!query) return true;
      var path = itemPath(item);
      return [item.id, t(item.name), item.purpose, item.how, item.hint,
              item.category, item.group, path.join(" "), (item.display || []).join(" "),
              JSON.stringify(item.demo || {})].join(" ").toLowerCase().indexOf(query) >= 0;
    }
    function itemMatches(item) {
      if (activeCategory && itemPath(item)[0] !== activeCategory) return false;
      if (activeGroup !== "" && itemPath(item)[1] !== activeGroup) return false;
      return queryMatches(item);
    }

    function renderTree() {
      if (query !== renderedQuery) {
        queryCollapsed = {};
        renderedQuery = query;
      }
      var filtered = !!query;
      var rootCount = filtered ? items.filter(queryMatches).length : items.length;
      var html = '<button type="button" class="wt-root' + (activeCategory === "" ? " on" : "") +
        '" data-wt-root><span class="wt-root-title">' + esc(lt("widgetsAll")) +
        '</span><span class="n">' + rootCount + "</span></button>";
      tree.forEach(function (cat) {
        var found = items.filter(function (item) {
          return itemPath(item)[0] === cat.name && queryMatches(item);
        });
        var foundByGroup = {};
        found.forEach(function (item) {
          var grp = itemPath(item)[1] || "";
          foundByGroup[grp] = (foundByGroup[grp] || 0) + 1;
        });
        if (filtered && !found.length) return;
        var open = filtered ? !queryCollapsed[cat.name] : !collapsed[cat.name];
        var shownCount = filtered ? found.length : cat.count;
        // При поиске показываем только непустые совпавшие ветки и автоматически раскрываем их.
        var liveGroups = (cat.groups || []).filter(function (g) {
          return filtered ? (foundByGroup[g.name] || 0) > 0 : g.count > 0;
        });
        var hasChildren = liveGroups.length > 0;
        html += '<div class="wt-branch">' +
          '<div class="wt-row wt-row-1">' +
            (hasChildren
              ? '<button type="button" class="wt-toggle" data-wt-toggle="' + esc(cat.name) +
                '" aria-expanded="' + (open ? "true" : "false") + '" aria-label="' +
                esc((open ? "Свернуть " : "Развернуть ") + cat.name) + '">' + (open ? "▾" : "▸") + "</button>"
              : '<span class="wt-toggle wt-toggle-empty" aria-hidden="true"></span>') +
            '<button type="button" class="wt-label wt-level1-button' +
              (activeCategory === cat.name && activeGroup === "" ? " on" : "") +
              (shownCount === 0 ? " wt-empty" : "") + '" data-wt-cat="' + esc(cat.name) + '">' +
              '<span class="wt-name">' + esc(cat.name) + '</span><span class="n">' + shownCount + "</span></button>" +
          "</div>";
        if (hasChildren && open) {
          html += '<div class="wt-children">' + liveGroups.map(function (g) {
            var selected = activeCategory === cat.name && activeGroup === g.name;
            var groupCount = filtered ? (foundByGroup[g.name] || 0) : g.count;
            return '<button type="button" class="wt-group-button' + (selected ? " on" : "") +
              (groupCount === 0 ? " wt-empty" : "") + '" data-wt-cat="' + esc(cat.name) +
              '" data-wt-group="' + esc(g.name) + '"><span class="wt-name">' +
              esc(g.name || "Без подраздела") + '</span><span class="n">' + groupCount + "</span></button>";
          }).join("") + "</div>";
        }
        html += "</div>";
      });
      var sideList = mountSearchInSide();
      if (!sideList) return;
      sideList.innerHTML = '<nav class="wt-tree" aria-label="Иерархия виджетов">' + html + "</nav>";
      var root = sideList.querySelector("[data-wt-root]");
      if (root) root.addEventListener("click", function () {
        activeCategory = ""; activeGroup = "";
        tree.forEach(function (cat) { collapsed[cat.name] = true; });
        draw();
      });
      Array.prototype.forEach.call(sideList.querySelectorAll("[data-wt-toggle]"), function (button) {
        button.addEventListener("click", function () {
          var name = button.getAttribute("data-wt-toggle");
          if (query) queryCollapsed[name] = !queryCollapsed[name];
          else collapsed[name] = !collapsed[name];
          renderTree();
        });
      });
      Array.prototype.forEach.call(sideList.querySelectorAll("[data-wt-cat]"), function (button) {
        button.addEventListener("click", function () {
          activeCategory = button.getAttribute("data-wt-cat");
          activeGroup = button.hasAttribute("data-wt-group") ? button.getAttribute("data-wt-group") : "";
          if (activeGroup === "") collapsed[activeCategory] = false;
          draw();
        });
      });
    }

    function draw() {
      renderTree();
      var shown = items.filter(itemMatches);
      var byPath = {};
      shown.forEach(function (item) {
        var p = itemPath(item);
        var key = (p[0] || "") + "\u0000" + (p[1] || "");
        (byPath[key] = byPath[key] || []).push(item);
      });
      function cardHtml(item) {
        var p = itemPath(item);
        var exampleCount = item.examples_count !== undefined ? Number(item.examples_count) || 0 : 0;
        return '<div class="widget">' + shot(item) + "<h4>" + esc(item.name) + "</h4><p>" +
          esc(item.purpose) + '</p><p class="widget-meta">' + esc(p[0] || "") +
          (p[1] ? " / " + esc(p[1]) : "") +
          (item.version ? " · v" + esc(item.version) : "") + " · id " + esc(item.id) + "</p>" +
          '<p class="badges widget-examples">' + exampleCountBadge(exampleCount, "widgetExamplesHint") + "</p></div>";
      }
      var sections = [];
      var sectionIndex = 0;
      tree.forEach(function (cat) {
        var groupSections = (cat.groups || []).map(function (g) {
          var list = byPath[(cat.name || "") + "\u0000" + (g.name || "")] || [];
          return list.length ? { name: g.name, items: list } : null;
        }).filter(Boolean);
        if (!groupSections.length) return;
        var catCount = groupSections.reduce(function (sum, g) { return sum + g.items.length; }, 0);
        var topTone = sectionIndex % 2 === 0 ? "blue" : "orange";
        var subTone = topTone === "blue" ? "orange" : "blue";
        sectionIndex++;
        sections.push('<section class="widget-category" data-widget-category="' + esc(cat.name) + '">' +
          '<h2 class="widget-level-banner widget-level-banner-1 group-banner-' + topTone + '">' +
            '<span>' + esc(cat.name) + '</span><span class="widget-level-count">' + catCount + "</span></h2>" +
          groupSections.map(function (g) {
            return '<section class="widget-subcategory" data-widget-group="' + esc(g.name) + '">' +
              '<h3 class="widget-level-banner widget-level-banner-2 group-banner-' + subTone + '">' +
                '<span>' + esc(g.name || "Без подраздела") + '</span><span class="widget-level-count">' +
                g.items.length + "</span></h3>" +
              '<div class="widgets-grid">' + g.items.map(cardHtml).join("") + "</div></section>";
          }).join("") + "</section>");
      });

      var shownWithExamples = shown.filter(function (item) { return (Number(item.examples_count) || 0) > 0; }).length;
      content.innerHTML = "<h1>" + esc(t(data.meta.title)) + "</h1>" +
        '<p class="lead">' + esc(t(data.meta.desc)) + "</p>" +
        '<p class="empty">' + lt("found") + ": " + shown.length + " · " + items.length +
        " · " + esc(lt("withExamples")) + ": " + shownWithExamples +
        " · " + esc(lt("withoutExamples")) + ": " + (shown.length - shownWithExamples) + "</p>" +
        (sections.length ? '<div class="widget-tree-content">' + sections.join("") + "</div>" :
          '<p class="empty">' + esc(lt("widgetsAll")) + ": 0</p>");
    }

    draw();
    searchBox.oninput = function (event) {
      searchBox.value = String(event.target.value || "");
      query = searchBox.value.trim().toLowerCase();
      if (query) { activeCategory = ""; activeGroup = ""; }
      writeUrlSearch(searchBox.value);
      draw();
    };
  }

  /* ── Стандарты ──────────────────────────────────────────────────── */

  function renderNumberedStandards(numbered) {
    if (!numbered || !(numbered.items || []).length) return "";
    var html = '<section class="std-numbered" id="numbered-standards"><h2>Стандарты программ</h2>';
    if (numbered.updated) html += '<p class="empty">Обновлено: ' + esc(numbered.updated) + "</p>";
    (numbered.items || []).forEach(function (item) {
      html += '<details class="std-num-item" open><summary><span class="std-num-no">Стандарт №' +
        esc(item.number) + "</span> " + esc(item.title) + '</summary><div class="std-num-body">';
      if (item.summary) html += '<p class="lead">' + esc(item.summary) + "</p>";
      var meta = [];
      if (item.status) meta.push(item.status);
      if (item.approved) meta.push("принят " + item.approved);
      if (meta.length) html += '<p class="empty">' + esc(meta.join(" · ")) + "</p>";
      (item.sections || []).forEach(function (section) {
        if (section.title) html += "<h3>" + esc(section.title) + "</h3>";
        String(section.text || "").split("\n").forEach(function (line) {
          if (line.trim()) html += "<p>" + esc(line.trim()) + "</p>";
        });
        var bullets = section.bullets || [];
        if (bullets.length) {
          html += "<ul>" + bullets.map(function (b) { return "<li>" + esc(b) + "</li>"; }).join("") + "</ul>";
        }
      });
      if ((item.icons || []).length) {
        var grid = item.grid_size || 24;
        var sw = item.stroke_width || 1.75;
        var cap = item.linecap || "round";
        var join = item.linejoin || "round";
        html += '<div class="std-icons">';
        (item.icons || []).forEach(function (icon) {
          var paths = (icon.paths || []).map(function (p) { return '<path d="' + esc(p) + '"/>'; }).join("");
          html += '<div class="std-icon"><svg viewBox="0 0 ' + esc(grid) + " " + esc(grid) +
            '" width="36" height="36" fill="none" stroke="currentColor" stroke-width="' +
            esc(sw) + '" stroke-linecap="' + esc(cap) + '" stroke-linejoin="' + esc(join) +
            '" aria-hidden="true">' + paths + "</svg><div><h4>" + esc(icon.title || icon.id) +
            "</h4><p>" + esc(icon.use || "") + "</p></div></div>";
        });
        html += "</div>";
      }
      html += "</div></details>";
    });
    return html + "</section>";
  }

  function renderStandards(data) {
    layout.classList.remove("wide");
    sideBox.hidden = true;
    setSearch("");

    var rows = (data.parts || []).map(function (part) {
      return '<div class="row"><div><h4>' + esc(part.title) + "</h4><p>" +
        esc(t(part.purpose)) + "</p></div><span class=\"badge\">" + part.count + "</span></div>";
    }).join("");

    content.innerHTML = "<h1>" + esc(t(data.meta.title)) + "</h1>" +
      '<p class="lead">' + esc(t(data.meta.desc)) + "</p>" +
      '<p class="empty">' + lt("version") + " " + esc(data.meta.version || "") + " · " +
      data.meta.count + " " + lt("files") + "</p>" +
      renderNumberedStandards(data.numbered) +
      '<h2 style="font-size:1em;margin:14px 0 8px">' + esc(lt("parts")) + "</h2>" +
      '<div class="rows">' + rows + "</div>";
  }

  /* ── Библиотеки ─────────────────────────────────────────────────── */

  function renderLibraries(data) {
    layout.classList.remove("wide");
    sideBox.hidden = true;
    restoreSearchToHeader();
    setSearch("Поиск шаблона…");

    function draw() {
      var templates = (data.templates || []).filter(function (item) {
        if (!query) return true;
        return (item.file + " " + (item.block || "")).toLowerCase().indexOf(query) >= 0;
      }).slice(0, 400);

      var rows = templates.map(function (item) {
        var size = item.bytes < 1024 ? "<1 КБ" : Math.round(item.bytes / 1024) + " КБ";
        return '<div class="row"><div><h4>' + esc(item.block || item.file) + "</h4><p>" +
          esc(item.file) + (item.used_by && item.used_by.length ? " · " + esc(item.used_by.join(", ")) : "") +
          (item.source_sha256 ? " · sha256 " + esc(item.source_sha256.slice(0, 12)) + "…" : "") +
          "</p></div><span class=\"badge\">" + size + "</span></div>";
      }).join("");

      var external = (data.external || []).map(function (item) {
        return '<div class="row"><div><h4>' + esc(item.name) + "</h4><p>" +
          item.files + " " + lt("files") + "</p></div></div>";
      }).join("");

      content.innerHTML = "<h1>" + esc(t(data.meta.title)) + "</h1>" +
        '<p class="lead">' + esc(t(data.meta.desc)) + "</p>" +
        "<h2 style=\"font-size:1em;margin:14px 0 8px\">" + esc(lt("templates")) +
        " · " + (data.templates || []).length + "</h2>" +
        '<div class="rows">' + rows + "</div>" +
        (external
          ? "<h2 style=\"font-size:1em;margin:22px 0 8px\">" + esc(lt("external")) +
            " · " + (data.external || []).length + "</h2><div class=\"rows\">" + external + "</div>"
          : "");
    }

    draw();
    searchBox.oninput = function (event) {
      query = String(event.target.value || "").trim().toLowerCase();
      draw();
    };
  }

  /* ── Примеры схем ───────────────────────────────────────────────── */

  function exampleLearn(ex) {
    var learn = ex.learn;
    if (!learn) return [];
    if (Array.isArray(learn)) return learn;
    if (Array.isArray(learn[lang])) return learn[lang];
    if (Array.isArray(learn[DEFAULT_LANG])) return learn[DEFAULT_LANG];
    return [];
  }

  function exampleSearchHay(ex) {
    var difficultyNames = {
      basic: { ru: "Основы", en: "Basics", zh: "基础" },
      practice: { ru: "Практика", en: "Practice", zh: "练习" },
      project: { ru: "Проект", en: "Project", zh: "项目" }
    };
    var parts = [ex.id, ex.slug, ex.title ? t(ex.title) : "", ex.summary ? t(ex.summary) : "",
                 ex.difficulty || "", ex.contentVersion || "",
                 ex.difficulty && difficultyNames[ex.difficulty] ? t(difficultyNames[ex.difficulty]) : ""];
    parts = parts.concat(exampleLearn(ex).map(String));
    parts = parts.concat((ex.relatedBlocks || []).map(String));
    (ex.blocks || []).forEach(function (block) { parts.push(block.id || "", block.name ? t(block.name) : ""); });
    return parts.join(" ").toLowerCase().replace(/ё/g, "е");
  }

  function renderExamples(data) {
    layout.classList.remove("wide");
    sideBox.hidden = true;
    setSearch("");
    var items = data.items || [];
    var users = data.kind === "user-examples";
    var rootPath = users ? "/user-examples" : "/examples";
    var pathRe = users ? /\/user-examples\/([^/]+)\/?$/ : /\/examples\/([^/]+)\/?$/;
    var match = location.pathname.match(pathRe);
    var slug = "";
    try { slug = match ? decodeURIComponent(match[1]) : ""; } catch (e) {}
    var current = null;
    items.forEach(function (item) { if (item.slug === slug) current = item; });

    if (current) {
      var lines = exampleLearn(current).map(function (line) { return "<li>" + esc(line) + "</li>"; }).join("");
      var exampleShot = current.screenshot && current.screenshot.exists && current.screenshot.url
        ? '<figure class="example-detail-shot"><img src="' + BASE + "/" + esc(current.screenshot.url) + '" alt="' + esc(t(current.title)) + '"></figure>'
        : "";
      var blockHtml = (current.blocks || []).map(function (block) {
        var name = t(block.name);
        if (block.passport_exists) {
          return '<a class="chip' + (block.visual_only ? " visual-chip" : "") + '" href="' + BASE +
            (block.visual_only ? "/visual/" : "/blocks/") + encodeURIComponent(block.id) + '">' +
            (block.visual_only ? "<b>VISUAL</b> · " : "") + esc(name) + " <code>" + esc(block.id) + "</code></a>";
        }
        return '<span class="chip muted">' + esc(name) + " <code>" + esc(block.id) + "</code></span>";
      }).join("");
      var verification = "";
      var v = current.verification || {};
      if (users && v.kind === "compile_only") {
        var checked = [v.app, v.version, v.checked_at].filter(Boolean).join(" · ");
        verification = '<p class="source-note"><b>' + esc(lt("userVerification")) + ':</b> ' +
          esc(lt("userVerifiedCompile")) + (checked ? " · " + esc(checked) : "") +
          ". " + esc(lt("userNotHardwareTested")) + "</p>";
      }
      var origin = users
        ? '<p class="source-note">' + esc(lt("userExamplesLead")) + " <code>" + esc(current.source_path || "") + "</code></p>"
        : '<p class="source-note">' + esc(lt("sourceNote")) + " <code>" + esc(current.source_path || "") +
          "</code> · sha256 " + esc(((current.source_sha256 || {})["example.json"] || "").slice(0, 16)) + "…</p>";
      content.innerHTML = '<p><a class="back-link" href="' + BASE + rootPath + '">' +
        esc(lt(users ? "backUserExamples" : "back")) + "</a></p>" +
        '<article class="example-detail"><p class="eyebrow">' +
        (users ? esc(lt("userAuthor")) + ": " + esc(current.author || "—") : esc(lt("difficulty")) + ": " + esc(current.difficulty || "—") +
        " · v" + esc(current.contentVersion || "")) + "</p><h1>" + esc(t(current.title)) + "</h1>" +
        '<p class="lead">' + esc(t(current.summary)) + "</p>" +
        exampleShot +
        verification +
        '<h2>' + esc(lt("blocksTitle")) + '</h2><div class="chips">' + blockHtml + "</div>" +
        (lines ? '<h2>' + esc(lt("learn")) + "</h2><ul class=\"learn-list\">" + lines + "</ul>" : "") +
        origin + "</article>";
      return;
    }

    if (!items.length) {
      content.innerHTML = "<h1>" + esc(t(data.meta.title)) + "</h1>" +
        '<p class="lead">' + esc(t(data.meta.desc)) + "</p>" +
        '<p class="empty">' + esc(lt("examplesEmpty")) + "</p>";
      return;
    }

    // Поиск примеров живёт прямо над левым списком; карточки остаются широкой сеткой справа.
    restoreSearchToHeader();
    sideBox.innerHTML = "";
    sideBox.hidden = false;
    setSearch(lt("examplesSearch"));
    mountSearchInSide();
    if (!searchBox.value) searchBox.value = readUrlSearch();
    query = String(searchBox.value || "").trim().toLowerCase().replace(/ё/g, "е");
    var tokens = query.split(/\s+/).filter(Boolean);
    var haystacks = items.map(exampleSearchHay);

    function draw() {
      var shown = [];
      items.forEach(function (ex, index) {
        if (!tokens.length || tokens.every(function (token) { return haystacks[index].indexOf(token) >= 0; })) shown.push(ex);
      });
      var cards = shown.map(function (ex) {
        var count = (ex.blocks || []).length;
        var thumb = ex.screenshot && ex.screenshot.exists && ex.screenshot.url
          ? '<div class="example-thumb"><img loading="lazy" src="' + BASE + "/" + esc(ex.screenshot.url) + '" alt="' + esc(t(ex.title)) + '"></div>'
          : "";
        var eyebrow = users
          ? esc(lt("userAuthor")) + ": " + esc(ex.author || "—")
          : esc(lt("difficulty")) + ": " + esc(ex.difficulty || "—");
        return '<a class="example-card" href="' + BASE + rootPath + "/" + encodeURIComponent(ex.slug) + '">' +
          thumb + '<p class="eyebrow">' + eyebrow + "</p><h3>" +
          esc(t(ex.title)) + "</h3><p>" + esc(t(ex.summary)) + "</p>" +
          '<p class="badges"><span class="tag">' + (users ? esc(lt("userUniqueBlocks")) + ": " + count : count + " " + esc(lt("blocksTitle"))) + "</span>" +
          "</p></a>";
      }).join("");
      var sideList = document.getElementById("sideList");
      if (sideList) {
        sideList.innerHTML = '<div class="example-search-help"><p class="example-found">' + esc(lt("found")) +
          ': <b>' + shown.length + "</b> · " + items.length + "</p><p>" + esc(lt("examplesSearchHelp")) + "</p>" +
          (query ? '<button type="button" id="examplesReset">' + esc(lt("examplesReset")) + "</button>" : "") + "</div>";
        var reset = document.getElementById("examplesReset");
        if (reset) reset.addEventListener("click", function () {
          searchBox.value = "";
          query = "";
          tokens = [];
          writeUrlSearch("");
          searchBox.focus();
          draw();
        });
      }
      content.innerHTML = "<h1>" + esc(t(data.meta.title)) + "</h1>" +
        '<p class="lead">' + esc(t(data.meta.desc)) + "</p>" +
        '<p class="empty">' + (query ? esc(lt("found")) + ": " + shown.length + " · " + items.length :
          items.length + " · " + esc(lt(users ? "userExamplesShortNote" : "sourceNote"))) + "</p>" +
        (shown.length ? '<div class="examples-grid">' + cards + "</div>" :
          '<p class="empty examples-empty-state">' + esc(lt("helpSearchEmpty")) + "</p>");
    }

    draw();
    searchBox.oninput = function (event) {
      searchBox.value = String(event.target.value || "");
      query = searchBox.value.trim().toLowerCase().replace(/ё/g, "е");
      tokens = query.split(/\s+/).filter(Boolean);
      writeUrlSearch(searchBox.value);
      draw();
    };
  }

  /* ── Запуск ─────────────────────────────────────────────────────── */

  function render() {
    renderNav();
    renderLangs();
    if (themeBox) {
      themeBox.title = lt("themeChoice");
      themeBox.setAttribute("aria-label", lt("themeChoice"));
    }
    if (searchGo) {
      searchGo.title = lt("searchAction") + " · Ctrl+F";
      searchGo.setAttribute("aria-label", lt("searchAction"));
    }
    renderFooter();
    renderFreshness();
    document.documentElement.lang = lang;
    var licenseEl = document.getElementById("atlasLicense");
    if (licenseEl) licenseEl.textContent = "SiaPLC-AiStudio · SiaGlobe © 2026 · " + lt("licenseLabel");

    var brandTitle = document.querySelector(".brand-title");
    var brandSub = document.querySelector(".brand-sub");
    if (brandTitle) brandTitle.textContent = lang === "en" ? "SiaPLC Atlas" : lang === "zh" ? "SiaPLC 图集" : "Атлас SiaPLC";
    if (brandSub) brandSub.textContent = lang === "en"
      ? "live FBD/HMI index · local network · snapshot rebuild"
      : lang === "zh" ? "实时 FBD/HMI 索引 · 局域网 · 快照重建"
      : "индекс из живых FBD/HMI · локальная сеть · пересборка снимка";

    var title = (page.meta && page.meta.title) ? t(page.meta.title) : "";
    var atlasTitle = lang === "en" ? "SiaPLC Atlas" : lang === "zh" ? "SiaPLC 图集" : "Атлас SiaPLC";
    document.title = title ? title + " — " + atlasTitle : atlasTitle;

    var kind = page.kind || pageId;
    if (kind === "home") renderHome(page);
    else if (kind === "blocks") renderBlocks(page);
    else if (kind === "visual") renderVisuals(page);
    else if (kind === "help") renderHelp(page);
    else if (kind === "widgets") renderWidgets(page);
    else if (kind === "standards") renderStandards(page);
    else if (kind === "libraries") renderLibraries(page);
    else if (kind === "examples") renderExamples(page);
    else if (kind === "user-examples") renderExamples(page);
    else content.innerHTML = "<h1>Атлас</h1><p class=\"lead\">Раздел не найден.</p>";
  }

  if (searchGo) {
    searchGo.addEventListener("click", function () {
      searchBox.focus();
      searchBox.select();
    });
  }

  document.addEventListener("keydown", function (event) {
    if (!(event.ctrlKey || event.metaKey) || event.altKey || searchBox.hidden) return;
    if (event.code !== "KeyF" && String(event.key || "").toLowerCase() !== "f") return;
    event.preventDefault();
    searchBox.focus();
    searchBox.select();
  });

  searchBox.addEventListener("input", function (event) {
    searchBox.value = String(event.target.value || "");
    query = searchBox.value.trim().toLowerCase();
    if (page.kind === "blocks" || page.kind === "visual") {
      if (query && page.kind === "blocks") activeGroup = "";
      writeUrlSearch(searchBox.value);
      render();
    }
  });

  searchBox.addEventListener("keydown", function (event) {
    if (event.key !== "Escape" || searchBox.hidden || !searchBox.value) return;
    event.preventDefault();
    searchBox.value = "";
    searchBox.dispatchEvent(new Event("input", { bubbles: true }));
  });

  window.addEventListener("popstate", function () {
    activeChapter = chapterFromPath();
    var q = readUrlSearch();
    searchBox.value = q;
    query = q.trim().toLowerCase();
    if (page.kind === "help") renderHelp(page);
    else if (page.kind === "blocks") renderBlocks(page);
    else if (page.kind === "widgets") renderWidgets(page);
    else if (page.kind === "examples") renderExamples(page);
    else if (page.kind === "user-examples") renderExamples(page);
  });

  var saved = "", savedReadError = "";
  try { saved = localStorage.getItem(LANG_STORE_KEY) || ""; } catch (e) { savedReadError = String(e && e.name || e); }
  var nativeLang = window.__ATLAS_LANG || "";
  var queryLang = "";
  try { queryLang = String(new URLSearchParams(location.search).get("lang") || "").toLowerCase(); } catch (e) {}
  var cookieAtlas = langCookie("atlas_lang").toLowerCase();
  var cookieSite = langCookie("sia_lang").toLowerCase();
  var knownLang = function (code) {
    return !!code && LANGUAGES.some(function (language) { return language.code === code; });
  };
  var chosenFrom = "native";
  // Сначала явный ?lang. На сайте затем сохранённый выбор в браузере (как
  // тема), потом наши cookie, потом __ATLAS_LANG. Прокси всегда вкладывает
  // серверный ru, поэтому он не должен перебивать выбор пользователя.
  if (BASE && knownLang(queryLang)) {
    lang = queryLang; chosenFrom = "url ?lang";
  } else if (BASE && knownLang(saved)) {
    lang = saved; chosenFrom = "localStorage atlas-lang";
  } else if (!BASE && knownLang(nativeLang)) {
    lang = nativeLang; chosenFrom = "native";
  } else if (knownLang(saved)) {
    lang = saved; chosenFrom = "localStorage atlas-lang";
  } else if (BASE && knownLang(cookieAtlas)) {
    lang = cookieAtlas; chosenFrom = "cookie atlas_lang";
  } else if (BASE && knownLang(cookieSite)) {
    lang = cookieSite; chosenFrom = "cookie sia_lang";
  } else if (knownLang(nativeLang)) {
    lang = nativeLang; chosenFrom = "native fallback";
  }
  if (BASE && knownLang(lang)) rememberLanguage(lang, "load: " + chosenFrom);

  render();
  // Видимый журнал для телефона: открой «Диагностика языка» внизу страницы.
  // Секретов здесь нет — только язык, URL, User-Agent и доступность хранилищ.
  var probe = "not-run";
  try {
    localStorage.setItem("atlas-lang-probe", "1");
    probe = localStorage.getItem("atlas-lang-probe") === "1" ? "OK" : "mismatch";
    localStorage.removeItem("atlas-lang-probe");
  } catch (e) { probe = "ERR " + String(e && e.name || e); }
  var history = [];
  try { history = JSON.parse(localStorage.getItem(LANG_LOG_KEY) || "[]"); } catch (e) { history = ["history ERR " + String(e && e.name || e)]; }
  var det = document.getElementById("langDiagnostics");
  var logEl = document.getElementById("langLog");
  if (det && logEl) {
    var labels = { ru: "Диагностика языка", en: "Language diagnostics", zh: "语言诊断" };
    var sum = det.querySelector("summary");
    if (sum) sum.textContent = labels[lang] || labels.ru;
    logEl.textContent = [
      "time: " + new Date().toISOString(),
      "href: " + location.href,
      "userAgent: " + navigator.userAgent,
      "cookieEnabled: " + navigator.cookieEnabled + " | secure: " + (location.protocol === "https:"),
      "BASE: " + JSON.stringify(BASE) + " | server __ATLAS_LANG: " + JSON.stringify(nativeLang),
      "query ?lang: " + JSON.stringify(queryLang),
      "localStorage atlas-lang: " + JSON.stringify(saved) + " | readError: " + JSON.stringify(savedReadError),
      "cookie atlas_lang: " + JSON.stringify(cookieAtlas) + " | cookie sia_lang: " + JSON.stringify(cookieSite),
      "localStorage probe: " + probe,
      "chosen: " + JSON.stringify(lang) + " from " + chosenFrom + " | active button: " + ((document.querySelector("#langs button.on") || {}).textContent || ""),
      "history (newest last): " + JSON.stringify(history)
    ].join("\n");
    det.hidden = false;
  }
})();
