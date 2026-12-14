# Assumptions, lessons learned and known gaps

## Assumptions built into the design

### Geography

- **The waterline is 0 m** in the NOAA mosaic. Only the sea is stepped. Lakes and reservoirs sit above sea level, so they count as land, and rivers aren't shown.
- **"Miles across" is the east-west width.** The north-south height is `miles / aspect`.
- **Flat-earth conversion.** Degrees become metres with fixed factors: 111,320 m per degree of longitude × cos(mid-latitude), and 110,540 m per degree of latitude. The grid stays in lat/lon. This is accurate enough for areas up to about 100 miles at mid-latitudes. Error grows near the poles and for very tall areas.
- **No antimeridian support.** A box must have west < east, so areas crossing 180° longitude fail.
- **The first geocoder match wins.** Ambiguous names ("Portland") take Nominatim's top result. Users may need to add a state or country.
- **The data sets the detail.** Downloads are 1500 px on the long side, more than enough for a 50 mm piece at 0.1 mm (501 samples). But offshore, NOAA often only has roughly 450 m global grids. The sea floor in small areas can therefore be coarse. The stylized look hides this.
- **Values beyond ±12,000 m are treated as missing** and filled from neighbouring cells.

### The piece and the mold

- **Units are millimetres.** +x is east, +y is north, +z is up. The back of the piece is flat, at z = 0.
- **Size is the longest side.** For round pieces it's the diameter.
- **10 mm max cast depth** was the owner's requirement for jewelry. The defaults put 1.5 mm of base under the deepest point.
- **The mold is a one-part open tray.** It has a flat rim and floor, and no pour spout, vents or registration keys. It's mirrored left to right, so a cast that's popped out and flipped over reads correctly. This assumes the terrain face is the front of the piece.
- **Stylized water depth is decorative.** Each step covers the same area, regardless of the real depths.
- **1.5 mm smallest feature** is a reasonable guess at what survives casting in resin. It hasn't been checked against real casts.
- **0.1 mm mesh spacing** assumes a resin printer. Use 0.2 mm for FDM.

## Lessons learned

### Design

1. **Real relief vanishes at jewelry scale.** At 40 mm for 30 miles, 1 mm is about 1.2 km, so a 100 m hill is under 0.1 mm. Scaling the relief to fill the max depth (`fit_depth`, on by default) is what makes small pieces readable.
2. **Raw terrain is too busy for a pendant.** The owner asked for abstraction. Smoothing is measured in mm on the piece, not metres on the ground, so a 25 mm and a 50 mm piece look equally simplified whatever area they cover.
3. **Equal-area steps beat depth thresholds.** Real sea floors are often nearly flat near shore and then drop off. Cutting at fixed depths left some steps almost invisible. Splitting the water into equal-area bands guarantees every step shows. A small "distance from land" term breaks ties where the sea floor is flat.
4. **Smoothing alone leaves specks and pinholes.** A separate cleanup pass merges patches narrower than about 1.5 mm into their surroundings.
5. **Only what's inside the outline should count.** If a peak just outside the circle sets the land scaling, everything inside gets flattened. Fitting, step areas and cleanup all use the inside of the outline. Smoothing still uses terrain beyond the edge, so the border doesn't distort.
6. **Bend the mesh, don't cut it.** Masking a square grid to a circle makes a stair-stepped edge. Bending the grid into the ellipse (an elliptical grid mapping) gives a smooth outline, keeps the mesh watertight, and needs no triangulation library.
7. **Build the mold from parts.** Making the mold as one enlarged height grid worked for rectangles, but gave uneven rims for curved outlines. It's now built from its parts (cavity floor, cavity wall, flat rim band, outer wall, bottom). That gives an even rim on any shape and about 25% fewer triangles.
8. **Show the finished piece, not the map.** The first preview showed raw elevation. Rendering the actual thickness map shows the smoothing, steps and outline before anything is printed.
9. **Grey out settings that do nothing.** The owner asked what the emphasis values did. In the default stylized style with fitting on, the answer was "nothing". The window now disables fields that have no effect, and a web form should too.

### Engineering

10. **Cache by area, not by name.** The first version cached the download as `<name>_dem.tif`. Changing the box but keeping the name silently reused the old area. The cache is now keyed by bounding box.
11. **Check what the server actually sent.** NOAA can return an error as JSON with HTTP 200. The download checks for TIFF magic bytes and writes to a `.part` file before renaming, so a bad or partial response never lands in the cache.
12. **Test offline with synthetic terrain.** The development container couldn't reach NOAA or Nominatim. Dropping a synthetic GeoTIFF into the cache under the expected name and using a `lat, lon` place ran the whole pipeline, window included. Mesh checks (watertight, outward normals, exact size, mold volume = block − piece, exact mirroring) caught orientation mistakes before they reached a printer.
13. **Avoid heavy dependencies.** Blur, region labelling, PNG encoding and STL writing are plain numpy and Python. Only rasterio is heavy, and it could be swapped out (see [integration.md](integration.md)).

### Windows setup (from the owner's first local run)

14. **A stale `pip` launcher** from a removed Python 3.9 (`E:\Python\Python39`) was first on PATH. Running pip as `py -3.11 -m pip …` avoids it. Removing the old PATH entries fixes it for good.
15. **HTTPS interception broke pip** with `CERTIFICATE_VERIFY_FAILED`. Something on the machine re-signs HTTPS traffic, such as antivirus web scanning or a proxy. The bundled pip 22.3.1 couldn't use the Windows certificate store, and `ensurepip` can't upgrade past the bundled version. The fix: download the `truststore` wheel in a browser, install it from the file, then `py -3.11 -m pip install --use-feature=truststore --upgrade pip`. pip 24.2+ uses the Windows store by default. The engine's own downloads (urllib) worked without changes, because Python's `ssl` module already loads the Windows certificate store.
16. **PowerShell doesn't expand wildcards** for programs like `py`. Use `(Get-Item path\file-*.whl).FullName` or tab completion. Files in iCloud Drive may be placeholders until downloaded.

## Known gaps and ideas

- **Live services untested since the first version.** Place lookup, and every feature after the first version, had not run against the live NOAA and Nominatim services when this was written.
- **No automated tests in the repo.** The checks above were run by hand. Turning them into a `tests/` suite would be the first thing to add before refactoring.
- **No jewelry findings.** There's no bail, jump-ring hole or loop for hanging a pendant, and no engraving or text on the back.
- **Mold extras.** No pour spout, vents or registration features, and wall and floor thickness haven't been checked against real mold materials.
- **More aesthetic options were deferred** by the owner to a later step, for example colours or finishes per terrace, or a raised rim on the piece itself.
- **Formats.** STL only. 3MF would be smaller and carry units.
- **Geography.** No lakes or rivers as water, no antimeridian support, and only the first geocoder match is used.
- **No licence file** in the repo yet.
