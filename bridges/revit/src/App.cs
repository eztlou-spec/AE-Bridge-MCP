using System;
using System.IO;
using System.Reflection;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace AEBridge.Revit
{
    /// <summary>
    /// Revit entry point. Starts a localhost-only TCP listener and executes every request
    /// inside a valid Revit API context through an ExternalEvent.
    /// </summary>
    public class App : IExternalApplication
    {
        internal static BridgeServer? Server;
        internal static Dispatcher? Dispatcher;
        internal static string RevitVersion = "";

        public Result OnStartup(UIControlledApplication application)
        {
            try
            {
                RevitVersion = application.ControlledApplication.VersionNumber;
                Log.Info($"AE Bridge starting in Revit {RevitVersion} ({application.ControlledApplication.VersionBuild})");
                Dispatcher = new Dispatcher();
                Server = new BridgeServer(Dispatcher, RevitVersion);
                Server.Start();
                CreateRibbon(application);
                return Result.Succeeded;
            }
            catch (Exception ex)
            {
                Log.Error("Startup failed", ex);
                return Result.Failed;
            }
        }

        public Result OnShutdown(UIControlledApplication application)
        {
            try { Server?.Stop(); } catch (Exception ex) { Log.Error("Shutdown", ex); }
            return Result.Succeeded;
        }

        private static void CreateRibbon(UIControlledApplication app)
        {
            const string tab = "AE Bridge";
            try { app.CreateRibbonTab(tab); } catch { /* already exists */ }
            RibbonPanel panel = app.CreateRibbonPanel(tab, "Connection");
            var data = new PushButtonData("AEBridgeStatus", "Bridge\nStatus",
                Assembly.GetExecutingAssembly().Location, typeof(StatusCommand).FullName)
            {
                ToolTip = "Shows whether AI assistants can reach this Revit session through AE Bridge MCP."
            };
            panel.AddItem(data);
        }
    }

    [Transaction(TransactionMode.ReadOnly)]
    public class StatusCommand : IExternalCommand
    {
        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            var s = App.Server;
            string text = s == null
                ? "AE Bridge is not running."
                : $"AE Bridge is listening on 127.0.0.1:{s.Port}\n" +
                  $"Requests handled: {s.RequestCount}\n" +
                  $"Token file: {(File.Exists(Paths.TokenFile) ? "found" : "MISSING - run 'ae-bridge setup'")}\n" +
                  $"Log: {Paths.LogFile}";
            TaskDialog.Show("AE Bridge MCP", text);
            return Result.Succeeded;
        }
    }
}
