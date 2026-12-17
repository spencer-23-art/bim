using Autodesk.Revit.UI;

namespace BimAiStudio.RevitEngine.Addin.Core;

public sealed class RevitRequestDispatcher : IExternalEventHandler
{
    private readonly SemaphoreSlim _gate = new(1, 1);
    private Func<UIApplication, object?>? _pendingAction;
    private object? _result;
    private Exception? _exception;
    private ManualResetEventSlim? _done;
    private readonly ExternalEvent _externalEvent;

    public RevitRequestDispatcher()
    {
        _externalEvent = ExternalEvent.Create(this);
    }

    public TResult Dispatch<TResult>(Func<UIApplication, TResult> action, int timeoutMs = 120_000)
    {
        if (!_gate.Wait(timeoutMs))
        {
            throw new TimeoutException($"Revit API dispatch queue busy after {timeoutMs} ms.");
        }

        try
        {
            var waiter = new ManualResetEventSlim(false);
            _result = null;
            _exception = null;
            _done = waiter;
            _pendingAction = app => action(app);

            ExternalEventRequest req = ExternalEventRequest.Pending;
            for (int attempt = 0; attempt < 30; attempt++)
            {
                req = _externalEvent.Raise();
                if (req == ExternalEventRequest.Accepted)
                {
                    break;
                }
                if (req != ExternalEventRequest.Pending)
                {
                    break;
                }
                Thread.Sleep(150);
            }

            if (req != ExternalEventRequest.Accepted)
            {
                _pendingAction = null;
                throw new InvalidOperationException($"Revit ExternalEvent rejected: {req}");
            }

            if (!waiter.Wait(timeoutMs))
            {
                throw new TimeoutException($"Revit API dispatch timed out after {timeoutMs} ms.");
            }

            if (_exception is not null)
            {
                throw new InvalidOperationException($"Revit API execution error: {_exception.Message}", _exception);
            }

            return (TResult)_result!;
        }
        finally
        {
            _gate.Release();
        }
    }

    public void Execute(UIApplication app)
    {
        try
        {
            if (_pendingAction is not null)
            {
                _result = _pendingAction(app);
            }
        }
        catch (Exception ex)
        {
            _exception = ex;
        }
        finally
        {
            _pendingAction = null;
            _done?.Set();
        }
    }

    public string GetName() => "BimAiStudio.RevitEngine.Dispatcher";
}
