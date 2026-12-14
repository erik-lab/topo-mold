#!/usr/bin/env python3
"""topomold.py - turn land elevation + sea-floor depth into a printable topo piece or casting mold.

Sized for jewelry by default: a piece 40 mm across (25-50 mm is the intended range), with the
cast never thicker than 10 mm. --shape makes it a rectangle (default), round or oval; the edge of
round and oval pieces is smooth, and the mold follows the same outline.

Styles:
  stylized (default)  smooth, abstract land over water drawn as flat terraces that step down
                      from the waterline (3 steps of 1.5 mm by default), for clear resin water.
                      The land relief is scaled to fill what depth is left; specks, pinholes and
                      slivers smaller than --min-feature-mm are merged away.
  realistic           true terrain, land and sea floor scaled to fill the max depth.

Where:
  --place "Anchorage, Alaska" --miles 30   a place name (or "lat, lon") and the width of the
                                            square area in miles; the name is looked up on
                                            OpenStreetMap (Nominatim)
  --bbox WEST SOUTH EAST NORTH              a box in decimal degrees
  --dem FILE                                your own GeoTIFF (GEBCO, CUDEM, USGS 3DEP, ...)

Data: for --place and --bbox it downloads NOAA NCEI's merged bathymetry/topography mosaic
(DEM_global_mosaic ImageServer), which uses the best NOAA grid at each spot. No account or
API key needed. Values are metres, negative = below sea level. Downloads are cached in
dem_cache/ so repeat runs on the same area are instant.

Outputs (in output/, binary STL in millimetres, plus a shaded preview PNG):
  positive  : the piece itself on a flat base (a master for a silicone mold, or a display piece)
  mold      : a negative tray to pour into; mirror-imaged so the cast reads correctly when flipped

Examples:
  python topomold.py --place "Anchorage, Alaska" --miles 30
  python topomold.py --place "Seattle" --miles 12 --size-mm 25 --max-depth-mm 6
  python topomold.py --place "Monterey, California" --miles 25 --steps-follow shore --water-steps 4 --step-mm 1
  python topomold.py --bbox -150.40 60.85 -149.10 61.45 --name anchorage --size-mm 50

For a window instead of the command line: python topomold_gui.py

Needs: numpy, rasterio  (pip install -r requirements.txt)
"""
import argparse, functools, json, math, os, re, struct, sys, urllib.parse, urllib.request, zlib
from dataclasses import dataclass
import numpy as np

NCEI = ("https://gis.ngdc.noaa.gov/arcgis/rest/services/DEM_mosaics/"
        "DEM_global_mosaic/ImageServer/exportImage")
NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "topomold/1.1 (topographic jewelry mold generator)"
METRES_PER_MILE = 1609.344
DOWNLOAD_PX = 1500          # long side of the downloaded elevation grid


