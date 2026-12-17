using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class SteelConnectionBuilder
{
    private const string ConnVersionTag = "v11";

    private const string RfaBasePlate = @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Structural Connections\Steel\M_Column Base Plate with Anchors.rfa";
    private const string RfaDoubleAngle = @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Structural Connections\Steel\M_Double Angle Connection-Bolt_Weld.rfa";
    private const string RfaGussetPlate = @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Structural Connections\Steel\M_Gusset Plate-Rectangular.rfa";

    public static List<ElementApplyResult> ApplyConnections(
        Document doc,
        IReadOnlyList<ColumnDto> columns,
        IReadOnlyList<BeamDto> beams,
        string runId,
        Dictionary<string, Level> levelMap,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();
        if (columns.Count == 0 && beams.Count == 0)
        {
            return results;
        }

        var connMatId = MaterialHelper.EnsureMaterial(doc, "STEEL_CONN");
        var boltMatId = MaterialHelper.EnsureMaterial(doc, "EQUIP_BOLT");
        var galvMatId = MaterialHelper.EnsureMaterial(doc, "PURLIN_GALV");
        var connOpts = new SolidOptions(connMatId, ElementId.InvalidElementId);
        var boltOpts = new SolidOptions(boltMatId, ElementId.InvalidElementId);
        var galvOpts = new SolidOptions(galvMatId, ElementId.InvalidElementId);

        var basePlateSym = TryLoadSymbol(doc, RfaBasePlate, "Base Plate");
        var dblAngleSym = TryLoadSymbol(doc, RfaDoubleAngle, "Double Angle");
        var gussetSym = TryLoadSymbol(doc, RfaGussetPlate, "Gusset Plate");
        var verifiedZeroSyms = new HashSet<ElementId>();
        var verifiedElevatedSyms = new HashSet<ElementId>();
        var rejectedSyms = new HashSet<ElementId>();
        var rejectedElevatedSyms = new HashSet<ElementId>();

        var steelColNodes = new List<(string Code, double XMm, double YMm, double TopZMm, double AngleDeg)>();

        // 1. Column Base Plates with Anchors for all steel columns
        foreach (var col in columns)
        {
            if (!IsSteelMaterial(col.Material, col.Section.Shape, col.Code))
            {
                continue;
            }
            if (!levelMap.TryGetValue(col.BaseLevel, out var baseLevel))
            {
                continue;
            }

            double baseZFt = baseLevel.Elevation + UnitConverter.MmToFeet(col.BaseOffsetMm);
            double xFt = UnitConverter.MmToFeet(col.CenterMm.XMm);
            double yFt = UnitConverter.MmToFeet(col.CenterMm.YMm);
            double colW = col.Section.WidthMm ?? 250.0;
            double colD = col.Section.DepthMm ?? colW;

            if (levelMap.TryGetValue(col.TopLevel, out var topLevel))
            {
                double topZMm = UnitConverter.FeetToMm(topLevel.Elevation) + col.TopOffsetMm;
                steelColNodes.Add((col.Code, col.CenterMm.XMm, col.CenterMm.YMm, topZMm, col.RotationDeg));
            }

            var bid = $"conn_base_{col.BusinessId}";
            var hash = $"bp_{col.PayloadHash}_{ConnVersionTag}";
            if (SkipIfCurrent(doc, bid, hash, "connection", managedIndex, results))
            {
                continue;
            }

            try
            {
                var pt = new XYZ(xFt, yFt, baseZFt);
                var placed = TryPlaceFamilyAt(doc, basePlateSym, pt, baseLevel, col.RotationDeg, $"BP_{col.Code}", bid, hash, runId, managedIndex, results, verifiedZeroSyms, verifiedElevatedSyms, rejectedSyms, rejectedElevatedSyms);
                if (placed) continue;

                double plateW = Math.Max(colW + 140.0, 320.0);
                double plateD = Math.Max(colD + 140.0, 320.0);
                var solids = BuildBasePlateSolids(xFt, yFt, baseZFt, plateW, plateD, col.RotationDeg, connOpts, boltOpts);
                CreateConnDirectShape(doc, $"BP_{col.Code}", bid, hash, runId, solids, managedIndex, results);
            }
            catch
            {
                // Skip individual node failure cleanly
            }
        }

        // Group beams by category for rafters (haunch/ridge), bracing (gussets), secondary (double-angle), purlins (cleats)
        var rafters = new List<(BeamDto Dto, double Z0Mm, double Z1Mm, Level RefLevel)>();
        var bracingBeams = new List<(BeamDto Dto, double Z0Mm, double Z1Mm, Level RefLevel)>();
        var secondaryBeams = new List<(BeamDto Dto, double Z0Mm, double Z1Mm, Level RefLevel)>();
        var purlins = new List<(BeamDto Dto, double Z0Mm, double Z1Mm, Level RefLevel)>();

        foreach (var bm in beams)
        {
            if (!IsSteelMaterial(bm.Material, bm.Section.Shape, bm.Code))
            {
                continue;
            }
            if (!levelMap.TryGetValue(bm.ReferenceLevel, out var refLvl))
            {
                continue;
            }

            double refZMm = UnitConverter.FeetToMm(refLvl.Elevation);
            double z0 = refZMm + bm.ZOffsetMm;
            double z1 = refZMm + (bm.EndZOffsetMm ?? bm.ZOffsetMm);
            var codeUp = bm.Code.ToUpperInvariant();

            if (string.Equals(bm.Material, "PURLIN_GALV", StringComparison.OrdinalIgnoreCase)
                || codeUp.StartsWith("WXL") || codeUp.StartsWith("QXL")
                || codeUp.Contains("_LT") || codeUp.Contains("GIRT"))
            {
                purlins.Add((bm, z0, z1, refLvl));
            }
            else if (string.Equals(bm.Material, "BRACING_STEEL", StringComparison.OrdinalIgnoreCase)
                || codeUp.StartsWith("ZC") || codeUp.StartsWith("SC")
                || codeUp.StartsWith("YC") || codeUp.StartsWith("CC")
                || codeUp.Contains("BRACE") || codeUp.Contains("_ZC"))
            {
                bracingBeams.Add((bm, z0, z1, refLvl));
            }
            else if (codeUp.StartsWith("GL") && Math.Abs(z1 - z0) > 100.0
                || codeUp.Contains("RAFTER")
                || Math.Abs(z1 - z0) > 250.0 && Hypot(bm.EndMm.XMm - bm.StartMm.XMm, bm.EndMm.YMm - bm.StartMm.YMm) > 3500.0)
            {
                rafters.Add((bm, z0, z1, refLvl));
            }
            else
            {
                secondaryBeams.Add((bm, z0, z1, refLvl));
            }
        }

        // 2. Bracing gusset plates (M_Gusset Plate-Rectangular.rfa or precision bolted gusset)
        foreach (var (bm, z0Mm, z1Mm, refLvl) in bracingBeams)
        {
            double dx = bm.EndMm.XMm - bm.StartMm.XMm;
            double dy = bm.EndMm.YMm - bm.StartMm.YMm;
            double angleDeg = Math.Atan2(dy, dx) * 180.0 / Math.PI;
            foreach (var (endIdx, xMm, yMm, zMm) in new[] { (0, bm.StartMm.XMm, bm.StartMm.YMm, z0Mm), (1, bm.EndMm.XMm, bm.EndMm.YMm, z1Mm) })
            {
                var bid = $"conn_gusset_{bm.BusinessId}_{endIdx}";
                var hash = $"gp_{bm.PayloadHash}_{ConnVersionTag}";
                if (SkipIfCurrent(doc, bid, hash, "connection", managedIndex, results)) continue;

                try
                {
                    double depthMm = bm.Section.DepthMm ?? 220.0;
                    var pt = new XYZ(UnitConverter.MmToFeet(xMm), UnitConverter.MmToFeet(yMm), UnitConverter.MmToFeet(zMm - 0.45 * depthMm));
                    if (TryPlaceFamilyAt(doc, gussetSym, pt, refLvl, angleDeg, $"GP_{bm.Code}_{endIdx}", bid, hash, runId, managedIndex, results, verifiedZeroSyms, verifiedElevatedSyms, rejectedSyms, rejectedElevatedSyms))
                    {
                        continue;
                    }
                    var solids = BuildGussetSolids(pt, dx, dy, z1Mm - z0Mm, connOpts, boltOpts);
                    CreateConnDirectShape(doc, $"GP_{bm.Code}_{endIdx}", bid, hash, runId, solids, managedIndex, results);
                }
                catch { }
            }
        }

        // 3. Double-Angle bolted/welded connections on structural steel beams (XL, GL, LJ_SB, DK_G, ZLT_144_B, ZLT_EQ_A10108_B)
        foreach (var (bm, z0Mm, z1Mm, refLvl) in secondaryBeams)
        {
            double len2d = Hypot(bm.EndMm.XMm - bm.StartMm.XMm, bm.EndMm.YMm - bm.StartMm.YMm);
            if (len2d < 400.0) continue;
            double angleDeg = Math.Atan2(bm.EndMm.YMm - bm.StartMm.YMm, bm.EndMm.XMm - bm.StartMm.XMm) * 180.0 / Math.PI;
            double depthMm = bm.Section.DepthMm ?? 300.0;

            foreach (var (endIdx, xMm, yMm, zMm) in new[] { (0, bm.StartMm.XMm, bm.StartMm.YMm, z0Mm), (1, bm.EndMm.XMm, bm.EndMm.YMm, z1Mm) })
            {
                var bid = $"conn_dblang_{bm.BusinessId}_{endIdx}";
                var hash = $"da_{bm.PayloadHash}_{ConnVersionTag}";
                if (SkipIfCurrent(doc, bid, hash, "connection", managedIndex, results)) continue;

                try
                {
                    var ptWeb = new XYZ(UnitConverter.MmToFeet(xMm), UnitConverter.MmToFeet(yMm), UnitConverter.MmToFeet(zMm - 0.45 * depthMm));
                    if (TryPlaceFamilyAt(doc, dblAngleSym, ptWeb, refLvl, angleDeg, $"DA_{bm.Code}_{endIdx}", bid, hash, runId, managedIndex, results, verifiedZeroSyms, verifiedElevatedSyms, rejectedSyms, rejectedElevatedSyms))
                    {
                        continue;
                    }
                    var ptTop = new XYZ(UnitConverter.MmToFeet(xMm), UnitConverter.MmToFeet(yMm), UnitConverter.MmToFeet(zMm));
                    var solids = BuildDoubleAngleSolids(ptTop, angleDeg, depthMm, connOpts, boltOpts);
                    CreateConnDirectShape(doc, $"DA_{bm.Code}_{endIdx}", bid, hash, runId, solids, managedIndex, results);
                }
                catch { }
            }
        }

        // 4. Portal Frame Eave Haunches & Ridge Apex Bolted Splice Plates
        foreach (var (bm, z0Mm, z1Mm, _) in rafters)
        {
            double len2d = Hypot(bm.EndMm.XMm - bm.StartMm.XMm, bm.EndMm.YMm - bm.StartMm.YMm);
            if (len2d < 500.0) continue;
            double angleDeg = Math.Atan2(bm.EndMm.YMm - bm.StartMm.YMm, bm.EndMm.XMm - bm.StartMm.XMm) * 180.0 / Math.PI;
            double depthMm = Math.Max(350.0, bm.Section.DepthMm ?? 550.0);

            foreach (var (endIdx, xMm, yMm, zMm, inDirSign) in new[] {
                (0, bm.StartMm.XMm, bm.StartMm.YMm, z0Mm, 1.0),
                (1, bm.EndMm.XMm, bm.EndMm.YMm, z1Mm, -1.0)
            })
            {
                bool atColumn = steelColNodes.Any(c =>
                    Hypot(c.XMm - xMm, c.YMm - yMm) < 600.0 && Math.Abs(c.TopZMm - zMm) < 650.0);
                bool atApex = zMm >= Math.Max(z0Mm, z1Mm) - 30.0
                    && Math.Abs(z1Mm - z0Mm) > 150.0;

                if (!atColumn && !atApex) continue;

                var bid = $"conn_portal_{bm.BusinessId}_{endIdx}";
                var hash = $"ptl_{bm.PayloadHash}_{ConnVersionTag}";
                if (SkipIfCurrent(doc, bid, hash, "connection", managedIndex, results)) continue;

                try
                {
                    var solids = atColumn
                        ? BuildEaveHaunchSolids(xMm, yMm, zMm, bm.EndMm.XMm - bm.StartMm.XMm, bm.EndMm.YMm - bm.StartMm.YMm, inDirSign, depthMm, connOpts, boltOpts)
                        : BuildRidgeSpliceSolids(xMm, yMm, zMm, angleDeg, depthMm, connOpts, boltOpts);
                    var label = atColumn ? $"HAUNCH_{bm.Code}_{endIdx}" : $"RIDGE_{bm.Code}_{endIdx}";
                    CreateConnDirectShape(doc, label, bid, hash, runId, solids, managedIndex, results);
                }
                catch { }
            }
        }

        // 5. Batched Purlin & Girt Galvanized Cleats (groups of 40 beams so Revit stays fast)
        const int batchSize = 40;
        for (int bIdx = 0; bIdx < purlins.Count; bIdx += batchSize)
        {
            var chunk = purlins.Skip(bIdx).Take(batchSize).ToList();
            var bid = $"conn_purlin_cleats_batch_{bIdx / batchSize}";
            var hash = $"pc_{chunk.Count}_{string.Join(",", chunk.Select(c => c.Dto.Code))}_{ConnVersionTag}";
            if (SkipIfCurrent(doc, bid, hash, "connection", managedIndex, results)) continue;

            var solids = new List<GeometryObject>();
            foreach (var (bm, z0Mm, z1Mm, _) in chunk)
            {
                double len = Hypot(bm.EndMm.XMm - bm.StartMm.XMm, bm.EndMm.YMm - bm.StartMm.YMm);
                if (len < 300.0) continue;
                double angleDeg = Math.Atan2(bm.EndMm.YMm - bm.StartMm.YMm, bm.EndMm.XMm - bm.StartMm.XMm) * 180.0 / Math.PI;
                for (double t = 0.05; t <= 0.96; t += 0.45)
                {
                    double px = bm.StartMm.XMm + t * (bm.EndMm.XMm - bm.StartMm.XMm);
                    double py = bm.StartMm.YMm + t * (bm.EndMm.YMm - bm.StartMm.YMm);
                    double pz = z0Mm + t * (z1Mm - z0Mm);
                    try
                    {
                        solids.Add(MakeOrientedBox(
                            new XYZ(UnitConverter.MmToFeet(px), UnitConverter.MmToFeet(py), UnitConverter.MmToFeet(pz - 85.0)),
                            UnitConverter.MmToFeet(110.0), UnitConverter.MmToFeet(140.0), UnitConverter.MmToFeet(140.0),
                            angleDeg, galvOpts));
                        solids.Add(MakeOrientedBox(
                            new XYZ(UnitConverter.MmToFeet(px), UnitConverter.MmToFeet(py), UnitConverter.MmToFeet(pz - 25.0)),
                            UnitConverter.MmToFeet(32.0), UnitConverter.MmToFeet(160.0), UnitConverter.MmToFeet(28.0),
                            angleDeg, boltOpts));
                    }
                    catch { }
                }
            }
            if (solids.Count > 0)
            {
                CreateConnDirectShape(doc, $"CLEATS_{bIdx / batchSize}", bid, hash, runId, solids, managedIndex, results);
            }
        }

        return results;
    }

    private static double Hypot(double dx, double dy) => Math.Sqrt(dx * dx + dy * dy);

    private static bool IsSteelMaterial(string? mat, string? shape, string code)
    {
        var m = (mat ?? "").Trim().ToUpperInvariant();
        if (m is "C15" or "C20" or "C25" or "C30" or "C35" or "C40" or "MASONRY" or "STAIR_C30" or "SCRAPER_TRAY")
        {
            return false;
        }
        if (m is "Q355B" or "Q355" or "Q235B" or "Q235" or "STEEL" or "BRACING_STEEL" or "PURLIN_GALV" or "STEEL_CONN")
        {
            return true;
        }
        var s = (shape ?? "").ToUpperInvariant();
        var c = code.ToUpperInvariant();
        return s.Contains('H') || s.Contains("BOX") || s.Contains('C') || s.Contains('I')
            || c.StartsWith("GJ") || c.StartsWith("GL") || c.StartsWith("XL")
            || c.StartsWith("WXL") || c.StartsWith("QXL") || c.StartsWith("LJ_S");
    }

    private static FamilySymbol? TryLoadSymbol(Document doc, string rfaPath, string matchName)
    {
        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(BuiltInCategory.OST_StructConnections)
            .Cast<FamilySymbol>()
            .FirstOrDefault(s => s.FamilyName.Contains(matchName, StringComparison.OrdinalIgnoreCase));
        if (existing is not null)
        {
            if (!existing.IsActive) existing.Activate();
            return existing;
        }

        if (!File.Exists(rfaPath))
        {
            return null;
        }

        try
        {
            if (doc.LoadFamily(rfaPath, out var fam) && fam is not null)
            {
                var firstId = fam.GetFamilySymbolIds().FirstOrDefault();
                if (firstId is not null && firstId != ElementId.InvalidElementId && doc.GetElement(firstId) is FamilySymbol sym)
                {
                    if (!sym.IsActive) sym.Activate();
                    doc.Regenerate();
                    return sym;
                }
            }
        }
        catch
        {
            return null;
        }

        return null;
    }

    private static bool TryPlaceFamilyAt(
        Document doc,
        FamilySymbol? sym,
        XYZ ptFt,
        Level level,
        double yawDeg,
        string markText,
        string bid,
        string hash,
        string runId,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex,
        List<ElementApplyResult> results,
        HashSet<ElementId> verifiedZeroSyms,
        HashSet<ElementId> verifiedElevatedSyms,
        HashSet<ElementId> rejectedSyms,
        HashSet<ElementId> rejectedElevatedSyms)
    {
        if (sym is null || rejectedSyms.Contains(sym.Id)) return false;
        double localZFt = ptFt.Z - level.Elevation;
        bool isElevated = Math.Abs(ptFt.Z) >= 0.05;
        if (isElevated && rejectedElevatedSyms.Contains(sym.Id)) return false;

        try
        {
            if (!sym.IsActive) sym.Activate();
            var localPt = new XYZ(ptFt.X, ptFt.Y, localZFt);
            var inst = doc.Create.NewFamilyInstance(localPt, sym, level, StructuralType.NonStructural);
            var elevParam = inst.get_Parameter(BuiltInParameter.INSTANCE_ELEVATION_PARAM);
            if (elevParam is not null && !elevParam.IsReadOnly)
            {
                elevParam.Set(localZFt);
            }
            var freeOffParam = inst.get_Parameter(BuiltInParameter.INSTANCE_FREE_HOST_OFFSET_PARAM);
            if (freeOffParam is not null && !freeOffParam.IsReadOnly)
            {
                freeOffParam.Set(localZFt);
            }
            if (Math.Abs(yawDeg) > 0.1)
            {
                var axis = Line.CreateBound(ptFt, ptFt + XYZ.BasisZ);
                ElementTransformUtils.RotateElement(doc, inst.Id, axis, UnitConverter.DegToRad(yawDeg));
            }
            var targetSet = isElevated ? verifiedElevatedSyms : verifiedZeroSyms;
            if (!targetSet.Contains(sym.Id))
            {
                doc.Regenerate();
                var bb = inst.get_BoundingBox(null);
                bool badPos = bb is null
                    || Math.Abs(0.5 * (bb.Min.Z + bb.Max.Z) - ptFt.Z) > 0.8
                    || Hypot(0.5 * (bb.Min.X + bb.Max.X) - ptFt.X, 0.5 * (bb.Min.Y + bb.Max.Y) - ptFt.Y) > 1.0;
                if (badPos)
                {
                    doc.Delete(inst.Id);
                    if (isElevated)
                    {
                        rejectedElevatedSyms.Add(sym.Id);
                    }
                    else
                    {
                        rejectedSyms.Add(sym.Id);
                    }
                    return false;
                }
                if (!isElevated || Math.Abs(ptFt.Z) >= 3.0)
                {
                    targetSet.Add(sym.Id);
                }
            }
            inst.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.Set(markText);
            BusinessIdStorage.WriteMetadata(inst, new StoredMetadata(bid, hash, runId, "connection"));
            results.Add(new ElementApplyResult
            {
                BusinessId = bid,
                ElementKind = "connection",
                Status = managedIndex.ContainsKey(bid) ? "updated" : "created",
                RevitElementId = inst.Id.Value.ToString(),
                RevitUniqueId = inst.UniqueId,
                PayloadHash = hash,
            });
            return true;
        }
        catch
        {
            return false;
        }
    }

    private static bool SkipIfCurrent(
        Document doc,
        string bid,
        string desiredHash,
        string kind,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex,
        List<ElementApplyResult> results)
    {
        if (managedIndex.TryGetValue(bid, out var existing))
        {
            if (string.Equals(existing.Meta.PayloadHash, desiredHash, StringComparison.Ordinal))
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = bid,
                    ElementKind = kind,
                    Status = "skipped",
                    RevitElementId = existing.Element.Id.Value.ToString(),
                    RevitUniqueId = existing.Element.UniqueId,
                    PayloadHash = desiredHash,
                });
                return true;
            }
            doc.Delete(existing.Element.Id);
        }
        return false;
    }

    private static void CreateConnDirectShape(
        Document doc,
        string name,
        string bid,
        string hash,
        string runId,
        List<GeometryObject> solids,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex,
        List<ElementApplyResult> results)
    {
        if (solids.Count == 0) return;
        var ds = DirectShape.CreateElement(doc, new ElementId(BuiltInCategory.OST_StructConnections));
        ds.SetShape(solids);
        ds.Name = name;
        ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.Set(name);
        BusinessIdStorage.WriteMetadata(ds, new StoredMetadata(bid, hash, runId, "connection"));
        results.Add(new ElementApplyResult
        {
            BusinessId = bid,
            ElementKind = "connection",
            Status = managedIndex.ContainsKey(bid) ? "updated" : "created",
            RevitElementId = ds.Id.Value.ToString(),
            RevitUniqueId = ds.UniqueId,
            PayloadHash = hash,
        });
    }

    private static List<GeometryObject> BuildBasePlateSolids(
        double xFt, double yFt, double zFt,
        double plateWMm, double plateDMm, double yawDeg,
        SolidOptions connOpts, SolidOptions boltOpts)
    {
        var list = new List<GeometryObject>();
        double pw = UnitConverter.MmToFeet(plateWMm);
        double pd = UnitConverter.MmToFeet(plateDMm);
        double pt = UnitConverter.MmToFeet(24.0);
        list.Add(MakeOrientedBox(new XYZ(xFt, yFt, zFt + 0.5 * pt), pw, pd, pt, yawDeg, connOpts));

        double rad = UnitConverter.DegToRad(yawDeg);
        double cx = Math.Cos(rad), sx = Math.Sin(rad);
        double bx = 0.36 * pw, by = 0.36 * pd;
        double bh = UnitConverter.MmToFeet(48.0), br = UnitConverter.MmToFeet(26.0);
        foreach (var (lx, ly) in new[] { (-bx, -by), (bx, -by), (-bx, by), (bx, by) })
        {
            double wx = xFt + lx * cx - ly * sx;
            double wy = yFt + lx * sx + ly * cx;
            list.Add(MakeOrientedBox(new XYZ(wx, wy, zFt + pt + 0.5 * bh), br, br, bh, yawDeg, boltOpts));
        }
        return list;
    }

    private static List<GeometryObject> BuildDoubleAngleSolids(
        XYZ ptFt, double yawDeg, double depthMm, SolidOptions connOpts, SolidOptions boltOpts)
    {
        var list = new List<GeometryObject>();
        double rad = UnitConverter.DegToRad(yawDeg);
        var tan = new XYZ(Math.Cos(rad), Math.Sin(rad), 0.0);
        var nrm = new XYZ(-tan.Y, tan.X, 0.0);
        double angleH = UnitConverter.MmToFeet(Math.Max(140.0, 0.68 * depthMm));
        double legW = UnitConverter.MmToFeet(95.0);
        double legT = UnitConverter.MmToFeet(12.0);
        double webHalf = UnitConverter.MmToFeet(8.0);
        double boltSz = UnitConverter.MmToFeet(26.0);
        double zMid = ptFt.Z - UnitConverter.MmToFeet(0.45 * depthMm);

        foreach (double side in new[] { -1.0, 1.0 })
        {
            var basePt = new XYZ(ptFt.X + nrm.X * side * (webHalf + 0.5 * legT), ptFt.Y + nrm.Y * side * (webHalf + 0.5 * legT), zMid);
            list.Add(MakeOrientedBox(basePt, legW, legT, angleH, yawDeg, connOpts));
            list.Add(MakeOrientedBox(
                new XYZ(ptFt.X + nrm.X * side * (webHalf + 0.5 * legW), ptFt.Y + nrm.Y * side * (webHalf + 0.5 * legW), zMid),
                legT, legW, angleH, yawDeg, connOpts));
            for (int r = -1; r <= 1; r++)
            {
                double bz = zMid + r * UnitConverter.MmToFeet(Math.Max(45.0, 0.22 * depthMm));
                list.Add(MakeOrientedBox(
                    new XYZ(basePt.X + nrm.X * side * legT, basePt.Y + nrm.Y * side * legT, bz),
                    boltSz, boltSz, boltSz, yawDeg, boltOpts));
            }
        }
        return list;
    }

    private static List<GeometryObject> BuildGussetSolids(
        XYZ ptFt, double dxMm, double dyMm, double dzMm, SolidOptions connOpts, SolidOptions boltOpts)
    {
        var list = new List<GeometryObject>();
        double yawDeg = Math.Atan2(dyMm, dxMm) * 180.0 / Math.PI;
        double gw = UnitConverter.MmToFeet(280.0);
        double gt = UnitConverter.MmToFeet(14.0);
        double gh = UnitConverter.MmToFeet(240.0);
        list.Add(MakeOrientedBox(ptFt, gw, gt, gh, yawDeg, connOpts));
        double bSz = UnitConverter.MmToFeet(24.0);
        list.Add(MakeOrientedBox(ptFt + new XYZ(0, 0, UnitConverter.MmToFeet(45)), bSz, gt * 2.2, bSz, yawDeg, boltOpts));
        list.Add(MakeOrientedBox(ptFt - new XYZ(0, 0, UnitConverter.MmToFeet(45)), bSz, gt * 2.2, bSz, yawDeg, boltOpts));
        return list;
    }

    private static List<GeometryObject> BuildEaveHaunchSolids(
        double xMm, double yMm, double zMm,
        double dxMm, double dyMm, double inSign, double depthMm,
        SolidOptions connOpts, SolidOptions boltOpts)
    {
        var list = new List<GeometryObject>();
        double len2d = Math.Max(1.0, Hypot(dxMm, dyMm));
        double ux = (dxMm / len2d) * inSign;
        double uy = (dyMm / len2d) * inSign;
        double yawDeg = Math.Atan2(uy, ux) * 180.0 / Math.PI;

        double endPlateT = UnitConverter.MmToFeet(22.0);
        double endPlateW = UnitConverter.MmToFeet(280.0);
        double endPlateH = UnitConverter.MmToFeet(depthMm + 360.0);
        var pEnd = new XYZ(UnitConverter.MmToFeet(xMm), UnitConverter.MmToFeet(yMm), UnitConverter.MmToFeet(zMm - 0.55 * depthMm));
        list.Add(MakeOrientedBox(pEnd, endPlateT, endPlateW, endPlateH, yawDeg, connOpts));

        // Tapered haunch bracket projecting inward along rafter soffit
        double hLen = UnitConverter.MmToFeet(950.0);
        double hDrop = UnitConverter.MmToFeet(depthMm * 0.62);
        var tan = new XYZ(ux, uy, 0.0);
        var pMid = new XYZ(
            UnitConverter.MmToFeet(xMm) + tan.X * 0.45 * hLen,
            UnitConverter.MmToFeet(yMm) + tan.Y * 0.45 * hLen,
            UnitConverter.MmToFeet(zMm - depthMm * 0.72));
        list.Add(MakeOrientedBox(pMid, hLen, UnitConverter.MmToFeet(180.0), hDrop * 0.45, yawDeg, connOpts));

        // 8 high-strength M24 bolts on end-plate (4 rows x 2 columns)
        var nrm = new XYZ(-uy, ux, 0.0);
        double bSz = UnitConverter.MmToFeet(30.0);
        foreach (double colSide in new[] { -UnitConverter.MmToFeet(80.0), UnitConverter.MmToFeet(80.0) })
        {
            for (int r = -1; r <= 2; r++)
            {
                double bz = UnitConverter.MmToFeet(zMm - depthMm * 0.5) + r * UnitConverter.MmToFeet(0.24 * depthMm);
                var bPt = new XYZ(UnitConverter.MmToFeet(xMm) + nrm.X * colSide, UnitConverter.MmToFeet(yMm) + nrm.Y * colSide, bz);
                list.Add(MakeOrientedBox(bPt, endPlateT * 2.2, bSz, bSz, yawDeg, boltOpts));
            }
        }
        return list;
    }

    private static List<GeometryObject> BuildRidgeSpliceSolids(
        double xMm, double yMm, double zMm, double yawDeg, double depthMm,
        SolidOptions connOpts, SolidOptions boltOpts)
    {
        var list = new List<GeometryObject>();
        double rad = UnitConverter.DegToRad(yawDeg);
        var nrm = new XYZ(-Math.Sin(rad), Math.Cos(rad), 0.0);
        double plateT = UnitConverter.MmToFeet(24.0);
        double plateW = UnitConverter.MmToFeet(260.0);
        double plateH = UnitConverter.MmToFeet(depthMm + 220.0);
        var ctr = new XYZ(UnitConverter.MmToFeet(xMm), UnitConverter.MmToFeet(yMm), UnitConverter.MmToFeet(zMm - 0.48 * depthMm));
        list.Add(MakeOrientedBox(ctr, plateT * 2.0, plateW, plateH, yawDeg, connOpts));

        double bSz = UnitConverter.MmToFeet(28.0);
        foreach (double colSide in new[] { -UnitConverter.MmToFeet(75.0), UnitConverter.MmToFeet(75.0) })
        {
            for (int r = -1; r <= 1; r++)
            {
                double bz = ctr.Z + r * UnitConverter.MmToFeet(0.26 * depthMm);
                list.Add(MakeOrientedBox(new XYZ(ctr.X + nrm.X * colSide, ctr.Y + nrm.Y * colSide, bz), plateT * 3.0, bSz, bSz, yawDeg, boltOpts));
            }
        }
        return list;
    }

    private static Solid MakeOrientedBox(XYZ centerFt, double lenXFt, double lenYFt, double lenZFt, double yawDeg, SolidOptions opts)
    {
        double rad = UnitConverter.DegToRad(yawDeg);
        var ux = new XYZ(Math.Cos(rad), Math.Sin(rad), 0.0);
        var uy = new XYZ(-ux.Y, ux.X, 0.0);
        double hx = 0.5 * lenXFt, hy = 0.5 * lenYFt, z0 = centerFt.Z - 0.5 * lenZFt;
        var baseC = new XYZ(centerFt.X, centerFt.Y, z0);

        var p0 = baseC - ux * hx - uy * hy;
        var p1 = baseC + ux * hx - uy * hy;
        var p2 = baseC + ux * hx + uy * hy;
        var p3 = baseC - ux * hx + uy * hy;

        var loop = new CurveLoop();
        loop.Append(Line.CreateBound(p0, p1));
        loop.Append(Line.CreateBound(p1, p2));
        loop.Append(Line.CreateBound(p2, p3));
        loop.Append(Line.CreateBound(p3, p0));
        return GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { loop }, XYZ.BasisZ, Math.Max(0.01, lenZFt), opts);
    }
}
