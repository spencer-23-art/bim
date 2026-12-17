using Autodesk.Revit.DB;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Families;

public static class StructuralFamilyManager
{
    private const string RvtUsBase = @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US";

    private const string DefaultColumnRfa = RvtUsBase + @"\Structural Columns\Concrete\M_Concrete-Rectangular-Column.rfa";
    private const string DefaultSteelColumnRfa = RvtUsBase + @"\Structural Columns\Steel\M_WWF-Welded Wide Flange-Column.rfa";
    private const string ChannelColumnRfa = RvtUsBase + @"\Structural Columns\Steel\M_C-Channel-Column.rfa";
    private const string DoubleChannelColumnRfa = RvtUsBase + @"\Structural Columns\Steel\M_Double C-Channel-Column.rfa";
    private const string PipeColumnRfa = RvtUsBase + @"\Structural Columns\Steel\M_Pipe-Column.rfa";

    private const string DefaultBeamRfa = RvtUsBase + @"\Structural Framing\Concrete\M_Concrete-Rectangular Beam.rfa";
    private const string DefaultSteelBeamRfa = RvtUsBase + @"\Structural Framing\Steel\M_WWF-Welded Wide Flange.rfa";
    private const string PipeBeamRfa = RvtUsBase + @"\Structural Framing\Steel\M_HSS-Round Structural Tubing.rfa";
    private const string AngleBeamRfa = RvtUsBase + @"\Structural Framing\Steel\M_L-Angle.rfa";
    private const string DoubleAngleBeamRfa = RvtUsBase + @"\Structural Framing\Steel\M_LL-Double Angle.rfa";
    private const string ChannelBeamRfa = RvtUsBase + @"\Structural Framing\Steel\M_C-Channel.rfa";
    private const string DoubleChannelBeamRfa = RvtUsBase + @"\Structural Framing\Steel\M_Double C-Channel.rfa";

    public static FamilySymbol EnsureSectionSymbol(
        Document doc,
        BuiltInCategory category,
        string elementKind,
        SectionDto section)
    {
        var targetTypeName = SectionNameResolver.BuildTypeName(elementKind, section);
        var shape = (section.Shape ?? "rectangular").ToLowerInvariant();

        // 1. Check if exact custom type already exists
        var existing = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(category)
            .Cast<FamilySymbol>()
            .FirstOrDefault(s => string.Equals(s.Name, targetTypeName, StringComparison.OrdinalIgnoreCase));

        if (existing is not null)
        {
            if (!existing.IsActive) existing.Activate();
            return existing;
        }

        // 2. Find an existing family symbol in document or load native Revit 2027 RFA
        var baseSymbol = FindBaseSymbol(doc, category, shape);
        if (baseSymbol is null)
        {
            var (rfaPath, seedTypeName) = ResolveRfaAndSeed(category, shape);
            if (!File.Exists(rfaPath))
            {
                throw new FileNotFoundException($"Required Revit structural family not found: {rfaPath}");
            }

            if (!string.IsNullOrEmpty(seedTypeName) && doc.LoadFamilySymbol(rfaPath, seedTypeName, out var symBySeed) && symBySeed is not null)
            {
                baseSymbol = symBySeed;
            }
            else if (doc.LoadFamily(rfaPath, out var loadedFamily) && loadedFamily is not null)
            {
                var firstId = loadedFamily.GetFamilySymbolIds().FirstOrDefault();
                if (firstId is not null && firstId != ElementId.InvalidElementId)
                {
                    baseSymbol = doc.GetElement(firstId) as FamilySymbol;
                }
            }
        }

        if (baseSymbol is null)
        {
            throw new InvalidOperationException($"No base FamilySymbol available for {category} ({shape}).");
        }

        if (baseSymbol.Duplicate(targetTypeName) is not FamilySymbol newSymbol)
        {
            throw new InvalidOperationException($"Failed to duplicate FamilySymbol '{baseSymbol.Name}' as '{targetTypeName}'.");
        }

        SetDimensionParameters(newSymbol, section);
        if (!newSymbol.IsActive)
        {
            newSymbol.Activate();
        }
        doc.Regenerate();
        return newSymbol;
    }