@dataclass
class Settings:
    size_mm: float = 40.0       # longest side of the piece (25-50 mm for jewelry); the diameter if round
    shape: str = "rectangle"    # rectangle, round or oval
    aspect: float = 1.0         # width / height of the area around a place (oval and rectangle)
    max_depth_mm: float = 10.0  # the cast is never thicker than this
    fit_depth: bool = True      # stretch or squash the relief to fill max_depth_mm exactly
    base_mm: float = 1.5        # solid thickness under the lowest point
    land_exag: float = 2.0      # relative vertical emphasis above sea level ...
    sea_exag: float = 10.0      # ... and below it (only the ratio matters when fit_depth is on)
    res_mm: float = 0.1         # mesh spacing; 0.1 suits resin printers, 0.2 is fine for FDM
    wall_mm: float = 3.0        # mold rim width
    floor_mm: float = 2.0       # mold floor under the deepest cavity
    mode: str = "both"          # positive, mold or both
    # stylized look (the default): smooth abstract land, water as flat terraces
    style: str = "stylized"     # stylized or realistic
    smooth_mm: float = 1.2      # how much land (and sea floor) detail is smoothed away, in mm on the piece
    coast_smooth_mm: float = 0.6  # how much the coastline is smoothed, in mm on the piece
    water_steps: int = 3        # terraces below the waterline (at least 2)
    step_mm: float = 1.5        # height of each terrace
    steps_follow: str = "depth"  # depth: terraces follow the real sea floor; shore: bands parallel to the coast
    min_feature_mm: float = 1.5  # islands, ponds and terrace patches narrower than this are merged away

    def check(self):
        if not 1 <= self.size_mm <= 500:
            raise ValueError("piece size must be between 1 and 500 mm")
        if self.base_mm < 0 or self.max_depth_mm <= self.base_mm:
            raise ValueError("max depth must be larger than the base thickness")
        if self.res_mm <= 0 or self.res_mm > self.size_mm / 4:
            raise ValueError("mesh spacing must be positive and much smaller than the piece")
        if self.land_exag <= 0 or self.sea_exag <= 0:
            raise ValueError("exaggerations must be positive")
        if self.wall_mm <= 0 or self.floor_mm <= 0:
            raise ValueError("mold wall and floor must be positive")
        if self.mode not in ("positive", "mold", "both"):
            raise ValueError("mode must be positive, mold or both")
        if self.shape not in ("rectangle", "round", "oval"):
            raise ValueError("shape must be rectangle, round or oval")
        if not 0.2 <= self.aspect <= 5:
            raise ValueError("width / height must be between 0.2 and 5")
        if self.style not in ("stylized", "realistic"):
            raise ValueError("style must be stylized or realistic")
        if self.style == "stylized":
            if int(self.water_steps) != self.water_steps or self.water_steps < 2:
                raise ValueError("use at least 2 water steps")
            if not 0.2 <= self.step_mm <= 5:
                raise ValueError("step height must be between 0.2 and 5 mm")
            if self.smooth_mm < 0 or self.coast_smooth_mm < 0:
                raise ValueError("smoothing can't be negative")
            if self.min_feature_mm < 0:
                raise ValueError("smallest feature can't be negative")
            if self.steps_follow not in ("depth", "shore"):
                raise ValueError("steps must follow depth or shore")
            if self.base_mm + self.water_steps * self.step_mm >= self.max_depth_mm:
                raise ValueError(f"no room left for land: base {self.base_mm:g} mm + {self.water_steps:g} steps"
                                 f" x {self.step_mm:g} mm already reaches the {self.max_depth_mm:g} mm max depth")


# ---------------------------------------------------------------- where

def box_size_m(w, s, e, n):
    lat0 = math.radians((s + n) / 2)
    return (e - w) * 111320 * math.cos(lat0), (n - s) * 110540


def bbox_from_center(lat, lon, miles, aspect=1.0):
    """Box `miles` wide (east-west) and miles / aspect tall (north-south), centred on lat/lon."""
    half_w = miles * METRES_PER_MILE / 2
    half_h = half_w / aspect
    dlat = half_h / 110540
    dlon = half_w / (111320 * math.cos(math.radians(lat)))
    return (lon - dlon, lat - dlat, lon + dlon, lat + dlat)


_LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)\s*$")


@functools.lru_cache(maxsize=64)
def geocode(place):
    """Return (lat, lon, label) for a place name; label is None when the text is already 'lat, lon'."""
    m = _LATLON.match(place)
    if m:
        lat, lon = float(m[1]), float(m[2])
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon, None
    url = NOMINATIM + "?" + urllib.parse.urlencode(dict(q=place, format="jsonv2", limit=1))
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=30) as r:
        hits = json.load(r)
    if not hits:
        raise LookupError(f"No place found for {place!r}. Try adding a state or country.")
    h = hits[0]
    return float(h["lat"]), float(h["lon"]), h.get("display_name", place)


def slug(text):
    return re.sub(r"[^A-Za-z0-9.]+", "_", text.split(",")[0]).strip("_.").lower() or "topo"


# ---------------------------------------------------------------- elevation data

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
    with urllib.request.urlopen(url, timeout=180) as r:
        data = r.read()
    if data[:4] not in (b"II*\x00", b"MM\x00*"):
        raise RuntimeError("NOAA did not return elevation data: " + data[:300].decode("utf-8", "replace"))
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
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
            with np.errstate(all="ignore"):
                z[m] = np.nanmean(nb, axis=0)[m]
        z[np.isnan(z)] = 0
    return z, (b.left, b.bottom, b.right, b.top)


