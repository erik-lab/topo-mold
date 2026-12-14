# topo-mold

Turns land elevation and sea-floor depth into 3D-printable topographic pieces and casting molds, sized for jewelry.

Give it a place and how many miles across, and it makes a rectangular, round or oval piece 25–50 mm across whose cast is never thicker than 10 mm.

The default **stylized** look is made for clear-resin water. The land is smoothed into soft, abstract relief with a smooth coastline. The water is a set of flat terraces stepping down from the waterline, 3 steps of 1.5 mm by default. Specks, pinholes and slivers too small to cast are merged away. The **realistic** style keeps the true terrain instead, with land and sea floor scaled to fill the depth.

Elevation data comes from NOAA NCEI's merged land and sea-floor mosaic, with no account or API key needed. Place names are looked up on OpenStreetMap. You can also use a bounding box, or your own GeoTIFF (GEBCO, CUDEM, USGS 3DEP, ...).

For how it works, the Python API, and notes on building it into a web app, see [docs/](docs/README.md).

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
2. Set the shape, size and maximum cast depth on the **Piece** tab, and the look on the **Style** tab. Settings that have no effect with your current choices are greyed out.
3. Click **Preview** to see a shaded picture of the finished piece, the scale, and how deep the cast will be.
4. Click **Make STL files**, then **Open folder** to find them.

## Command line

```bash
python topomold.py --place "Anchorage, Alaska" --miles 30
```

```bash
python topomold.py --place "Seattle" --miles 12 --size-mm 25 --max-depth-mm 6
```

```bash
python topomold.py --place "Monterey, California" --miles 25 --shape round --steps-follow shore --water-steps 4 --step-mm 1
```

```bash
python topomold.py --place "Puget Sound" --miles 30 --shape oval --aspect 0.7 --size-mm 50
```

```bash
python topomold.py --bbox -150.40 60.85 -149.10 61.45 --name anchorage --size-mm 50 --style realistic
```

## How the stylized depth is shared out

From the back of the piece up:

1. **Base:** 1.5 mm of solid under the deepest step.
2. **Water steps:** each step is a flat terrace, and the shallowest one sits one step below the waterline. Every step covers the same area. They follow the shape of the real sea floor (**Steps follow: depth**) or run in bands parallel to the coast (**shore**). Water depth is not kept to scale.
3. **Land:** whatever depth is left above the waterline, up to the max cast depth. The highest smoothed point reaches the top.

With the defaults that is 1.5 mm base + 3 × 1.5 mm steps = waterline at 6 mm, leaving 4 mm for land. If base plus steps would leave no room for land, you get an error instead of a piece.

Lakes above sea level count as land: only the sea is stepped.

## Shapes

- **rectangle:** the whole area. Square around a place unless you change **Width ÷ height**.
- **round:** a circle whose diameter is the size. Around a place the area is square. With a box or GeoTIFF, the middle square of it is used.
- **oval:** an ellipse filling the area. Around a place, **Width ÷ height** sets its proportions: 1.5 is wider than tall, 0.7 is taller than wide.

The edge of round and oval pieces is smooth, not stair-stepped. The mold follows the same outline with an even rim. Smoothing uses the terrain just beyond the edge. Water steps, land fitting and speck cleanup only count what is inside the outline.

## What the emphasis values do

| Style | Fit land relief on (default) | Fit off |
| --- | --- | --- |
| Stylized | Neither has an effect: land fills the space above the waterline and water is flat steps | Land emphasis is true vertical exaggeration, capped at the space above the waterline. Sea-floor emphasis has no effect |
| Realistic | Only their ratio matters: land 2 and sea 10 draw the sea floor 5× more exaggerated than the land, then everything is scaled to fill the max depth | Both are true vertical exaggerations, squashed only if the cast would be too deep |

## Output

Files go in `output/`, named after the place:

- `<name>_positive.stl`: the piece itself on a flat base. Use it as a master for a silicone mold, or print it as-is.
- `<name>_mold.stl`: a tray to pour into. It is mirror-imaged, so the cast reads correctly once flipped over.
- `<name>_preview.png`: a shaded picture of the finished piece.

Downloaded elevation data is kept in `dem_cache/`, so trying different settings on the same area doesn't download it again.

## Settings

| Window | Command line | Default | Meaning |
| --- | --- | --- | --- |
| Place, Miles across | `--place`, `--miles` | 20 mi | Place name or `lat, lon`, and the width of the square area |
| Box | `--bbox W S E N` | | Area in decimal degrees |
| GeoTIFF | `--dem FILE` | | Use your own elevation file |
| Shape | `--shape` | rectangle | `rectangle`, `round` or `oval` |
| Width ÷ height | `--aspect` | 1 | Proportions of the area around a place, for oval and rectangle pieces |
| Size | `--size-mm` | 40 | Longest side of the piece, or its diameter if round |
| Max cast depth | `--max-depth-mm` | 10 | The cast is never thicker than this |
| Fit land relief to max depth | `--no-fit` turns it off | on | On: relief is stretched or squashed to fill the max depth. Off: land emphasis (and sea-floor emphasis, in realistic style) is used as true vertical exaggeration, and only compressed if the cast would be too deep |
| Base under lowest point | `--base-mm` | 1.5 | Solid thickness under the lowest point |
| Land emphasis | `--land-exag` | 2 | Vertical emphasis above sea level |
| Sea-floor emphasis | `--sea-exag` | 10 | Realistic style only: vertical emphasis below sea level. With fitting on, only the ratio to land emphasis matters |
| Style | `--style` | stylized | `stylized` or `realistic` |
| Land smoothing | `--smooth-mm` | 1.2 | How much land detail is smoothed away, measured on the piece. Larger is more abstract |
| Coast smoothing | `--coast-smooth-mm` | 0.6 | How much the coastline is smoothed, measured on the piece |
| Water steps | `--water-steps` | 3 | Terraces below the waterline, 2 or more |
| Step height | `--step-mm` | 1.5 | Height of each terrace |
| Steps follow | `--steps-follow` | depth | `depth`: terraces follow the sea floor. `shore`: bands parallel to the coast |
| Smallest feature | `--min-feature-mm` | 1.5 | Islands, ponds and terrace patches narrower than this are merged into what surrounds them. 0 keeps everything |
| Make | `--mode` | both | `positive`, `mold` or `both` |
| Mold wall | `--wall-mm` | 3 | Width of the mold rim |
| Mold floor | `--floor-mm` | 2 | Mold thickness under the deepest cavity |
| Mesh spacing | `--res-mm` | 0.1 | Smaller is finer. 0.1 suits resin printers; 0.2 is plenty for FDM |
| File name | `--name` | from the place | Prefix for the output files |
| Folder | `--out` | `output` | Where the files go |
