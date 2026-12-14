# Overview

## Purpose

topo-mold makes small topographic jewelry. A customer or maker picks a place, such as a home town, a favourite bay or a mountain range. The tool produces:

- a **positive**: the piece itself, to print directly or to use as a master for a silicone mold, and
- a **mold**: a tray to pour resin or another casting material into.

The target pieces are 25–50 mm across and no more than 10 mm thick. The default **stylized** look is designed for clear resin water: smooth, abstract land, with the sea drawn as flat terraces that step down from the shoreline. The look is inspired by resin "beach and wave" pendants. A **realistic** style keeps true terrain instead.

## How it works

The engine is `topomold.py`. Each step is a separate function, so a web service can call them one at a time.

| Step | Function | What happens |
| --- | --- | --- |
| 1. Where | `resolve_area()` | A place name is looked up on Nominatim (`geocode()`), and a box is built `miles` wide and `miles / aspect` tall around it (`bbox_from_center()`). Typing `lat, lon` skips the lookup. A bounding box or GeoTIFF is used as given. |
| 2. Elevation | `get_elevation()` | The NOAA NCEI merged land and sea-floor mosaic is downloaded for the box as a 1500-pixel GeoTIFF and cached per box. Values are metres, negative below sea level. Gaps are filled from neighbours. |
| 3. Heights | `build_heights()` | The elevation is resampled onto a grid at the mesh spacing (0.1 mm by default). It becomes a thickness map in mm, never deeper than the max cast depth. See "Stylized" and "Realistic" below. |
| 4. Meshes | `write_models()` | The thickness map is sampled onto a mesh whose edge lies exactly on the outline (rectangle, circle or ellipse). Watertight solids are written for the piece and the mold. |
| 5. Preview | `preview_rgb()`, `png_bytes()` | A shaded top-down picture of the finished piece, at most 360 px on its long side. |

`run()` does all five steps and writes the files. `main()` is the command line, and `topomold_gui.py` is a tkinter window over the same functions.

### Stylized heights (default)

From the back of the piece up:

1. **Base:** solid material under the deepest step (1.5 mm).
2. **Water:** the sea becomes `water_steps` flat terraces, each `step_mm` high (3 × 1.5 mm). The shallowest sits one step below the waterline. Each step covers the same area inside the outline. Steps follow either the smoothed real sea floor (`steps_follow="depth"`) or bands parallel to the coast (`"shore"`). Real water depth is deliberately not kept.
3. **Land:** smoothed with a Gaussian blur measured in mm on the piece (`smooth_mm`), so the abstraction looks the same at any size. The coastline is smoothed separately (`coast_smooth_mm`). Land fills whatever depth is left above the waterline, so the highest point reaches the max depth.
4. **Cleanup:** islands, ponds and terrace patches narrower than `min_feature_mm` (1.5 mm) are merged into whatever surrounds them, so nothing is too small to cast.

With the defaults: 1.5 mm base + 3 × 1.5 mm steps puts the waterline at 6 mm, leaving 4 mm for land.

### Realistic heights

Land is scaled by `land_exag` and sea floor by `sea_exag`. The whole relief is then stretched or squashed to fill the max depth (`fit_depth=True`). Alternatively it is used as true exaggeration and only squashed if too deep (`fit_depth=False`).

### Shapes

- **rectangle:** the whole area.
- **round:** a circle whose diameter is `size_mm`. A non-square area is cropped to its middle square.
- **oval:** an ellipse filling the area. Around a place, `aspect` (width ÷ height) sets its proportions.

Round and oval meshes bend a square grid into the ellipse (an "elliptical grid mapping"). This keeps the edge smooth rather than stair-stepped, and the mesh watertight. Smoothing uses terrain just beyond the edge. Step areas, land fitting and cleanup only count cells inside the outline.

## Outputs

All files go to the output folder and are named from the place, for example `anchorage_positive.stl`.

| File | What it is | Size at 0.1 mm spacing |
| --- | --- | --- |
| `<name>_positive.stl` | The piece. Flat back at z = 0, terrain on top. Size `size_mm` along the longest side and up to `max_depth_mm` tall | 25 mm: 6.6 MB · 40 mm: 16.6 MB · 50 mm: 25.7 MB · 50 mm round: 39.9 MB |
| `<name>_mold.stl` | A tray with the piece as a cavity, mirrored left to right so the flipped cast reads correctly. The rim is `wall_mm` wide around the same outline, and the floor under the deepest cavity is `floor_mm`. Height is `floor_mm` + cast depth | About the same as the positive |
| `<name>_preview.png` | Shaded top-down picture of the finished piece, at most 360 px | About 100 KB |

STL details: binary format, millimetres, +x east, +y north, +z up, origin at the piece's south-west corner. The mold extends `wall_mm` beyond that on every side. Both meshes are closed and consistently oriented, with outward normals. The binary STLs compress to about 45% with zlib.

`run()` also returns an `info` dict, described in [integration.md](integration.md). It holds the scale (metres per mm), elevation range, effective exaggeration and cast depth, and boolean grids for the water area and the inside of the outline.
