#!/usr/bin/env python3
"""topomold.py - turn land elevation + sea-floor depth into a printable topo model or casting mold.

Data: by default it downloads NOAA NCEI's merged bathymetry/topography mosaic
(DEM_global_mosaic ImageServer) for a lat/lon box, as a GeoTIFF. It picks the best
NOAA grid available at each spot (coastal DEMs / CUDEM near the US coast, ETOPO/GEBCO-class
grids offshore). No account or API key needed. Values are metres, negative = below sea level.
You can also pass your own GeoTIFF (GEBCO, CUDEM, USGS 3DEP, ...) with --dem.

Outputs (binary STL, millimetres):
  positive  : the terrain itself on a flat base (a display piece, or a master for a silicone mold)
  mold      : a negative tray you pour into; built mirror-imaged so the cast reads correctly
              when you flip it over.

Example (Anchorage):
  python topomold.py --bbox -150.40 60.85 -149.10 61.45 --name anchorage \
      --size-mm 150 --land-exag 2 --sea-exag 25 --mode both

Needs: numpy, rasterio  (pip install numpy rasterio)
"""
import argparse, math, os, struct, sys, urllib.parse, urllib.request
import numpy as np

NCEI = ("https://gis.ngdc.noaa.gov/arcgis/rest/services/DEM_mosaics/"
        "DEM_global_mosaic/ImageServer/exportImage")


def box_size_m(w, s, e, n):
    lat0 = math.radians((s + n) / 2)
    return (e - w) * 111320 * math.cos(lat0), (n - s) * 110540


def fetch_ncei(w, s, e, n, px_long, path):
    wm, hm = box_size_m(w, s, e, n)
    if wm >= hm:
        pw, ph = px_long, max(2, round(px_long * hm / wm))
    else:
        ph, pw = px_long, max(2, round(px_long * wm / hm))
    q = dict(bbox=f"{w},{s},{e},{n}", bboxSR=4326, imageSR=4326, size=f"{pw},{ph}",
             format="tiff", pixelType="F32", noData="", interpolation="RSP_BilinearInterpolation",
             f="image")
    url = NCEI + "?" + urllib.parse.urlencode(q)
    print("Downloading", pw, "x", ph, "px from NOAA NCEI ...")
    with urllib.request.urlopen(url, timeout=180) as r, open(path, "wb") as f:
        f.write(r.read())
    return path


def load_dem(path):
    import rasterio
    with rasterio.open(path) as src:
        z = src.read(1).astype(np.float64)
        nod = src.nodata
        b = src.bounds
    if nod is not None:
        z[z == nod] = np.nan
    z[np.abs(z) > 12000] = np.nan
    if np.isnan(z).any():                       # fill small gaps with neighbour mean
        for _ in range(50):
            m = np.isnan(z)
            if not m.any():
                break
            p = np.pad(z, 1, mode="edge")
            nb = np.stack([p[:-2, 1:-1], p[2:, 1:-1], p[1:-1, :-2], p[1:-1, 2:]])
            z[m] = np.nanmean(nb, axis=0)[m]
        z[np.isnan(z)] = 0
    return z, (b.left, b.bottom, b.right, b.top)


def resample(z, nx, ny):
    """simple bilinear resample to ny x nx"""
    y = np.linspace(0, z.shape[0] - 1, ny)
    x = np.linspace(0, z.shape[1] - 1, nx)
    y0 = np.floor(y).astype(int); x0 = np.floor(x).astype(int)
    y1 = np.minimum(y0 + 1, z.shape[0] - 1); x1 = np.minimum(x0 + 1, z.shape[1] - 1)
    fy = (y - y0)[:, None]; fx = (x - x0)[None, :]
    a = z[np.ix_(y0, x0)]; b = z[np.ix_(y0, x1)]; c = z[np.ix_(y1, x0)]; d = z[np.ix_(y1, x1)]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def heightfield_solid(H, dx, dy, zbot):
    """Watertight solid: top surface H (ny x nx, row 0 = north), vertical sides, flat bottom at zbot."""
    ny, nx = H.shape
    xs = np.arange(nx) * dx
    ys = (ny - 1 - np.arange(ny)) * dy           # north at top (+y)
    X, Y = np.meshgrid(xs, ys)
    V = np.stack([X, Y, H], -1)
    tris = []
    a = V[:-1, :-1]; b = V[:-1, 1:]; c = V[1:, :-1]; d = V[1:, 1:]
    tris.append(np.stack([a, c, b], -2).reshape(-1, 3, 3))   # top, normals up
    tris.append(np.stack([b, c, d], -2).reshape(-1, 3, 3))
    # boundary loop counter-clockwise seen from above
    loop = np.concatenate([V[-1, :], V[::-1, -1][1:], V[0, ::-1][1:], V[:, 0][1:-1]])
    top = loop
    bot = top.copy(); bot[:, 2] = zbot
    t0, t1 = top, np.roll(top, -1, 0)
    b0, b1 = bot, np.roll(bot, -1, 0)
    tris.append(np.stack([b0, b1, t1], 1)); tris.append(np.stack([b0, t1, t0], 1))  # walls
    ctr = np.array([xs[-1] / 2, ys[0] / 2, zbot])
    C = np.broadcast_to(ctr, b0.shape)
    tris.append(np.stack([C, b1, b0], 1))                     # bottom fan, normals down
    return np.concatenate(tris)


