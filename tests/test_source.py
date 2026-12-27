"""Offline checks for source labels, request counts and failure recovery."""
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import requests
import elevation_route as route


@patch("elevation_route.requests.get")
class SourceTests(unittest.TestCase):
    def display(self, sources):
        coords = [route.Coordinate(0, i) for i in range(len(sources))]
        points = [route.ElevationPoint(0, i, 1, "test", s) for i, s in enumerate(sources)]
        output = io.StringIO()
        with redirect_stdout(output):
            route.display_results(coords, points)
        self.assertIn("FINAL ROUTE SUMMARY", output.getvalue())
        return output.getvalue()

    def test_one_request_for_fifty_points(self, get):
        get.return_value.json.return_value = dict(datakilde="dtm1",
            beskrivelse="vil vanligvis gi mest nøyaktige høyder for landområdene")
        output = self.display(["dtm1", " DTM1 "] * 25)
        self.assertEqual(output.count("dtm1 (Usually the most accurate source for land elevations)"), 50)
        get.assert_called_once_with("https://ws.geonorge.no/hoydedata/v1/datakilder/dtm1",
                                    timeout=5)

    def test_mixed_success_and_failure(self, get):
        def lookup(url, timeout):
            if url.endswith("/dtm1"):
                raise requests.Timeout()
            response = requests.Response()
            response.status_code = 200
            response._content = ('{"datakilde":"hoydekurver","beskrivelse":'
                                 '"interpolasjon av høydepunkter"}').encode()
            return response
        get.side_effect = lookup
        output = self.display(["dtm1", "hoydekurver"] * 10)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(output.splitlines().count("Source      : dtm1"), 10)
        self.assertEqual(output.count("hoydekurver (Interpolated elevation)"), 10)

    def test_timeout(self, get):
        get.side_effect = requests.Timeout()
        self.assertEqual(self.display(["dtm1"] * 50).splitlines().count("Source      : dtm1"), 50)
        get.assert_called_once()

    def test_http_error(self, get):
        get.return_value.raise_for_status.side_effect = requests.HTTPError()
        self.assertEqual(self.display(["dtm1"] * 2).splitlines().count("Source      : dtm1"), 2)
        get.assert_called_once()

    def test_bad_json(self, get):
        get.return_value.json.side_effect = ValueError()
        self.assertEqual(self.display(["dtm1"] * 2).splitlines().count("Source      : dtm1"), 2)
        get.assert_called_once()

    def test_bad_or_unrecognized_description(self, get):
        for data in [None, [], {}, {"datakilde": "wrong"}, {"datakilde": "dtm1"},
                     {"datakilde": "dtm1", "beskrivelse": "1 meter oppløsning"}]:
            get.reset_mock()
            get.return_value.json.return_value = data
            self.assertEqual(self.display(["dtm1"] * 2).splitlines().count("Source      : dtm1"), 2)
            get.assert_called_once()

    def test_unknown_source(self, get):
        self.assertEqual(self.display(["other"] * 2).splitlines().count("Source      : other"), 2)
        get.assert_not_called()

    def test_depth_warning(self, get):
        get.return_value.json.return_value = dict(datakilde="dybdekurver",
            beskrivelse="interpolasjon av høydepunkter")
        self.assertIn("must not be used for navigation", self.display(["dybdekurver"] * 2))

    def test_contour_margin(self, get):
        for name, kind, label in [("hoydekurver", "høydene", "elevation"),
                                  ("dybdekurver", "dybdene", "depth")]:
            get.return_value.json.return_value = dict(datakilde=name, beskrivelse=(
                f"Interpolasjon av data. I de fleste tilfeller vil {kind} ha en "
                "feilmargin på 0.1-3m, men det kan  potensielt være noen titalls "
                "meter feilmargin på enkelte steder."))
            output = self.display([name] * 2)
            self.assertEqual(output.count(
                f"Source      : {name} (Interpolated {label})\n"
                "Error margin: 0.1–3 m in most cases, potentially several tens of metres in some places"
            ), 2)

    def test_no_unreported_margin(self, get):
        for name, text, label in [
            ("dom1", "høyden for objekter", "Surface elevation, including buildings and bridges"),
            ("innsjohoyde", "høyeste regulerte vannstand", "Highest regulated water level for regulated lakes"),
            ("hoydekurver", "interpolasjon av data", "Interpolated elevation"),
        ]:
            get.return_value.json.return_value = dict(datakilde=name, beskrivelse=text)
            output = self.display([name] * 2)
            self.assertIn(f"Source      : {name} ({label})", output)
            self.assertNotIn("Error margin", output)
