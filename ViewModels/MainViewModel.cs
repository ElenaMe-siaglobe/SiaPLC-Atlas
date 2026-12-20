/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System.Windows.Input;
using SiaPLCAtlas.Services;

namespace SiaPLCAtlas.ViewModels;

/// Состояние окна: адреса для планшетов и проектора, состояние сервера, версия.
public sealed class MainViewModel : ViewModelBase
{
    private readonly ILauncher _launcher;
    private readonly AtlasInfo _atlas;
    private string _serverStatus = "не поднят";
    private string _webError = "";

    public MainViewModel(ILauncher launcher, AtlasInfo atlas)
    {
        _launcher = launcher;
        _atlas = atlas;

        CopyHint = "Адрес набирается на планшете в той же сети";
        OpenLocalCommand = new RelayCommand(() => _launcher.OpenUrl(LocalUrl));
        OpenLanCommand = new RelayCommand(() => _launcher.OpenUrl(LanUrl));
        OpenHealthCommand = new RelayCommand(() => _launcher.OpenUrl(LocalUrl + "health"));
        RefreshAtlasCommand = new RelayCommand(RefreshAtlas);
        ReloadPageCommand = new RelayCommand(() => ReloadRequested?.Invoke());
    }

    /// Просьба перезагрузить страницу каталога: команда есть в ViewModel, окно её выполняет.
    public event System.Action? ReloadRequested;

    public string Name => AppInfo.Name;
    public string Version => AppInfo.Version;
    public string Mode => AppInfo.Build;
    public int Port => Config.Port;

    public string LocalUrl => "http://127.0.0.1:" + Port + "/";
    public string LanUrl => "http://" + NetAddress.LanIp() + ":" + Port + "/";

    public string AtlasDir => Config.AtlasDir;
    public string PrintDir => Config.PrintDir;

    public string AtlasState => _atlas.State;
    public int AtlasBlocks => _atlas.Blocks;
    public int AtlasWidgets => _atlas.Widgets;
    public string AtlasBuiltAt => _atlas.BuiltAt;
    public string AtlasFormat => _atlas.Version;

    public string CopyHint { get; }

    public string ServerStatus
    {
        get => _serverStatus;
        set => Set(ref _serverStatus, value);
    }

    /// Ошибка WebView2: показываем честно, вместо пустого белого прямоугольника.
    public string WebError
    {
        get => _webError;
        set
        {
            if (!Set(ref _webError, value)) return;
            Raise(nameof(HasWebError));
        }
    }

    public bool HasWebError => !string.IsNullOrWhiteSpace(WebError);

    public ICommand OpenLocalCommand { get; }
    public ICommand OpenLanCommand { get; }
    public ICommand OpenHealthCommand { get; }
    public ICommand RefreshAtlasCommand { get; }
    public ICommand ReloadPageCommand { get; }

    /// Перечитать опись атласа: после переноса данных окно показывает новые цифры без перезапуска.
    private void RefreshAtlas()
    {
        _atlas.TryRead();
        Raise(nameof(AtlasState));
    }
}
