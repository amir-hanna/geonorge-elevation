"""
Geonorge Elevation / Route Calculator

Features:
    - Enter one or more latitude/longitude points.
    - Retrieves elevation from the Geonorge API.
    - Uses the single-point API for one point.
    - Uses the multi-point API for multiple points.
    - Calculates 3D distance including elevation.
    - Calculates segment grade.
    - Calculates cumulative grade from the first point to each point.
    - Calculates final route grade from first point to last point.
    - Rates each segment by absolute grade.
    - Rates the full route by distance-weighted mean absolute grade.

Coordinate input format:
    latitude, longitude
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

import requests


# ============================================================================
# CONFIGURATION
# ============================================================================

API_BASE_URL = "https://ws.geonorge.no/hoydedata/v1/punkt"

COORDINATE_SYSTEM = 4326

REQUEST_TIMEOUT = 30

MAX_MULTIPLE_POINTS = 50

# Mean Earth radius in meters.
EARTH_RADIUS_METERS = 6_371_000.0


# Fitness thresholds are based on the absolute value of segment grade.
#
#   < 5%   = Easy
#   < 10%  = Moderate
#   < 15%  = Difficult
#   >= 15% = Very Difficult
#
# Change these values if you want different categories.
FITNESS_THRESHOLDS = {
    "easy": 5.0,
    "moderate": 10.0,
    "difficult": 15.0,
}


# ============================================================================
# DATA MODELS
# ============================================================================

@dataclass
class Coordinate:
    """Latitude/longitude coordinate."""

    latitude: float
    longitude: float
    masked_latitude: str = field(default="**.********", compare=False)
    masked_longitude: str = field(default="**.********", compare=False)


@dataclass
class ElevationPoint:
    """Elevation information returned by Geonorge."""

    latitude: float
    longitude: float
    elevation: float
    terrain: str
    source: str


@dataclass
class Segment:
    """
    Route segment between two successive points.

    Example:
        Point 1 -> Point 2
    """

    # Horizontal/geographic distance between the two points.
    horizontal_distance: float

    # 3D distance including elevation change.
    distance_3d: float

    # Difference in elevation.
    elevation_change: float

    # Grade for this individual segment.
    grade_degrees: float
    grade_percent: float

    # Total horizontal distance from Point 1 to current point.
    cumulative_horizontal_distance: float

    # Total 3D distance from Point 1 to current point.
    cumulative_distance_3d: float

    # Grade from Point 1 to current point, using all intervening
    # horizontal segment distances.
    cumulative_grade_degrees: float
    cumulative_grade_percent: float

    # Difficulty of this individual segment.
    fitness: str


# ============================================================================
# INPUT
# ============================================================================

def mask_coordinate(value: str) -> str:
    """Keep up to two fractional digits from the validated input, including zeros."""
    mantissa = value.lower().partition("e")[0]
    fraction = mantissa.partition(".")[2].replace("_", "")
    return "**." + fraction[-2:].rjust(8, "*")


def parse_coordinate(value: str) -> Coordinate:
    """
    Parse latitude and longitude separated by a comma or whitespace.
    """

    value = value.strip()

    if "," in value:
        parts = [part.strip() for part in value.split(",")]
    else:
        parts = value.split()

    if len(parts) != 2:
        raise ValueError(
            "Please enter exactly two values: latitude, longitude"
        )

    try:
        latitude = float(parts[0])
        longitude = float(parts[1])
    except ValueError as exc:
        raise ValueError(
            "Latitude and longitude must be numbers."
        ) from exc

    if not -90 <= latitude <= 90:
        raise ValueError(
            "Latitude must be between -90 and 90."
        )

    if not -180 <= longitude <= 180:
        raise ValueError(
            "Longitude must be between -180 and 180."
        )

    return Coordinate(
        latitude=latitude,
        longitude=longitude,
        masked_latitude=mask_coordinate(parts[0]),
        masked_longitude=mask_coordinate(parts[1]),
    )


def get_coordinates_from_user() -> list[Coordinate]:
    """
    Ask the user for coordinates until Enter is pressed on an empty line.
    """

    points: list[Coordinate] = []

    print("Enter coordinates as:")
    print("  latitude, longitude (decimal degrees)")
    print()
    print("Press Enter on an empty line when finished.")
    print()

    while True:

        if points:
            prompt = "Enter another point"
        else:
            prompt = "Enter first point"

        value = input(
            f"{prompt} (or Enter for result): "
        ).strip()

        if not value:

            if points:
                break

            print("Please enter at least one point.")
            continue

        try:
            coordinate = parse_coordinate(value)

            if len(points) >= MAX_MULTIPLE_POINTS:
                print(
                    f"A maximum of {MAX_MULTIPLE_POINTS} points "
                    "can be submitted."
                )
                break

            points.append(coordinate)

            print(
                f"Added point {len(points)}: "
                f"{coordinate.masked_latitude}, "
                f"{coordinate.masked_longitude}"
            )

        except ValueError as exc:
            print(f"Invalid coordinate: {exc}")

    return points


# ============================================================================
# GEONORGE API
# ============================================================================

def request_single_point(
    coordinate: Coordinate,
) -> dict[str, Any]:
    """
    Request elevation for one point.

    API format:

        /punkt
        ?koordsys=4326
        &nord=Latitude
        &ost=Longitude
        &geojson=false
    """

    params = {
        "koordsys": COORDINATE_SYSTEM,
        "nord": coordinate.latitude,
        "ost": coordinate.longitude,
        "geojson": "false",
    }

    response = requests.get(
        API_BASE_URL,
        params=params,
        timeout=REQUEST_TIMEOUT,
    )

    response.raise_for_status()

    return response.json()


def request_multiple_points(
    coordinates: list[Coordinate],
) -> dict[str, Any]:
    """
    Request elevation for multiple points.

    IMPORTANT:
    Geonorge expects:

        [[longitude, latitude],
         [longitude, latitude],
         ...]

    not:

        [[latitude, longitude], ...]
    """

    punkter = [
        [
            coordinate.longitude,
            coordinate.latitude,
        ]
        for coordinate in coordinates
    ]

    # Compact JSON representation.
    punkter_json = json.dumps(
        punkter,
        separators=(",", ":"),
    )

    params = {
        "koordsys": COORDINATE_SYSTEM,
        "punkter": punkter_json,
        "geojson": "false",
    }

    response = requests.get(
        API_BASE_URL,
        params=params,
        timeout=REQUEST_TIMEOUT,
    )

    response.raise_for_status()

    return response.json()


def extract_api_error(
    data: dict[str, Any],
) -> str | None:
    """Extract an error message from a Geonorge response."""

    if "errors" not in data:
        return None

    errors = data["errors"]

    if isinstance(errors, dict):

        message = errors.get("message")

        if isinstance(message, dict):
            return json.dumps(
                message,
                indent=2,
                ensure_ascii=False,
            )

        if message:
            return str(message)

    return str(errors)


def convert_api_response(
    data: dict[str, Any],
) -> list[ElevationPoint]:
    """
    Convert the Geonorge JSON response to ElevationPoint objects.
    """

    error = extract_api_error(data)

    if error:
        raise RuntimeError(
            f"Geonorge API returned an error:\n{error}"
        )

    raw_points = data.get("punkter")

    if not isinstance(raw_points, list):
        raise RuntimeError(
            "Unexpected API response: 'punkter' was not found."
        )

    result: list[ElevationPoint] = []

    for point in raw_points:

        if not isinstance(point, dict):
            continue

        try:
            longitude = float(point["x"])
            latitude = float(point["y"])
            elevation = float(point["z"])

            terrain = str(
                point.get("terreng", "Unknown")
            )

            source = str(
                point.get("datakilde", "Unknown")
            )

        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                f"Invalid point returned by Geonorge: {point}"
            ) from exc

        result.append(
            ElevationPoint(
                latitude=latitude,
                longitude=longitude,
                elevation=elevation,
                terrain=terrain,
                source=source,
            )
        )

    if not result:
        raise RuntimeError(
            "The API returned no elevation points."
        )

    return result


def get_elevation_data(
    coordinates: list[Coordinate],
) -> list[ElevationPoint]:
    """
    Select the correct API request depending on point count.
    """

    if len(coordinates) > MAX_MULTIPLE_POINTS:
        raise ValueError(
            f"A maximum of {MAX_MULTIPLE_POINTS} points "
            "can be submitted."
        )

    if len(coordinates) == 1:

        data = request_single_point(
            coordinates[0]
        )

    else:

        data = request_multiple_points(
            coordinates
        )

    return convert_api_response(data)


# ============================================================================
# DISTANCE CALCULATIONS
# ============================================================================

def haversine_distance(
    point1: Coordinate,
    point2: Coordinate,
) -> float:
    """
    Calculate horizontal/geographic distance between two coordinates.

    Returns:
        Distance in meters.

    NOTE:
        Elevation is NOT included here.
        This is the horizontal distance used for grade calculations.
    """

    latitude1 = math.radians(
        point1.latitude
    )

    latitude2 = math.radians(
        point2.latitude
    )

    delta_latitude = math.radians(
        point2.latitude - point1.latitude
    )

    delta_longitude = math.radians(
        point2.longitude - point1.longitude
    )

    a = (
        math.sin(delta_latitude / 2) ** 2
        +
        math.cos(latitude1)
        *
        math.cos(latitude2)
        *
        math.sin(delta_longitude / 2) ** 2
    )

    c = 2 * math.atan2(
        math.sqrt(a),
        math.sqrt(1 - a),
    )

    return EARTH_RADIUS_METERS * c


def calculate_3d_distance(
    horizontal_distance: float,
    elevation_change: float,
) -> float:
    """
    Calculate actual straight-line 3D distance between two
    elevation points.

    Formula:

        sqrt(horizontal_distance² + elevation_change²)
    """

    return math.sqrt(
        horizontal_distance ** 2
        +
        elevation_change ** 2
    )


# ============================================================================
# GRADE CALCULATIONS
# ============================================================================

def calculate_grade_percent(
    elevation_change: float,
    horizontal_distance: float,
) -> float:
    """
    Calculate grade percentage.

    Grade is conventionally:

        elevation change / horizontal distance * 100
    """

    if horizontal_distance == 0:
        return 0.0

    return (
        elevation_change
        / horizontal_distance
        * 100.0
    )


def calculate_grade_degrees(
    elevation_change: float,
    horizontal_distance: float,
) -> float:
    """
    Calculate inclination angle in degrees.

    Uses horizontal distance as the denominator.
    """

    if horizontal_distance == 0:
        return 0.0

    return math.degrees(
        math.atan2(
            elevation_change,
            horizontal_distance,
        )
    )


# ============================================================================
# FITNESS
# ============================================================================

def get_fitness(
    grade_percent: float,
) -> str:
    """
    Determine fitness difficulty from grade.

    Absolute grade is used so that both steep uphill and
    steep downhill sections are considered difficult.
    """

    grade = abs(grade_percent)

    if grade < FITNESS_THRESHOLDS["easy"]:
        return "Easy"

    if grade < FITNESS_THRESHOLDS["moderate"]:
        return "Moderate"

    if grade < FITNESS_THRESHOLDS["difficult"]:
        return "Difficult"

    return "Very Difficult"


# ============================================================================
# ROUTE CALCULATIONS
# ============================================================================

def calculate_segments(
    coordinates: list[Coordinate],
    elevation_points: list[ElevationPoint],
) -> list[Segment]:
    """
    Calculate all route segments.

    For every segment:

        Point N-1 -> Point N

    we calculate:

        - horizontal distance
        - 3D distance
        - elevation change
        - segment grade
        - cumulative horizontal distance
        - cumulative 3D distance
        - cumulative grade
        - fitness
    """

    if len(coordinates) != len(elevation_points):
        raise ValueError(
            "Number of coordinates and elevation results "
            "do not match."
        )

    if len(coordinates) < 2:
        return []

    segments: list[Segment] = []

    cumulative_horizontal_distance = 0.0
    cumulative_distance_3d = 0.0

    first_elevation = (
        elevation_points[0].elevation
    )

    for index in range(1, len(coordinates)):

        previous_coordinate = coordinates[index - 1]
        current_coordinate = coordinates[index]

        previous_elevation = (
            elevation_points[index - 1].elevation
        )

        current_elevation = (
            elevation_points[index].elevation
        )

        # ------------------------------------------------------------
        # Elevation
        # ------------------------------------------------------------

        elevation_change = (
            current_elevation
            - previous_elevation
        )

        # ------------------------------------------------------------
        # Horizontal distance
        # ------------------------------------------------------------

        horizontal_distance = haversine_distance(
            previous_coordinate,
            current_coordinate,
        )

        # ------------------------------------------------------------
        # 3D distance
        # ------------------------------------------------------------

        distance_3d = calculate_3d_distance(
            horizontal_distance,
            elevation_change,
        )

        # ------------------------------------------------------------
        # Segment grade
        # ------------------------------------------------------------

        grade_percent = calculate_grade_percent(
            elevation_change,
            horizontal_distance,
        )

        grade_degrees = calculate_grade_degrees(
            elevation_change,
            horizontal_distance,
        )

        # ------------------------------------------------------------
        # Cumulative distances
        #
        # These include EVERY segment from Point 1 to
        # the current point.
        # ------------------------------------------------------------

        cumulative_horizontal_distance += (
            horizontal_distance
        )

        cumulative_distance_3d += (
            distance_3d
        )

        # ------------------------------------------------------------
        # Cumulative elevation change
        #
        # Directly from the first point to the current point.
        #
        # This is equivalent to summing all elevation changes:
        #
        # (E2-E1) + (E3-E2) + ...
        #
        # which simplifies to:
        #
        # E_current - E_first
        # ------------------------------------------------------------

        cumulative_elevation_change = (
            current_elevation
            - first_elevation
        )

        # ------------------------------------------------------------
        # Cumulative grade
        #
        # IMPORTANT:
        #
        # This uses the TOTAL horizontal distance of ALL
        # segments encountered so far.
        #
        # Therefore:
        #
        # cumulative grade =
        #
        # total elevation change
        # ---------------------
        # total horizontal distance
        #
        # It is NOT an arithmetic average of the individual
        # grade percentages.
        # ------------------------------------------------------------

        cumulative_grade_percent = (
            calculate_grade_percent(
                cumulative_elevation_change,
                cumulative_horizontal_distance,
            )
        )

        cumulative_grade_degrees = (
            calculate_grade_degrees(
                cumulative_elevation_change,
                cumulative_horizontal_distance,
            )
        )

        segments.append(
            Segment(
                horizontal_distance=horizontal_distance,
                distance_3d=distance_3d,
                elevation_change=elevation_change,
                grade_degrees=grade_degrees,
                grade_percent=grade_percent,
                cumulative_horizontal_distance=(
                    cumulative_horizontal_distance
                ),
                cumulative_distance_3d=(
                    cumulative_distance_3d
                ),
                cumulative_grade_degrees=(
                    cumulative_grade_degrees
                ),
                cumulative_grade_percent=(
                    cumulative_grade_percent
                ),
                fitness=get_fitness(
                    grade_percent
                ),
            )
        )

    return segments


# ============================================================================
# DISPLAY
# ============================================================================

def format_distance(
    meters: float,
) -> str:
    """Format meters as meters or kilometers."""

    if meters < 1000:
        return f"{meters:.1f} m"

    return f"{meters / 1000:.3f} km"


def format_signed(
    value: float,
    decimals: int = 2,
) -> str:
    """Format a value with an explicit +/- sign."""

    return f"{value:+.{decimals}f}"


def source_details(source: str) -> tuple[str, str]:
    """Read Geonorge's description without sending coordinates.

    The API supplies Norwegian prose, not a numeric accuracy field.
    Only interpret explicit, recognised phrases. Never infer vertical
    error from the model name or the horizontal grid spacing.
    """
    unknown = ("", "")
    if source not in {"dtm1", "dom1", "hoydekurver", "dybdekurver", "innsjohoyde"}:
        return unknown

    base = API_BASE_URL.rsplit("/", 1)[0]
    try:
        response = requests.get(f"{base}/datakilder/{source}", timeout=5)
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError):
        return unknown
    if not isinstance(data, dict) or data.get("datakilde") != source:
        return unknown

    description = data.get("beskrivelse")
    if not isinstance(description, str):
        return unknown
    text = " ".join(description.casefold().split())
    if source == "dtm1" and "vanligvis gi mest nøyaktige høyder for landområdene" in text:
        return "Usually the most accurate source for land elevations", ""
    if source == "dom1" and "høyden for objekter" in text:
        return "Surface elevation, including buildings and bridges", ""
    if source == "innsjohoyde" and "høyeste regulerte vannstand" in text:
        return "Highest regulated water level for regulated lakes", ""
    if source in {"hoydekurver", "dybdekurver"} and "interpolasjon av" in text:
        label = "Interpolated elevation" if source == "hoydekurver" else "Interpolated depth"
        match = re.search(
            r"i de fleste tilfeller vil (?:høydene|dybdene) ha en feilmargin på "
            r"(\d+(?:[.,]\d+)?)\s*[-–]\s*(\d+(?:[.,]\d+)?)\s*m\b",
            text,
        )
        margin = ""
        if match:
            low, high = (v.replace(",", ".") for v in match.groups())
            margin = f"{low}–{high} m in most cases"
            if "noen titalls meter feilmargin på enkelte steder" in text:
                margin += ", potentially several tens of metres in some places"
        return label, margin
    return unknown


def display_results(
    coordinates: list[Coordinate],
    elevation_points: list[ElevationPoint],
) -> None:
    """Display point and route information."""

    print()
    print("=" * 80)
    print("ELEVATION RESULTS")
    print("=" * 80)

    # ------------------------------------------------------------------------
    # Individual points
    # ------------------------------------------------------------------------

    details = {}
    for index, (coordinate, elevation) in enumerate(
        zip(coordinates, elevation_points),
        start=1,
    ):

        print()
        print(f"POINT {index}")
        print("-" * 40)

        print(
            f"Coordinates : "
            f"{coordinate.masked_latitude}, "
            f"{coordinate.masked_longitude}"
        )

        print(
            f"Elevation   : "
            f"{elevation.elevation:.2f} m"
        )

        print(
            f"Terrain     : "
            f"{elevation.terrain}"
        )

        source = elevation.source.strip().lower()
        if source not in details:
            details[source] = source_details(source)
        label, margin = details[source]
        suffix = f" ({label})" if label else ""
        print(f"Source      : {source}{suffix}")
        if margin:
            print(f"Error margin: {margin}")
        if source == "dybdekurver":
            print("Depth data must not be used for navigation.")

    # One point means there is no route to calculate.
    if len(coordinates) < 2:
        print()
        print("=" * 80)
        return

    # ------------------------------------------------------------------------
    # Calculate segments
    # ------------------------------------------------------------------------

    segments = calculate_segments(
        coordinates,
        elevation_points,
    )

    print()
    print("=" * 80)
    print("ROUTE SEGMENTS")
    print("=" * 80)

    for index, segment in enumerate(
        segments,
        start=2,
    ):

        print()
        print(
            f"POINT {index - 1} -> POINT {index}"
        )

        print("-" * 40)

        print(
            f"Elevation change       : "
            f"{format_signed(segment.elevation_change)} m"
        )

        print(
            f"Horizontal distance    : "
            f"{format_distance(segment.horizontal_distance)}"
        )

        print(
            f"3D distance            : "
            f"{format_distance(segment.distance_3d)}"
        )

        print(
            f"Cumulative 3D distance : "
            f"{format_distance(segment.cumulative_distance_3d)}"
        )

        print(
            f"Grade                  : "
            f"{segment.grade_percent:+.2f}% "
            f"({segment.grade_degrees:+.2f}°)"
        )

        print(
            f"Cumulative grade       : "
            f"{segment.cumulative_grade_percent:+.2f}% "
            f"({segment.cumulative_grade_degrees:+.2f}°)"
        )

        print(
            f"Fitness                : "
            f"{segment.fitness}"
        )

    # ------------------------------------------------------------------------
    # Final route summary
    # ------------------------------------------------------------------------

    final_segment = segments[-1]

    first_elevation = (
        elevation_points[0].elevation
    )

    last_elevation = (
        elevation_points[-1].elevation
    )

    total_elevation_change = (
        last_elevation
        - first_elevation
    )

    final_grade_percent = calculate_grade_percent(
        total_elevation_change,
        final_segment.cumulative_horizontal_distance,
    )

    final_grade_degrees = calculate_grade_degrees(
        total_elevation_change,
        final_segment.cumulative_horizontal_distance,
    )

    # Absolute changes count both climbing and descending toward fitness.
    total_absolute_elevation_change = math.fsum(
        abs(segment.elevation_change) for segment in segments
    )
    fitness_grade_percent = calculate_grade_percent(
        total_absolute_elevation_change,
        final_segment.cumulative_horizontal_distance,
    )

    print()
    print("=" * 80)
    print("FINAL ROUTE SUMMARY")
    print("=" * 80)

    print(
        f"Total horizontal distance : "
        f"{format_distance(final_segment.cumulative_horizontal_distance)}"
    )

    print(
        f"Total 3D distance         : "
        f"{format_distance(final_segment.cumulative_distance_3d)}"
    )

    print(
        f"Total elevation change    : "
        f"{format_signed(total_elevation_change)} m"
    )

    print(
        f"Final grade               : "
        f"{final_grade_percent:+.2f}% "
        f"({final_grade_degrees:+.2f}°)"
    )

    print(f"Fitness grade             : {fitness_grade_percent:.2f}%")

    print(
        f"Final fitness             : "
        f"{get_fitness(fitness_grade_percent)}"
    )

    print("=" * 80)


# ============================================================================
# MAIN
# ============================================================================

def main() -> None:
    """Main application."""

    print("=" * 80)
    print("GEONORGE ELEVATION / ROUTE CALCULATOR")
    print("=" * 80)
    print()

    coordinates = get_coordinates_from_user()

    if any(a == b for a, b in zip(coordinates, coordinates[1:])):
        print("Consecutive points must differ. Grade is undefined at zero distance.")
        return

    if not coordinates:
        print("No points entered.")
        return

    print()
    print("Requesting elevation data from Geonorge...")

    try:

        elevation_points = get_elevation_data(
            coordinates
        )

    except requests.RequestException:

        print()
        print(
            "ERROR: Could not connect to the "
            "Geonorge API."
        )
        return

    except (RuntimeError, ValueError):

        print()
        # Raw errors may include request URLs or returned coordinates.
        print("ERROR: Could not retrieve valid elevation data from Geonorge.")
        return

    if len(elevation_points) != len(coordinates) or any(
        not math.isfinite(p.elevation) for p in elevation_points
    ):
        print("ERROR: Geonorge returned incomplete or invalid elevations.")
        return

    display_results(
        coordinates,
        elevation_points,
    )


if __name__ == "__main__":
    main()
