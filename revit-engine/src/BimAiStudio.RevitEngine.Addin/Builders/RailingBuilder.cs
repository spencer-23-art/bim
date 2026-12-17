using Autodesk.Revit.DB;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class RailingBuilder
{
    public static List<ElementApplyResult> ApplyRailings(
        Document doc,
        IReadOnlyList<RailingDto> railings,
        string runId,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();

        foreach (var dto in railings)
        {
            if (dto.Points3dMm.Count < 2)
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "railing",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Railing '{dto.Code}' requires at least 2 3D points.",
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
                        ElementKind = "railing",
                        Status = "skipped",
                        RevitElementId = existingDs.Id.Value.ToString(),
                        RevitUniqueId = existingDs.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                doc.Delete(existingDs.Id);
            }

            var matId = MaterialHelper.EnsureMaterial(doc, dto.Material);
            var opts = new SolidOptions(matId, ElementId.InvalidElementId);
            var hFt = UnitConverter.MmToFeet(Math.Max(400.0, dto.HeightMm));
            var halfTop = UnitConverter.MmToFeet(24.0);
            var halfMid = UnitConverter.MmToFeet(16.0);
            var halfPost = UnitConverter.MmToFeet(20.0);
            var maxPostSpaceFt = UnitConverter.MmToFeet(1300.0);

            var solids = new List<GeometryObject>();
            var ptsFt = dto.Points3dMm
                .Select(p => new XYZ(UnitConverter.MmToFeet(p.XMm), UnitConverter.MmToFeet(p.YMm), UnitConverter.MmToFeet(p.ZMm)))
                .ToList();

            for (int i = 0; i < ptsFt.Count - 1; i++)
            {
                var p0 = ptsFt[i];
                var p1 = ptsFt[i + 1];
                var seg = p1 - p0;
                var segLen = seg.GetLength();
                if (segLen < 0.05)
                {
                    continue;
                }

                TryAddPrism(solids, p0 + XYZ.BasisZ * hFt, p1 + XYZ.BasisZ * hFt, halfTop, halfTop, opts);
                TryAddPrism(solids, p0 + XYZ.BasisZ * (0.5 * hFt), p1 + XYZ.BasisZ * (0.5 * hFt), halfMid, halfMid, opts);

                int spans = Math.Max(1, (int)Math.Ceiling(segLen / maxPostSpaceFt));
                for (int k = 0; k < spans; k++)
                {
                    var pk = p0 + seg * ((double)k / spans);
                    TryAddPrism(solids, pk, pk + XYZ.BasisZ * hFt, halfPost, halfPost, opts);
                }
            }

            var pLast = ptsFt[^1];
            TryAddPrism(solids, pLast, pLast + XYZ.BasisZ * hFt, halfPost, halfPost, opts);

            if (solids.Count == 0)
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "railing",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Railing '{dto.Code}' produced no valid geometry.",
                });
                continue;
            }

            var ds = DirectShape.CreateElement(doc, new ElementId(BuiltInCategory.OST_StairsRailing));
            ds.SetShape(solids);
            ds.Name = dto.Code;
            var mark = ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
            if (mark is not null && !mark.IsReadOnly)
            {
                mark.Set(dto.Code);
            }

            BusinessIdStorage.WriteMetadata(ds, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "railing"));
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "railing",
                Status = managedIndex.ContainsKey(dto.BusinessId) ? "updated" : "created",
                RevitElementId = ds.Id.Value.ToString(),
                RevitUniqueId = ds.UniqueId,
                PayloadHash = dto.PayloadHash,
            });
        }

        return results;
    }

    private static void TryAddPrism(List<GeometryObject> target, XYZ a, XYZ b, double halfW, double halfH, SolidOptions opts)
    {
        var vec = b - a;
        var len = vec.GetLength();
        if (len < 0.05)
        {
            return;
        }
        try
        {
            var u = vec.Normalize();
            var refUp = Math.Abs(u.DotProduct(XYZ.BasisZ)) < 0.98 ? XYZ.BasisZ : XYZ.BasisX;
            var side = u.CrossProduct(refUp).Normalize();
            var up = side.CrossProduct(u).Normalize();

            var c0 = a - side * halfW - up * halfH;
            var c1 = a + side * halfW - up * halfH;
            var c2 = a + side * halfW + up * halfH;
            var c3 = a - side * halfW + up * halfH;

            var loop = new CurveLoop();
            loop.Append(Line.CreateBound(c0, c1));
            loop.Append(Line.CreateBound(c1, c2));
            loop.Append(Line.CreateBound(c2, c3));
            loop.Append(Line.CreateBound(c3, c0));

            target.Add(GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { loop }, u, len, opts));
        }
        catch
        {
            // Ignore degenerate short corner segments
        }
    }
}
