"""
Add Geonorge elevation data and waypoints to a GPX file.

Requires:
    python -m pip install requests gpxpy

Files:
    elevation_route.py
    add_gpx_elevation.py

Usage:
    python add_gpx_elevation.py input.gpx output.gpx

The input GPX is assumed to contain one contiguous track.

The script:

1. Reads all trackpoints using gpxpy.
2. Gets elevation and terrain from Geonorge through elevation_route.py.
3. Sends a maximum of 50 points per API request.
4. Waits between API requests.
5. Adds only elevation (<ele>) to the GPX trackpoints.
6. Does NOT add terrain data to the GPX.
7. Adds a waypoint every 1 km of accumulated 3D distance.
8. Names those waypoints:
       1
       2
       3
       ...
9. Adds "myr" waypoints at the first and last point of every
   contiguous section where terrain is "myr".
10. Saves the result as a new GPX and saves the generated waypoints
    also separately as <output stem>_waypoints.gpx.

Generated waypoints contain only:

    <wpt lat="..." lon="...">
        <name>...</name>
    </wpt>
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import gpxpy
import gpxpy.gpx
import requests

import elevation_route


# ============================================================================
# CONFIGURATION
# ============================================================================

# Geonorge maximum for the multiple-point API.
MAX_POINTS_PER_REQUEST = elevation_route.MAX_MULTIPLE_POINTS

# Deliberately generous delay between API requests.
API_DELAY_SECONDS = 10.0

# Create a waypoint every 1 km of accumulated 3D distance.
WAYPOINT_INTERVAL_METERS = 1000.0

# ============================================================================
# GPX
# ============================================================================

def load_gpx(
    filename: Path,
) -> gpxpy.gpx.GPX:
    """Load a GPX file."""

    with filename.open(
        "r",
        encoding="utf-8",
    ) as file:
        return gpxpy.parse(file)


def get_trackpoints(
    gpx: gpxpy.gpx.GPX,
) -> list[gpxpy.gpx.GPXTrackPoint]:
    """
    Return all trackpoints in route order.

    The GPX is assumed to contain one contiguous track.
    """

    trackpoints = []

    for track in gpx.tracks:
        for segment in track.segments:
            trackpoints.extend(segment.points)

    if not trackpoints:
        raise ValueError(
            "The GPX file contains no trackpoints."
        )

    return trackpoints


# ============================================================================
# GEONORGE
# ============================================================================

def get_geonorge_data(
    trackpoints: list[gpxpy.gpx.GPXTrackPoint],
) -> tuple[list[float], list[str]]:
    """
    Retrieve elevation and terrain from Geonorge.

    Returns two lists corresponding to the trackpoints:

        elevations[i]
        terrains[i]

    Terrain is kept only in memory and is NOT added to the GPX.
    """

    coordinates = [
        elevation_route.Coordinate(
            latitude=point.latitude,
            longitude=point.longitude,
        )
        for point in trackpoints
    ]

    total_points = len(coordinates)

    elevations: list[float] = []
    terrains: list[str] = []

    # Split into API-sized batches.
    batches = [
        coordinates[
            index:index + MAX_POINTS_PER_REQUEST
        ]
        for index in range(
            0,
            total_points,
            MAX_POINTS_PER_REQUEST,
        )
    ]

    print(
        f"Track points: {total_points}"
    )

    print(
        f"API requests: {len(batches)}"
    )

    print(
        f"Points per request: "
        f"maximum {MAX_POINTS_PER_REQUEST}"
    )

    print(
        f"Delay between requests: "
        f"{API_DELAY_SECONDS:.1f} seconds"
    )

    print()

    for batch_number, batch in enumerate(
        batches,
        start=1,
    ):

        first_point = (
            (batch_number - 1)
            * MAX_POINTS_PER_REQUEST
            + 1
        )

        last_point = min(
            batch_number
            * MAX_POINTS_PER_REQUEST,
            total_points,
        )

        print(
            f"Request {batch_number}/{len(batches)} "
            f"({first_point}-{last_point})..."
        )

        if len(batch) == 1:

            data = (
                elevation_route.request_single_point(
                    batch[0]
                )
            )

        else:

            data = (
                elevation_route.request_multiple_points(
                    batch
                )
            )

        results = (
            elevation_route.convert_api_response(
                data
            )
        )

        if len(results) != len(batch):
            raise RuntimeError(
                "Geonorge returned "
                f"{len(results)} points, "
                f"but {len(batch)} were requested."
            )

        for result in results:

            elevations.append(
                result.elevation
            )

            terrains.append(
                result.terrain
            )

        # Wait between requests, but not after the last one.
        if batch_number < len(batches):

            print(
                f"Waiting {API_DELAY_SECONDS:.1f} "
                "seconds..."
            )

            time.sleep(
                API_DELAY_SECONDS
            )

    return elevations, terrains


# ============================================================================
# ELEVATION
# ============================================================================

def add_elevation_to_gpx(
    trackpoints: list[gpxpy.gpx.GPXTrackPoint],
    elevations: list[float],
) -> None:
    """
    Add elevation to the GPX trackpoints.

    Terrain is deliberately not added.
    """

    if len(trackpoints) != len(elevations):
        raise RuntimeError(
            "Trackpoint/elevation counts do not match."
        )

    for point, elevation in zip(
        trackpoints,
        elevations,
    ):
        point.elevation = elevation


# ============================================================================
# DISTANCE
# ============================================================================

def calculate_3d_distance(
    point1: gpxpy.gpx.GPXTrackPoint,
    point2: gpxpy.gpx.GPXTrackPoint,
) -> float:
    """
    Calculate 3D distance using the functions from
    elevation_route.py.
    """

    coordinate1 = elevation_route.Coordinate(
        latitude=point1.latitude,
        longitude=point1.longitude,
    )

    coordinate2 = elevation_route.Coordinate(
        latitude=point2.latitude,
        longitude=point2.longitude,
    )

    horizontal_distance = (
        elevation_route.haversine_distance(
            coordinate1,
            coordinate2,
        )
    )

    elevation_change = (
        (point2.elevation or 0.0)
        -
        (point1.elevation or 0.0)
    )

    return elevation_route.calculate_3d_distance(
        horizontal_distance,
        elevation_change,
    )


def calculate_total_3d_distance(
    trackpoints: list[gpxpy.gpx.GPXTrackPoint],
) -> float:
    """Calculate the total 3D track distance."""

    total = 0.0

    for index in range(
        1,
        len(trackpoints),
    ):
        total += calculate_3d_distance(
            trackpoints[index - 1],
            trackpoints[index],
        )

    return total


# ============================================================================
# COORDINATE INTERPOLATION
# ============================================================================

def interpolate_coordinate(
    point1: gpxpy.gpx.GPXTrackPoint,
    point2: gpxpy.gpx.GPXTrackPoint,
    fraction: float,
) -> tuple[float, float]:
    """
    Interpolate latitude and longitude between two trackpoints.

    fraction:
        0.0 = point1
        1.0 = point2
    """

    latitude = (
        point1.latitude
        +
        (
            point2.latitude
            - point1.latitude
        )
        * fraction
    )

    longitude = (
        point1.longitude
        +
        (
            point2.longitude
            - point1.longitude
        )
        * fraction
    )

    return latitude, longitude


# ============================================================================
# KILOMETER WAYPOINTS
# ============================================================================

def create_kilometer_waypoints(
    trackpoints: list[gpxpy.gpx.GPXTrackPoint],
) -> list[gpxpy.gpx.GPXWaypoint]:
    """
    Create a waypoint every 1 km of accumulated 3D distance.

    If a kilometer boundary falls inside a track segment, the
    waypoint is interpolated to that position.
    """

    waypoints = []

    if len(trackpoints) < 2:
        return waypoints

    cumulative_distance = 0.0
    next_waypoint_distance = WAYPOINT_INTERVAL_METERS
    kilometer_number = 1

    for index in range(
        1,
        len(trackpoints),
    ):

        point1 = trackpoints[index - 1]
        point2 = trackpoints[index]

        segment_distance = calculate_3d_distance(
            point1,
            point2,
        )

        if segment_distance <= 0:
            continue

        segment_start = cumulative_distance
        segment_end = (
            cumulative_distance
            + segment_distance
        )

        # Handle every kilometer boundary within this segment.
        while (
            next_waypoint_distance
            <= segment_end
        ):

            distance_into_segment = (
                next_waypoint_distance
                - segment_start
            )

            fraction = (
                distance_into_segment
                / segment_distance
            )

            latitude, longitude = (
                interpolate_coordinate(
                    point1,
                    point2,
                    fraction,
                )
            )

            waypoints.append(
                gpxpy.gpx.GPXWaypoint(
                    latitude=latitude,
                    longitude=longitude,
                    name=f"{kilometer_number}",
                )
            )

            kilometer_number += 1

            next_waypoint_distance += (
                WAYPOINT_INTERVAL_METERS
            )

        cumulative_distance = segment_end

    return waypoints


# ============================================================================
# MYR WAYPOINTS
# ============================================================================

def create_myr_waypoints(
    trackpoints: list[gpxpy.gpx.GPXTrackPoint],
    terrains: list[str],
) -> list[gpxpy.gpx.GPXWaypoint]:
    """
    Create "myr" waypoints at the first and last point of every
    contiguous myr section.

    Terrain is supplied separately from the GPX trackpoints and
    is not written to the GPX.

    Example:

        forest
        myr       -> waypoint
        myr
        myr       -> waypoint
        forest

    A one-point myr section gets only one waypoint.
    """

    if len(trackpoints) != len(terrains):
        raise RuntimeError(
            "Trackpoint/terrain counts do not match."
        )

    waypoints = []

    index = 0

    while index < len(trackpoints):

        terrain = terrains[index].strip().lower()

        if terrain != "myr":
            index += 1
            continue

        # ------------------------------------------------------------
        # Start of a contiguous myr section.
        # ------------------------------------------------------------

        start_index = index

        while (
            index + 1 < len(trackpoints)
            and terrains[index + 1]
            .strip()
            .lower()
            == "myr"
        ):
            index += 1

        end_index = index

        # ------------------------------------------------------------
        # First myr point.
        # ------------------------------------------------------------

        start_point = trackpoints[start_index]

        waypoints.append(
            gpxpy.gpx.GPXWaypoint(
                latitude=start_point.latitude,
                longitude=start_point.longitude,
                name="myr",
            )
        )

        # ------------------------------------------------------------
        # Last myr point.
        #
        # Don't add it twice if the section contains only one point.
        # ------------------------------------------------------------

        if end_index != start_index:

            end_point = trackpoints[end_index]

            waypoints.append(
                gpxpy.gpx.GPXWaypoint(
                    latitude=end_point.latitude,
                    longitude=end_point.longitude,
                    name="myr",
                )
            )

        index += 1

    return waypoints


# ============================================================================
# MAIN PROCESSING
# ============================================================================

def process_gpx(
    input_file: Path,
    output_file: Path,
) -> None:

    waypoint_file = output_file.with_name(
        f"{output_file.stem}_waypoints.gpx"
    )

    if input_file.resolve() in (output_file.resolve(), waypoint_file.resolve()):
        raise ValueError("Neither output file may overwrite the input GPX.")

    print("=" * 70)
    print("GPX ELEVATION / WAYPOINT PROCESSOR")
    print("=" * 70)
    print()

    print(
        f"Input : {input_file}"
    )

    print(
        f"Output: {output_file}"
    )

    print(
        f"Waypoints: {waypoint_file}"
    )

    print()

    # ------------------------------------------------------------------------
    # Read GPX.
    # ------------------------------------------------------------------------

    print("Reading GPX...")

    gpx = load_gpx(
        input_file
    )

    trackpoints = get_trackpoints(
        gpx
    )

    # ------------------------------------------------------------------------
    # Get elevation and terrain.
    #
    # Terrain remains in the separate `terrains` list.
    # ------------------------------------------------------------------------

    print()
    print(
        "Retrieving elevation and terrain from Geonorge..."
    )
    print()

    elevations, terrains = (
        get_geonorge_data(
            trackpoints
        )
    )

    # ------------------------------------------------------------------------
    # Add elevation to GPX.
    # ------------------------------------------------------------------------

    print()
    print("Adding elevation to trackpoints...")

    add_elevation_to_gpx(
        trackpoints,
        elevations,
    )

    # ------------------------------------------------------------------------
    # Total 3D distance.
    # ------------------------------------------------------------------------

    total_distance = (
        calculate_total_3d_distance(
            trackpoints
        )
    )

    print()
    print(
        f"Total 3D distance: "
        f"{total_distance / 1000:.3f} km"
    )

    # ------------------------------------------------------------------------
    # Kilometer waypoints.
    # ------------------------------------------------------------------------

    print()
    print(
        "Creating kilometer waypoints..."
    )

    kilometer_waypoints = (
        create_kilometer_waypoints(
            trackpoints
        )
    )

    print(
        f"Created {len(kilometer_waypoints)} "
        "kilometer waypoints."
    )

    # ------------------------------------------------------------------------
    # Myr waypoints.
    # ------------------------------------------------------------------------

    print()
    print(
        "Finding contiguous myr sections..."
    )

    myr_waypoints = (
        create_myr_waypoints(
            trackpoints,
            terrains,
        )
    )

    print(
        f"Created {len(myr_waypoints)} "
        "myr waypoints."
    )

    # ------------------------------------------------------------------------
    # Add waypoints.
    # ------------------------------------------------------------------------

    gpx.waypoints.extend(
        kilometer_waypoints
    )

    gpx.waypoints.extend(
        myr_waypoints
    )

    waypoint_gpx = gpxpy.gpx.GPX()
    waypoint_gpx.waypoints.extend(
        kilometer_waypoints
    )
    waypoint_gpx.waypoints.extend(
        myr_waypoints
    )

    # ------------------------------------------------------------------------
    # Save.
    # ------------------------------------------------------------------------

    print()
    print("Saving output GPX...")

    with output_file.open(
        "w",
        encoding="utf-8",
    ) as file:

        file.write(
            gpx.to_xml()
        )

    with waypoint_file.open(
        "w",
        encoding="utf-8",
    ) as file:

        file.write(
            waypoint_gpx.to_xml()
        )

    # ------------------------------------------------------------------------
    # Summary.
    # ------------------------------------------------------------------------

    print()
    print("=" * 70)
    print("DONE")
    print("=" * 70)

    print(
        f"Track points        : {len(trackpoints)}"
    )

    print(
        f"Total 3D distance   : "
        f"{total_distance / 1000:.3f} km"
    )

    print(
        f"Kilometer waypoints : "
        f"{len(kilometer_waypoints)}"
    )

    print(
        f"Myr waypoints       : "
        f"{len(myr_waypoints)}"
    )

    print(
        f"Total new waypoints : "
        f"{len(kilometer_waypoints) + len(myr_waypoints)}"
    )

    print()
    print(
        f"Saved to:\n{output_file}"
    )

    print(
        f"Saved waypoints to:\n{waypoint_file}"
    )

    print("=" * 70)


# ============================================================================
# COMMAND LINE
# ============================================================================

def main() -> None:

    if len(sys.argv) != 3:

        print(
            "Usage:"
        )

        print(
            f"  python {Path(sys.argv[0]).name} "
            "input.gpx output.gpx"
        )

        print()
        print(
            "Example:"
        )

        print(
            f"  python {Path(sys.argv[0]).name} "
            "hike.gpx hike_with_elevation.gpx"
        )

        sys.exit(1)

    input_file = Path(
        sys.argv[1]
    )

    output_file = Path(
        sys.argv[2]
    )

    if not input_file.is_file():

        print(
            f"ERROR: Input file does not exist:\n"
            f"{input_file}"
        )

        sys.exit(1)

    if input_file.resolve() == output_file.resolve():

        print(
            "ERROR: Input and output files must be different."
        )

        sys.exit(1)

    try:

        process_gpx(
            input_file,
            output_file,
        )

    except requests.RequestException as exc:

        print()
        print(
            "ERROR: Geonorge API request failed:"
        )
        print(exc)

        sys.exit(1)

    except (
        gpxpy.gpx.GPXException,
        RuntimeError,
        ValueError,
    ) as exc:

        print()
        print("ERROR:")
        print(exc)

        sys.exit(1)


if __name__ == "__main__":
    main()
