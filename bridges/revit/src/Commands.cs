using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;

namespace AEBridge.Revit
{
    /// <summary>Registry of bridge methods. Each runs on Revit's main thread (see Dispatcher).</summary>
    internal static partial class Commands
    {
        private static readonly Dictionary<string, Func<Ctx, JsonObject>> Map = new Dictionary<string, Func<Ctx, JsonObject>>
        {
            // read
            ["app.info"] = AppInfo,
            ["document.list"] = DocumentList,
            ["document.info"] = DocumentInfo,
            ["selection.get"] = SelectionGet,
            ["elements.query"] = ElementsQuery,
            ["elements.get"] = ElementsGet,
            ["types.list"] = TypesList,
            ["levels.list"] = LevelsList,
            ["views.list"] = ViewsList,
            ["rooms.list"] = RoomsList,
            ["materials.list"] = MaterialsList,
            ["quantities.takeoff"] = QuantitiesTakeoff,
            ["model.audit"] = ModelAudit,
            // write
            ["document.new"] = DocumentNew,
            ["selection.set"] = SelectionSet,
            ["level.create"] = LevelCreate,
            ["grid.create"] = GridCreate,
            ["wall.create"] = WallCreate,
            ["wall_type.create"] = WallTypeCreate,
            ["floor.create"] = FloorCreate,
            ["ceiling.create"] = CeilingCreate,
            ["roof.create"] = RoofCreate,
            ["family.place"] = FamilyPlace,
            ["beam.create"] = BeamCreate,
            ["foundation.wall"] = WallFoundationCreate,
            ["room.create"] = RoomCreate,
            ["parameter.set"] = ParameterSet,
            ["material.create"] = MaterialCreate,
            ["elements.move"] = ElementsMove,
            ["elements.delete"] = ElementsDelete,
            ["view.create_plan"] = ViewCreatePlan,
            ["view.create_section"] = ViewCreateSection,
            ["view.create_3d"] = ViewCreate3D,
            ["sheet.create"] = SheetCreate,
            ["sheet.add_view"] = SheetAddView,
            ["schedule.create"] = ScheduleCreate,
            ["stairs.create"] = StairsCreate,
            ["railing.create"] = RailingCreate,
            ["opening.create"] = OpeningCreate,
            ["tag.create"] = TagCreate,
            ["dimension.create"] = DimensionCreate,
            ["pipe.create"] = PipeCreate,
            ["duct.create"] = DuctCreate,
            ["batch"] = Batch,
            ["undo"] = Undo,
            // export
            ["export.dwg"] = ExportDwg,
            ["export.ifc"] = ExportIfc,
            ["export.image"] = ExportImage,
        };

        public static bool Exists(string method) => Map.ContainsKey(method);

        public static JsonNode? Run(UIApplication app, string method, JsonObject prm)
        {
            var c = new Ctx(app, prm);
            return c.Result(Map[method](c));
        }

        // ================================================================== READ

        private static JsonObject AppInfo(Ctx c)
        {
            var a = c.App.Application;
            return new JsonObject
            {
                ["product"] = "Revit",
                ["version"] = a.VersionNumber,
                ["build"] = a.VersionBuild,
                ["language"] = a.Language.ToString(),
                ["username"] = a.Username,
                ["active_document"] = c.App.ActiveUIDocument?.Document?.Title,
                ["open_documents"] = a.Documents.Size,
                ["methods"] = new JsonArray(Map.Keys.Select(k => (JsonNode?)k).ToArray()),
            };
        }

        private static JsonObject DocumentList(Ctx c)
        {
            var arr = new JsonArray();
            var active = c.App.ActiveUIDocument?.Document;
            foreach (Document d in c.App.Application.Documents)
            {
                if (d.IsLinked) continue;
                arr.Add(new JsonObject
                {
                    ["title"] = d.Title,
                    ["path"] = d.PathName,
                    ["is_family"] = d.IsFamilyDocument,
                    ["is_modified"] = d.IsModified,
                    ["is_workshared"] = d.IsWorkshared,
                    ["active"] = active != null && d.Equals(active),
                });
            }
            return new JsonObject { ["documents"] = arr };
        }

