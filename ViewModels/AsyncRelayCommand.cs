/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.Windows.Input;
using SiaPLCAtlas.Services;

namespace SiaPLCAtlas.ViewModels;

/// Асинхронная команда: ошибка не всплывает в окно, а уходит в журнал.
public sealed class AsyncRelayCommand : ICommand
{
    private readonly Func<System.Threading.Tasks.Task> _run;
    private readonly Func<bool>? _can;
    private bool _busy;

    public AsyncRelayCommand(Func<System.Threading.Tasks.Task> run, Func<bool>? can = null)
    {
        _run = run;
        _can = can;
    }

    public bool CanExecute(object? parameter) => !_busy && (_can?.Invoke() ?? true);

    public async void Execute(object? parameter)
    {
        if (!CanExecute(parameter)) return;

        _busy = true;
        RaiseCanExecuteChanged();

        try
        {
            await _run();
        }
        catch (Exception e)
        {
            FileLogger.Write("команда: " + e.Message);
        }
        finally
        {
            _busy = false;
            RaiseCanExecuteChanged();
        }
    }

    public event EventHandler? CanExecuteChanged;

    public void RaiseCanExecuteChanged() => CanExecuteChanged?.Invoke(this, EventArgs.Empty);
}