def get_elevation(bbox=None, dem=None, cache_dir="dem_cache", log=print):
    """Elevation grid (metres, row 0 = north) and its bbox, from a GeoTIFF or a cached NOAA download."""
    if dem:
        return load_dem(dem)
    w, s, e, n = bbox
    if not (w < e and s < n):
        raise ValueError("bounding box must be WEST SOUTH EAST NORTH with west < east and south < north")
    os.makedirs(cache_dir, exist_ok=True)
    tif = os.path.join(cache_dir, f"dem_{w:.5f}_{s:.5f}_{e:.5f}_{n:.5f}_{DOWNLOAD_PX}.tif")
    if os.path.exists(tif):
        log("Using cached elevation data.")
    else:
        log("Downloading elevation data from NOAA ...")
        fetch_ncei(w, s, e, n, DOWNLOAD_PX, tif)
    z, _ = load_dem(tif)
    return z, (w, s, e, n)


def resample(z, nx, ny):
    """simple bilinear resample to ny x nx"""
    y = np.linspace(0, z.shape[0] - 1, ny)
    x = np.linspace(0, z.shape[1] - 1, nx)
    y0 = np.floor(y).astype(int); x0 = np.floor(x).astype(int)
    y1 = np.minimum(y0 + 1, z.shape[0] - 1); x1 = np.minimum(x0 + 1, z.shape[1] - 1)
    fy = (y - y0)[:, None]; fx = (x - x0)[None, :]
    a = z[np.ix_(y0, x0)]; b = z[np.ix_(y0, x1)]; c = z[np.ix_(y1, x0)]; d = z[np.ix_(y1, x1)]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


# ---------------------------------------------------------------- heights

def blur(a, sigma_px):
    """Gaussian blur (separable, mirrored edges); sigma in grid cells."""
    if sigma_px < 0.3:
        return a.astype(np.float64)
    r = max(1, int(3 * sigma_px + 0.5))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_px) ** 2)
    k /= k.sum()
    out = a.astype(np.float64)
    for axis in (0, 1):
        n = out.shape[axis]
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        p = np.pad(out, pad, mode="symmetric")
        acc = np.zeros_like(out)
        for i, w in enumerate(k):
            acc += w * (p[i:i + n] if axis == 0 else p[:, i:i + n])
        out = acc
    return out


def merge_small_regions(lab, min_px, fixed=-1):
    """Relabel connected patches smaller than min_px cells with the label that surrounds them most.

    Cells labelled `fixed` (outside the piece) are left alone and never absorb a patch."""
    ny, nx = lab.shape
    flat = lab.ravel().copy()
    seen = np.zeros(flat.size, bool)
    merged = 0
    for start in range(flat.size):
        if seen[start]:
            continue
        val = flat[start]
        seen[start] = True
        if val == fixed:
            continue
        comp, stack, border = [start], [start], {}
        while stack:
            i = stack.pop()
            r, c = divmod(i, nx)
            for j, ok in ((i - nx, r > 0), (i + nx, r < ny - 1), (i - 1, c > 0), (i + 1, c < nx - 1)):
                if not ok:
                    continue
                if flat[j] == val:
                    if not seen[j]:
                        seen[j] = True
                        stack.append(j)
                        comp.append(j)
                elif flat[j] != fixed:
                    border[flat[j]] = border.get(flat[j], 0) + 1
        if len(comp) < min_px and border:
            flat[comp] = max(border, key=border.get)
            merged += 1
    return flat.reshape(ny, nx), merged


