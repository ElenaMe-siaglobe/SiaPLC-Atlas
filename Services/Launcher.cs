/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System.Diagnostics;

namespace SiaPLCAtlas.Services;

/// Открыть адрес в браузере по умолчанию: ViewModel не знает про Process.
public interface ILauncher
{
    void OpenUrl(string url);
}

public sealed class ShellLauncher : ILauncher
{
    public void OpenUrl(string url)
    {
        try
        {
            Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
            FileLogger.Write("браузер: " + url);
        }
        catch (System.Exception error)
        {
            FileLogger.Write("браузер: " + error.Message);
        }
    }
}
