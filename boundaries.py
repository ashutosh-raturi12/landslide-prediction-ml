"""Town boundaries only. Never substitute a district, bounding box or buffer."""
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path
from threading import Lock

import requests

DATA = Path(__file__).resolve().parent / "data"
SBM = "https://github.com/ramSeraph/indian_admin_boundaries/releases/download/urban/SBM_ULBs.geojsonl.7z"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
_lock = Lock()
_last_query = 0.0


class BoundaryError(ValueError):
    status = 422


class BoundaryUnavailable(BoundaryError):
    status = 503


def key(name):
    name = name.casefold().split(",")[0].strip()
    name = re.sub(r"\b(nagar palika parishad|nagar palika|municipal corporation|municipal council|municipality|nagar nigam|nagar panchayat|npp|np|town|city|mb)\b", "", name)
    return re.sub(r"[\s()._-]", "", name)


def field_name(label):
    return re.sub(r"[\s_-]", "", label.casefold())


def rings(geometry):
    coords = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        return [coords]
    if geometry["type"] == "MultiPolygon":
        return coords
    raise BoundaryError("A town polygon is required.")


def bounds(geometry):
    points = [p for poly in rings(geometry) for p in poly[0]]
    x, y = zip(*[(float(p[0]), float(p[1])) for p in points])
    if not all(map(math.isfinite, (*x, *y))):
        raise BoundaryError("Invalid town coordinates.")
    return min(x), min(y), max(x), max(y)


def valid(geometry):
    try:
        w, s, e, n = bounds(geometry)
        # Uttarakhand search envelope and a workload bound, not a state polygon.
        return (77.45 <= w < e <= 81.2 and 28.65 <= s < n <= 31.55
                and e-w < .55 and n-s < .55 and (e-w)*(n-s) < .09
                and all(len(r) >= 4 and r[0] == r[-1] for poly in rings(geometry) for r in poly))
    except (ValueError, KeyError, IndexError, TypeError):
        return False


def choose(features, query, source):
    found = []
    for item in features:
        props = item.get("properties") or {}
        if props.get("stcode") and str(props["stcode"]).lstrip("0") != "5":
            continue
        states = [str(v).strip().casefold() for k,v in props.items() if field_name(k) in {"state","statename","stnm"} and v and not str(v).isdigit()]
        if states and not any(s in {"uttarakhand","uttaranchal","uk","ut","उत्तराखंड","उत्तराखण्ड"} for s in states):
            continue
        # SBM exports have used more than one spelling for the ULB field.
        names = [str(v) for k,v in props.items() if field_name(k) in {
            "name", "ulb", "ulbname", "ulbnameen", "city", "cityname", "town", "townname", "nameen", "ulbnameenglish", "ulbenglishname", "ulbnm", "ulbnameeng"
        }]
        aliases = props.get("aliases") or []
        if isinstance(aliases,list):
            names.extend(v for v in aliases if isinstance(v,str))
        names = [n for n in names if n.strip()]
        if not any(key(n) == query for n in names):
            continue
        geom = item.get("geometry")
        if valid(geom):
            found.append((next(n for n in names if key(n)==query),geom,props.get("source") or source))
    if len(found) > 1:
        raise BoundaryError("More than one municipality matches. Use a unique town name.")
    return found[0] if found else None


def from_osm(name):
    global _last_query
    with _lock:
        time.sleep(max(0, 1.05 - (time.monotonic() - _last_query)))
        _last_query = time.monotonic()
        response = requests.get(NOMINATIM, params={
            "q": name + ", Uttarakhand", "countrycodes": "in", "format": "jsonv2",
            "limit": 10, "addressdetails": 1, "namedetails": 1, "polygon_geojson": 1,
            "accept-language": "en", "polygon_threshold": .00002
        }, headers={"User-Agent": os.getenv("NOMINATIM_USER_AGENT", "LandslideGuard-Uttarakhand/2.0")},
           timeout=(4, 10))
        response.raise_for_status()
    candidates = []
    for row in response.json():
        if row.get("addresstype") not in {"city","town","municipality","borough"}:
            continue
        address = row.get("address", {})
        if address.get("state", "").casefold() != "uttarakhand":
            continue
        names = row.get("namedetails") or {}
        candidates.append({"geometry": row.get("geojson"), "properties": {
            "name": names.get("name:en") or row.get("name") or row["display_name"].split(",")[0],
            "aliases": [row.get("name"), names.get("name"), names.get("alt_name")]
        }})
    return choose(candidates, key(name), "OpenStreetMap contributors · Nominatim")


