using System;
using Autodesk.AutoCAD.Runtime;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

[assembly: ExtensionApplication(typeof(AEBridge.AutoCAD.App))]
[assembly: CommandClass(typeof(AEBridge.AutoCAD.BridgeCommands))]

namespace AEBridge.AutoCAD
{
    /// <summary>Loaded automatically from the AEBridge.AutoCAD.bundle (ApplicationPlugins).</summary>
    public class App : IExtensionApplication
    {
        internal static BridgeServer? Server;
        internal static Dispatcher? Dispatcher;
        internal static string Product = "AutoCAD";
        internal static string Version = "";

        public void Initialize()
        {
            try
            {
                Product = Convert.ToString(AcApp.GetSystemVariable("PRODUCT")) ?? "AutoCAD";
                Version = ReleaseYear(Convert.ToString(AcApp.GetSystemVariable("ACADVER")) ?? "");
                Dispatcher = new Dispatcher(); // must be created on the main thread
                Server = new BridgeServer(Dispatcher, Version, Product);
                Server.Start();
            }
            catch (System.Exception ex)
            {
                Log.Error("Initialize failed", ex);
            }
        }

        public void Terminate()
        {
            try { Server?.Stop(); Dispatcher?.Dispose(); } catch { }
        }

        /// <summary>ACADVER "25.0s (LMS Tech)" -> "2025"; "25.1s" -> "2026".</summary>
        internal static string ReleaseYear(string acadver)
        {
            var head = acadver.Split(' ')[0].TrimEnd('s', 'S');
            return head switch
            {
                "25.0" => "2025",
                "25.1" => "2026",
                "26.0" => "2027",
                _ => head,
            };
        }
    }

    public class BridgeCommands
    {
        /// <summary>Type AEBRIDGE in AutoCAD to see the connection status.</summary>
        [CommandMethod("AEBRIDGE")]
        public void Status()
        {
            var ed = AcApp.DocumentManager.MdiActiveDocument?.Editor;
            if (ed == null) return;
            if (App.Server == null)
                ed.WriteMessage("\nAE Bridge is not running. See %USERPROFILE%\\.ae-bridge\\logs\\autocad-bridge.log");
            else
                ed.WriteMessage($"\nAE Bridge MCP: listening on 127.0.0.1:{App.Server.Port} ({App.Product} {App.Version}), requests served: {App.Server.RequestCount}. Connect. Design. Automate.");
        }
    }
}
