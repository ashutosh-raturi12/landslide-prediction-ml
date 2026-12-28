"""24 h station observations and separate gridded weather model samples."""
import csv
import math
from functools import lru_cache
from datetime import datetime, timedelta

import requests
import numpy as np
from boundaries import DATA
from layers import inside_town, IST, UTC
from rain_model import prior_days, signal, valid_total


def distance_m(x,y,lon,lat):
    a = math.sin(math.radians(lat-y)/2)**2
    a += math.cos(math.radians(y))*math.cos(math.radians(lat))*math.sin(math.radians(lon-x)/2)**2
    return 12742017.6 * math.asin(min(1,math.sqrt(a)))


@lru_cache(maxsize=1)
def imd_daily(period):
    """Fetch one shared station catalogue per 15 minutes. IMD may restrict access by IP."""
    response = requests.get("https://city.imd.gov.in/api/cityweather_loc.php", timeout=(4,10))
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows,list):
        raise ValueError("IMD did not return a station catalogue")
    records = []
    for row in rows:
        try:
            end = datetime.strptime(row["Date"].strip(), "%Y-%m-%d").replace(
                hour=8, minute=30, tzinfo=IST)
            records.append({"station":row["Station_Name"],"lat":row["Latitude"],
                            "lon":row["Longitude"],"rainfall_24h_mm":row["Past_24_hrs_Rainfall"],
                            "source":"IMD daily station", "end_utc":end.astimezone(UTC).isoformat()})
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return records


def gauges():
    local = DATA / "rainfall.csv"
    if local.exists():
        with local.open(encoding="utf-8-sig") as f:
            yield from csv.DictReader(f)
    # IMD may require IP whitelisting. Accept only a verified station ID -> coordinates join.
    index = DATA / "imd_stations.csv"
    if not index.exists():
        if not local.exists():
            yield from imd_daily(int(datetime.now(UTC).timestamp()//900))
        return
    with index.open(encoding="utf-8-sig") as f:
        coords = {row["id"].strip(): row for row in csv.DictReader(f)}
    try:
        resp = requests.get("https://mausam.imd.gov.in/api/current_wx_api.php",timeout=(5,10))
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload,list):
            return
    except (requests.RequestException, ValueError):
        return
    for row in payload:
        try:
            site = coords[str(row["Station Id"]).strip()]
            hour = str(row["Time"]).strip()
            if hour.isdigit():
                if len(hour) <= 2:
                    hour = hour.zfill(2)+":00"
                else:
                    hour = hour.zfill(4)
                    hour = hour[:2]+":"+hour[2:]
            stamp = datetime.fromisoformat(row["Date of Observation"].strip()+"T"+hour)
            if stamp.tzinfo:
                continue
            yield {"station":row["Station"], "lat":site["lat"],"lon":site["lon"],
                   "rainfall_24h_mm":row["Last 24 hrs Rainfall"],"source":"IMD",
                   "end_utc":stamp.replace(tzinfo=UTC).isoformat()}
        except (KeyError, TypeError, ValueError, AttributeError):
            continue


def stations(r):
    """Read verified 24-hour station totals only. Never assign a distant gauge to a point."""
    now = datetime.now(UTC)
    latest = {}
    for rec in gauges():
        try:
            mm = float(rec["rainfall_24h_mm"])
            lon,lat = float(rec["lon"]),float(rec["lat"])
            end = datetime.fromisoformat(rec["end_utc"].replace("Z","+00:00"))
            if not (math.isfinite(mm) and mm >= 0 and -180<=lon<=180 and -90<=lat<=90
                    and rec["station"].strip() and rec["source"].strip() and end.tzinfo
                    and timedelta(0) <= now-end <= timedelta(hours=24)):
                continue
            inside = (r.lon==lon and r.lat==lat) if r.point else inside_town(r.geometry,lon,lat)
            if r.point:
                distance = distance_m(lon,lat,r.lon,r.lat)
                if distance > 50000:
                    continue
            elif not inside:
                continue
            else:
                distance = None
            k = (rec["station"],lon,lat)
            if k not in latest or end > latest[k][0]:
                latest[k] = (end,{"name":rec["station"],"lat":lat,"lon":lon,"mm":mm,
                                  "source":rec["source"],"coincident":inside,"distance_m":distance,
                                  "end":end.astimezone(IST).strftime("%d %b %Y %H:%M IST")})
        except (ValueError,KeyError,TypeError,AttributeError):
            continue
    results = [v[1] for v in latest.values()]
    return sorted(results,key=lambda row:row["distance_m"] or 0)[:3] if r.point else results


def weather_locations(region):
    if region.point:
        return [(region.lon,region.lat)]
    # Choose one interior terrain cell per spatial block, never a district centroid.
    rows,cols = np.nonzero(region.inside)
    step = max(90,math.ceil(region.rows/6),math.ceil(region.cols/6))
    blocks = (rows//step)*100+cols//step
    locations = []
    for block in np.unique(blocks):
        indices = np.flatnonzero(blocks == block)
        i = indices[len(indices)//2]
        locations.append((float(region.xs[cols[i]]),float(region.ys[rows[i]])))
    return locations


def rain_total(series, indices):
    if len(indices) != 24:
        return None
    total = 0.0
    for i in indices:
        for field in ("rain","showers"):
            v = series[field][i]
            if not isinstance(v,(float,int)) or not math.isfinite(v) or v < 0:
                return None
            total += v
    return round(total,1)


def weather(region):
    locations = weather_locations(region)
    params = {"latitude":",".join(str(p[1]) for p in locations),"longitude":",".join(str(p[0]) for p in locations),
              "hourly":"rain,showers","daily":"rain_sum,showers_sum","timezone":"Asia/Kolkata",
              "past_days":7,"forecast_days":7,"cell_selection":"nearest"}
    resp = requests.get("https://api.open-meteo.com/v1/forecast",params=params,timeout=(5,12))
    resp.raise_for_status()
    reports = resp.json()
    if isinstance(reports,dict):
        reports = [reports]
    if len(reports) != len(locations):
        raise ValueError("Incomplete model response")
    end = datetime.now(IST).replace(minute=0,second=0,microsecond=0,tzinfo=None)
    readings = {}
    for item in reports:
        key_xy = (item["longitude"],item["latitude"])
        hourly = item["hourly"]
        times = [datetime.fromisoformat(t) for t in hourly["time"]]
        indices = [i for i,t in enumerate(times) if end-timedelta(hours=24)<t<=end]
        if len(indices) != 24 or len(set(times[i] for i in indices)) != 24:
            continue
        values = rain_total(hourly,indices)
        daily = item["daily"]
        outlook = {}
        for d,a,b in zip(daily["time"],daily["rain_sum"],daily["showers_sum"]):
            if d >= end.date().isoformat() and valid_total(a) and valid_total(b):
                outlook[d] = round(a+b,1)
        readings[key_xy] = {"rain":values, "days":outlook, "week":prior_days(daily,end.date())}
    totals = [x["rain"] for x in readings.values() if x["rain"] is not None]
    forecast = []
    for offset in range(7):
        day = (end.date()+timedelta(days=offset)).isoformat()
        values = [x["days"][day] for x in readings.values() if day in x["days"]]
        forecast.append({"date":day,"min":min(values,default=None),"max":max(values,default=None)})
    return {"min":min(totals,default=None),"max":max(totals,default=None),"valid":len(totals),
            "cells":len(readings),"samples":len(locations),"end":end.strftime("%d %b %Y %H:%M IST"),
            "forecast":forecast,"model_centres":list(readings),
            "signal":signal(readings,end.date())}
