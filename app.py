from flask import Flask, request, render_template, jsonify, send_file
import joblib, os, csv, requests, math, json
import numpy as np
from datetime import datetime, timedelta
from twilio.rest import Client
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)


import os

TWILIO_SID = os.getenv("TWILIO_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_FROM = os.getenv("TWILIO_PHONE_FROM")
ALERT_PHONE_NUMBERS = os.getenv("ALERT_PHONE_NUMBERS", "").split(",")
OWM_API_KEY = os.getenv("OWM_API_KEY")


MODEL_PATH = "model.pkl"
HISTORY_FILE = "history.csv"
DATASET_FILE = "dataset.json"

soil_map = {"clay": 0, "loam": 1, "sandy": 2, "rocky": 3, "mixed": 4}


def load_dataset():
    if os.path.exists(DATASET_FILE):
        try:
            with open(DATASET_FILE, 'r') as f:
                data = json.load(f)
                print(f"DATASET LOADED: {len(data)} locations found.")
                return data
        except Exception as e:
            print(f"❌ DATASET ERROR: {e}")
            return {}
    print("⚠️ WARNING: dataset.json not found.")
    return {}

DATASET = load_dataset()


if not os.path.exists(MODEL_PATH):
    print("⚠️ WARNING: model.pkl not found.")
    model = None
else:
    model = joblib.load(MODEL_PATH)



def get_rainfall_current(lat, lon):
    try:
        if OWM_API_KEY and "your_" not in OWM_API_KEY:
            url = "https://api.openweathermap.org/data/2.5/weather"
            r = requests.get(url, params={'lat': lat, 'lon': lon, 'appid': OWM_API_KEY, 'units': 'metric'}, timeout=3).json()
            rain = r.get('rain', {}).get('1h', 0.0)
            if rain > 0: return rain

        url = "https://api.open-meteo.com/v1/forecast"
        r = requests.get(url, params={'latitude': lat, 'longitude': lon, 'daily': 'precipitation_sum', 'timezone': 'auto'}, timeout=3).json()
        return r['daily']['precipitation_sum'][0]
    except: return 0.0

def get_elevation_slope(lat, lon):
    try:
        lat2 = lat + 0.005
        url = "https://api.open-meteo.com/v1/elevation"
        r = requests.get(url, params={'latitude': f"{lat},{lat2}", 'longitude': f"{lon},{lon}"}, timeout=4).json()

        e1 = r['elevation'][0]
        e2 = r['elevation'][1]

        height_diff = e2 - e1
        distance = 555.0
        slope_angle = abs(math.degrees(math.atan(height_diff / distance)))
        return e1, round(slope_angle, 2)
    except: return 1000.0, 15.0



@app.route("/")
def home(): return render_template("index.html")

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
@app.route("/download_history")
def download_history(): return send_file(HISTORY_FILE, as_attachment=True)

@app.route("/predict", methods=["POST"])
def predict():
    try:
        d = request.get_json()
        X = np.array([[float(d["rainfall"]), float(d["elevation"]), float(d["slope"]), float(d["ndvi"]), soil_map.get(d["soil"], 1)]])

        if model:
            prob = float(model.predict_proba(X)[0][1])
        else:
            prob = 0.5

        risk = "High" if prob >= 0.7 else "Medium" if prob >= 0.4 else "Low"

        if risk == "High" and "your_" not in TWILIO_SID:
            client = Client(TWILIO_SID, TWILIO_AUTH_TOKEN)
            message_body = f"🚨 WARNING: High Landslide Risk at {d.get('location')}! Rain: {d.get('rainfall')}mm."
            for n in ALERT_PHONE_NUMBERS:
                try: client.messages.create(body=message_body, from_=TWILIO_PHONE_FROM, to=n)
                except: pass

        return jsonify({"success": True, "probability": round(prob, 3), "risk": risk})
    except Exception as e: return jsonify({"success": False, "error": str(e)})

@app.route("/save_prediction", methods=["POST"])
def save_prediction():
    try:
        d = request.get_json()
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

@app.route("/autofill_local")
def autofill_local():
    q = request.args.get("place", "").strip().lower()
    global DATASET
    DATASET = load_dataset()

    print(f"\n🔍 Searching for: {q}")

    try:
        headers = {'User-Agent': 'LandslideApp/1.0'}
        url = "https://nominatim.openstreetmap.org/search"

        params = {'q': f"{q}, Uttarakhand", 'format': 'json', 'addressdetails': 1, 'limit': 1}
        geo = requests.get(url, params=params, headers=headers).json()

        if not geo:
            geo = requests.get(url, params={'q': q, 'format': 'json', 'addressdetails': 1, 'limit': 1}, headers=headers).json()

        if not geo: return jsonify({"success": False, "error": "Location not found"})

        data = geo[0]
        lat, lon = float(data['lat']), float(data['lon'])
        display_name = data['display_name'].split(",")[0]
        address = data.get('address', {})

        print(f"📍 Found: {display_name} ({lat}, {lon})")


        found_data = None
        match_src = "None"


        for key in DATASET:
            if key in q or key in display_name.lower():
                found_data = DATASET[key]
                match_src = f"Direct Match ({key})"
                break


        if not found_data:
            district = address.get('district', '').lower().replace(' district', '')
            county = address.get('county', '').lower()
            state_dist = address.get('state_district', '').lower()

            for key in DATASET:
                if (district and key in district) or (county and key in county) or (state_dist and key in state_dist):
                    found_data = DATASET[key]
                    match_src = f"District Match ({key})"
                    break

        if not found_data:
            print("❌ No match found. Using Default.")
            found_data = {"soil": "mixed", "ndvi": 0.45}
        else:
            print(f"Data Source: {match_src}")

        rain = get_rainfall_current(lat, lon)
        elev, slope = get_elevation_slope(lat, lon)

        return jsonify({
            "success": True,
            "resolved_name": display_name,
            "rainfall": rain,
            "elevation": round(elev),
            "slope": slope,
            "soil": found_data['soil'],
            "ndvi": found_data['ndvi']
        })

    except Exception as e:
        print(f"❌ API Error: {e}")
        return jsonify({"success": False, "error": "Server Error"})

@app.route("/predict_future", methods=["POST"])
def predict_future():

    try:
        d = request.get_json()
        loc_name = d.get("location", "")

        headers = {'User-Agent': 'LandslideApp/1.0'}
        geo = requests.get("https://nominatim.openstreetmap.org/search", params={'q': f"{loc_name}, Uttarakhand", 'format': 'json', 'limit': 1}, headers=headers).json()

        if not geo: return jsonify({"success": False, "error": "Forecast location not found"})

        lat, lon = float(geo[0]['lat']), float(geo[0]['lon'])

        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            'latitude': lat, 'longitude': lon,
            'daily': 'precipitation_sum',
            'timezone': 'auto'
        }
        w_data = requests.get(url, params=params).json()

        daily = w_data.get('daily', {})
        dates = daily.get('time', [])
        rains = daily.get('precipitation_sum', [])

        elev = float(d.get("elevation", 0))
        slope = float(d.get("slope", 0))
        ndvi = float(d.get("ndvi", 0.45))
        soil_val = soil_map.get(d.get("soil", "mixed"), 4)

        forecast_results = []

        for i in range(min(7, len(dates))):
            f_rain = rains[i]
            f_date = dates[i]

            X = np.array([[f_rain, elev, slope, ndvi, soil_val]])
            prob = float(model.predict_proba(X)[0][1]) if model else 0.5
            risk = "High" if prob >= 0.7 else "Medium" if prob >= 0.4 else "Low"

            try:
                dt_obj = datetime.strptime(f_date, '%Y-%m-%d')
                display_date = dt_obj.strftime('%a, %d %b')
            except: display_date = f_date

            forecast_results.append({
                "date": display_date,
                "rain": f_rain,
                "risk": risk,
                "prob": int(prob * 100)
            })

        return jsonify({"success": True, "forecast": forecast_results})

    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

if __name__ == "__main__":
    app.run(debug=True, port=5000)