def build_heights(z, bbox, s, log=print):
    """Piece thickness (mm) at each mesh point, never deeper than s.max_depth_mm.

    Returns T, dx, dy, info; info["water"] marks the water area for previews."""
    wm, hm = box_size_m(*bbox)
    if s.shape == "round" and abs(wm - hm) > 1e-6 * max(wm, hm):
        z = crop_center_square(z, wm, hm)               # a round piece uses the middle square of the area
        log("Round piece: using the centred square of the area.")
        wm = hm = min(wm, hm)
    mm_per_m = s.size_mm / max(wm, hm)
    W, H = wm * mm_per_m, hm * mm_per_m
    nx, ny = max(2, round(W / s.res_mm) + 1), max(2, round(H / s.res_mm) + 1)
    zr = resample(z, nx, ny)
    dx, dy = W / (nx - 1), H / (ny - 1)
    inside = inside_mask(s.shape, nx, ny)
    log(f"Area {wm/1000:.1f} x {hm/1000:.1f} km ({wm/METRES_PER_MILE:.1f} x {hm/METRES_PER_MILE:.1f} mi)"
        f" -> {W:.1f} x {H:.1f} mm {s.shape} piece, 1 mm = {1/mm_per_m:.0f} m")
    if s.style == "stylized":
        return _stylized(zr, dx, dy, mm_per_m, inside, s, log)

    h = np.where(zr >= 0, zr * mm_per_m * s.land_exag, zr * mm_per_m * s.sea_exag)
    hmin = float(h[inside].min())
    relief = float(h[inside].max()) - hmin
    room = s.max_depth_mm - s.base_mm
    if relief < 1e-9:
        k, how = 1.0, "flat area"
    elif s.fit_depth:
        k, how = room / relief, f"fitted to {s.max_depth_mm:g} mm"
    elif relief > room:
        k, how = room / relief, f"compressed to the {s.max_depth_mm:g} mm limit"
    else:
        k, how = 1.0, "as set"
    T = np.maximum((h - hmin) * k + s.base_mm, s.base_mm)   # outside the outline may dip lower

    info = dict(m_per_mm=1 / mm_per_m, zmin=float(zr[inside].min()), zmax=float(zr[inside].max()),
                land_x=s.land_exag * k, sea_x=s.sea_exag * k, depth_mm=float(T[inside].max()),
                water=zr < 0, inside=inside)
    log(f"Elevation {info['zmin']:.0f} .. {info['zmax']:.0f} m; vertical {how}: "
        f"land x{info['land_x']:.1f}, sea x{info['sea_x']:.1f}; cast depth {info['depth_mm']:.1f} mm")
    return T, dx, dy, info


def _stylized(zr, dx, dy, mm_per_m, inside, s, log):
    """Smooth abstract land on top of flat water terraces that step down from the waterline."""
    cell = (dx + dy) / 2
    land = blur((zr >= 0).astype(np.float64), s.coast_smooth_mm / cell) >= 0.5
    water = ~land
    zl = blur(np.maximum(zr, 0), s.smooth_mm / cell)
    zl = np.where(land, np.maximum(zl, 0), 0.0)

    n = int(s.water_steps) if (water & inside).any() else 0
    sea = s.base_mm + n * s.step_mm                    # waterline height on the piece
    room = s.max_depth_mm - sea                         # what is left for the land
    top = float(zl[inside].max())
    if top <= 0:
        k, how = 0.0, "no land above sea level"
    elif s.fit_depth:
        k, how = room / top, f"fitted to {s.max_depth_mm:g} mm"
    elif top * mm_per_m * s.land_exag > room:
        k, how = room / top, f"compressed to the {s.max_depth_mm:g} mm limit"
    else:
        k, how = mm_per_m * s.land_exag, "as set"
    lab = np.zeros(zr.shape, np.int16)                  # 0 = land, 1..n = water step

    if n:
        if s.steps_follow == "shore" and land.any():
            # farther from land = deeper; a wide blur of the land mask gives smooth bands along the coast
            f = -blur(land.astype(np.float64), max(dx * (zr.shape[1] - 1), dy * (zr.shape[0] - 1)) / 8 / cell)
        else:
            d = blur(np.maximum(-zr, 0), s.smooth_mm / cell)
            near = blur(land.astype(np.float64), 3 / cell)   # breaks ties on a flat sea floor
            f = d / max(float(d.max()), 1e-9) - 0.05 * near
        cuts = np.quantile(f[water & inside], [i / n for i in range(1, n)])   # equal area per step
        lab[water] = 1 + np.searchsorted(cuts, f[water], side="right")

    merged = 0
    if s.min_feature_mm > 0:                            # no specks, pinholes or slivers too small to cast
        cut = np.where(inside, lab, -1)                 # only what is inside the outline counts
        cut, merged = merge_small_regions(cut, math.pi / 4 * (s.min_feature_mm / cell) ** 2)
        lab = np.where(inside, cut, lab)
    water = lab > 0
    T = np.minimum(np.where(water, sea - lab * s.step_mm, sea + zl * k), s.max_depth_mm)

    info = dict(m_per_mm=1 / mm_per_m, zmin=float(zr[inside].min()), zmax=float(zr[inside].max()),
                land_x=k / mm_per_m if k else 0.0, depth_mm=float(T[inside].max()), water=water,
                inside=inside)
    log(f"Elevation {info['zmin']:.0f} .. {info['zmax']:.0f} m. Stylized: land smoothed {s.smooth_mm:g} mm, "
        f"coast {s.coast_smooth_mm:g} mm, land relief {how} (x{info['land_x']:.1f}); "
        f"{merged} patch{'es' if merged != 1 else ''} under {s.min_feature_mm:g} mm merged away")
    if n:
        log(f"Water: {n} steps of {s.step_mm:g} mm following the {'shore' if s.steps_follow == 'shore' else 'sea floor'},"
            f" waterline {sea:.1f} mm above the back; cast depth {info['depth_mm']:.1f} mm")
    else:
        log(f"No water in this area; cast depth {info['depth_mm']:.1f} mm")
    return T, dx, dy, info