        private static JsonObject DocumentInfo(Ctx c)
        {
            var d = c.Doc;
            var view = c.App.ActiveUIDocument?.Document.Equals(d) == true ? c.App.ActiveUIDocument.ActiveView : null;
            var lenUnit = d.GetUnits().GetFormatOptions(SpecTypeId.Length).GetUnitTypeId();
            return new JsonObject
            {
                ["title"] = d.Title,
                ["path"] = d.PathName,
                ["saved"] = !string.IsNullOrEmpty(d.PathName),
                ["is_family"] = d.IsFamilyDocument,
                ["is_modified"] = d.IsModified,
                ["is_workshared"] = d.IsWorkshared,
                ["display_length_unit"] = LabelUtils.GetLabelForUnit(lenUnit),
                ["levels"] = new FilteredElementCollector(d).OfClass(typeof(Level)).GetElementCount(),
                ["element_count"] = new FilteredElementCollector(d).WhereElementIsNotElementType().GetElementCount(),
                ["active_view"] = view == null ? null : new JsonObject { ["id"] = view.Id.Val(), ["name"] = view.Name, ["type"] = view.ViewType.ToString() },
            };
        }

        private static JsonObject SelectionGet(Ctx c)
        {
            var ui = c.App.ActiveUIDocument ?? throw new BridgeException("no_document", "No active document.");
            var ids = ui.Selection.GetElementIds();
            var arr = new JsonArray();
            foreach (var id in ids.Take(500)) arr.Add(c.ElemJson(c.Doc.GetElement(id)));
            return new JsonObject { ["count"] = ids.Count, ["elements"] = arr };
        }

        private static JsonObject ElementsQuery(Ctx c)
        {
            FilteredElementCollector col = c.Has("view_id")
                ? new FilteredElementCollector(c.Doc, Compat.Id((long)c.ReqNum("view_id")))
                : new FilteredElementCollector(c.Doc);
            col = col.WhereElementIsNotElementType();
            if (c.Has("category")) col = col.OfCategoryId(c.Cat(c.Req("category")).Id);
            IEnumerable<Element> q = col.ToElements().Where(e => e.Category != null);
            if (c.Has("level"))
            {
                var lv = c.GetLevel();
                q = q.Where(e => e.LevelId == lv.Id);
            }
            var nameContains = c.Str("name_contains");
            if (!string.IsNullOrEmpty(nameContains))
                q = q.Where(e => (e.Name ?? "").IndexOf(nameContains, StringComparison.OrdinalIgnoreCase) >= 0
                                 || (c.Doc.GetElement(e.GetTypeId())?.Name ?? "").IndexOf(nameContains, StringComparison.OrdinalIgnoreCase) >= 0);
            var list = q.ToList();
            int offset = Math.Max(0, c.Int("offset", 0));
            int limit = Compat.Clamp(c.Int("limit", 100), 1, 2000);
            var arr = new JsonArray();
            foreach (var e in list.Skip(offset).Take(limit)) arr.Add(c.ElemJson(e));
            return new JsonObject { ["total"] = list.Count, ["offset"] = offset, ["returned"] = arr.Count, ["elements"] = arr };
        }

        private static JsonObject ElementsGet(Ctx c)
        {
            var arr = new JsonArray();
            bool withType = c.Bool("include_type_parameters", false);
            foreach (var id in c.Ids("ids").Take(200))
            {
                var e = c.Doc.GetElement(id);
                if (e == null) { arr.Add(new JsonObject { ["id"] = id.Val(), ["error"] = "not found" }); continue; }
                var o = c.ElemJson(e);
                o["parameters"] = Params(c, e);
                if (withType && c.Doc.GetElement(e.GetTypeId()) is Element t) o["type_parameters"] = Params(c, t);
                var bb = e.get_BoundingBox(null);
                if (bb != null) o["bounding_box"] = new JsonObject { ["min"] = c.OutPt(bb.Min), ["max"] = c.OutPt(bb.Max) };
                arr.Add(o);
            }
            return new JsonObject { ["elements"] = arr };
        }

