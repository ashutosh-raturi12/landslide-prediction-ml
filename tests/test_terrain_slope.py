import unittest
from unittest.mock import MagicMock, patch

import app as landslide_app


class TerrainSlopeAnalysisTests(unittest.TestCase):
    def test_high_risk_prediction_does_not_send_http_requests(self):
        client = landslide_app.app.test_client()
        with (
            patch.object(landslide_app.model, "predict_proba", return_value=[[0.01, 0.99]]),
            patch("requests.sessions.Session.request") as outgoing,
        ):
            response = client.post("/predict", json={
                "rainfall": 100,
                "elevation": 1,
                "slope": 15,
                "ndvi": 0.4,
                "soil": "mixed",
                "location": "Test",
            })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])
        self.assertEqual(response.get_json()["risk"], "High")
        outgoing.assert_not_called()

    def test_exact_point_vs_surrounding_area_slope(self):
        grid = [
            [10, 10, 10, 10, 10],
            [10, 10, 15, 15, 10],
            [10, 15, 30, 20, 10],
            [10, 15, 25, 18, 10],
            [10, 10, 12, 10, 10],
        ]

        slope_summary = landslide_app.calculate_slope_statistics(grid, cell_size_m=100.0)

        self.assertGreater(slope_summary["mean_slope_deg"], 0.0)
        self.assertGreater(slope_summary["p95_slope_deg"], slope_summary["median_slope_deg"])
        self.assertNotEqual(slope_summary["representative_slope_deg"], 0.0)

    def test_flat_terrain_has_zero_slope(self):
        flat_grid = [[10 for _ in range(5)] for _ in range(5)]
        summary = landslide_app.calculate_slope_statistics(flat_grid, cell_size_m=100.0)

        self.assertEqual(summary["mean_slope_deg"], 0.0)
        self.assertEqual(summary["median_slope_deg"], 0.0)
        self.assertEqual(summary["p95_slope_deg"], 0.0)
        self.assertEqual(summary["high_slope_area_pct"], 0.0)

    def test_mountainous_terrain_has_nonzero_area_slope(self):
        mountain_grid = [
            [100, 120, 160, 180, 160],
            [110, 150, 220, 240, 180],
            [120, 180, 280, 260, 200],
            [110, 160, 230, 210, 170],
            [90, 120, 170, 150, 120],
        ]

        summary = landslide_app.calculate_slope_statistics(mountain_grid, cell_size_m=100.0)

        self.assertGreater(summary["mean_slope_deg"], 10.0)
        self.assertGreater(summary["max_slope_deg"], 30.0)
        self.assertGreater(summary["representative_slope_deg"], 0.0)

    def test_different_slopes_within_one_buffer_are_aggregated(self):
        grid = [
            [10, 10, 10, 10, 10, 10, 10],
            [10, 10, 10, 10, 10, 10, 10],
            [10, 10, 20, 45, 65, 10, 10],
            [10, 10, 25, 60, 80, 10, 10],
            [10, 10, 35, 70, 90, 10, 10],
            [10, 10, 10, 10, 10, 10, 10],
            [10, 10, 10, 10, 10, 10, 10],
        ]

        summary = landslide_app.calculate_slope_statistics(grid, cell_size_m=100.0)

        self.assertGreater(summary["p95_slope_deg"], summary["median_slope_deg"])
        self.assertGreater(summary["max_slope_deg"], 0.0)

    def test_missing_dem_data_returns_safe_summary(self):
        summary = landslide_app.calculate_slope_statistics([], cell_size_m=100.0)

        self.assertFalse(summary["has_valid_dem"])
        self.assertEqual(summary["representative_slope_deg"], 0.0)
        self.assertEqual(summary["high_slope_area_pct"], 0.0)

    def test_api_failure_is_handled_gracefully(self):
        with patch("app.requests.get", side_effect=RuntimeError("network down")):
            result = landslide_app.analyze_surrounding_terrain(30.3165, 78.0322)

        self.assertFalse(result["success"])
        self.assertIn("error", result)
        self.assertIn("DEM", result["error"])

    def test_calculate_slope_statistics_accepts_numpy_arrays(self):
        grid = landslide_app.np.array([
            [10, 10, 10, 10, 10, 10, 10, 10, 10],
            [10, 10, 10, 10, 10, 10, 10, 10, 10],
            [10, 10, 12, 15, 18, 15, 12, 10, 10],
            [10, 10, 14, 20, 22, 20, 14, 10, 10],
            [10, 10, 16, 24, 30, 24, 16, 10, 10],
            [10, 10, 14, 20, 22, 20, 14, 10, 10],
            [10, 10, 12, 15, 18, 15, 12, 10, 10],
            [10, 10, 10, 10, 10, 10, 10, 10, 10],
            [10, 10, 10, 10, 10, 10, 10, 10, 10],
        ])

        summary = landslide_app.calculate_slope_statistics(grid, cell_size_m=100.0)

        self.assertTrue(summary["has_valid_dem"])
        self.assertGreater(summary["mean_slope_deg"], 0.0)

    def test_invalid_coordinates_are_rejected(self):
        with self.assertRaises(ValueError):
            landslide_app.validate_lat_lon(91.0, 180.1)

    def test_outlier_slope_values_do_not_dominate_representative_slope(self):
        grid = [
            [10, 10, 10, 10, 10, 10, 10],
            [10, 10, 10, 10, 10, 10, 10],
            [10, 10, 10, 10, 10, 10, 10],
            [10, 10, 10, 25, 28, 10, 10],
            [10, 10, 10, 30, 80, 10, 10],
            [10, 10, 10, 10, 10, 10, 10],
            [10, 10, 10, 10, 10, 10, 10],
        ]

        summary = landslide_app.calculate_slope_statistics(grid, cell_size_m=100.0)

        self.assertLess(summary["representative_slope_deg"], summary["max_slope_deg"])
        self.assertLess(summary["representative_slope_deg"], 35.0)

    def test_insufficient_terrain_data_is_reported(self):
        result = landslide_app.analyze_surrounding_terrain(30.3165, 78.0322, radius_m=10, grid_spacing_m=50)
        self.assertFalse(result["success"])
        self.assertIn("insufficient", result["error"].lower())

    def test_predict_requires_all_prediction_fields(self):
        client = landslide_app.app.test_client()
        response = client.post("/predict", json={"rainfall": 100, "slope": 15})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()["success"])
        self.assertIn("required", response.get_json()["error"].lower())

    def test_download_history_returns_404_when_no_history_file_exists(self):
        client = landslide_app.app.test_client()
        with patch("app.os.path.exists", return_value=False):
            response = client.get("/download_history")

        self.assertEqual(response.status_code, 404)
        self.assertIn("history", response.get_data(as_text=True).lower())

    def test_result_page_renders_prediction_summary(self):
        client = landslide_app.app.test_client()
        response = client.get("/result?location=Joshimath&risk=High&probability=82.5")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Prediction Result", response.get_data(as_text=True))
        self.assertIn("Joshimath", response.get_data(as_text=True))
        self.assertIn("High", response.get_data(as_text=True))
        self.assertIn("result-gauge", response.get_data(as_text=True))
        self.assertIn('stroke-dasharray="402.12"', response.get_data(as_text=True))
        self.assertIn('stroke-dashoffset="70.37"', response.get_data(as_text=True))
        self.assertIn('stroke="#ef4444"', response.get_data(as_text=True))
        self.assertIn("82%", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
