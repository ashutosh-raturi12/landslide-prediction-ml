from flask import Flask, request, render_template, jsonify, send_file
import joblib, os, csv, requests, math
import sys
import numpy as np
from datetime import datetime, timedelta
from town_map import analysis, dashboard, selection, Region, LAYERS, BoundaryError
from dotenv import load_dotenv
from rain_model import research

load_dotenv()

app = Flask(__name__)
app.register_blueprint(analysis)
app.register_blueprint(research)

DEBUG_MODE = os.getenv("FLASK_DEBUG", "false").strip().lower() in {"1", "true", "yes", "on"}

MODEL_PATH = "model.pkl"
HISTORY_FILE = "history.csv"

soil_map = {"clay": 0, "loam": 1, "sandy": 2, "rocky": 3, "mixed": 4}

TERRAIN_BUFFER_METERS = float(os.getenv("TERRAIN_BUFFER_METERS", "500"))
TERRAIN_GRID_SPACING_METERS = float(os.getenv("TERRAIN_GRID_SPACING_METERS", "100"))
TERRAIN_PERCENTILE_FOR_EXPLANATION = float(os.getenv("TERRAIN_PERCENTILE_FOR_EXPLANATION", "95"))
TERRAIN_HIGH_SLOPE_THRESHOLD_DEG = float(os.getenv("TERRAIN_HIGH_SLOPE_THRESHOLD_DEG", "25"))
TERRAIN_MIN_SLOPE_DEG = float(os.getenv("TERRAIN_MIN_SLOPE_DEG", "0"))
TERRAIN_MAX_SLOPE_DEG = float(os.getenv("TERRAIN_MAX_SLOPE_DEG", "90"))
TERRAIN_MIN_VALID_POINTS = int(os.getenv("TERRAIN_MIN_VALID_POINTS", "9"))


def validate_lat_lon(lat, lon):
    try:
        lat = float(lat)
        lon = float(lon)
    except (TypeError, ValueError):
        raise ValueError("Latitude and longitude must be numeric values.")

    if not (-90.0 <= lat <= 90.0):
        raise ValueError(f"Latitude is out of range: {lat}")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Longitude is out of range: {lon}")
    return lat, lon


class DemoModel:
    """Load the legacy synthetic model only when the manual demo is used."""
    classifier = None

    def predict_proba(self, values):
        if self.classifier is None:
            self.classifier = joblib.load(MODEL_PATH)
        return self.classifier.predict_proba(values)


model = DemoModel()


def calculate_slope_statistics(elevation_grid, cell_size_m=100.0):
    summary = {
        "has_valid_dem": False,
        "analysis_resolution_m": float(cell_size_m),
        "mean_slope_deg": 0.0,
        "median_slope_deg": 0.0,
        "max_slope_deg": 0.0,
        "p95_slope_deg": 0.0,
        "high_slope_area_pct": 0.0,
        "std_slope_deg": 0.0,
        "representative_slope_deg": 0.0,
        "slope_values": []
    }

    if elevation_grid is None:
        return summary

    try:
        grid = np.asarray(elevation_grid, dtype=float)
    except (TypeError, ValueError):
        return summary

    if grid.ndim != 2:
        return summary

    if grid.size == 0 or np.all(np.isnan(grid)):
        return summary

    slope_values = []
    for row in range(1, grid.shape[0] - 1):
        for col in range(1, grid.shape[1] - 1):
            local_window = grid[row - 1:row + 2, col - 1:col + 2]
            if np.isnan(local_window).any():
                continue

            dx = (grid[row, col + 1] - grid[row, col - 1]) / (2.0 * max(float(cell_size_m), 1.0))
            dy = (grid[row + 1, col] - grid[row - 1, col]) / (2.0 * max(float(cell_size_m), 1.0))
            slope_deg = abs(math.degrees(math.atan(math.hypot(dx, dy))))
            slope_deg = max(TERRAIN_MIN_SLOPE_DEG, min(slope_deg, TERRAIN_MAX_SLOPE_DEG))
            slope_values.append(float(slope_deg))

    if len(slope_values) < TERRAIN_MIN_VALID_POINTS:
        summary["has_valid_dem"] = False
        return summary

    values = np.asarray(slope_values, dtype=float)
    summary["has_valid_dem"] = True
    summary["mean_slope_deg"] = round(float(np.mean(values)), 2)
    summary["median_slope_deg"] = round(float(np.median(values)), 2)
    summary["max_slope_deg"] = round(float(np.max(values)), 2)
    summary["p95_slope_deg"] = round(float(np.percentile(values, TERRAIN_PERCENTILE_FOR_EXPLANATION)), 2)
    summary["std_slope_deg"] = round(float(np.std(values)), 2)
    summary["high_slope_area_pct"] = round(float(np.mean(values >= TERRAIN_HIGH_SLOPE_THRESHOLD_DEG) * 100.0), 2)
    summary["representative_slope_deg"] = round(float(np.median(values)), 2)
    summary["slope_values"] = [float(v) for v in values.tolist()]
    return summary


