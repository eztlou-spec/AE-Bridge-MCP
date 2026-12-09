using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;

namespace AEBridge.Revit
{
    internal static partial class Commands
    {
        private static JsonObject Created(Ctx c, IEnumerable<Element> els, string? note = null)
        {
            var arr = new JsonArray();
            foreach (var e in els) arr.Add(c.ElemJson(e));
            var o = new JsonObject { ["created"] = arr, ["count"] = arr.Count };
            if (note != null) o["note"] = note;
            return o;
        }

        private static JsonObject DocumentNew(Ctx c)
        {
            var app = c.App.Application;
            var folder = c.Str("folder") ?? Path.Combine(Paths.OutputDir, "projects");
            if (!Path.IsPathRooted(folder)) throw new BridgeException("invalid_argument", "folder must be absolute");
            Directory.CreateDirectory(folder);
            var name = string.Concat((c.Str("name") ?? $"AE-Bridge-{DateTime.Now:yyyyMMdd-HHmmss}").Split(Path.GetInvalidFileNameChars()));
            var path = Path.Combine(folder, name + ".rvt");
            for (int i = 2; File.Exists(path); i++) path = Path.Combine(folder, $"{name}-{i}.rvt"); // never overwrite

            var template = c.Str("template");
            Document doc;
            if (template == "none")
                doc = app.NewProjectDocument(c.Str("unit_system") == "imperial" ? UnitSystem.Imperial : UnitSystem.Metric);
            else
            {
                var t = string.IsNullOrEmpty(template) || template == "default" ? app.DefaultProjectTemplate : template;
                if (string.IsNullOrEmpty(t) || !File.Exists(t))
                    throw new BridgeException("not_found", $"Project template not found: '{t}'. Pass template='none' for an empty project.");
                doc = app.NewProjectDocument(t);
            }
            doc.SaveAs(path);
            doc.Close(false);
            var ui = c.App.OpenAndActivateDocument(path);
            return new JsonObject { ["title"] = ui.Document.Title, ["path"] = path, ["active"] = true };
        }

        private static JsonObject SelectionSet(Ctx c)
        {
            var ui = c.App.ActiveUIDocument ?? throw new BridgeException("no_document", "No active document.");
            var ids = c.Ids("ids").Where(i => c.Doc.GetElement(i) != null).ToList();
            ui.Selection.SetElementIds(ids);
            if (c.Bool("zoom", false) && ids.Count > 0) ui.ShowElements(ids);
            return new JsonObject { ["selected"] = ids.Count };
        }

        private static JsonObject LevelCreate(Ctx c) => c.Tx("Create level", () =>
        {
            var lv = Level.Create(c.Doc, c.ReqLen("elevation"));
            if (c.Has("name")) lv.Name = c.Req("name");
            if (c.Bool("create_plan", true))
            {
                var vft = new FilteredElementCollector(c.Doc).OfClass(typeof(ViewFamilyType)).Cast<ViewFamilyType>()
                    .FirstOrDefault(v => v.ViewFamily == ViewFamily.FloorPlan);
                if (vft != null) ViewPlan.Create(c.Doc, vft.Id, lv.Id);
            }
            return Created(c, new[] { lv });
        });

        private static JsonObject GridCreate(Ctx c) => c.Tx("Create grid", () =>
        {
            var g = Grid.Create(c.Doc, Line.CreateBound(c.ReqPt("start"), c.ReqPt("end")));
            if (c.Has("name")) g.Name = c.Req("name");
            return Created(c, new[] { g });
        });