        internal static JsonObject Params(Ctx c, Element e)
        {
            var o = new JsonObject();
            foreach (Parameter p in e.Parameters)
            {
                var name = p.Definition?.Name;
                if (string.IsNullOrEmpty(name) || o.ContainsKey(name!)) continue;
                JsonNode? val = p.StorageType switch
                {
                    StorageType.String => p.AsString(),
                    StorageType.Integer => p.AsInteger(),
                    StorageType.ElementId => p.AsElementId().Val(),
                    StorageType.Double => p.AsValueString() ?? p.AsDouble().ToString(),
                    _ => null,
                };
                o[name!] = val;
            }
            return o;
        }

        private static JsonObject TypesList(Ctx c)
        {
            var col = new FilteredElementCollector(c.Doc).WhereElementIsElementType();
            if (c.Has("category")) col = col.OfCategoryId(c.Cat(c.Req("category")).Id);
            var arr = new JsonArray();
            foreach (var t in col.Cast<ElementType>().Take(Compat.Clamp(c.Int("limit", 300), 1, 2000)))
            {
                arr.Add(new JsonObject
                {
                    ["id"] = t.Id.Val(),
                    ["family"] = t is FamilySymbol fs ? fs.FamilyName : t.FamilyName,
                    ["type"] = t.Name,
                    ["category"] = t.Category?.Name,
                });
            }
            return new JsonObject { ["count"] = arr.Count, ["types"] = arr };
        }

        private static JsonObject LevelsList(Ctx c)
        {
            var arr = new JsonArray();
            foreach (var l in new FilteredElementCollector(c.Doc).OfClass(typeof(Level)).Cast<Level>().OrderBy(l => l.Elevation))
                arr.Add(new JsonObject { ["id"] = l.Id.Val(), ["name"] = l.Name, ["elevation"] = c.Out(l.Elevation) });
            return new JsonObject { ["levels"] = arr };
        }

        private static JsonObject ViewsList(Ctx c)
        {
            var arr = new JsonArray();
            var kind = c.Str("view_type");
            foreach (var v in new FilteredElementCollector(c.Doc).OfClass(typeof(View)).Cast<View>())
            {
                if (v.IsTemplate) continue;
                if (!string.IsNullOrEmpty(kind) && !v.ViewType.ToString().Equals(kind, StringComparison.OrdinalIgnoreCase)) continue;
                var o = new JsonObject { ["id"] = v.Id.Val(), ["name"] = v.Name, ["type"] = v.ViewType.ToString() };
                if (v is ViewSheet s) o["sheet_number"] = s.SheetNumber;
                arr.Add(o);
            }
            return new JsonObject { ["count"] = arr.Count, ["views"] = arr };
        }

        private static JsonObject RoomsList(Ctx c)
        {
            var arr = new JsonArray();
            foreach (var r in new FilteredElementCollector(c.Doc).OfCategory(BuiltInCategory.OST_Rooms).Cast<SpatialElement>())
            {
                arr.Add(new JsonObject
                {
                    ["id"] = r.Id.Val(),
                    ["number"] = r.Number,
                    ["name"] = r.get_Parameter(BuiltInParameter.ROOM_NAME)?.AsString(),
                    ["level"] = r.Level?.Name,
                    ["area_m2"] = Math.Round(UnitUtils.ConvertFromInternalUnits(r.Area, UnitTypeId.SquareMeters), 3),
                    ["placed"] = r.Location != null,
                    ["enclosed"] = r.Location != null && r.Area > 0,
                });
            }
            return new JsonObject { ["count"] = arr.Count, ["rooms"] = arr };
        }

