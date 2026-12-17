using Autodesk.Revit.DB;

namespace BimAiStudio.RevitEngine.Addin.Core;

public sealed class FailureSwallower : IFailuresPreprocessor
{
    public List<string> CollectedWarnings { get; } = new();

    public FailureProcessingResult PreprocessFailures(FailuresAccessor failuresAccessor)
    {
        var messages = failuresAccessor.GetFailureMessages();
        bool resolvedAny = false;
        bool hasUnresolvedError = false;
        foreach (var msg in messages)
        {
            var text = msg.GetDescriptionText();
            if (!string.IsNullOrWhiteSpace(text))
            {
                CollectedWarnings.Add(text);
            }

            if (msg.GetSeverity() == FailureSeverity.Warning)
            {
                failuresAccessor.DeleteWarning(msg);
            }
            else if (msg.HasResolutions())
            {
                failuresAccessor.ResolveFailure(msg);
                resolvedAny = true;
            }
            else
            {
                hasUnresolvedError = true;
            }
        }
        if (hasUnresolvedError)
        {
            return FailureProcessingResult.ProceedWithRollBack;
        }
        return resolvedAny ? FailureProcessingResult.ProceedWithCommit : FailureProcessingResult.Continue;
    }

    public static void Attach(Transaction tx, FailureSwallower swallower)
    {
        var opts = tx.GetFailureHandlingOptions();
        opts.SetFailuresPreprocessor(swallower);
        opts.SetClearAfterRollback(true);
        tx.SetFailureHandlingOptions(opts);
    }
}
