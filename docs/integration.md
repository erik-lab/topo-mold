# Integration guide

What another app needs to know to call topo-mold, or to rebuild it as a web utility. The engine is the single file `topomold.py`. It has no global state apart from a small geocoding cache, and every step is a plain function.

## Calling the engine from Python

### One call

```python
import topomold as tm

settings = tm.Settings(size_mm=30, shape="round", steps_follow="shore")
paths, info = tm.run(place="Monterey, California", miles=25, settings=settings,
                     outdir="/tmp/job123", cache_dir="/var/cache/topomold", log=print)
# paths: [.../monterey_positive.stl, .../monterey_mold.stl, .../monterey_preview.png]
```

`run(place=None, miles=None, bbox=None, dem=None, name=None, settings=None, outdir="output", cache_dir="dem_cache", log=print)`

- Give exactly one of `place` + `miles`, `bbox` (`[west, south, east, north]` in decimal degrees), or `dem` (a GeoTIFF path).
- `name` is the file prefix. It is cleaned with `slug()`, and by default comes from the place.
- `log` receives progress lines as plain strings. The window sends them to a queue; a web app could stream them to the browser.
- It returns the list of files written and the `info` dict (below).

### Step by step (for a fast preview without STLs)

This is what the window's **Preview** button does. It takes about 0.5 s once the area is cached.

```python
b, dem, default_name = tm.resolve_area(place="Monterey, California", miles=25,
                                       aspect=tm.area_aspect(settings), log=log)
z, b = tm.get_elevation(b, dem, cache_dir, log)              # metres, row 0 = north
T, dx, dy, info = tm.build_heights(z, b, settings, log)       # thickness map in mm
png = tm.png_bytes(tm.preview_rgb(T, dx, dy, info))           # PNG bytes, ready to send
paths = tm.write_models(T, dx, dy, settings, outdir, name, log)   # only when the user commits
```

Call `settings.check()` first. `run()` does this itself, but the step-by-step path doesn't.

### The `info` dict

| Key | Type | Meaning |
| --- | --- | --- |
| `m_per_mm` | float | Real-world metres per mm of piece (the map scale) |
| `zmin`, `zmax` | float | Lowest and highest elevation inside the outline, in metres |
| `land_x` | float | Effective vertical exaggeration of land |
| `sea_x` | float | Effective exaggeration of sea floor (realistic style only) |
| `depth_mm` | float | Cast depth: the tallest point of the piece |
| `water` | bool array | Water cells on the height grid |
| `inside` | bool array | Cells inside the outline |

The two arrays aren't JSON-serializable. Drop them before returning `info` from an API.

### Errors

| Exception | When | Suitable for users? |
| --- | --- | --- |
| `ValueError` | `Settings.check()` or input problems, for example "no room left for land: base 1.5 mm + 4 steps x 2.5 mm already reaches the 10 mm max depth" | Yes, the messages are written for people |
| `LookupError` | Place not found ("Try adding a state or country.") | Yes |
| `RuntimeError` | NOAA returned something other than elevation data, often an error JSON with HTTP 200. The message includes its first 300 characters | Show a generic message and log the detail |
| `OSError` / `urllib.error.URLError` | Network failures and timeouts | Show a generic message |

## The settings contract

`Settings` is a dataclass of plain values, so it maps directly to a JSON body or form. Defaults are tuned for 25–50 mm jewelry.

