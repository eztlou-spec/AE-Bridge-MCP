using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace AEBridge.Revit
{
    /// <summary>Per-request context: resolves documents, units, parameters and JSON output.</summary>
    internal class Ctx
    {
        public UIApplication App { get; }
        public JsonObject P { get; }
        public Document Doc => _doc ??= ResolveDoc();
        public double F { get; }           // internal feet per user unit
        public string Units { get; }
        public List<string> Warnings { get; } = new List<string>();
        private Document? _doc;

        public Ctx(UIApplication app, JsonObject p)
        {
            App = app;
            P = p;
            Units = (Str("units") ?? "m").ToLowerInvariant();
            F = Units switch
            {
                "m" => 1.0 / 0.3048,
                "cm" => 1.0 / 30.48,
                "mm" => 1.0 / 304.8,
                "ft" => 1.0,
                "in" => 1.0 / 12.0,
                _ => throw new BridgeException("invalid_argument", $"Unknown units '{Units}'. Use m, cm, mm, ft or in.")
            };
        }

        private Document ResolveDoc()
        {
            var title = Str("document");
            if (!string.IsNullOrEmpty(title))
            {
                foreach (Document d in App.Application.Documents)
                    if (!d.IsLinked && (d.Title.Equals(title, StringComparison.OrdinalIgnoreCase) || d.PathName.Equals(title, StringComparison.OrdinalIgnoreCase)))
                        return d;
                throw new BridgeException("not_found", $"No open document named '{title}'.");
            }
            var ui = App.ActiveUIDocument;
            if (ui?.Document == null)
                throw new BridgeException("no_document", "No project is open in Revit. Open or create a project first.");
            return ui.Document;
        }

        // ----- parameter accessors -----
        public bool Has(string k) => P.ContainsKey(k) && P[k] != null;
        public string? Str(string k) => P[k] is JsonValue v && v.TryGetValue<string>(out var s) ? s : P[k]?.ToString();
        public string Req(string k) => Str(k) ?? throw new BridgeException("invalid_argument", $"Missing '{k}'.");
        public double Num(string k, double def) => P[k] is JsonValue v && v.TryGetValue<double>(out var d) ? d : def;
        public double ReqNum(string k) => P[k] is JsonValue v && v.TryGetValue<double>(out var d) ? d : throw new BridgeException("invalid_argument", $"Missing number '{k}'.");
        public bool Bool(string k, bool def) => P[k] is JsonValue v && v.TryGetValue<bool>(out var b) ? b : def;
        public int Int(string k, int def) => P[k] is JsonValue v && v.TryGetValue<int>(out var i) ? i : def;
        /// <summary>A length in user units converted to Revit internal feet.</summary>
        public double Len(string k, double defUser) => Num(k, defUser) * F;
        public double ReqLen(string k) => ReqNum(k) * F;

        public XYZ Pt(JsonNode? n, string what = "point")
        {
            if (n is JsonArray a && (a.Count == 2 || a.Count == 3))
                return new XYZ(a[0]!.GetValue<double>() * F, a[1]!.GetValue<double>() * F, a.Count == 3 ? a[2]!.GetValue<double>() * F : 0);
            if (n is JsonObject o && o["x"] != null && o["y"] != null)
                return new XYZ(o["x"]!.GetValue<double>() * F, o["y"]!.GetValue<double>() * F, (o["z"]?.GetValue<double>() ?? 0) * F);
            throw new BridgeException("invalid_argument", $"'{what}' must be [x, y] or [x, y, z] in {Units}.");
        }

        public XYZ ReqPt(string k) => Has(k) ? Pt(P[k], k) : throw new BridgeException("invalid_argument", $"Missing point '{k}'.");

        public List<XYZ> Pts(string k)
        {
            if (P[k] is not JsonArray a) throw new BridgeException("invalid_argument", $"'{k}' must be a list of points.");
            return a.Select(n => Pt(n, k)).ToList();
        }

        public List<ElementId> Ids(string k)
        {
            var list = new List<ElementId>();
            if (P[k] is JsonArray a)
                foreach (var n in a) list.Add(new ElementId(n!.GetValue<long>()));
            else if (P[k] is JsonValue v && v.TryGetValue<long>(out var one))
                list.Add(new ElementId(one));
            return list;
        }

        public Element Elem(long id) => Doc.GetElement(new ElementId(id))
            ?? throw new BridgeException("not_found", $"Element {id} does not exist in '{Doc.Title}'.");

        // ----- output helpers -----
        public double Out(double internalValue) => Math.Round(internalValue / F, 6);
        public JsonArray OutPt(XYZ p) => new JsonArray(Out(p.X), Out(p.Y), Out(p.Z));

        public JsonObject ElemJson(Element e)
        {
            var o = new JsonObject
            {
                ["id"] = e.Id.Value,
                ["name"] = e.Name,
                ["category"] = e.Category?.Name,
            };
            var typeId = e.GetTypeId();
            if (typeId != ElementId.InvalidElementId && Doc.GetElement(typeId) is ElementType t)
            {
                o["type"] = t.Name;
                o["type_id"] = typeId.Value;
                if (t is FamilySymbol fs) o["family"] = fs.FamilyName;
            }
            if (e.LevelId != ElementId.InvalidElementId && Doc.GetElement(e.LevelId) is Level lv)
                o["level"] = lv.Name;
            switch (e.Location)
            {
                case LocationPoint lp:
                    o["location"] = new JsonObject { ["point"] = OutPt(lp.Point) };
                    break;
                case LocationCurve lc when lc.Curve.IsBound:
                    o["location"] = new JsonObject
                    {
                        ["start"] = OutPt(lc.Curve.GetEndPoint(0)),
                        ["end"] = OutPt(lc.Curve.GetEndPoint(1)),
                        ["length"] = Out(lc.Curve.Length),
                    };
                    break;
            }
            return o;
        }

        public JsonObject Result(JsonObject o)
        {
            o["units"] = Units;
            if (Warnings.Count > 0) o["revit_warnings"] = new JsonArray(Warnings.Select(w => (JsonNode?)w).ToArray());
            return o;
        }

        // ----- lookups -----
        public Category Cat(string name)
        {
            var n = name.Trim();
            var key = n.StartsWith("OST_", StringComparison.OrdinalIgnoreCase) ? n : "OST_" + n.Replace(" ", "");
            if (Enum.TryParse<BuiltInCategory>(key, true, out var bic))
            {
                var c = Category.GetCategory(Doc, bic);
                if (c != null) return c;
            }
            foreach (Category c in Doc.Settings.Categories)
                if (c.Name.Equals(n, StringComparison.OrdinalIgnoreCase)) return c;
            throw new BridgeException("not_found", $"Unknown category '{name}'. Examples: Walls, Doors, Windows, Floors, Furniture, StructuralColumns, Rooms.");
        }

        public Level GetLevel(string key = "level")
        {
            var levels = new FilteredElementCollector(Doc).OfClass(typeof(Level)).Cast<Level>().OrderBy(l => l.Elevation).ToList();
            if (levels.Count == 0) throw new BridgeException("not_found", "The project has no levels.");
            var v = Str(key);
            if (string.IsNullOrEmpty(v)) return levels[0];
            if (long.TryParse(v, out var id) && Doc.GetElement(new ElementId(id)) is Level byId) return byId;
            return levels.FirstOrDefault(l => l.Name.Equals(v, StringComparison.OrdinalIgnoreCase))
                ?? throw new BridgeException("not_found", $"Level '{v}' not found. Levels: {string.Join(", ", levels.Select(l => l.Name))}");
        }

        /// <summary>Find an element type by id, "Family : Type", or type name (optionally limited to a category).</summary>
        public T FindType<T>(string? key, BuiltInCategory? cat = null, Func<T, bool>? filter = null) where T : ElementType
        {
            var col = new FilteredElementCollector(Doc).WhereElementIsElementType();
            if (cat.HasValue) col = col.OfCategory(cat.Value);
            var all = col.OfType<T>().Where(t => filter == null || filter(t)).ToList();
            if (all.Count == 0) throw new BridgeException("not_found", $"No {typeof(T).Name} available{(cat.HasValue ? " for " + cat : "")}. Load a family first.");
            if (string.IsNullOrWhiteSpace(key)) return all[0];
            if (long.TryParse(key, out var id))
            {
                var t = all.FirstOrDefault(x => x.Id.Value == id);
                if (t != null) return t;
            }
            string Full(T t) => t is FamilySymbol fs ? $"{fs.FamilyName} : {fs.Name}" : $"{t.FamilyName} : {t.Name}";
            var exact = all.FirstOrDefault(t => Full(t).Equals(key, StringComparison.OrdinalIgnoreCase) || t.Name.Equals(key, StringComparison.OrdinalIgnoreCase));
            if (exact != null) return exact;
            var partial = all.Where(t => Full(t).IndexOf(key, StringComparison.OrdinalIgnoreCase) >= 0).ToList();
            if (partial.Count == 1) return partial[0];
            var names = string.Join("; ", all.Take(25).Select(Full));
            throw new BridgeException("not_found", partial.Count > 1
                ? $"'{key}' matches several types: {string.Join("; ", partial.Take(10).Select(Full))}"
                : $"Type '{key}' not found. Available: {names}");
        }

        // ----- transactions -----
        public TResult Tx<TResult>(string name, Func<TResult> body)
        {
            using var t = new Transaction(Doc, "AE Bridge: " + name);
            var pre = new FailureCollector();
            var opts = t.GetFailureHandlingOptions();
            opts.SetFailuresPreprocessor(pre);
            opts.SetClearAfterRollback(true);
            t.SetFailureHandlingOptions(opts);
            t.Start();
            TResult r;
            try { r = body(); }
            catch
            {
                if (t.HasStarted() && !t.HasEnded()) t.RollBack();
                throw;
            }
            var status = t.Commit();
            Warnings.AddRange(pre.Warnings);
            if (status != TransactionStatus.Committed)
                throw new BridgeException("transaction_failed",
                    "Revit rejected the change and it was rolled back." + (pre.Errors.Count > 0 ? " " + string.Join(" | ", pre.Errors) : ""));
            return r;
        }

        private class FailureCollector : IFailuresPreprocessor
        {
            public readonly List<string> Warnings = new List<string>();
            public readonly List<string> Errors = new List<string>();
            public FailureProcessingResult PreprocessFailures(FailuresAccessor a)
            {
                bool hasError = false;
                foreach (var f in a.GetFailureMessages())
                {
                    if (f.GetSeverity() == FailureSeverity.Warning)
                    {
                        Warnings.Add(f.GetDescriptionText());
                        a.DeleteWarning(f);
                    }
                    else
                    {
                        Errors.Add(f.GetDescriptionText());
                        hasError = true;
                    }
                }
                return hasError ? FailureProcessingResult.ProceedWithRollBack : FailureProcessingResult.Continue;
            }
        }
    }
}