def write_stl(path, T):
    T = T.astype(np.float32)
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    L = np.linalg.norm(n, axis=1, keepdims=True); L[L == 0] = 1
    n = (n / L).astype(np.float32)
    rec = np.zeros(len(T), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"] = n; rec["v"] = T
    with open(path, "wb") as f:
        f.write(b"topomold".ljust(80, b" ")); f.write(struct.pack("<I", len(T))); rec.tofile(f)


def volume_cm3(T):
    return abs(np.einsum("ij,ij->i", T[:, 0], np.cross(T[:, 1], T[:, 2])).sum()) / 6 / 1000


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bbox", nargs=4, type=float, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    ap.add_argument("--dem", help="use this GeoTIFF instead of downloading")
    ap.add_argument("--name", default="topo")
    ap.add_argument("--size-mm", type=float, default=150, help="longest side of the terrain area")
    ap.add_argument("--res-mm", type=float, default=0.3, help="mesh spacing (0.2-0.4 is plenty for FDM)")
    ap.add_argument("--land-exag", type=float, default=2.0, help="vertical exaggeration above sea level")
    ap.add_argument("--sea-exag", type=float, default=10.0, help="vertical exaggeration below sea level")
    ap.add_argument("--base-mm", type=float, default=3.0, help="solid thickness under the deepest point")
    ap.add_argument("--wall-mm", type=float, default=5.0, help="mold rim width")
    ap.add_argument("--floor-mm", type=float, default=3.0, help="mold floor under the deepest cavity")
    ap.add_argument("--mode", choices=["positive", "mold", "both"], default="both")
    a = ap.parse_args()

    if a.dem:
        z, (w, s, e, n) = load_dem(a.dem)
    elif a.bbox:
        w, s, e, n = a.bbox
        tif = f"{a.name}_dem.tif"
        if not os.path.exists(tif):
            fetch_ncei(w, s, e, n, 1500, tif)
        z, _ = load_dem(tif)
    else:
        sys.exit("give --bbox or --dem")

    wm, hm = box_size_m(w, s, e, n)
    mm_per_m = a.size_mm / max(wm, hm)
    W, Hh = wm * mm_per_m, hm * mm_per_m
    nx, ny = max(2, round(W / a.res_mm) + 1), max(2, round(Hh / a.res_mm) + 1)
    z = resample(z, nx, ny)
    dx, dy = W / (nx - 1), Hh / (ny - 1)
    h = np.where(z >= 0, z * mm_per_m * a.land_exag, z * mm_per_m * a.sea_exag)
    print(f"Area {wm/1000:.1f} x {hm/1000:.1f} km -> {W:.0f} x {Hh:.0f} mm, 1 mm = {1/mm_per_m:.0f} m")
    print(f"Elevation {np.nanmin(z):.0f} .. {np.nanmax(z):.0f} m -> relief {h.min():.1f} .. {h.max():.1f} mm")

    T = h - h.min() + a.base_mm                # cast/model thickness at each point
    if a.mode in ("positive", "both"):
        tri = heightfield_solid(T, dx, dy, 0.0)
        p = f"{a.name}_positive.stl"; write_stl(p, tri)
        print(f"{p}: {len(tri):,} triangles, {T.max():.1f} mm tall, solid volume {volume_cm3(tri):.0f} cm3")
    if a.mode in ("mold", "both"):
        Tm = T[:, ::-1]                           # mirror so the flipped cast reads right
        k = max(1, round(a.wall_mm / dx))
        rim = a.floor_mm + T.max()
        M = np.full((ny + 2 * k, nx + 2 * k), rim)
        M[k:-k, k:-k] = rim - Tm
        tri = heightfield_solid(M, dx, dy, 0.0)
        p = f"{a.name}_mold.stl"; write_stl(p, tri)
        cav = Tm.sum() * dx * dy / 1000
        print(f"{p}: {len(tri):,} triangles, {rim:.1f} mm tall, mold volume {volume_cm3(tri):.0f} cm3, "
              f"pour volume about {cav:.0f} cm3")


if __name__ == "__main__":
    main()
