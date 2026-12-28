"""Rain conditions before a report date, with no inference of event probability."""
from bisect import bisect_left
import csv
from datetime import timedelta
from functools import lru_cache
import json
import math
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request, send_from_directory

DATA = Path(__file__).resolve().parent / "data"
research = Blueprint("research", __name__)


@lru_cache(maxsize=1)
def parameters():
    obj = json.loads((DATA / "rain_model.json").read_text(encoding="utf8"))
    if obj.get("version") != "glc-uk-1" or len(obj["coefficients"]) != 3:
        raise ValueError("Unsupported model file")
    if not all(math.isfinite(v) and v >= 0 for v in obj["coefficients"]):
        raise ValueError("Invalid rain weights")
    for key in ("quantiles","one_day_quantiles"):
        q = obj[key]
        if len(q)!=99 or q != sorted(q) or not all(math.isfinite(v) and v>=0 for v in q):
            raise ValueError("Invalid reference distribution")
    return obj


def valid_total(v):
    return type(v) in (float,int) and 0 <= v < math.inf


def rank_week(week):
    if not isinstance(week,list) or len(week)!=7 or not all(map(valid_total,week)):
        raise ValueError("Enter seven complete daily rainfall totals in millimetres, oldest first.")
    model = parameters()
    chunks = [week[-1], sum(week[-3:-1]), sum(week[:-3])]
    if not valid_total(sum(chunks)):
        raise ValueError("Invalid rainfall total.")
    value = sum(b*math.log1p(x) for b,x in zip(model["coefficients"],chunks))
    return {"rank":bisect_left(model["quantiles"],value),
            "one_day_rank":bisect_left(model["one_day_quantiles"],week[-1]),
            "week_mm":round(sum(week),2), "last_day_mm":week[-1]}


def prior_days(daily, target):
    """Return only complete local calendar days strictly before the target date."""
    series = {}
    times = daily.get("time",[])
    if len(set(times)) != len(times):
        return None
    for d,a,b in zip(times,daily.get("rain_sum",[]),daily.get("showers_sum",[])):
        if valid_total(a) and valid_total(b):
            series[d] = round(a+b,2)
    keys = [(target-timedelta(days=i)).isoformat() for i in range(7,0,-1)]
    if all(k in series for k in keys):
        return [series[k] for k in keys]


def signal(readings, target):
    # Never build an artificial "wettest week" by mixing daily maxima at different sites.
    weeks = [r["week"] for r in readings.values() if r.get("week") is not None]
    if not weeks:
        return None
    try:
        scores = [rank_week(week) for week in weeks]
    except (OSError, KeyError, TypeError, ValueError):
        return None
    def limits(values):
        return {"min": min(values), "max":max(values)}
    return {
        "target": target.isoformat(), "end":(target-timedelta(days=1)).isoformat(),
        "valid":len(weeks), "cells":len(readings),
        "daily":[limits([w[j] for w in weeks]) for j in range(7)],
        **{key:limits([s[key] for s in scores]) for key in scores[0]}
    }


@lru_cache(maxsize=1)
def local_reports():
    with (DATA/"uttarakhand_glc.csv").open(encoding="utf8") as f:
        return [{"id":row["event_id"],"date":row["event_date"],
                 "lat":float(row["latitude"]), "lon":float(row["longitude"]),
                 "accuracy":int(row["location_accuracy_km"]),
                 "trigger":row["landslide_trigger"].replace("_"," ")}
                for row in csv.DictReader(f)]


@research.get("/api/reports")
def reports():
    return jsonify(events=local_reports())


@research.get("/model")
def model_page():
    cases = json.loads((DATA/"rain_examples.json").read_text(encoding="utf8"))
    for case in cases:
        case.update(rank_week(case["rain"]))
    return render_template("model.html", cases=cases, metrics=parameters()["evaluation"])


@research.post("/api/rain-rank")
def rank():
    body = request.get_json(silent=True)
    try:
        result = rank_week(body.get("rain") if isinstance(body,dict) else None)
        return jsonify(**result, experimental=True, model="glc-uk-1")
    except (ValueError, OverflowError):
        return jsonify(error="Expected seven non-negative daily rainfall totals."),400
    except (KeyError,OSError):
        return jsonify(error="Rain model unavailable."),503


@research.get("/data/<filename>")
def source_file(filename):
    if filename not in {"uttarakhand_glc.csv","era5_rain.csv.gz","rain_model.json"}:
        return jsonify(error="Unknown dataset"),404
    return send_from_directory(DATA, filename, as_attachment=True)