        /// <summary>Walls along a polyline. points: [[x,y],...]; closed=true adds the closing segment.</summary>
        private static JsonObject WallCreate(Ctx c) => c.Tx("Create walls", () =>
        {
            var pts = c.Has("points") ? c.Pts("points") : new List<XYZ> { c.ReqPt("start"), c.ReqPt("end") };
            if (pts.Count < 2) throw new BridgeException("invalid_argument", "Need at least two points.");
            if (c.Bool("closed", false)) pts.Add(pts[0]);
            var level = c.GetLevel();
            WallType type;
            if (c.Has("type")) type = c.FindType<WallType>(c.Str("type"));
            else
            {
                var basics = new FilteredElementCollector(c.Doc).OfClass(typeof(WallType)).Cast<WallType>().Where(t => t.Kind == WallKind.Basic).ToList();
                type = basics.FirstOrDefault(t => t.Name.StartsWith("Generic", StringComparison.OrdinalIgnoreCase))
                       ?? basics.FirstOrDefault() ?? throw new BridgeException("not_found", "No basic wall type in the project.");
            }
            double height = c.Len("height", c.Units == "ft" ? 10 : 3.0 * (c.Units == "mm" ? 1000 : c.Units == "cm" ? 100 : 1));
            double offset = c.Len("base_offset", 0);
            bool structural = c.Bool("structural", false);
            var made = new List<Element>();
            for (int i = 0; i < pts.Count - 1; i++)
            {
                var a = new XYZ(pts[i].X, pts[i].Y, level.Elevation);
                var b = new XYZ(pts[i + 1].X, pts[i + 1].Y, level.Elevation);
                if (a.DistanceTo(b) < 1e-3) continue;
                made.Add(Wall.Create(c.Doc, Line.CreateBound(a, b), type.Id, level.Id, height, offset, c.Bool("flip", false), structural));
            }
            return Created(c, made);
        });

        /// <summary>Create a basic wall type with explicit compound layers (exterior first).</summary>
        private static JsonObject WallTypeCreate(Ctx c) => c.Tx("Create wall type", () =>
        {
            var name = c.Req("name");
            if (new FilteredElementCollector(c.Doc).OfClass(typeof(WallType)).Any(t => t.Name.Equals(name, StringComparison.OrdinalIgnoreCase)))
                throw new BridgeException("exists", $"Wall type '{name}' already exists.");
            var baseType = c.FindType<WallType>(c.Str("base_type"), null, t => t.Kind == WallKind.Basic);
            var wt = (WallType)baseType.Duplicate(name);
            if (c.P["layers"] is not JsonArray layers || layers.Count == 0)
                throw new BridgeException("invalid_argument", "layers: [{function, thickness, material}] from exterior to interior");
            var list = new List<CompoundStructureLayer>();
            int firstCore = -1, lastCore = -1;
            for (int i = 0; i < layers.Count; i++)
            {
                var l = (JsonObject)layers[i]!;
                var fn = (l["function"]?.GetValue<string>() ?? "structure").ToLowerInvariant();
                var func = fn switch
                {
                    "structure" => MaterialFunctionAssignment.Structure,
                    "substrate" => MaterialFunctionAssignment.Substrate,
                    "insulation" or "thermal" => MaterialFunctionAssignment.Insulation,
                    "finish1" or "finish" or "exterior_finish" => MaterialFunctionAssignment.Finish1,
                    "finish2" or "interior_finish" => MaterialFunctionAssignment.Finish2,
                    "membrane" => MaterialFunctionAssignment.Membrane,
                    _ => throw new BridgeException("invalid_argument", $"Unknown layer function '{fn}'.")
                };
                var thick = (l["thickness"]?.GetValue<double>() ?? throw new BridgeException("invalid_argument", "layer thickness missing")) * c.F;
                var matId = ElementId.InvalidElementId;
                var mname = l["material"]?.GetValue<string>();
                if (!string.IsNullOrEmpty(mname))
                {
                    var m = new FilteredElementCollector(c.Doc).OfClass(typeof(Material)).Cast<Material>()
                        .FirstOrDefault(x => x.Name.Equals(mname, StringComparison.OrdinalIgnoreCase));
                    matId = m?.Id ?? Material.Create(c.Doc, mname);
                }
                list.Add(new CompoundStructureLayer(func == MaterialFunctionAssignment.Membrane ? 0 : thick, func, matId));
                if (func == MaterialFunctionAssignment.Structure) { if (firstCore < 0) firstCore = i; lastCore = i; }
            }
            var cs = CompoundStructure.CreateSimpleCompoundStructure(list);
            if (firstCore >= 0)
            {
                cs.SetNumberOfShellLayers(ShellLayerType.Exterior, firstCore);
                cs.SetNumberOfShellLayers(ShellLayerType.Interior, list.Count - 1 - lastCore);
                cs.StructuralMaterialIndex = firstCore;
            }
            wt.SetCompoundStructure(cs);
            return new JsonObject { ["id"] = wt.Id.Value, ["name"] = wt.Name, ["width"] = c.Out(wt.Width), ["layers"] = list.Count };
        });