| Field | Default | Allowed | Meaning |
| --- | --- | --- | --- |
| `size_mm` | 40 | 1–500 | Longest side of the piece, or diameter if round |
| `shape` | `"rectangle"` | `rectangle`, `round`, `oval` | Outline |
| `aspect` | 1.0 | 0.2–5 | Width ÷ height of the area around a place. Ignored for round |
| `max_depth_mm` | 10 | > base | The cast is never thicker than this |
| `fit_depth` | true | | Stretch or squash relief to fill the max depth. Off means exaggerations are used as true scale and only capped |
| `base_mm` | 1.5 | ≥ 0 | Solid under the lowest point |
| `land_exag` | 2 | > 0 | Land exaggeration. No effect in stylized with `fit_depth` on |
| `sea_exag` | 10 | > 0 | Sea-floor exaggeration. Realistic style only |
| `style` | `"stylized"` | `stylized`, `realistic` | Look |
| `smooth_mm` | 1.2 | ≥ 0 | Stylized: land and sea-floor smoothing, in mm on the piece |
| `coast_smooth_mm` | 0.6 | ≥ 0 | Stylized: coastline smoothing |
| `water_steps` | 3 | integer ≥ 2 | Stylized: terraces below the waterline |
| `step_mm` | 1.5 | 0.2–5 | Stylized: terrace height |
| `steps_follow` | `"depth"` | `depth`, `shore` | Stylized: terraces follow the sea floor, or bands along the coast |
| `min_feature_mm` | 1.5 | ≥ 0 | Stylized: merge away patches narrower than this. 0 keeps all |
| `res_mm` | 0.1 | > 0, ≤ size/4 | Mesh spacing. File size grows with 1/res² |
| `wall_mm` | 3 | > 0 | Mold rim width |
| `floor_mm` | 2 | > 0 | Mold floor under the deepest cavity |
| `mode` | `"both"` | `positive`, `mold`, `both` | Which STLs to write |

Stylized also requires `base_mm + water_steps × step_mm < max_depth_mm`.

**Which fields matter when.** The window greys out fields that have no effect, and a web form should do the same:

- `aspect` only matters for a place, and not for round pieces.
- `land_exag` has no effect in stylized with `fit_depth` on.
- `sea_exag` only matters in realistic.
- `smooth_mm`, `coast_smooth_mm`, `water_steps`, `step_mm`, `steps_follow` and `min_feature_mm` only matter in stylized.

The logic is in `App._refresh()` in `topomold_gui.py`.

## Dependencies

| Package | Why | Notes for a web host |
| --- | --- | --- |
| Python 3.10+ | Language | Developed against 3.11, also checked on 3.12 and 3.13 |
| numpy | All the maths | Small, binary wheels everywhere |
| rasterio | Reading GeoTIFFs in `load_dem()` | Ships GDAL and its libraries inside its wheels: about 120 MB installed on Linux (measured with Python 3.13), which can matter for serverless size limits. For NOAA downloads the box is already known, so a lighter TIFF reader such as `tifffile` could replace it, with a small change to `load_dem()`. User-supplied GeoTIFFs (`dem=`) do need rasterio for their georeferencing |
| tkinter | The desktop window only | Not needed on a server |

Nothing else is used: no SciPy, no mesh library. The Gaussian blur, region labelling, PNG encoder and STL writer are all hand-written in numpy and plain Python.

## External services

Both are free and need no key, but each has rules that matter more for a public web app than for a desktop tool.

### OpenStreetMap Nominatim (place names)

- URL: `https://nominatim.openstreetmap.org/search?q=…&format=jsonv2&limit=1`. The tool sends the User-Agent `topomold/1.1 (topographic jewelry mold generator)`.
- The public server's usage policy allows at most 1 request per second, requires an identifying User-Agent, forbids bulk or automated heavy use and autocomplete-as-you-type, and requires attribution ("© OpenStreetMap contributors"). Read the current policy before launch. For a store, plan to look up only on submit, cache results server-side, and consider a paid geocoder or self-hosted Nominatim if traffic grows.
- Results are cached in memory (`functools.lru_cache`, 64 entries) per process only.

### NOAA NCEI DEM global mosaic (elevation)

- URL: `https://gis.ngdc.noaa.gov/arcgis/rest/services/DEM_mosaics/DEM_global_mosaic/ImageServer/exportImage`. ArcGIS ImageServer `exportImage`, 32-bit float GeoTIFF, bilinear resampling, 1500 px on the long side.
- It picks the best NOAA grid at each spot: high-resolution coastal DEMs and CUDEM near US coasts, global ETOPO/GEBCO-class grids elsewhere.
- No key, but no published service-level guarantee or rate limit. Requests use a 180 s timeout. One download is about 9 MB for a square area.
- It can answer HTTP 200 with a JSON error. `fetch_ncei()` checks the TIFF magic bytes and raises `RuntimeError` instead of caching a bad file.
- Downloads are cached by bounding box (rounded to 5 decimals) in `cache_dir`, written to a `.part` file and then renamed. On a server, put `cache_dir` on persistent storage shared by workers. The cache never expires.
- NOAA's data are US-government products, generally public domain. Crediting "NOAA NCEI" is good practice; check terms for commercial use.
- Whether a browser could call NOAA directly (CORS) was not tested. Plan on server-side calls.

