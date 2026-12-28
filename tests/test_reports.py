"""Report routing, online-only defaults, soil coverage and failure states."""
from datetime import datetime, timezone
import unittest
from unittest.mock import patch, MagicMock

import numpy as np
import requests

import app
import boundaries
import layers
import rain_model
import soil_texture
import town_map


class LocationReports(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        for cache in (boundaries.town, boundaries.published_boundaries, rain_model.online_reports):
            cache.cache_clear()
            self.addCleanup(cache.cache_clear)
        no_network = patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network"))
        self.network = no_network.start()
        self.addCleanup(no_network.stop)

    def test_online_town_and_archive_are_independent(self):
        area = boundaries.town("Uttarkashi", archive=True)
        # Distinct data for the network fixture makes a silent local fallback observable.
        with patch("boundaries.published_boundaries", return_value=[
            {"geometry":area[1], "properties":{"name":"Uttarkashi","source":"Fixture boundary"}}
        ]), patch("zones.remote_samples", side_effect=lambda cells:{p:3 for p in cells}) as remote:
            page = self.client.get("/risk?town=Uttarkashi&score=95")
            self.assertEqual(page.status_code, 200)
            self.assertIn("Fixture boundary",page.text)
            self.assertIn("0% of town area",page.text)
            self.assertIn("NASA · Online",page.text)
            self.assertNotIn("95%",page.text)
            self.assertIn('href="/readings?town=Uttarkashi"',page.text)
            saved = self.client.get("/risk?town=Uttarkashi&source=archive")
            self.assertIn("100% of town area",saved.text)
            self.assertIn("Saved map",saved.text)
            self.assertEqual(remote.call_count,1)
        self.network.assert_not_called()

    def test_known_mixed_town_renders_a_segment_per_class(self):
        page = self.client.get("/risk?town=Dehradun&source=archive")
        self.assertEqual(page.status_code,200)
        self.assertIn('id="risk-gauge"',page.text)
        self.assertIn("9.76%",page.text)
        self.assertIn('stroke-dasharray="9.76 100"',page.text)
        self.assertEqual(page.text.count('class="ring '),3)
        self.assertIn('/readings?town=Dehradun&amp;source=archive',page.text)
        self.network.assert_not_called()

    def test_point_scale_and_links_keep_original_coordinates(self):
        q = "lat=30.73500123&lon=78.45004321"
        with patch("zones.remote_samples",side_effect=lambda pixels:{pixels[0]:4}):
            page = self.client.get("/risk?"+q)
            self.assertEqual(page.status_code,200)
            self.assertIn('High susceptibility, 4 out of 5',page.text)
            self.assertEqual(page.text.count('class="ring high"'),4)
            self.assertNotIn('of town area',page.text)
            self.assertIn('href="/readings?lat=30.73500123&amp;lon=78.45004321"',page.text)
        details = self.client.get("/readings?"+q)
        self.assertIn('data-query="lat=30.73500123&amp;lon=78.45004321"',details.text)
        self.assertNotIn('id="risk-gauge"',details.text)
        self.assertIn("Check Risk",details.text)
        for texture in soil_texture.TEXTURES:
            self.assertIn("<span>"+texture+"</span>",details.text)

    def test_network_failure_never_turns_into_low_risk(self):
        with patch("zones.remote_samples",return_value={}), patch("zones.regional_classes") as saved:
            page = self.client.get("/risk?lat=30.735&lon=78.45")
            self.assertEqual(page.status_code,503)
            self.assertIn("Risk unavailable",page.text)
            self.assertIn("View saved map data",page.text)
            self.assertNotIn('id="risk-gauge"',page.text)
            saved.assert_not_called()
        for uri in ("/risk?lat=nan&lon=77","/readings?town=X&lat=30"):
            self.assertEqual(self.client.get(uri).status_code,422)
        self.assertEqual(self.client.get('/risk').status_code,302)

    def test_small_partial_share_is_never_rounded_to_zero_or_full(self):
        data = dict(zones={"features":[{"properties":{"level":name}} for name in ("High","Unavailable")]},
                    percent={"High":100,"Low":0,"Moderate":0,"Unavailable":0},incomplete=True,
                    area_km2=5, cells=3)
        result=town_map.gauge_for({"mode":"town"},data)
        self.assertEqual(result["value"],">99.99%")
        self.assertEqual(result["rows"][-1]["text"],"<0.01%")
        self.assertTrue(result["partial"])

    def test_all_pages_offer_the_same_theme_control(self):
        for path in ("/", "/analysis","/risk?town=Uttarkashi&source=archive", "/readings?lat=30&lon=78",
                     "/about","/contact","/model","/history","/demo","/result?location=x&risk=high&probability=85"):
            with self.subTest(path=path):
                page=self.client.get(path)
                self.assertEqual(page.status_code,200)
                self.assertIn('id="theme-toggle"',page.text)
                self.assertLess(page.text.index("theme.js"),page.text.index("map.css"))
                self.assertIn("report.css",page.text)

    def test_online_reports_filter_and_outage(self):
        attrs=dict(event_id=10,event_date=datetime(2015,3,4,tzinfo=timezone.utc).timestamp()*1000,
                   event_import_source="GLC",latitude=30,longitude=78,location_accuracy="5km",
                   landslide_trigger="continuous_rain")
        features=[dict(attributes=r) for r in (attrs,dict(attrs,event_id=11,location_accuracy="unknown"),
                  dict(attrs,event_id=12,landslide_trigger="earthquake"),dict(attrs,event_id=13,latitude=None))]
        with patch("rain_model.requests.get") as get:
            get.return_value.json.return_value={"features":features}
            data = self.client.get("/api/reports").json
            self.assertEqual(data["source"],"NASA COOLR")
            self.assertEqual(len(data["events"]),1)
            self.assertEqual(data["events"][0]["date"],"2015-03-04")
            self.assertEqual(data["events"][0]["accuracy"],5)
            rain_model.online_reports.cache_clear()
            get.side_effect=requests.Timeout()
            self.assertEqual(self.client.get("/api/reports").status_code,503)


class TextureTests(unittest.TestCase):
    def test_twelve_usda_classes(self):
        # Independent examples in percent, ordered sand / silt / clay.
        table={"Sand":(93,4,3),"Loamy sand":(83,12,5),"Sandy loam":(65,25,10),
               "Loam":(40,40,20),"Silt loam":(23,65,12),"Silt":(5,90,5),
               "Sandy clay loam":(55,20,25),"Clay loam":(33,35,32),
               "Silty clay loam":(10,55,35),"Sandy clay":(55,5,40),
               "Silty clay":(5,45,50),"Clay":(20,20,60)}
        self.assertEqual(set(table),set(soil_texture.TEXTURES))
        for name,triple in table.items():
            a,b,c=np.array(triple).reshape(3,1)*10
            result=soil_texture.textures(a,b,c,np.array([True]))
            self.assertEqual(result["types"],[dict(name=name,count=1,percent=100)])
        grid=np.array([(x,y,100-x-y) for x in range(101) for y in range(101-x)]).T*10
        result=soil_texture.textures(*grid,np.ones(grid.shape[1],dtype=bool))
        self.assertEqual(result["valid"],5151)

    def test_missing_inputs_and_area_mask(self):
        result=soil_texture.textures([400,930,400,400,400],[400,40,400,np.nan,400],
                                     [200,30,400,200,200],np.array([True,True,True,True,False]))
        self.assertEqual(result["samples"],4)
        self.assertEqual(result["valid"],2)
        self.assertEqual({r["name"]:r["percent"] for r in result["types"]},{"Sand":50,"Loam":50})

    def test_missing_band_keeps_other_readings_and_no_texture(self):
        r=layers.Region({"type":"Point","coordinates":[78.45,30.735]})
        with patch.object(layers,"rasterio",MagicMock()),patch("layers.soil_band",
              side_effect=[np.array([[200.]]),requests.Timeout(),np.array([[400.]])]):
            soil=layers.soil_grids(r)
            self.assertEqual(soil["clay"]["median"],20)
            self.assertEqual(soil["silt"]["median"],40)
            self.assertIsNone(soil["sand"])
            self.assertEqual(soil["texture"]["types"],[])

    def test_online_readings_use_coincident_data(self):
        with patch.object(layers,"rasterio",MagicMock()),patch("layers.soil_band",
              side_effect=[np.array([[200.]]),np.array([[400.]]),np.array([[400.]])]):
            data=app.app.test_client().get("/api/map/soil?lat=30.735&lon=78.45").json["data"]
            self.assertEqual(data["texture"]["types"][0]["name"],"Loam")


if __name__=="__main__":
    unittest.main()
