"""Read NASA's static susceptibility classes at the native pixel scale."""
import json
import sqlite3
from zipfile import BadZipFile
from contextlib import closing
import math
from functools import lru_cache

import requests
import numpy as np
from boundaries import DATA, bounds, rings

SERVICE = "https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/Global_Landslide_Susceptibility/ImageServer"
LABELS = {1:"Low", 2:"Low", 3:"Moderate", 4:"High", 5:"High"}
CLASSES = ("High", "Moderate", "Low", "Unavailable")


def clip_ring(ring, rect):
    """Clip a closed lon/lat ring to a pixel using four half-planes."""
    points = [(p[0], p[1]) for p in ring[:-1]]
    for axis, edge, sign in [(0, rect[0], 1), (0, rect[2], -1),
                             (1, rect[1], 1), (1, rect[3], -1)]:
        if not points:
            return []
        out = []
        prev = points[-1]
        for cur in points:
            inside = (cur[axis] - edge) * sign >= 0
            if inside != ((prev[axis] - edge) * sign >= 0):
                t = (edge - prev[axis]) / (cur[axis] - prev[axis])
                other = prev[1-axis] + t * (cur[1-axis] - prev[1-axis])
                out.append((edge, other) if axis == 0 else (other, edge))
            if inside:
                out.append(cur)
            prev = cur
        points = out
    return points + points[:1] if len(points) >= 3 else []


def ring_area(ring):
    # Cylindrical equal-area projection on a sphere. A local origin reduces roundoff.
    if not ring:
        return 0.0
    x0, y0 = ring[0]
    origin = math.sin(math.radians(y0))
    pts = [(math.radians(x-x0), math.sin(math.radians(y))-origin) for x,y in ring]
    return abs(sum(x*v - y*u for (x,y),(u,v) in zip(pts,pts[1:]))) * 6371008.8**2 / 2


def area(poly):
    return ring_area(poly[0]) - sum(ring_area(h) for h in poly[1:])


def clipped(geometry, rect):
    for poly in rings(geometry):
        outer = clip_ring(poly[0], rect)
        if not outer:
            continue
        cut = [outer] + [h for ring in poly[1:] if (h := clip_ring(ring,rect))]
        if area(cut) > 0.0001:
            yield cut


@lru_cache(maxsize=1)
def grid():
    # Native WGS84 extent and pixel size published by the NASA ImageServer.
    # The upper edge is slightly north of 72 degrees. Verify before any remote fetch.
    return -180.0, 72.00006000333326, 1/120, 1/120


@lru_cache(maxsize=1)
def verify_grid():
    response = requests.get(SERVICE, params={"f":"json"}, timeout=(4,8))
    response.raise_for_status()
    meta = response.json()
    extent = meta["extent"]
    sr = extent.get("spatialReference") or meta["spatialReference"]
    actual = (extent["xmin"],extent["ymax"],meta["pixelSizeX"],meta["pixelSizeY"])
    if sr["wkid"] != 4326 or not all(math.isclose(a,b,abs_tol=1e-9) for a,b in zip(actual,grid())):
        raise ValueError("NASA grid metadata changed")
    return True


def remote_samples(points):
    # Match returned coordinates, never rely on request order or fill NoData with 0.
    verify_grid()
    results = {}
    for start in range(0, len(points), 60):
        batch = points[start:start+60]
        lookup = {(round(x,6),round(y,6)): (x,y) for x,y in batch}
        params = {"f":"json", "geometryType":"esriGeometryMultipoint",
                  "geometry":json.dumps({"points":batch,"spatialReference":{"wkid":4326}}),
                  "returnFirstValueOnly":"true","interpolation":"RSP_NearestNeighbor"}
        try:
            resp = requests.post(SERVICE + "/getSamples", data=params, timeout=(4,10))
            resp.raise_for_status()
            entries = resp.json()["samples"]
        except (requests.RequestException, KeyError, ValueError, TypeError):
            break
        for sample in entries or []:
            try:
                loc = sample["location"]
                p = lookup[(round(loc["x"],6),round(loc["y"],6))]
                value = float(sample["value"])
                if value in LABELS:
                    results[p] = int(value)
            except (KeyError, ValueError, TypeError):
                continue
    return results