# ---------------------------------------------------------------- outline

def crop_center_square(z, wm, hm):
    """Middle square of an elevation grid covering wm x hm metres."""
    ny, nx = z.shape
    if wm > hm:
        keep = nx * hm / wm
        i0 = int(round((nx - keep) / 2))
        return z[:, i0:i0 + max(2, int(round(keep)))]
    keep = ny * wm / hm
    j0 = int(round((ny - keep) / 2))
    return z[j0:j0 + max(2, int(round(keep))), :]


def inside_mask(shape, nx, ny):
    """Grid cells inside the piece outline (the ellipse fills the grid's bounding box)."""
    if shape == "rectangle":
        return np.ones((ny, nx), bool)
    u = np.linspace(-1, 1, nx)[None, :]
    v = np.linspace(-1, 1, ny)[:, None]
    return u ** 2 + v ** 2 <= 1 + 1e-9


def outline_grid(shape, W, H, res):
    """Mesh points (X, Y) for a W x H piece, row 0 = north, whose outer ring lies exactly on the outline.

    Round and oval pieces bend a square grid into the ellipse (an elliptical grid mapping), so the
    edge is smooth instead of stair-stepped."""
    if shape == "rectangle":
        nx, ny = max(2, round(W / res) + 1), max(2, round(H / res) + 1)
        u, v = np.meshgrid(np.linspace(-1, 1, nx), np.linspace(1, -1, ny))
    else:
        # the bent grid is stretched up to about 1.25x near the middle of each side; compensate
        nx, ny = max(3, round(1.25 * W / res) + 1), max(3, round(1.25 * H / res) + 1)
        uu, vv = np.meshgrid(np.linspace(-1, 1, nx), np.linspace(1, -1, ny))
        u = uu * np.sqrt(1 - vv ** 2 / 2)
        v = vv * np.sqrt(1 - uu ** 2 / 2)
    return (u + 1) * W / 2, (v + 1) * H / 2


def sample_grid(T, dx, dy, X, Y):
    """Bilinear sample of the height grid T (row 0 = north) at piece coordinates X, Y."""
    ny, nx = T.shape
    c = np.clip(X / dx, 0, nx - 1)
    r = np.clip((dy * (ny - 1) - Y) / dy, 0, ny - 1)
    c0 = np.minimum(np.floor(c).astype(int), nx - 2); r0 = np.minimum(np.floor(r).astype(int), ny - 2)
    fc = c - c0; fr = r - r0
    return ((T[r0, c0] * (1 - fc) + T[r0, c0 + 1] * fc) * (1 - fr)
            + (T[r0 + 1, c0] * (1 - fc) + T[r0 + 1, c0 + 1] * fc) * fr)


def offset_outline(shape, loop, W, H, wall):
    """Points `wall` mm outside the outline, one per point of `loop` (an N x 3 ring on the outline)."""
    a, b = W / 2, H / 2
    px, py = loop[:, 0] - a, loop[:, 1] - b
    out = loop.copy()
    if shape == "rectangle":
        eps = 1e-6 * max(a, b)
        out[:, 0] = np.where(np.abs(px) >= a - eps, np.sign(px) * (a + wall), px) + a
        out[:, 1] = np.where(np.abs(py) >= b - eps, np.sign(py) * (b + wall), py) + b
    else:
        ang = np.arctan2(py / b, px / a)
        out[:, 0] = a + (a + wall) * np.cos(ang)
        out[:, 1] = b + (b + wall) * np.sin(ang)
    return out


