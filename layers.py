"""Independent environmental layers, aligned to one terrain grid for town summaries."""
import base64
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import numpy as np
from affine import Affine
from boundaries import bounds, rings
from soil_texture import textures
import math
import requests

try:
    import rasterio
    from rasterio.io import MemoryFile
    from rasterio.errors import RasterioError
    from rasterio.warp import reproject, Resampling
except ImportError:
    RasterioError = OSError
    rasterio = None  # Leave non-raster layers usable on minimal installations.


def from_origin(x,y,sx,sy):
    return Affine(sx,0,x,0,-sy,y)


def scanlines(geometry, ys):
    """Crossings of horizontal lines with the town perimeter, including holes."""
    for poly in rings(geometry):
        hits = [[] for _ in ys]
        for ring in poly:
            for a,b in zip(ring,ring[1:]):
                x1,y1 = a[:2]
                x2,y2 = b[:2]
                if y1 == y2:
                    continue
                idx = np.flatnonzero((ys >= min(y1,y2)) & (ys < max(y1,y2)))
                for row in idx:
                    hits[row].append(x1+(ys[row]-y1)*(x2-x1)/(y2-y1))
        for row, xs in enumerate(hits):
            xs.sort()
            for lo,hi in zip(xs[::2],xs[1::2]):
                yield row,lo,hi


def inside_town(geometry, lon, lat):
    return any(lo <= lon < hi for _,lo,hi in scanlines(geometry,np.array([lat])))


def buffer_mask(mask, dx, dy, radius=500):
    """Expand the selected pixels by a disk in metres, excluding the selection."""
    around = np.zeros_like(mask)
    limit = int(radius/dy)
    cumulative = np.pad(np.cumsum(mask,axis=1,dtype=np.int32),((0,0),(1,0)))
    cols = np.arange(mask.shape[1])
    for off in range(limit+1):
        width = int(math.sqrt(radius**2-(off*dy)**2)/dx)
        line = cumulative[:,(cols+width+1).clip(max=len(cols))] > cumulative[:,(cols-width).clip(min=0)]
        if off == 0:
            around |= line
        else:
            around[off:] |= line[:-off]
            around[:-off] |= line[off:]
    return around & ~mask


UTC = timezone.utc
IST = timezone(timedelta(hours=5,minutes=30))
STEP = 1/3600


class Region:
    def __init__(self, geometry):
        self.geometry = geometry
        self.point = geometry["type"] == "Point"
        if self.point:
            self.lon,self.lat = geometry["coordinates"]
            w,s,e,n = self.lon,self.lat,self.lon,self.lat
        else:
            w,s,e,n = bounds(geometry)
        self.bounds = (w,s,e,n)
        x0, y0 = math.floor(w/STEP)-23, math.ceil(n/STEP)+23
        self.rows = y0 - math.floor(s/STEP) + 24
        self.cols = math.ceil(e/STEP) - x0 + 24
        if self.rows*self.cols > 1600000:
            raise ValueError("Requested area exceeds the terrain limit.")
        self.size = (self.rows,self.cols)
        self.aff = from_origin((x0-.5)*STEP,(y0+.5)*STEP,STEP,STEP)
        self.extent = (self.aff.c,self.aff.f-self.rows*STEP,self.aff.c+self.cols*STEP,self.aff.f)
        self.inside = np.zeros(self.size, dtype=bool)
        self.xs = (np.arange(self.cols)+x0)*STEP
        self.ys = (y0-np.arange(self.rows))*STEP
        if self.point:
            self.inside[round(y0-self.lat/STEP),round(self.lon/STEP-x0)] = True
        else:
            for row,lo,hi in scanlines(geometry,self.ys):
                self.inside[row,np.searchsorted(self.xs,lo):np.searchsorted(self.xs,hi)] = True
        if not self.inside.any():
            raise ValueError("No terrain pixel centres inside boundary")
        self.sample_aff = from_origin(self.lon-STEP/2,self.lat+STEP/2,STEP,STEP) if self.point else self.aff
        self.sample_size = (1,1) if self.point else self.size

    @property
    def around(self):
        if not hasattr(self,"_near"):
            self._near = buffer_mask(self.inside,111320*STEP*math.cos(math.radians(self.ys.mean())),110860*STEP)
        return self._near

    def stats(self, values, digits=1, outside=False):
        mask = self.around if outside else self.inside
        chosen = values.ravel() if values.size == 1 else values[mask]
        good = chosen[np.isfinite(chosen)]
        if not good.size:
            return None
        return {"min":round(float(good.min()),digits),"max":round(float(good.max()),digits),
                "median":round(float(np.median(good)),digits),"count":int(good.size),
                "coverage":round(100*good.size/chosen.size,2)}

    def read(self, src, terrain=False):
        affine = self.aff if terrain else self.sample_aff
        dest = np.full(self.size if terrain else self.sample_size, np.nan, dtype="float32")
        if not src.crs or src.count != 1:
            raise ValueError("Expected a georeferenced single band")
        reproject(rasterio.band(src,1), dest, dst_transform=affine, dst_crs="EPSG:4326",
                  resampling=Resampling.nearest, dst_nodata=np.nan,
                  warp_mem_limit=32, ERROR_THRESHOLD=0)
        return dest


