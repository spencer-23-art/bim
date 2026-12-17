using Autodesk.Revit.DB;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class GridBuilder
{
    public static List<ElementApplyResult> ApplyGrids(
        Document doc,
        IReadOnlyList<GridDto> grids,
        string runId,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();
        var existingNames = new FilteredElementCollector(doc)
            .OfClass(typeof(Grid))
            .Cast<Grid>()
            .Select(g => g.Name)
            .ToHashSet(StringComparer.OrdinalIgnoreCase);

        foreach (var dto in grids)
        {
            var start = new XYZ(UnitConverter.MmToFeet(dto.StartMm.XMm), UnitConverter.MmToFeet(dto.StartMm.YMm), 0.0);
            var end = new XYZ(UnitConverter.MmToFeet(dto.EndMm.XMm), UnitConverter.MmToFeet(dto.EndMm.YMm), 0.0);

            if (start.DistanceTo(end) < 0.01)
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "grid",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Grid '{dto.Name}' has near-zero length.",
                });
                continue;
            }

            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged) && existingManaged.Element is Grid managedGrid)
            {
                if (string.Equals(existingManaged.Meta.PayloadHash, dto.PayloadHash, StringComparison.Ordinal))
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "grid",
                        Status = "skipped",
                        RevitElementId = managedGrid.Id.Value.ToString(),
                        RevitUniqueId = managedGrid.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                // Grid curves are immutable in Revit once created; replace cleanly while preserving business_id
                doc.Delete(managedGrid.Id);
                existingNames.Remove(managedGrid.Name);
            }

            var line = Line.CreateBound(start, end);
            var created = Grid.Create(doc, line);
            var targetName = dto.Name;
            if (!existingNames.Contains(targetName))
            {
                created.Name = targetName;
                existingNames.Add(targetName);
            }

            BusinessIdStorage.WriteMetadata(created, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "grid"));
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "grid",
                Status = managedIndex.ContainsKey(dto.BusinessId) ? "updated" : "created",
                RevitElementId = created.Id.Value.ToString(),
                RevitUniqueId = created.UniqueId,
                PayloadHash = dto.PayloadHash,
            });
        }

        return results;
    }
}