# ---------------------------------------------------------------- meshes

def _top(V):
    a = V[:-1, :-1]; b = V[:-1, 1:]; c = V[1:, :-1]; d = V[1:, 1:]
    return [np.stack([a, c, b], -2).reshape(-1, 3, 3), np.stack([b, c, d], -2).reshape(-1, 3, 3)]


def _ring(V):
    """Outer ring of a grid of points, counter-clockwise seen from above."""
    return np.concatenate([V[-1, :], V[::-1, -1][1:], V[0, ::-1][1:], V[:, 0][1:-1]])


def _wall(low, high, outward=True):
    l1, h1 = np.roll(low, -1, 0), np.roll(high, -1, 0)
    if outward:
        return [np.stack([low, l1, h1], 1), np.stack([low, h1, high], 1)]
    return [np.stack([low, h1, l1], 1), np.stack([low, high, h1], 1)]


def _fan(loop, center, up):
    C = np.broadcast_to(center, loop.shape)
    l1 = np.roll(loop, -1, 0)
    return [np.stack([C, loop, l1], 1) if up else np.stack([C, l1, loop], 1)]


def piece_solid(X, Y, Z, W, H):
    """Watertight piece: top surface Z on the mesh points, vertical sides, flat back at z = 0."""
    V = np.stack([X, Y, Z], -1)
    top = _ring(V)
    bot = top.copy(); bot[:, 2] = 0
    return np.concatenate(_top(V) + _wall(bot, top) + _fan(bot, np.array([W / 2, H / 2, 0.0]), up=False))


def mold_solid(X, Y, Zc, rim, shape, W, H, wall):
    """Watertight mold: cavity floor Zc, cavity wall up to the rim, a flat rim `wall` wide, outer sides, flat bottom."""
    V = np.stack([X, Y, Zc], -1)
    inner_low = _ring(V)
    inner_top = inner_low.copy(); inner_top[:, 2] = rim
    outer_top = offset_outline(shape, inner_top, W, H, wall)
    outer_bot = outer_top.copy(); outer_bot[:, 2] = 0
    i1, o1 = np.roll(inner_top, -1, 0), np.roll(outer_top, -1, 0)
    rim_band = [np.stack([inner_top, outer_top, o1], 1), np.stack([inner_top, o1, i1], 1)]
    return np.concatenate(_top(V) + _wall(inner_low, inner_top, outward=False) + rim_band
                          + _wall(outer_bot, outer_top) + _fan(outer_bot, np.array([W / 2, H / 2, 0.0]), up=False))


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


def write_models(T, dx, dy, s, outdir, name, log=print):
    os.makedirs(outdir, exist_ok=True)
    ny, nx = T.shape
    W, H = dx * (nx - 1), dy * (ny - 1)
    X, Y = outline_grid(s.shape, W, H, s.res_mm)
    paths = []
    if s.mode in ("positive", "both"):
        Z = sample_grid(T, dx, dy, X, Y)
        tri = piece_solid(X, Y, Z, W, H)
        p = os.path.join(outdir, f"{name}_positive.stl"); write_stl(p, tri); paths.append(p)
        log(f"{os.path.basename(p)}: {len(tri):,} triangles, {W:.1f} x {H:.1f} x {Z.max():.1f} mm, "
            f"volume {volume_cm3(tri):.2f} cm3")
    if s.mode in ("mold", "both"):
        Tm = T[:, ::-1]                           # mirror so the flipped cast reads right
        Zm = sample_grid(Tm, dx, dy, X, Y)
        rim = s.floor_mm + float(Zm.max())
        tri = mold_solid(X, Y, rim - Zm, rim, s.shape, W, H, s.wall_mm)
        p = os.path.join(outdir, f"{name}_mold.stl"); write_stl(p, tri); paths.append(p)
        log(f"{os.path.basename(p)}: {len(tri):,} triangles, {W + 2 * s.wall_mm:.1f} x {H + 2 * s.wall_mm:.1f}"
            f" x {rim:.1f} mm, pour volume about {volume_cm3(piece_solid(X, Y, Zm, W, H)):.2f} cm3")
    return paths


# ---------------------------------------------------------------- preview image