        private static CurveLoop Loop(Ctx c, List<XYZ> pts, double z)
        {
            if (pts.Count < 3) throw new BridgeException("invalid_argument", "A boundary needs at least 3 points.");
            var loop = new CurveLoop();
            for (int i = 0; i < pts.Count; i++)
            {
                var a = new XYZ(pts[i].X, pts[i].Y, z);
                var b = new XYZ(pts[(i + 1) % pts.Count].X, pts[(i + 1) % pts.Count].Y, z);
                if (a.DistanceTo(b) > 1e-3) loop.Append(Line.CreateBound(a, b));
            }
            if (loop.IsOpen()) throw new BridgeException("invalid_argument", "Boundary is not closed.");
            return loop;
        }

        private static JsonObject FloorCreate(Ctx c) => c.Tx("Create floor", () =>
        {
            var level = c.GetLevel();
            var typeId = c.Has("type") ? c.FindType<FloorType>(c.Str("type"), BuiltInCategory.OST_Floors).Id : Floor.GetDefaultFloorType(c.Doc, false);
            var f = Floor.Create(c.Doc, new List<CurveLoop> { Loop(c, c.Pts("points"), level.Elevation) }, typeId, level.Id);
            if (c.Has("offset")) f.get_Parameter(BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM)?.Set(c.Len("offset", 0));
            return Created(c, new[] { f });
        });

        private static JsonObject CeilingCreate(Ctx c) => c.Tx("Create ceiling", () =>
        {
            var level = c.GetLevel();
            var type = c.FindType<CeilingType>(c.Str("type"), BuiltInCategory.OST_Ceilings);
            var ce = Ceiling.Create(c.Doc, new List<CurveLoop> { Loop(c, c.Pts("points"), level.Elevation) }, type.Id, level.Id);
            ce.get_Parameter(BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM)?.Set(c.Len("height", c.Units == "mm" ? 2700 : c.Units == "cm" ? 270 : c.Units == "ft" ? 9 : 2.7));
            return Created(c, new[] { ce });
        });

        private static JsonObject RoofCreate(Ctx c) => c.Tx("Create roof", () =>
        {
            var level = c.GetLevel();
            var type = c.FindType<RoofType>(c.Str("type"), BuiltInCategory.OST_Roofs);
            var pts = c.Pts("points");
            var arr = new CurveArray();
            for (int i = 0; i < pts.Count; i++)
            {
                var a = new XYZ(pts[i].X, pts[i].Y, level.Elevation);
                var b = new XYZ(pts[(i + 1) % pts.Count].X, pts[(i + 1) % pts.Count].Y, level.Elevation);
                arr.Append(Line.CreateBound(a, b));
            }
            // The API's out-array must be a live object (it is marshalled as a reference), otherwise ArgumentNullException.
            ModelCurveArray mca = new ModelCurveArray();
            var roof = c.Doc.Create.NewFootPrintRoof(arr, level, type, out mca);
            double slope = c.Num("slope_deg", 0);
            if (slope > 0)
                foreach (ModelCurve mc in mca)
                {
                    roof.set_DefinesSlope(mc, true);
                    roof.set_SlopeAngle(mc, Math.Tan(slope * Math.PI / 180.0));
                }
            if (c.Has("base_offset")) roof.get_Parameter(BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM)?.Set(c.Len("base_offset", 0));
            return Created(c, new[] { roof });
        });

