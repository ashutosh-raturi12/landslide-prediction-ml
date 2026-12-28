"""Offline checks for the regional catalogue, historical evaluation and website."""
from datetime import date, timedelta, datetime
import json
import unittest
from unittest.mock import patch

import numpy as np

import app
import rain
import rain_model as model
import train_rain as training


class RainRankingTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()

    def test_launcher_avoids_running_server(self):
        import socket
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1",0))
            occupied.listen()
            self.assertEqual(app.dashboard_port(occupied.getsockname()[1]),0)

    def test_reports_and_boundary_picker(self):
        events = self.client.get("/api/reports?source=archive").get_json()["events"]
        self.assertEqual(len(events), 114)
        self.assertEqual(len({r['id'] for r in events}), 114)
        self.assertTrue(all(0 <= r['accuracy'] <= 10 for r in events))
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('<option value="Uttarkashi">', page)
        self.assertIn('114 historical reports', page)
        self.assertNotIn('id="rain-panel"', page)
        report = self.client.get("/risk?town=Uttarkashi&source=archive").get_data(as_text=True)
        self.assertIn('id="rain-panel"', report)

    def test_public_data_only(self):
        for name in ("uttarakhand_glc.csv","era5_rain.csv.gz","rain_model.json"):
            with self.client.get("/data/"+name) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn("attachment", response.headers["Content-Disposition"])
        for name in ("rainfall.csv","imd_stations.csv","history.csv","rain_examples.json"):
            self.assertEqual(self.client.get("/data/"+name).status_code, 404)

    def test_live_totals_ignore_target_and_future_days(self):
        day = date(2025, 1, 4)
        dates = [(day+timedelta(days=n)).isoformat() for n in range(-7, 2)]
        series = dict(time=dates,rain_sum=[0,1,2,3,4,5,6,100,500],showers_sum=[1]*9)
        self.assertEqual(model.prior_days(series,day), [1,2,3,4,5,6,7])
        series["rain_sum"][4] = None
        self.assertIsNone(model.prior_days(series,day))
        series["rain_sum"][4] = 0
        dates.append(dates[5])
        self.assertIsNone(model.prior_days(series,day))

    def test_no_mixing_of_town_cells(self):
        sites = {0:{"week":[0,0,0,0,0,0,20]},1:{"week":[55,0,0,0,0,0,0]},2:{"week":None}}
        result = model.signal(sites,date(2025,1,2))
        self.assertEqual(result["week_mm"],{"min":20,"max":55})
        self.assertEqual(result["valid"],2)
        self.assertEqual(result["cells"],3)
        self.assertEqual(result["end"],"2025-01-01")
        self.assertIsNone(model.signal({0:{"week":None}},date(2025,1,2)))

    def test_weather_connects_live_data_to_rank(self):
        now = datetime(2025, 8, 20, 12)
        daily = {"time":[(now.date()+timedelta(days=i)).isoformat() for i in range(-7,7)],
                 "rain_sum":[1]*7+[400]*7,"showers_sum":[0]*14}
        hourly = {"time":[(now-timedelta(hours=i)).isoformat() for i in range(24)],
                  "rain":[1]*24, "showers":[0]*24}
        with patch.object(rain,"datetime",wraps=datetime) as clock, \
             patch.object(rain,"weather_locations",return_value=[(78,30)]), \
             patch.object(rain.requests,"get") as get:
            clock.now.return_value=now
            get.return_value.json.return_value=dict(daily=daily,hourly=hourly,longitude=78,latitude=30)
            data=rain.weather(None)
            self.assertEqual(get.call_args.kwargs["params"]["past_days"],7)
            self.assertEqual(data["max"],24)
            self.assertEqual(data["signal"]["week_mm"]["max"],7)
            self.assertEqual(data["forecast"][0]["max"],400)

    def test_api_and_invalid_inputs(self):
        for values in ([0]*6,[0]*8,[None]*7, [True]*7, ["1"]*7, [-1]*7, [1e308]*7, {}):
            response=self.client.post("/api/rain-rank", json={"rain":values})
            self.assertEqual(response.status_code,400)
        res=self.client.post("/api/rain-rank",json={"rain":[0]*7}).get_json()
        self.assertTrue(res["experimental"])
        self.assertEqual(res["rank"],0)
        self.assertNotIn("probability", res)
        self.assertGreater(model.rank_week([25]*7)["rank"],model.rank_week([2]*7)["rank"])

    def test_usable_views_and_gauge(self):
        for path in ("/","/model","/demo","/about","/contact","/history"):
            self.assertEqual(self.client.get(path).status_code,200)
        self.assertIn("62.3%",self.client.get("/model").get_data(as_text=True))
        gauge=self.client.get("/result?location=Joshimath&risk=high&probability=0.825").get_data(as_text=True)
        for token in ("Prediction Result","Joshimath","High","result-gauge",'stroke-dasharray="402.12"',
                      'stroke-dashoffset="70.37"','stroke="#ef4444"',"82%"):
            self.assertIn(token,gauge)

    def test_reference_and_test_days_are_reproducible(self):
        trained, cases = training.build()
        bundled = model.parameters()
        for key in ("quantiles", "one_day_quantiles", "coefficients"):
            np.testing.assert_allclose(trained[key],bundled[key],atol=1e-9)
        self.assertEqual(trained["evaluation"],bundled["evaluation"])
        self.assertEqual(len(cases), 45)
        self.assertEqual(cases, json.loads((model.DATA/"rain_examples.json").read_text(encoding="utf8")))
        self.assertTrue(all(c["day"] > trained["train_end"] for c in cases))
        sites, series, rows, keys = training.load_archive()
        self.assertEqual(len(keys),109)
        self.assertEqual(sum(len(v) for v in series.values()),149110)
        for c in cases:
            site = next(i for i,xy in sites.items() if xy==(c["lat"],c["lon"]))
            target=date.fromisoformat(c["day"])
            self.assertIn((site,target),keys)
            expected = [series[site][target-timedelta(days=n)] for n in range(7,0,-1)]
            self.assertEqual(c["rain"],expected)
            score = training.predictors(expected) @ np.asarray(bundled["coefficients"])
            self.assertEqual(model.rank_week(expected)["rank"],np.searchsorted(bundled["quantiles"],score))


if __name__ == "__main__":
    unittest.main()