def preview_rgb(T, dx, dy, info, max_px=360):
    """Shaded picture of the finished piece, seen from above: sand-coloured land, water in blues."""
    water, inside = info["water"], info["inside"]
    ny, nx = T.shape
    W, H = dx * (nx - 1), dy * (ny - 1)
    if W >= H:
        pw, ph = max_px, max(2, round(max_px * H / W))
    else:
        ph, pw = max_px, max(2, round(max_px * W / H))
    t = resample(T, pw, ph)
    wet = resample(water.astype(np.float64), pw, ph) >= 0.5
    ins = resample(inside.astype(np.float64), pw, ph) >= 0.5
    gy, gx = np.gradient(t, H / (ph - 1), W / (pw - 1))
    slope = np.arctan(2.0 * np.hypot(gx, gy))           # doubled so gentle relief still reads
    aspect = np.arctan2(-gx, gy)
    az, alt = math.radians(315), math.radians(45)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    shade = 0.45 + 0.55 * np.clip(shade, 0, 1)[..., None]

    def ramp(v, stops):
        v = np.clip(v, 0, 1)
        xs = np.linspace(0, 1, len(stops))
        return np.stack([np.interp(v, xs, [c[i] for c in stops]) for i in range(3)], -1)

    def norm(v, m):
        lo, hi = (float(v[m].min()), float(v[m].max())) if m.any() else (0.0, 1.0)
        return (v - lo) / max(hi - lo, 1e-9)

    land = ramp(norm(t, ~wet & ins), [(232, 214, 172), (205, 180, 130), (170, 145, 105)])
    sea = ramp(1 - norm(t, wet & ins), [(175, 228, 232), (90, 185, 205), (30, 115, 160)])
    rgb = np.where(wet[..., None], sea, land) * shade
    rgb = np.where(ins[..., None], rgb, 245.0)          # outside the outline: plain background
    return np.clip(rgb, 0, 255).astype(np.uint8)


def png_bytes(rgb):
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[i].tobytes() for i in range(h))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- the whole flow

def resolve_area(place=None, miles=None, bbox=None, dem=None, log=print, aspect=1.0):
    """Turn the user's 'where' into (bbox or None, dem or None, default name)."""
    if dem:
        return None, dem, slug(os.path.splitext(os.path.basename(dem))[0])
    if place:
        if not miles or miles <= 0:
            raise ValueError("give the width of the area in miles")
        lat, lon, label = geocode(place)
        if label:
            log(f"{place} -> {label} ({lat:.4f}, {lon:.4f})")
            name = slug(place)
        else:
            name = f"topo_{abs(lat):.2f}{'N' if lat >= 0 else 'S'}_{abs(lon):.2f}{'E' if lon >= 0 else 'W'}"
        b = bbox_from_center(lat, lon, miles, aspect)
        log("Bounding box: " + " ".join(f"{v:.4f}" for v in b))
        return b, None, name
    if bbox:
        return tuple(bbox), None, "topo"
    raise ValueError("give a place, a bounding box or a GeoTIFF")


def area_aspect(s):
    """Width / height of the area to fetch around a place, for these settings."""
    return 1.0 if s.shape == "round" else s.aspect


def run(place=None, miles=None, bbox=None, dem=None, name=None, settings=None,
        outdir="output", cache_dir="dem_cache", log=print):
    s = settings or Settings()
    s.check()
    b, dem, default_name = resolve_area(place, miles, bbox, dem, log, area_aspect(s))
    name = slug(name) if name else default_name
    z, b = get_elevation(b, dem, cache_dir, log)
    T, dx, dy, info = build_heights(z, b, s, log)
    paths = write_models(T, dx, dy, s, outdir, name, log)
    png = os.path.join(outdir, f"{name}_preview.png")
    with open(png, "wb") as f:
        f.write(png_bytes(preview_rgb(T, dx, dy, info)))
    paths.append(png)
    log("Saved in " + os.path.abspath(outdir))
    return paths, info


