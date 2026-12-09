using System;
using System.IO;
using System.Text;

namespace AEBridge.Revit
{
    internal static class Paths
    {
        public static string Home
        {
            get
            {
                var env = Environment.GetEnvironmentVariable("AE_BRIDGE_HOME");
                var p = string.IsNullOrWhiteSpace(env)
                    ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".ae-bridge")
                    : env;
                Directory.CreateDirectory(p);
                return p;
            }
        }

        public static string TokenFile => Path.Combine(Home, "token");
        public static string BridgesDir { get { var p = Path.Combine(Home, "bridges"); Directory.CreateDirectory(p); return p; } }
        public static string LogFile { get { var p = Path.Combine(Home, "logs"); Directory.CreateDirectory(p); return Path.Combine(p, "revit-bridge.log"); } }

        public static string OutputDir
        {
            get
            {
                var env = Environment.GetEnvironmentVariable("AE_BRIDGE_OUTPUT");
                var p = string.IsNullOrWhiteSpace(env)
                    ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "AE-Bridge")
                    : env;
                Directory.CreateDirectory(p);
                return p;
            }
        }
    }

    internal static class Log
    {
        private static readonly object Gate = new object();

        public static void Info(string msg) => Write("INFO", msg);
        public static void Error(string msg, Exception? ex = null) => Write("ERROR", ex == null ? msg : $"{msg}: {ex}");

        private static void Write(string level, string msg)
        {
            try
            {
                lock (Gate)
                {
                    var f = Paths.LogFile;
                    if (File.Exists(f) && new FileInfo(f).Length > 2_000_000)
                        File.Copy(f, f + ".1", true);
                    if (File.Exists(f) && new FileInfo(f).Length > 2_000_000)
                        File.Delete(f);
                    File.AppendAllText(f, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} [{level}] {msg}{Environment.NewLine}", Encoding.UTF8);
                }
            }
            catch { /* logging must never break Revit */ }
        }
    }

    /// <summary>Error with a stable code returned to the MCP server.</summary>
    internal class BridgeException : Exception
    {
        public string Code { get; }
        public BridgeException(string code, string message) : base(message) { Code = code; }
    }
}
