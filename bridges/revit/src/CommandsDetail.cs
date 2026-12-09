using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.DB.Mechanical;
using Autodesk.Revit.DB.Plumbing;

namespace AEBridge.Revit
{
    /// <summary>Stairs, railings, openings, tags, dimensions and MEP (pipes, ducts).</summary>
    internal static partial class Commands
    {
        // ================================================================== stairs + railings

        private sealed class StairsFailures : IFailuresPreprocessor
        {
            public readonly List<string> Warnings = new();
            public readonly List<string> Errors = new();
            public FailureProcessingResult PreprocessFailures(FailuresAccessor a)
            {
                bool err = false;
                foreach (var f in a.GetFailureMessages())
                {
                    if (f.GetSeverity() == FailureSeverity.Warning) { Warnings.Add(f.GetDescriptionText()); a.DeleteWarning(f); }
                    else { Errors.Add(f.GetDescriptionText()); err = true; }
                }
                return err ? FailureProcessingResult.ProceedWithRollBack : FailureProcessingResult.Continue;
            }
        }

        /// <summary>Straight stair from base_level to top_level, starting at `start`, climbing along `direction`.</summary>
        private static JsonObject StairsCreate(Ctx c)
        {
            var bl = c.GetLevel("base_level");
            var tl = c.GetLevel("top_level");
            if (tl.Elevation <= bl.Elevation) throw new BridgeException("invalid_argument", "top_level must be above base_level.");
            var start = c.ReqPt("start");
            var dir = c.Has("direction") ? c.Pt(c.P["direction"], "direction") : new XYZ(1, 0, 0);
            dir = new XYZ(dir.X, dir.Y, 0);
            if (dir.GetLength() < 1e-9) throw new BridgeException("invalid_argument", "direction must be a non-zero [dx, dy].");
            dir = dir.Normalize();
            double width = c.Len("width", c.Units == "mm" ? 1200 : c.Units == "cm" ? 120 : c.Units == "ft" ? 4 : 1.2);

            var fp = new StairsFailures();
            ElementId stairsId;
            using (var scope = new StairsEditScope(c.Doc, "AE Bridge: stairs"))
            {
                stairsId = scope.Start(bl.Id, tl.Id);
                using (var t = new Transaction(c.Doc, "AE Bridge: stair run"))
                {
                    t.Start();
                    var stairs = (Stairs)c.Doc.GetElement(stairsId);
                    if (c.Has("type"))
                    {
                        var st = c.FindType<StairsType>(c.Str("type"), BuiltInCategory.OST_Stairs);
                        stairs.ChangeTypeId(st.Id);
                    }
                    int risers = Math.Max(2, stairs.DesiredRisersNumber);
                    double tread = stairs.ActualTreadDepth > 0 ? stairs.ActualTreadDepth : 0.92; // ~280 mm fallback
                    var a = new XYZ(start.X, start.Y, bl.Elevation);
                    var b = a + dir * (tread * (risers - 1));
                    var run = StairsRun.CreateStraightRun(c.Doc, stairsId, Line.CreateBound(a, b), StairsRunJustification.Center);
                    run.ActualRunWidth = width;
                    t.Commit();
                }
                scope.Commit(fp);
            }
            c.Warnings.AddRange(fp.Warnings);
            if (fp.Errors.Count > 0 || c.Doc.GetElement(stairsId) == null)
                throw new BridgeException("transaction_failed", "Revit rejected the stairs: " + string.Join(" | ", fp.Errors));

            var created = new List<Element> { c.Doc.GetElement(stairsId) };
            string? railNote = null;
            // Revit may already have added railings automatically (project's default stair railing setting).
            var auto = ((Stairs)c.Doc.GetElement(stairsId)).GetAssociatedRailings().ToList();
            if (!c.Bool("railings", true))
            {
                if (auto.Count > 0) c.Tx("Remove stair railings", () => c.Doc.Delete(auto));
            }
            else if (auto.Count > 0)
            {
                if (c.Has("railing_type"))
                {
                    var rt = c.FindType<RailingType>(c.Str("railing_type"));
                    c.Tx("Stair railing type", () => { foreach (var id in auto) c.Doc.GetElement(id).ChangeTypeId(rt.Id); return 0; });
                }
                created.AddRange(auto.Select(id => c.Doc.GetElement(id)));
            }
            else
            {
                var rtypes = new FilteredElementCollector(c.Doc).OfClass(typeof(RailingType)).Cast<RailingType>().ToList();
                if (rtypes.Count == 0) railNote = "No railing type in the project, so no railings were added.";
                else
                {
                    var rt = c.Has("railing_type") ? c.FindType<RailingType>(c.Str("railing_type")) : rtypes[0];
                    c.Tx("Stair railings", () =>
                    {
                        foreach (var id in Railing.Create(c.Doc, stairsId, rt.Id, RailingPlacementPosition.Treads))
                            created.Add(c.Doc.GetElement(id));
                        return 0;
                    });
                }
            }
            var s = (Stairs)c.Doc.GetElement(stairsId);
            var o = Created(c, created, railNote);
            o["risers"] = s.ActualRisersNumber;
            o["riser_height"] = c.Out(s.ActualRiserHeight);
            o["tread_depth"] = c.Out(s.ActualTreadDepth);
            o["run_length"] = c.Out(s.ActualTreadDepth * (s.ActualRisersNumber - 1));
            return o;
        }

