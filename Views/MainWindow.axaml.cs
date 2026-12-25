/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.Net.NetworkInformation;
using System.Text.Json;
using Avalonia.Threading;
using SiaPLC.FbdMini.Controls;
using SiaPLC.FbdMini.Services;
using SiaPLC.FbdMini.Views;
using SiaPLCAtlas.Services;
using SiaPLCAtlas.ViewModels;

namespace SiaPLCAtlas.Views;

/// <summary>
/// Главное окно Atlas на общей оболочке HMI/FBD: ChromeWindow, темы из themes/*.json,
/// WebView2Panel с DPI-корректными physical bounds, полный кит настроек и 3 языка.
/// </summary>
public partial class MainWindow : ChromeWindow
{
    private readonly string _root = AppContext.BaseDirectory;
    private readonly MainViewModel _vm;
    private readonly DispatcherTimer _networkTimer;
    private string _pageLanguage = "";

    private static string ShotArg(string query, string name)
    {
        foreach (var pair in query.TrimStart('?').Split('&', StringSplitOptions.RemoveEmptyEntries))
        {
            var at = pair.IndexOf('=');
            var key = at < 0 ? pair : pair[..at];
            if (!key.Equals(name, StringComparison.OrdinalIgnoreCase)) continue;
            return at < 0 ? "" : Uri.UnescapeDataString(pair[(at + 1)..].Replace('+', ' '));
        }
        return "";
    }

    /// <summary>
    /// GET /api/showcase-shot?out=...png|webp&amp;format=png|webp&amp;theme=luma-1&amp;privacy=1
    /// Полный кадр Atlas: нативное окно и WebView2 через PrintWindow строго по клиентскому контуру.
    /// Privacy скрывает LAN-адрес в подвале. После кадра тема и подписи возвращаются.
    /// </summary>
    public string ShowcaseShot(string query)
    {
        var output = ShotArg(query, "out");
        if (string.IsNullOrWhiteSpace(output))
            return JsonSerializer.Serialize(new { ok = false, error = "не задан out" });
        output = Path.GetFullPath(output);
        var format = ShotArg(query, "format").TrimStart('.').ToLowerInvariant();
        if (format.Length == 0) format = Path.GetExtension(output).TrimStart('.').ToLowerInvariant();
        if (format is not ("png" or "webp"))
            return JsonSerializer.Serialize(new { ok = false, error = "формат только png или webp" });
        var quality = int.TryParse(ShotArg(query, "quality"), out var q) ? Math.Clamp(q, 1, 100) : 100;
        var privacy = ShotArg(query, "privacy") != "0";
        var shotTheme = ThemeManager.Current.Id;
        string? saved = null;
        var error = "";
        var oldLabel = ""; var oldUrl = ""; var oldStatus = "";
        try
        {
            if (privacy)
            {
                Dispatcher.UIThread.InvokeAsync(() =>
                {
                    oldLabel = LanLabel.Text ?? ""; oldUrl = LanUrlText.Text ?? ""; oldStatus = LanStatusText.Text ?? "";
                    LanLabel.Text = "Сеть";
                    LanUrlText.Text = "адрес скрыт";
                    LanStatusText.Text = "";
                }).GetAwaiter().GetResult();
                Thread.Sleep(180);
            }
            Directory.CreateDirectory(Path.GetDirectoryName(output) ?? ".");
            var hwnd = TryGetPlatformHandle()?.Handle ?? IntPtr.Zero;
            if (format == "png")
            {
                saved = Dispatcher.UIThread.InvokeAsync(() => WindowShot.Capture(hwnd, output)).GetAwaiter().GetResult();
            }
            else
            {
                var temp = Path.Combine(Path.GetTempPath(), "sia-atlas-showcase-" + Guid.NewGuid().ToString("N") + ".png");
                try
                {
                    var png = Dispatcher.UIThread.InvokeAsync(() => WindowShot.Capture(hwnd, temp)).GetAwaiter().GetResult();
                    if (png is not null) saved = ShowcaseExport.TryWebp(png, output, quality, out error) ? output : null;
                    else error = "PrintWindow вернул пустой кадр";
                }
                finally { try { if (File.Exists(temp)) File.Delete(temp); } catch { } }
            }
            if (saved is null && error.Length == 0) error = "PrintWindow вернул пустой кадр";
        }
        catch (Exception ex) { error = ex.Message; }
        finally
        {
            try
            {
                if (privacy)
                    Dispatcher.UIThread.InvokeAsync(() => { LanLabel.Text = oldLabel; LanUrlText.Text = oldUrl; LanStatusText.Text = oldStatus; }).GetAwaiter().GetResult();
            }
            catch (Exception ex) { FileLogger.Write("showcase: восстановление вида — " + ex.Message); }
        }
        var size = saved is null ? (0, 0) : ShowcaseExport.RasterSize(saved);
        return JsonSerializer.Serialize(new
        {
            ok = saved is not null, path = saved ?? "", format, theme = shotTheme, privacy,
            width = size.Item1, height = size.Item2, error
        });
    }