    private static (string RfaPath, string SeedTypeName) ResolveRfaAndSeed(BuiltInCategory category, string shape)
    {
        if (category == BuiltInCategory.OST_StructuralColumns)
        {
            if (shape == "channel_steel" && File.Exists(ChannelColumnRfa)) return (ChannelColumnRfa, "C380X74");
            if (shape == "double_channel_steel" && File.Exists(DoubleChannelColumnRfa)) return (DoubleChannelColumnRfa, "2C380X74");
            if (shape == "pipe_steel" && File.Exists(PipeColumnRfa)) return (PipeColumnRfa, "");
            if (IsSteelShape(shape) && File.Exists(DefaultSteelColumnRfa)) return (DefaultSteelColumnRfa, "");
            return (DefaultColumnRfa, "");
        }

        return shape switch
        {
            "pipe_steel" when File.Exists(PipeBeamRfa) => (PipeBeamRfa, "HSS508X12.7"),
            "angle_steel" when File.Exists(AngleBeamRfa) => (AngleBeamRfa, "L203X203X28.6"),
            "double_angle_steel" when File.Exists(DoubleAngleBeamRfa) => (DoubleAngleBeamRfa, "2L203X203X28.6"),
            "channel_steel" when File.Exists(ChannelBeamRfa) => (ChannelBeamRfa, "C380X74"),
            "double_channel_steel" when File.Exists(DoubleChannelBeamRfa) => (DoubleChannelBeamRfa, "2C380X74"),
            _ when IsSteelShape(shape) && File.Exists(DefaultSteelBeamRfa) => (DefaultSteelBeamRfa, ""),
            _ => (DefaultBeamRfa, ""),
        };
    }

    private static bool IsSteelShape(string shape) => shape is
        "h_steel" or "pipe_steel" or "angle_steel" or "double_angle_steel" or "channel_steel" or "double_channel_steel";

    private static FamilySymbol? FindBaseSymbol(Document doc, BuiltInCategory category, string shape)
    {
        var symbols = new FilteredElementCollector(doc)
            .OfClass(typeof(FamilySymbol))
            .OfCategory(category)
            .Cast<FamilySymbol>()
            .ToList();

        if (shape == "pipe_steel")
        {
            return symbols.FirstOrDefault(s =>
                s.FamilyName.Contains("HSS-Round", StringComparison.OrdinalIgnoreCase)
                || s.FamilyName.Contains("Pipe", StringComparison.OrdinalIgnoreCase));
        }
        if (shape == "angle_steel")
        {
            return symbols.FirstOrDefault(s =>
                s.FamilyName.Contains("L-Angle", StringComparison.OrdinalIgnoreCase)
                && !s.FamilyName.Contains("Double", StringComparison.OrdinalIgnoreCase));
        }
        if (shape == "double_angle_steel")
        {
            return symbols.FirstOrDefault(s =>
                s.FamilyName.Contains("Double Angle", StringComparison.OrdinalIgnoreCase));
        }
        if (shape == "channel_steel")
        {
            return symbols.FirstOrDefault(s =>
                s.FamilyName.Contains("C-Channel", StringComparison.OrdinalIgnoreCase)
                && !s.FamilyName.Contains("Double", StringComparison.OrdinalIgnoreCase));
        }
        if (shape == "double_channel_steel")
        {
            return symbols.FirstOrDefault(s =>
                s.FamilyName.Contains("Double C-Channel", StringComparison.OrdinalIgnoreCase));
        }
        if (shape == "h_steel")
        {
            return symbols.FirstOrDefault(s =>
                s.FamilyName.Contains("WWF", StringComparison.OrdinalIgnoreCase)
                || s.FamilyName.Contains("Wide Flange", StringComparison.OrdinalIgnoreCase)
                || s.FamilyName.Contains("H", StringComparison.OrdinalIgnoreCase)
                || s.FamilyName.Contains("钢", StringComparison.OrdinalIgnoreCase));
        }

        return symbols.FirstOrDefault(s =>
                   s.FamilyName.Contains("Concrete", StringComparison.OrdinalIgnoreCase)
                   || s.FamilyName.Contains("Rectangular", StringComparison.OrdinalIgnoreCase)
                   || s.FamilyName.Contains("混凝土", StringComparison.OrdinalIgnoreCase)
                   || s.FamilyName.Contains("矩形", StringComparison.OrdinalIgnoreCase))
               ?? symbols.FirstOrDefault();
    }

