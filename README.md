# topo-mold

`topomold.py` turns land elevation and sea-floor depth into a 3D-printable topographic model or a casting mold.

By default it downloads NOAA NCEI's merged bathymetry/topography mosaic for a latitude/longitude box. No account or API key is needed. You can also pass your own GeoTIFF (GEBCO, CUDEM, USGS 3DEP, ...) with `--dem`.

## Install

```bash
pip install -r requirements.txt
```

## Example (Anchorage)

```bash
python topomold.py --bbox -150.40 60.85 -149.10 61.45 --name anchorage --size-mm 150 --land-exag 2 --sea-exag 25 --mode both
```

This writes `anchorage_dem.tif` (the downloaded data, reused on later runs) and two binary STL files in millimetres:

- `anchorage_positive.stl`: the terrain on a flat base, for display or as a master for a silicone mold.
- `anchorage_mold.stl`: a negative tray to pour into. It is mirror-imaged, so the cast reads correctly once flipped over.

The script also prints the model size, the scale, and the approximate pour volume.

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--bbox W S E N` | | Area to download, in decimal degrees |
| `--dem FILE` | | Use this GeoTIFF instead of downloading |
| `--name` | `topo` | Prefix for output files |
| `--size-mm` | 150 | Longest side of the terrain area |
| `--res-mm` | 0.3 | Mesh spacing (0.2–0.4 is plenty for FDM) |
| `--land-exag` | 2.0 | Vertical exaggeration above sea level |
| `--sea-exag` | 10.0 | Vertical exaggeration below sea level |
| `--base-mm` | 3.0 | Solid thickness under the deepest point |
| `--wall-mm` | 5.0 | Mold rim width |
| `--floor-mm` | 3.0 | Mold floor under the deepest cavity |
| `--mode` | `both` | `positive`, `mold` or `both` |