def build_terrain_grid(lat, lon, radius_m=TERRAIN_BUFFER_METERS, grid_spacing_m=TERRAIN_GRID_SPACING_METERS):
    lat, lon = validate_lat_lon(lat, lon)
    radius_m = max(float(radius_m), 1.0)
    grid_spacing_m = max(float(grid_spacing_m), 1.0)
    if radius_m < grid_spacing_m:
        raise ValueError("Insufficient terrain data within the requested analysis radius.")

    meters_per_degree_lat = 111_320.0
    meters_per_degree_lon = 111_320.0 * math.cos(math.radians(lat))
    steps = max(1, int(math.ceil(radius_m / grid_spacing_m)))
    grid_size = (steps * 2) + 1
    grid = np.full((grid_size, grid_size), np.nan)
    coords = []

    for row_index in range(grid_size):
        for col_index in range(grid_size):
            offset_x = (col_index - steps) * grid_spacing_m
            offset_y = (row_index - steps) * grid_spacing_m
            dist_m = math.hypot(offset_x, offset_y)
            if dist_m > radius_m + (grid_spacing_m * 0.5):
                continue

            lat_offset = offset_y / meters_per_degree_lat
            lon_offset = offset_x / meters_per_degree_lon
            point_lat = lat + lat_offset
            point_lon = lon + lon_offset
            grid[row_index, col_index] = point_lat
            coords.append((row_index, col_index, point_lat, point_lon))

    if len(coords) < TERRAIN_MIN_VALID_POINTS:
        raise ValueError("Insufficient terrain data within the requested analysis radius.")

    return grid, coords


def fetch_elevation_grid(lat, lon, radius_m=TERRAIN_BUFFER_METERS, grid_spacing_m=TERRAIN_GRID_SPACING_METERS):
    terrain_grid, coords = build_terrain_grid(lat, lon, radius_m=radius_m, grid_spacing_m=grid_spacing_m)

    if not coords:
        raise ValueError("No terrain points available for DEM lookup.")

    latitudes = [point_lat for _, _, point_lat, _ in coords]
    longitudes = [point_lon for _, _, _, point_lon in coords]

    url = "https://api.open-meteo.com/v1/elevation"
    params = {
        "latitude": ",".join(str(value) for value in latitudes),
        "longitude": ",".join(str(value) for value in longitudes),
    }

    try:
        response = requests.get(url, params=params, timeout=8)
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        raise RuntimeError(f"DEM fetch failed: {exc}") from exc

    elevations = payload.get("elevation")
    if not elevations or len(elevations) != len(coords):
        raise ValueError("DEM response was incomplete or missing elevation data.")

    elevation_matrix = np.full_like(terrain_grid, np.nan, dtype=float)
    for (row_index, col_index, _, _), elevation in zip(coords, elevations):
        elevation_matrix[row_index, col_index] = float(elevation)

    return elevation_matrix, coords


def analyze_surrounding_terrain(lat, lon, radius_m=TERRAIN_BUFFER_METERS, grid_spacing_m=TERRAIN_GRID_SPACING_METERS):
    try:
        lat, lon = validate_lat_lon(lat, lon)
    except ValueError as exc:
        return {"success": False, "error": str(exc)}

    try:
        elevation_matrix, coords = fetch_elevation_grid(lat, lon, radius_m=radius_m, grid_spacing_m=grid_spacing_m)
    except Exception as exc:
        return {"success": False, "error": f"DEM unavailable for terrain analysis: {exc}"}

    summary = calculate_slope_statistics(elevation_matrix, cell_size_m=grid_spacing_m)
    if not summary["has_valid_dem"]:
        return {"success": False, "error": "Insufficient terrain data within the analysis buffer to calculate slope."}

    center_index = len(coords) // 2
    center_row, center_col, _, _ = coords[center_index]
    center_elevation = elevation_matrix[center_row, center_col]

    return {
        "success": True,
        "analysis_radius_m": float(radius_m),
        "analysis_resolution_m": float(grid_spacing_m),
        "reference_elevation_m": float(center_elevation),
        "mean_slope_deg": summary["mean_slope_deg"],
        "median_slope_deg": summary["median_slope_deg"],
        "p95_slope_deg": summary["p95_slope_deg"],
        "max_slope_deg": summary["max_slope_deg"],
        "high_slope_area_pct": summary["high_slope_area_pct"],
        "std_slope_deg": summary["std_slope_deg"],
        "representative_slope_deg": summary["representative_slope_deg"],
        "high_slope_threshold_deg": float(TERRAIN_HIGH_SLOPE_THRESHOLD_DEG),
        "slope_feature_for_model": summary["representative_slope_deg"],
    }


