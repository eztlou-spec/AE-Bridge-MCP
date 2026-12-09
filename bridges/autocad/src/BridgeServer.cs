using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;

namespace AEBridge.AutoCAD
{
    /// <summary>Localhost-only JSON-lines server; identical protocol to the Revit add-in.</summary>
    internal sealed class BridgeServer
    {
        public const int ProtocolVersion = 1;
        public const int FirstPort = 48910;
        public const int PortCount = 20;
        private const int MaxRequestBytes = 16 * 1024 * 1024;
        private static readonly TimeSpan RequestTimeout = TimeSpan.FromMinutes(10);

        private readonly Dispatcher _dispatcher;
        private readonly string _version;
        private readonly string _product;
        private TcpListener? _listener;
        private CancellationTokenSource? _cts;
        private string? _announceFile;
        private int _requests;

        public int Port { get; private set; }
        public int RequestCount => _requests;

        public BridgeServer(Dispatcher dispatcher, string version, string product)
        {
            _dispatcher = dispatcher;
            _version = version;
            _product = product;
        }

        public void Start()
        {
            for (int p = FirstPort; p < FirstPort + PortCount; p++)
            {
                try
                {
                    var l = new TcpListener(IPAddress.Loopback, p) { ExclusiveAddressUse = true };
                    l.Start();
                    _listener = l;
                    Port = p;
                    break;
                }
                catch (SocketException) { }
            }
            if (_listener == null) throw new InvalidOperationException($"No free port in {FirstPort}-{FirstPort + PortCount - 1}");
            _cts = new CancellationTokenSource();
            Announce();
            Task.Run(() => AcceptLoop(_cts.Token));
            Log.Info($"{_product} {_version}: listening on 127.0.0.1:{Port}");
        }

        public void Stop()
        {
            _cts?.Cancel();
            try { _listener?.Stop(); } catch { }
            try { if (_announceFile != null && File.Exists(_announceFile)) File.Delete(_announceFile); } catch { }
            Log.Info("Stopped");
        }

        private void Announce()
        {
            var pid = Process.GetCurrentProcess().Id;
            _announceFile = Path.Combine(Paths.BridgesDir, $"autocad-{pid}.json");
            var o = new JsonObject
            {
                ["app"] = "autocad",
                ["version"] = _version,
                ["pid"] = pid,
                ["port"] = Port,
                ["protocol"] = ProtocolVersion,
                ["product"] = _product,
                ["bridge_version"] = typeof(BridgeServer).Assembly.GetName().Version?.ToString(),
                ["started"] = DateTime.Now.ToString("s"),
            };
            File.WriteAllText(_announceFile, o.ToJsonString(), new UTF8Encoding(false));
        }

        private async Task AcceptLoop(CancellationToken ct)
        {
            while (!ct.IsCancellationRequested)
            {
                TcpClient client;
                try { client = await _listener!.AcceptTcpClientAsync(ct); }
                catch (OperationCanceledException) { return; }
                catch (ObjectDisposedException) { return; }
                catch (Exception ex) { Log.Error("Accept", ex); continue; }
                _ = Task.Run(() => Handle(client, ct));
            }
        }

        private async Task Handle(TcpClient client, CancellationToken ct)
        {
            using (client)
            {
                var stream = client.GetStream();
                string id = "";
                JsonObject response;
                try
                {
                    var line = await ReadLine(stream, ct);
                    if (line == null) return;
                    JsonObject req;
                    try { req = JsonNode.Parse(line) as JsonObject ?? throw new JsonException("not an object"); }
                    catch (JsonException) { return; }

                    id = req["id"]?.GetValue<string>() ?? "";
                    if (!TokenOk(req["token"]?.GetValue<string>()))
                    {
                        Log.Info("Rejected request with invalid token");
                        response = Error(id, "unauthorized", "Invalid or missing token. Run 'ae-bridge setup' and restart AutoCAD if the token was rotated.");
                    }
                    else
                    {
                        var method = req["method"]?.GetValue<string>() ?? "";
                        var prm = req["params"] as JsonObject ?? new JsonObject();
                        Interlocked.Increment(ref _requests);
                        if (method == "bridge.ping")
                            response = Ok(id, new JsonObject { ["pong"] = true, ["app"] = "autocad", ["version"] = _version, ["port"] = Port });
                        else if (method == "bridge.methods")
                            response = Ok(id, new JsonObject { ["methods"] = new JsonArray(Commands.Names()) });
                        else if (!Commands.Exists(method))
                            response = Error(id, "unknown_method", $"Unknown method '{method}'.");
                        else
                        {
                            var task = _dispatcher.Submit(method, (JsonObject)prm.DeepClone());
                            var done = await Task.WhenAny(task, Task.Delay(RequestTimeout, ct));
                            response = done != task
                                ? Error(id, "timeout", "AutoCAD did not run the request in time. Finish or cancel the active command (Esc) and try again.")
                                : Ok(id, await task);
                        }
                    }
                }
                catch (BridgeException bex) { response = Error(id, bex.Code, bex.Message); }
                catch (Exception ex) when (ex.GetType().FullName?.StartsWith("Autodesk.AutoCAD") == true)
                {
                    Log.Error("AutoCAD API error", ex);
                    response = Error(id, "autocad_api", ex.Message);
                }
                catch (ArgumentException aex) { response = Error(id, "invalid_argument", aex.Message); }
                catch (Exception ex)
                {
                    Log.Error("Request failed", ex);
                    response = Error(id, "internal", ex.Message);
                }

                try
                {
                    var bytes = Encoding.UTF8.GetBytes(response.ToJsonString() + "\n");
                    await stream.WriteAsync(bytes, 0, bytes.Length, ct);
                }
                catch (Exception ex) { Log.Error("Write response", ex); }
            }
        }

        private static async Task<string?> ReadLine(NetworkStream stream, CancellationToken ct)
        {
            var buf = new MemoryStream();
            var one = new byte[8192];
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
            timeout.CancelAfter(TimeSpan.FromSeconds(30));
            while (true)
            {
                int n = await stream.ReadAsync(one, 0, one.Length, timeout.Token);
                if (n <= 0) break;
                int nl = Array.IndexOf(one, (byte)'\n', 0, n);
                if (nl >= 0) { buf.Write(one, 0, nl); break; }
                buf.Write(one, 0, n);
                if (buf.Length > MaxRequestBytes) throw new BridgeException("too_large", "Request too large");
            }
            return buf.Length == 0 ? null : Encoding.UTF8.GetString(buf.ToArray());
        }

        private static bool TokenOk(string? given)
        {
            if (string.IsNullOrEmpty(given)) return false;
            string expected;
            try { expected = File.ReadAllText(Paths.TokenFile).Trim(); }
            catch { return false; }
            if (expected.Length < 32) return false;
            var a = Encoding.UTF8.GetBytes(given);
            var b = Encoding.UTF8.GetBytes(expected);
            return a.Length == b.Length && CryptographicOperations.FixedTimeEquals(a, b);
        }

        private static JsonObject Ok(string id, JsonNode? result) => new JsonObject { ["id"] = id, ["ok"] = true, ["result"] = result };

        private static JsonObject Error(string id, string code, string message) =>
            new JsonObject { ["id"] = id, ["ok"] = false, ["error"] = new JsonObject { ["code"] = code, ["message"] = message } };
    }
}