def cached_classes(points, new=None):
    """Cache only valid static class cells. Pin coordinates and weather are never stored here."""
    file = DATA / "nasa-2017.sqlite"
    if not file.exists() and not new:
        return {}
    try:
        DATA.mkdir(exist_ok=True)
        with closing(sqlite3.connect(file, timeout=2)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS pixels (x REAL, y REAL, class INTEGER, PRIMARY KEY(x,y))")
            if new:
                db.executemany("INSERT OR REPLACE INTO pixels VALUES (?, ?, ?)",
                               ((round(x,8),round(y,8),v) for (x,y),v in new.items() if v in LABELS))
                db.commit()
                return {}
            known = {}
            for x,y in points:
                row = db.execute("SELECT class FROM pixels WHERE x=? AND y=?", (round(x,8),round(y,8))).fetchone()
                if row and row[0] in LABELS:
                    known[x,y] = row[0]
            return known
    except (OSError,sqlite3.Error):
        return {}


@lru_cache(maxsize=1)
def regional_grid(path):
    """Read the native-resolution NASA crop without requiring GDAL or a network."""
    try:
        with np.load(path, allow_pickle=False) as crop:
            raster = crop["classes"]
            origin = crop["grid"]
        if raster.shape != (360, 462) or raster.dtype != np.uint8:
            return None
        if origin.shape != (4,) or not np.allclose(
                origin, [77.4, 31.60006000333326, 1/120, 1/120], rtol=0, atol=1e-10):
            return None
        return raster, origin
    except (OSError, ValueError, KeyError, EOFError, BadZipFile):
        return None


def regional_classes(points):
    crop = regional_grid(DATA / "nasa-uttarakhand.npz")
    if crop is None:
        return {}
    raster, (west, north, dx, dy) = crop
    found = {}
    for x, y in points:
        col, row = (x-west)/dx - .5, (north-y)/dy - .5
        i, j = round(row), round(col)
        if (0 <= i < raster.shape[0] and 0 <= j < raster.shape[1]
                and abs(i-row) < 1e-6 and abs(j-col) < 1e-6):
            value = int(raster[i,j])
            if value in LABELS:
                found[x,y] = value
    return found


def samples(points):
    results = regional_classes(points)
    if len(results) == len(points):
        return results
    results.update(cached_classes([p for p in points if p not in results]))
    missing = [p for p in points if p not in results]
    if missing:
        try:
            data = remote_samples(missing)
        except (requests.RequestException, KeyError, ValueError, TypeError):
            data = {}
        if data:
            cached_classes([],data)
            results.update(data)
    return results


def point_class(lat, lon, reader=None):
    # Read the one NASA pixel containing the pin. Do not change the pin for other services.
    left, top, dx, dy = grid()
    col = math.floor((lon-left)/dx)
    row = math.floor((top-lat)/dy)
    centre = (left+(col+.5)*dx, top-(row+.5)*dy)
    raw = (reader or samples)([centre]).get(centre)
    return {"class": raw, "level": LABELS.get(raw, "Unavailable")}


def coverage(geometry, reader=None):
    left, top, dx, dy = grid()
    west, south, east, north = bounds(geometry)
    columns = range(math.floor((west-left)/dx), math.ceil((east-left)/dx))
    rows = range(math.floor((top-north)/dy), math.ceil((top-south)/dy))
    if len(rows)*len(columns) > 1600:
        raise ValueError("Boundary too large for town analysis")
    pieces = {}
    for row in rows:
        for col in columns:
            x, y = left+col*dx, top-row*dy
            polygons = list(clipped(geometry, (x,y-dy,x+dx,y)))
            if polygons:
                pieces[(x+dx/2,y-dy/2)] = polygons
    data = (reader or samples)(list(pieces))
    return summarize(pieces,data)


def summarize(pieces,data):
    totals = dict.fromkeys(CLASSES, 0.0)
    features = []
    for centre, polygons in pieces.items():
        raw = data.get(centre)
        level = LABELS.get(raw,"Unavailable")
        for poly in polygons:
            size = area(poly)
            if size <= 0:
                continue
            totals[level] += size
            features.append({"type":"Feature", "properties":{"level":level,"class":raw},
                             "geometry":{"type":"Polygon","coordinates":poly}})
    total = sum(totals.values())
    if total <= 0:
        raise ValueError("No usable municipal area")
    return {"area_km2":round(total/1e6,3), "cells":len(pieces),
            "percent":{k:round(v*100/total,2) for k,v in totals.items()},
            "zones":{"type":"FeatureCollection","features":features},
            "high_detected":totals["High"] > 0, "incomplete":totals["Unavailable"] > 0}