def get_elevation_slope(lat, lon, radius_m=TERRAIN_BUFFER_METERS, grid_spacing_m=TERRAIN_GRID_SPACING_METERS):
    terrain_info = analyze_surrounding_terrain(lat, lon, radius_m=radius_m, grid_spacing_m=grid_spacing_m)
    if not terrain_info.get("success"):
        return None, None, terrain_info
    return terrain_info["reference_elevation_m"], terrain_info["representative_slope_deg"], terrain_info


@app.route("/")
def home():
    return dashboard()


@app.route("/demo")
def demo():
    return render_template("index.html")


@app.route("/history")
def history():
    rows = []
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, encoding="utf-8") as f:
                reader = csv.DictReader(f)
                # CRASH FIX: Sirf wahi rows lenge jisme 'T' ho (Correct Format)
                safe_rows = []
                for r in reader:
                    if r.get('time_utc') and 'T' in r.get('time_utc', ''):
                        safe_rows.append(r)
                rows = safe_rows[::-1]
        except Exception as e:
            print(f"❌ History Read Error: {e}")
    return render_template("history.html", rows=rows)

@app.route("/about")
def about(): return render_template("about.html")
@app.route("/contact")
def contact(): return render_template("contact.html")

@app.route("/result")
def result_page():
    location = request.args.get("location", "").strip()
    risk = request.args.get("risk","").title()
    raw_probability = request.args.get("probability",type=float)
    if not location or risk not in ("Low","Medium","High") or raw_probability is None or not 0 <= raw_probability <= 100:
        return "A complete demo result is required.", 400
    probability = raw_probability if raw_probability > 1 else raw_probability * 100
    probability = max(0.0, min(probability, 100.0))
    gauge_radius = 64
    gauge_circumference = round(2 * 3.141592653589793 * gauge_radius, 2)
    gauge_offset = round(gauge_circumference * (1 - probability / 100), 2)
    gauge_color = {"high": "#ef4444", "medium": "#f59e0b", "low": "#10b981"}.get(risk.lower(), "#10b981")
    return render_template(
        "result.html",
        location=location,
        risk=risk,
        probability=probability,
        gauge_circumference=gauge_circumference,
        gauge_offset=gauge_offset,
        gauge_color=gauge_color,
    )

@app.route("/download_history")
def download_history():
    if not os.path.exists(HISTORY_FILE):
        return "History file not found.", 404
    return send_file(HISTORY_FILE, as_attachment=True)


def require_prediction_fields(payload):
    if not isinstance(payload, dict):
        raise ValueError("Prediction payload must be a JSON object.")

    required_fields = ["rainfall", "elevation", "slope", "ndvi", "soil", "location"]
    missing = [field for field in required_fields if field not in payload or payload[field] in (None, "")]
    if missing:
        raise ValueError(f"Missing required prediction fields: {', '.join(missing)}")

    return payload


