/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
namespace SiaPLC.FbdMini.Services;

/// <summary>Журнал для общих сервисов оболочки FBD/HMI: один файл рядом с EXE Atlas.</summary>
public static class Log
{
    public static void Write(string message)
    {
        try
        {
            File.AppendAllText(Path.Combine(AppContext.BaseDirectory, "SiaPLC-Atlas.log"),
                "[" + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "] " + message + Environment.NewLine);
        }
        catch
        {
            // журнал — не повод падать
        }
    }
}

public static class SessionLog
{
    public static void System(string message) => Console.WriteLine("[system] " + message);
}

/// <summary>
/// Данные Atlas для общих классов оболочки (ChromeWindow/ThemeManager/SettingsWindow).
/// Имя, версия и профиль — Atlas, а не FBD/HMI; общий UI-код остаётся тем же, что в HMI.
/// </summary>
public static class AppConfig
{
    public const string ProgramId = "SiaPLC-Atlas";
    public const string ProgramName = "SiaPLC-Atlas";
    public const string WebHostName = "atlas.local";
    public const string WidgetHostName = "atlaswidgets.local";
    public const string SiteUrl = "https://siaplc.ru";
    public const string AuthorUrl = "https://vk.ru/siaplc";
    public static string Version => typeof(AppConfig).Assembly.GetName().Version?.ToString(3) ?? "0.0.0";

    public static string ReadTheme(string baseDir)
    {
        try
        {
            var path = Path.Combine(baseDir, "config.json");
            if (File.Exists(path)
                && System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(path)) is System.Text.Json.Nodes.JsonObject config
                && config["theme"] is System.Text.Json.Nodes.JsonValue value
                && value.TryGetValue<string>(out var theme)
                && !string.IsNullOrWhiteSpace(theme))
            {
                return theme.Trim();
            }
        }
        catch
        {
            // битый конфиг — тема по умолчанию
        }
        return SiaPLC.FbdMini.Services.ThemeManager.DefaultThemeId;
    }

    public static void SaveTheme(string id)
    {
        try
        {
            var path = Path.Combine(AppContext.BaseDirectory, "config.json");
            var config = File.Exists(path)
                ? System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(path)) as System.Text.Json.Nodes.JsonObject
                  ?? new System.Text.Json.Nodes.JsonObject()
                : new System.Text.Json.Nodes.JsonObject();
            config["theme"] = id;
            File.WriteAllText(path, config.ToJsonString(new System.Text.Json.JsonSerializerOptions { WriteIndented = true }),
                new System.Text.UTF8Encoding(false));
        }
        catch (Exception error)
        {
            Log.Write("тема не сохранена в config.json: " + error.Message);
        }
    }
}
