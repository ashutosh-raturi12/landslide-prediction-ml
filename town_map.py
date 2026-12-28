"""Map analyses. The synthetic demonstration classifier is deliberately separate."""
from boundaries import DATA, town, BoundaryError
from datetime import datetime, timezone
from layers import Region, terrain, sentinel, soil_grids
from rain import stations, weather
import zones
from soil_texture import TEXTURES
from flask import Blueprint, request, jsonify, current_app, render_template, redirect, url_for
from threading import BoundedSemaphore
from rain_model import local_reports
import json

analysis = Blueprint("analysis", __name__)
work_slots = BoundedSemaphore(6)
# Keep the local risk result responsive when weather or satellite calls are slow.
map_slots = BoundedSemaphore(2)
LAYERS = {"terrain":terrain,"vegetation":sentinel,"soil":soil_grids,"stations":stations,"weather":weather}


def selection(args=None):
    if args is None:
        args = request.args
    if "town" in args:
        if "lat" in args or "lon" in args:
            raise BoundaryError("Choose a town or a coordinate pair.")
        name, geom, source = town(args["town"].strip(), archive=args.get("source") == "archive")
        return {"mode":"town","name":name,"geometry":geom,"source":source}
    try:
        lat, lon = float(args["lat"]),float(args["lon"])
        if not (28.65 <= lat <= 31.55 and 77.45 <= lon <= 81.2):
            raise ValueError()
    except (KeyError,TypeError,ValueError):
        raise BoundaryError("Choose coordinates within the Uttarakhand map extent.")
    return {"mode":"point","name":f"{lat:.6f}, {lon:.6f}",
            "geometry":{"type":"Point","coordinates":[lon,lat]},"source":"Selected coordinates"}


@analysis.get("/api/map/<layer>")
def map_data(layer):
    if layer not in (*LAYERS,"selection","zones"):
        return jsonify(error="Unknown layer"),404
    slots = work_slots if layer in LAYERS else map_slots
    with slots:
        try:
            info = selection()
            geom = info["geometry"]
            if layer == "selection":
                content = info
            elif layer == "zones":
                content = risk_result(info, request.args.get("source") == "archive")
            else:
                content = LAYERS[layer](Region(geom))
            return jsonify(data=content, fetched=datetime.now(timezone.utc).isoformat())
        except BoundaryError as error:
            return jsonify(error=str(error)), error.status
        except Exception:
            current_app.logger.exception("Layer failed: %s",layer)
            return jsonify(error="This data source is unavailable."),503


def town_names():
    try:
        features = json.loads((DATA / "towns.geojson").read_text(encoding="utf-8-sig"))["features"]
        return sorted({f["properties"]["name"] for f in features})
    except (OSError, ValueError, TypeError, KeyError):
        return []


@analysis.get("/analysis")
def dashboard():
    return render_template("map.html", towns=town_names(), report_count=len(local_reports()))


def risk_result(info, archive):
    geom = info["geometry"]
    reader = zones.regional_classes if archive else zones.remote_samples
    if info["mode"] == "town":
        return zones.coverage(geom, reader=reader)
    return zones.point_class(*geom["coordinates"][::-1], reader=reader)


def gauge_for(info, data):
    """Keep a municipal area fraction distinct from a single ordinal pixel class."""
    if info["mode"] == "point":
        value = data.get("class")
        if value not in zones.LABELS:
            return None
        labels = ("Very low", "Low", "Moderate", "High", "Very high")
        return {"label": labels[value-1], "value": str(value), "scale": labels,
                "score": value, "color": zones.LABELS[value].lower()}
    present = {f["properties"]["level"] for f in data["zones"]["features"]}
    if not present.intersection(("High", "Moderate", "Low")):
        return None
    rows = []
    at = 0
    for group, label, description in [
            ("High","High & very high","Classes 4–5"),
            ("Moderate","Moderate","Class 3"),
            ("Low","Low & very low","Classes 1–2"),
            ("Unavailable","Unclassified","Water or no data")]:
        share = data["percent"][group]
        text = f"{share:g}%"
        if share == 0 and group in present:
            text = "<0.01%"
        elif share == 100 and len(present)>1:
            text = ">99.99%"
        rows.append(dict(label=label, detail=description, color=group.lower(),
                         width=share, text=text, start=round(at, 2)))
        at += share
    return {"value":rows[0]["text"], "rows":rows, "partial":data["incomplete"],
            "cells":data["cells"], "area":data["area_km2"]}


@analysis.get("/risk")
@analysis.get("/readings")
def report():
    # Recompute from the selection on each visit. A score in the URL is never trusted.
    page = "risk" if request.path == "/risk" else "readings"
    args = {k:request.args[k] for k in ("town","lat","lon") if k in request.args}
    if not args:
        return redirect(url_for("home"))
    archive = request.args.get("source") == "archive"
    info = gauge = message = None
    status = 200
    try:
        with map_slots:
            info = selection()
            if page == "risk":
                gauge = gauge_for(info, risk_result(info, archive))
                if gauge is None:
                    message = "No classified NASA pixels were returned for this selection."
                    status = 503
    except BoundaryError as error:
        message, status = str(error), error.status
    except Exception:
        current_app.logger.exception("Report unavailable")
        message, status = "The map service could not return a verified result. Try again later.", 503
    return render_template(page+".html", info=info, gauge=gauge, message=message,
                           archive=archive, args=args, page=page, textures=TEXTURES), status