        /// <summary>Place any loadable family type (doors/windows find their host wall automatically).</summary>
        private static JsonObject FamilyPlace(Ctx c) => c.Tx("Place family", () =>
        {
            BuiltInCategory? bic = null;
            if (c.Has("category")) bic = (BuiltInCategory)c.Cat(c.Req("category")).Id.Value;
            var sym = c.FindType<FamilySymbol>(c.Str("type"), bic);
            if (!sym.IsActive) { sym.Activate(); c.Doc.Regenerate(); }
            var level = c.GetLevel();
            var p = c.ReqPt("point");
            var pt = new XYZ(p.X, p.Y, level.Elevation + p.Z);
            var catId = sym.Category.Id.Value;
            FamilyInstance fi;
            if (catId == (long)BuiltInCategory.OST_Doors || catId == (long)BuiltInCategory.OST_Windows
                || sym.Family.FamilyPlacementType == FamilyPlacementType.OneLevelBasedHosted)
            {
                var wall = c.Has("host_id") ? c.Elem((long)c.ReqNum("host_id")) as Wall : NearestWall(c, pt, level);
                if (wall == null) throw new BridgeException("no_host", "No wall found at that point to host the door/window. Give a point on a wall centreline or host_id.");
                var lc = (LocationCurve)wall.Location;
                var onWall = lc.Curve.Project(pt).XYZPoint;
                fi = c.Doc.Create.NewFamilyInstance(new XYZ(onWall.X, onWall.Y, level.Elevation), sym, wall, level, StructuralType.NonStructural);
                if (c.Has("sill_height")) fi.get_Parameter(BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM)?.Set(c.Len("sill_height", 0));
                if (c.Bool("flip_facing", false)) fi.flipFacing();
                if (c.Bool("flip_hand", false)) fi.flipHand();
            }
            else
            {
                var st = catId == (long)BuiltInCategory.OST_StructuralColumns ? StructuralType.Column
                    : catId == (long)BuiltInCategory.OST_StructuralFoundation ? StructuralType.Footing
                    : StructuralType.NonStructural;
                fi = c.Doc.Create.NewFamilyInstance(pt, sym, level, st);
                if (st == StructuralType.Column || catId == (long)BuiltInCategory.OST_Columns)
                {
                    var top = c.Has("top_level") ? c.GetLevel("top_level") : null;
                    if (top != null) fi.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_PARAM)?.Set(top.Id);
                }
                double rot = c.Num("rotation_deg", 0);
                if (Math.Abs(rot) > 1e-9)
                    ElementTransformUtils.RotateElement(c.Doc, fi.Id, Line.CreateBound(pt, pt + XYZ.BasisZ), rot * Math.PI / 180.0);
            }
            return Created(c, new[] { fi });
        });

        private static Wall? NearestWall(Ctx c, XYZ pt, Level level)
        {
            Wall? best = null;
            double bestD = 2.0; // feet (~0.6 m) tolerance
            foreach (var w in new FilteredElementCollector(c.Doc).OfClass(typeof(Wall)).Cast<Wall>())
            {
                if (w.Location is not LocationCurve lc) continue;
                var flat = new XYZ(pt.X, pt.Y, lc.Curve.GetEndPoint(0).Z);
                var r = lc.Curve.Project(flat);
                if (r == null) continue;
                double d = r.Distance + (w.LevelId == level.Id ? 0 : 1.0);
                if (d < bestD) { bestD = d; best = w; }
            }
            return best;
        }

        private static JsonObject BeamCreate(Ctx c) => c.Tx("Create beam", () =>
        {
            var level = c.GetLevel();
            var sym = c.FindType<FamilySymbol>(c.Str("type"), BuiltInCategory.OST_StructuralFraming);
            if (!sym.IsActive) { sym.Activate(); c.Doc.Regenerate(); }
            var a = c.ReqPt("start"); var b = c.ReqPt("end");
            var line = Line.CreateBound(new XYZ(a.X, a.Y, level.Elevation + a.Z), new XYZ(b.X, b.Y, level.Elevation + b.Z));
            var fi = c.Doc.Create.NewFamilyInstance(line, sym, level, StructuralType.Beam);
            return Created(c, new[] { fi });
        });

        private static JsonObject WallFoundationCreate(Ctx c) => c.Tx("Create wall foundations", () =>
        {
            var type = c.FindType<WallFoundationType>(c.Str("type"));
            var made = new List<Element>();
            foreach (var id in c.Ids("wall_ids"))
                made.Add(WallFoundation.Create(c.Doc, type.Id, id));
            return Created(c, made);
        });

        private static JsonObject RoomCreate(Ctx c) => c.Tx("Create room", () =>
        {
            var level = c.GetLevel();
            var p = c.ReqPt("point");
            var room = c.Doc.Create.NewRoom(level, new UV(p.X, p.Y));
            if (c.Has("name")) room.get_Parameter(BuiltInParameter.ROOM_NAME).Set(c.Req("name"));
            if (c.Has("number")) room.Number = c.Req("number");
            c.Doc.Regenerate();
            if (room.Area <= 0) c.Warnings.Add("Room was placed but is not enclosed by room-bounding elements.");
            var o = Created(c, new[] { room });
            o["area_m2"] = Math.Round(UnitUtils.ConvertFromInternalUnits(room.Area, UnitTypeId.SquareMeters), 3);
            return o;
        });