@app.route("/predict", methods=["POST"])
def predict():
    try:
        d = request.get_json(silent=True)
        if d is None:
            return jsonify({"success": False, "error": "Request body must be valid JSON."}), 400

        d = require_prediction_fields(d)
        if not isinstance(d['soil'], str) or d["soil"] not in soil_map or not str(d["location"]).strip():
            raise ValueError("Select a soil type and enter a location.")
        rain, elevation, slope, ndvi = (float(d[k]) for k in ("rainfall","elevation","slope","ndvi"))
        if not (math.isfinite(rain) and rain >= 0 and math.isfinite(elevation)
                and 0 <= slope <= 90 and -1 <= ndvi <= 1):
            raise ValueError("Invalid rainfall, elevation, slope or NDVI.")
        X = np.array([[rain,elevation,slope,ndvi,soil_map[d["soil"]]]])
        try:
            prob = float(model.predict_proba(X)[0][1])
            if not 0 <= prob <= 1:
                raise ValueError("Invalid score")
        except Exception:
            app.logger.exception("Demo classifier unavailable")
            return jsonify(success=False, error="Demo model unavailable. Check model.pkl and dependencies."), 503

        risk = "High" if prob >= 0.7 else "Medium" if prob >= 0.4 else "Low"

        payload = {
            "success": True,
            "probability": round(prob, 3),
            "risk": risk,
            "demo": True,
            "terrain_summary": {}
        }
        return jsonify(payload)
    except (ValueError, TypeError) as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route("/save_prediction", methods=["POST"])
def save_prediction():
    try:
        d = request.get_json(silent=True)
        if d is None:
            return jsonify({"success": False, "error": "Request body must be valid JSON."}), 400
        if not isinstance(d, dict) or not d.get("location"):
            return jsonify({"success": False, "error": "Missing required field: location."}), 400
        print(f"📥 Saving request received for: {d.get('location')}")

        exists = os.path.exists(HISTORY_FILE)

        with open(HISTORY_FILE, "a", newline="", encoding="utf-8") as f:
            fieldnames = ["time_utc", "location", "rainfall", "elevation", "slope", "ndvi", "soil", "probability", "risk"]

            w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')

            if not exists: w.writeheader()


            row = d.copy()
            row["time_utc"] = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")

            w.writerow(row)
            print("Saved successfully!")

        return jsonify({"success": True})
    except Exception as e:
        print(f"❌ Save Error: {e}")
        return jsonify({"success": False, "error": str(e)})

@app.get("/autofill_local")
def autofill_local():
    """Compatibility for point forms. Never turn a place name into a single set of inputs."""
    if "place" in request.args or "town" in request.args:
        return jsonify(success=False, error="Use Town analysis for names. A town has no single input row."), 422
    try:
        info = selection()
        r = Region(info["geometry"])
    except (BoundaryError, ValueError) as exc:
        return jsonify(success=False, error=str(exc)), 400
    readings = {}
    for source in ("stations", "terrain", "vegetation", "soil"):
        try:
            readings[source] = LAYERS[source](r)
        except Exception:
            app.logger.warning("%s unavailable", source, exc_info=True)
    soil = ((readings.get("soil") or {}).get("texture") or {}).get("types") or []
    site = next((item for item in readings.get("stations") or [] if item["coincident"]), {})
    dem = readings.get("terrain") or {}
    vegetation = readings.get("vegetation") or {}
    return jsonify(success=True, resolved_name=info["name"], lat=r.lat, lon=r.lon,
                   rainfall=site.get("mm"), elevation=(dem.get("elevation") or {}).get("median"),
                   slope=(dem.get("slope") or {}).get("median"), soil=soil[0]["name"] if len(soil)==1 else None,
                   ndvi=(vegetation.get("ndvi") or {}).get("median"), sources=readings)


@app.post("/predict_future")
def predict_future():
    """Return only weather forecasts. A synthetic classifier cannot forecast a landslide."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, error="Provide coordinates or a town."), 400
    try:
        if "lat" not in data and "lon" not in data and "location" in data:
            data = {"town":data["location"]}
        info = selection(data)
        report = LAYERS["weather"](Region(info["geometry"]))
        return jsonify(success=True, forecast=report["forecast"], mode=info["mode"],
                       source="Open-Meteo modelled rainfall", location=info["name"])
    except (ValueError, TypeError, AttributeError) as exc:
        return jsonify(success=False, error=str(exc)), 422
    except Exception:
        return jsonify(success=False, error="Forecast unavailable."), 503


def dashboard_port(preferred=5000):
    """Ask the OS for a free port when another process already serves the default."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("127.0.0.1", preferred))
        except OSError:
            return 0
    return preferred


if __name__ == "__main__":
    if "--open" in sys.argv:
        import webbrowser
        from werkzeug.serving import make_server

        # Open the exact listener we successfully created, even with an old copy running.
        with make_server("127.0.0.1", dashboard_port(), app, threaded=True) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"Dashboard running at {url}", flush=True)
            webbrowser.open(url)
            server.serve_forever()
    else:
        app.run(debug=DEBUG_MODE, port=5000, use_reloader=DEBUG_MODE)
