/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.IO;

namespace SiaPLCAtlas;

/// Паспорт программы: имя, режим и версия берутся из сборки, а не из config.json.
public static class AppInfo
{
    public const string Name = "SiaPLC-Atlas";

    /// Тип сборки решает компилятор, а не конфиг.
    public static string Build =>
#if DEBUG
        "debug";
#else
        "release";
#endif

    /// Версия из exe («0.1.1+Debug» → «0.1.1»).
    public static string Version
    {
        get
        {
            try
            {
                var exe = Path.Combine(AppContext.BaseDirectory, Name + ".exe");
                if (File.Exists(exe))
                {
                    var text = System.Diagnostics.FileVersionInfo.GetVersionInfo(exe).ProductVersion ?? "0.0.0";
                    var plus = text.IndexOf('+');
                    return plus > 0 ? text.Substring(0, plus) : text;
                }
            }
            catch
            {
                // версия не должна ронять программу
            }

            return "0.0.0";
        }
    }
}