        /// <summary>Set a parameter on instances (or their type with target='type').</summary>
        private static JsonObject ParameterSet(Ctx c) => c.Tx("Set parameter", () =>
        {
            var name = c.Req("name");
            var val = c.P["value"];
            var done = new JsonArray();
            var seen = new HashSet<long>();
            foreach (var id in c.Ids("ids"))
            {
                var e = c.Elem(id.Value);
                if (c.Str("target") == "type") e = c.Doc.GetElement(e.GetTypeId()) ?? e;
                if (!seen.Add(e.Id.Value)) continue;
                var p = e.LookupParameter(name)
                    ?? (Enum.TryParse<BuiltInParameter>(name, true, out var bip) ? e.get_Parameter(bip) : null)
                    ?? throw new BridgeException("not_found", $"Element {e.Id.Value} has no parameter '{name}'.");
                if (p.IsReadOnly) throw new BridgeException("read_only", $"Parameter '{name}' is read-only on element {e.Id.Value}.");
                bool ok = p.StorageType switch
                {
                    StorageType.String => p.Set(val?.ToString() ?? ""),
                    StorageType.Integer => val is JsonValue jb && jb.TryGetValue<bool>(out var bv) ? p.Set(bv ? 1 : 0) : p.Set(Convert.ToInt32(val!.ToString())),
                    StorageType.ElementId => p.Set(new ElementId(Convert.ToInt64(val!.ToString()))),
                    StorageType.Double => SetDouble(c, p, val),
                    _ => false,
                };
                if (!ok) throw new BridgeException("invalid_value", $"Revit refused value '{val}' for '{name}'.");
                done.Add(new JsonObject { ["id"] = e.Id.Value, ["value"] = p.StorageType == StorageType.Double ? p.AsValueString() : val?.ToString() });
            }
            return new JsonObject { ["updated"] = done };
        });

        private static bool SetDouble(Ctx c, Parameter p, JsonNode? val)
        {
            if (val is JsonValue v && v.TryGetValue<string>(out var s)) return p.SetValueString(s);
            double d = val!.GetValue<double>();
            var spec = p.Definition.GetDataType();
            if (spec == SpecTypeId.Length) return p.Set(d * c.F);
            if (spec == SpecTypeId.Area) return p.Set(d * c.F * c.F);
            if (spec == SpecTypeId.Volume) return p.Set(d * c.F * c.F * c.F);
            if (spec == SpecTypeId.Angle) return p.Set(d * Math.PI / 180.0);
            return p.Set(d);
        }

        private static JsonObject MaterialCreate(Ctx c) => c.Tx("Create material", () =>
        {
            var name = c.Req("name");
            var existing = new FilteredElementCollector(c.Doc).OfClass(typeof(Material)).Cast<Material>()
                .FirstOrDefault(m => m.Name.Equals(name, StringComparison.OrdinalIgnoreCase));
            var mat = existing ?? (Material)c.Doc.GetElement(Material.Create(c.Doc, name));
            if (c.P["color"] is JsonArray col && col.Count == 3)
                mat.Color = new Color((byte)col[0]!.GetValue<int>(), (byte)col[1]!.GetValue<int>(), (byte)col[2]!.GetValue<int>());
            if (c.Has("transparency")) mat.Transparency = Math.Clamp(c.Int("transparency", 0), 0, 100);
            if (c.Has("material_class")) mat.MaterialClass = c.Req("material_class");
            return new JsonObject { ["id"] = mat.Id.Value, ["name"] = mat.Name, ["existed"] = existing != null };
        });

        private static JsonObject ElementsMove(Ctx c) => c.Tx("Move elements", () =>
        {
            var ids = c.Ids("ids");
            var v = c.ReqPt("vector");
            if (c.Bool("copy", false))
            {
                var copies = ElementTransformUtils.CopyElements(c.Doc, ids, v);
                return new JsonObject { ["copied"] = new JsonArray(copies.Select(i => (JsonNode?)i.Value).ToArray()) };
            }
            ElementTransformUtils.MoveElements(c.Doc, ids, v);
            return new JsonObject { ["moved"] = ids.Count };
        });

