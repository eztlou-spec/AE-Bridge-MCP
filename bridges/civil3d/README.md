# Civil 3D (experimental, through the AutoCAD bridge)

Civil 3D 2025/2026 loads the [AutoCAD bridge](../autocad/README.md). Generic drawing tools work on Civil 3D
drawings. Civil 3D objects (alignments, surfaces, corridors…) appear only by their DXF type; there are no
Civil 3D-specific commands yet. Those need the Civil 3D API (`AeccDbMgd`), which Autodesk does not publish on NuGet.
Not yet run in Civil 3D.