    public MainWindow(MainViewModel vm)
    {
        _vm = vm;
        InitializeComponent();
        // directive_main_form_no_rounding: главная форма — строго прямоугольная,
        // с акцентной рамкой; скругления остаются только у внутренних карточек.
        SquareWindowFrame = true;
        _pageLanguage = Loc.Language;
        ChromeOptions.Title = AppInfo.Name;
        ChromeOptions.PanelHeight = 46;
        WebHost.ZoomFactor = Math.Clamp(UiSettingsStore.Current.Zoom, 0.5, 2.5);
        WebHost.Source = vm.LocalUrl;
        WebHost.Ready += (_, _) => FileLogger.Write("WebView2: страница готова " + WebHost.Address);
        WebHost.Failed += (_, message) =>
        {
            FileLogger.Write("WebView2: " + message);
            StatusCenterText.Text = message;
        };
        WebHost.WebMessage += OnWebMessage;

        Loc.Changed += OnLocChanged;
        ThemeManager.Changed += OnThemeChanged;
        UiSettingsStore.Changed += OnUiChanged;
        NetworkChange.NetworkAddressChanged += OnNetworkChanged;
        NetworkChange.NetworkAvailabilityChanged += OnNetworkChanged;

        _networkTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(7) };
        _networkTimer.Tick += (_, _) => RefreshNetwork();
        _networkTimer.Start();
        Opened += (_, _) => RefreshNetwork();
        Closed += (_, _) =>
        {
            _networkTimer.Stop();
            Loc.Changed -= OnLocChanged;
            ThemeManager.Changed -= OnThemeChanged;
            UiSettingsStore.Changed -= OnUiChanged;
            NetworkChange.NetworkAddressChanged -= OnNetworkChanged;
            NetworkChange.NetworkAvailabilityChanged -= OnNetworkChanged;
        };