        private static JsonObject ElementsDelete(Ctx c) => c.Tx("Delete elements", () =>
        {
            var ids = c.Ids("ids").Where(i => c.Doc.GetElement(i) != null).ToList();
            if (ids.Count == 0) throw new BridgeException("not_found", "None of the ids exist.");
            var deleted = c.Doc.Delete(ids);
            return new JsonObject { ["requested"] = ids.Count, ["deleted_total_including_dependents"] = deleted.Count };
        });

        private static ViewFamilyType Vft(Ctx c, ViewFamily fam) =>
            new FilteredElementCollector(c.Doc).OfClass(typeof(ViewFamilyType)).Cast<ViewFamilyType>().FirstOrDefault(v => v.ViewFamily == fam)
            ?? throw new BridgeException("not_found", $"No view type for {fam} in this project.");

        private static JsonObject ViewOut(View v) => new JsonObject { ["id"] = v.Id.Value, ["name"] = v.Name, ["type"] = v.ViewType.ToString() };

        private static JsonObject ViewCreatePlan(Ctx c) => c.Tx("Create plan view", () =>
        {
            var fam = c.Str("kind") == "ceiling" ? ViewFamily.CeilingPlan : ViewFamily.FloorPlan;
            var v = ViewPlan.Create(c.Doc, Vft(c, fam).Id, c.GetLevel().Id);
            if (c.Has("name")) v.Name = c.Req("name");
            return ViewOut(v);
        });

        /// <summary>Section looking perpendicular to the line start->end (to its left).</summary>
        private static JsonObject ViewCreateSection(Ctx c) => c.Tx("Create section", () =>
        {
            var a = c.ReqPt("start"); var b = c.ReqPt("end");
            var dir = (b - a).Normalize();
            double len = a.DistanceTo(b);
            double h = c.Len("height", c.Units == "mm" ? 10000 : c.Units == "ft" ? 33 : 10);
            double depth = c.Len("depth", c.Units == "mm" ? 5000 : c.Units == "ft" ? 16 : 5);
            var mid = (a + b) / 2;
            var up = XYZ.BasisZ;
            var viewDir = dir.CrossProduct(up); // section looks along this
            var t = Transform.Identity;
            t.Origin = new XYZ(mid.X, mid.Y, c.GetLevel().Elevation);
            t.BasisX = dir; t.BasisY = up; t.BasisZ = viewDir;
            var box = new BoundingBoxXYZ { Transform = t, Min = new XYZ(-len / 2, -1, 0), Max = new XYZ(len / 2, h, depth) };
            var v = ViewSection.CreateSection(c.Doc, Vft(c, ViewFamily.Section).Id, box);
            if (c.Has("name")) v.Name = c.Req("name");
            return ViewOut(v);
        });

        private static JsonObject ViewCreate3D(Ctx c) => c.Tx("Create 3D view", () =>
        {
            var v = View3D.CreateIsometric(c.Doc, Vft(c, ViewFamily.ThreeDimensional).Id);
            if (c.Has("name")) v.Name = c.Req("name");
            return ViewOut(v);
        });

        private static JsonObject SheetCreate(Ctx c) => c.Tx("Create sheet", () =>
        {
            var tbs = new FilteredElementCollector(c.Doc).OfCategory(BuiltInCategory.OST_TitleBlocks).WhereElementIsElementType().ToElementIds();
            var tb = c.Has("titleblock") ? c.FindType<FamilySymbol>(c.Str("titleblock"), BuiltInCategory.OST_TitleBlocks).Id
                : tbs.FirstOrDefault() ?? ElementId.InvalidElementId;
            var s = ViewSheet.Create(c.Doc, tb);
            if (c.Has("number")) s.SheetNumber = c.Req("number");
            if (c.Has("name")) s.Name = c.Req("name");
            var o = ViewOut(s);
            o["sheet_number"] = s.SheetNumber;
            if (tb == ElementId.InvalidElementId) c.Warnings.Add("No title block loaded; sheet created without one.");
            return o;
        });