        private static JsonObject RailingCreate(Ctx c) => c.Tx("Create railing", () =>
        {
            var level = c.GetLevel();
            var pts = c.Pts("points");
            if (pts.Count < 2) throw new BridgeException("invalid_argument", "A railing path needs at least 2 points.");
            var loop = new CurveLoop();
            for (int i = 0; i < pts.Count - 1; i++)
                loop.Append(Line.CreateBound(new XYZ(pts[i].X, pts[i].Y, level.Elevation), new XYZ(pts[i + 1].X, pts[i + 1].Y, level.Elevation)));
            var type = c.FindType<RailingType>(c.Str("type"));
            var r = Railing.Create(c.Doc, loop, type.Id, level.Id);
            return Created(c, new[] { r });
        });

        // ================================================================== openings

        private static CurveArray Profile(Ctx c, double z)
        {
            var pts = c.Pts("points");
            if (pts.Count < 3) throw new BridgeException("invalid_argument", "An opening outline needs at least 3 points.");
            var arr = new CurveArray();
            for (int i = 0; i < pts.Count; i++)
            {
                var a = new XYZ(pts[i].X, pts[i].Y, z);
                var b = new XYZ(pts[(i + 1) % pts.Count].X, pts[(i + 1) % pts.Count].Y, z);
                if (a.DistanceTo(b) > 1e-3) arr.Append(Line.CreateBound(a, b));
            }
            return arr;
        }

        /// <summary>kind=wall: rectangular hole in a wall. kind=floor: hole in a floor/roof/ceiling. kind=shaft: vertical shaft between levels.</summary>
        private static JsonObject OpeningCreate(Ctx c) => c.Tx("Create opening", () =>
        {
            var kind = (c.Str("kind") ?? "wall").ToLowerInvariant();
            Opening op;
            switch (kind)
            {
                case "wall":
                {
                    var wall = c.Elem((long)c.ReqNum("host_id")) as Wall ?? throw new BridgeException("invalid_argument", "host_id must be a wall.");
                    var lc = (LocationCurve)wall.Location;
                    var curve = lc.Curve;
                    var lvl = (Level)c.Doc.GetElement(wall.LevelId);
                    double along = c.ReqLen("distance");
                    double w = c.ReqLen("width"), h = c.ReqLen("height"), sill = c.Len("sill_height", 0);
                    if (along < 0 || along + w > curve.Length + 1e-6) throw new BridgeException("invalid_argument", $"The opening does not fit on the wall (wall length {c.Out(curve.Length)} {c.Units}).");
                    var p0 = curve.GetEndPoint(0);
                    var d = (curve.GetEndPoint(1) - p0).Normalize();
                    var a = p0 + d * along; var b = p0 + d * (along + w);
                    op = c.Doc.Create.NewOpening(wall, new XYZ(a.X, a.Y, lvl.Elevation + sill), new XYZ(b.X, b.Y, lvl.Elevation + sill + h));
                    break;
                }
                case "floor":
                {
                    var host = c.Elem((long)c.ReqNum("host_id"));
                    if (host is not Floor && host is not RoofBase && host is not Ceiling)
                        throw new BridgeException("invalid_argument", "host_id must be a floor, roof or ceiling.");
                    double z = (c.Doc.GetElement(host.LevelId) as Level)?.Elevation ?? 0;
                    op = c.Doc.Create.NewOpening(host, Profile(c, z), true);
                    break;
                }
                case "shaft":
                {
                    var bl = c.GetLevel("base_level"); var tl = c.GetLevel("top_level");
                    op = c.Doc.Create.NewOpening(bl, tl, Profile(c, bl.Elevation));
                    break;
                }
                default: throw new BridgeException("invalid_argument", "kind must be wall, floor or shaft.");
            }
            return Created(c, new[] { op });
        });