        private static JsonObject MaterialsList(Ctx c)
        {
            var arr = new JsonArray();
            var contains = c.Str("name_contains");
            foreach (var m in new FilteredElementCollector(c.Doc).OfClass(typeof(Material)).Cast<Material>())
            {
                if (!string.IsNullOrEmpty(contains) && m.Name.IndexOf(contains, StringComparison.OrdinalIgnoreCase) < 0) continue;
                arr.Add(new JsonObject
                {
                    ["id"] = m.Id.Val(),
                    ["name"] = m.Name,
                    ["class"] = m.MaterialClass,
                    ["color"] = m.Color.IsValid ? new JsonArray(m.Color.Red, m.Color.Green, m.Color.Blue) : null,
                });
            }
            return new JsonObject { ["count"] = arr.Count, ["materials"] = arr };
        }

        private static readonly string[] DefaultTakeoff =
            { "Walls", "Floors", "Roofs", "Ceilings", "Doors", "Windows", "Columns", "StructuralColumns", "StructuralFraming", "StructuralFoundation", "Furniture", "Rooms" };

        private static JsonObject QuantitiesTakeoff(Ctx c)
        {
            bool metric = c.Units != "ft" && c.Units != "in";
            var lenU = metric ? UnitTypeId.Meters : UnitTypeId.Feet;
            var areaU = metric ? UnitTypeId.SquareMeters : UnitTypeId.SquareFeet;
            var volU = metric ? UnitTypeId.CubicMeters : UnitTypeId.CubicFeet;
            var cats = c.P["categories"] is JsonArray ca ? ca.Select(n => n!.GetValue<string>()).ToArray() : DefaultTakeoff;
            var result = new JsonArray();
            foreach (var name in cats)
            {
                Category cat;
                try { cat = c.Cat(name); } catch (BridgeException) { continue; }
                var groups = new SortedDictionary<string, double[]>(); // count, length, area, volume
                foreach (var e in new FilteredElementCollector(c.Doc).OfCategoryId(cat.Id).WhereElementIsNotElementType())
                {
                    if (e is SpatialElement se && se.Area <= 0) continue; // skip unplaced rooms
                    string key = e is SpatialElement r ? (r.get_Parameter(BuiltInParameter.ROOM_NAME)?.AsString() ?? "Room")
                        : (c.Doc.GetElement(e.GetTypeId()) is ElementType t ? (t is FamilySymbol fs ? $"{fs.FamilyName} : {t.Name}" : t.Name) : e.Name);
                    if (!groups.TryGetValue(key, out var g)) groups[key] = g = new double[4];
                    g[0] += 1;
                    g[1] += Get(e, BuiltInParameter.CURVE_ELEM_LENGTH);
                    g[2] += e is SpatialElement s2 ? s2.Area : Get(e, BuiltInParameter.HOST_AREA_COMPUTED);
                    g[3] += e is SpatialElement s3 ? Get(e, BuiltInParameter.ROOM_VOLUME) : Get(e, BuiltInParameter.HOST_VOLUME_COMPUTED);
                }
                if (groups.Count == 0) continue;
                var rows = new JsonArray();
                foreach (var kv in groups)
                    rows.Add(new JsonObject
                    {
                        ["type"] = kv.Key,
                        ["count"] = (int)kv.Value[0],
                        ["length"] = Math.Round(UnitUtils.ConvertFromInternalUnits(kv.Value[1], lenU), 3),
                        ["area"] = Math.Round(UnitUtils.ConvertFromInternalUnits(kv.Value[2], areaU), 3),
                        ["volume"] = Math.Round(UnitUtils.ConvertFromInternalUnits(kv.Value[3], volU), 3),
                    });
                result.Add(new JsonObject { ["category"] = cat.Name, ["rows"] = rows });
            }
            return new JsonObject
            {
                ["quantity_units"] = metric ? "m, m2, m3" : "ft, ft2, ft3",
                ["categories"] = result,
            };

            static double Get(Element e, BuiltInParameter bip)
            {
                var p = e.get_Parameter(bip);
                return p != null && p.HasValue && p.StorageType == StorageType.Double ? p.AsDouble() : 0;
            }
        }

