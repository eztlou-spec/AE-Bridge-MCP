"""Catalogue of applications AE Bridge knows about.

``status`` is the honest integration state, shown by ``ae-bridge apps`` and in docs:

* ``tested``       - bridge exists and was exercised against the real application.
* ``experimental`` - bridge code exists but has not been verified in the real app.
* ``planned``      - detection only; no bridge yet. Tools refuse to run.

Adding an application = add an entry here (+ an adapter module if it gets a bridge).
The core server does not change.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AppSpec:
    key: str
    name: str
    vendor: str
    category: str
    # Regex matched against "Programs and Features" display names.
    detect: str
    status: str = "planned"
    api: str = ""
    notes: str = ""
    # Supported product versions for the bridge (empty = n/a).
    bridge_versions: tuple[str, ...] = field(default_factory=tuple)


APPS: list[AppSpec] = [
    AppSpec("revit", "Revit", "Autodesk", "BIM", r"^(Autodesk )?Revit (20\d\d)$",
            status="tested", api="Revit .NET API (C# add-in, ExternalEvent)",
            bridge_versions=("2025", "2026"),
            notes="Tested live on Revit 2026 (docs/test-report.md). 2025 uses the same code but is unverified; "
                  "2023/2024 need a net48 build (not yet produced)."),
    AppSpec("autocad", "AutoCAD", "Autodesk", "CAD", r"^AutoCAD (20\d\d)( - English)?$",
            api="AutoCAD .NET API / ActiveX", notes="Next in roadmap (Phase 2)."),
    AppSpec("autocad_architecture", "AutoCAD Architecture", "Autodesk", "CAD", r"AutoCAD Architecture (20\d\d)", api="AutoCAD .NET + AEC API"),
    AppSpec("autocad_mep", "AutoCAD MEP", "Autodesk", "CAD", r"AutoCAD MEP (20\d\d)", api="AutoCAD .NET + AEC API"),
    AppSpec("autocad_electrical", "AutoCAD Electrical", "Autodesk", "CAD", r"AutoCAD Electrical (20\d\d)", api="AutoCAD .NET"),
    AppSpec("civil3d", "Civil 3D", "Autodesk", "Infrastructure", r"(Autodesk )?(AutoCAD )?Civil 3D (20\d\d)", api="Civil 3D .NET API"),
    AppSpec("3dsmax", "3ds Max", "Autodesk", "Visualization", r"Autodesk 3ds Max (20\d\d)", api="pymxs (Python)"),
    AppSpec("maya", "Maya", "Autodesk", "Visualization", r"Autodesk Maya (20\d\d)", api="maya.cmds (Python)"),
    AppSpec("inventor", "Inventor", "Autodesk", "Mechanical", r"Autodesk Inventor (Professional )?(20\d\d)", api="Inventor COM API"),
    AppSpec("fusion", "Fusion", "Autodesk", "Mechanical", r"Autodesk Fusion", api="Fusion Python API add-in"),
    AppSpec("navisworks", "Navisworks", "Autodesk", "Coordination", r"Navisworks (Manage|Simulate) (20\d\d)", api="Navisworks .NET API"),
    AppSpec("forma", "Forma", "Autodesk", "Cloud", r"$^", api="Forma Embedded Views / APS (cloud)", notes="Cloud-only; needs APS OAuth."),
    AppSpec("robot", "Robot Structural Analysis", "Autodesk", "Structural", r"Robot Structural Analysis Professional (20\d\d)", api="Robot COM API"),
    AppSpec("advance_steel", "Advance Steel", "Autodesk", "Structural", r"Advance Steel (20\d\d)", api="Advance Steel .NET API"),
    AppSpec("plant3d", "Plant 3D", "Autodesk", "Plant", r"Plant 3D (20\d\d)", api="Plant 3D .NET API"),
    AppSpec("infraworks", "InfraWorks", "Autodesk", "Infrastructure", r"InfraWorks", api="InfraWorks JavaScript API"),
    AppSpec("dynamo", "Dynamo", "Autodesk", "Visual programming", r"Dynamo (Core|Revit|Sandbox)", api="Through Revit bridge / Dynamo graph files"),
    AppSpec("recap", "ReCap", "Autodesk", "Reality capture", r"ReCap( Pro)? (20\d\d)", api="ReCap SDK (limited)"),
    AppSpec("acc", "Autodesk Construction Cloud", "Autodesk", "Cloud", r"$^", api="APS Data Management / ACC REST", notes="Cloud-only; needs APS OAuth."),
    AppSpec("rhino", "Rhino", "McNeel", "CAD", r"Rhinoceros (\d+)", api="RhinoCommon / rhino3dm"),
    AppSpec("grasshopper", "Grasshopper", "McNeel", "Visual programming", r"Rhinoceros (\d+)", api="Grasshopper SDK (ships with Rhino)"),
    AppSpec("sketchup", "SketchUp", "Trimble", "CAD", r"SketchUp (20\d\d)", api="SketchUp Ruby API"),
    AppSpec("blender", "Blender", "Blender Foundation", "Visualization", r"^Blender", api="bpy (Python)"),
    AppSpec("archicad", "Archicad", "Graphisoft", "BIM", r"Archicad (\d+)", api="Archicad JSON / Python API"),
    AppSpec("freecad", "FreeCAD", "FreeCAD", "CAD", r"FreeCAD", api="FreeCAD Python"),
    AppSpec("tekla", "Tekla Structures", "Trimble", "Structural", r"Tekla Structures (20\d\d)", api="Tekla Open API (.NET)"),
    AppSpec("solidworks", "SolidWorks", "Dassault", "Mechanical", r"SOLIDWORKS (20\d\d)", api="SolidWorks COM API"),
    AppSpec("lumion", "Lumion", "Act-3D", "Visualization", r"Lumion", api="No public automation API", notes="LiveSync only; automation not officially supported."),
    AppSpec("twinmotion", "Twinmotion", "Epic Games", "Visualization", r"Twinmotion", api="No public automation API", notes="Direct Link only."),
    AppSpec("photoshop", "Adobe Photoshop", "Adobe", "Graphics", r"Adobe Photoshop", api="UXP / COM scripting"),
]

BY_KEY = {a.key: a for a in APPS}
STATUSES = ("production", "tested", "experimental", "partial", "planned")