        // ================================================================== tags + dimensions

        private static View PlanView(Ctx c, Level? level = null)
        {
            if (c.Has("view_id")) return c.Elem((long)c.ReqNum("view_id")) as View ?? throw new BridgeException("invalid_argument", "view_id is not a view.");
            var av = c.App.ActiveUIDocument?.ActiveView;
            if (av is ViewPlan vp && !vp.IsTemplate && (level == null || vp.GenLevel?.Id == level.Id)) return vp;
            var plan = new FilteredElementCollector(c.Doc).OfClass(typeof(ViewPlan)).Cast<ViewPlan>()
                .FirstOrDefault(v => !v.IsTemplate && v.ViewType == ViewType.FloorPlan && (level == null || v.GenLevel?.Id == level.Id));
            return plan ?? throw new BridgeException("not_found", "No floor plan view found. Create one with revit_create_view or pass view_id.");
        }

        /// <summary>target=rooms: tag every untagged room shown in the plan. target=elements: tag given ids (doors, windows, walls...).</summary>
        private static JsonObject TagCreate(Ctx c) => c.Tx("Tag", () =>
        {
            var target = (c.Str("target") ?? "rooms").ToLowerInvariant();
            var made = new List<Element>();
            var skipped = new JsonArray();
            if (target == "rooms")
            {
                var view = (ViewPlan)PlanView(c, c.Has("level") ? c.GetLevel() : null);
                var tagged = new FilteredElementCollector(c.Doc, view.Id).OfCategory(BuiltInCategory.OST_RoomTags)
                    .Cast<RoomTag>().Select(t => t.TaggedLocalRoomId).ToHashSet();
                var rooms = new FilteredElementCollector(c.Doc).OfCategory(BuiltInCategory.OST_Rooms).Cast<Room>()
                    .Where(r => r.Area > 0 && r.LevelId == view.GenLevel.Id && !tagged.Contains(r.Id));
                foreach (var r in rooms)
                {
                    var p = ((LocationPoint)r.Location).Point;
                    made.Add(c.Doc.Create.NewRoomTag(new LinkElementId(r.Id), new UV(p.X, p.Y), view.Id));
                }
            }
            else if (target == "elements")
            {
                var view = PlanView(c);
                foreach (var id in c.Ids("ids"))
                {
                    var e = c.Doc.GetElement(id);
                    XYZ? at = e?.Location switch
                    {
                        LocationPoint lp => lp.Point,
                        LocationCurve lc => lc.Curve.Evaluate(0.5, true),
                        _ => null,
                    };
                    if (e == null || at == null) { skipped.Add(id.Val()); continue; }
                    try
                    {
                        made.Add(IndependentTag.Create(c.Doc, view.Id, new Reference(e), c.Bool("leader", false),
                            TagMode.TM_ADDBY_CATEGORY, TagOrientation.Horizontal, at));
                    }
                    catch (Autodesk.Revit.Exceptions.ArgumentException) { skipped.Add(id.Val()); }
                }
            }
            else throw new BridgeException("invalid_argument", "target must be rooms or elements.");
            var o = Created(c, made);
            if (skipped.Count > 0) { o["skipped_ids"] = skipped; o["note"] = "Skipped elements have no location or no tag family loaded for their category."; }
            return o;
        });

