/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.IO;
using System.Net;
using System.Text;
using System.Text.Json;
using System.Threading;
using Avalonia.Threading;
using SiaPLC.FbdMini.Services;
using SiaPLCAtlas.ViewModels;

namespace SiaPLCAtlas.Services;

/// Один сервер на программу: страницы атласа для планшетов, проектора и окон программ,
/// и свой локальный API для проверок. Слушает http://+:порт/ — планшеты в той же сети
/// видят атлас, а управляющие методы отвечают только на 127.0.0.1 и только с токеном.
///
/// Почему HttpListener, а не сырой TcpListener: Windows держит часть портов в списке
/// исключений (netsh int ipv4 show excludedportrange), и обычный bind получает отказ
/// «запрещено правами доступа». HTTP.sys работает в ядре и этот список обходит.
public static class WebServer
{
    private static HttpListener? _listener;
    private static Thread? _thread;
    private static ILogger? _log;
    private static MainViewModel? _vm;
    private static Action? _show;
    /// <summary>Витринный кадр главного окна из самой Atlas: query → JSON ответа.</summary>
    public static Func<string, string>? ShowcaseShot { get; set; }
    private static Action? _showSettings;
    private static string _token = "";
    private static string _state = "остановлен";
    private static Timer? _upgrade;

    /// Файл токена: %LOCALAPPDATA%\SiaGlobe\SiaPLC-Atlas\api.token.
    public static string TokenPath { get; private set; } = "";

    public static string State => _state;

    /// Поднять сервер: сначала все адреса (планшеты), иначе только этот ПК.
    public static string Start(MainViewModel vm, Action show, Action showSettings, ILogger log)
    {
        _vm = vm;
        _show = show;
        _showSettings = showSettings;
        _log = log;

        var port = Config.Port;
        _token = NewToken();
        TokenPath = ChooseTokenPath();
        WriteToken();

        // Порт на все адреса: планшеты в той же сети должны видеть атлас.
        // Повторяем попытку несколько секунд: при перезапуске после публикации прежняя
        // копия ещё держит порт, и Windows на это время закрывает его для нас.
        for (var attempt = 1; attempt <= 10 && _listener is null; attempt++)
        {
            try
            {
                var listener = new HttpListener();
                listener.Prefixes.Add("http://+:" + port + "/");
                listener.Start();
                _listener = listener;
                _state = "+:" + port;
                break;
            }
            catch (Exception e)
            {
                if (attempt == 10)
                {
                    _log.Error("сервер: http://+:" + port + "/ — " + e.Message, e);
                    break;
                }

                Thread.Sleep(400);
            }
        }

        // Запасной путь: только этот ПК. Пишем в журнал, что планшеты пока не увидят атлас.
        if (_listener is null)
        {
            try
            {
                var listener = new HttpListener();
                listener.Prefixes.Add("http://127.0.0.1:" + port + "/");
                listener.Start();
                _listener = listener;
                _state = "127.0.0.1:" + port;
                _log.Info("сервер: только этот ПК — порт " + port + " занят для локальной сети");
                StartUpgradeToLan(port);
            }
            catch (Exception e)
            {
                _log.Error("сервер: 127.0.0.1:" + port + " — " + e.Message, e);
            }
        }

        if (_listener is null)
        {
            _state = "не поднялся (порт " + port + " занят или закрыт)";
            return _state;
        }

        _thread = new Thread(Loop) { IsBackground = true, Name = "atlas-web" };
        _thread.Start();

        _log.Info("сервер: " + _state + ", api token: " + TokenPath);
        return _state;
    }

    public static void Stop()
    {
        _upgrade?.Dispose();
        _upgrade = null;

        try
        {
            _listener?.Stop();
        }
        catch
        {
            // остановка не должна ронять выход
        }

        _listener = null;
        _state = "остановлен";
    }

