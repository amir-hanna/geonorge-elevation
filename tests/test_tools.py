"""Offline checks using synthetic geometry and simulated Geonorge responses."""

import io
import json
import math
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import gpxpy
from gpxpy.gpx import GPXTrackPoint

import add_gpx_elevation as gpx
import elevation_route as route


def response(pairs):
    return {"punkter": [
        {"x": x, "y": y, "z": 10 * i, "terreng": "myr", "datakilde": "simulated"}
        for i, (x, y) in enumerate(pairs)
    ]}


class ToolTests(unittest.TestCase):
    def setUp(self):
        http = patch("requests.get")
        self.get = http.start()
        self.addCleanup(http.stop)
        self.out = io.StringIO()
        capture = redirect_stdout(self.out)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def test_formats(self):
        for value in ("0, 0", "0 0"):
            self.assertEqual(route.parse_coordinate(value), route.Coordinate(0, 0))

    def test_invalid_input(self):
        for value in ("91 0", "0 -181", "nan 0", "0", "0,0,0", "abc def"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                route.parse_coordinate(value)

    def test_interactive_single(self):
        self.get.return_value.json.return_value = response([(1, 0)])
        with patch("builtins.input", side_effect=["0 1", ""]):
            route.main()
        params = self.get.call_args.kwargs["params"]
        self.assertEqual((params["ost"], params["nord"]), (1, 0))
        self.assertIn("simulated", self.out.getvalue())

    def test_route(self):
        delta = math.degrees(100 / route.EARTH_RADIUS_METERS)
        coords = [route.Coordinate(0, x) for x in (0, delta, 0)]
        pairs = [[c.longitude, c.latitude] for c in coords]
        data = response(pairs)
        data["punkter"][-1]["z"] = 0
        self.get.return_value.json.return_value = data
        points = route.get_elevation_data(coords)
        params = self.get.call_args.kwargs["params"]
        self.assertEqual(json.loads(params["punkter"]), pairs)
        up, down = route.calculate_segments(coords, points)
        self.assertAlmostEqual(up.grade_percent, 10)
        self.assertAlmostEqual(down.grade_percent, -10)
        self.assertAlmostEqual(down.cumulative_distance_3d, 2 * math.hypot(100, 10))

    def test_request_limit(self):
        with self.assertRaises(ValueError):
            route.get_elevation_data([route.Coordinate(0, 0)] * 51)
        self.get.assert_not_called()

    def test_bad_response(self):
        for data in ({}, {"punkter": []}, {"punkter": [{"z": None}]}):
            with self.assertRaises(RuntimeError):
                route.convert_api_response(data)

    @patch("time.sleep")
    def test_batching(self, sleep):
        self.get.return_value.json.side_effect = [response([(0, 0)] * n) for n in (50, 1)]
        heights, terrain = gpx.get_geonorge_data([GPXTrackPoint(0, 0)] * 51)
        self.assertEqual(len(heights), 51)
        self.assertEqual(terrain, ["myr"] * 51)
        self.assertEqual(self.get.call_count, 2)
        sleep.assert_called_once_with(10)

    def test_incomplete_batch(self):
        self.get.return_value.json.return_value = response([(0, 0)])
        with self.assertRaises(RuntimeError):
            gpx.get_geonorge_data([GPXTrackPoint(0, 0)] * 2)

    def test_bog_boundaries(self):
        points = [GPXTrackPoint(0, i) for i in range(5)]
        marks = gpx.create_myr_waypoints(points, [" MYR ", "myr", "Myr", "forest", "myr"])
        self.assertEqual([m.longitude for m in marks], [0, 2, 4])

    def test_empty_track(self):
        with self.assertRaises(ValueError):
            gpx.get_trackpoints(gpxpy.gpx.GPX())

    def test_waypoint_filename_collision(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "trip.gpx"
            source = target.with_name("trip_waypoints.gpx")
            source.write_text("original")
            with self.assertRaisesRegex(ValueError, "overwrite"):
                gpx.process_gpx(source, target)
            self.assertEqual(source.read_text(), "original")
            self.get.assert_not_called()

    def test_gpx_command(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "input.gpx"
            target = Path(folder) / "out.gpx"
            end = math.degrees(2500 / route.EARTH_RADIUS_METERS)
            xml = ('<gpx version="1.1" creator="test"><wpt lat="0" lon="0"><name>old</name></wpt>'
                   '<trk><trkseg><trkpt lat="0" lon="0"><ele>99</ele></trkpt>'
                   f'<trkpt lat="0" lon="{end}"/></trkseg></trk></gpx>')
            source.write_text(xml)
            self.get.return_value.json.return_value = response([(0, 0), (end, 0)])
            with patch.object(sys, "argv", ["add_gpx_elevation.py", str(source), str(target)]):
                gpx.main()
            self.assertEqual(source.read_text(), xml)
            full = gpxpy.parse(target.read_text(encoding="utf-8"))
            marks = gpxpy.parse((Path(folder) / "out_waypoints.gpx").read_text(encoding="utf-8"))
            self.assertEqual([p.elevation for p in gpx.get_trackpoints(full)], [0, 10])
            names = ["1", "2", "myr", "myr"]
            self.assertEqual([p.name for p in full.waypoints], ["old"] + names)
            self.assertEqual([p.name for p in marks.waypoints], names)
            self.assertFalse(marks.tracks)
            self.assertAlmostEqual(marks.waypoints[0].longitude, end * 1000 / math.hypot(2500, 10))
