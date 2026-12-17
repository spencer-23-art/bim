using Autodesk.Revit.DB;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class LevelBuilder
{
    public static List<ElementApplyResult> ApplyLevels(
        Document doc,
        IReadOnlyList<LevelDto> levels,
        string runId,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex,
        out Dictionary<string, Level> levelMap)
    {
        var results = new List<ElementApplyResult>();
        var existingByName = new FilteredElementCollector(doc)
            .OfClass(typeof(Level))
            .Cast<Level>()
            .ToDictionary(l => l.Name, l => l, StringComparer.OrdinalIgnoreCase);

        levelMap = new Dictionary<string, Level>(existingByName, StringComparer.OrdinalIgnoreCase);

        foreach (var dto in levels)
        {
            var elevFt = UnitConverter.MmToFeet(dto.ElevationMm);
            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged) && existingManaged.Element is Level managedLevel)
            {
                if (string.Equals(existingManaged.Meta.PayloadHash, dto.PayloadHash, StringComparison.Ordinal))
                {
                    levelMap[dto.Name] = managedLevel;
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "level",
                        Status = "skipped",
                        RevitElementId = managedLevel.Id.Value.ToString(),
                        RevitUniqueId = managedLevel.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                managedLevel.Elevation = elevFt;
                if (!string.Equals(managedLevel.Name, dto.Name, StringComparison.Ordinal))
                {
                    managedLevel.Name = dto.Name;
                }
                BusinessIdStorage.WriteMetadata(managedLevel, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "level"));
                levelMap[dto.Name] = managedLevel;
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "level",
                    Status = "updated",
                    RevitElementId = managedLevel.Id.Value.ToString(),
                    RevitUniqueId = managedLevel.UniqueId,
                    PayloadHash = dto.PayloadHash,
                });
                continue;
            }

            if (existingByName.TryGetValue(dto.Name, out var existingLvl))
            {
                existingLvl.Elevation = elevFt;
                BusinessIdStorage.WriteMetadata(existingLvl, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "level"));
                levelMap[dto.Name] = existingLvl;
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "level",
                    Status = "updated",
                    RevitElementId = existingLvl.Id.Value.ToString(),
                    RevitUniqueId = existingLvl.UniqueId,
                    PayloadHash = dto.PayloadHash,
                    Message = "Bound to existing level with matching name.",
                });
                continue;
            }

            var created = Level.Create(doc, elevFt);
            created.Name = dto.Name;
            BusinessIdStorage.WriteMetadata(created, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "level"));
            levelMap[dto.Name] = created;
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "level",
                Status = "created",
                RevitElementId = created.Id.Value.ToString(),
                RevitUniqueId = created.UniqueId,
                PayloadHash = dto.PayloadHash,
            });
        }

        return results;
    }
}