@lru_cache(maxsize=1)
def sbm_towns():
    """Download the municipal archive once per process and keep the regional subset."""
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        archive = Path(tmp) / "towns.7z"
        with requests.get(SBM, stream=True, timeout=(5, 25)) as response:
            response.raise_for_status()
            with archive.open("wb") as out:
                for chunk in response.iter_content(65536):
                    out.write(chunk)
                    if out.tell() > 20000000:
                        raise ValueError("Unexpected municipal archive size")
        target = Path(tmp) / "SBM_ULBs.geojsonl"
        try:
            import py7zr
        except ImportError:
            # Windows includes bsdtar. Read one member to a fixed path only.
            if os.name != "nt" or not shutil.which("tar.exe"):
                raise
            with target.open("wb") as out:
                subprocess.run(["tar.exe", "-xOf", str(archive), target.name],
                               stdout=out, check=True, timeout=25)
        else:
            with py7zr.SevenZipFile(archive) as z:
                z.extract(path=tmp, targets=[target.name])
        with target.open(encoding="utf-8-sig") as f:
            towns = []
            for line in f:
                if line.strip():
                    feature = json.loads(line)
                    if valid(feature.get("geometry")):
                        towns.append(feature)
    return towns


# Municipal polygons are reference geography, separate from weather or model inputs.
# Pin the published, reviewed release so all layers use the same geometry.
@lru_cache(maxsize=1)
def published_boundaries():
    url = ("https://raw.githubusercontent.com/ashutosh-raturi12/landslide-prediction-ml/"
           "1a07fb56ca1c349edbebf79dc55cff6841a5df06/data/towns.geojson")
    response = requests.get(url, timeout=(3, 7))
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != "5a4b5de5ba8cf60638d9976dd6569da12c752bcd8f4d9a2ecbae156c8ab594ce":
        raise ValueError("Unexpected boundary reference file")
    return json.loads(response.content)["features"]


@lru_cache(maxsize=128)
def town(name, archive=False):
    name = re.sub(r",\s*uttarakhand(,\s*india)?$", "", name, flags=re.I)
    query = key(name)
    if not query or len(name) > 80 or "," in name:
        raise BoundaryError("Enter a town name in Uttarakhand.")
    if archive:
        local = DATA / "towns.geojson"
        if local.exists():
            result = choose(json.loads(local.read_text(encoding="utf-8-sig"))["features"], query, "Saved boundary")
            if result:
                return result
        raise BoundaryError("No saved boundary for this town. Try another town or a pin.")
    # Avoid automated place-name searches when the online reference contains the town.
    try:
        result = choose(published_boundaries(), query, "Published municipal boundaries")
        if result:
            return result
    except BoundaryError:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        pass
    failed = []
    for provider in [from_osm, lambda _: choose(sbm_towns(), query, "Swachh Bharat Mission · DataMeet / indian_admin_boundaries")]:
        try:
            result = provider(name)
            if result:
                return result
        except BoundaryError:
            raise
        except (OSError, ImportError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            failed.append(exc)
    if failed:
        if all(isinstance(error, (requests.ConnectionError, requests.Timeout)) for error in failed):
            raise BoundaryUnavailable("Town boundary unavailable. Could not connect to the boundary services. Check your connection and retry.")
        raise BoundaryUnavailable("Town boundary unavailable. A data source or the municipal archive could not be read. Retry or select a point on the map.")
    raise BoundaryError("No matching municipal boundary. Check the town spelling. A district or centre point cannot be used.")
