using System.Net;
using System.Text;
using System.Text.Json;
using Autodesk.Revit.UI;
using BimAiStudio.RevitEngine.Addin.Services;
using BimAiStudio.RevitEngine.Core.Models;

namespace BimAiStudio.RevitEngine.Addin.Core;

public sealed class EngineApplication : IExternalApplication
{
    private const string Prefix = "http://127.0.0.1:48890/";
    private RevitRequestDispatcher? _dispatcher;
    private HttpListener? _listener;
    private CancellationTokenSource? _cts;

    public Result OnStartup(UIControlledApplication application)
    {
        _dispatcher = new RevitRequestDispatcher();
        _cts = new CancellationTokenSource();
        try
        {
            _listener = new HttpListener();
            _listener.Prefixes.Add(Prefix);
            _listener.Start();
        }
        catch (HttpListenerException)
        {
            // Another Revit instance already owns the RPC port; keep this instance quiet without crashing startup.
            try { _listener?.Close(); } catch { }
            _listener = null;
            return Result.Succeeded;
        }

        _ = Task.Run(() => ListenLoopAsync(_cts.Token));
        return Result.Succeeded;
    }

    public Result OnShutdown(UIControlledApplication application)
    {
        _cts?.Cancel();
        try
        {
            if (_listener?.IsListening == true) _listener.Stop();
            _listener?.Close();
        }
        catch
        {
        }
        return Result.Succeeded;
    }

    private async Task ListenLoopAsync(CancellationToken ct)
    {
        if (_listener is null) return;
        while (!ct.IsCancellationRequested)
        {
            HttpListenerContext ctx;
            try
            {
                ctx = await _listener.GetContextAsync().ConfigureAwait(false);
            }
            catch
            {
                break;
            }

            _ = Task.Run(() => HandleRequestAsync(ctx), ct);
        }
    }

    private async Task HandleRequestAsync(HttpListenerContext ctx)
    {
        var path = (ctx.Request.Url?.AbsolutePath ?? "/").TrimEnd('/').ToLowerInvariant();
        if (string.IsNullOrEmpty(path)) path = "/";

        try
        {
            using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
            var body = await reader.ReadToEndAsync().ConfigureAwait(false);

            object result = path switch
            {
                "/health" when ctx.Request.HttpMethod == "GET" =>
                    _dispatcher!.Dispatch(app => ModelingCommandService.Health(app)),

                "/apply_batch" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(
                        app => ModelingCommandService.ApplyBatch(app, JsonSerializer.Deserialize<ApplyBatchRequest>(body)!),
                        timeoutMs: 600_000),

                "/delete_elements" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(
                        app => ModelingCommandService.DeleteElements(app, JsonSerializer.Deserialize<DeleteElementsRequest>(body)!),
                        timeoutMs: 600_000),

                "/rollback_run" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(
                        app => ModelingCommandService.RollbackRun(app, JsonSerializer.Deserialize<RollbackRunRequest>(body)!),
                        timeoutMs: 600_000),

                "/inspect_model" when ctx.Request.HttpMethod == "GET" =>
                    _dispatcher!.Dispatch(app => ModelingCommandService.InspectModel(app), timeoutMs: 300_000),

                "/save_document" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(
                        app => ModelingCommandService.SaveDocument(app, JsonSerializer.Deserialize<SaveDocumentRequest>(body)!),
                        timeoutMs: 600_000),

                "/new_document" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(app =>
                        ModelingCommandService.NewDocument(app, JsonSerializer.Deserialize<NewDocumentRequest>(body)!)),

                "/open_document" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(
                        app => ModelingCommandService.OpenDocument(app, JsonSerializer.Deserialize<OpenDocumentRequest>(body)!),
                        timeoutMs: 600_000),

                "/link_coordination_model" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(
                        app => ModelingCommandService.LinkCoordinationModel(app, JsonSerializer.Deserialize<LinkCoordinationModelRequest>(body)!),
                        timeoutMs: 600_000),

                "/inspect_coordination_models" when ctx.Request.HttpMethod == "GET" =>
                    _dispatcher!.Dispatch(app => ModelingCommandService.InspectCoordinationModels(app)),

                "/activate_3d_view" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(app => ModelingCommandService.Activate3DView(app), timeoutMs: 300_000),

                "/create_discipline_views" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(app => ModelingCommandService.CreateDisciplineViews(app), timeoutMs: 600_000),

                "/export_ifc" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(app =>
                        ModelingCommandService.ExportIfc(app, JsonSerializer.Deserialize<ExportIfcRequest>(body)!)),

                "/export_families" when ctx.Request.HttpMethod == "POST" =>
                    _dispatcher!.Dispatch(
                        app => FamilyExportService.ExportFamilies(app, JsonSerializer.Deserialize<ExportFamiliesRequest>(body)!),
                        timeoutMs: 600_000),

                _ => throw new InvalidOperationException($"Unsupported route: {ctx.Request.HttpMethod} {path}"),
            };

            await WriteJsonAsync(ctx.Response, 200, result).ConfigureAwait(false);
        }
        catch (Exception ex)
        {
            await WriteJsonAsync(ctx.Response, 500, new { error = ex.Message }).ConfigureAwait(false);
        }
    }

    private static async Task WriteJsonAsync(HttpListenerResponse resp, int statusCode, object payload)
    {
        var json = JsonSerializer.Serialize(payload);
        var bytes = Encoding.UTF8.GetBytes(json);
        resp.StatusCode = statusCode;
        resp.ContentType = "application/json; charset=utf-8";
        resp.ContentLength64 = bytes.Length;
        await resp.OutputStream.WriteAsync(bytes).ConfigureAwait(false);
        resp.OutputStream.Close();
    }
}
