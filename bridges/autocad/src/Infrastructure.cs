using System;
using System.Collections.Concurrent;
using System.IO;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading.Tasks;

namespace AEBridge.AutoCAD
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
        public static string LogFile { get { var p = Path.Combine(Home, "logs"); Directory.CreateDirectory(p); return Path.Combine(p, "autocad-bridge.log"); } }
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
                    if (File.Exists(f) && new FileInfo(f).Length > 2_000_000) { File.Copy(f, f + ".1", true); File.Delete(f); }
                    File.AppendAllText(f, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} [{level}] {msg}{Environment.NewLine}", Encoding.UTF8);
                }
            }
            catch { /* logging must never break AutoCAD */ }
        }
    }

    internal class BridgeException : Exception
    {
        public string Code { get; }
        public BridgeException(string code, string message) : base(message) { Code = code; }
    }

    /// <summary>
    /// Runs requests on AutoCAD's main thread. Socket threads enqueue work; a WinForms timer
    /// created on the main thread drains the queue (application context, so writes lock the document).
    /// </summary>
    internal sealed class Dispatcher : IDisposable
    {
        private readonly ConcurrentQueue<(string Method, JsonObject Params, TaskCompletionSource<JsonNode?> Tcs)> _queue = new();
        private readonly System.Windows.Forms.Timer _timer;
        private bool _busy;

        public Dispatcher()
        {
            _timer = new System.Windows.Forms.Timer { Interval = 50 };
            _timer.Tick += (_, _) => Drain();
            _timer.Start();
        }

        public Task<JsonNode?> Submit(string method, JsonObject prm)
        {
            var tcs = new TaskCompletionSource<JsonNode?>(TaskCreationOptions.RunContinuationsAsynchronously);
            _queue.Enqueue((method, prm, tcs));
            return tcs.Task;
        }

        private void Drain()
        {
            if (_busy) return; // a modal UI inside a handler can re-enter the message loop
            _busy = true;
            try
            {
                while (_queue.TryDequeue(out var item))
                {
                    try { item.Tcs.SetResult(Commands.Run(item.Method, item.Params)); }
                    catch (Exception ex) { item.Tcs.SetException(ex); }
                }
            }
            finally { _busy = false; }
        }

        public void Dispose()
        {
            _timer.Stop();
            _timer.Dispose();
        }
    }
}
