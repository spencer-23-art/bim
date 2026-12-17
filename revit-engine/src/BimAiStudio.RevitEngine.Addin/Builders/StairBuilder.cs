using Autodesk.Revit.DB;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class StairBuilder
{
    public static List<ElementApplyResult> ApplyStairs(
        Document doc,
        IReadOnlyList<StairFlightDto> stairs,
        string runId,
        Dictionary<string, Level> levelMap,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();

        foreach (var dto in stairs)
        {
            if (!levelMap.TryGetValue(dto.BaseLevel, out var baseLevel))
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "stair",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Missing base level '{dto.BaseLevel}' for stair '{dto.Code}'.",
                });
                continue;
            }

            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged) && existingManaged.Element is DirectShape existingDs)
            {
                if (string.Equals(existingManaged.Meta.PayloadHash, dto.PayloadHash, StringComparison.Ordinal))
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "stair",
                        Status = "skipped",
                        RevitElementId = existingDs.Id.Value.ToString(),
                        RevitUniqueId = existingDs.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                doc.Delete(existingDs.Id);
            }

            var sp = new XYZ(UnitConverter.MmToFeet(dto.StartMm.XMm), UnitConverter.MmToFeet(dto.StartMm.YMm), 0.0);
            var ep = new XYZ(UnitConverter.MmToFeet(dto.EndMm.XMm), UnitConverter.MmToFeet(dto.EndMm.YMm), 0.0);
            var dirVec = ep - sp;
            var lenFt = dirVec.GetLength();
            var riseFt = UnitConverter.MmToFeet(dto.RiseMm);
            var widthFt = Math.Max(1.0, UnitConverter.MmToFeet(dto.WidthMm));
            if (lenFt < 0.5 || riseFt < 0.3)
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "stair",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Stair '{dto.Code}' run/rise too small.",
                });
                continue;
            }

            var n = Math.Clamp(dto.StepCount, 4, 24);
            var u = dirVec.Normalize();
            var side = new XYZ(-u.Y, u.X, 0.0);
            var baseZ = baseLevel.Elevation + UnitConverter.MmToFeet(dto.BaseOffsetMm);
            var waistFt = UnitConverter.MmToFeet(Math.Max(100.0, dto.WaistThicknessMm));
            var slope = riseFt / lenFt;
            var waistV = waistFt * Math.Sqrt(1.0 + slope * slope);

            var origin = new XYZ(sp.X - side.X * (widthFt / 2.0), sp.Y - side.Y * (widthFt / 2.0), baseZ);
            XYZ Pt(double xLocal, double zLocal) => origin + (u * xLocal) + (XYZ.BasisZ * zLocal);

            var tread = lenFt / n;
            var riser = riseFt / n;
            var profile = new List<XYZ> { Pt(0.0, 0.0) };
            for (int i = 0; i < n; i++)
            {
                profile.Add(Pt(i * tread, (i + 1) * riser));
                profile.Add(Pt((i + 1) * tread, (i + 1) * riser));
            }
            profile.Add(Pt(lenFt, riseFt - waistV));
            profile.Add(Pt(0.0, -waistV));

            var loop = new CurveLoop();
            for (int i = 0; i < profile.Count; i++)
            {
                var p0 = profile[i];
                var p1 = profile[(i + 1) % profile.Count];
                loop.Append(Line.CreateBound(p0, p1));
            }

            var matId = MaterialHelper.EnsureMaterial(doc, dto.Material);
            var solid = GeometryCreationUtilities.CreateExtrusionGeometry(
                new List<CurveLoop> { loop },
                side,
                widthFt,
                new SolidOptions(matId, ElementId.InvalidElementId)
            );

            var ds = DirectShape.CreateElement(doc, new ElementId(BuiltInCategory.OST_Stairs));
            ds.SetShape(new GeometryObject[] { solid });
            ds.Name = dto.Code;
            var mark = ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
            if (mark is not null && !mark.IsReadOnly)
            {
                mark.Set(dto.Code);
            }

            BusinessIdStorage.WriteMetadata(ds, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "stair"));
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "stair",
                Status = managedIndex.ContainsKey(dto.BusinessId) ? "updated" : "created",
                RevitElementId = ds.Id.Value.ToString(),
                RevitUniqueId = ds.UniqueId,
                PayloadHash = dto.PayloadHash,
            });
        }

        return results;
    }
}