    /// Пока сервер живёт только на этом ПК, пробуем снова взять все адреса:
    /// при перезапуске после публикации прежняя копия держит порт несколько секунд.
    /// Как только удалось — переключаемся на планшеты без перезапуска программы.
    private static void StartUpgradeToLan(int port)
    {
        var left = 60;

        _upgrade = new Timer(_ =>
        {
            if (_listener is null || left-- <= 0)
            {
                _upgrade?.Dispose();
                return;
            }

            try
            {
                var listener = new HttpListener();
                listener.Prefixes.Add("http://+:" + port + "/");
                listener.Start();

                var old = _listener;
                _listener = listener;
                _state = "+:" + port;

                try
                {
                    old?.Stop();
                }
                catch
                {
                    // старый слушатель уже не нужен
                }

                _upgrade?.Dispose();
                _upgrade = null;
                _log?.Info("сервер: переключился на все адреса +:" + port + " — планшеты видят атлас");

                var vm = _vm;
                if (vm is not null)
                    Dispatcher.UIThread.Post(() => vm.ServerStatus = _state);
            }
            catch
            {
                // порт ещё занят прежней копией — пробуем в следующий раз
            }
        }, null, 1000, 2000);
    }

    private static void Loop()
    {
        while (_listener is { IsListening: true })
        {
            HttpListenerContext ctx;
            try
            {
                ctx = _listener.GetContext();
            }
            catch
            {
                return;
            }

            try
            {
                Handle(ctx);
            }
            catch (Exception e)
            {
                _log?.Error("сервер: " + e.Message, e);
            }
        }
    }

    private static void Handle(HttpListenerContext ctx)
    {
        var path = (ctx.Request.Url?.AbsolutePath ?? "/").TrimEnd('/');
        if (path.Length == 0) path = "/";

        var host = ctx.Request.Url?.Host ?? "";
        var local = IsLocalHost(host);

        if (path == "/health")
        {
            Json(ctx, 200, new { ok = true, name = AppInfo.Name, version = AppInfo.Version, port = Config.Port, state = _state });
            return;
        }

        // Опись разделов атласа — только для управления внутри программы (с этого ПК).
        // Страницы для планшетов несут свои данные с собой: сети отдаём только страницы и снимки.
        if (path == "/api/atlas.json")
        {
            if (!local)
            {
                Json(ctx, 403, new { ok = false, error = "данные атласа только для управления внутри программы" });
                return;
            }

            var file = Path.Combine(Config.AtlasDir, "data", "sections.json");
            if (!File.Exists(file))
            {
                Json(ctx, 404, new { ok = false, error = "атлас не собран" });
                return;
            }

            Text(ctx, 200, "application/json; charset=utf-8", File.ReadAllText(file));
            return;
        }

        // Диагностика покрытия и манифест поколения — только для проверки с этого ПК.
        if (path == "/api/diagnostics" || path == "/api/freshness")
        {
            if (!local)
            {
                Json(ctx, 403, new { ok = false, error = "диагностика атласа только с этого ПК" });
                return;
            }
            var name = path == "/api/diagnostics" ? "diagnostics.json" : null;
            if (name is not null)
            {
                var diagnostic = Path.Combine(Config.AtlasDir, "data", name);
                if (!File.Exists(diagnostic))
                {
                    Json(ctx, 404, new { ok = false, error = "диагностика ещё не собрана" });
                    return;
                }
                Text(ctx, 200, "application/json; charset=utf-8", File.ReadAllText(diagnostic));
                return;
            }
            var versionFile = Path.Combine(Config.AtlasDir, "version.json");
            if (!File.Exists(versionFile))
            {
                Json(ctx, 404, new { ok = false, error = "манифест атласа ещё не собран" });
                return;
            }
            Text(ctx, 200, "application/json; charset=utf-8", File.ReadAllText(versionFile));
            return;
        }

        if (path.StartsWith("/api/", StringComparison.Ordinal))
        {
            HandleApi(ctx, path, local);
            return;
        }

        // Раздел атласа по пути: главная, стандарты, библиотеки, блоки, виджеты, руководство.
        var page = PageFor(ctx, path);
        if (page is not null)
        {
            Text(ctx, 200, "text/html; charset=utf-8", page);
            return;
        }

        if (path.StartsWith("/web/", StringComparison.Ordinal))
        {
            ServeWeb(ctx, path.Substring("/web/".Length));
            return;
        }

        // Текстовый экспорт примеров для анализа: только метаданные и тексты, без изображений и URL медиа.
        if (path == "/exports/examples-text.json")
        {
            var exportFile = Path.Combine(Config.AtlasDir, "exports", "examples-text.json");
            if (!File.Exists(exportFile))
            {
                Json(ctx, 404, new { ok = false, error = "текстовый экспорт примеров ещё не собран" });
                return;
            }
            Text(ctx, 200, "application/json; charset=utf-8", File.ReadAllText(exportFile));
            return;
        }

        // Своя витрина: только чтение файлов из канонического showcase рядом с программой.
        if (path.StartsWith("/showcase/", StringComparison.Ordinal))
        {
            ServeShowcase(ctx, path.Substring("/showcase/".Length));
            return;
        }

        if (path.StartsWith("/assets/", StringComparison.Ordinal))
        {
            ServeFile(ctx, path.Substring("/assets/".Length));
            return;
        }

        // Снимки блока: в данных атласа путь «images/<группа>/<id>.png» — отдаём как есть.
        if (path.StartsWith("/images/", StringComparison.Ordinal))
        {
            ServeFile(ctx, path.Substring("/images/".Length));
            return;
        }

        // Значок вкладки не нужен: пустой ответ вместо 404 в консоли браузера.
        if (path is "/favicon.ico" or "/favicon.svg")
        {
            ctx.Response.StatusCode = 204;
            ctx.Response.OutputStream.Close();
            return;
        }

        Text(ctx, 404, "text/html; charset=utf-8", NotFoundPage());
    }

