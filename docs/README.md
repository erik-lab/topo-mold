# topo-mold documentation

These notes are for adapting topo-mold into a web-based utility inside another app, specifically the Patti Bead store. They describe the code as it stands on `main` in December 2026.

| Document | What it covers |
| --- | --- |
| [overview.md](overview.md) | What the tool is for, how it works step by step, and what it produces |
| [integration.md](integration.md) | The Python API, the settings contract, dependencies, external services, performance, and what changes for a web service |
| [assumptions-and-lessons.md](assumptions-and-lessons.md) | Assumptions built into the design, why things are the way they are, known gaps, and lessons learned |

## Quick facts

- **Purpose:** turn a real place (land elevation and sea-floor depth) into a 3D-printable jewelry piece and a casting mold, 25–50 mm across and at most 10 mm thick.
- **Code:** two Python files at the repo root. `topomold.py` is the engine and a command line; `topomold_gui.py` is a desktop window (tkinter) that only calls the engine.
- **Input:** a place name plus miles across, a lat/lon bounding box, or a GeoTIFF.
- **Output:** binary STL files in millimetres (`<name>_positive.stl`, `<name>_mold.stl`) and a PNG preview.
- **Dependencies:** Python 3.10+ (developed against 3.11), numpy, rasterio. The window also needs tkinter, which ships with Python on Windows.
- **External services:** NOAA NCEI elevation mosaic (no key) and OpenStreetMap Nominatim geocoding (no key, strict usage policy).
- **Speed:** about 1 s and 120–290 MB of memory per piece once elevation data is cached, plus one roughly 9 MB download per new area.

## Status

- The first version was confirmed end to end on the owner's Windows machine with live NOAA data, and the STLs opened in a slicer.
- Everything added later was tested in a cloud container with synthetic terrain and simulated service responses, because NOAA and Nominatim weren't reachable there. That covers the window, place lookup, jewelry defaults, stylized water terraces and round/oval shapes. Meshes were checked to be watertight, correctly sized and mirrored. At the time of writing, these features had not yet been run against the live services.
