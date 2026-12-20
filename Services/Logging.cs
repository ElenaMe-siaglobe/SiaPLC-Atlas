/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.IO;

namespace SiaPLCAtlas.Services;

/// Один журнал на программу: SiaPLC-Atlas.log рядом с EXE,
/// папка недоступна — %LOCALAPPDATA%\SiaGlobe\SiaPLC-Atlas\.
public interface ILogger
{
    void Info(string message);
    void Error(string message, Exception? error = null);
}

public sealed class FileLogger : ILogger
{
    public void Info(string message) => Write(message);

    public void Error(string message, Exception? error = null)
        => Write(error is null ? message : message + " — " + error.GetType().Name + ": " + error.Message);

    /// Единая точка записи: сюда же пишут команды и обработчики окна.
    public static void Write(string message)
    {
        foreach (var path in Paths())
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(path)!);
                File.AppendAllText(path, "[" + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "] " + message + Environment.NewLine);
                return;
            }
            catch
            {
                // пробуем следующий путь
            }
        }
    }

    /// Сначала рядом с EXE — там журнал ищут; если писать нельзя, профиль пользователя.
    private static string[] Paths()
    {
        var local = "";
        try
        {
            local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        }
        catch
        {
            // профиль недоступен — остаётся только папка программы
        }

        return string.IsNullOrWhiteSpace(local)
            ? new[] { Path.Combine(AppContext.BaseDirectory, AppInfo.Name + ".log") }
            : new[]
            {
                Path.Combine(AppContext.BaseDirectory, AppInfo.Name + ".log"),
                Path.Combine(local, "SiaGlobe", AppInfo.Name, AppInfo.Name + ".log")
            };
    }
}
