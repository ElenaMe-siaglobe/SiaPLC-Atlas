/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using Microsoft.Extensions.DependencyInjection;
using SiaPLCAtlas.Services;
using SiaPLCAtlas.ViewModels;

namespace SiaPLCAtlas.Composition;

/// Сборка приложения: здесь и только здесь решается, какая реализация какого сервиса
/// используется. Окно и ViewModel получают зависимости в конструктор.
public static class AppBootstrapper
{
    public static ServiceProvider Build()
    {
        var services = new ServiceCollection();

        services.AddSingleton<ILogger, FileLogger>();
        services.AddSingleton<ILauncher, ShellLauncher>();
        services.AddSingleton<AtlasInfo>();
        services.AddSingleton<IAtlasInfo>(provider => provider.GetRequiredService<AtlasInfo>());
        services.AddSingleton<MainViewModel>();

        return services.BuildServiceProvider();
    }
}
