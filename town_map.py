"""Map analyses. The synthetic demonstration classifier is deliberately separate."""
from boundaries import DATA, town, BoundaryError
from datetime import datetime, timezone
from layers import Region, terrain, sentinel, soil_grids
from rain import stations, weather
from zones import coverage, point_class
from flask import Blueprint, request, jsonify, current_app, render_template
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
        name, geom, source = town(args["town"].strip())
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
                content = coverage(geom) if info["mode"] == "town" else point_class(*geom["coordinates"][::-1])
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