    /// Локальный API: чтение состояния и показ окна. Только с этого ПК;
    /// управляющие методы — ещё и с токеном.
    private static void HandleApi(HttpListenerContext ctx, string path, bool local)
    {
        if (!local)
        {
            Json(ctx, 403, new { ok = false, error = "forbidden host" });
            return;
        }

        if (path is "/api/state" or "/api/version")
        {
            Json(ctx, 200, path == "/api/version"
                ? (object)new { ok = true, name = AppInfo.Name, version = AppInfo.Version, mode = AppInfo.Build }
                : new
                {
                    ok = true,
                    name = AppInfo.Name,
                    version = AppInfo.Version,
                    mode = AppInfo.Build,
                    port = Config.Port,
                    lan = Config.Lan,
                    server = _state,
                    lan_url = _vm?.LanUrl ?? "",
                    local_url = _vm?.LocalUrl ?? "",
                    atlas_dir = Config.AtlasDir,
                    atlas = _vm?.AtlasState ?? "",
                    token_path = TokenPath,
                    ui_font = UiSettingsStore.Current.FontSize,
                    ui_zoom = UiSettingsStore.Current.Zoom,
                    theme = ThemeManager.Current.Id,
                    language = Loc.Language
                });
            return;
        }

        if (path == "/api/showcase-shot")
        {
            var handler = ShowcaseShot;
            if (handler is null)
            {
                Json(ctx, 503, new { ok = false, error = "окно ещё не готово" });
                return;
            }
            Text(ctx, 200, "application/json; charset=utf-8", handler(ctx.Request.Url?.Query ?? ""));
            return;
        }

#if DEBUG
        // Изолированный стенд: проверить реальное применение темы/языка тем же кодом, что из настроек.
        if (path == "/api/test-appearance" && ctx.Request.HttpMethod == "POST"
            && Environment.GetEnvironmentVariable("SIAPLC_ATLAS_TEST_INSTANCE") == "1")
        {
            var given = ctx.Request.Headers["X-Sia-Token"] ?? ctx.Request.QueryString["token"] ?? "";
            if (!SameToken(given))
            {
                Json(ctx, 403, new { ok = false, error = "нет локального токена" });
                return;
            }
            var theme = (ctx.Request.QueryString["theme"] ?? "").Trim();
            var lang = (ctx.Request.QueryString["lang"] ?? "").Trim();
            if ((theme.Length > 0 && !ThemeManager.Has(theme)) || (lang.Length > 0 && lang is not ("ru" or "en" or "zh")))
            {
                Json(ctx, 400, new { ok = false, error = "неизвестная тема или язык" });
                return;
            }
            Dispatcher.UIThread.Post(() =>
            {
                if (theme.Length > 0) ThemeManager.Apply(theme, persist: true);
                if (lang.Length > 0) Loc.SetLanguage(AppContext.BaseDirectory, lang);
            });
            Json(ctx, 200, new { ok = true, theme, language = lang });
            return;
        }
#endif

        if (path == "/api/window" && ctx.Request.HttpMethod == "POST")
        {
            Dispatcher.UIThread.Post(() => _show?.Invoke());
            Json(ctx, 200, new { ok = true });
            return;
        }

        // Открыть кит настроек для проверки: управляющий метод, только с токеном.
        if (path == "/api/settings" && ctx.Request.HttpMethod == "POST")
        {
            var given = ctx.Request.Headers["X-Sia-Token"] ?? ctx.Request.QueryString["token"] ?? "";
            if (!SameToken(given))
            {
                Json(ctx, 403, new { ok = false, error = "нет локального токена" });
                return;
            }

            Dispatcher.UIThread.Post(() => _showSettings?.Invoke());
            Json(ctx, 200, new { ok = true });
            return;
        }

        if (ctx.Request.HttpMethod == "POST")
        {
            var given = ctx.Request.Headers["X-Sia-Token"] ?? ctx.Request.QueryString["token"] ?? "";
            if (!SameToken(given))
            {
                Json(ctx, 403, new { ok = false, error = "нет локального токена" });
                return;
            }

            Json(ctx, 200, new { ok = false, error = "нет такого метода" });
            return;
        }

        Json(ctx, 404, new { ok = false, error = "нет такого адреса" });
    }

