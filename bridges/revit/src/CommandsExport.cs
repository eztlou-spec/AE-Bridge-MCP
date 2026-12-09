using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using Autodesk.Revit.DB;

namespace AEBridge.Revit
{
    internal static partial class Commands
    {
        private static string Folder(Ctx c, string sub)
        {
            var f = c.Str("folder") ?? Path.Combine(Paths.OutputDir, sub);
            if (!Path.IsPathRooted(f)) throw new BridgeException("invalid_argument", "folder must be an absolute path");
            Directory.CreateDirectory(f);
            return f;
        }

        private static string SafeName(string? n, string fallback) =>
            string.Concat((string.IsNullOrWhiteSpace(n) ? fallback : n!).Split(Path.GetInvalidFileNameChars())).Trim();

        private static List<ElementId> ViewIds(Ctx c)
        {
            var ids = c.Ids("view_ids");
            if (ids.Count == 0)
            {
                var v = c.App.ActiveUIDocument?.ActiveView ?? throw new BridgeException("no_view", "No active view; pass view_ids.");
                ids.Add(v.Id);
            }
            return ids;
        }

        private static JsonArray NewFiles(string folder, DateTime since) =>
            new JsonArray(new DirectoryInfo(folder).GetFiles().Where(f => f.LastWriteTime >= since.AddSeconds(-2))
                .Select(f => (JsonNode?)f.FullName).ToArray());

        private static JsonObject ExportDwg(Ctx c)
        {
            var folder = Folder(c, "dwg");
            var name = SafeName(c.Str("name"), c.Doc.Title + "-" + DateTime.Now.ToString("yyyyMMdd-HHmmss"));
            var start = DateTime.Now;
            var opt = new DWGExportOptions { MergedViews = c.Bool("merged_views", true) };
            if (!c.Doc.Export(folder, name, ViewIds(c), opt))
                throw new BridgeException("export_failed", "Revit reported that the DWG export failed.");
            return new JsonObject { ["files"] = NewFiles(folder, start) };
        }

        private static JsonObject ExportIfc(Ctx c)
        {
            var folder = Folder(c, "ifc");
            var name = SafeName(c.Str("name"), c.Doc.Title + "-" + DateTime.Now.ToString("yyyyMMdd-HHmmss"));
            var opt = new IFCExportOptions
            {
                FileVersion = (c.Str("version") ?? "IFC4").ToUpperInvariant() switch
                {
                    "IFC2X3" => IFCVersion.IFC2x3CV2,
                    "IFC4" => IFCVersion.IFC4RV,
                    _ => IFCVersion.IFC4RV,
                },
            };
            var start = DateTime.Now;
            // IFC export requires an open transaction; it is rolled back so the model is not changed.
            using (var t = new Transaction(c.Doc, "AE Bridge: IFC export"))
            {
                t.Start();
                bool ok = c.Doc.Export(folder, name, opt);
                t.RollBack();
                if (!ok) throw new BridgeException("export_failed", "Revit reported that the IFC export failed.");
            }
            return new JsonObject { ["files"] = NewFiles(folder, start) };
        }

        private static JsonObject ExportImage(Ctx c)
        {
            var folder = Folder(c, "images");
            var name = SafeName(c.Str("name"), "view-" + DateTime.Now.ToString("yyyyMMdd-HHmmss"));
            var start = DateTime.Now;
            var opt = new ImageExportOptions
            {
                ZoomType = ZoomFitType.FitToPage,
                PixelSize = Compat.Clamp(c.Int("pixel_size", 1600), 256, 8000),
                FilePath = Path.Combine(folder, name),
                FitDirection = FitDirectionType.Horizontal,
                HLRandWFViewsFileType = ImageFileType.PNG,
                ShadowViewsFileType = ImageFileType.PNG,
                ImageResolution = ImageResolution.DPI_150,
                ExportRange = ExportRange.SetOfViews,
            };
            opt.SetViewsAndSheets(ViewIds(c));
            c.Doc.ExportImage(opt);
            var files = NewFiles(folder, start);
            if (files.Count == 0) throw new BridgeException("export_failed", "No image was written.");
            return new JsonObject { ["files"] = files };
        }
    }
}