def cog_env():
    return rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_CONNECTTIMEOUT="4",
                        GDAL_HTTP_TIMEOUT="12", GDAL_HTTP_MAX_RETRY="0",
                        AWS_NO_SIGN_REQUEST="YES", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.tiff,.TIF")


def local_slope(z, affine):
    # GLO-30 is geographic. Account for changing E-W spacing at each latitude.
    lat = affine.f + (np.arange(z.shape[0])+.5)*affine.e
    rad = np.radians(lat)
    dx = abs(affine.a) * (111412.84*np.cos(rad)-93.5*np.cos(3*rad)+.118*np.cos(5*rad))
    dy = abs(affine.e) * (111132.92-559.82*np.cos(2*rad)+1.175*np.cos(4*rad))
    gx = (z[1:-1,2:] - z[1:-1,:-2])/(2*dx[1:-1,None])
    gy = (z[2:,1:-1] - z[:-2,1:-1])/(2*dy[1:-1,None])
    slope = np.full_like(z, np.nan, dtype="float32")
    slope[1:-1,1:-1] = np.degrees(np.arctan(np.hypot(gx,gy)))
    slope[~np.isfinite(z)] = np.nan
    return slope


def slope_image(r, slope):
    rgba = np.zeros((*r.size,4),dtype="uint8")
    for minimum,color in [(0,(201,227,241)),(15,(91,169,203)),(30,(29,100,150)),(45,(36,41,97))]:
        rgba[slope >= minimum,:3] = color
    good = np.isfinite(slope)
    rgba[good & r.inside,3] = 200
    rgba[good & r.around,3] = 90
    with MemoryFile() as mem:
        with mem.open(driver="PNG",height=r.rows,width=r.cols,count=4,dtype="uint8") as png:
            png.write(rgba.transpose(2,0,1))
        return "data:image/png;base64," + base64.b64encode(mem.read()).decode("ascii")


def terrain(r):
    if rasterio is None:
        return point_dem(r) if r.point else town_dem(r)
    w,s,e,n = r.extent
    z = np.full(r.size, np.nan, dtype="float32")
    with cog_env():
        for lat in range(math.floor(s),math.ceil(n)):
            for lon in range(math.floor(w),math.ceil(e)):
                tile = f"Copernicus_DSM_COG_10_N{lat:02d}_00_E{lon:03d}_00_DEM"
                url = f"https://copernicus-dem-30m.s3.amazonaws.com/{tile}/{tile}.tif"
                try:
                    with rasterio.open(url) as src:
                        band = r.read(src, terrain=True)
                        z[np.isfinite(band)] = band[np.isfinite(band)]
                except rasterio.errors.RasterioError:
                    continue
    z[(z < -500)|(z > 9000)] = np.nan
    if not np.isfinite(z).any():
        return point_dem(r) if r.point else town_dem(r)
    slope = local_slope(z, r.aff)
    return {"elevation":r.stats(z), "slope":r.stats(slope), "surroundings":r.stats(slope,outside=True),
            "overlay":slope_image(r,slope), "bounds":[[s,w],[n,e]]}


def sentinel(r):
    if rasterio is None:
        return None
    now = datetime.now(UTC)
    query = {"collections":"sentinel-2-c1-l2a","limit":6, "sortby":"-properties.datetime",
             "datetime":(now-timedelta(days=40)).strftime("%Y-%m-%dT%H:%M:%SZ") + "/.."}
    if r.point:
        query["intersects"] = json.dumps(r.geometry)
    else:
        query["bbox"] = ",".join(map(str,r.bounds))
    response = requests.get("https://earth-search.aws.element84.com/v1/search",params=query,timeout=(4,9))
    response.raise_for_status()
    scenes = response.json()["features"]
    def read_asset(asset):
        url = asset["href"]
        host = urlparse(url).hostname or ""
        if not (url.startswith("https://") and host.endswith(".amazonaws.com") or
                url.startswith("s3://e84-earth-search-sentinel-data/")):
            raise ValueError("Unexpected STAC asset")
        with rasterio.open(url) as src:
            return r.read(src)
    with cog_env():
        for scene in scenes[:3]:
            assets = scene["assets"]
            try:
                scl = read_asset(assets["scl"])
                clear = np.isin(scl,[4,5,6])
                if not (clear.any() if r.point else clear[r.inside].any()):
                    continue
                def reflectance(name):
                    band = assets[name]["raster:bands"][0]
                    values = read_asset(assets[name])
                    values[values <= 0] = np.nan
                    return values*float(band["scale"]) + float(band.get("offset",0))
                red, nir = reflectance("red"), reflectance("nir")
                valid_mask = clear & (red>=0) & (nir>=0) & (nir+red>0)
                ndvi = np.full_like(red,np.nan)
                np.divide(nir-red,nir+red,out=ndvi,where=valid_mask)
                summary = r.stats(ndvi,3)
                if summary:
                    return {"ndvi":summary, "date":scene["properties"]["datetime"], "id":scene["id"]}
            except (rasterio.errors.RasterioError, KeyError, ValueError, TypeError):
                continue
    return None


