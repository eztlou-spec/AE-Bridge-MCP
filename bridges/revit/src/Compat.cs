using System;

namespace AEBridge.Revit
{
    /// <summary>Small helpers that behave the same on .NET 8 (Revit 2025+) and .NET Framework 4.8 (Revit 2023/2024).</summary>
    internal static class Compat
    {
        public static int Clamp(int v, int min, int max) => v < min ? min : v > max ? max : v;
        public static double Clamp(double v, double min, double max) => v < min ? min : v > max ? max : v;

        /// <summary>Constant-time comparison (CryptographicOperations.FixedTimeEquals is .NET Core only).</summary>
        public static bool FixedTimeEquals(byte[] a, byte[] b)
        {
            if (a.Length != b.Length) return false;
            int diff = 0;
            for (int i = 0; i < a.Length; i++) diff |= a[i] ^ b[i];
            return diff == 0;
        }

#if REVIT_INT_IDS
        public static long Val(this Autodesk.Revit.DB.ElementId id) => id.IntegerValue;
        public static Autodesk.Revit.DB.ElementId Id(long v) => new Autodesk.Revit.DB.ElementId((int)v);
#else
        public static long Val(this Autodesk.Revit.DB.ElementId id) => id.Value;
        public static Autodesk.Revit.DB.ElementId Id(long v) => new Autodesk.Revit.DB.ElementId(v);
#endif
    }
}
