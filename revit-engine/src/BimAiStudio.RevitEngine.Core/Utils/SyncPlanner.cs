namespace BimAiStudio.RevitEngine.Core.Utils;

public enum SyncAction
{
    Create,
    Update,
    Skip,
    Delete
}

public sealed record SyncDecision(string BusinessId, SyncAction Action, string Reason);

public static class SyncPlanner
{
    /// <summary>
    /// Plan idempotent synchronization actions comparing desired items against existing Revit ExtensibleStorage hashes.
    /// </summary>
    public static List<SyncDecision> Plan(
        IReadOnlyDictionary<string, string> desiredHashes,
        IReadOnlyDictionary<string, string> existingHashes,
        bool deleteMissing = false)
    {
        var decisions = new List<SyncDecision>();

        foreach (var (bid, desiredHash) in desiredHashes)
        {
            if (!existingHashes.TryGetValue(bid, out var existingHash))
            {
                decisions.Add(new SyncDecision(bid, SyncAction.Create, "Not found in Revit model."));
            }
            else if (string.Equals(existingHash, desiredHash, StringComparison.Ordinal))
            {
                decisions.Add(new SyncDecision(bid, SyncAction.Skip, "Payload hash unchanged; duplicate execution protected."));
            }
            else
            {
                decisions.Add(new SyncDecision(bid, SyncAction.Update, "Payload hash changed; in-place update required."));
            }
        }

        if (deleteMissing)
        {
            foreach (var bid in existingHashes.Keys)
            {
                if (!desiredHashes.ContainsKey(bid))
                {
                    decisions.Add(new SyncDecision(bid, SyncAction.Delete, "Missing from desired model."));
                }
            }
        }

        return decisions;
    }
}
