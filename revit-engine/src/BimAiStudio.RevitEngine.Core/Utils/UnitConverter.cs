namespace BimAiStudio.RevitEngine.Core.Utils;

public static class UnitConverter
{
    public const double MillimetersPerFoot = 304.8;

    public static double MmToFeet(double mm) => mm / MillimetersPerFoot;

    public static double FeetToMm(double feet) => feet * MillimetersPerFoot;

    public static double DegToRad(double degrees) => degrees * (Math.PI / 180.0);

    public static double RadToDeg(double radians) => radians * (180.0 / Math.PI);
}