        /// <summary>Linear dimension between grids, levels (in sections) or walls (wall faces). The line passes through `point`.</summary>
        private static JsonObject DimensionCreate(Ctx c) => c.Tx("Create dimension", () =>
        {
            var view = c.Has("view_id") ? (View)c.Elem((long)c.ReqNum("view_id")) : (c.App.ActiveUIDocument?.ActiveView ?? PlanView(c));
            var ids = c.Ids("ids");
            if (ids.Count < 2) throw new BridgeException("invalid_argument", "Give at least two ids (grids, levels or parallel walls).");
            var refs = new ReferenceArray();
            XYZ? along = null;
            foreach (var id in ids)
            {
                var e = c.Doc.GetElement(id) ?? throw new BridgeException("not_found", $"Element {id.Val()} not found.");
                switch (e)
                {
                    case Grid g:
                        refs.Append(new Reference(g));
                        along ??= (g.Curve.GetEndPoint(1) - g.Curve.GetEndPoint(0)).Normalize();
                        break;
                    case Level l:
                        refs.Append(new Reference(l));
                        along ??= XYZ.BasisX;
                        break;
                    case Wall w:
                        var side = (c.Str("wall_face") ?? "exterior") == "interior" ? ShellLayerType.Interior : ShellLayerType.Exterior;
                        var faces = HostObjectUtils.GetSideFaces(w, side);
                        if (faces.Count == 0) throw new BridgeException("invalid_argument", $"Wall {id.Val()} has no {side} face reference.");
                        refs.Append(faces[0]);
                        var lc = (LocationCurve)w.Location;
                        along ??= (lc.Curve.GetEndPoint(1) - lc.Curve.GetEndPoint(0)).Normalize();
                        break;
                    default:
                        throw new BridgeException("invalid_argument", $"Element {id.Val()} ({e.Category?.Name}) cannot be dimensioned here; use grids, levels or walls.");
                }
            }
            var p = c.ReqPt("point");
            XYZ dir = view.ViewType == ViewType.Section || view.ViewType == ViewType.Elevation
                ? XYZ.BasisZ
                : new XYZ(-along!.Y, along.X, 0); // perpendicular to the dimensioned elements
            var line = Line.CreateBound(p - dir * 100, p + dir * 100);
            var dim = c.Doc.Create.NewDimension(view, line, refs);
            var o = Created(c, new[] { dim });
            o["value"] = dim.Value.HasValue ? c.Out(dim.Value.Value) : null;
            if (dim.Segments.Size > 0)
            {
                var seg = new JsonArray();
                foreach (DimensionSegment s in dim.Segments) seg.Add(s.Value.HasValue ? c.Out(s.Value.Value) : null);
                o["segments"] = seg;
            }
            return o;
        });

        // ================================================================== MEP

        private static XYZ AtLevel(Ctx c, string key, Level level)
        {
            var p = c.ReqPt(key);
            return new XYZ(p.X, p.Y, level.Elevation + p.Z);
        }

        private static JsonObject PipeCreate(Ctx c) => c.Tx("Create pipe", () =>
        {
            var level = c.GetLevel();
            var sys = c.FindType<PipingSystemType>(c.Str("system_type"));
            var type = c.FindType<PipeType>(c.Str("type"));
            var pipe = Pipe.Create(c.Doc, sys.Id, type.Id, level.Id, AtLevel(c, "start", level), AtLevel(c, "end", level));
            if (c.Has("diameter")) pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)?.Set(c.ReqLen("diameter"));
            var o = Created(c, new[] { pipe });
            o["diameter"] = c.Out(pipe.Diameter);
            o["system_type"] = sys.Name;
            return o;
        });

        private static JsonObject DuctCreate(Ctx c) => c.Tx("Create duct", () =>
        {
            var level = c.GetLevel();
            var sys = c.FindType<MechanicalSystemType>(c.Str("system_type"));
            var type = c.FindType<DuctType>(c.Str("type"));
            var duct = Duct.Create(c.Doc, sys.Id, type.Id, level.Id, AtLevel(c, "start", level), AtLevel(c, "end", level));
            if (c.Has("diameter")) duct.get_Parameter(BuiltInParameter.RBS_CURVE_DIAMETER_PARAM)?.Set(c.ReqLen("diameter"));
            if (c.Has("width")) duct.get_Parameter(BuiltInParameter.RBS_CURVE_WIDTH_PARAM)?.Set(c.ReqLen("width"));
            if (c.Has("height")) duct.get_Parameter(BuiltInParameter.RBS_CURVE_HEIGHT_PARAM)?.Set(c.ReqLen("height"));
            var o = Created(c, new[] { duct });
            o["system_type"] = sys.Name;
            return o;
        });
    }
}