        UpdateNativeText();
    }

    public void OpenSettings(string _) => ShowSettings();

    public void RefreshNetworkStatus() => RefreshNetwork();

    private void ShowSettings()
    {
        try
        {
            var context = new SettingsContext
            {
                ProgramId = AppConfig.ProgramId,
                ProgramName = AppConfig.ProgramName,
                Version = AppConfig.Version,
                Mode = AppInfo.Build,
                ProgramDir = _root
            };
            context.GeneralRows.Add((Tr("Режим сборки"), AppInfo.Build));
            context.GeneralRows.Add((Tr("Тема"), ThemeManager.Current.DisplayName));
            context.GeneralRows.Add((Tr("Панель окна"), "ChromeWindow · 46 px"));
            // Язык в общей форме настроек применяется через этот callback.
            SettingsWindow.ShowSettings(this, context, code => Loc.SetLanguage(_root, code));
        }
        catch (Exception error)
        {
            FileLogger.Write("настройки: " + error.Message);
        }
    }

    private static string Tr(string key)
    {
        switch (key)
        {
            case "атлас блоков и справка":
                return Loc.Language == "en" ? "block atlas and reference" : Loc.Language == "zh" ? "模块图集与参考手册" : "атлас блоков и справка";
            case "Настройки": return Loc.Language == "en" ? "Settings" : Loc.Language == "zh" ? "设置" : "Настройки";
            case "Локальная сеть": return Loc.Language == "en" ? "LAN" : Loc.Language == "zh" ? "局域网" : "Локальная сеть";
            case "доступно в LAN": return Loc.Language == "en" ? "available in LAN" : Loc.Language == "zh" ? "局域网可用" : "доступно в LAN";
            case "LAN-адрес не найден — только этот ПК": return Loc.Language == "en" ? "no LAN address — this PC only" : Loc.Language == "zh" ? "未找到局域网地址 — 仅本机" : "LAN-адрес не найден — только этот ПК";
            case "сервер только на этом ПК": return Loc.Language == "en" ? "server on this PC only" : Loc.Language == "zh" ? "服务仅在本机" : "сервер только на этом ПК";
            case "Режим сборки": return Loc.Language == "en" ? "Build mode" : Loc.Language == "zh" ? "构建模式" : "Режим сборки";
            case "Тема": return Loc.Language == "en" ? "Theme" : Loc.Language == "zh" ? "主题" : "Тема";
            case "Панель окна": return Loc.Language == "en" ? "Window chrome" : Loc.Language == "zh" ? "窗口栏" : "Панель окна";
            default: return Loc.T(key);
        }
    }

    private void UpdateNativeText()
    {
        ChromeOptions.Title = AppInfo.Name;
        ChromeOptions.Subtitle = Tr("атлас блоков и справка");
        ChromeOptions.SetButtons(new ChromeButton
        {
            Glyph = "\uE713",
            Tip = Tr("Настройки"),
            Click = ShowSettings
        });
        BuildChrome();
        LanLabel.Text = Tr("Локальная сеть");
        StatusCenterText.Text = Loc.Language == "en"
            ? $"{_vm.AtlasBlocks} blocks · {_vm.AtlasWidgets} widgets · snapshot {_vm.AtlasBuiltAt}"
            : Loc.Language == "zh"
                ? $"{_vm.AtlasBlocks} 个模块 · {_vm.AtlasWidgets} 个组件 · 快照 {_vm.AtlasBuiltAt}"
                : $"{_vm.AtlasBlocks} блоков · {_vm.AtlasWidgets} виджетов · снимок {_vm.AtlasBuiltAt}";
        VersionText.Text = "v" + AppInfo.Version + " · " + AppInfo.Build;
        RefreshNetwork();
    }

    private void RefreshNetwork()
    {
        try
        {
            var info = NetAddress.Resolve();
            var state = WebServer.State;
            bool lanBound = state.StartsWith("+:", StringComparison.Ordinal);
            if (lanBound && info.IsAvailable)
            {
                LanUrlText.Text = info.Url(Config.Port);
                LanStatusText.Text = Tr("доступно в LAN") + " · " + info.InterfaceName;
            }
            else if (!info.IsAvailable)
            {
                LanUrlText.Text = _vm.LocalUrl;
                LanStatusText.Text = Tr("LAN-адрес не найден — только этот ПК");
            }
            else
            {
                LanUrlText.Text = _vm.LocalUrl;
                LanStatusText.Text = Tr("сервер только на этом ПК");
            }
        }
        catch (Exception error)
        {
            FileLogger.Write("сеть: отображение не обновлено — " + error.Message);
        }
    }

    private void OnNetworkChanged(object? sender, EventArgs e)
    {
        Dispatcher.UIThread.Post(RefreshNetwork);
    }

    private void OnThemeChanged()
    {
        Dispatcher.UIThread.Post(() =>
        {
            // Тема пришла из ThemeManager/web/themes: WebView перечитывает страницу с новыми CSS-переменными.
            WebHost.Reload();
        });
    }

    private void OnUiChanged()
    {
        Dispatcher.UIThread.Post(() =>
        {
            UiSettingsStore.ApplyToWindow(this, UiSettingsStore.Current);
            WebHost.ZoomFactor = Math.Clamp(UiSettingsStore.Current.Zoom, 0.5, 2.5);
            UpdateNativeText();
        });
    }

    private void OnLocChanged()
    {
        Dispatcher.UIThread.Post(() =>
        {
            bool pageNeedsReload = !string.Equals(_pageLanguage, Loc.Language, StringComparison.OrdinalIgnoreCase);
            if (pageNeedsReload) _pageLanguage = Loc.Language;
            UpdateNativeText();
            if (pageNeedsReload) WebHost.Reload();
        });
    }

    /// <summary>Переключатель языка на странице также меняет язык нативной оболочки.</summary>
    private void OnWebMessage(object? sender, string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (!doc.RootElement.TryGetProperty("type", out var type)) return;
            if (type.GetString() == "atlas-theme")
            {
                if (doc.RootElement.TryGetProperty("theme", out var themeNode))
                {
                    string? themeId = themeNode.GetString();
                    if (themeId is not null && ThemeManager.Has(themeId) && !string.Equals(ThemeManager.Current.Id, themeId, StringComparison.OrdinalIgnoreCase))
                    {
                        // Общий выбор из web-переключателя: сохранить в config.json и
                        // применить к нативному окну. OnThemeChanged перезагрузит страницу
                        // уже с правильным серверным :root-цветом.
                        Dispatcher.UIThread.Post(() => ThemeManager.Apply(themeId, persist: true));
                    }
                }
                return;
            }
            if (type.GetString() != "atlas-language") return;
            if (!doc.RootElement.TryGetProperty("lang", out var langNode)) return;
            string? code = langNode.GetString();
            if (code is not ("ru" or "en" or "zh") || code == Loc.Language) return;
            _pageLanguage = code;
            Loc.SetLanguage(_root, code);
        }
        catch (Exception error)
        {
            FileLogger.Write("WebView message: " + error.Message);
        }
    }
}
