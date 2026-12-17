using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class FoundationBuilder
{
    private const string DefaultFootingRfa =
        @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Structural Foundations\M_Footing-Rectangular.rfa";

    private static readonly string[] WidthAliases = { "Width", "宽度", "b", "基础宽度" };
    private static readonly string[] LengthAliases = { "Length", "长度", "l", "h", "基础长度" };
    private static readonly string[] ThicknessAliases = { "Foundation Thickness", "厚度", "基础厚度", "Thickness" };

    public static List<ElementApplyResult> ApplyFoundations(
        Document doc,
        IReadOnlyList<FoundationDto> foundations,
        string runId,
        Dictionary<string, Level> levelMap,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();

        foreach (var dto in foundations)
        {
            if (!levelMap.TryGetValue(dto.LevelName, out var level))
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "foundation",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Missing level '{dto.LevelName}' for foundation '{dto.Code}'.",
                });
                continue;
            }

            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged) && existingManaged.Element is FamilyInstance existingInst)
            {
                if (string.Equals(existingManaged.Meta.PayloadHash, dto.PayloadHash, StringComparison.Ordinal))
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "foundation",
                        Status = "skipped",
                        RevitElementId = existingInst.Id.Value.ToString(),
                        RevitUniqueId = existingInst.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                var updatedSym = EnsureFootingSymbol(doc, dto);
                existingInst.Symbol = updatedSym;
                if (existingInst.Location is LocationPoint lp)
                {
                    lp.Point = new XYZ(UnitConverter.MmToFeet(dto.CenterMm.XMm), UnitConverter.MmToFeet(dto.CenterMm.YMm), level.Elevation);
                }
                SetFootingParams(existingInst, level, dto);
                BusinessIdStorage.WriteMetadata(existingInst, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "foundation"));
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "foundation",
                    Status = "updated",
                    RevitElementId = existingInst.Id.Value.ToString(),
                    RevitUniqueId = existingInst.UniqueId,
                    PayloadHash = dto.PayloadHash,
                });
                continue;
            }

            var symbol = EnsureFootingSymbol(doc, dto);
            var pt = new XYZ(UnitConverter.MmToFeet(dto.CenterMm.XMm), UnitConverter.MmToFeet(dto.CenterMm.YMm), level.Elevation);
            var created = doc.Create.NewFamilyInstance(pt, symbol, level, StructuralType.Footing);
            SetFootingParams(created, level, dto);
            if (Math.Abs(dto.RotationDeg) > 0.01)
            {
                var axis = Line.CreateBound(pt, pt + XYZ.BasisZ);
                ElementTransformUtils.RotateElement(doc, created.Id, axis, UnitConverter.DegToRad(dto.RotationDeg));
            }
            BusinessIdStorage.WriteMetadata(created, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "foundation"));
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "foundation",
                Status = "created",
                RevitElementId = created.Id.Value.ToString(),
                RevitUniqueId = created.UniqueId,
                PayloadHash = dto.PayloadHash,
            });
        }

        return results;
    }

    private static FamilySymbol EnsureFootingSymbol(Document doc, FoundationDto dto)
    {
        var typeName = $"BimAI_RC_Footing_{(int)Math.Round(dto.WidthMm)}x{(int)Math.Round(dto.LengthMm)}x{(int)Math.Round(dto.ThicknessMm)}";
        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(BuiltInCategory.OST_StructuralFoundation)
            .Cast<FamilySymbol>()
            .FirstOrDefault(s => string.Equals(s.Name, typeName, StringComparison.OrdinalIgnoreCase));

        if (existing is not null)
        {
            if (!existing.IsActive) existing.Activate();
            return existing;
        }

        var baseSymbol = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(BuiltInCategory.OST_StructuralFoundation)
            .Cast<FamilySymbol>()
            .FirstOrDefault(s =>
                s.FamilyName.Contains("Footing", StringComparison.OrdinalIgnoreCase)
                || s.FamilyName.Contains("矩形", StringComparison.OrdinalIgnoreCase)
                || s.FamilyName.Contains("独立基础", StringComparison.OrdinalIgnoreCase));

        if (baseSymbol is null)
        {
            if (!File.Exists(DefaultFootingRfa))
            {
                throw new FileNotFoundException($"Required structural foundation family not found: {DefaultFootingRfa}");
            }
            if (doc.LoadFamily(DefaultFootingRfa, out var fam) && fam is not null)
            {
                var fid = fam.GetFamilySymbolIds().FirstOrDefault();
                if (fid is not null && fid != ElementId.InvalidElementId)
                {
                    baseSymbol = doc.GetElement(fid) as FamilySymbol;
                }
            }
        }

        if (baseSymbol is null)
        {
            throw new InvalidOperationException("No base Structural Foundation FamilySymbol available.");
        }

        var dup = (FamilySymbol)baseSymbol.Duplicate(typeName);
        TrySetDouble(dup, WidthAliases, UnitConverter.MmToFeet(dto.WidthMm));
        TrySetDouble(dup, LengthAliases, UnitConverter.MmToFeet(dto.LengthMm));
        TrySetDouble(dup, ThicknessAliases, UnitConverter.MmToFeet(dto.ThicknessMm));
        if (!dup.IsActive) dup.Activate();
        doc.Regenerate();
        return dup;
    }

    private static void SetFootingParams(FamilyInstance inst, Level level, FoundationDto dto)
    {
        var elevParam = inst.get_Parameter(BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM)
            ?? inst.get_Parameter(BuiltInParameter.INSTANCE_ELEVATION_PARAM);
        if (elevParam is not null && !elevParam.IsReadOnly)
        {
            elevParam.Set(UnitConverter.MmToFeet(dto.ElevationOffsetMm));
        }
        var mark = inst.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
        if (mark is not null && !mark.IsReadOnly)
        {
            mark.Set(dto.Code);
        }
    }

    private static void TrySetDouble(Element elem, IEnumerable<string> aliases, double val)
    {
        foreach (var name in aliases)
        {
            var p = elem.LookupParameter(name);
            if (p is not null && !p.IsReadOnly && p.StorageType == StorageType.Double)
            {
                p.Set(val);
                return;
            }
        }
    }
}
