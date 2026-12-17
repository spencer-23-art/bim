using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class WallBuilder
{
    public static List<ElementApplyResult> ApplyWalls(
        Document doc,
        IReadOnlyList<WallDto> walls,
        string runId,
        Dictionary<string, Level> levelMap,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var results = new List<ElementApplyResult>();

        foreach (var dto in walls)
        {
            if (!levelMap.TryGetValue(dto.BaseLevel, out var baseLevel) || !levelMap.TryGetValue(dto.TopLevel, out var topLevel))
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "wall",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Missing level '{dto.BaseLevel}' or '{dto.TopLevel}' for wall '{dto.Code}'.",
                });
                continue;
            }

            var sp = new XYZ(UnitConverter.MmToFeet(dto.StartMm.XMm), UnitConverter.MmToFeet(dto.StartMm.YMm), 0.0);
            var ep = new XYZ(UnitConverter.MmToFeet(dto.EndMm.XMm), UnitConverter.MmToFeet(dto.EndMm.YMm), 0.0);
            if (sp.DistanceTo(ep) < 0.05)
            {
                results.Add(new ElementApplyResult
                {
                    BusinessId = dto.BusinessId,
                    ElementKind = "wall",
                    Status = "failed",
                    PayloadHash = dto.PayloadHash,
                    Message = $"Wall '{dto.Code}' has near-zero length.",
                });
                continue;
            }

            Curve curve;
            if (dto.ArcMidMm is not null)
            {
                var mid = new XYZ(UnitConverter.MmToFeet(dto.ArcMidMm.XMm), UnitConverter.MmToFeet(dto.ArcMidMm.YMm), 0.0);
                curve = Arc.Create(sp, ep, mid);
            }
            else
            {
                curve = Line.CreateBound(sp, ep);
            }
            var wallType = EnsureWallType(doc, dto.ThicknessMm, dto.Material);
            var baseOffsetFt = UnitConverter.MmToFeet(dto.BaseOffsetMm);
            var topOffsetFt = UnitConverter.MmToFeet(dto.TopOffsetMm);
            var zBase = baseLevel.Elevation + baseOffsetFt;
            var zTopStart = Math.Max(zBase + 0.5, topLevel.Elevation + topOffsetFt);
            var zTopEnd = dto.EndTopOffsetMm.HasValue
                ? Math.Max(zBase + 0.5, topLevel.Elevation + UnitConverter.MmToFeet(dto.EndTopOffsetMm.Value))
                : zTopStart;
            var heightFt = Math.Max(0.5, zTopStart - zBase);

            bool isSlopedProfile = dto.ArcMidMm is null
                && dto.EndTopOffsetMm.HasValue
                && Math.Abs(dto.EndTopOffsetMm.Value - dto.TopOffsetMm) > 1.0;
            bool hasOpenings = dto.ArcMidMm is null
                && dto.Openings is not null
                && dto.Openings.Count > 0;
            bool hasWorkshopDoor = hasOpenings && dto.Openings!.Any(IsWorkshopDoorOpening);

            var isW14Clad = dto.Code.StartsWith("W14_CLAD_V_", StringComparison.OrdinalIgnoreCase);
            var desiredHash = isW14Clad
                ? $"{dto.PayloadHash}|w14_ribs_v8"
                : (hasWorkshopDoor ? $"{dto.PayloadHash}|door_v15" : $"{dto.PayloadHash}|win_v8");

            bool wasUpdated = false;
            if (managedIndex.TryGetValue(dto.BusinessId, out var existingManaged) && existingManaged.Element is Wall existingWall)
            {
                if (string.Equals(existingManaged.Meta.PayloadHash, desiredHash, StringComparison.Ordinal))
                {
                    results.Add(new ElementApplyResult
                    {
                        BusinessId = dto.BusinessId,
                        ElementKind = "wall",
                        Status = "skipped",
                        RevitElementId = existingWall.Id.Value.ToString(),
                        RevitUniqueId = existingWall.UniqueId,
                        PayloadHash = desiredHash,
                    });
                    continue;
                }

                if (doc.GetElement(existingWall.Id) is not null)
                {
                    doc.Delete(existingWall.Id);
                }
                wasUpdated = true;
            }

            var wallVec = ep - sp;
            var wallLen = wallVec.GetLength();
            var wallDir = wallLen > 1e-6 ? wallVec.Normalize() : XYZ.BasisX;
            var bottomNotches = new List<(double D0, double D1, double ZCut)>();
            var profileNotchedCodes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (hasWorkshopDoor && dto.Code.StartsWith("CLAD_", StringComparison.OrdinalIgnoreCase) && wallLen > 0.5)
            {
                foreach (var op in dto.Openings!)
                {
                    if (!IsWorkshopDoorOpening(op) || op.SillHeightMm > 30.0) continue;
                    var d0 = UnitConverter.MmToFeet(op.OffsetFromStartMm);
                    var d1 = d0 + UnitConverter.MmToFeet(op.WidthMm);
                    var zCut = zBase + UnitConverter.MmToFeet(op.SillHeightMm + op.HeightMm);
                    bottomNotches.Add((d0, d1, zCut));
                    profileNotchedCodes.Add(op.Code);
                }
                var doorNotchSnapshot = bottomNotches.ToList();
                foreach (var op in dto.Openings!)
                {
                    var isWin = op.Code.Length >= 2 && (op.Code[0] == 'C' || op.Code[0] == 'c') && char.IsDigit(op.Code[1]);
                    if (!isWin || op.SillHeightMm > 30.0) continue;
                    var w0 = UnitConverter.MmToFeet(op.OffsetFromStartMm);
                    var w1 = w0 + UnitConverter.MmToFeet(op.WidthMm);
                    if (doorNotchSnapshot.Any(dn => Math.Abs(w1 - dn.D0) < 0.05 || Math.Abs(w0 - dn.D1) < 0.05))
                    {
                        var zCut = zBase + UnitConverter.MmToFeet(op.SillHeightMm + op.HeightMm);
                        bottomNotches.Add((w0, w1, zCut));
                        profileNotchedCodes.Add(op.Code);
                    }
                }
                bottomNotches.Sort((a, b) => a.D0.CompareTo(b.D0));
            }

            Wall created;
            if (isSlopedProfile || bottomNotches.Count > 0)
            {
                var dzPts = new List<(double D, double Z)> { (0.0, zBase) };
                double curD = 0.0, curZ = zBase;
                foreach (var n in bottomNotches)
                {
                    var d0 = Math.Clamp(n.D0, 0.05, wallLen - 0.1);
                    var d1 = Math.Clamp(n.D1, d0 + 0.05, wallLen - 0.05);
                    var t0 = wallLen > 1e-6 ? d0 / wallLen : 0.0;
                    var t1 = wallLen > 1e-6 ? d1 / wallLen : 1.0;
                    var maxLocalTop = Math.Min(zTopStart + (zTopEnd - zTopStart) * t0, zTopStart + (zTopEnd - zTopStart) * t1) - 0.2;
                    var zCut = Math.Min(n.ZCut, maxLocalTop);
                    if (zCut <= zBase + 0.2) continue;

                    if (d0 > curD + 0.02)
                    {
                        if (Math.Abs(curZ - zBase) > 0.02)
                        {
                            dzPts.Add((curD, zBase));
                        }
                        dzPts.Add((d0, zBase));
                    }
                    dzPts.Add((d0, zCut));
                    dzPts.Add((d1, zCut));
                    curD = d1;
                    curZ = zCut;
                }
                if (Math.Abs(curZ - zBase) > 0.02 && curD < wallLen - 0.02)
                {
                    dzPts.Add((curD, zBase));
                }
                if (curD < wallLen - 0.02 || Math.Abs(dzPts[^1].Z - zBase) > 0.02)
                {
                    dzPts.Add((wallLen, zBase));
                }
                dzPts.Add((wallLen, zTopEnd));
                dzPts.Add((0.0, zTopStart));

                var profile = new List<Curve>();
                for (int pi = 0; pi < dzPts.Count; pi++)
                {
                    var (da, za) = dzPts[pi];
                    var (db, zb) = dzPts[(pi + 1) % dzPts.Count];
                    var pA = new XYZ(sp.X + wallDir.X * da, sp.Y + wallDir.Y * da, za);
                    var pB = new XYZ(sp.X + wallDir.X * db, sp.Y + wallDir.Y * db, zb);
                    if (pA.DistanceTo(pB) > 1e-4)
                    {
                        profile.Add(Line.CreateBound(pA, pB));
                    }
                }
                created = Wall.Create(doc, profile, wallType.Id, baseLevel.Id, dto.Structural);
                WallUtils.DisallowWallJoinAtEnd(created, 0);
                WallUtils.DisallowWallJoinAtEnd(created, 1);
                var mark = created.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
                if (mark is not null && !mark.IsReadOnly)
                {
                    mark.Set(dto.Code);
                }
            }
            else
            {
                created = Wall.Create(doc, curve, wallType.Id, baseLevel.Id, heightFt, baseOffsetFt, false, dto.Structural);
                SetWallParams(created, baseLevel, topLevel, dto);
            }

            if (hasOpenings)
            {
                doc.Regenerate();
                if (wallLen > 0.5)
                {
                    var dir = wallDir;
                    foreach (var op in dto.Openings!)
                    {
                        var d0 = UnitConverter.MmToFeet(op.OffsetFromStartMm);
                        var d1 = d0 + UnitConverter.MmToFeet(op.WidthMm);
                        var rawZ0 = zBase + UnitConverter.MmToFeet(op.SillHeightMm);
                        var z0 = (op.SillHeightMm >= -5.0 && op.SillHeightMm <= 10.0)
                            ? (zBase + 0.015)
                            : rawZ0;
                        var z1 = rawZ0 + UnitConverter.MmToFeet(op.HeightMm);
                        var t0 = wallLen > 1e-6 ? Math.Clamp(d0 / wallLen, 0.0, 1.0) : 0.0;
                        var t1 = wallLen > 1e-6 ? Math.Clamp(d1 / wallLen, 0.0, 1.0) : 1.0;
                        var localTopMax = Math.Min(zTopStart + (zTopEnd - zTopStart) * t0, zTopStart + (zTopEnd - zTopStart) * t1);

                        if (d0 < 0.15 || d1 > wallLen - 0.15 || (d1 - d0) < 0.3 || z0 < zBase + 0.01 || z1 > localTopMax - 0.15 || (z1 - z0) < 0.3)
                        {
                            continue;
                        }

                        var isDoor = IsWorkshopDoorOpening(op);
                        var isWindow = op.Code.Length >= 2
                            && (op.Code[0] == 'C' || op.Code[0] == 'c')
                            && char.IsDigit(op.Code[1]);

                        if (!isDoor && !profileNotchedCodes.Contains(op.Code))
                        {
                            var op1 = new XYZ(sp.X + dir.X * d0, sp.Y + dir.Y * d0, z0);
                            var op2 = new XYZ(sp.X + dir.X * d1, sp.Y + dir.Y * d1, z1);
                            try
                            {
                                doc.Create.NewOpening(created, op1, op2);
                            }
                            catch
                            {
                                // Ignore individual opening rejections without failing the host wall
                            }
                        }

                        if (isWindow)
                        {
                            BuildWindowDirectShape(doc, dto, op, sp, dir, d0, d1, z0, z1, runId, desiredHash, managedIndex);
                        }
                        else if (isDoor)
                        {
                            PlaceWorkshopDoor(doc, dto, created, baseLevel, levelMap, op, sp, dir, d0, d1, rawZ0, z1, runId, desiredHash, managedIndex);
                        }
                    }
                }
            }

            BusinessIdStorage.WriteMetadata(created, new StoredMetadata(dto.BusinessId, desiredHash, runId, "wall"));
            if (isW14Clad)
            {
                ApplyCladdingVerticalRibs(doc, dto, curve, zBase, zTopStart, runId, desiredHash, managedIndex);
            }
            results.Add(new ElementApplyResult
            {
                BusinessId = dto.BusinessId,
                ElementKind = "wall",
                Status = wasUpdated ? "updated" : "created",
                RevitElementId = created.Id.Value.ToString(),
                RevitUniqueId = created.UniqueId,
                PayloadHash = desiredHash,
            });
        }

        if (walls.Count > 0)
        {
            MaterialHelper.RefreshAllWindowMaterials(doc);
        }

        return results;
    }

    private static bool IsWorkshopDoorOpening(WallOpeningDto op)
    {
        var c = op.Code ?? "";
        return c.StartsWith("JLM", StringComparison.OrdinalIgnoreCase)
            || c.StartsWith("M1524", StringComparison.OrdinalIgnoreCase)
            || c.StartsWith("GFM1524_ST", StringComparison.OrdinalIgnoreCase)
            || c.StartsWith("GFM1224_ST", StringComparison.OrdinalIgnoreCase)
            || string.Equals(c, "GFM1224_S0", StringComparison.OrdinalIgnoreCase)
            || string.Equals(c, "DK_DOOR_W_M55", StringComparison.OrdinalIgnoreCase)
            || string.Equals(c, "DK_DOOR_E_M55", StringComparison.OrdinalIgnoreCase);
    }

    private static void PlaceWorkshopDoor(
        Document doc,
        WallDto dto,
        Wall createdWall,
        Level wallBaseLevel,
        Dictionary<string, Level> levelMap,
        WallOpeningDto op,
        XYZ sp,
        XYZ dir,
        double d0Ft,
        double d1Ft,
        double rawZ0Ft,
        double z1Ft,
        string runId,
        string desiredHash,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var doorBid = $"{dto.BusinessId}_DOOR_{op.Code}";
        var hostBid = $"{dto.BusinessId}_DHOST_{op.Code}";

        if (managedIndex.TryGetValue(doorBid, out var existingDoor) && doc.GetElement(existingDoor.Element.Id) is not null)
        {
            if (string.Equals(existingDoor.Meta.PayloadHash, desiredHash, StringComparison.Ordinal))
            {
                return;
            }
            doc.Delete(existingDoor.Element.Id);
        }
        if (managedIndex.TryGetValue(hostBid, out var existingHost) && doc.GetElement(existingHost.Element.Id) is not null)
        {
            doc.Delete(existingHost.Element.Id);
        }

        bool isClad = dto.Code.StartsWith("CLAD_", StringComparison.OrdinalIgnoreCase);
        bool isRolling = op.Code.StartsWith("JLM", StringComparison.OrdinalIgnoreCase);
        bool isExteriorFire = op.Code.StartsWith("M1524", StringComparison.OrdinalIgnoreCase);

        double dMid = 0.5 * (d0Ft + d1Ft);
        double doorWidthMm = op.WidthMm;

        Wall targetHost = createdWall;
        Level doorLevel;
        double sillFt;
        XYZ doorPos;
        XYZ? outwardNormal = null;

        if (isClad)
        {
            doorLevel = levelMap.TryGetValue("±0.000", out var gl) ? gl : wallBaseLevel;
            sillFt = 0.0;
            var nrm = new XYZ(-dir.Y, dir.X, 0.0);
            var plantCx = UnitConverter.MmToFeet(34550.0);
            var plantCy = UnitConverter.MmToFeet(30000.0);
            var midOnClad = sp + dir * dMid;
            var toPlant = new XYZ(plantCx - midOnClad.X, plantCy - midOnClad.Y, 0.0);
            var inward = nrm.DotProduct(toPlant) >= 0.0 ? nrm : -nrm;
            outwardNormal = -inward;

            double hostThickMm = isRolling ? 100.0 : 240.0;
            var hostMargin = UnitConverter.MmToFeet(isRolling ? 100.0 : 150.0);
            var hostShift = inward * UnitConverter.MmToFeet(50.0 + 0.5 * hostThickMm);
            var hStart = sp + dir * (d0Ft - hostMargin) + hostShift;
            var hEnd = sp + dir * (d1Ft + hostMargin) + hostShift;
            var hostCurve = Line.CreateBound(new XYZ(hStart.X, hStart.Y, 0.0), new XYZ(hEnd.X, hEnd.Y, 0.0));
            var hostWallType = EnsureWallType(doc, hostThickMm, "DOOR_HOST_FRAME");
            var extraHeadFt = UnitConverter.MmToFeet(isRolling ? 200.0 : 300.0);
            var hostHeightFt = Math.Max(1.0, (z1Ft - doorLevel.Elevation) + extraHeadFt);
            var hostWall = Wall.Create(doc, hostCurve, hostWallType.Id, doorLevel.Id, hostHeightFt, 0.0, false, false);
            WallUtils.DisallowWallJoinAtEnd(hostWall, 0);
            WallUtils.DisallowWallJoinAtEnd(hostWall, 1);
            hostWall.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.Set($"DOOR_HOST_{op.Code}");
            BusinessIdStorage.WriteMetadata(hostWall, new StoredMetadata(hostBid, desiredHash, runId, "wall"));
            doc.Regenerate();

            targetHost = hostWall;
            doorPos = new XYZ(midOnClad.X + hostShift.X, midOnClad.Y + hostShift.Y, doorLevel.Elevation);
        }
        else
        {
            doorLevel = levelMap.Values
                .Where(lv => lv.Elevation <= rawZ0Ft + UnitConverter.MmToFeet(50.0))
                .OrderByDescending(lv => lv.Elevation)
                .FirstOrDefault() ?? wallBaseLevel;
            var diffFt = rawZ0Ft - doorLevel.Elevation;
            sillFt = Math.Abs(diffFt) <= UnitConverter.MmToFeet(30.0) ? 0.0 : diffFt;
            var midPt = sp + dir * dMid;
            doorPos = new XYZ(midPt.X, midPt.Y, doorLevel.Elevation + sillFt);
        }

        double doorHeightMm = isClad
            ? Math.Round(UnitConverter.FeetToMm(z1Ft - doorLevel.Elevation))
            : Math.Round(op.HeightMm);

        var doorSym = EnsureDoorSymbol(doc, isRolling, isExteriorFire, doorWidthMm, doorHeightMm);
        if (doorSym is null)
        {
            throw new InvalidOperationException($"Failed to load Revit built-in Door FamilySymbol for '{op.Code}'.");
        }

        var door = doc.Create.NewFamilyInstance(doorPos, doorSym, targetHost, doorLevel, StructuralType.NonStructural);
        door.get_Parameter(BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM)?.Set(sillFt);
        ApplyDoorDimensionParams(door, UnitConverter.MmToFeet(doorWidthMm), UnitConverter.MmToFeet(doorHeightMm));
        var mark = door.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
        if (mark is not null && !mark.IsReadOnly)
        {
            mark.Set(op.Code);
        }
        if (outwardNormal is not null)
        {
            doc.Regenerate();
            if (door.FacingOrientation.DotProduct(outwardNormal) < 0.0)
            {
                door.flipFacing();
            }
        }
        BusinessIdStorage.WriteMetadata(door, new StoredMetadata(doorBid, desiredHash, runId, "door"));
    }

    private static FamilySymbol? EnsureDoorSymbol(
        Document doc,
        bool isRolling,
        bool isExteriorFire,
        double widthMm,
        double heightMm)
    {
        var wRound = (int)Math.Round(widthMm);
        var hRound = (int)Math.Round(heightMm);
        var prefix = isRolling
            ? "BimAI_Door_Rolling"
            : (isExteriorFire ? "BimAI_Door_FireExtDbl" : "BimAI_Door_FireIntDbl");
        var targetName = $"{prefix}_{wRound}x{hRound}";

        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(BuiltInCategory.OST_Doors)
            .Cast<FamilySymbol>()
            .FirstOrDefault(s => string.Equals(s.Name, targetName, StringComparison.OrdinalIgnoreCase));
        if (existing is not null)
        {
            if (!existing.IsActive) existing.Activate();
            return existing;
        }

        var familyKey = isRolling
            ? "Overhead-Rolling"
            : "Passage-Double-Flush";
        var rfaPath = isRolling
            ? @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Doors\M_Door-Overhead-Rolling.rfa"
            : @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Doors\Commercial\M_Door-Passage-Double-Flush.rfa";

        var baseSym = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(BuiltInCategory.OST_Doors)
            .Cast<FamilySymbol>()
            .FirstOrDefault(s => s.FamilyName.Contains(familyKey, StringComparison.OrdinalIgnoreCase));

        if (baseSym is null && File.Exists(rfaPath))
        {
            if (doc.LoadFamily(rfaPath, out var fam) && fam is not null)
            {
                var fid = fam.GetFamilySymbolIds().FirstOrDefault();
                if (fid is not null && fid != ElementId.InvalidElementId)
                {
                    baseSym = doc.GetElement(fid) as FamilySymbol;
                }
            }
            if (baseSym is null)
            {
                baseSym = new FilteredElementCollector(doc)
                    .OfClass(typeof(FamilySymbol))
                    .OfCategory(BuiltInCategory.OST_Doors)
                    .Cast<FamilySymbol>()
                    .FirstOrDefault(s => s.FamilyName.Contains(familyKey, StringComparison.OrdinalIgnoreCase));
            }
        }

        if (baseSym is null)
        {
            return null;
        }
        if (baseSym.Duplicate(targetName) is not FamilySymbol dup)
        {
            return null;
        }

        ApplyDoorDimensionParams(dup, UnitConverter.MmToFeet(widthMm), UnitConverter.MmToFeet(heightMm));

        if (isRolling)
        {
            var slatMatId = MaterialHelper.EnsureMaterial(doc, "DOOR_ROLLING_SLAT");
            var boxMatId = MaterialHelper.EnsureMaterial(doc, "DOOR_ROLLING_BOX");
            SetMaterialParam(dup, "Roller Material", slatMatId);
            SetMaterialParam(dup, "Roller Box Material", boxMatId);
        }
        else
        {
            var panelMatId = MaterialHelper.EnsureMaterial(doc, "DOOR_FIRE_PANEL");
            var frameMatId = MaterialHelper.EnsureMaterial(doc, "DOOR_FIRE_FRAME");
            SetMaterialParam(dup, "Panel Material", panelMatId);
            SetMaterialParam(dup, "Frame Material", frameMatId);
            SetMaterialParam(dup, "Threshold Material", frameMatId);
            var fireRating = dup.get_Parameter(BuiltInParameter.DOOR_FIRE_RATING) ?? dup.LookupParameter("Fire Rating");
            if (fireRating is not null && !fireRating.IsReadOnly)
            {
                fireRating.Set("乙级");
            }
        }

        if (!dup.IsActive) dup.Activate();
        doc.Regenerate();
        return dup;
    }

    private static void ApplyDoorDimensionParams(Element target, double widthFt, double heightFt)
    {
        foreach (var bip in new[] { BuiltInParameter.DOOR_WIDTH, BuiltInParameter.GENERIC_WIDTH, BuiltInParameter.FAMILY_WIDTH_PARAM, BuiltInParameter.FAMILY_ROUGH_WIDTH_PARAM })
        {
            var p = target.get_Parameter(bip);
            if (p is not null && !p.IsReadOnly) p.Set(widthFt);
        }
        foreach (var name in new[] { "Width", "Rough Width", "宽度", "洞口宽度" })
        {
            var p = target.LookupParameter(name);
            if (p is not null && !p.IsReadOnly) p.Set(widthFt);
        }

        foreach (var bip in new[] { BuiltInParameter.DOOR_HEIGHT, BuiltInParameter.GENERIC_HEIGHT, BuiltInParameter.FAMILY_HEIGHT_PARAM, BuiltInParameter.FAMILY_ROUGH_HEIGHT_PARAM })
        {
            var p = target.get_Parameter(bip);
            if (p is not null && !p.IsReadOnly) p.Set(heightFt);
        }
        foreach (var name in new[] { "Height", "Rough Height", "高度", "洞口高度" })
        {
            var p = target.LookupParameter(name);
            if (p is not null && !p.IsReadOnly) p.Set(heightFt);
        }
    }

    private static void SetMaterialParam(Element target, string paramName, ElementId matId)
    {
        var p = target.LookupParameter(paramName);
        if (p is not null && !p.IsReadOnly && p.StorageType == StorageType.ElementId)
        {
            p.Set(matId);
        }
    }

    private static void ApplyCladdingVerticalRibs(
        Document doc,
        WallDto dto,
        Curve wallCurve,
        double zBaseFt,
        double zTopFt,
        string runId,
        string desiredHash,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var ribBid = $"{dto.BusinessId}_RIB";
        if (managedIndex.TryGetValue(ribBid, out var existingRib) && existingRib.Element is DirectShape oldDs)
        {
            if (string.Equals(existingRib.Meta.PayloadHash, desiredHash, StringComparison.Ordinal))
            {
                return;
            }
            doc.Delete(oldDs.Id);
        }

        try
        {
            double heightFt = Math.Max(0.5, zTopFt - zBaseFt);
            double lenFt = wallCurve.Length;
            double pitchFt = UnitConverter.MmToFeet(500.0);
            int count = Math.Clamp((int)Math.Floor(lenFt / pitchFt), 1, 80);
            double halfThickFt = UnitConverter.MmToFeet(0.5 * dto.ThicknessMm);
            double ribDepthFt = UnitConverter.MmToFeet(35.0);
            double ribHalfW = UnitConverter.MmToFeet(22.5);
            double towerCx = UnitConverter.MmToFeet(49695.0);
            double towerCy = UnitConverter.MmToFeet(48500.0);

            var matId = MaterialHelper.EnsureMaterial(doc, dto.Material);
            var opts = new SolidOptions(matId, ElementId.InvalidElementId);
            var solids = new List<GeometryObject>();

            for (int i = 0; i <= count; i++)
            {
                double u = Math.Clamp((i + 0.5) / (count + 1), 0.02, 0.98);
                try
                {
                    var tf = wallCurve.ComputeDerivatives(u, true);
                    var pt = tf.Origin;
                    var tan = new XYZ(tf.BasisX.X, tf.BasisX.Y, 0.0);
                    if (tan.GetLength() < 1e-6) continue;
                    tan = tan.Normalize();
                    var nrm = new XYZ(-tan.Y, tan.X, 0.0);
                    // Ensure rib extrudes radially outward away from granulating tower center
                    var radial = new XYZ(pt.X - towerCx, pt.Y - towerCy, 0.0);
                    if (nrm.DotProduct(radial) < 0.0) nrm = -nrm;

                    var c0 = new XYZ(pt.X + nrm.X * (halfThickFt - 0.01), pt.Y + nrm.Y * (halfThickFt - 0.01), zBaseFt);
                    var c1 = c0 + nrm * (ribDepthFt + 0.01);
                    var pA = c0 - tan * ribHalfW;
                    var pB = c0 + tan * ribHalfW;
                    var pC = c1 + tan * ribHalfW;
                    var pD = c1 - tan * ribHalfW;

                    var loop = new CurveLoop();
                    loop.Append(Line.CreateBound(pA, pB));
                    loop.Append(Line.CreateBound(pB, pC));
                    loop.Append(Line.CreateBound(pC, pD));
                    loop.Append(Line.CreateBound(pD, pA));
                    solids.Add(GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { loop }, XYZ.BasisZ, heightFt, opts));
                }
                catch
                {
                    // Skip malformed rib segment cleanly
                }
            }

            if (solids.Count > 0)
            {
                var ds = DirectShape.CreateElement(doc, new ElementId(BuiltInCategory.OST_Walls));
                ds.SetShape(solids);
                ds.Name = $"RIB_{dto.Code}";
                ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.Set($"RIB_{dto.Code}");
                BusinessIdStorage.WriteMetadata(ds, new StoredMetadata(ribBid, desiredHash, runId, "wall"));
            }
        }
        catch
        {
            // Keep host wall intact if rib companion creation fails
        }
    }

    private static void BuildWindowDirectShape(
        Document doc,
        WallDto dto,
        WallOpeningDto op,
        XYZ sp,
        XYZ dir,
        double d0Ft,
        double d1Ft,
        double z0Ft,
        double z1Ft,
        string runId,
        string desiredHash,
        Dictionary<string, (Element Element, StoredMetadata Meta)> managedIndex)
    {
        var winBid = $"{dto.BusinessId}_WIN_{op.Code}";
        if (managedIndex.TryGetValue(winBid, out var existingWin))
        {
            if (string.Equals(existingWin.Meta.PayloadHash, desiredHash, StringComparison.Ordinal))
            {
                return;
            }
            doc.Delete(existingWin.Element.Id);
        }

        try
        {
            var frameMatId = MaterialHelper.EnsureMaterial(doc, "WINDOW_FRAME");
            var glassMatId = MaterialHelper.EnsureMaterial(doc, "WINDOW_GLASS");
            var frameOpts = new SolidOptions(frameMatId, ElementId.InvalidElementId);
            var glassOpts = new SolidOptions(glassMatId, ElementId.InvalidElementId);

            var nrm = new XYZ(-dir.Y, dir.X, 0.0);
            double wFt = d1Ft - d0Ft;
            double hFt = z1Ft - z0Ft;
            double dMid = 0.5 * (d0Ft + d1Ft);
            double zMid = 0.5 * (z0Ft + z1Ft);
            double fDepth = UnitConverter.MmToFeet(Math.Max(dto.ThicknessMm, 90.0) + 26.0);
            double mDepth = fDepth * 0.86;
            double fThick = UnitConverter.MmToFeet(60.0);
            double mThick = UnitConverter.MmToFeet(40.0);
            double sThick = UnitConverter.MmToFeet(28.0);
            double gThick = UnitConverter.MmToFeet(18.0);

            var solids = new List<GeometryObject>();
            void AddBar(double dCenter, double zCenter, double lenAlong, double depthNorm, double heightZ, SolidOptions opts)
            {
                if (lenAlong < 0.02 || depthNorm < 0.01 || heightZ < 0.02) return;
                double ha = 0.5 * lenAlong, hd = 0.5 * depthNorm, zBot = zCenter - 0.5 * heightZ;
                var ctr = new XYZ(sp.X + dir.X * dCenter, sp.Y + dir.Y * dCenter, zBot);
                var p0 = ctr - dir * ha - nrm * hd;
                var p1 = ctr + dir * ha - nrm * hd;
                var p2 = ctr + dir * ha + nrm * hd;
                var p3 = ctr - dir * ha + nrm * hd;
                try
                {
                    var loop = new CurveLoop();
                    loop.Append(Line.CreateBound(p0, p1));
                    loop.Append(Line.CreateBound(p1, p2));
                    loop.Append(Line.CreateBound(p2, p3));
                    loop.Append(Line.CreateBound(p3, p0));
                    solids.Add(GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { loop }, XYZ.BasisZ, heightZ, opts));
                }
                catch { }
            }

            // 1. Transparent dark-tinted glazing sheet (clear of fill pattern)
            AddBar(dMid, zMid, Math.Max(0.1, wFt - fThick * 1.6), gThick, Math.Max(0.1, hFt - fThick * 1.6), glassOpts);

            // 2. White outer frame (jambs, sill, head) proud of wall cladding
            AddBar(d0Ft + 0.5 * fThick, zMid, fThick, fDepth, hFt, frameOpts);
            AddBar(d1Ft - 0.5 * fThick, zMid, fThick, fDepth, hFt, frameOpts);
            AddBar(dMid, z0Ft + 0.5 * fThick, wFt, fDepth, fThick, frameOpts);
            AddBar(dMid, z1Ft - 0.5 * fThick, wFt, fDepth, fThick, frameOpts);

            // 3. Fig-2 industrial mullion pattern
            double innerW = Math.Max(0.2, wFt - fThick * 1.8);
            double innerH = Math.Max(0.2, hFt - fThick * 1.8);
            if (op.WidthMm >= 2400.0 && op.HeightMm <= 1650.0)
            {
                // Upper strip windows (2 rows x N cols, 4x2 for 3m, 8x2 for 6m)
                int cols = Math.Clamp((int)Math.Round(op.WidthMm / 750.0), 2, 8);
                AddBar(dMid, zMid, innerW, mDepth, mThick, frameOpts);
                for (int ci = 1; ci < cols; ci++)
                {
                    AddBar(d0Ft + wFt * (ci / (double)cols), zMid, mThick, mDepth, innerH, frameOpts);
                }
            }
            else if (op.WidthMm >= 2400.0)
            {
                // Lower eye-level windows: top transom + 3 vertical bays + lower left/center casement sash frames
                double zTrans = z1Ft - UnitConverter.MmToFeet(450.0);
                AddBar(dMid, zTrans, innerW, mDepth, mThick, frameOpts);
                for (int ci = 1; ci <= 2; ci++)
                {
                    AddBar(d0Ft + wFt * (ci / 3.0), zMid, mThick, mDepth, innerH, frameOpts);
                }
                double panW = wFt / 3.0;
                double sBot = z0Ft + fThick + 0.05;
                double sTop = zTrans - mThick * 0.5 - 0.03;
                double sH = sTop - sBot;
                if (sH > 0.4)
                {
                    double sMid = 0.5 * (sBot + sTop);
                    for (int si = 0; si < 2; si++)
                    {
                        double su0 = d0Ft + si * panW + fThick * 0.7;
                        double su1 = d0Ft + (si + 1) * panW - fThick * 0.7;
                        if (su1 - su0 > 0.4)
                        {
                            AddBar(su0, sMid, sThick, mDepth * 0.9, sH, frameOpts);
                            AddBar(su1, sMid, sThick, mDepth * 0.9, sH, frameOpts);
                            AddBar(0.5 * (su0 + su1), sBot + 0.5 * sThick, su1 - su0, mDepth * 0.9, sThick, frameOpts);
                        }
                    }
                }
            }
            else
            {
                // Narrower plant & tower windows: top transom + center vertical mullion (2x2)
                AddBar(dMid, z1Ft - 0.32 * hFt, innerW, mDepth, mThick, frameOpts);
                AddBar(dMid, zMid, mThick, mDepth, innerH, frameOpts);
            }

            if (solids.Count > 0)
            {
                var ds = DirectShape.CreateElement(doc, new ElementId(BuiltInCategory.OST_Windows));
                ds.SetShape(solids);
                ds.Name = $"WIN_{op.Code}";
                ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.Set(op.Code);
                BusinessIdStorage.WriteMetadata(ds, new StoredMetadata(winBid, desiredHash, runId, "window"));
            }
        }
        catch
        {
            // Keep opening intact even if window DirectShape hits tolerance edge
        }
    }

    private static FamilySymbol? EnsureWindowSymbol(Document doc, double widthMm, double heightMm)
    {
        var isTriple = widthMm >= 2400.0;
        var wRound = (int)Math.Round(widthMm);
        var hRound = (int)Math.Round(heightMm);
        var targetName = isTriple ? $"BimAI_WinTriple_{wRound}x{hRound}" : $"BimAI_WinFixed_{wRound}x{hRound}";

        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(BuiltInCategory.OST_Windows)
            .Cast<FamilySymbol>()
            .FirstOrDefault(s => string.Equals(s.Name, targetName, StringComparison.OrdinalIgnoreCase));
        if (existing is not null)
        {
            if (!existing.IsActive) existing.Activate();
            return existing;
        }

        var familyKey = isTriple ? "Casement-Triple" : "Window-Fixed";
        var baseSym = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(BuiltInCategory.OST_Windows)
            .Cast<FamilySymbol>()
            .FirstOrDefault(s => s.FamilyName.Contains(familyKey, StringComparison.OrdinalIgnoreCase));

        if (baseSym is null)
        {
            var rfaPath = isTriple
                ? @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Windows\M_Window-Casement-Triple.rfa"
                : @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Windows\M_Window-Fixed.rfa";
            var seed = isTriple ? "1550 x 650mm" : "600 x 900mm";
            if (!File.Exists(rfaPath))
            {
                return null;
            }
            if (!doc.LoadFamilySymbol(rfaPath, seed, out baseSym) || baseSym is null)
            {
                if (doc.LoadFamily(rfaPath, out var fam) && fam is not null)
                {
                    var fid = fam.GetFamilySymbolIds().FirstOrDefault();
                    if (fid is not null && fid != ElementId.InvalidElementId)
                    {
                        baseSym = doc.GetElement(fid) as FamilySymbol;
                    }
                }
            }
        }

        if (baseSym is null)
        {
            return null;
        }
        if (baseSym.Duplicate(targetName) is not FamilySymbol dup)
        {
            return null;
        }
        dup.LookupParameter("Width")?.Set(UnitConverter.MmToFeet(widthMm));
        dup.LookupParameter("Height")?.Set(UnitConverter.MmToFeet(heightMm));
        if (!dup.IsActive) dup.Activate();
        doc.Regenerate();
        return dup;
    }

    private static WallType EnsureWallType(Document doc, double thicknessMm, string? materialTag)
    {
        var matKey = MaterialHelper.SanitizeTag(materialTag);
        var typeName = $"BimAI_Wall_{matKey}_{(int)Math.Round(thicknessMm)}";
        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(WallType))
            .Cast<WallType>()
            .FirstOrDefault(w => string.Equals(w.Name, typeName, StringComparison.OrdinalIgnoreCase));
        if (existing is not null)
        {
            return existing;
        }

        var baseType = new FilteredElementCollector(doc)
            .OfClass(typeof(WallType))
            .Cast<WallType>()
            .FirstOrDefault(w => w.Kind == WallKind.Basic)
            ?? throw new InvalidOperationException("No Basic WallType available in Revit document.");

        var dup = (WallType)baseType.Duplicate(typeName);
        var matId = MaterialHelper.EnsureMaterial(doc, materialTag);
        var cs = CompoundStructure.CreateSingleLayerCompoundStructure(
            MaterialFunctionAssignment.Structure,
            UnitConverter.MmToFeet(thicknessMm),
            matId
        );
        dup.SetCompoundStructure(cs);
        doc.Regenerate();
        return dup;
    }

    private static void SetWallParams(Wall wall, Level baseLevel, Level topLevel, WallDto dto)
    {
        wall.get_Parameter(BuiltInParameter.WALL_BASE_CONSTRAINT)?.Set(baseLevel.Id);
        wall.get_Parameter(BuiltInParameter.WALL_BASE_OFFSET)?.Set(UnitConverter.MmToFeet(dto.BaseOffsetMm));
        if (baseLevel.Id == topLevel.Id)
        {
            wall.get_Parameter(BuiltInParameter.WALL_HEIGHT_TYPE)?.Set(ElementId.InvalidElementId);
            double heightFt = Math.Max(0.5, UnitConverter.MmToFeet(dto.TopOffsetMm - dto.BaseOffsetMm));
            wall.get_Parameter(BuiltInParameter.WALL_USER_HEIGHT_PARAM)?.Set(heightFt);
        }
        else
        {
            wall.get_Parameter(BuiltInParameter.WALL_HEIGHT_TYPE)?.Set(topLevel.Id);
            wall.get_Parameter(BuiltInParameter.WALL_TOP_OFFSET)?.Set(UnitConverter.MmToFeet(dto.TopOffsetMm));
        }
        var mark = wall.get_Parameter(BuiltInParameter.ALL_MODEL_MARK);
        if (mark is not null && !mark.IsReadOnly)
        {
            mark.Set(dto.Code);
        }
    }
}
