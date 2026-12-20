/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.Threading;
using Avalonia;
using Microsoft.Extensions.DependencyInjection;
using SiaPLCAtlas.Composition;
using SiaPLCAtlas.Services;

namespace SiaPLCAtlas;

/// Вход в программу: службы, одна копия на ПК, общие настройки и старт окна.
internal static class Program
{
    private const string MutexName = @"Local\SiaPLC-Atlas_SingleInstance";

    /// Контейнер приложения: окно и ViewModel берут из него сервисы.
    public static IServiceProvider Services { get; private set; } = null!;

    [STAThread]
    public static void Main(string[] args)
    {
        Services = AppBootstrapper.Build();

        var log = Services.GetRequiredService<ILogger>();

        // Одна копия на ПК: вторая (в том числе с ярлыка) просит показать окно и уходит.
        // Только для отладочного изолированного стенда: не мешать уже запущенной рабочей копии.
        var isolated = false;
#if DEBUG
        isolated = Environment.GetEnvironmentVariable("SIAPLC_ATLAS_TEST_INSTANCE") == "1";
#endif
        using var single = new Mutex(true, isolated ? MutexName + "_test" : MutexName, out var createdNew);
        if (!createdNew)
        {
            ShowRunningInstance();
            return;
        }

        AppDomain.CurrentDomain.UnhandledException += (_, e) =>
        {
            var error = e.ExceptionObject as Exception;
            log.Error("НЕОБРАБОТАННАЯ ОШИБКА: " + (error?.Message ?? e.ExceptionObject.ToString()), error);
        };

        System.Threading.Tasks.TaskScheduler.UnobservedTaskException += (_, e) =>
        {
            log.Error("ФОНОВАЯ ОШИБКА: " + e.Exception.GetBaseException().Message, e.Exception);
            e.SetObserved();
        };

        log.Info($"старт {AppInfo.Name} {AppInfo.Version} ({AppInfo.Build}), папка {AppContext.BaseDirectory}");

        try
        {
            BuildAvaloniaApp().StartWithClassicDesktopLifetime(args);
        }
        catch (Exception e)
        {
            log.Error("СТАРТ: " + e.Message, e);
            throw;
        }
    }

    public static AppBuilder BuildAvaloniaApp() =>
        AppBuilder.Configure<App>()
            .UsePlatformDetect()
            .LogToTrace();

    /// Вторая копия (ярлык на рабочем столе): попросить первую показать окно.
    private static void ShowRunningInstance()
    {
        var port = Config.Port;
        var uri = "http://127.0.0.1:" + port + "/api/window";

        for (var attempt = 1; attempt <= 20; attempt++)
        {
            try
            {
                using var http = new System.Net.Http.HttpClient { Timeout = TimeSpan.FromSeconds(2) };
                using var body = new System.Net.Http.StringContent("{}", System.Text.Encoding.UTF8, "application/json");
                using var answer = http.PostAsync(uri, body).GetAwaiter().GetResult();

                if (answer.IsSuccessStatusCode)
                {
                    FileLogger.Write("ярлык: попросила открыть окно у работающей копии (попытка " + attempt + ")");
                    return;
                }
            }
            catch
            {
                // Первая копия ещё поднимается — ждём и пробуем снова.
            }

            Thread.Sleep(150);
        }

        FileLogger.Write("ярлык: работающая копия не ответила — окно не открыто");
    }
}