def soil_band(r, prop):
    """One surface layer, at the point or on the common analysis grid, in g/kg."""
    w, s, e, n = r.bounds
    params = {"service":"WCS", "version":"2.0.1", "request":"GetCoverage",
              "coverageid":prop+"_0-5cm_mean", "format":"image/tiff",
              "subset":[f"X({w-.004},{e+.004})", f"Y({s-.004},{n+.004})"],
              "subsettingcrs":"http://www.opengis.net/def/crs/EPSG/0/4326",
              "outputcrs":"http://www.opengis.net/def/crs/EPSG/0/4326"}
    response = requests.get(f"https://maps.isric.org/mapserv/{prop}", params=params, timeout=(4,8))
    response.raise_for_status()
    if response.content[:2] not in (b"II", b"MM"):
        raise ValueError("SoilGrids did not return a GeoTIFF")
    with MemoryFile(response.content) as mem, mem.open() as src:
        values = r.read(src)
    values[(values < 0) | (values > 1000)] = np.nan
    return values


def soil_grids(r):
    if rasterio is None:
        return None
    result, fractions = {}, {}
    for prop in ("clay", "sand", "silt"):
        try:
            values = soil_band(r, prop)
        except (OSError, ValueError, RasterioError):
            # Still show any other available layers. Never infer a missing fraction.
            values = np.full(r.sample_size, np.nan, dtype="float32")
        result[prop] = r.stats(values / 10)
        fractions[prop] = values
    mask = np.ones((1,1), dtype=bool) if r.point else r.inside
    result["texture"] = textures(**fractions, mask=mask)
    result["source"] = "ISRIC SoilGrids · 250 m · USDA texture from 0–5 cm modelled fractions"
    return result


def town_dem(r):
    """Choose up to 20 interior grid cells, one per occupied spatial block."""
    rows, cols = np.nonzero(r.inside)
    # Include all five terrain samples for each selected centre in one API request.
    bands = (rows-rows.min()) * 4 // (np.ptp(rows)+1)
    blocks = 5*bands + (cols-cols.min()) * 5 // (np.ptp(cols)+1)
    sites = []
    for block in np.unique(blocks):
        indexes = np.flatnonzero(blocks == block)
        i = indexes[len(indexes)//2]
        sites.append((float(r.ys[rows[i]]), float(r.xs[cols[i]])))
    return sampled_dem(sites, town=True)


def point_dem(r):
    return sampled_dem([(r.lat, r.lon)], town=False)


def sampled_dem(sites, town):
    """A coarser elevation fallback. Central differences need all four neighbours."""
    coords = []
    for lat, lon in sites:
        dy = 90 / 110860
        dx = 90 / (111320*math.cos(math.radians(lat)))
        coords.extend([(lat,lon),(lat,lon-dx),(lat,lon+dx),(lat-dy,lon),(lat+dy,lon)])
    params = {"latitude":",".join(str(y) for y,x in coords),"longitude":",".join(str(x) for y,x in coords)}
    response = requests.get("https://api.open-meteo.com/v1/elevation",params=params,timeout=(4,8))
    response.raise_for_status()
    values = np.array(response.json()["elevation"],dtype=float)
    if values.shape != (5 * len(sites),):
        return None
    values[(values < -500) | (values > 9000)] = np.nan
    z = values.reshape(-1,5)
    if not np.isfinite(z[:,0]).any():
        return None
    slopes = np.degrees(np.arctan(np.hypot(z[:,2]-z[:,1], z[:,4]-z[:,3])/180))
    slopes[~np.isfinite(z[:,0])] = np.nan

    def stats(column):
        good = column[np.isfinite(column)]
        if not good.size:
            return None
        return {"min":round(float(good.min()),1), "max":round(float(good.max()),1),
                "median":round(float(np.median(good)),1),"count":int(good.size),
                "coverage":round(100*good.size/len(sites),2)}

    source = "Open-Meteo · Copernicus GLO-90 · 90 m surface model"
    if town:
        source += f" · {len(sites)} sample locations inside the boundary"
    return {"elevation":stats(z[:,0]), "slope":stats(slopes), "source":source,
            "sample_locations":len(sites)}
