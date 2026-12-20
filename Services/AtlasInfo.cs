/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.IO;
using System.Text.Json;

namespace SiaPLCAtlas.Services;

/// Что сейчас лежит в атласе: версия, число групп и блоков.
/// ViewModel не читает файлы сам — данные приходят из этого сервиса.
public interface IAtlasInfo
{
    bool Exists { get; }
    string Version { get; }
    int Groups { get; }
    int Blocks { get; }
    int Widgets { get; }
    string BuiltAt { get; }
    string State { get; }
}

public sealed class AtlasInfo : IAtlasInfo
{
    public bool Exists => System.IO.File.Exists(BlocksPath);
    public string Version { get; private set; } = "";
    public int Groups { get; private set; }
    public int Blocks { get; private set; }
    public int Widgets { get; private set; }
    public string BuiltAt { get; private set; } = "";

    public string State =>
        !Exists ? "атласа нет — соберите: tools\\build-atlas.py"
        : Groups == 0 ? "атлас пустой — данные ещё не перенесены"
        : $"{Blocks} блоков · {Widgets} виджетов · снимок {BuiltAt} · формат {Version}";

    private static string BlocksPath => Path.Combine(Config.AtlasDir, "data", "blocks.json");
    private static string VersionPath => Path.Combine(Config.AtlasDir, "version.json");

    public AtlasInfo()
    {
        TryRead();
    }

    /// Чтение описи атласа: битый файл не роняет программу, а честно показывает «пусто».
    public void TryRead()
    {
        Groups = 0;
        Blocks = 0;
        Widgets = 0;
        BuiltAt = "";
        Version = "";

        try
        {
            if (!File.Exists(BlocksPath)) return;

            using var doc = JsonDocument.Parse(File.ReadAllText(BlocksPath));
            var root = doc.RootElement;

            if (root.TryGetProperty("groups", out var groups) && groups.ValueKind == JsonValueKind.Array)
            {
                foreach (var group in groups.EnumerateArray())
                {
                    Groups++;
                    if (group.TryGetProperty("items", out var items) && items.ValueKind == JsonValueKind.Array)
                        Blocks += items.GetArrayLength();
                }
            }

            if (!File.Exists(VersionPath)) return;

            using var versionDoc = JsonDocument.Parse(File.ReadAllText(VersionPath));
            if (versionDoc.RootElement.TryGetProperty("version", out var version) &&
                version.ValueKind == JsonValueKind.String)
                Version = version.GetString() ?? "";
            if (versionDoc.RootElement.TryGetProperty("built_at", out var built) &&
                built.ValueKind == JsonValueKind.String)
                BuiltAt = built.GetString() ?? "";
            if (versionDoc.RootElement.TryGetProperty("counts", out var counts) &&
                counts.ValueKind == JsonValueKind.Object &&
                counts.TryGetProperty("widgets", out var widgets) && widgets.TryGetInt32(out var widgetCount))
                Widgets = widgetCount;
        }
        catch (Exception error)
        {
            FileLogger.Write("атлас: " + error.Message);
        }
    }
}