def main():
    d = Settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_argument_group("where (pick one)")
    where.add_argument("--place", help='place name or "lat, lon", e.g. "Anchorage, Alaska"')
    where.add_argument("--miles", type=float, default=20, help="width of the square area around --place (default 20)")
    where.add_argument("--bbox", nargs=4, type=float, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    where.add_argument("--dem", help="use this GeoTIFF instead of downloading")
    ap.add_argument("--name", help="prefix for output files (default: from the place)")
    ap.add_argument("--out", default="output", help="output folder (default output)")
    ap.add_argument("--cache", default="dem_cache", help="download cache folder (default dem_cache)")
    ap.add_argument("--size-mm", type=float, default=d.size_mm, help=f"longest side of the piece, or its diameter if round (default {d.size_mm:g})")
    ap.add_argument("--shape", choices=["rectangle", "round", "oval"], default=d.shape, help=f"outline of the piece (default {d.shape})")
    ap.add_argument("--aspect", type=float, default=d.aspect,
                    help="width / height of the area around --place, for oval and rectangle pieces (default 1; 1.5 = wider than tall)")
    ap.add_argument("--max-depth-mm", type=float, default=d.max_depth_mm, help=f"cast never thicker than this (default {d.max_depth_mm:g})")
    ap.add_argument("--no-fit", action="store_true", help="use the exaggerations as true scale, only compressing past max depth")
    ap.add_argument("--base-mm", type=float, default=d.base_mm, help=f"thickness under the lowest point (default {d.base_mm:g})")
    ap.add_argument("--land-exag", type=float, default=d.land_exag, help=f"vertical emphasis above sea level (default {d.land_exag:g})")
    ap.add_argument("--sea-exag", type=float, default=d.sea_exag, help=f"vertical emphasis below sea level (default {d.sea_exag:g})")
    ap.add_argument("--res-mm", type=float, default=d.res_mm, help=f"mesh spacing (default {d.res_mm:g})")
    ap.add_argument("--wall-mm", type=float, default=d.wall_mm, help=f"mold rim width (default {d.wall_mm:g})")
    ap.add_argument("--floor-mm", type=float, default=d.floor_mm, help=f"mold floor thickness (default {d.floor_mm:g})")
    ap.add_argument("--mode", choices=["positive", "mold", "both"], default=d.mode)
    st = ap.add_argument_group("style")
    st.add_argument("--style", choices=["stylized", "realistic"], default=d.style,
                    help="stylized: smooth land and stepped water (default); realistic: true terrain")
    st.add_argument("--smooth-mm", type=float, default=d.smooth_mm, help=f"land detail smoothing (default {d.smooth_mm:g})")
    st.add_argument("--coast-smooth-mm", type=float, default=d.coast_smooth_mm, help=f"coastline smoothing (default {d.coast_smooth_mm:g})")
    st.add_argument("--water-steps", type=int, default=d.water_steps, help=f"terraces below the waterline, 2 or more (default {d.water_steps})")
    st.add_argument("--step-mm", type=float, default=d.step_mm, help=f"height of each terrace (default {d.step_mm:g})")
    st.add_argument("--steps-follow", choices=["depth", "shore"], default=d.steps_follow,
                    help="depth: terraces follow the sea floor (default); shore: bands parallel to the coast")
    st.add_argument("--min-feature-mm", type=float, default=d.min_feature_mm,
                    help=f"merge away islands, ponds and terrace patches narrower than this; 0 keeps all (default {d.min_feature_mm:g})")
    a = ap.parse_args()

    s = Settings(size_mm=a.size_mm, shape=a.shape, aspect=a.aspect, max_depth_mm=a.max_depth_mm, fit_depth=not a.no_fit,
                 base_mm=a.base_mm, land_exag=a.land_exag, sea_exag=a.sea_exag, res_mm=a.res_mm,
                 wall_mm=a.wall_mm, floor_mm=a.floor_mm, mode=a.mode, style=a.style,
                 smooth_mm=a.smooth_mm, coast_smooth_mm=a.coast_smooth_mm, water_steps=a.water_steps,
                 step_mm=a.step_mm, steps_follow=a.steps_follow, min_feature_mm=a.min_feature_mm)
    if not (a.place or a.bbox or a.dem):
        ap.error("give --place, --bbox or --dem")
    try:
        run(a.place, a.miles if a.place else None, a.bbox, a.dem, a.name, s, a.out, a.cache)
    except (ValueError, LookupError, RuntimeError, OSError) as ex:
        sys.exit(f"Error: {ex}")


if __name__ == "__main__":
    main()
