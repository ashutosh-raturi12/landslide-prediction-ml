"""Synthetic fixtures exercise geometry and provider contracts without network traffic."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import json

import numpy as np
import requests

import app
import boundaries
import layers
import rain
import town_map
import zones


def ring(w, s, e, n):
    return [[w,s],[e,s],[e,n],[w,n],[w,s]]


TOWN = {"type":"Polygon","coordinates":[ring(78.42,30.70,78.44,30.72)]}
POINT = {"type":"Point","coordinates":[78.4444123456789,30.722223456789]}


class MapTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        boundaries.town.cache_clear()
        self.addCleanup(boundaries.town.cache_clear)

    def test_routes(self):
        self.assertIn(b"Town analysis", self.client.get("/").data)
        self.assertIn(b"Map point", self.client.get("/analysis").data)
        self.assertIn(b"Synthetic training", self.client.get("/demo").data)

    def test_dashboard_shows_fetch_and_check_risk(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="check-risk"', page)
        self.assertIn('>Check Risk</button>', page)
        self.assertIn('>Fetch Data</button>', page)
        self.assertIn('id="readings"', page)

    def test_builtin_towns_work_offline(self):
        path = Path(__file__).resolve().parents[1] / "data" / "towns.geojson"
        towns = json.loads(path.read_text(encoding="utf-8"))["features"]
        with patch("requests.sessions.Session.request") as network, patch("app.model.predict_proba") as model:
            for feature in towns:
                name = feature["properties"]["name"]
                with self.subTest(town=name):
                    data = self.client.get("/api/map/zones", query_string={"town":name, "source":"archive"}).json["data"]
                    self.assertGreater(data["area_km2"], 0)
                    self.assertFalse(data["incomplete"])
                    self.assertAlmostEqual(sum(data["percent"].values()), 100, delta=0.02)
            network.assert_not_called()
            model.assert_not_called()

    def test_uttarkashi_uses_municipality_and_native_cells(self):
        with patch("requests.sessions.Session.request") as network:
            english = self.client.get("/api/map/selection?town=Uttarkashi&source=archive").json["data"]
            hindi = self.client.get("/api/map/selection",query_string={"town":"उत्तरकाशी","source":"archive"}).json["data"]
            self.assertEqual(english["geometry"], hindi["geometry"])
            self.assertEqual(english["geometry"]["type"], "Polygon")
            self.assertIn("NWDP", english["source"])
            response = self.client.get("/api/map/zones?town=Uttarkashi&source=archive").json["data"]
            self.assertEqual(response["cells"], 6)
            self.assertEqual(response["percent"]["High"], 100)
            self.assertEqual(response["area_km2"], 1.501)
            point = self.client.get("/api/map/zones?lat=30.735&lon=78.45&source=archive").json["data"]
            self.assertEqual(point, {"level":"High","class":5})
            network.assert_not_called()

    def test_regional_grid_rejects_non_centres_and_corrupt_files(self):
        self.assertEqual(zones.regional_classes([(78.45,30.735), (0,0)]), {})
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder) / "nasa-uttarakhand.npz"
            path.write_bytes(b"PK\x03\x04truncated")
            self.assertIsNone(zones.regional_grid(path))

    def test_town_fallback_samples_inside_boundary_and_preserves_missing_slopes(self):
        region = layers.Region(TOWN)
        def reply(url, params, timeout):
            xs = list(map(float,params["longitude"].split(",")))
            ys = list(map(float,params["latitude"].split(",")))
            self.assertEqual(len(xs),len(ys))
            self.assertGreater(len(xs),5)
            self.assertLessEqual(len(xs),100)
            self.assertTrue(all(layers.inside_town(TOWN,x,y) for x,y in zip(xs[::5],ys[::5])))
            data = [1500, None, 1510, 1500, 1500] * (len(xs)//5)
            response = MagicMock()
            response.json.return_value = {"elevation":data}
            return response
        with patch.object(layers,"rasterio",None), patch("layers.requests.get",side_effect=reply):
            result = layers.terrain(region)
            self.assertEqual(result["elevation"]["median"],1500)
            self.assertIsNone(result["slope"])
            self.assertIn("sample locations",result["source"])
        with patch("layers.requests.get") as http:
            http.return_value.json.return_value={"elevation":[]}
            self.assertIsNone(layers.town_dem(region))

    def test_exact_pin_does_not_call_geocoder(self):
        x,y = POINT["coordinates"]
        with patch("boundaries.requests.get") as http:
            result = self.client.get("/api/map/selection",query_string={"lat":y,"lon":x})
            self.assertEqual(result.get_json()["data"]["geometry"],POINT)
            http.assert_not_called()

    def test_bad_input(self):
        for q in ("lat=nan&lon=78","lat=91&lon=77","lat=30","town=&lat=30&lon=78"):
            self.assertEqual(self.client.get("/api/map/selection?"+q).status_code,422)

    def test_district_and_point_not_substituted(self):
        fake = [{"addresstype":kind,"address":{"state":"Uttarakhand"},
                 "geojson":g, "name":"Test"} for kind,g in [("district",TOWN),("town",POINT)]]
        with patch("boundaries.requests.get") as http, patch("boundaries.sbm_towns",return_value=[]):
            http.return_value.json.return_value=fake
            self.assertEqual(self.client.get("/api/map/selection?town=Test").status_code,422)

    def test_network_outage_does_not_become_an_unknown_town(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder, \
             patch.object(boundaries,"DATA",Path(folder)), \
             patch("boundaries.published_boundaries",side_effect=requests.ConnectionError()), patch("boundaries.from_osm",side_effect=requests.ConnectionError()), \
             patch("boundaries.sbm_towns",side_effect=requests.Timeout()):
            response = self.client.get("/api/map/selection?town=Test")
            self.assertEqual(response.status_code,503)
            self.assertIn("connect",response.json["error"])
            self.assertNotIn("data",response.json)

    def test_local_municipal_boundary_and_classification(self):
        feature = {"type":"Feature","geometry":TOWN,"properties":{"name":"Test","source":"Fixture"}}
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder, patch.object(boundaries,"DATA",Path(folder)), \
             patch("zones.grid",return_value=(78,31,.01,.01)), \
             patch("zones.regional_classes",side_effect=lambda ps:{p:3 for p in ps}), \
             patch("app.model.predict_proba") as model:
            (Path(folder)/"towns.geojson").write_text(json.dumps({"features":[feature]}))
            r = self.client.get("/api/map/zones?town=Test&source=archive").get_json()["data"]
            self.assertEqual(r["percent"]["Moderate"],100)
            self.assertEqual(r["cells"],4)
            self.assertFalse(r["high_detected"])
            model.assert_not_called()

    def test_sbm_name_and_state(self):
        feature = {"geometry":TOWN,"properties":{"ULB_Name":"Test (NPP)","state":"Uttarakhand"}}
        self.assertIsNotNone(boundaries.choose([feature],"test","SBM"))
        feature["properties"]["state"]="Punjab"
        self.assertIsNone(boundaries.choose([feature],"test","SBM"))

    def test_fractional_coverage(self):
        geom = {"type":"Polygon","coordinates":[ring(78,30.99,78.015,31)]}
        with patch("zones.grid",return_value=(78,31,.01,.01)), \
             patch("zones.samples",side_effect=lambda ps:{ps[0]:4}):
            result = zones.coverage(geom)
        self.assertEqual(result["cells"],2)
        self.assertAlmostEqual(result["percent"]["High"],66.67,places=2)
        self.assertAlmostEqual(result["percent"]["Unavailable"],33.33,places=2)
        self.assertTrue(result["incomplete"])

    def test_hole_and_multipolygon(self):
        hole = ring(78.425,30.705,78.435,30.715)
        other = ring(78.45,30.70,78.46,30.71)
        geom = {"type":"MultiPolygon","coordinates":[TOWN["coordinates"]+[hole],[other]]}
        with patch("zones.grid",return_value=(78,31,.01,.01)), patch("zones.samples",return_value={}):
            data = zones.coverage(geom)
        self.assertEqual(data["percent"]["Unavailable"],100)
        expected = zones.area(TOWN["coordinates"])-zones.ring_area(hole)+zones.ring_area(other)
        self.assertAlmostEqual(data["area_km2"],expected/1e6,places=3)
        self.assertFalse(layers.inside_town(geom,78.43,30.71))
        self.assertTrue(layers.inside_town(geom,78.455,30.705))
        self.assertFalse(layers.inside_town(geom,78.445,30.705))
        samples = rain.weather_locations(layers.Region(geom))
        self.assertTrue(samples and all(layers.inside_town(geom,*p) for p in samples))

    def test_class_order_and_nodata(self):
        pts = [(78,30),(78.2,30.2),(78.3,30.3)]
        with patch("zones.verify_grid"), patch("zones.requests.post") as http:
            http.return_value.json.return_value={"samples":[
                {"location":{"x":78.2,"y":30.2},"value":"5"},
                {"location":{"x":78,"y":30},"value":"NoData"}]}
            self.assertEqual(zones.remote_samples(pts),{pts[1]:5})

    def test_static_cache_reuses_cell_but_does_not_invent_other_values(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder, \
             patch.object(zones,"DATA",Path(folder)), \
             patch("zones.remote_samples",side_effect=lambda ps:{ps[0]:4}) as remote:
            self.assertEqual(zones.point_class(30.722,78.442)["level"],"High")
            remote.side_effect=requests.Timeout()
            self.assertEqual(zones.point_class(30.722,78.442)["class"],4)
            self.assertEqual(zones.point_class(30.8,78.51)["level"],"Unavailable")
            self.assertEqual(remote.call_count,2)

    def test_pin_and_ring_are_disjoint(self):
        r = layers.Region(POINT)
        self.assertEqual(int(r.inside.sum()),1)
        self.assertGreater(int(r.around.sum()),0)
        self.assertFalse((r.inside & r.around).any())
        values = np.zeros(r.size,dtype=float)
        slope = layers.local_slope(values,r.aff)
        self.assertEqual(r.stats(slope)["median"],0)
        values[r.inside] = np.nan
        self.assertIsNone(r.stats(layers.local_slope(values,r.aff)))
        self.assertEqual(r.stats(slope,outside=True)["median"],0)

    def test_slope_metric_units(self):
        r = layers.Region(POINT)
        # Eastward rise of ~26.6 m per pixel at this latitude is a 45 degree slope.
        z = np.tile(np.arange(r.cols)*26.6,(r.rows,1))
        self.assertAlmostEqual(r.stats(layers.local_slope(z,r.aff))["median"],45,delta=.2)

    def test_dem_fallback_is_labelled_and_no_fake_values(self):
        r = layers.Region(POINT)
        with patch("layers.requests.get") as http:
            http.return_value.json.return_value={"elevation":[1400,None,1410,1410,1410]}
            result=layers.point_dem(r)
            self.assertIsNone(result["slope"])
            self.assertIn("90 m",result["source"])
            self.assertEqual(result["elevation"]["median"],1400)
            http.return_value.json.return_value={"elevation":[None]*5}
            self.assertIsNone(layers.point_dem(r))

    def test_ndvi_uses_calibrated_clear_pixels(self):
        region=layers.Region(POINT)
        def asset(name):
            return {"href":"https://e84-earth-search-sentinel-data.s3.amazonaws.com/"+name+".tif",
                    "raster:bands":[{"scale":0.0001, "offset":-0.1}]}
        def scene(name):
            return {"assets":{k:asset(k) for k in ("red","nir","scl")},
                    "properties":{"datetime":"2026-01-01T00:00:00Z"},"id":name}
        with patch.object(layers,"rasterio",MagicMock()), patch("layers.requests.get") as http, \
             patch.object(region,"read",side_effect=[np.array([[float(v)]]) for v in (9,4,2000,4000)]):
            http.return_value.json.return_value={"features":[scene("cloud"),scene("clear")]}
            data=layers.sentinel(region)
            self.assertEqual(data["id"],"clear")
            self.assertEqual(data["ndvi"]["median"],0.5)
            self.assertEqual(json.loads(http.call_args.kwargs["params"]["intersects"]),POINT)

    def test_texture_percentages_and_mask(self):
        r=layers.Region(POINT)
        arrays=[np.array([[v]],dtype=float) for v in (250,400,-32768)]
        with patch.object(layers,"rasterio",MagicMock()), patch("layers.requests.get") as http, \
             patch.object(layers,"MemoryFile",MagicMock(),create=True), patch.object(r,"read",side_effect=arrays):
            http.return_value.content=b"II"
            soil=layers.soil_grids(r)
            self.assertEqual(soil["clay"]["median"],25)
            self.assertEqual(soil["sand"]["median"],40)
            self.assertIsNone(soil["silt"])

    def test_no_model_score_for_missing_input_or_classifier(self):
        sample = dict(location="Test",elevation=0,rainfall=0,ndvi=0,soil="clay")
        self.assertEqual(self.client.post("/predict",json=sample).status_code,400)
        with patch("app.model.predict_proba",side_effect=FileNotFoundError()), \
             patch.object(app.app.logger,"exception"):
            resp = self.client.post("/predict",json=dict(sample,slope=0))
            self.assertEqual(resp.status_code,503)
            self.assertNotIn("probability",resp.json)

    def test_zero_and_missing_rain(self):
        series={"rain":[0]*24,"showers":[0]*24}
        self.assertEqual(rain.rain_total(series,list(range(24))),0.0)
        series["rain"][5]=None
        self.assertIsNone(rain.rain_total(series,list(range(24))))
        self.assertIsNone(rain.rain_total(series,list(range(23))))

    def test_weather_window_and_forecast(self):
        end=datetime.now(rain.IST).replace(minute=0,second=0,microsecond=0,tzinfo=None)
        times=[(end+timedelta(hours=i)).isoformat() for i in range(-25,2)]
        with patch("rain.requests.get") as http:
            http.return_value.json.return_value={
                "longitude":78,"latitude":30,
                "hourly":{"rain":[1]*27,"showers":[0.5]*27,"time":times},
                "daily":{"rain_sum":[120],"showers_sum":[10],"time":[end.date().isoformat()]}}
            result=rain.weather(layers.Region(POINT))
            self.assertEqual(result["min"],36)
            self.assertEqual(result["forecast"][0]["min"],130)
            self.assertIsNone(result["forecast"][1]["min"])
            self.assertEqual(float(http.call_args.kwargs["params"]["latitude"]),POINT["coordinates"][1])

    def test_station_location_recency_and_observed_zero(self):
        row = {"rainfall_24h_mm":"0","station":"Demo","source":"Test","lat":"30.71",
               "lon":"78.43","end_utc":datetime.now(timezone.utc).isoformat()}
        with patch("rain.gauges",return_value=[row]):
            nearby=rain.stations(layers.Region(POINT))[0]
            self.assertFalse(nearby["coincident"])
            self.assertGreater(nearby["distance_m"],0)
            self.assertEqual(rain.stations(layers.Region(TOWN))[0]["mm"],0)
            row["end_utc"]=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
            self.assertEqual(rain.stations(layers.Region(POINT)),[])

    def test_imd_daily_station_window_and_coordinate_join(self):
        rain.imd_daily.cache_clear()
        self.addCleanup(rain.imd_daily.cache_clear)
        now = datetime.now(rain.IST)
        day = now.date() if (now.hour,now.minute)>=(8,30) else now.date()-timedelta(days=1)
        row = {"Date":day.isoformat(),"Latitude":"30.71","Longitude":"78.43",
               "Station_Name":"Fixture","Past_24_hrs_Rainfall":"11.7"}
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder, \
             patch("rain.requests.get") as http:
            http.return_value.json.return_value = [row,dict(row,Longitude="78.01"),dict(row,Latitude="")]
            result=rain.stations(layers.Region(TOWN))
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]["mm"],11.7)
            self.assertTrue(result[0]["end"].endswith("08:30 IST"))

    def test_legacy_forecast_keeps_pin(self):
        x,y = POINT["coordinates"]
        def check(region):
            self.assertEqual(region.geometry,POINT)
            return {"forecast":[]}
        with patch.dict(town_map.LAYERS,{"weather":check}),patch("app.model.predict_proba") as model:
            response=self.client.post("/predict_future", json={"location":"Somewhere","lat":y,"lon":x})
            self.assertEqual(response.status_code,200)
            model.assert_not_called()

    def test_unavailable_sources_no_defaults(self):
        def fail(r):
            raise requests.Timeout()
        with patch.dict(town_map.LAYERS,{"stations":lambda r:[],"vegetation":lambda r:None,"terrain":fail,"soil":fail}), \
             patch.object(app.app.logger,"warning"):
            data=self.client.get("/autofill_local?lat=30.7&lon=78.44").json
            for k in ("ndvi","soil","slope","rainfall","elevation"):
                self.assertIsNone(data[k])
            self.assertEqual(self.client.post("/predict",json=data).status_code,400)


if __name__ == "__main__":
    unittest.main()
