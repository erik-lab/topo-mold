# topo-mold

Turns land elevation and sea-floor depth into 3D-printable topographic pieces and casting molds, sized for jewelry.

Give it a place and how many miles across, and it makes a square piece 25–50 mm wide whose cast is never thicker than 10 mm. The vertical is scaled to fill that depth, so flat coastal towns still show relief and mountain ranges are compressed to fit.

Elevation data comes from NOAA NCEI's merged land and sea-floor mosaic, with no account or API key needed. Place names are looked up on OpenStreetMap. You can also use a bounding box, or your own GeoTIFF (GEBCO, CUDEM, USGS 3DEP, ...).

## Install

```bash
pip install -r requirements.txt
```

On Windows with more than one Python installed, `py -3.11 -m pip install -r requirements.txt` makes sure the packages go to the right one.

## The window

```bash
python topomold_gui.py
```

1. Under **Where**, type a place (for example `Anchorage, Alaska`, or coordinates such as `61.22, -149.89`) and how many miles across the area should be. You can switch to a bounding box or your own GeoTIFF instead.
2. Set the piece size and maximum cast depth under **Piece**.
3. Click **Preview** to see a shaded map of the area, the scale, and how deep the cast will be.
4. Click **Make STL files**, then **Open folder** to find them.

## Command line

```bash
python topomold.py --place "Anchorage, Alaska" --miles 30
```

```bash
python topomold.py --place "Seattle" --miles 12 --size-mm 25 --max-depth-mm 6
```

```bash
python topomold.py --bbox -150.40 60.85 -149.10 61.45 --name anchorage --size-mm 50
```

## Output

Files go in `output/`, named after the place:

- `<name>_positive.stl`: the piece itself on a flat base. Use it as a master for a silicone mold, or print it as-is.
- `<name>_mold.stl`: a tray to pour into. It is mirror-imaged, so the cast reads correctly once flipped over.
- `<name>_preview.png`: a shaded map of the area.

Downloaded elevation data is kept in `dem_cache/`, so trying different settings on the same area doesn't download it again.

## Settings

| Window | Command line | Default | Meaning |
| --- | --- | --- | --- |
| Place, Miles across | `--place`, `--miles` | 20 mi | Place name or `lat, lon`, and the width of the square area |
| Box | `--bbox W S E N` | | Area in decimal degrees |
| GeoTIFF | `--dem FILE` | | Use your own elevation file |
| Size | `--size-mm` | 40 | Longest side of the piece |
| Max cast depth | `--max-depth-mm` | 10 | The cast is never thicker than this |
| Fit relief to max depth | `--no-fit` turns it off | on | On: relief is stretched or squashed to fill the max depth. Off: land and sea emphasis are used as true vertical exaggeration, and only compressed if the cast would be too deep |
| Base under lowest point | `--base-mm` | 1.5 | Solid thickness under the lowest point |
| Land emphasis | `--land-exag` | 2 | Vertical emphasis above sea level |
| Sea-floor emphasis | `--sea-exag` | 10 | Vertical emphasis below sea level. With fitting on, only the ratio to land emphasis matters |
| Make | `--mode` | both | `positive`, `mold` or `both` |
| Mold wall | `--wall-mm` | 3 | Width of the mold rim |
| Mold floor | `--floor-mm` | 2 | Mold thickness under the deepest cavity |
| Mesh spacing | `--res-mm` | 0.1 | Smaller is finer. 0.1 suits resin printers; 0.2 is plenty for FDM |
| File name | `--name` | from the place | Prefix for the output files |
| Folder | `--out` | `output` | Where the files go |
