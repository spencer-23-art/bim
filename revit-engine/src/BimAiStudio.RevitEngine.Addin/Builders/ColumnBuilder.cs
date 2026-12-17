using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using BimAiStudio.RevitEngine.Addin.Families;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class ColumnBuilder
{
    public static List<ElementApplyResult> ApplyColumns(
        Document doc,
        IReadOnlyList<ColumnDto> columns,
        string runId,
        Dictionary<string, Level> levelMap,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();

        foreach (var dto in columns)
        {
            if (!levelMap.TryGetValue(dto.BaseLevel, out var baseLevel) || !levelMap.TryGetValue(dto.TopLevel, out var topLevel))
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "column",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Missing level '{dto.BaseLevel}' or '{dto.TopLevel}' for column '{dto.Code}'.",
                });
                continue;
            }

            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged) && existingManaged.Element is FamilyInstance existingInst)
            {
                if (string.Equals(existingManaged.Meta.PayloadHash, dto.PayloadHash, StringComparison.Ordinal))
                {
                    MaterialHelper.BindStructuralMaterial(existingInst, dto.Material);
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "column",
                        Status = "skipped",
                        RevitElementId = existingInst.Id.Value.ToString(),
                        RevitUniqueId = existingInst.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                var updatedSymbol = StructuralFamilyManager.EnsureSectionSymbol(doc, BuiltInCategory.OST_StructuralColumns, "column", dto.Section);
                var sameFamily = existingInst.Symbol?.Family?.Id == updatedSymbol.Family.Id;
                var switchedOk = false;
                if (sameFamily)
                {
                    try
                    {
                        existingInst.Symbol = updatedSymbol;
                        if (existingInst.Location is LocationPoint lp)
                        {
                            lp.Point = new XYZ(UnitConverter.MmToFeet(dto.CenterMm.XMm), UnitConverter.MmToFeet(dto.CenterMm.YMm), baseLevel.Elevation);
                        }
                        SetColumnLevelsAndMark(existingInst, baseLevel, topLevel, dto);
                        BusinessIdStorage.WriteMetadata(existingInst, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "column"));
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
                        ElementKind = "column",
                        Status = "updated",
                        RevitElementId = existingInst.Id.Value.ToString(),
                        RevitUniqueId = existingInst.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                doc.Delete(existingInst.Id);
            }

            var symbol = StructuralFamilyManager.EnsureSectionSymbol(doc, BuiltInCategory.OST_StructuralColumns, "column", dto.Section);
            var pt = new XYZ(UnitConverter.MmToFeet(dto.CenterMm.XMm), UnitConverter.MmToFeet(dto.CenterMm.YMm), baseLevel.Elevation);
            var created = doc.Create.NewFamilyInstance(pt, symbol, baseLevel, StructuralType.Column);
            SetColumnLevelsAndMark(created, baseLevel, topLevel, dto);

            if (Math.Abs(dto.RotationDeg) > 0.01)
            {
                var axis = Line.CreateBound(pt, pt + XYZ.BasisZ);
                ElementTransformUtils.RotateElement(doc, created.Id, axis, UnitConverter.DegToRad(dto.RotationDeg));
            }

            BusinessIdStorage.WriteMetadata(created, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "column"));
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "column",
                Status = "created",
                RevitElementId = created.Id.Value.ToString(),
                RevitUniqueId = created.UniqueId,
                PayloadHash = dto.PayloadHash,
            });
        }

        return results;
    }

    private static void SetColumnLevelsAndMark(FamilyInstance inst, Level baseLevel, Level topLevel, ColumnDto dto)
    {
        var baseLvlParam = inst.get_Parameter(BuiltInParameter.FAMILY_BASE_LEVEL_PARAM);
        var topLvlParam = inst.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_PARAM);
        var baseOffParam = inst.get_Parameter(BuiltInParameter.FAMILY_BASE_LEVEL_OFFSET_PARAM);
        var topOffParam = inst.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_OFFSET_PARAM);

        var baseOffFt = UnitConverter.MmToFeet(dto.BaseOffsetMm);
        var topOffFt = UnitConverter.MmToFeet(dto.TopOffsetMm);

        var curBaseId = baseLvlParam?.AsElementId();
        var curTopId = topLvlParam?.AsElementId();
        var curBaseElev = (curBaseId is not null && curBaseId != ElementId.InvalidElementId && inst.Document.GetElement(curBaseId) is Level cbl)
            ? cbl.Elevation
            : baseLevel.Elevation;
        var curTopElev = (curTopId is not null && curTopId != ElementId.InvalidElementId && inst.Document.GetElement(curTopId) is Level ctl)
            ? ctl.Elevation
            : topLevel.Elevation;
        var curBaseOff = baseOffParam?.AsDouble() ?? 0.0;
        var curTopOff = topOffParam?.AsDouble() ?? 0.0;

        var curBaseZ = curBaseElev + curBaseOff;
        var curTopZ = curTopElev + curTopOff;
        var newBaseZ = baseLevel.Elevation + baseOffFt;
        var newTopZ = topLevel.Elevation + topOffFt;
        if (newTopZ <= newBaseZ + 0.05)
        {
            topOffFt = (newBaseZ + 0.5) - topLevel.Elevation;
            newTopZ = topLevel.Elevation + topOffFt;
        }

        var safeTopZ = Math.Max(curTopZ, newTopZ) + 1.0;
        var safeBaseZ = Math.Min(curBaseZ, newBaseZ) - 1.0;

        var bigTopOff = Math.Max(topOffFt, safeTopZ - Math.Min(curTopElev, topLevel.Elevation));
        topOffParam?.Set(bigTopOff);

        var smallBaseOff = Math.Min(baseOffFt, safeBaseZ - Math.Max(curBaseElev, baseLevel.Elevation));
        baseOffParam?.Set(smallBaseOff);
        baseLvlParam?.Set(baseLevel.Id);
        baseOffParam?.Set(baseOffFt);

        topLvlParam?.Set(topLevel.Id);
        topOffParam?.Set(topOffFt);

        var mark = inst.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
        if (mark is not null && !mark.IsReadOnly)
        {
            mark.Set(dto.Code);
        }
        MaterialHelper.BindStructuralMaterial(inst, dto.Material);
    }
}
