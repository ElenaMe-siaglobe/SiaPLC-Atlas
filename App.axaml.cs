/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.IO;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using Avalonia.Platform;
using Avalonia.Threading;
using Microsoft.Extensions.DependencyInjection;
using SiaPLC.FbdMini.Services;
using SiaPLCAtlas.Services;
using SiaPLCAtlas.ViewModels;
using SiaPLCAtlas.Views;

namespace SiaPLCAtlas;

/// <summary>Стандартная оболочка Atlas: ChromeWindow, 4 темы ThemeManager, Loc RU/EN/ZH, UiSettingsStore.</summary>
public partial class App : Application
{
    internal static bool IsShuttingDown;
    private TrayIcon? _tray;
    private MainWindow? _window;
    private MainViewModel? _vm;

    private MainWindow CreateWindow(MainViewModel vm)
    {
        var window = new MainWindow(vm);
        window.Closing += (_, e) =>
        {
            if (IsShuttingDown) return;
            e.Cancel = true;
            window.Hide();
            window.ShowInTaskbar = false;
            FileLogger.Write("окно: спрятано в трей по крестику");
        };
        window.Closed += (_, _) =>
        {
            if (!ReferenceEquals(_window, window)) return;
            _window = null;
            FileLogger.Write("окно: закрыто");
        };
        return window;
    }

    public override void Initialize()
    {
        AvaloniaXamlLoader.Load(this);
    }

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            desktop.ShutdownMode = ShutdownMode.OnExplicitShutdown;

            UiSettingsStore.Load(AppContext.BaseDirectory);
            Loc.Init(AppContext.BaseDirectory);
            ThemeManager.Initialize(Path.Combine(AppContext.BaseDirectory, "web", "themes"));
            ThemeManager.Apply(AppConfig.ReadTheme(AppContext.BaseDirectory));

            var vm = Program.Services.GetRequiredService<MainViewModel>();
            _vm = vm;
            _window = CreateWindow(vm);
            _window.Icon = BuildIcon();

            _tray = BuildTray();
            Loc.Changed += OnLocChanged;

            var started = WebServer.Start(
                vm,
                ShowWindow,
                () => _window?.OpenSettings(AppInfo.Name),
                Program.Services.GetRequiredService<ILogger>());
            WebServer.ShowcaseShot = query => _window?.ShowcaseShot(query)
                ?? "{\"ok\":false,\"error\":\"окно ещё не создано\"}";
            vm.ServerStatus = started;
            _window.RefreshNetworkStatus();

            if (UiSettingsStore.Current.StartInTray)
            {
                _window.ShowInTaskbar = false;
                FileLogger.Write("окно: живёт в трее, откроется по ярлыку или значку");
            }
            else
            {
                ShowWindow();
            }

            desktop.Exit += (_, _) =>
            {
                WebServer.Stop();
                Loc.Changed -= OnLocChanged;
                _tray?.Dispose();
                _tray = null;
                FileLogger.Write("выход");
            };
        }
        base.OnFrameworkInitializationCompleted();
    }

    private void OnLocChanged()
    {
        Dispatcher.UIThread.Post(() =>
        {
            // Открытое немодальное окно настроек — общий FBD SettingsWindow: переводим все его подписи.
            UiLocalizer.ReapplyAll();
            var old = _tray;
            if (old is null) return;
            old.Dispose();
            _tray = BuildTray();
        });
    }

    private TrayIcon? BuildTray()
    {
        var icon = _window?.Icon ?? BuildIcon();
        var menu = new NativeMenu();
        var open = new NativeMenuItem(Loc.Language == "en" ? "Open " + AppInfo.Name : Loc.Language == "zh" ? "打开 " + AppInfo.Name : "Открыть " + AppInfo.Name);
        open.Click += (_, _) => ShowWindow();
        menu.Items.Add(open);
        menu.Items.Add(new NativeMenuItemSeparator());
        var exit = new NativeMenuItem(Loc.Language == "en" ? "Exit" : Loc.Language == "zh" ? "退出" : "Выход");
        exit.Click += (_, _) =>
        {
            IsShuttingDown = true;
            desktopShutdown();
        };
        menu.Items.Add(exit);
        var tray = new TrayIcon
        {
            Icon = icon,
            ToolTipText = AppInfo.Name + " — " + (Loc.Language == "en" ? "block atlas and reference" : Loc.Language == "zh" ? "模块图集与参考手册" : "атлас блоков и справка"),
            IsVisible = true,
            Menu = menu
        };
        tray.Clicked += (_, _) => ShowWindow();
        var icons = new TrayIcons();
        TrayIcon.SetIcons(this, icons);
        icons.Add(tray);
        return tray;
    }

    private static void desktopShutdown()
    {
        if (Application.Current?.ApplicationLifetime is IClassicDesktopStyleApplicationLifetime lifetime)
            lifetime.Shutdown();
    }

    internal void ShowWindow()
    {
        if (_window is null && _vm is not null)
        {
            _window = CreateWindow(_vm);
            _window.Icon = BuildIcon();
        }
        var window = _window;
        if (window is null) return;
        try
        {
            window.ShowInTaskbar = true;
            if (!window.IsVisible) window.Show();
            if (window.WindowState == WindowState.Minimized) window.WindowState = WindowState.Normal;
            window.WindowState = UiSettingsStore.Current.OpenMaximized ? WindowState.Maximized : WindowState.Normal;
            window.Activate();
            window.Focus();
            FileLogger.Write("окно: показано (" + window.WindowState + ")");
        }
        catch (Exception e)
        {
            FileLogger.Write("окно: " + e.Message);
        }
    }

    private static WindowIcon? BuildIcon()
    {
        try
        {
            using var stream = AssetLoader.Open(new Uri("avares://SiaPLC-Atlas/Assets/atlas.ico"));
            return new WindowIcon(stream);
        }
        catch
        {
            return null;
        }
    }
}
