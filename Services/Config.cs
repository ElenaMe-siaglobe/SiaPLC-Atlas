/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.IO;
using System.Text.Json;

namespace SiaPLCAtlas.Services;

/// Рабочие настройки программы рядом с EXE: порт, сеть, папки.
/// Имени, версии и режима здесь нет — они берутся из exe.
public static class Config
{
    private static int _port = 48812;
    private static bool _lan = true;
    private static string _atlasDir = "atlas";
    private static string _printDir = "Печать";

    public static int Port => ReadInt("port", _port);
    public static bool Lan => ReadBool("lan", _lan);
    public static string AtlasDir => Path.Combine(AppContext.BaseDirectory, ReadText("atlas_dir", _atlasDir));
    public static string PrintDir => Path.Combine(AppContext.BaseDirectory, ReadText("print_dir", _printDir));
    public static string ShowcaseDir => Path.Combine(AppContext.BaseDirectory, "showcase");

    /// Чтение одного значения из config.json: битый файл не роняет программу.
    private static JsonElement? Read(string name)
    {
        try
        {
            var file = Path.Combine(AppContext.BaseDirectory, "config.json");
            if (!File.Exists(file)) return null;

            using var doc = JsonDocument.Parse(File.ReadAllText(file));
            return doc.RootElement.TryGetProperty(name, out var value) ? value.Clone() : null;
        }
        catch
        {
            return null;
        }
    }

    private static int ReadInt(string name, int fallback)
    {
        var value = Read(name);
        return value is { ValueKind: JsonValueKind.Number } && value.Value.TryGetInt32(out var number)
            && number > 0 && number < 65536
            ? number
            : fallback;
    }

    private static bool ReadBool(string name, bool fallback)
    {
        var value = Read(name);
        return value is { ValueKind: JsonValueKind.True or JsonValueKind.False } ? value.Value.GetBoolean() : fallback;
    }

    private static string ReadText(string name, string fallback)
    {
        var value = Read(name);
        var text = value is { ValueKind: JsonValueKind.String } ? value.Value.GetString() : null;
        return string.IsNullOrWhiteSpace(text) ? fallback : text!;
    }
}
