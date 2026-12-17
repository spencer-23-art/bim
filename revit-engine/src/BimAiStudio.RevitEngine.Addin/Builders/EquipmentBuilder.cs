using Autodesk.Revit.DB;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class EquipmentBuilder
{
    public static List<ElementApplyResult> ApplyEquipments(
        Document doc,
        IReadOnlyList<EquipmentDto> equipments,
        string runId,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();
        var matCache = new Dictionary<string, ElementId>(StringComparer.OrdinalIgnoreCase);
        var stepCache = new Dictionary<string, List<GeometryObject>>(StringComparer.OrdinalIgnoreCase);

        ElementId ResolveMaterial(string? tag)
        {
            var key = MaterialHelper.SanitizeTag(string.IsNullOrWhiteSpace(tag) ? "EQUIP_SS304" : tag);
            if (!matCache.TryGetValue(key, out var id))
            {
                id = MaterialHelper.EnsureMaterial(doc, key);
                matCache[key] = id;
            }
            return id;
        }

        foreach (var dto in equipments)
        {
            var isArchSignage = string.Equals(dto.EquipmentType, "architectural_signage", StringComparison.OrdinalIgnoreCase)
                || dto.Code.StartsWith("ZLT_LOGO", StringComparison.OrdinalIgnoreCase);
            var isArchLadder = string.Equals(dto.EquipmentType, "architectural_ladder", StringComparison.OrdinalIgnoreCase)
                || dto.Code.StartsWith("PLANT_LAD_", StringComparison.OrdinalIgnoreCase);
            var targetBic = isArchSignage
                ? BuiltInCategory.OST_GenericModel
                : isArchLadder
                    ? BuiltInCategory.OST_Stairs
                    : BuiltInCategory.OST_MechanicalEquipment;

            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged) && existingManaged.Element is DirectShape existingDs)
            {
                bool catMatches = existingDs.Category?.Id.Value == (long)targetBic;
                if (catMatches && string.Equals(existingManaged.Meta.PayloadHash, dto.PayloadHash, StringComparison.Ordinal))
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "equipment",
                        Status = "skipped",
                        RevitElementId = existingDs.Id.Value.ToString(),
                        RevitUniqueId = existingDs.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }

                doc.Delete(existingDs.Id);
            }

            var defaultMatTag = string.IsNullOrWhiteSpace(dto.Material) ? "EQUIP_SS304" : dto.Material;
            var flangeMatId = ResolveMaterial("EQUIP_FLANGE");
            var boltMatId = ResolveMaterial("EQUIP_BOLT");
            var solids = new List<GeometryObject>();
            var usedBrepParts = false;
            var importedBrepSolids = 0;

            if (dto.BrepParts is { Count: > 0 })
            {
                TryImportBrepParts(doc, dto.BrepParts, stepCache, ResolveMaterial, defaultMatTag, solids, out importedBrepSolids);
                usedBrepParts = importedBrepSolids > 0;
            }

            if (!usedBrepParts || dto.KeepNozzles)
            {
                foreach (var prim in dto.Primitives)
                {
                    var isTieinPrim = !string.IsNullOrWhiteSpace(prim.PartRole)
                        && prim.PartRole.StartsWith("tiein_", StringComparison.OrdinalIgnoreCase);
                    if (usedBrepParts && !isTieinPrim)
                    {
                        continue;
                    }

                    var matId = ResolveMaterial(string.IsNullOrWhiteSpace(prim.Material) ? defaultMatTag : prim.Material);
                    var opts = new SolidOptions(matId, ElementId.InvalidElementId);

                    switch ((prim.Shape ?? "").ToLowerInvariant())
                    {
                        case "box":
                            TryAddBox(solids, prim, opts);
                            break;
                        case "cylinder":
                            TryAddCylinder(solids, prim, opts);
                            break;
                        case "frustum":
                            TryAddFrustum(solids, prim, opts);
                            break;
                        case "rect_frustum":
                            TryAddRectFrustum(solids, prim, opts);
                            break;
                        case "dome":
                            TryAddDome(solids, prim, opts);
                            break;
                        case "prism_extrusion":
                            TryAddPrismExtrusion(solids, prim, opts);
                            break;
                        case "pipe_sweep":
                            TryAddPipeSweep(solids, prim, opts);
                            break;
                    }
                }

                foreach (var noz in dto.Nozzles)
                {
                    TryAddNozzle(solids, noz, ResolveMaterial(defaultMatTag), flangeMatId, boltMatId);
                }
            }

            if (solids.Count == 0)
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "equipment",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Equipment '{dto.Code}' produced no valid BRep solids.",
                });
                continue;
            }

            var ds = DirectShape.CreateElement(doc, new ElementId(targetBic));
            ds.SetShape(solids);
            ds.Name = $"{dto.Code} {dto.Name}".Trim();

            if (usedBrepParts)
            {
                TryPaintImportedSolids(doc, ds, dto.BrepParts!, ResolveMaterial, defaultMatTag);
            }

            var mark = ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
            if (mark is not null && !mark.IsReadOnly)
            {
                mark.Set(dto.Code);
            }
            var comments = ds.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS);
            if (comments is not null && !comments.IsReadOnly)
            {
                comments.Set($"{dto.Name} | {dto.Spec} | {dto.Zone}");
            }

            BusinessIdStorage.WriteMetadata(ds, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "equipment"));
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "equipment",
                Status = managedIndex.ContainsKey(dto.BusinessId) ? "updated" : "created",
                RevitElementId = ds.Id.Value.ToString(),
                RevitUniqueId = ds.UniqueId,
                PayloadHash = dto.PayloadHash,
                Message = usedBrepParts ? $"BREP solids: {importedBrepSolids}" : string.Empty,
            });
        }

        return results;
    }

    private static Transform BuildPartTransform(EquipmentBrepPartDto part)
    {
        bool hasOrigin = part.OriginMm is not null;
        bool hasYaw = Math.Abs(part.YawDeg) > 1e-6;
        if (!hasOrigin && !hasYaw && !part.MirrorX)
        {
            return Transform.Identity;
        }

        var xf = Transform.Identity;
        if (part.MirrorX)
        {
            var mirrorPlane = Plane.CreateByNormalAndOrigin(XYZ.BasisX, XYZ.Zero);
            xf = Transform.CreateReflection(mirrorPlane);
        }
        if (hasYaw)
        {
            var rot = Transform.CreateRotation(XYZ.BasisZ, UnitConverter.DegToRad(part.YawDeg));
            xf = rot.Multiply(xf);
        }
        if (hasOrigin)
        {
            var tr = Transform.CreateTranslation(ToFt(part.OriginMm!));
            xf = tr.Multiply(xf);
        }
        return xf;
    }

    private static void TryImportBrepParts(
        Document doc,
        IReadOnlyList<EquipmentBrepPartDto> parts,
        Dictionary<string, List<GeometryObject>> stepCache,
        Func<string?, ElementId> resolveMaterial,
        string defaultMatTag,
        List<GeometryObject> target,
        out int importedSolids)
    {
        importedSolids = 0;
        var syncedMatIds = new HashSet<ElementId>();

        foreach (var part in parts)
        {
            if (string.IsNullOrWhiteSpace(part.StepPath))
            {
                continue;
            }

            var normPath = Path.GetFullPath(part.StepPath);
            if (!stepCache.TryGetValue(normPath, out var cached))
            {
                cached = new List<GeometryObject>();
                if (File.Exists(normPath))
                {
                    try
                    {
                        using var importer = new ShapeImporter();
#if NET10_0_OR_GREATER
                        importer.InputFormat = ShapeImporterSourceFormat.STEP;
#else
                        importer.InputFormat = ShapeImporterSourceFormat.Auto;
#endif
                        importer.SetDefaultLengthUnit(ImportUnit.Millimeter);
                        var geoms = importer.Convert(doc, normPath);
                        if (geoms is not null)
                        {
                            var partMatTag = string.IsNullOrWhiteSpace(part.Material) ? defaultMatTag : part.Material;
                            var targetMatId = resolveMaterial(partMatTag);
                            var targetMat = targetMatId != ElementId.InvalidElementId ? doc.GetElement(targetMatId) as Material : null;
                            foreach (var g in geoms)
                            {
                                if (g is Solid s && s.Volume > 1e-9)
                                {
                                    if (targetMat is not null)
                                    {
                                        foreach (Face f in s.Faces)
                                        {
                                            var fid = f.MaterialElementId;
                                            if (fid != ElementId.InvalidElementId && syncedMatIds.Add(fid) && doc.GetElement(fid) is Material impMat)
                                            {
                                                impMat.Color = targetMat.Color;
                                                impMat.UseRenderAppearanceForShading = false;
                                                impMat.Shininess = targetMat.Shininess;
                                                impMat.Smoothness = targetMat.Smoothness;
                                                impMat.SurfaceForegroundPatternId = targetMat.SurfaceForegroundPatternId;
                                                impMat.SurfaceForegroundPatternColor = targetMat.SurfaceForegroundPatternColor;
                                                if (targetMat.AppearanceAssetId != ElementId.InvalidElementId)
                                                {
                                                    impMat.AppearanceAssetId = targetMat.AppearanceAssetId;
                                                }
                                            }
                                        }
                                    }
                                    cached.Add(s);
                                }
                                else if (g is Mesh m)
                                {
                                    cached.Add(m);
                                }
                            }
                        }
                    }
                    catch
                    {
                        // Leave cache entry empty so subsequent instances do not retry broken STEP
                    }
                }
                stepCache[normPath] = cached;
            }

            if (cached.Count == 0)
            {
                continue;
            }

            var xf = BuildPartTransform(part);
            bool isIdentity = xf.IsIdentity;

            foreach (var g in cached)
            {
                if (g is Solid s)
                {
                    if (isIdentity)
                    {
                        target.Add(SolidUtils.Clone(s));
                    }
                    else
                    {
                        try
                        {
                            target.Add(SolidUtils.CreateTransformed(s, xf));
                        }
                        catch
                        {
                            var noRef = Transform.Identity;
                            if (Math.Abs(part.YawDeg) > 1e-6)
                            {
                                noRef = Transform.CreateRotation(XYZ.BasisZ, UnitConverter.DegToRad(part.YawDeg)).Multiply(noRef);
                            }
                            if (part.OriginMm is not null)
                            {
                                noRef = Transform.CreateTranslation(ToFt(part.OriginMm)).Multiply(noRef);
                            }
                            target.Add(noRef.IsIdentity ? SolidUtils.Clone(s) : SolidUtils.CreateTransformed(s, noRef));
                        }
                    }
                    importedSolids++;
                }
                else if (g is Mesh m)
                {
                    target.Add(isIdentity ? m : m.get_Transformed(xf));
                    importedSolids++;
                }
            }
        }
    }

    private static void TryPaintImportedSolids(
        Document doc,
        DirectShape ds,
        IReadOnlyList<EquipmentBrepPartDto> parts,
        Func<string?, ElementId> resolveMaterial,
        string defaultMatTag)
    {
        // ShapeImporter preserves STEP AP214 colors; as a clean fallback for faces without STEP material,
        // if a single-part import is used, paint unpainted faces using the part's Revit material.
        if (parts.Count != 1)
        {
            return;
        }

        try
        {
            var matId = resolveMaterial(string.IsNullOrWhiteSpace(parts[0].Material) ? defaultMatTag : parts[0].Material);
            if (matId == ElementId.InvalidElementId) return;

            var geom = ds.get_Geometry(new Options { ComputeReferences = true });
            if (geom is null) return;
            foreach (var obj in geom)
            {
                if (obj is Solid s)
                {
                    foreach (Face f in s.Faces)
                    {
                        if (f.MaterialElementId == ElementId.InvalidElementId && !doc.IsPainted(ds.Id, f))
                        {
                            doc.Paint(ds.Id, f, matId);
                        }
                    }
                }
            }
        }
        catch
        {
        }
    }

    private static XYZ ToFt(Point3DDto p) =>
        new(UnitConverter.MmToFeet(p.XMm), UnitConverter.MmToFeet(p.YMm), UnitConverter.MmToFeet(p.ZMm));

    private static void OrthonormalBasis(XYZ axis, out XYZ u, out XYZ v)
    {
        var w = axis.Normalize();
        var refUp = Math.Abs(w.DotProduct(XYZ.BasisZ)) < 0.95 ? XYZ.BasisZ : XYZ.BasisX;
        u = w.CrossProduct(refUp).Normalize();
        v = w.CrossProduct(u).Normalize();
    }

    private static void TryAddBox(List<GeometryObject> target, EquipmentPrimitiveDto p, SolidOptions opts)
    {
        if (p.CenterMm is null) return;
        var sxFt = Math.Max(0.008, UnitConverter.MmToFeet(p.SizeXMm ?? 100.0));
        var syFt = Math.Max(0.008, UnitConverter.MmToFeet(p.SizeYMm ?? 100.0));
        var szFt = Math.Max(0.008, UnitConverter.MmToFeet(p.SizeZMm ?? 100.0));

        try
        {
            double yaw = UnitConverter.DegToRad(p.YawDeg);
            double pitch = UnitConverter.DegToRad(p.PitchDeg);
            double cy = Math.Cos(yaw), sy = Math.Sin(yaw);
            double cp = Math.Cos(pitch), sp = Math.Sin(pitch);

            var u = new XYZ(cy * cp, sy * cp, -sp).Normalize();
            var v = new XYZ(-sy, cy, 0.0).Normalize();
            var w = u.CrossProduct(v).Normalize();

            var ctr = ToFt(p.CenterMm);
            var baseCtr = ctr - w * (0.5 * szFt);
            double hx = 0.5 * sxFt, hy = 0.5 * syFt;

            var c0 = baseCtr - u * hx - v * hy;
            var c1 = baseCtr + u * hx - v * hy;
            var c2 = baseCtr + u * hx + v * hy;
            var c3 = baseCtr - u * hx + v * hy;

            var loop = new CurveLoop();
            loop.Append(Line.CreateBound(c0, c1));
            loop.Append(Line.CreateBound(c1, c2));
            loop.Append(Line.CreateBound(c2, c3));
            loop.Append(Line.CreateBound(c3, c0));

            target.Add(GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { loop }, w, szFt, opts));
        }
        catch
        {
            // Ignore degenerate geometry
        }
    }

    private static void TryAddCylinder(List<GeometryObject> target, EquipmentPrimitiveDto p, SolidOptions opts)
    {
        if (p.StartMm is null || p.EndMm is null) return;
        var a = ToFt(p.StartMm);
        var b = ToFt(p.EndMm);
        var rFt = Math.Max(0.008, UnitConverter.MmToFeet(p.RadiusMm ?? 50.0));
        TryAddCylinderRaw(target, a, b, rFt, opts);
    }

    private static void TryAddCylinderRaw(List<GeometryObject> target, XYZ a, XYZ b, double rFt, SolidOptions opts)
    {
        var vec = b - a;
        var len = vec.GetLength();
        if (len < 0.008 || rFt < 0.008) return;

        try
        {
            var w = vec.Normalize();
            OrthonormalBasis(w, out var u, out var v);

            var pPos = a + u * rFt;
            var pNeg = a - u * rFt;
            var pMid1 = a + v * rFt;
            var pMid2 = a - v * rFt;

            var loop = new CurveLoop();
            loop.Append(Arc.Create(pPos, pNeg, pMid1));
            loop.Append(Arc.Create(pNeg, pPos, pMid2));

            target.Add(GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { loop }, w, len, opts));
        }
        catch
        {
            // Ignore degenerate cylinder
        }
    }

    private static void TryAddFrustum(List<GeometryObject> target, EquipmentPrimitiveDto p, SolidOptions opts)
    {
        if (p.StartMm is null || p.EndMm is null) return;
        var a = ToFt(p.StartMm);
        var b = ToFt(p.EndMm);
        var vec = b - a;
        var len = vec.GetLength();
        var r0 = Math.Max(0.02, UnitConverter.MmToFeet(p.RadiusMm ?? 50.0));
        var r1 = Math.Max(0.02, UnitConverter.MmToFeet(p.RadiusEndMm ?? p.RadiusMm ?? 50.0));
        if (len < 0.02) return;
        if (Math.Abs(r1 - r0) < 0.01)
        {
            TryAddCylinderRaw(target, a, b, 0.5 * (r0 + r1), opts);
            return;
        }

        try
        {
            var w = vec.Normalize();
            OrthonormalBasis(w, out var u, out var v);
            var frame = new Frame(a, u, v, w);
            const double rSpine = 0.005;

            var p0 = a + u * rSpine;
            var p1 = a + u * Math.Max(rSpine + 0.01, r0);
            var p2 = b + u * Math.Max(rSpine + 0.01, r1);
            var p3 = b + u * rSpine;

            var loop = new CurveLoop();
            loop.Append(Line.CreateBound(p0, p1));
            loop.Append(Line.CreateBound(p1, p2));
            loop.Append(Line.CreateBound(p2, p3));
            loop.Append(Line.CreateBound(p3, p0));

            target.Add(GeometryCreationUtilities.CreateRevolvedGeometry(frame, new List<CurveLoop> { loop }, 0.0, 2.0 * Math.PI, opts));
        }
        catch
        {
            TryAddCylinderRaw(target, a, b, 0.5 * (r0 + r1), opts);
        }
    }

    private static void TryAddRectFrustum(List<GeometryObject> target, EquipmentPrimitiveDto p, SolidOptions opts)
    {
        if (p.StartMm is null || p.EndMm is null) return;
        var p0 = p.StartMm;
        var p1 = p.EndMm;
        double bx = Math.Max(0.02, UnitConverter.MmToFeet(p.SizeXMm ?? 100.0));
        double by = Math.Max(0.02, UnitConverter.MmToFeet(p.SizeYMm ?? 100.0));
        double tx = Math.Max(0.02, UnitConverter.MmToFeet(p.TopSizeXMm ?? p.SizeXMm ?? 100.0));
        double ty = Math.Max(0.02, UnitConverter.MmToFeet(p.TopSizeYMm ?? p.SizeYMm ?? 100.0));
        if (p1.ZMm < p0.ZMm)
        {
            (p0, p1) = (p1, p0);
            (bx, tx) = (tx, bx);
            (by, ty) = (ty, by);
        }

        double z0 = UnitConverter.MmToFeet(p0.ZMm);
        double z1 = UnitConverter.MmToFeet(p1.ZMm);
        if (z1 - z0 < 0.02) return;

        try
        {
            double yaw = UnitConverter.DegToRad(p.YawDeg);
            double cyw = Math.Cos(yaw), syw = Math.Sin(yaw);

            static CurveLoop BuildRectLoop(double cxFt, double cyFt, double zFt, double sxFt, double syFt, double c, double s)
            {
                double hx = 0.5 * sxFt, hy = 0.5 * syFt;
                var corners = new[]
                {
                    new XYZ(cxFt + (-hx * c - -hy * s), cyFt + (-hx * s + -hy * c), zFt),
                    new XYZ(cxFt + ( hx * c - -hy * s), cyFt + ( hx * s + -hy * c), zFt),
                    new XYZ(cxFt + ( hx * c -  hy * s), cyFt + ( hx * s +  hy * c), zFt),
                    new XYZ(cxFt + (-hx * c -  hy * s), cyFt + (-hx * s +  hy * c), zFt),
                };
                var loop = new CurveLoop();
                for (int i = 0; i < 4; i++)
                {
                    loop.Append(Line.CreateBound(corners[i], corners[(i + 1) % 4]));
                }
                return loop;
            }

            var botLoop = BuildRectLoop(UnitConverter.MmToFeet(p0.XMm), UnitConverter.MmToFeet(p0.YMm), z0, bx, by, cyw, syw);
            var topLoop = BuildRectLoop(UnitConverter.MmToFeet(p1.XMm), UnitConverter.MmToFeet(p1.YMm), z1, tx, ty, cyw, syw);
            var pairs = new List<VertexPair> { new(0, 0), new(1, 1), new(2, 2), new(3, 3) };
            target.Add(GeometryCreationUtilities.CreateBlendGeometry(botLoop, topLoop, pairs, opts));
        }
        catch
        {
            TryAddBox(
                target,
                new EquipmentPrimitiveDto
                {
                    Shape = "box",
                    CenterMm = new Point3DDto
                    {
                        XMm = 0.5 * (p0.XMm + p1.XMm),
                        YMm = 0.5 * (p0.YMm + p1.YMm),
                        ZMm = 0.5 * (p0.ZMm + p1.ZMm),
                    },
                    SizeXMm = 0.5 * ((p.SizeXMm ?? 100.0) + (p.TopSizeXMm ?? p.SizeXMm ?? 100.0)),
                    SizeYMm = 0.5 * ((p.SizeYMm ?? 100.0) + (p.TopSizeYMm ?? p.SizeYMm ?? 100.0)),
                    SizeZMm = Math.Abs(p1.ZMm - p0.ZMm),
                    YawDeg = p.YawDeg,
                },
                opts);
        }
    }

    private static void TryAddDome(List<GeometryObject> target, EquipmentPrimitiveDto p, SolidOptions opts)
    {
        if (p.CenterMm is null) return;
        var rFt = Math.Max(0.04, UnitConverter.MmToFeet(p.RadiusMm ?? 100.0));
        var hFt = Math.Max(0.04, UnitConverter.MmToFeet(p.HeightMm ?? 100.0));
        var az = p.AxisZ >= 0.0 ? 1.0 : -1.0;
        var ctr = ToFt(p.CenterMm);

        try
        {
            var frame = new Frame(ctr, XYZ.BasisX, XYZ.BasisY, XYZ.BasisZ);
            const double rSpine = 0.005;
            const int segs = 6;
            var pts = new List<XYZ>();
            pts.Add(ctr + XYZ.BasisX * rSpine);
            for (int i = 0; i <= segs; i++)
            {
                double t = (double)i / segs * (0.5 * Math.PI);
                double ri = Math.Max(rSpine + 0.01, rFt * Math.Cos(t));
                if (i == segs) ri = rSpine;
                double zi = az * hFt * Math.Sin(t);
                pts.Add(ctr + XYZ.BasisX * ri + XYZ.BasisZ * zi);
            }

            var loop = new CurveLoop();
            for (int i = 0; i < pts.Count - 1; i++)
            {
                if (pts[i].DistanceTo(pts[i + 1]) >= 0.004)
                {
                    loop.Append(Line.CreateBound(pts[i], pts[i + 1]));
                }
            }
            if (pts[^1].DistanceTo(pts[0]) >= 0.004)
            {
                loop.Append(Line.CreateBound(pts[^1], pts[0]));
            }
            target.Add(GeometryCreationUtilities.CreateRevolvedGeometry(frame, new List<CurveLoop> { loop }, 0.0, 2.0 * Math.PI, opts));
        }
        catch
        {
            TryAddCylinderRaw(target, ctr, ctr + XYZ.BasisZ * (az * hFt * 0.8), rFt * 0.85, opts);
        }
    }

    private static void TryAddPrismExtrusion(List<GeometryObject> target, EquipmentPrimitiveDto p, SolidOptions opts)
    {
        if (p.BasePointsMm is null || p.BasePointsMm.Count < 3 || !p.ZBottomMm.HasValue || !p.ZTopMm.HasValue) return;
        double zb = UnitConverter.MmToFeet(p.ZBottomMm.Value);
        double zt = UnitConverter.MmToFeet(p.ZTopMm.Value);
        double h = zt - zb;
        if (h < 0.02) return;

        try
        {
            var pts = p.BasePointsMm
                .Select(pt => new XYZ(UnitConverter.MmToFeet(pt.XMm), UnitConverter.MmToFeet(pt.YMm), zb))
                .ToList();
            var loop = new CurveLoop();
            for (int i = 0; i < pts.Count; i++)
            {
                var p0 = pts[i];
                var p1 = pts[(i + 1) % pts.Count];
                if (p0.DistanceTo(p1) >= 0.004)
                {
                    loop.Append(Line.CreateBound(p0, p1));
                }
            }
            target.Add(GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { loop }, XYZ.BasisZ, h, opts));
        }
        catch
        {
            // Ignore degenerate prism extrusion
        }
    }

    private static void TryAddPipeSweep(List<GeometryObject> target, EquipmentPrimitiveDto p, SolidOptions opts)
    {
        if (p.PathPointsMm is null || p.PathPointsMm.Count < 2) return;
        double rFt = Math.Max(0.012, UnitConverter.MmToFeet(p.RadiusMm ?? 30.0));
        var raw = p.PathPointsMm.Select(ToFt).ToList();
        var pts = new List<XYZ> { raw[0] };
        foreach (var pt in raw.Skip(1))
        {
            if (pt.DistanceTo(pts[^1]) >= 0.015) pts.Add(pt);
        }
        if (pts.Count < 2) return;

        double bendFt = Math.Max(rFt * 1.15, UnitConverter.MmToFeet(p.BendRadiusMm ?? (p.RadiusMm ?? 30.0) * 2.8));
        var sweepPath = new CurveLoop();
        var polyFallback = new List<XYZ> { pts[0] };
        try
        {
            XYZ curStart = pts[0];
            for (int i = 1; i < pts.Count - 1; i++)
            {
                var pa = pts[i - 1];
                var pb = pts[i];
                var pc = pts[i + 1];
                double la = pa.DistanceTo(pb);
                double lc = pb.DistanceTo(pc);
                var da = (pa - pb).Normalize();
                var dc = (pc - pb).Normalize();
                double dot = da.DotProduct(dc);
                double sinHalf = Math.Sqrt(Math.Max(0.0, 0.5 * (1.0 - dot)));
                double rb = Math.Min(bendFt, Math.Min(0.42 * la, 0.42 * lc));
                if (rb < 0.02 || Math.Abs(dot) > 0.996 || sinHalf < 0.04)
                {
                    if (curStart.DistanceTo(pb) >= 0.012)
                    {
                        sweepPath.Append(Line.CreateBound(curStart, pb));
                        polyFallback.Add(pb);
                    }
                    curStart = pb;
                    continue;
                }

                var pin = pb + da * rb;
                var pout = pb + dc * rb;
                if (curStart.DistanceTo(pin) >= 0.012)
                {
                    sweepPath.Append(Line.CreateBound(curStart, pin));
                    polyFallback.Add(pin);
                }

                var chordMid = 0.5 * (pin + pout);
                var bisect = (da + dc);
                double tanLen = rb;
                // True circular fillet midpoint from chord & corner tangent intersection pb
                var midDir = (pb - chordMid);
                if (midDir.GetLength() > 1e-5 && pin.DistanceTo(pout) >= 0.02)
                {
                    double halfChord = 0.5 * pin.DistanceTo(pout);
                    double radiusArc = halfChord / Math.Max(0.05, Math.Sqrt(Math.Max(0.0, 1.0 - sinHalf * sinHalf)));
                    double sagitta = radiusArc * (1.0 - sinHalf);
                    var arcMid = chordMid + midDir.Normalize() * Math.Min(sagitta, 0.48 * tanLen);
                    sweepPath.Append(Arc.Create(pin, pout, arcMid));
                    polyFallback.Add(arcMid);
                    polyFallback.Add(pout);
                }
                else
                {
                    sweepPath.Append(Line.CreateBound(pin, pb));
                    sweepPath.Append(Line.CreateBound(pb, pout));
                    polyFallback.Add(pb);
                    polyFallback.Add(pout);
                }
                curStart = pout;
            }

            var lastPt = pts[^1];
            if (curStart.DistanceTo(lastPt) >= 0.012)
            {
                sweepPath.Append(Line.CreateBound(curStart, lastPt));
                polyFallback.Add(lastPt);
            }

            if (sweepPath.Count() > 0)
            {
                var firstCurve = sweepPath.First();
                var p0 = firstCurve.GetEndPoint(0);
                var t0 = firstCurve.ComputeDerivatives(0.0, true).BasisX.Normalize();
                OrthonormalBasis(t0, out var u, out var v);
                var prof = new CurveLoop();
                prof.Append(Arc.Create(p0 + u * rFt, p0 - u * rFt, p0 + v * rFt));
                prof.Append(Arc.Create(p0 - u * rFt, p0 + u * rFt, p0 - v * rFt));
                target.Add(GeometryCreationUtilities.CreateSweptGeometry(sweepPath, 0, 0.0, new List<CurveLoop> { prof }, opts));
                return;
            }
        }
        catch
        {
            // Fallback to smooth segmented cylinders below
        }

        if (polyFallback.Count < 2) polyFallback = pts;
        for (int i = 0; i < polyFallback.Count - 1; i++)
        {
            TryAddCylinderRaw(target, polyFallback[i], polyFallback[i + 1], rFt, opts);
        }
    }

    private static void TryAddNozzle(List<GeometryObject> target, EquipmentNozzleDto noz, ElementId bodyMatId, ElementId flangeMatId, ElementId boltMatId)
    {
        if (noz.Direction.Count < 3) return;
        var rawDir = new XYZ(noz.Direction[0], noz.Direction[1], noz.Direction[2]);
        if (rawDir.GetLength() < 1e-6) return;
        var dir = rawDir.Normalize();

        var tip = ToFt(noz.PositionMm);
        var lenFt = Math.Max(0.1, UnitConverter.MmToFeet(noz.LengthMm > 0 ? noz.LengthMm : 180.0));
        var rPipeFt = Math.Max(0.03, UnitConverter.MmToFeet(noz.DnMm * 0.5));
        var rFlangeFt = rPipeFt + Math.Max(UnitConverter.MmToFeet(25.0), UnitConverter.MmToFeet(noz.DnMm * 0.22));
        var flgThickFt = UnitConverter.MmToFeet(24.0);

        TryAddCylinderRaw(target, tip - dir * lenFt, tip, rPipeFt, new SolidOptions(bodyMatId, ElementId.InvalidElementId));
        TryAddCylinderRaw(target, tip - dir * flgThickFt, tip, rFlangeFt, new SolidOptions(flangeMatId, ElementId.InvalidElementId));

        if (noz.DnMm >= 50.0)
        {
            var rRfFt = rPipeFt + Math.Max(UnitConverter.MmToFeet(6.0), (rFlangeFt - rPipeFt) * 0.42);
            TryAddCylinderRaw(target, tip, tip + dir * UnitConverter.MmToFeet(5.0), rRfFt, new SolidOptions(flangeMatId, ElementId.InvalidElementId));

            OrthonormalBasis(dir, out var u, out var v);
            double rBoltFt = 0.5 * (rPipeFt + rFlangeFt) + UnitConverter.MmToFeet(4.0);
            double boltRadFt = Math.Max(UnitConverter.MmToFeet(6.0), Math.Min(UnitConverter.MmToFeet(13.0), UnitConverter.MmToFeet(noz.DnMm * 0.045)));
            double boltLenFt = UnitConverter.MmToFeet(42.0);
            var boltOpts = new SolidOptions(boltMatId, ElementId.InvalidElementId);
            for (int bi = 0; bi < 8; bi++)
            {
                double ang = bi * Math.PI * 0.25;
                var bCenter = tip - dir * UnitConverter.MmToFeet(33.0) + (u * Math.Cos(ang) + v * Math.Sin(ang)) * rBoltFt;
                TryAddCylinderRaw(target, bCenter, bCenter + dir * boltLenFt, boltRadFt, boltOpts);
            }
        }
    }
}