    private static bool IsLocalHost(string host) =>
        host.Equals("127.0.0.1", StringComparison.OrdinalIgnoreCase)
        || host.Equals("localhost", StringComparison.OrdinalIgnoreCase)
        || host.Equals("::1", StringComparison.OrdinalIgnoreCase);

    /// Файл из atlas\images: только чтение, только внутри папки атласа.
    private static void ServeFile(HttpListenerContext ctx, string relative)
    {
        try
        {
            var root = Path.GetFullPath(Path.Combine(Config.AtlasDir, "images"));
            var file = Path.GetFullPath(Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar)));

            if (!file.StartsWith(root, StringComparison.OrdinalIgnoreCase) || !File.Exists(file))
            {
                Json(ctx, 404, new { ok = false, error = "нет файла" });
                return;
            }

            var type = Path.GetExtension(file).ToLowerInvariant() switch
            {
                ".png" => "image/png",
                ".jpg" or ".jpeg" => "image/jpeg",
                ".svg" => "image/svg+xml",
                ".css" => "text/css; charset=utf-8",
                ".js" => "application/javascript; charset=utf-8",
                _ => "application/octet-stream"
            };

            var bytes = File.ReadAllBytes(file);
            ctx.Response.KeepAlive = false;
            ctx.Response.StatusCode = 200;
            ctx.Response.ContentType = type;
            ctx.Response.ContentLength64 = bytes.Length;
            ctx.Response.Headers["Cache-Control"] = "no-store";
            ctx.Response.OutputStream.Write(bytes, 0, bytes.Length);
            ctx.Response.OutputStream.Close();
        }
        catch (Exception e)
        {
            _log?.Error("сервер: файл " + relative + " — " + e.Message, e);
            Json(ctx, 500, new { ok = false, error = "ошибка чтения файла" });
        }
    }

    private static void Text(HttpListenerContext ctx, int code, string type, string body)
    {
        var bytes = Encoding.UTF8.GetBytes(body);
        ctx.Response.KeepAlive = false;
        ctx.Response.StatusCode = code;
        ctx.Response.ContentType = type;
        ctx.Response.ContentLength64 = bytes.Length;
        ctx.Response.Headers["Cache-Control"] = "no-store";
        ctx.Response.OutputStream.Write(bytes, 0, bytes.Length);
        ctx.Response.OutputStream.Close();
    }

    private static void Json(HttpListenerContext ctx, int code, object payload) =>
        Text(ctx, code, "application/json; charset=utf-8", JsonSerializer.Serialize(payload));

    private static bool SameToken(string given)
        => given.Length > 0 && given.Length == _token.Length
           && System.Security.Cryptography.CryptographicOperations.FixedTimeEquals(
               Encoding.UTF8.GetBytes(given), Encoding.UTF8.GetBytes(_token));

    private static string ChooseTokenPath()
    {
        var candidates = new System.Collections.Generic.List<string>();

#if DEBUG
        // Изолированный стенд не должен перезаписывать токен уже запущенной рабочей копии.
        if (Environment.GetEnvironmentVariable("SIAPLC_ATLAS_TEST_INSTANCE") == "1")
            return Path.Combine(AppContext.BaseDirectory, "api.token");
#endif

        try
        {
            var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (!string.IsNullOrWhiteSpace(local))
                candidates.Add(Path.Combine(local, "SiaGlobe", AppInfo.Name, "api.token"));
        }
        catch
        {
            // профиль недоступен
        }

        candidates.Add(Path.Combine(AppContext.BaseDirectory, "api.token"));

        foreach (var candidate in candidates)
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(candidate)!);
                File.WriteAllText(candidate, "");
                return candidate;
            }
            catch
            {
                // путь недоступен — пробуем следующий
            }
        }

        return candidates[candidates.Count - 1];
    }

    private static string NewToken()
    {
        var bytes = new byte[24];
        System.Security.Cryptography.RandomNumberGenerator.Fill(bytes);
        return Convert.ToHexString(bytes).ToLowerInvariant();
    }

    private static void WriteToken()
    {
        try
        {
            File.WriteAllText(TokenPath, _token);
            _log?.Info("api token: " + TokenPath);
        }
        catch (Exception e)
        {
            _log?.Error("api token: " + e.Message, e);
        }
    }

    /// Раздел атласа: шаблон atlas\web\page.html + данные нужного раздела внутри страницы.
    /// Страница несёт данные с собой — сети не нужен API, чтобы показать раздел.
    private static string? PageFor(HttpListenerContext ctx, string path)
    {
        var pageId = path switch
        {
            "/" => "home",
            "/blocks" => "blocks",
            "/standards" => "standards",
            "/libraries" => "libraries",
            "/widgets" => "widgets",
            _ => path == "/help" || path.StartsWith("/help/", StringComparison.Ordinal) ? "help" : ""
        };
        if (pageId.Length == 0 && (path == "/examples" || path.StartsWith("/examples/", StringComparison.Ordinal)))
            pageId = "examples";
        // Отдельная витрина реальных работ пользователей. Она не смешивается с
        // каноническими обучающими примерами и не получает ссылки на User_DEMO.
        if (pageId.Length == 0 && (path == "/user-examples" || path.StartsWith("/user-examples/", StringComparison.Ordinal)))
            pageId = "user-examples";
        // Страница сущности — обычный документ с постоянным URL, без модальных окон.
        if (pageId.Length == 0 && path.StartsWith("/blocks/", StringComparison.Ordinal))
            pageId = "blocks";
        // Визуальные (декоративные) блоки — отдельный обычный раздел, не смешивается с рабочими.
        if (pageId.Length == 0 && (path == "/visual" || path.StartsWith("/visual/", StringComparison.Ordinal)))
            pageId = "visual";

        if (pageId.Length == 0) return null;

        var template = Path.Combine(Config.AtlasDir, "web", "page.html");
        var dataFile = Path.Combine(Config.AtlasDir, "data", pageId + ".json");
        var sectionsFile = Path.Combine(Config.AtlasDir, "data", "sections.json");

        if (!File.Exists(template))
            return "<!DOCTYPE html><html lang=\"ru\"><head><meta charset=\"UTF-8\"><title>SiaPLC-Atlas</title></head>"
                + "<body style=\"font-family:Segoe UI,Arial,sans-serif;padding:32px\"><h1>SiaPLC-Atlas</h1>"
                + "<p>Нет страницы атласа: положите atlas\\web\\page.html.</p></body></html>";

        if (!File.Exists(dataFile))
            return "<!DOCTYPE html><html lang=\"ru\"><head><meta charset=\"UTF-8\"><title>SiaPLC-Atlas</title></head>"
                + "<body style=\"font-family:Segoe UI,Arial,sans-serif;padding:32px\"><h1>SiaPLC-Atlas</h1>"
                + "<p>Нет данных раздела: соберите атлас (tools\\build-atlas.py).</p></body></html>";

        var html = File.ReadAllText(template);
        var data = File.ReadAllText(dataFile);
        var sections = File.Exists(sectionsFile) ? File.ReadAllText(sectionsFile) : "{\"sections\":[]}";

        // JSON живёт внутри <script>: закрывающий тег экранируем, иначе страница оборвётся.
        data = data.Replace("</", "<\\/");
        sections = sections.Replace("</", "<\\/");

        // Базовый размер шрифта — из кита настроек программы: атлас уважает выбор человека.
        var fontSize = (int)UiSettingsStore.Current.FontSize;
        if (fontSize < 12 || fontSize > 48) fontSize = 20;

        // База путей: пусто у себя, "/atlas" когда атлас открыт через сайт.
        var basePath = BaseOf(ctx);
        var themeCss = CurrentThemeCss();
        var themeOptions = string.Join("", ThemeManager.Themes
            .OrderBy(t => t.Order)
            .Select(t => "<option value=\"" + System.Net.WebUtility.HtmlEncode(t.Id) + "\">" +
                         System.Net.WebUtility.HtmlEncode(t.DisplayName) + "</option>"));
        // Раннему выбору темы в <head> нужен тот же список допустимых id, что и у page.js.
        var themeIdsJson = "[" + string.Join(",", ThemeManager.Themes
            .OrderBy(t => t.Order)
            .Select(t => "\"" + t.Id.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"")) + "]";
        var lang = Loc.Language is "en" or "zh" ? Loc.Language : "ru";
        // Мобильные браузеры и промежуточные кэши иногда держат JS дольше
        // no-store. Явная версия по mtime гарантирует загрузку исправления,
        // которое помнит язык и показывает диагностику.
        var webDir = Path.Combine(Config.AtlasDir, "web");
        var pageJsVer = "1";
        var pageCssVer = "1";
        try { pageJsVer = new DateTimeOffset(File.GetLastWriteTimeUtc(Path.Combine(webDir, "page.js"))).ToUnixTimeSeconds().ToString(); } catch {}
        try { pageCssVer = new DateTimeOffset(File.GetLastWriteTimeUtc(Path.Combine(webDir, "page.css"))).ToUnixTimeSeconds().ToString(); } catch {}

        return html
            .Replace("{{FS}}", ((int)fontSize).ToString())
            .Replace("{{BASE}}", basePath)
            .Replace("{{PAGE}}", pageId)
            .Replace("{{LANG}}", lang)
            .Replace("{{THEME_ID}}", ThemeManager.Current.Id)
            .Replace("{{THEME_OPTIONS}}", themeOptions)
            .Replace("{{THEME_IDS_JSON}}", themeIdsJson)
            .Replace("{{THEME_CSS}}", themeCss)
            .Replace("{{PAGE_JS_V}}", pageJsVer)
            .Replace("{{PAGE_CSS_V}}", pageCssVer)
            .Replace("{{SECTIONS}}", sections)
            .Replace("{{DATA}}", data);
    }

    private static string CurrentThemeCss()
    {
        static string Safe(string value) => (value ?? "").Replace("<", "").Replace(">", "").Replace(";", "");
        string V(string key, string fallback) => "--" + key + ":" + Safe(string.IsNullOrWhiteSpace(fallback) ? "" : fallback) + ";";
        // Активная кнопка языка залита акцентом темы. Не все палитры задают для этого
        // контрастный accent_text (VECTRA-9 раньше был cyan на cyan, QUBIT-11 — бледный).
        // Выбираем тёмный или белый текст по фактической яркости акцента (WCAG luminance).
        static string InkOn(string? hex)
        {
            var h = (hex ?? "").Trim().TrimStart('#');
            if (h.Length < 6) return "#FFFFFF";
            try
            {
                double Lin(int channel)
                {
                    double s = channel / 255.0;
                    return s <= 0.04045 ? s / 12.92 : Math.Pow((s + 0.055) / 1.055, 2.4);
                }
                int r = Convert.ToInt32(h.Substring(0, 2), 16);
                int g = Convert.ToInt32(h.Substring(2, 2), 16);
                int b = Convert.ToInt32(h.Substring(4, 2), 16);
                double lum = 0.2126 * Lin(r) + 0.7152 * Lin(g) + 0.0722 * Lin(b);
                double whiteContrast = 1.05 / (lum + 0.05);
                double darkLum = 0.0056; // #07111F
                double darkContrast = (lum + 0.05) / (darkLum + 0.05);
                return darkContrast >= whiteContrast ? "#07111F" : "#FFFFFF";
            }
            catch { return "#FFFFFF"; }
        }
        var css = new StringBuilder();
        void AppendVars(string selector, SiaPLC.FbdMini.Models.ThemeSpec t)
        {
            css.Append(selector).Append('{');
            css.Append(V("blue", t.Accent)).Append(V("ink", t.Text)).Append(V("muted", t.Muted));
            css.Append(V("line", t.Line)).Append(V("line-strong", t.LineStrong));
            css.Append(V("soft", t.PanelAlt)).Append(V("surface", t.Panel));
            css.Append(V("bg", t.Bg)).Append(V("header", t.Header)).Append(V("header-text", t.HeaderText));
            css.Append(V("accent-text", t.AccentText)).Append(V("accent-soft", t.AccentSoft));
            css.Append(V("on-accent", InkOn(t.Accent)));
            css.Append(V("input-bg", t.InputBg)).Append(V("ok", t.Green)).Append(V("warn", t.Warn)).Append(V("alarm", t.Alarm));
            css.Append("}");
        }
        AppendVars(":root", ThemeManager.Current);
        // Все четыре темы доступны переключателю в HTML и на публичном сайте.
        foreach (var theme in ThemeManager.Themes.OrderBy(t => t.Order))
        {
            AppendVars("html[data-atlas-theme=\"" + Safe(theme.Id) + "\"]", theme);
        }
        css.Append("html,body{background:var(--bg)!important;color:var(--ink)!important}");
        css.Append(".head{background:var(--header)!important;border-bottom-color:var(--line)!important}");
        css.Append(".head,.head a,.head button{color:var(--header-text)}");
        css.Append(".card,.widget,.row,.data-section,.example-card,.related-example,.block-detail-side,.std-num-item{background:var(--surface)!important;color:var(--ink)!important;border-color:var(--line)!important}");
        css.Append(".freshness,.home-showcase,.block-figure,.example-detail-shot{background:var(--soft)!important;border-color:var(--line)!important;color:var(--text,var(--ink))}");
        css.Append(".tag{background:var(--surface);color:var(--muted);border-color:var(--line)}");
        css.Append(".tag.snapshot{background:var(--blue);color:var(--accent-text)}");
        css.Append(".langs button.on{background:var(--blue)!important;color:var(--on-accent)!important;border-color:var(--blue)!important}");
        return css.ToString();
    }

    /// Префикс путей из запроса (?base=/atlas): только буквы, цифры, дефис и косые.
    private static string BaseOf(HttpListenerContext ctx)
    {
        var raw = ctx.Request.QueryString["base"] ?? "";
        if (raw.Length == 0 || raw.Length > 40) return "";

        foreach (var symbol in raw)
        {
            var ok = symbol is '/' or '-' or '_' || (symbol >= 'a' && symbol <= 'z') || (symbol >= '0' && symbol <= '9');
            if (!ok) return "";
        }

        return raw.TrimEnd('/');
    }

    /// Файлы страницы каталога: atlas\web\*.
    private static void ServeWeb(HttpListenerContext ctx, string relative)
    {
        try
        {
            var root = Path.GetFullPath(Path.Combine(Config.AtlasDir, "web"));
            var file = Path.GetFullPath(Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar)));

            if (!file.StartsWith(root, StringComparison.OrdinalIgnoreCase) || !File.Exists(file))
            {
                Json(ctx, 404, new { ok = false, error = "нет файла" });
                return;
            }

            var type = Path.GetExtension(file).ToLowerInvariant() switch
            {
                ".css" => "text/css; charset=utf-8",
                ".js" => "application/javascript; charset=utf-8",
                ".html" => "text/html; charset=utf-8",
                ".svg" => "image/svg+xml",
                _ => "application/octet-stream"
            };

            var bytes = File.ReadAllBytes(file);
            ctx.Response.KeepAlive = false;
            ctx.Response.StatusCode = 200;
            ctx.Response.ContentType = type;
            ctx.Response.ContentLength64 = bytes.Length;
            ctx.Response.Headers["Cache-Control"] = "no-store";
            ctx.Response.OutputStream.Write(bytes, 0, bytes.Length);
            ctx.Response.OutputStream.Close();
        }
        catch (Exception e)
        {
            _log?.Error("сервер: /web/" + relative + " — " + e.Message, e);
            Json(ctx, 500, new { ok = false, error = "ошибка чтения файла" });
        }
    }

    private static void ServeShowcase(HttpListenerContext ctx, string relative)
    {
        try
        {
            var root = Path.GetFullPath(Config.ShowcaseDir);
            var file = Path.GetFullPath(Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar)));
            if (!file.StartsWith(root, StringComparison.OrdinalIgnoreCase) || !File.Exists(file))
            {
                Json(ctx, 404, new { ok = false, error = "нет файла витрины" });
                return;
            }
            var type = Path.GetExtension(file).ToLowerInvariant() switch
            {
                ".png" => "image/png", ".webp" => "image/webp", ".jpg" or ".jpeg" => "image/jpeg",
                _ => "application/octet-stream"
            };
            var bytes = File.ReadAllBytes(file);
            ctx.Response.KeepAlive = false;
            ctx.Response.StatusCode = 200;
            ctx.Response.ContentType = type;
            ctx.Response.ContentLength64 = bytes.Length;
            ctx.Response.Headers["Cache-Control"] = "no-store";
            ctx.Response.OutputStream.Write(bytes, 0, bytes.Length);
            ctx.Response.OutputStream.Close();
        }
        catch (Exception e)
        {
            _log?.Error("сервер: showcase/" + relative + " — " + e.Message);
            Json(ctx, 500, new { ok = false, error = "ошибка чтения витрины" });
        }
    }

    private static string NotFoundPage() =>
        """
        <!DOCTYPE html>
        <html lang="ru"><head><meta charset="UTF-8"><title>Нет такой страницы</title></head>
        <body style="font-family:Segoe UI,Arial,sans-serif;padding:32px">
          <h1>Нет такой страницы</h1>
          <p><a href="/">Вернуться к атласу</a></p>
        </body></html>
        """;
}
