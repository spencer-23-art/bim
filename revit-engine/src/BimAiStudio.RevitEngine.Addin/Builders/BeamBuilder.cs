using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using BimAiStudio.RevitEngine.Addin.Families;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class BeamBuilder
{
    public static List<ElementApplyResult> ApplyBeams(
        Document doc,
        IReadOnlyList<BeamDto> beams,
        string runId,
        Dictionary<string, Level> levelMap,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();

        foreach (var dto in beams)
        {
            if (!levelMap.TryGetValue(dto.ReferenceLevel, out var refLevel))
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "beam",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Missing reference level '{dto.ReferenceLevel}' for beam '{dto.Code}'.",
                });
                continue;
            }

            var zStartFt = refLevel.Elevation + UnitConverter.MmToFeet(dto.ZOffsetMm);
            var zEndFt = refLevel.Elevation + UnitConverter.MmToFeet(dto.EndZOffsetMm ?? dto.ZOffsetMm);
            var isSloped = Math.Abs(zEndFt - zStartFt) > 0.001;
            var sp = isSloped
                ? new XYZ(UnitConverter.MmToFeet(dto.StartMm.XMm), UnitConverter.MmToFeet(dto.StartMm.YMm), zStartFt)
                : new XYZ(UnitConverter.MmToFeet(dto.StartMm.XMm), UnitConverter.MmToFeet(dto.StartMm.YMm), refLevel.Elevation);
            var ep = isSloped
                ? new XYZ(UnitConverter.MmToFeet(dto.EndMm.XMm), UnitConverter.MmToFeet(dto.EndMm.YMm), zEndFt)
                : new XYZ(UnitConverter.MmToFeet(dto.EndMm.XMm), UnitConverter.MmToFeet(dto.EndMm.YMm), refLevel.Elevation);
            if (sp.DistanceTo(ep) < 0.01)
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "beam",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Beam '{dto.Code}' has zero length.",
                });
                continue;
            }

            var line = Line.CreateBound(sp, ep);

            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged) && existingManaged.Element is FamilyInstance existingInst)
            {
                if (string.Equals(existingManaged.Meta.PayloadHash, dto.PayloadHash, StringComparison.Ordinal))
                {
                    MaterialHelper.BindStructuralMaterial(existingInst, dto.Material);
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "beam",
                        Status = "skipped",
                        RevitElementId = existingInst.Id.Value.ToString(),
                        RevitUniqueId = existingInst.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                var updatedSymbol = StructuralFamilyManager.EnsureSectionSymbol(doc, BuiltInCategory.OST_StructuralFraming, "beam", dto.Section);
                var sameFamily = existingInst.Symbol?.Family?.Id == updatedSymbol.Family.Id;
                var switchedOk = false;
                if (sameFamily)
                {
                    try
                    {
                        existingInst.Symbol = updatedSymbol;
                        StructuralFramingUtils.DisallowJoinAtEnd(existingInst, 0);
                        StructuralFramingUtils.DisallowJoinAtEnd(existingInst, 1);
                        if (existingInst.Location is LocationCurve lc)
                        {
                            lc.Curve = line;
                        }
                        SetBeamParams(existingInst, dto, isSloped);
                        BusinessIdStorage.WriteMetadata(existingInst, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "beam"));
                        switchedOk = true;
                    }
                    catch
                    {
                        switchedOk = false;
                    }
                }

                if (switchedOk)
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "beam",
                        Status = "updated",
                        RevitElementId = existingInst.Id.Value.ToString(),
                        RevitUniqueId = existingInst.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                // Cross-family switch (e.g., WWF -> M_C-Channel / M_L-Angle / M_HSS-Round): delete & recreate cleanly
                doc.Delete(existingInst.Id);
            }

            var symbol = StructuralFamilyManager.EnsureSectionSymbol(doc, BuiltInCategory.OST_StructuralFraming, "beam", dto.Section);
            var created = doc.Create.NewFamilyInstance(line, symbol, refLevel, StructuralType.Beam);
            StructuralFramingUtils.DisallowJoinAtEnd(created, 0);
            StructuralFramingUtils.DisallowJoinAtEnd(created, 1);
            SetBeamParams(created, dto, isSloped);
            BusinessIdStorage.WriteMetadata(created, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "beam"));

            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "beam",
                Status = "created",
                RevitElementId = created.Id.Value.ToString(),
                RevitUniqueId = created.UniqueId,
                PayloadHash = dto.PayloadHash,
            });
        }

        return results;
    }

    private static void SetBeamParams(FamilyInstance inst, BeamDto dto, bool isSloped)
    {
        if (!isSloped)
        {
            inst.get_Parameter(BuiltInParameter.Z_OFFSET_VALUE)?.Set(UnitConverter.MmToFeet(dto.ZOffsetMm));
        }
        var mark = inst.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
        if (mark is not null && !mark.IsReadOnly)
        {
            mark.Set(dto.Code);
        }
        MaterialHelper.BindStructuralMaterial(inst, dto.Material);
    }
}
