using Autodesk.Revit.DB;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class FloorBuilder
{
    public static List<ElementApplyResult> ApplySlabs(
        Document doc,
        IReadOnlyList<SlabDto> slabs,
        string runId,
        Dictionary<string, Level> levelMap,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();

        foreach (var dto in slabs)
        {
            if (!levelMap.TryGetValue(dto.ReferenceLevel, out var refLevel))
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "slab",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Missing reference level '{dto.ReferenceLevel}' for slab '{dto.Code}'.",
                });
                continue;
            }

            if (dto.BoundaryMm.Count < 3)
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "slab",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Slab '{dto.Code}' requires at least 3 boundary points.",
                });
                continue;
            }

            bool isRoof = IsRoofPanel(dto);
            bool isGrating = !isRoof && IsSteelGratingWalkway(dto);
            var desiredHash = isRoof
                ? $"{dto.PayloadHash}|roof_ribs_v7"
                : isGrating
                    ? $"{dto.PayloadHash}|grating_v7"
                    : dto.PayloadHash;
            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged)
                && (existingManaged.Element is Floor || existingManaged.Element is DirectShape))
            {
                var existingElem = existingManaged.Element;
                bool categoryMatches = (!isRoof || existingElem.Category?.Id.Value == (long)BuiltInCategory.OST_Roofs)
                    && (!isGrating || existingElem is DirectShape);
                if (categoryMatches && string.Equals(existingManaged.Meta.PayloadHash, desiredHash, StringComparison.Ordinal))
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "slab",
                        Status = "skipped",
                        RevitElementId = existingElem.Id.Value.ToString(),
                        RevitUniqueId = existingElem.UniqueId,
                        PayloadHash = desiredHash,
                    });
                    continue;
                }

                doc.Delete(existingElem.Id);
            }

            if (dto.ConicalSlopeDropMm.HasValue && Math.Abs(dto.ConicalSlopeDropMm.Value) > 1.0)
            {
                var cxFt = dto.BoundaryMm.Average(p => UnitConverter.MmToFeet(p.XMm));
                var cyFt = dto.BoundaryMm.Average(p => UnitConverter.MmToFeet(p.YMm));
                var rOuterFt = dto.BoundaryMm.Average(p => Math.Sqrt(Math.Pow(UnitConverter.MmToFeet(p.XMm) - cxFt, 2.0) + Math.Pow(UnitConverter.MmToFeet(p.YMm) - cyFt, 2.0)));
                var rInnerFt = 0.5;
                if (dto.OpeningLoopsMm is not null && dto.OpeningLoopsMm.Count > 0 && dto.OpeningLoopsMm[0].Count >= 3)
                {
                    rInnerFt = Math.Max(0.3, dto.OpeningLoopsMm[0].Average(p => Math.Sqrt(Math.Pow(UnitConverter.MmToFeet(p.XMm) - cxFt, 2.0) + Math.Pow(UnitConverter.MmToFeet(p.YMm) - cyFt, 2.0))));
                }
                if (rOuterFt > rInnerFt + 0.3)
                {
                    var zTopFt = refLevel.Elevation + UnitConverter.MmToFeet(dto.ZOffsetMm);
                    var dropFt = UnitConverter.MmToFeet(dto.ConicalSlopeDropMm.Value);
                    var thickFt = Math.Max(0.15, UnitConverter.MmToFeet(dto.ThicknessMm));
                    var frame = new Frame(new XYZ(cxFt, cyFt, zTopFt), XYZ.BasisX, XYZ.BasisY, XYZ.BasisZ);
                    var p0 = new XYZ(cxFt + rInnerFt, cyFt, zTopFt - dropFt - thickFt);
                    var p1 = new XYZ(cxFt + rOuterFt, cyFt, zTopFt - thickFt);
                    var p2 = new XYZ(cxFt + rOuterFt, cyFt, zTopFt);
                    var p3 = new XYZ(cxFt + rInnerFt, cyFt, zTopFt - dropFt);
                    var profileLoop = new CurveLoop();
                    profileLoop.Append(Line.CreateBound(p0, p1));
                    profileLoop.Append(Line.CreateBound(p1, p2));
                    profileLoop.Append(Line.CreateBound(p2, p3));
                    profileLoop.Append(Line.CreateBound(p3, p0));

                    var matId = MaterialHelper.EnsureMaterial(doc, dto.Material);
                    var solid = GeometryCreationUtilities.CreateRevolvedGeometry(
                        frame,
                        new List<CurveLoop> { profileLoop },
                        0.0,
                        2.0 * Math.PI,
                        new SolidOptions(matId, ElementId.InvalidElementId)
                    );
                    var ds = DirectShape.CreateElement(doc, new ElementId(BuiltInCategory.OST_Floors));
                    ds.SetShape(new GeometryObject[] { solid });
                    ds.Name = dto.Code;
                    var dsMark = ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
                    if (dsMark is not null && !dsMark.IsReadOnly)
                    {
                        dsMark.Set(dto.Code);
                    }
                    BusinessIdStorage.WriteMetadata(ds, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "slab"));
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "slab",
                        Status = managedIndex.ContainsKey(dto.BusinessId) ? "updated" : "created",
                        RevitElementId = ds.Id.Value.ToString(),
                        RevitUniqueId = ds.UniqueId,
                        PayloadHash = dto.PayloadHash,
                    });
                    continue;
                }
            }

            if (isRoof)
            {
                var roofDs = CreateRoofDirectShape(doc, dto, refLevel, out var roofErr);
                if (roofDs is null)
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "slab",
                        Status = "failed",
                        PayloadHash = desiredHash,
                        Message = roofErr ?? $"Failed to build roof panel '{dto.Code}'.",
                    });
                    continue;
                }

                BusinessIdStorage.WriteMetadata(roofDs, new StoredMetadata(dto.BusinessId, desiredHash, runId, "slab"));
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "slab",
                    Status = managedIndex.ContainsKey(dto.BusinessId) ? "updated" : "created",
                    RevitElementId = roofDs.Id.Value.ToString(),
                    RevitUniqueId = roofDs.UniqueId,
                    PayloadHash = desiredHash,
                });
                continue;
            }

            if (isGrating)
            {
                var grateDs = CreateSteelGratingWalkwayDirectShape(doc, dto, refLevel, out var grateErr);
                if (grateDs is null)
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "slab",
                        Status = "failed",
                        PayloadHash = desiredHash,
                        Message = grateErr ?? $"Failed to build steel grating '{dto.Code}'.",
                    });
                    continue;
                }

                BusinessIdStorage.WriteMetadata(grateDs, new StoredMetadata(dto.BusinessId, desiredHash, runId, "slab"));
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "slab",
                    Status = managedIndex.ContainsKey(dto.BusinessId) ? "updated" : "created",
                    RevitElementId = grateDs.Id.Value.ToString(),
                    RevitUniqueId = grateDs.UniqueId,
                    PayloadHash = desiredHash,
                });
                continue;
            }

            var loops = new List<CurveLoop> { BuildCurveLoop(dto.BoundaryMm) };
            if (dto.OpeningLoopsMm is not null)
            {
                foreach (var holePts in dto.OpeningLoopsMm)
                {
                    if (holePts.Count >= 3)
                    {
                        loops.Add(BuildCurveLoop(holePts));
                    }
                }
            }

            var floorType = EnsureFloorType(doc, dto.ThicknessMm, dto.Material);
            Line? slopeArrow = null;
            double slopeRatio = 0.0;
            if (dto.SlopeStartMm is not null
                && dto.SlopeEndMm is not null
                && dto.SlopeRatio.HasValue
                && Math.Abs(dto.SlopeRatio.Value) > 1e-6)
            {
                var sa = new XYZ(UnitConverter.MmToFeet(dto.SlopeStartMm.XMm), UnitConverter.MmToFeet(dto.SlopeStartMm.YMm), 0.0);
                var sb = new XYZ(UnitConverter.MmToFeet(dto.SlopeEndMm.XMm), UnitConverter.MmToFeet(dto.SlopeEndMm.YMm), 0.0);
                if (sa.DistanceTo(sb) > 0.1)
                {
                    slopeArrow = Line.CreateBound(sa, sb);
                    slopeRatio = dto.SlopeRatio.Value;
                }
            }

            var created = Floor.Create(doc, loops, floorType.Id, refLevel.Id, true, slopeArrow, slopeRatio);
            created.get_Parameter(BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM)?.Set(UnitConverter.MmToFeet(dto.ZOffsetMm));

            if (slopeArrow is null && dto.ConicalSlopeDropMm.HasValue && Math.Abs(dto.ConicalSlopeDropMm.Value) > 1.0)
            {
                doc.Regenerate();
                try
                {
                    var cx = dto.BoundaryMm.Average(p => UnitConverter.MmToFeet(p.XMm));
                    var cy = dto.BoundaryMm.Average(p => UnitConverter.MmToFeet(p.YMm));
                    var editor = created.GetSlabShapeEditor();
                    if (editor is not null)
                    {
                        editor.Enable();
                        doc.Regenerate();
                        var verts = new List<SlabShapeVertex>();
                        var radii = new List<double>();
                        foreach (SlabShapeVertex v in editor.SlabShapeVertices)
                        {
                            var r = Math.Sqrt(Math.Pow(v.Position.X - cx, 2.0) + Math.Pow(v.Position.Y - cy, 2.0));
                            verts.Add(v);
                            radii.Add(r);
                        }
                        if (verts.Count > 0)
                        {
                            var rMin = radii.Min();
                            var rMax = radii.Max();
                            var span = rMax - rMin;
                            if (span > 0.5)
                            {
                                var dropFt = UnitConverter.MmToFeet(dto.ConicalSlopeDropMm.Value);
                                for (int i = 0; i < verts.Count; i++)
                                {
                                    var t = Math.Clamp((rMax - radii[i]) / span, 0.0, 1.0);
                                    if (t > 1e-4)
                                    {
                                        editor.ModifySubElement(verts[i], -dropFt * t);
                                    }
                                }
                            }
                        }
                    }
                }
                catch
                {
                    // Keep base slab intact if shape editing hits geometry tolerance
                }
            }

            var mark = created.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
            if (mark is not null && !mark.IsReadOnly)
            {
                mark.Set(dto.Code);
            }

            BusinessIdStorage.WriteMetadata(created, new StoredMetadata(dto.BusinessId, dto.PayloadHash, runId, "slab"));
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "slab",
                Status = managedIndex.ContainsKey(dto.BusinessId) ? "updated" : "created",
                RevitElementId = created.Id.Value.ToString(),
                RevitUniqueId = created.UniqueId,
                PayloadHash = dto.PayloadHash,
            });
        }

        return results;
    }

    private static CurveLoop BuildCurveLoop(IReadOnlyList<Point2DDto> pts)
    {
        var loop = new CurveLoop();
        for (int i = 0; i < pts.Count; i++)
        {
            var a = pts[i];
            var b = pts[(i + 1) % pts.Count];
            var p0 = new XYZ(UnitConverter.MmToFeet(a.XMm), UnitConverter.MmToFeet(a.YMm), 0.0);
            var p1 = new XYZ(UnitConverter.MmToFeet(b.XMm), UnitConverter.MmToFeet(b.YMm), 0.0);
            if (p0.DistanceTo(p1) > 0.005)
            {
                loop.Append(Line.CreateBound(p0, p1));
            }
        }
        return loop;
    }

    private static FloorType EnsureFloorType(Document doc, double thicknessMm, string? materialTag)
    {
        var matKey = MaterialHelper.SanitizeTag(materialTag);
        var typeName = $"BimAI_Slab_{matKey}_{(int)Math.Round(thicknessMm)}";
        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(FloorType))
            .Cast<FloorType>()
            .FirstOrDefault(f => string.Equals(f.Name, typeName, StringComparison.OrdinalIgnoreCase));
        if (existing is not null)
        {
            return existing;
        }

        var baseType = new FilteredElementCollector(doc)
            .OfClass(typeof(FloorType))
            .Cast<FloorType>()
            .FirstOrDefault(f => f.IsFoundationSlab == false && f.GetCompoundStructure() is not null)
            ?? new FilteredElementCollector(doc).OfClass(typeof(FloorType)).Cast<FloorType>().First();

        var dup = (FloorType)baseType.Duplicate(typeName);
        var matId = MaterialHelper.EnsureMaterial(doc, materialTag);
        var cs = CompoundStructure.CreateSingleLayerCompoundStructure(
            MaterialFunctionAssignment.Structure,
            UnitConverter.MmToFeet(thicknessMm),
            matId
        );
        cs.EndCap = EndCapCondition.NoEndCap;
        dup.SetCompoundStructure(cs);
        doc.Regenerate();
        return dup;
    }

    private static bool IsSteelGratingWalkway(SlabDto dto) =>
        dto.Code.Equals("ZLT_STEEL_WALK_14.4", StringComparison.OrdinalIgnoreCase)
        || (dto.Code.StartsWith("ZLT_STEEL_WALK", StringComparison.OrdinalIgnoreCase)
            && string.Equals(dto.Material, "STEEL_GRATING", StringComparison.OrdinalIgnoreCase));

    private static bool IsRoofPanel(SlabDto dto) =>
        string.Equals(dto.Material, "CLADDING_ROOF", StringComparison.OrdinalIgnoreCase)
        || string.Equals(dto.Material, "CLADDING_WALL", StringComparison.OrdinalIgnoreCase)
        || dto.Code.StartsWith("ROOF_", StringComparison.OrdinalIgnoreCase)
        || dto.Code.StartsWith("W14_CLAD_TOP_", StringComparison.OrdinalIgnoreCase)
        || dto.Code.StartsWith("YP1_", StringComparison.OrdinalIgnoreCase)
        || dto.Code.StartsWith("LJ_ROOF_", StringComparison.OrdinalIgnoreCase);

    private static DirectShape? CreateRoofDirectShape(Document doc, SlabDto dto, Level refLevel, out string? error)
    {
        error = null;
        try
        {
            double zBaseFt = refLevel.Elevation + UnitConverter.MmToFeet(dto.ZOffsetMm);
            double sxFt = 0.0, syFt = 0.0, ux = 1.0, uy = 0.0, sr = 0.0;
            if (dto.SlopeStartMm is not null
                && dto.SlopeEndMm is not null
                && dto.SlopeRatio.HasValue
                && Math.Abs(dto.SlopeRatio.Value) > 1e-6)
            {
                sxFt = UnitConverter.MmToFeet(dto.SlopeStartMm.XMm);
                syFt = UnitConverter.MmToFeet(dto.SlopeStartMm.YMm);
                double dx = UnitConverter.MmToFeet(dto.SlopeEndMm.XMm) - sxFt;
                double dy = UnitConverter.MmToFeet(dto.SlopeEndMm.YMm) - syFt;
                double len = Math.Sqrt(dx * dx + dy * dy);
                if (len > 1e-4)
                {
                    ux = dx / len;
                    uy = dy / len;
                    sr = dto.SlopeRatio.Value;
                }
            }

            double TopZ(double xFt, double yFt) => zBaseFt + ((xFt - sxFt) * ux + (yFt - syFt) * uy) * sr;

            CurveLoop? BuildSlopedLoop(IReadOnlyList<Point2DDto> pts)
            {
                var pts3d = new List<XYZ>(pts.Count);
                foreach (var p in pts)
                {
                    double x = UnitConverter.MmToFeet(p.XMm);
                    double y = UnitConverter.MmToFeet(p.YMm);
                    var candidate = new XYZ(x, y, TopZ(x, y));
                    if (pts3d.Count == 0 || candidate.DistanceTo(pts3d[^1]) > 0.005)
                    {
                        pts3d.Add(candidate);
                    }
                }
                if (pts3d.Count >= 2 && pts3d[^1].DistanceTo(pts3d[0]) <= 0.005)
                {
                    pts3d.RemoveAt(pts3d.Count - 1);
                }
                if (pts3d.Count < 3)
                {
                    return null;
                }
                var loop = new CurveLoop();
                for (int i = 0; i < pts3d.Count; i++)
                {
                    loop.Append(Line.CreateBound(pts3d[i], pts3d[(i + 1) % pts3d.Count]));
                }
                return loop;
            }

            var outer = BuildSlopedLoop(dto.BoundaryMm);
            if (outer is null)
            {
                error = $"Roof '{dto.Code}' degenerate boundary.";
                return null;
            }

            var roofLoops = new List<CurveLoop> { outer };
            if (dto.OpeningLoopsMm is not null)
            {
                foreach (var holePts in dto.OpeningLoopsMm)
                {
                    if (holePts.Count >= 3)
                    {
                        var hole = BuildSlopedLoop(holePts);
                        if (hole is not null)
                        {
                            roofLoops.Add(hole);
                        }
                    }
                }
            }

            var normal = new XYZ(-ux * sr, -uy * sr, 1.0).Normalize();
            double thickFt = Math.Max(0.05, UnitConverter.MmToFeet(dto.ThicknessMm));
            var matId = MaterialHelper.EnsureMaterial(doc, dto.Material);
            var opts = new SolidOptions(matId, ElementId.InvalidElementId);

            Solid solid;
            try
            {
                solid = GeometryCreationUtilities.CreateExtrusionGeometry(roofLoops, -normal, thickFt, opts);
            }
            catch when (roofLoops.Count > 1)
            {
                solid = GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { outer }, -normal, thickFt, opts);
            }

            var solids = new List<GeometryObject> { solid };

            // Standing-seam 35mm-tall x 45mm-wide reinforcing ribs along roof slope direction every 600mm
            try
            {
                double ribPitchFt = UnitConverter.MmToFeet(600.0);
                double ribHalfW = UnitConverter.MmToFeet(22.5);
                double ribHeightFt = UnitConverter.MmToFeet(35.0);
                double minLenFt = UnitConverter.MmToFeet(300.0);
                double vx = -uy, vy = ux;

                var uvPts = dto.BoundaryMm
                    .Select(p =>
                    {
                        double x = UnitConverter.MmToFeet(p.XMm) - sxFt;
                        double y = UnitConverter.MmToFeet(p.YMm) - syFt;
                        return (u: x * ux + y * uy, v: x * vx + y * vy);
                    })
                    .ToList();

                if (uvPts.Count >= 3)
                {
                    double vMin = uvPts.Min(pt => pt.v);
                    double vMax = uvPts.Max(pt => pt.v);
                    double vCur = vMin + UnitConverter.MmToFeet(300.0);
                    int ribsAdded = 0;

                    while (vCur <= vMax - UnitConverter.MmToFeet(300.0) && ribsAdded < 120)
                    {
                        var hitsU = new List<double>();
                        for (int i = 0; i < uvPts.Count; i++)
                        {
                            var a = uvPts[i];
                            var b = uvPts[(i + 1) % uvPts.Count];
                            if ((a.v <= vCur && b.v > vCur) || (b.v <= vCur && a.v > vCur))
                            {
                                double t = (vCur - a.v) / (b.v - a.v);
                                hitsU.Add(a.u + t * (b.u - a.u));
                            }
                        }
                        hitsU.Sort();

                        for (int k = 0; k + 1 < hitsU.Count && ribsAdded < 120; k += 2)
                        {
                            double u0 = hitsU[k] + 0.08;
                            double u1 = hitsU[k + 1] - 0.08;
                            if (u1 - u0 < minLenFt) continue;

                            XYZ PtAt(double uVal, double vVal)
                            {
                                double x = sxFt + uVal * ux + vVal * vx;
                                double y = syFt + uVal * uy + vVal * vy;
                                return new XYZ(x, y, TopZ(x, y) - 0.005);
                            }

                            try
                            {
                                var pA = PtAt(u0, vCur - ribHalfW);
                                var pB = PtAt(u1, vCur - ribHalfW);
                                var pC = PtAt(u1, vCur + ribHalfW);
                                var pD = PtAt(u0, vCur + ribHalfW);
                                var rLoop = new CurveLoop();
                                rLoop.Append(Line.CreateBound(pA, pB));
                                rLoop.Append(Line.CreateBound(pB, pC));
                                rLoop.Append(Line.CreateBound(pC, pD));
                                rLoop.Append(Line.CreateBound(pD, pA));
                                solids.Add(GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { rLoop }, normal, ribHeightFt + 0.005, opts));
                                ribsAdded++;
                            }
                            catch
                            {
                                // Skip malformed rib strip cleanly
                            }
                        }

                        vCur += ribPitchFt;
                    }
                }
            }
            catch
            {
                // Keep roof base solid intact
            }

            var ds = DirectShape.CreateElement(doc, new ElementId(BuiltInCategory.OST_Roofs));
            ds.SetShape(solids);
            ds.Name = dto.Code;
            var mark = ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
            if (mark is not null && !mark.IsReadOnly)
            {
                mark.Set(dto.Code);
            }
            return ds;
        }
        catch (Exception ex)
        {
            error = ex.Message;
            return null;
        }
    }

    private static DirectShape? CreateSteelGratingWalkwayDirectShape(Document doc, SlabDto dto, Level refLevel, out string? error)
    {
        error = null;
        try
        {
            double zTopFt = refLevel.Elevation + UnitConverter.MmToFeet(dto.ZOffsetMm);
            double barH = UnitConverter.MmToFeet(Math.Max(30.0, dto.ThicknessMm > 1.0 ? dto.ThicknessMm : 40.0));
            double zBotFt = zTopFt - barH;
            double barT = UnitConverter.MmToFeet(10.0);
            double edgeT = UnitConverter.MmToFeet(16.0);
            var matId = MaterialHelper.EnsureMaterial(doc, dto.Material);
            var opts = new SolidOptions(matId, ElementId.InvalidElementId);

            var poly = dto.BoundaryMm.Select(p => (x: p.XMm, y: p.YMm)).ToList();
            if (poly.Count < 3)
            {
                error = $"Steel grating '{dto.Code}' degenerate boundary.";
                return null;
            }

            static bool PtInPoly(double px, double py, IReadOnlyList<(double x, double y)> ring)
            {
                bool inside = false;
                for (int i = 0, j = ring.Count - 1; i < ring.Count; j = i++)
                {
                    double xi = ring[i].x, yi = ring[i].y;
                    double xj = ring[j].x, yj = ring[j].y;
                    if (((yi > py) != (yj > py)) && (px < (xj - xi) * (py - yi) / ((yj - yi) + 1e-12) + xi))
                    {
                        inside = !inside;
                    }
                }
                return inside;
            }

            bool PointOnWalkway(double pxMm, double pyMm)
            {
                if (!PtInPoly(pxMm, pyMm, poly)) return false;
                if (dto.OpeningLoopsMm is not null)
                {
                    foreach (var hole in dto.OpeningLoopsMm)
                    {
                        if (hole.Count >= 3 && PtInPoly(pxMm, pyMm, hole.Select(p => (p.XMm, p.YMm)).ToList()))
                        {
                            return false;
                        }
                    }
                }
                return true;
            }

            var solids = new List<GeometryObject>();
            void AddBarSeg(double x0Mm, double y0Mm, double x1Mm, double y1Mm, double widthMm)
            {
                double dx = x1Mm - x0Mm, dy = y1Mm - y0Mm;
                double len = Math.Sqrt(dx * dx + dy * dy);
                if (len < 30.0) return;
                double halfW = UnitConverter.MmToFeet(0.5 * widthMm);
                var p0 = new XYZ(UnitConverter.MmToFeet(x0Mm), UnitConverter.MmToFeet(y0Mm), zBotFt);
                var p1 = new XYZ(UnitConverter.MmToFeet(x1Mm), UnitConverter.MmToFeet(y1Mm), zBotFt);
                var dir = (p1 - p0).Normalize();
                var nrm = new XYZ(-dir.Y, dir.X, 0.0);
                try
                {
                    var lp = new CurveLoop();
                    lp.Append(Line.CreateBound(p0 - nrm * halfW, p1 - nrm * halfW));
                    lp.Append(Line.CreateBound(p1 - nrm * halfW, p1 + nrm * halfW));
                    lp.Append(Line.CreateBound(p1 + nrm * halfW, p0 + nrm * halfW));
                    lp.Append(Line.CreateBound(p0 + nrm * halfW, p0 - nrm * halfW));
                    solids.Add(GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { lp }, XYZ.BasisZ, barH, opts));
                }
                catch
                {
                    // Skip degenerate bar cleanly
                }
            }

            // 1. Perimeter edge kick bands along outer boundary
            for (int i = 0; i < poly.Count; i++)
            {
                var a = poly[i];
                var b = poly[(i + 1) % poly.Count];
                AddBarSeg(a.x, a.y, b.x, b.y, 16.0);
            }

            // 2. Curved North arc grating (tcx=49695, tcy=48500, R=10450..12950)
            const double tcx = 49695.0, tcy = 48500.0;
            const double dyJunc = 48500.0 - 12950.0 * 0.7313537; // ~39029mm where straight flanks meet arc
            for (double angDeg = -50.0; angDeg <= 230.0; angDeg += 3.0)
            {
                double rad = angDeg * Math.PI / 180.0;
                double c = Math.Cos(rad), s = Math.Sin(rad);
                double rx0 = tcx + 10480.0 * c, ry0 = tcy + 10480.0 * s;
                double rx1 = tcx + 12920.0 * c, ry1 = tcy + 12920.0 * s;
                if (PointOnWalkway(0.5 * (rx0 + rx1), 0.5 * (ry0 + ry1)))
                {
                    AddBarSeg(rx0, ry0, rx1, ry1, 10.0);
                }
            }
            for (double rMm = 10700.0; rMm <= 12750.0; rMm += 260.0)
            {
                for (double angDeg = -50.0; angDeg < 230.0; angDeg += 4.0)
                {
                    double a0 = angDeg * Math.PI / 180.0;
                    double a1 = (angDeg + 4.0) * Math.PI / 180.0;
                    double x0 = tcx + rMm * Math.Cos(a0), y0 = tcy + rMm * Math.Sin(a0);
                    double x1 = tcx + rMm * Math.Cos(a1), y1 = tcy + rMm * Math.Sin(a1);
                    if (PointOnWalkway(0.5 * (x0 + x1), 0.5 * (y0 + y1)))
                    {
                        AddBarSeg(x0, y0, x1, y1, 8.0);
                    }
                }
            }

            // 3. West & East straight flanks (Y=33750..dyJunc)
            double yMin = poly.Min(p => p.y);
            foreach (var (fx0, fx1) in new[] { (36760.0, 39230.0), (60160.0, 62630.0) })
            {
                for (double xMm = fx0 + 180.0; xMm <= fx1 - 150.0; xMm += 260.0)
                {
                    if (PointOnWalkway(xMm, 0.5 * (yMin + dyJunc)))
                    {
                        AddBarSeg(xMm, yMin + 30.0, xMm, dyJunc, 10.0);
                    }
                }
                for (double yMm = yMin + 250.0; yMm <= dyJunc - 100.0; yMm += 260.0)
                {
                    if (PointOnWalkway(0.5 * (fx0 + fx1), yMm))
                    {
                        AddBarSeg(fx0, yMm, fx1, yMm, 8.0);
                    }
                }
            }

            if (solids.Count == 0)
            {
                error = $"Steel grating '{dto.Code}' produced no bar geometry.";
                return null;
            }

            var ds = DirectShape.CreateElement(doc, new ElementId(BuiltInCategory.OST_Floors));
            ds.SetShape(solids);
            ds.Name = dto.Code;
            var mark = ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
            if (mark is not null && !mark.IsReadOnly)
            {
                mark.Set(dto.Code);
            }
            return ds;
        }
        catch (Exception ex)
        {
            error = ex.Message;
            return null;
        }
    }
}