        private static JsonObject SheetAddView(Ctx c) => c.Tx("Place view on sheet", () =>
        {
            var sheetId = new ElementId((long)c.ReqNum("sheet_id"));
            var viewId = new ElementId((long)c.ReqNum("view_id"));
            var p = c.Has("point") ? c.ReqPt("point") : XYZ.Zero; // sheet coordinates
            if (c.Doc.GetElement(viewId) is ViewSchedule)
            {
                var si = ScheduleSheetInstance.Create(c.Doc, sheetId, viewId, p);
                return new JsonObject { ["id"] = si.Id.Value, ["kind"] = "schedule" };
            }
            if (!Viewport.CanAddViewToSheet(c.Doc, sheetId, viewId))
                throw new BridgeException("not_allowed", "This view cannot be placed on that sheet (already placed elsewhere, or not printable).");
            var vp = Viewport.Create(c.Doc, sheetId, viewId, p);
            return new JsonObject { ["id"] = vp.Id.Value, ["kind"] = "viewport" };
        });

        private static JsonObject ScheduleCreate(Ctx c) => c.Tx("Create schedule", () =>
        {
            var cat = c.Cat(c.Req("category"));
            var vs = ViewSchedule.CreateSchedule(c.Doc, cat.Id);
            if (c.Has("name")) vs.Name = c.Req("name");
            var def = vs.Definition;
            var available = def.GetSchedulableFields();
            var added = new JsonArray();
            var missing = new JsonArray();
            var wanted = c.P["fields"] is JsonArray fa ? fa.Select(n => n!.GetValue<string>()).ToList() : new List<string> { "Family and Type", "Count" };
            foreach (var w in wanted)
            {
                var sf = available.FirstOrDefault(f => f.GetName(c.Doc).Equals(w, StringComparison.OrdinalIgnoreCase));
                if (sf == null) { missing.Add(w); continue; }
                def.AddField(sf);
                added.Add(w);
            }
            var o = ViewOut(vs);
            o["fields"] = added;
            if (missing.Count > 0)
            {
                o["missing_fields"] = missing;
                o["available_fields"] = new JsonArray(available.Take(60).Select(f => (JsonNode?)f.GetName(c.Doc)).ToArray());
            }
            return o;
        });

        /// <summary>
        /// Run several write operations as one undoable unit. If any fails, everything is rolled back.
        /// </summary>
        private static JsonObject Batch(Ctx c)
        {
            if (c.P["operations"] is not JsonArray ops || ops.Count == 0)
                throw new BridgeException("invalid_argument", "operations: [{method, params}]");
            using var tg = new TransactionGroup(c.Doc, "AE Bridge: " + (c.Str("name") ?? "batch"));
            tg.Start();
            var results = new JsonArray();
            int i = 0;
            try
            {
                foreach (var n in ops)
                {
                    var op = (JsonObject)n!;
                    var m = op["method"]?.GetValue<string>() ?? "";
                    if (m == "batch" || m == "undo" || m == "document.new" || !Map.ContainsKey(m))
                        throw new BridgeException("invalid_argument", $"Operation {i}: method '{m}' not allowed in a batch.");
                    var prm = op["params"] as JsonObject ?? new JsonObject();
                    if (!prm.ContainsKey("units") && c.Has("units")) prm["units"] = c.Str("units");
                    if (!prm.ContainsKey("document") && c.Has("document")) prm["document"] = c.Str("document");
                    var sub = new Ctx(c.App, (JsonObject)prm.DeepClone());
                    results.Add(sub.Result(Map[m](sub)));
                    i++;
                }
            }
            catch (BridgeException ex)
            {
                tg.RollBack();
                throw new BridgeException(ex.Code, $"Batch rolled back at operation {i}: {ex.Message}");
            }
            catch (Exception ex)
            {
                tg.RollBack();
                throw new BridgeException("batch_failed", $"Batch rolled back at operation {i}: {ex.Message}");
            }
            tg.Assimilate();
            return new JsonObject { ["completed"] = results.Count, ["results"] = results };
        }

        private static JsonObject Undo(Ctx c)
        {
            var id = RevitCommandId.LookupPostableCommandId(PostableCommand.Undo);
            if (!c.App.CanPostCommand(id)) throw new BridgeException("not_allowed", "Revit cannot undo right now.");
            c.App.PostCommand(id);
            return new JsonObject { ["posted"] = true, ["note"] = "Revit runs Undo right after this request returns (one step)." };
        }
    }
}