        private static JsonObject ModelAudit(Ctx c)
        {
            var d = c.Doc;
            var warnings = d.GetWarnings();
            var wGroups = new JsonArray();
            foreach (var g in warnings.GroupBy(w => w.GetDescriptionText()).OrderByDescending(g => g.Count()).Take(20))
                wGroups.Add(new JsonObject { ["count"] = g.Count(), ["message"] = g.Key,
                    ["example_ids"] = new JsonArray(g.First().GetFailingElements().Take(5).Select(i => (JsonNode?)i.Val()).ToArray()) });

            var rooms = new FilteredElementCollector(d).OfCategory(BuiltInCategory.OST_Rooms).Cast<SpatialElement>().ToList();
            var inPlace = new FilteredElementCollector(d).OfClass(typeof(FamilyInstance)).Cast<FamilyInstance>().Count(f => f.Symbol?.Family?.IsInPlace == true);
            var imports = new FilteredElementCollector(d).OfClass(typeof(ImportInstance)).Cast<ImportInstance>().ToList();
            var views = new FilteredElementCollector(d).OfClass(typeof(View)).Cast<View>().Where(v => !v.IsTemplate && v.CanBePrinted && !(v is ViewSheet)).ToList();
            var onSheets = new HashSet<ElementId>(new FilteredElementCollector(d).OfClass(typeof(ViewSheet)).Cast<ViewSheet>().SelectMany(s => s.GetAllPlacedViews()));
            int unused = -1;
            #if !REVIT_INT_IDS
            try { unused = d.GetUnusedElements(new HashSet<ElementId>()).Count; } catch { }
#endif

            var issues = new JsonArray();
            void Issue(string sev, string msg) => issues.Add(new JsonObject { ["severity"] = sev, ["message"] = msg });
            if (warnings.Count > 0) Issue(warnings.Count > 100 ? "high" : "medium", $"{warnings.Count} Revit warnings in the model.");
            int unplaced = rooms.Count(r => r.Location == null), notEnclosed = rooms.Count(r => r.Location != null && r.Area <= 0);
            if (unplaced > 0) Issue("medium", $"{unplaced} unplaced rooms.");
            if (notEnclosed > 0) Issue("medium", $"{notEnclosed} rooms are not enclosed or redundant.");
            if (inPlace > 0) Issue("low", $"{inPlace} in-place family instances (harder to schedule and reuse).");
            int importedCad = imports.Count(i => !i.IsLinked);
            if (importedCad > 0) Issue("medium", $"{importedCad} imported (not linked) CAD files.");
            int notPlaced = views.Count(v => !onSheets.Contains(v.Id));
            if (notPlaced > 20) Issue("low", $"{notPlaced} views are not placed on any sheet.");
            if (unused > 200) Issue("low", $"{unused} purgeable unused elements.");

            long size = 0;
            if (!string.IsNullOrEmpty(d.PathName) && File.Exists(d.PathName)) size = new FileInfo(d.PathName).Length;
            return new JsonObject
            {
                ["document"] = d.Title,
                ["file_size_mb"] = Math.Round(size / 1048576.0, 2),
                ["element_count"] = new FilteredElementCollector(d).WhereElementIsNotElementType().GetElementCount(),
                ["warnings_total"] = warnings.Count,
                ["warnings_top"] = wGroups,
                ["rooms"] = new JsonObject { ["total"] = rooms.Count, ["unplaced"] = unplaced, ["not_enclosed"] = notEnclosed },
                ["in_place_families"] = inPlace,
                ["cad_imports"] = importedCad,
                ["cad_links"] = imports.Count(i => i.IsLinked),
                ["revit_links"] = new FilteredElementCollector(d).OfClass(typeof(RevitLinkInstance)).GetElementCount(),
                ["groups"] = new FilteredElementCollector(d).OfClass(typeof(Group)).GetElementCount(),
                ["views_not_on_sheets"] = notPlaced,
                ["purgeable_elements"] = unused,
                ["issues"] = issues,
            };
        }
    }
}