    private static void SetDimensionParameters(FamilySymbol symbol, SectionDto section)
    {
        var shape = (section.Shape ?? "rectangular").ToLowerInvariant();
        if (shape == "pipe_steel")
        {
            var od = section.DiameterMm ?? section.WidthMm ?? section.DepthMm ?? 121.0;
            var t = Math.Max(3.0, section.WebThicknessMm ?? 4.0);
            TrySetParameter(symbol, SectionNameResolver.DiameterParamAliases, UnitConverter.MmToFeet(od));
            TrySetParameter(symbol, SectionNameResolver.AngleThicknessAliases, UnitConverter.MmToFeet(t));
            return;
        }
        if (shape is "angle_steel" or "double_angle_steel")
        {
            var d = section.DepthMm ?? 80.0;
            var b = section.WidthMm ?? d;
            var t = Math.Max(4.0, section.WebThicknessMm ?? 6.0);
            TrySetParameter(symbol, SectionNameResolver.DepthParamAliases, UnitConverter.MmToFeet(d));
            TrySetParameter(symbol, SectionNameResolver.WidthParamAliases, UnitConverter.MmToFeet(b));
            TrySetParameter(symbol, SectionNameResolver.AngleThicknessAliases, UnitConverter.MmToFeet(t));
            TrySetParameter(symbol, SectionNameResolver.AngleFilletAliases, UnitConverter.MmToFeet(t * 2.0));
            if (shape == "double_angle_steel")
            {
                TrySetParameter(symbol, SectionNameResolver.BackToBackSpaceAliases, UnitConverter.MmToFeet(10.0));
            }
            return;
        }
        if (shape is "channel_steel" or "double_channel_steel")
        {
            var d = section.DepthMm ?? 200.0;
            var bf = section.WidthMm ?? 75.0;
            var tw = Math.Max(4.0, section.WebThicknessMm ?? 5.0);
            var tf = Math.Max(5.0, section.FlangeThicknessMm ?? 6.0);
            TrySetParameter(symbol, SectionNameResolver.DepthParamAliases, UnitConverter.MmToFeet(d));
            TrySetParameter(symbol, SectionNameResolver.WidthParamAliases, UnitConverter.MmToFeet(bf));
            TrySetParameter(symbol, SectionNameResolver.WebThicknessAliases, UnitConverter.MmToFeet(tw));
            TrySetParameter(symbol, SectionNameResolver.FlangeThicknessAliases, UnitConverter.MmToFeet(tf));
            if (shape == "double_channel_steel")
            {
                TrySetParameter(symbol, SectionNameResolver.BackToBackSpaceAliases, UnitConverter.MmToFeet(10.0));
            }
            return;
        }

        if (section.WidthMm is > 0)
        {
            TrySetParameter(symbol, SectionNameResolver.WidthParamAliases, UnitConverter.MmToFeet(section.WidthMm.Value));
        }
        if (section.DepthMm is > 0)
        {
            TrySetParameter(symbol, SectionNameResolver.DepthParamAliases, UnitConverter.MmToFeet(section.DepthMm.Value));
        }
        if (section.WebThicknessMm is > 0)
        {
            TrySetParameter(symbol, SectionNameResolver.WebThicknessAliases, UnitConverter.MmToFeet(section.WebThicknessMm.Value));
        }
        if (section.FlangeThicknessMm is > 0)
        {
            TrySetParameter(symbol, SectionNameResolver.FlangeThicknessAliases, UnitConverter.MmToFeet(section.FlangeThicknessMm.Value));
        }
    }

    private static void TrySetParameter(Element elem, IEnumerable<string> aliases, double valueFeet)
    {
        foreach (var name in aliases)
        {
            var p = elem.LookupParameter(name);
            if (p is not null && !p.IsReadOnly && p.StorageType == StorageType.Double)
            {
                try
                {
                    p.Set(valueFeet);
                }
                catch
                {
                    // Skip invalid parameter assignment and try next alias or keep family default
                }
                return;
            }
        }
    }
}
