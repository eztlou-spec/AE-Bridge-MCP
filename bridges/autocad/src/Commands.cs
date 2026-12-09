using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.Colors;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace AEBridge.AutoCAD
{
    /// <summary>
    /// AutoCAD commands. All run on the main thread (see Dispatcher). Coordinates arrive in the
    /// caller's `units` (default m) and are converted to the drawing's INSUNITS.
    /// </summary>
    internal static class Commands
    {
        private delegate JsonNode? Handler(Call c);

        private static readonly Dictionary<string, Handler> Map = new()
        {
            ["app.info"] = AppInfo,
            ["documents.list"] = DocumentsList,
            ["document.info"] = DocumentInfo,
            ["layers.list"] = LayersList,
            ["blocks.list"] = BlocksList,
            ["entities.query"] = EntitiesQuery,
            ["entities.get"] = EntitiesGet,
            ["layer.create"] = LayerCreate,
            ["draw.line"] = DrawLine,
            ["draw.polyline"] = DrawPolyline,
            ["draw.rectangle"] = DrawRectangle,
            ["draw.circle"] = DrawCircle,
            ["draw.arc"] = DrawArc,
            ["draw.text"] = DrawText,
            ["draw.dimension"] = DrawDimension,
            ["block.insert"] = BlockInsert,
            ["entities.move"] = EntitiesMove,
            ["entities.set_layer"] = EntitiesSetLayer,
            ["entities.delete"] = EntitiesDelete,
            ["batch"] = Batch,
            ["export.dwg"] = ExportDwg,
            ["export.dxf"] = ExportDxf,
            ["view.zoom_extents"] = ZoomExtents,
            ["undo"] = Undo,
        };

        // Methods allowed inside "batch".
        private static readonly HashSet<string> Batchable = new()
        {
            "layer.create", "draw.line", "draw.polyline", "draw.rectangle", "draw.circle", "draw.arc",
            "draw.text", "draw.dimension", "block.insert", "entities.move", "entities.set_layer",
        };

        public static bool Exists(string method) => Map.ContainsKey(method);
        public static JsonNode?[] Names() => Map.Keys.OrderBy(k => k).Select(k => (JsonNode?)k).ToArray();

        public static JsonNode? Run(string method, JsonObject prm)
        {
            var c = new Call(prm);
            return Map[method](c);
        }

        // =============================================================== context

        private sealed class Call
        {
            public readonly JsonObject P;
            public Call(JsonObject p) { P = p; }

            public Document Doc
            {
                get
                {
                    var title = Str("document");
                    if (!string.IsNullOrEmpty(title))
                    {
                        foreach (Document d in AcApp.DocumentManager)
                            if (string.Equals(Path.GetFileName(d.Name), title, StringComparison.OrdinalIgnoreCase)
                                || string.Equals(Path.GetFileNameWithoutExtension(d.Name), title, StringComparison.OrdinalIgnoreCase)
                                || string.Equals(d.Name, title, StringComparison.OrdinalIgnoreCase))
                                return d;
                        throw new BridgeException("no_document", $"No open drawing named '{title}'.");
                    }
                    return AcApp.DocumentManager.MdiActiveDocument ?? throw new BridgeException("no_document", "No drawing is open in AutoCAD.");
                }
            }

            public string? Str(string k) => P[k]?.GetValue<string>();
            public string Need(string k) => Str(k) ?? throw new BridgeException("missing_param", $"Parameter '{k}' is required.");
            public double Num(string k, double dflt) => P[k] == null ? dflt : P[k]!.GetValue<double>();
            public double NeedNum(string k) => P[k] == null ? throw new BridgeException("missing_param", $"Parameter '{k}' is required.") : P[k]!.GetValue<double>();
            public bool Bool(string k, bool dflt) => P[k] == null ? dflt : P[k]!.GetValue<bool>();
            public int Int(string k, int dflt) => P[k] == null ? dflt : P[k]!.GetValue<int>();

            /// <summary>Factor that turns the caller's units into drawing units.</summary>
            public double Scale(Database db)
            {
                var units = Str("units") ?? "m";
                var from = UnitToMeters(units) ?? throw new BridgeException("bad_units", $"Unknown units '{units}'.");
                var to = DrawingUnitMeters(db);
                return to == null ? 1.0 : from / to.Value;
            }

            public double Len(string k, Database db) => NeedNum(k) * Scale(db);

            public Point3d Pt(string k, Database db) => ToPoint(P[k] as JsonArray ?? throw new BridgeException("missing_param", $"Parameter '{k}' ([x, y] or [x, y, z]) is required."), Scale(db));

            public List<Point3d> Pts(string k, Database db)
            {
                var arr = P[k] as JsonArray ?? throw new BridgeException("missing_param", $"Parameter '{k}' (list of points) is required.");
                var s = Scale(db);
                return arr.Select(n => ToPoint(n as JsonArray ?? throw new BridgeException("invalid_argument", "Each point must be [x, y] or [x, y, z]."), s)).ToList();
            }

            public List<string> Handles()
            {
                var arr = P["handles"] as JsonArray ?? throw new BridgeException("missing_param", "Parameter 'handles' (list of entity handles) is required.");
                return arr.Select(n => n!.GetValue<string>()).ToList();
            }
        }

        private static Point3d ToPoint(JsonArray a, double s)
        {
            if (a.Count < 2 || a.Count > 3) throw new BridgeException("invalid_argument", "A point is [x, y] or [x, y, z].");
            double z = a.Count == 3 ? a[2]!.GetValue<double>() : 0;
            return new Point3d(a[0]!.GetValue<double>() * s, a[1]!.GetValue<double>() * s, z * s);
        }

        private static double? UnitToMeters(string u) => u switch
        {
            "m" => 1.0, "cm" => 0.01, "mm" => 0.001, "ft" => 0.3048, "in" => 0.0254, _ => null,
        };

        private static double? DrawingUnitMeters(Database db) => db.Insunits switch
        {
            UnitsValue.Meters => 1.0,
            UnitsValue.Centimeters => 0.01,
            UnitsValue.Millimeters => 0.001,
            UnitsValue.Feet => 0.3048,
            UnitsValue.Inches => 0.0254,
            UnitsValue.Decimeters => 0.1,
            UnitsValue.Kilometers => 1000.0,
            _ => null, // unitless: numbers are used as given
        };

        private static string UnitName(Database db) => db.Insunits switch
        {
            UnitsValue.Meters => "m",
            UnitsValue.Centimeters => "cm",
            UnitsValue.Millimeters => "mm",
            UnitsValue.Feet => "ft",
            UnitsValue.Inches => "in",
            UnitsValue.Undefined => "unitless",
            var u => u.ToString(),
        };

        private static JsonArray Arr(Point3d p, double inv) => new JsonArray(Math.Round(p.X * inv, 6), Math.Round(p.Y * inv, 6), Math.Round(p.Z * inv, 6));

        /// <summary>Open a write transaction with the document locked (required from application context).</summary>
        private static T Write<T>(Call c, Func<Document, Database, Transaction, T> body)
        {
            var doc = c.Doc;
            using (doc.LockDocument())
            using (var tr = doc.Database.TransactionManager.StartTransaction())
            {
                var r = body(doc, doc.Database, tr);
                tr.Commit();
                return r;
            }
        }

        private static T Read<T>(Call c, Func<Document, Database, Transaction, T> body)
        {
            var doc = c.Doc;
            using (doc.LockDocument(DocumentLockMode.ProtectedAutoWrite, null, null, false))
            using (var tr = doc.Database.TransactionManager.StartTransaction())
            {
                var r = body(doc, doc.Database, tr);
                tr.Commit();
                return r;
            }
        }

        private static BlockTableRecord ModelSpace(Database db, Transaction tr, OpenMode mode = OpenMode.ForWrite)
        {
            var bt = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
            return (BlockTableRecord)tr.GetObject(bt[BlockTableRecord.ModelSpace], mode);
        }

        private static ObjectId Id(Database db, string handle)
        {
            long h;
            try { h = Convert.ToInt64(handle, 16); }
            catch (FormatException) { throw new BridgeException("invalid_argument", $"'{handle}' is not an entity handle (hex)."); }
            if (!db.TryGetObjectId(new Handle(h), out var id) || id.IsErased)
                throw new BridgeException("not_found", $"No entity with handle {handle}.");
            return id;
        }

        private static string EnsureLayer(Database db, Transaction tr, string? name)
        {
            if (string.IsNullOrEmpty(name)) return "";
            var lt = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
            if (!lt.Has(name)) throw new BridgeException("not_found", $"Layer '{name}' does not exist. Create it with layer.create first.");
            return name;
        }

        private static JsonObject Add(Call c, Func<Database, Transaction, Entity> make)
        {
            return Write(c, (doc, db, tr) =>
            {
                var ms = ModelSpace(db, tr);
                var ent = make(db, tr);
                var layer = EnsureLayer(db, tr, c.Str("layer"));
                if (layer != "") ent.Layer = layer;
                if (c.P["color"] != null) ent.ColorIndex = c.Int("color", 256);
                ms.AppendEntity(ent);
                tr.AddNewlyCreatedDBObject(ent, true);
                return Describe(ent, 1.0 / c.Scale(db));
            });
        }

        private static JsonObject Describe(Entity e, double inv)
        {
            var o = new JsonObject
            {
                ["handle"] = e.Handle.ToString(),
                ["type"] = e.GetRXClass().DxfName,
                ["layer"] = e.Layer,
                ["color"] = e.ColorIndex,
            };
            try
            {
                var ext = e.GeometricExtents;
                o["bbox_min"] = Arr(ext.MinPoint, inv);
                o["bbox_max"] = Arr(ext.MaxPoint, inv);
            }
            catch (Autodesk.AutoCAD.Runtime.Exception) { }
            switch (e)
            {
                case Line l: o["length"] = Math.Round(l.Length * inv, 6); break;
                case Polyline p: o["length"] = Math.Round(p.Length * inv, 6); o["closed"] = p.Closed; if (p.Closed) o["area"] = Math.Round(p.Area * inv * inv, 6); o["vertices"] = p.NumberOfVertices; break;
                case Circle ci: o["radius"] = Math.Round(ci.Radius * inv, 6); o["center"] = Arr(ci.Center, inv); break;
                case Arc a: o["radius"] = Math.Round(a.Radius * inv, 6); o["center"] = Arr(a.Center, inv); break;
                case MText mt: o["text"] = mt.Text; break;
                case DBText t: o["text"] = t.TextString; break;
                case BlockReference br: o["block"] = br.Name; o["position"] = Arr(br.Position, inv); break;
                case Dimension d: o["measurement"] = Math.Round(d.Measurement * inv, 6); break;
            }
            return o;
        }

        // =============================================================== read

        private static JsonNode? AppInfo(Call c)
        {
            var active = AcApp.DocumentManager.MdiActiveDocument;
            return new JsonObject
            {
                ["product"] = App.Product,
                ["version"] = App.Version,
                ["build"] = Convert.ToString(AcApp.GetSystemVariable("ACADVER")),
                ["documents"] = AcApp.DocumentManager.Count,
                ["active_document"] = active == null ? null : Path.GetFileName(active.Name),
                ["note"] = "Generic AutoCAD tools. They also work in AutoCAD Architecture, MEP, Electrical, Civil 3D, Plant 3D and Advance Steel (vertical-specific objects are reported as their DXF type only).",
            };
        }

        private static JsonNode? DocumentsList(Call c)
        {
            var arr = new JsonArray();
            var active = AcApp.DocumentManager.MdiActiveDocument;
            foreach (Document d in AcApp.DocumentManager)
                arr.Add(new JsonObject { ["title"] = Path.GetFileName(d.Name), ["path"] = d.IsNamedDrawing ? d.Name : null, ["active"] = d == active });
            return new JsonObject { ["documents"] = arr };
        }

        private static JsonNode? DocumentInfo(Call c) => Read(c, (doc, db, tr) =>
        {
            var ms = ModelSpace(db, tr, OpenMode.ForRead);
            int n = 0;
            foreach (ObjectId _ in ms) n++;
            var lt = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
            int layers = 0;
            foreach (ObjectId _ in lt) layers++;
            var inv = 1.0 / c.Scale(db);
            var clayer = (LayerTableRecord)tr.GetObject(db.Clayer, OpenMode.ForRead);
            return (JsonNode?)new JsonObject
            {
                ["title"] = Path.GetFileName(doc.Name),
                ["path"] = doc.IsNamedDrawing ? doc.Name : null,
                ["saved"] = doc.IsNamedDrawing && File.Exists(doc.Name),
                ["is_modified"] = Convert.ToInt32(AcApp.GetSystemVariable("DBMOD")) != 0,
                ["drawing_units"] = UnitName(db),
                ["model_space_entities"] = n,
                ["layers"] = layers,
                ["current_layer"] = clayer.Name,
                ["extents_min"] = Arr(db.Extmin, inv),
                ["extents_max"] = Arr(db.Extmax, inv),
                ["units"] = c.Str("units") ?? "m",
            };
        });

        private static JsonNode? LayersList(Call c) => Read(c, (doc, db, tr) =>
        {
            var arr = new JsonArray();
            var lt = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
            foreach (ObjectId id in lt)
            {
                var l = (LayerTableRecord)tr.GetObject(id, OpenMode.ForRead);
                arr.Add(new JsonObject { ["name"] = l.Name, ["color"] = l.Color.ColorIndex, ["off"] = l.IsOff, ["frozen"] = l.IsFrozen, ["locked"] = l.IsLocked });
            }
            return (JsonNode?)new JsonObject { ["layers"] = arr };
        });

        private static JsonNode? BlocksList(Call c) => Read(c, (doc, db, tr) =>
        {
            var arr = new JsonArray();
            var bt = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
            foreach (ObjectId id in bt)
            {
                var b = (BlockTableRecord)tr.GetObject(id, OpenMode.ForRead);
                if (b.IsLayout || b.IsAnonymous || b.IsFromExternalReference) continue;
                arr.Add(new JsonObject { ["name"] = b.Name, ["references"] = b.GetBlockReferenceIds(true, false).Count, ["has_attributes"] = b.HasAttributeDefinitions });
            }
            return (JsonNode?)new JsonObject { ["blocks"] = arr };
        });

        private static JsonNode? EntitiesQuery(Call c) => Read(c, (doc, db, tr) =>
        {
            var type = c.Str("type")?.ToUpperInvariant();
            var layer = c.Str("layer");
            int limit = Math.Clamp(c.Int("limit", 500), 1, 5000);
            var inv = 1.0 / c.Scale(db);
            var arr = new JsonArray();
            var counts = new SortedDictionary<string, int>();
            int total = 0;
            foreach (ObjectId id in ModelSpace(db, tr, OpenMode.ForRead))
            {
                var e = (Entity)tr.GetObject(id, OpenMode.ForRead);
                var dxf = e.GetRXClass().DxfName;
                if (type != null && dxf != type) continue;
                if (layer != null && !string.Equals(e.Layer, layer, StringComparison.OrdinalIgnoreCase)) continue;
                total++;
                counts[dxf] = counts.TryGetValue(dxf, out var k) ? k + 1 : 1;
                if (arr.Count < limit) arr.Add(Describe(e, inv));
            }
            var byType = new JsonObject();
            foreach (var kv in counts) byType[kv.Key] = kv.Value;
            return (JsonNode?)new JsonObject { ["total"] = total, ["returned"] = arr.Count, ["by_type"] = byType, ["entities"] = arr, ["units"] = c.Str("units") ?? "m" };
        });

        private static JsonNode? EntitiesGet(Call c) => Read(c, (doc, db, tr) =>
        {
            var inv = 1.0 / c.Scale(db);
            var arr = new JsonArray();
            foreach (var h in c.Handles())
            {
                try { arr.Add(Describe((Entity)tr.GetObject(Id(db, h), OpenMode.ForRead), inv)); }
                catch (BridgeException e) { arr.Add(new JsonObject { ["handle"] = h, ["error"] = e.Message }); }
            }
            return (JsonNode?)new JsonObject { ["entities"] = arr };
        });

        // =============================================================== write

        private static JsonNode? LayerCreate(Call c) => Write(c, (doc, db, tr) =>
        {
            var name = c.Need("name");
            SymbolUtilityServices.ValidateSymbolName(name, false);
            var lt = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
            if (lt.Has(name)) return (JsonNode?)new JsonObject { ["name"] = name, ["created"] = false, ["message"] = "Layer already exists." };
            lt.UpgradeOpen();
            var rec = new LayerTableRecord { Name = name, Color = Color.FromColorIndex(ColorMethod.ByAci, (short)Math.Clamp(c.Int("color", 7), 1, 255)) };
            lt.Add(rec);
            tr.AddNewlyCreatedDBObject(rec, true);
            if (c.Bool("make_current", false)) db.Clayer = rec.ObjectId;
            return new JsonObject { ["name"] = name, ["created"] = true };
        });

        private static JsonNode? DrawLine(Call c) => Add(c, (db, tr) => new Line(c.Pt("start", db), c.Pt("end", db)));

        private static Polyline MakePolyline(IList<Point3d> pts, bool closed)
        {
            if (pts.Count < 2) throw new BridgeException("invalid_argument", "A polyline needs at least 2 points.");
            var pl = new Polyline();
            for (int i = 0; i < pts.Count; i++) pl.AddVertexAt(i, new Point2d(pts[i].X, pts[i].Y), 0, 0, 0);
            pl.Elevation = pts[0].Z;
            pl.Closed = closed;
            return pl;
        }

        private static JsonNode? DrawPolyline(Call c) => Add(c, (db, tr) => MakePolyline(c.Pts("points", db), c.Bool("closed", false)));

        private static JsonNode? DrawRectangle(Call c) => Add(c, (db, tr) =>
        {
            var p = c.Pt("corner", db);
            double w = c.Len("width", db), h = c.Len("height", db);
            return MakePolyline(new[] { p, new Point3d(p.X + w, p.Y, p.Z), new Point3d(p.X + w, p.Y + h, p.Z), new Point3d(p.X, p.Y + h, p.Z) }, true);
        });

        private static JsonNode? DrawCircle(Call c) => Add(c, (db, tr) => new Circle(c.Pt("center", db), Vector3d.ZAxis, c.Len("radius", db)));

        private static JsonNode? DrawArc(Call c) => Add(c, (db, tr) =>
            new Arc(c.Pt("center", db), c.Len("radius", db), c.NeedNum("start_angle") * Math.PI / 180, c.NeedNum("end_angle") * Math.PI / 180));

        private static JsonNode? DrawText(Call c) => Add(c, (db, tr) => new MText
        {
            Location = c.Pt("point", db),
            Contents = c.Need("text"),
            TextHeight = c.P["height"] == null ? db.Textsize : c.Len("height", db),
            Rotation = c.Num("rotation", 0) * Math.PI / 180,
        });

        private static JsonNode? DrawDimension(Call c) => Add(c, (db, tr) =>
            new AlignedDimension(c.Pt("p1", db), c.Pt("p2", db), c.Pt("dim_line_point", db), "", db.Dimstyle));

        private static JsonNode? BlockInsert(Call c) => Write(c, (doc, db, tr) =>
        {
            var name = c.Need("name");
            var bt = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
            if (!bt.Has(name)) throw new BridgeException("not_found", $"Block '{name}' is not defined in this drawing. Use blocks.list.");
            var def = (BlockTableRecord)tr.GetObject(bt[name], OpenMode.ForRead);
            var br = new BlockReference(c.Pt("point", db), def.ObjectId)
            {
                ScaleFactors = new Scale3d(c.Num("scale", 1.0)),
                Rotation = c.Num("rotation", 0) * Math.PI / 180,
            };
            var layer = EnsureLayer(db, tr, c.Str("layer"));
            if (layer != "") br.Layer = layer;
            var ms = ModelSpace(db, tr);
            ms.AppendEntity(br);
            tr.AddNewlyCreatedDBObject(br, true);
            var values = c.P["attributes"] as JsonObject;
            if (def.HasAttributeDefinitions)
            {
                foreach (ObjectId id in def)
                {
                    if (tr.GetObject(id, OpenMode.ForRead) is AttributeDefinition ad && !ad.Constant)
                    {
                        var ar = new AttributeReference();
                        ar.SetAttributeFromBlock(ad, br.BlockTransform);
                        if (values?[ad.Tag] != null) ar.TextString = values[ad.Tag]!.GetValue<string>();
                        br.AttributeCollection.AppendAttribute(ar);
                        tr.AddNewlyCreatedDBObject(ar, true);
                    }
                }
            }
            return (JsonNode?)Describe(br, 1.0 / c.Scale(db));
        });

        private static JsonNode? EntitiesMove(Call c) => Write(c, (doc, db, tr) =>
        {
            var off = c.Pt("offset", db);
            var m = Matrix3d.Displacement(new Vector3d(off.X, off.Y, off.Z));
            int n = 0;
            foreach (var h in c.Handles()) { ((Entity)tr.GetObject(Id(db, h), OpenMode.ForWrite)).TransformBy(m); n++; }
            return (JsonNode?)new JsonObject { ["moved"] = n };
        });

        private static JsonNode? EntitiesSetLayer(Call c) => Write(c, (doc, db, tr) =>
        {
            var layer = EnsureLayer(db, tr, c.Need("layer"));
            int n = 0;
            foreach (var h in c.Handles()) { ((Entity)tr.GetObject(Id(db, h), OpenMode.ForWrite)).Layer = layer; n++; }
            return (JsonNode?)new JsonObject { ["changed"] = n, ["layer"] = layer };
        });

        private static JsonNode? EntitiesDelete(Call c) => Write(c, (doc, db, tr) =>
        {
            int n = 0;
            foreach (var h in c.Handles()) { ((Entity)tr.GetObject(Id(db, h), OpenMode.ForWrite)).Erase(); n++; }
            return (JsonNode?)new JsonObject { ["deleted"] = n };
        });

        /// <summary>All operations in one outer transaction: everything is kept, or nothing.</summary>
        private static JsonNode? Batch(Call c)
        {
            var ops = c.P["operations"] as JsonArray ?? throw new BridgeException("missing_param", "Parameter 'operations' is required.");
            var doc = c.Doc;
            var results = new JsonArray();
            using (doc.LockDocument())
            using (var outer = doc.Database.TransactionManager.StartTransaction())
            {
                for (int i = 0; i < ops.Count; i++)
                {
                    var op = ops[i] as JsonObject ?? throw new BridgeException("invalid_argument", $"Operation {i} is not an object.");
                    var method = op["method"]?.GetValue<string>() ?? "";
                    if (!Batchable.Contains(method)) throw new BridgeException("invalid_argument", $"Operation {i}: '{method}' is not allowed in a batch.");
                    var prm = (op["params"] as JsonObject)?.DeepClone() as JsonObject ?? new JsonObject();
                    foreach (var k in new[] { "units", "document" })
                        if (prm[k] == null && c.P[k] != null) prm[k] = c.P[k]!.DeepClone();
                    try { results.Add(Map[method](new Call(prm))); }
                    catch (System.Exception ex)
                    {
                        outer.Abort();
                        throw new BridgeException("batch_failed", $"Operation {i} ({method}) failed: {ex.Message}. Nothing was changed.");
                    }
                }
                outer.Commit();
            }
            return new JsonObject { ["completed"] = results.Count, ["results"] = results };
        }

        // =============================================================== export / view

        private static string OutPath(Call c, string ext)
        {
            var folder = c.Need("folder");
            Directory.CreateDirectory(folder);
            var name = string.Concat((c.Str("name") ?? "export").Split(Path.GetInvalidFileNameChars()));
            var p = Path.Combine(folder, $"{name}.{ext}");
            if (File.Exists(p)) p = Path.Combine(folder, $"{name}-{DateTime.Now:yyyyMMdd-HHmmss}.{ext}");
            return p;
        }

        private static JsonNode? ExportCopy(Call c, string ext)
        {
            var doc = c.Doc;
            var path = OutPath(c, ext);
            using (doc.LockDocument())
            using (var copy = doc.Database.Wblock()) // copy of model space; the open drawing is not touched
            {
                if (ext == "dxf") copy.DxfOut(path, 16, DwgVersion.Current);
                else copy.SaveAs(path, DwgVersion.Current);
            }
            return new JsonObject { ["file"] = path, ["bytes"] = new FileInfo(path).Length };
        }

        private static JsonNode? ExportDwg(Call c) => ExportCopy(c, "dwg");
        private static JsonNode? ExportDxf(Call c) => ExportCopy(c, "dxf");

        private static JsonNode? ZoomExtents(Call c)
        {
            c.Doc.SendStringToExecute("._ZOOM _E ", true, false, false);
            return new JsonObject { ["requested"] = "zoom extents" };
        }

        private static JsonNode? Undo(Call c)
        {
            c.Doc.SendStringToExecute("._U ", true, false, false);
            return new JsonObject { ["requested"] = "undo (one step)" };
        }
    }
}
