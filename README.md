# Geonorge Elevation

Look up elevation and terrain in Norway, compare slopes between points, find out how difficult a slope is before getting there, or add elevations and distance markers to a GPX track. Both Python tools use the [Geonorge elevation service](https://ws.geonorge.no/hoydedata/v1/).

The grade calculation script (elevation_route.py) can be further enhanced for better accuracy. Use it as a casual general indicator only, not as a precise geological tool. The elevation data itself, however, should be accurate as it is supplied by geonorge and its accuracy depends on the reported source.

## Installation

Use Python 3.11 or newer. Extract the ZIP, keep both scripts in the same folder and open a terminal there. Install the two dependencies with the Python interpreter you plan to use.

```sh
python -m pip install -r requirements.txt
```

On Windows you can use `py` in place of `python`. On Linux you may need `python3` and a virtual environment.

## Check a point or compare a route

```sh
python elevation_route.py
```

Enter one point per line in decimal degrees, **latitude first**, separated from longitude by a comma or a space. Use a decimal point. Press Enter on a blank line to finish. You can enter up to 50 points.

One point gives you elevation, terrain and data source. With two or more points, the calculator also reports horizontal and 3D distances, elevation changes and grades. It connects consecutive points directly. Include bends and changes in slope for a better estimate.

The difficulty labels use absolute grade, so a steep descent and an equally steep climb get the same label. The labels do not account for footing or trail conditions.

## Output example:

python elevation_route.py
================================================================================
GEONORGE ELEVATION / ROUTE CALCULATOR
================================================================================

Enter coordinates as:
  latitude, longitude

Example:
  62.904684583447, 8.208578824997

Press Enter on an empty line when finished.

Enter first point (or Enter for result): 60.38393445636837, 5.358989514622318
Added point 1: 60.38393445636837, 5.358989514622318
Enter another point (or Enter for result): 60.38368391122715, 5.361043229093027
Added point 2: 60.38368391122715, 5.361043229093027
Enter another point (or Enter for result):

Requesting elevation data from Geonorge...

================================================================================
ELEVATION RESULTS
================================================================================

POINT 1
----------------------------------------
Coordinates : 60.38393446, 5.35898951
Elevation   : 61.52 m
Terrain     : None
Source      : dtm1

POINT 2
----------------------------------------
Coordinates : 60.38368391, 5.36104323
Elevation   : 68.44 m
Terrain     : Tettbebyggelse
Source      : dtm1

================================================================================
ROUTE SEGMENTS
================================================================================

POINT 1 -> POINT 2
----------------------------------------
Elevation change       : +6.92 m
Horizontal distance    : 116.2 m
3D distance            : 116.4 m
Cumulative 3D distance : 116.4 m
Grade                  : +5.95% (+3.41°)
Cumulative grade       : +5.95% (+3.41°)
Fitness                : Moderate

================================================================================
FINAL ROUTE SUMMARY
================================================================================
Total horizontal distance : 116.2 m
Total 3D distance         : 116.4 m
Total elevation change    : +6.92 m
Final grade               : +5.95% (+3.41°)
Final fitness             : Moderate
================================================================================

## Add elevations to a GPX track

```sh
python add_gpx_elevation.py hike.gpx hike_with_elevation.gpx
```

Use a single continuous track. The script processes trackpoints across all segments and tracks in file order, counting gaps as part of the distance. A GPX containing only routes or waypoints has no trackpoints to process.

The example creates two files. **Existing files at both output paths will be overwritten.** Choose fresh names and keep the original.

| File | Contents |
| --- | --- |
| `hike_with_elevation.gpx` | Original track with trackpoint elevations added or replaced, existing waypoints and new markers |
| `hike_with_elevation_waypoints.gpx` | Only the newly generated markers, for import into a separate map layer |

Numbered markers are interpolated every kilometre of cumulative 3D distance. Markers named `myr` indicate the first and last samples in each stretch classified as bog. An isolated bog sample gets one marker. The boundaries depend on how often the track was sampled. Terrain labels are not written to trackpoints.

The script requests up to 50 points at a time and waits 10 seconds between batches. A 1,000-point track takes 20 requests and 190 seconds of waiting, plus network time.

## Privacy

Both tools require internet access. They send coordinates to Geonorge over HTTPS. For GPX processing, every trackpoint location is sent. The GPX file itself stays on your computer. Output files, terminal output and error messages may reveal locations. Check them before sharing.

## Tests

From a repository checkout, run the following command after installing the dependencies.

```sh
python -m unittest discover -s tests -v
```

GitHub Actions runs the tests on Windows and Linux. The tests use synthetic points and simulated API responses. They check calculations, request formatting, batching and GPX output without contacting Geonorge.

## AI disclosure

The Python scripts, tests and GitHub Actions workflow were generated with OpenAI ChatGPT.

## License

This project is released under the [MIT License](LICENSE).
