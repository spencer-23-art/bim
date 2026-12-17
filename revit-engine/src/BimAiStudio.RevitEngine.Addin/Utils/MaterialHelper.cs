using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Visual;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Utils;

public static class MaterialHelper
{
    public static string SanitizeTag(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw))
        {
            return "MAT";
        }

        var chars = raw.Trim().ToUpperInvariant()
            .Select(ch => char.IsLetterOrDigit(ch) ? ch : '_')
            .ToArray();
        var cleaned = new string(chars).Trim('_');
        return string.IsNullOrEmpty(cleaned) ? "MAT" : cleaned;
    }

    private sealed record MaterialStyleSpec(
        string Name,
        Color Color,
        int Shininess,
        int Smoothness,
        int TransparencyPct,
        bool IsWood,
        (string PatName, double AngleDeg, double SpacingMm, Color LineColor)? PatSpec);

    private static MaterialStyleSpec GetStyleSpec(string key) => key switch
    {
        "CLADDING_WALL" => new("BimAI_Mat_CladdingWall", new Color(214, 221, 229), 64, 58, 0, false, ("BimAI_Pat_WallRib_200", 90.0, 200.0, new Color(172, 182, 194))),
        "CLADDING_ROOF" => new("BimAI_Mat_CladdingRoof", new Color(44, 96, 150), 72, 62, 0, false, ("BimAI_Pat_RoofRib_250", 0.0, 250.0, new Color(28, 70, 118))),
        "PURLIN_GALV" => new("BimAI_Mat_PurlinGalv", new Color(212, 218, 224), 78, 72, 0, false, null),
        "STEEL_PLATE" => new("BimAI_Mat_SteelPlate", new Color(78, 86, 94), 45, 42, 0, false, null),
        "STEEL_CONN" => new("BimAI_Mat_SteelConn", new Color(92, 102, 114), 55, 50, 0, false, null),
        "WINDOW_FRAME" or "WINDOW_WOOD" => new("BimAI_Mat_WindowFrame", new Color(244, 246, 248), 62, 68, 0, false, null),
        "WINDOW_GLASS" => new("BimAI_Mat_WindowGlass", new Color(52, 74, 92), 95, 95, 72, false, null),
        "MASONRY" => new("BimAI_Mat_Masonry", new Color(188, 128, 98), 12, 20, 0, false, null),
        "SCRAPER_TRAY" => new("BimAI_Mat_Concrete_C35", new Color(178, 176, 170), 16, 25, 0, false, null),
        "STEEL_GRATING" => new("BimAI_Mat_SteelGrating", new Color(156, 164, 172), 62, 56, 0, false, null),
        "STAIR_C30" => new("BimAI_Mat_Stair", new Color(188, 186, 180), 16, 25, 0, false, null),
        "RAILING_STEEL" => new("BimAI_Mat_RailingSteel", new Color(234, 179, 8), 60, 60, 0, false, null),
        "BRACING_STEEL" => new("BimAI_Mat_BracingSteel", new Color(62, 110, 148), 55, 52, 0, false, null),
        "Q355B" or "Q355" or "STEEL" => new("BimAI_Mat_Steel_Q355B", new Color(74, 104, 136), 65, 58, 0, false, null),
        "Q235B" or "Q235" => new("BimAI_Mat_Steel_Q235B", new Color(88, 118, 148), 60, 55, 0, false, null),
        "C40" => new("BimAI_Mat_Concrete_C40", new Color(168, 167, 162), 16, 25, 0, false, null),
        "C35" => new("BimAI_Mat_Concrete_C35", new Color(178, 176, 170), 16, 25, 0, false, null),
        "C30" => new("BimAI_Mat_Concrete_C30", new Color(188, 186, 180), 16, 25, 0, false, null),
        "C20" or "C15" => new("BimAI_Mat_Concrete_C20", new Color(202, 200, 194), 12, 20, 0, false, null),
        // GB 7231 工业管道与机电识别色预置
        "PIPE_FIRE" => new("BimAI_Mat_Pipe_Fire", new Color(220, 38, 38), 65, 60, 0, false, null),
        "PIPE_WATER" => new("BimAI_Mat_Pipe_Water", new Color(34, 197, 94), 65, 60, 0, false, null),
        "PIPE_STEAM" => new("BimAI_Mat_Pipe_Steam", new Color(239, 68, 68), 65, 60, 0, false, null),
        "PIPE_GAS" => new("BimAI_Mat_Pipe_Gas", new Color(234, 179, 8), 65, 60, 0, false, null),
        "PIPE_ACID" => new("BimAI_Mat_Pipe_Acid", new Color(168, 85, 247), 65, 60, 0, false, null),
        "PIPE_AIR" => new("BimAI_Mat_Pipe_Air", new Color(14, 165, 233), 65, 60, 0, false, null),
        "EQUIP_MEP" => new("BimAI_Mat_Equip_MEP", new Color(20, 184, 166), 55, 55, 0, false, null),
        "EQUIP_SS304" or "EQUIP_SS316L" => new("BimAI_Mat_Equip_SS304", new Color(184, 201, 212), 75, 70, 0, false, null),
        "EQUIP_CS_VESSEL" => new("BimAI_Mat_Equip_CSVessel", new Color(59, 130, 166), 55, 55, 0, false, null),
        "EQUIP_FRP" => new("BimAI_Mat_Equip_FRP", new Color(42, 157, 143), 50, 50, 0, false, null),
        "EQUIP_MOTOR" => new("BimAI_Mat_Equip_Motor", new Color(29, 78, 216), 65, 60, 0, false, null),
        "EQUIP_CONVEYOR" => new("BimAI_Mat_Equip_Conveyor", new Color(13, 148, 136), 50, 50, 0, false, null),
        "EQUIP_CRUSHER" => new("BimAI_Mat_Equip_Crusher", new Color(217, 119, 6), 55, 50, 0, false, null),
        "EQUIP_HOIST" => new("BimAI_Mat_Equip_Hoist", new Color(234, 88, 12), 60, 55, 0, false, null),
        "EQUIP_FRAME" => new("BimAI_Mat_Equip_Frame", new Color(71, 85, 105), 40, 40, 0, false, null),
        "EQUIP_FLANGE" => new("BimAI_Mat_Equip_Flange", new Color(100, 116, 139), 65, 60, 0, false, null),
        "EQUIP_BOLT" => new("BimAI_Mat_Equip_Bolt", new Color(48, 56, 68), 75, 68, 0, false, null),
        "EQUIP_VALVE" => new("BimAI_Mat_Equip_Valve", new Color(198, 40, 40), 55, 60, 0, false, null),
        "EQUIP_RUBBER" => new("BimAI_Mat_Equip_Rubber", new Color(38, 42, 48), 12, 18, 0, false, null),
        "EQUIP_INSULATION" => new("BimAI_Mat_Equip_Insulation", new Color(216, 224, 232), 78, 72, 0, false, null),
        "EQUIP_COPPER" => new("BimAI_Mat_Equip_Copper", new Color(186, 134, 62), 82, 74, 0, false, null),
        "EQUIP_CABINET" => new("BimAI_Mat_Equip_Cabinet", new Color(206, 214, 220), 45, 50, 0, false, null),
        "EQUIP_SAFETY" => new("BimAI_Mat_Equip_Safety", new Color(235, 185, 35), 55, 58, 0, false, null),
        "CABLE_TRAY" => new("BimAI_Mat_Cable_Tray", new Color(245, 158, 11), 60, 55, 0, false, null),
        "TOWER_WHITE" => new("BimAI_Mat_TowerWhite", new Color(248, 250, 252), 45, 60, 0, false, null),
        "TOWER_RED" => new("BimAI_Mat_TowerRed", new Color(164, 22, 28), 52, 62, 0, false, null),
        "TOWER_LOGO_BLUE" => new("BimAI_Mat_TowerLogoBlue", new Color(16, 38, 108), 55, 65, 0, false, null),
        "TOWER_LOGO_GOLD" => new("BimAI_Mat_TowerLogoGold", new Color(204, 146, 20), 62, 68, 0, false, null),
        "DOOR_ROLLING_SLAT" => new("BimAI_Mat_DoorRollingSlat", new Color(186, 194, 202), 68, 62, 0, false, ("BimAI_Pat_RollerSlat_100", 0.0, 100.0, new Color(132, 142, 152))),
        "DOOR_ROLLING_BOX" => new("BimAI_Mat_DoorRollingBox", new Color(118, 128, 138), 58, 55, 0, false, null),
        "DOOR_FIRE_PANEL" => new("BimAI_Mat_DoorFirePanel", new Color(142, 152, 162), 58, 60, 0, false, null),
        "DOOR_FIRE_FRAME" => new("BimAI_Mat_DoorFireFrame", new Color(74, 82, 92), 50, 50, 0, false, null),
        "DOOR_HOST_FRAME" => new("BimAI_Mat_DoorHostFrame", new Color(74, 82, 92), 50, 50, 0, false, null),
        _ => new($"BimAI_Mat_{key}", new Color(188, 186, 180), 20, 30, 0, false, null),
    };

    private static string? TagFromMaterialName(string matName) => matName switch
    {
        "BimAI_Mat_CladdingWall" => "CLADDING_WALL",
        "BimAI_Mat_CladdingRoof" => "CLADDING_ROOF",
        "BimAI_Mat_PurlinGalv" => "PURLIN_GALV",
        "BimAI_Mat_SteelPlate" => "STEEL_PLATE",
        "BimAI_Mat_SteelConn" => "STEEL_CONN",
        "BimAI_Mat_WindowFrame" or "BimAI_Mat_WindowWood" => "WINDOW_FRAME",
        "BimAI_Mat_WindowGlass" => "WINDOW_GLASS",
        "BimAI_Mat_Masonry" => "MASONRY",
        "BimAI_Mat_Concrete_C35" => "C35",
        "BimAI_Mat_Concrete_C40" => "C40",
        "BimAI_Mat_Concrete_C30" => "C30",
        "BimAI_Mat_Concrete_C20" => "C20",
        "BimAI_Mat_SteelGrating" => "STEEL_GRATING",
        "BimAI_Mat_Stair" => "STAIR_C30",
        "BimAI_Mat_RailingSteel" => "RAILING_STEEL",
        "BimAI_Mat_BracingSteel" => "BRACING_STEEL",
        "BimAI_Mat_Steel_Q355B" => "Q355B",
        "BimAI_Mat_Steel_Q235B" => "Q235B",
        "BimAI_Mat_TowerWhite" => "TOWER_WHITE",
        "BimAI_Mat_TowerRed" => "TOWER_RED",
        "BimAI_Mat_TowerLogoBlue" => "TOWER_LOGO_BLUE",
        "BimAI_Mat_TowerLogoGold" => "TOWER_LOGO_GOLD",
        "BimAI_Mat_DoorRollingSlat" => "DOOR_ROLLING_SLAT",
        "BimAI_Mat_DoorRollingBox" => "DOOR_ROLLING_BOX",
        "BimAI_Mat_DoorFirePanel" => "DOOR_FIRE_PANEL",
        "BimAI_Mat_DoorFireFrame" => "DOOR_FIRE_FRAME",
        "BimAI_Mat_DoorHostFrame" => "DOOR_HOST_FRAME",
        _ => null,
    };

    public static ElementId EnsureMaterial(Document doc, string? materialTag)
    {
        var key = SanitizeTag(materialTag);
        var spec = GetStyleSpec(key);

        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(Material))
            .Cast<Material>()
            .FirstOrDefault(m => string.Equals(m.Name, spec.Name, StringComparison.OrdinalIgnoreCase));

        ElementId matId = existing is not null ? existing.Id : Material.Create(doc, spec.Name);
        if (doc.GetElement(matId) is Material mat)
        {
            ApplyStyleToMaterial(doc, mat, spec);
        }
        return matId;
    }

    private static void ApplyStyleToMaterial(Document doc, Material mat, MaterialStyleSpec spec)
    {
        mat.Color = spec.Color;
        mat.UseRenderAppearanceForShading = false;
        mat.Shininess = spec.Shininess;
        mat.Smoothness = spec.Smoothness;
        mat.Transparency = spec.TransparencyPct;

        var solidPattern = new FilteredElementCollector(doc)
            .OfClass(typeof(FillPatternElement))
            .Cast<FillPatternElement>()
            .FirstOrDefault(p => p.GetFillPattern().IsSolidFill);

        if (spec.TransparencyPct > 0)
        {
            mat.SurfaceForegroundPatternId = ElementId.InvalidElementId;
            mat.SurfaceBackgroundPatternId = ElementId.InvalidElementId;
        }
        else if (spec.PatSpec.HasValue)
        {
            var (patName, deg, spaceMm, lineColor) = spec.PatSpec.Value;
            var modelPatId = EnsureParallelModelPattern(doc, patName, deg, spaceMm);
            mat.SurfaceForegroundPatternId = modelPatId;
            mat.SurfaceForegroundPatternColor = lineColor;
            if (solidPattern is not null)
            {
                mat.SurfaceBackgroundPatternId = solidPattern.Id;
                mat.SurfaceBackgroundPatternColor = spec.Color;
            }
        }
        else if (solidPattern is not null)
        {
            mat.SurfaceForegroundPatternId = solidPattern.Id;
            mat.SurfaceForegroundPatternColor = spec.Color;
        }

        EnsureRealisticAppearanceAsset(doc, mat, spec.Color, spec.Shininess, spec.TransparencyPct, spec.IsWood);
    }

    private static void EnsureRealisticAppearanceAsset(
        Document doc,
        Material mat,
        Color color,
        int shininess,
        int transparencyPct,
        bool isWood)
    {
        try
        {
            var assetName = $"BimAI_Appear_{mat.Name}";
            var allAssets = new FilteredElementCollector(doc)
                .OfClass(typeof(AppearanceAssetElement))
                .Cast<AppearanceAssetElement>()
                .ToList();
            if (allAssets.Count == 0)
            {
                return;
            }

            var existing = allAssets.FirstOrDefault(a => string.Equals(a.Name, assetName, StringComparison.OrdinalIgnoreCase));
            var preservedWoodTexture = false;
            if (existing is null)
            {
                AppearanceAssetElement? template = null;
                if (isWood)
                {
                    template = allAssets.FirstOrDefault(a =>
                        a.Name.Contains("Wood", StringComparison.OrdinalIgnoreCase)
                        || a.Name.Contains("Oak", StringComparison.OrdinalIgnoreCase)
                        || a.Name.Contains("Walnut", StringComparison.OrdinalIgnoreCase)
                        || a.Name.Contains("Timber", StringComparison.OrdinalIgnoreCase)
                        || a.Name.Contains("木", StringComparison.OrdinalIgnoreCase));
                    preservedWoodTexture = template is not null;
                }
                template ??= allAssets.FirstOrDefault(a => a.GetRenderingAsset()?.FindByName("generic_diffuse") is not null)
                    ?? allAssets[0];
                existing = template.Duplicate(assetName);
            }
            else if (isWood)
            {
                preservedWoodTexture = existing.GetRenderingAsset()?.FindByName("wood_tint_color") is not null;
            }

            if (existing is null)
            {
                return;
            }

            if (mat.AppearanceAssetId != existing.Id)
            {
                mat.AppearanceAssetId = existing.Id;
            }

            using var scope = new AppearanceAssetEditScope(doc);
            var editable = scope.Start(existing.Id);
            if (!preservedWoodTexture && editable?.FindByName("generic_diffuse") is AssetPropertyDoubleArray4d diffProp && !diffProp.IsReadOnly)
            {
                diffProp.SetValueAsColor(color);
            }
            if (editable?.FindByName("generic_glossiness") is AssetPropertyDouble glossProp && !glossProp.IsReadOnly)
            {
                glossProp.Value = Math.Clamp(shininess / 100.0, 0.05, 0.95);
            }
            if (editable?.FindByName("generic_transparency") is AssetPropertyDouble transProp && !transProp.IsReadOnly)
            {
                transProp.Value = Math.Clamp(transparencyPct / 100.0, 0.0, 0.90);
            }
            scope.Commit(false);
        }
        catch
        {
            // Never fail element creation if host template lacks standard Generic schema
        }
    }

    public static void RefreshAllMaterials(Document doc)
    {
        var mats = new FilteredElementCollector(doc)
            .OfClass(typeof(Material))
            .Cast<Material>()
            .Where(m => m.Name.StartsWith("BimAI_Mat_", StringComparison.OrdinalIgnoreCase))
            .ToList();

        foreach (var mat in mats)
        {
            var tag = TagFromMaterialName(mat.Name);
            if (tag is not null)
            {
                ApplyStyleToMaterial(doc, mat, GetStyleSpec(tag));
            }
            else
            {
                EnsureRealisticAppearanceAsset(doc, mat, mat.Color, mat.Shininess, mat.Transparency, false);
            }
        }

        RefreshAllWindowMaterials(doc);
    }

    public static void RefreshAllWindowMaterials(Document doc)
    {
        var frameId = EnsureMaterial(doc, "WINDOW_FRAME");
        var glassId = EnsureMaterial(doc, "WINDOW_GLASS");
        if (frameId == ElementId.InvalidElementId || glassId == ElementId.InvalidElementId)
        {
            return;
        }

        var frameMat = doc.GetElement(frameId) as Material;
        var glassMat = doc.GetElement(glassId) as Material;
        var winCat = Category.GetCategory(doc, BuiltInCategory.OST_Windows);
        if (winCat?.SubCategories is not null)
        {
            foreach (Category sub in winCat.SubCategories)
            {
                var n = sub.Name ?? "";
                if (n.Contains("Glass", StringComparison.OrdinalIgnoreCase) || n.Contains("玻璃", StringComparison.OrdinalIgnoreCase))
                {
                    if (glassMat is not null) sub.Material = glassMat;
                }
                else if (frameMat is not null)
                {
                    sub.Material = frameMat;
                }
            }
        }

        static void ApplyWindowElementParams(Element elem, ElementId fId, ElementId gId)
        {
            foreach (Parameter p in elem.Parameters)
            {
                if (p.IsReadOnly || p.StorageType != StorageType.ElementId)
                {
                    continue;
                }
                var pn = p.Definition?.Name ?? "";
                if (pn.Contains("Glass", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("Glazing", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("玻璃", StringComparison.OrdinalIgnoreCase))
                {
                    if (p.AsElementId() != gId) p.Set(gId);
                }
                else if (pn.Contains("Frame", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("Sash", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("Mullion", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("Trim", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("Material", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("框", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("扇", StringComparison.OrdinalIgnoreCase)
                    || pn.Contains("材质", StringComparison.OrdinalIgnoreCase))
                {
                    if (p.AsElementId() != fId) p.Set(fId);
                }
            }
        }

        foreach (var sym in new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol)).OfCategory(BuiltInCategory.OST_Windows).Cast<FamilySymbol>())
        {
            ApplyWindowElementParams(sym, frameId, glassId);
        }
        foreach (var inst in new FilteredElementCollector(doc).OfClass(typeof(FamilyInstance)).OfCategory(BuiltInCategory.OST_Windows).Cast<FamilyInstance>())
        {
            ApplyWindowElementParams(inst, frameId, glassId);
        }
    }

    public static void BindStructuralMaterial(Element inst, string? materialTag)
    {
        var matId = EnsureMaterial(inst.Document, materialTag);
        if (matId == ElementId.InvalidElementId)
        {
            return;
        }

        var matParam = inst.get_Parameter(BuiltInParameter.STRUCTURAL_MATERIAL_PARAM);
        if (matParam is not null && !matParam.IsReadOnly && matParam.AsElementId() != matId)
        {
            matParam.Set(matId);
        }
    }

    private static ElementId EnsureParallelModelPattern(Document doc, string patName, double angleDeg, double spacingMm)
    {
        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(FillPatternElement))
            .Cast<FillPatternElement>()
            .FirstOrDefault(p => string.Equals(p.Name, patName, StringComparison.OrdinalIgnoreCase));
        if (existing is not null)
        {
            return existing.Id;
        }

        var fp = new FillPattern(
            patName,
            FillPatternTarget.Model,
            FillPatternHostOrientation.ToHost,
            UnitConverter.DegToRad(angleDeg),
            UnitConverter.MmToFeet(spacingMm)
        );
        return FillPatternElement.Create(doc, fp).Id;
    }
}
