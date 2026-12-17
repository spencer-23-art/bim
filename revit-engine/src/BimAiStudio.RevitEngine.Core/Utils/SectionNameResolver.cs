using BimAiStudio.RevitEngine.Core.Models;

namespace BimAiStudio.RevitEngine.Core.Utils;

public static class SectionNameResolver
{
    public static readonly string[] WidthParamAliases = { "bf", "b", "Width", "宽度", "截面宽度", "梁宽", "柱宽", "翼缘宽度" };
    public static readonly string[] DepthParamAliases = { "d", "h", "Depth", "Height", "高度", "截面高度", "梁高", "柱高" };
    public static readonly string[] WebThicknessAliases = { "tw", "t", "Web Thickness", "腹板厚度" };
    public static readonly string[] FlangeThicknessAliases = { "tf", "t", "Flange Thickness", "翼缘厚度" };
    public static readonly string[] DiameterParamAliases = { "OD", "D", "Diameter", "外径", "直径" };
    public static readonly string[] AngleThicknessAliases = { "t", "tw", "Thickness" };
    public static readonly string[] AngleFilletAliases = { "k" };
    public static readonly string[] BackToBackSpaceAliases = { "Space" };

    public static string BuildTypeName(string elementKind, SectionDto section)
    {
        var prefix = elementKind == "column" ? "BimAI_RC_Col" : "BimAI_RC_Beam";
        var shape = (section.Shape ?? "rectangular").ToLowerInvariant();
        if (shape == "h_steel")
        {
            prefix = elementKind == "column" ? "BimAI_Steel_Col" : "BimAI_Steel_Beam";
            return $"{prefix}_H{(int)Math.Round(section.DepthMm ?? 0)}x{(int)Math.Round(section.WidthMm ?? 0)}x{(int)Math.Round(section.WebThicknessMm ?? 0)}x{(int)Math.Round(section.FlangeThicknessMm ?? 0)}";
        }
        if (shape == "pipe_steel")
        {
            prefix = elementKind == "column" ? "BimAI_Pipe_Col" : "BimAI_Pipe_Beam";
            return $"{prefix}_OD{(int)Math.Round(section.DiameterMm ?? section.WidthMm ?? 0)}x{Math.Round(section.WebThicknessMm ?? 5, 1)}";
        }
        if (shape == "angle_steel")
        {
            prefix = elementKind == "column" ? "BimAI_Angle_Col" : "BimAI_Angle_Beam";
            return $"{prefix}_L{(int)Math.Round(section.DepthMm ?? 0)}x{(int)Math.Round(section.WidthMm ?? 0)}x{Math.Round(section.WebThicknessMm ?? 6, 1)}";
        }
        if (shape == "double_angle_steel")
        {
            prefix = elementKind == "column" ? "BimAI_DblAngle_Col" : "BimAI_DblAngle_Beam";
            return $"{prefix}_2L{(int)Math.Round(section.DepthMm ?? 0)}x{(int)Math.Round(section.WidthMm ?? 0)}x{Math.Round(section.WebThicknessMm ?? 8, 1)}";
        }
        if (shape == "channel_steel")
        {
            prefix = elementKind == "column" ? "BimAI_Chan_Col" : "BimAI_Chan_Beam";
            return $"{prefix}_C{(int)Math.Round(section.DepthMm ?? 0)}x{(int)Math.Round(section.WidthMm ?? 0)}x{Math.Round(section.WebThicknessMm ?? 4, 1)}";
        }
        if (shape == "double_channel_steel")
        {
            prefix = elementKind == "column" ? "BimAI_DblChan_Col" : "BimAI_DblChan_Beam";
            return $"{prefix}_2C{(int)Math.Round(section.DepthMm ?? 0)}x{(int)Math.Round(section.WidthMm ?? 0)}x{Math.Round(section.WebThicknessMm ?? 4, 1)}";
        }
        if (shape == "circular")
        {
            return $"{prefix}_D{(int)Math.Round(section.DiameterMm ?? 0)}";
        }
        return $"{prefix}_{(int)Math.Round(section.WidthMm ?? 0)}x{(int)Math.Round(section.DepthMm ?? 0)}";
    }
}