## Performance

Measured in a cloud container with elevation already cached, at 0.1 mm spacing, using the stylized defaults unless noted. Add roughly 3–4 s for a cold start (mostly importing rasterio) and the download time for a new area.

| Piece | Time | Peak memory | Positive STL | Mold STL |
| --- | --- | --- | --- | --- |
| 25 mm rectangle | ~1 s | 118 MB | 6.6 MB | 6.4 MB |
| 40 mm rectangle | 0.8 s | 173 MB | 16.6 MB | 16.2 MB |
| 50 mm rectangle | 1.1 s | 224 MB | 25.7 MB | 25.3 MB |
| 50 mm round | 1.3 s | 290 MB | 39.9 MB | 39.4 MB |
| 50 mm realistic | 0.6 s | 213 MB | 25.7 MB | 25.3 MB |

Round and oval meshes are about 1.56× denser (1.25² — see `outline_grid()`), so their files are bigger. The STLs compress to about 45% with zlib. Doubling `res_mm` to 0.2 cuts file size about 4×, which is fine for FDM printers. 0.1 is meant for resin printers.

## Adapting it as a web utility

Decisions for the integrating app (not made here, because the host app's stack isn't known to this repo):

1. **Where the engine runs.** The simplest path keeps the Python engine as-is behind an HTTP service: a preview endpoint returns the PNG and `info`, and a make endpoint returns the STLs. If the store backend is already Python, it can import `topomold` directly. Rewriting in JavaScript/TypeScript is possible: the blur, region merge, equal-area steps, elliptical mapping and STL writer are all short. But it means re-validating meshes and solving browser access to NOAA and Nominatim.
2. **Request flow.** Mirror the window: one cheap **Preview** while the user adjusts settings, and **Make** only on commit. Previews don't write STLs.
3. **Delivering files.** 7–40 MB per STL. Zip them, keep them in temporary storage with an expiry, or lower the default `res_mm` for web downloads. For an in-browser 3D view, three.js `STLLoader` can display them; consider a coarser preview mesh (`res_mm` 0.3) to keep it light.
4. **Concurrency.** About 1 s of CPU and up to about 300 MB per job. A small worker pool or job queue avoids memory spikes when many people press Make at once. Two requests for the same new area at the same moment will both download it; the second rename simply replaces the first file, so nothing breaks.
5. **Writing to disk.** `write_models()` and `run()` write to `outdir`, and `write_stl()` needs a real file path (it uses `numpy.tofile`). Building responses in memory needs a small variant that returns `rec.tobytes()`.
6. **Untrusted input.**
   - Place text is URL-encoded before it goes to Nominatim.
   - `name` passes through `slug()`, which keeps only letters, digits, `.` and `_`.
   - Don't let users choose `outdir` or `cache_dir`.
   - Treat user-uploaded GeoTIFFs with care (size limits, timeouts), or don't offer `dem=` publicly.
   - All numeric settings are range-checked by `Settings.check()`.
7. **Attribution.** Show "Map data © OpenStreetMap contributors" where place lookups appear, and credit NOAA NCEI for elevation.
8. **Licence.** The repo has no licence file. Settle that before copying code into another codebase.

## Testing hooks used during development

These scripts weren't committed. They're described here so they can be rebuilt.

- **Synthetic terrain:** fractal noise plus a land ramp, written as a GeoTIFF into `cache_dir` under the name `dem_<w>_<s>_<e>_<n>_1500.tif` that `get_elevation()` expects. Combined with a `lat, lon` place, this runs the whole pipeline offline.
- **Mesh check:** load the binary STL, merge vertices, and confirm every directed edge appears once with its reverse once (watertight and consistently oriented). Also confirm the signed volume is positive (normals outward) and the bounding box matches the requested size.
- **Mold check:** mold volume = outer block volume − piece volume. Sampling the mirrored grid at the mirrored position matches the piece to about 1e-14 mm.
- **Window:** drive `topomold_gui.App` under Xvfb, call `app.make()` or `app.preview()`, and screenshot.
