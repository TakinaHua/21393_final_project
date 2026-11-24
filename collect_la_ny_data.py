"""Collect observations only: LA–NY state corridor, AFDC chargers, OSRM roads.

Run with the pde Python. Cached responses are reused; no routing optimization.
API credentials, when supplied through AFDC_API_KEY, are never written to disk.
"""
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import math
import os
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from matplotlib.path import Path as MplPath

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "la_ny"
RAW = DATA / "raw"
RAW.mkdir(parents=True, exist_ok=True)
LA, NY = (-118.2437, 34.0522), (-74.0060, 40.7128)
BOUNDARY_URL = "https://cdn.jsdelivr.net/npm/us-atlas@3.0.1/states-10m.json"
AFDC_URL = "https://developer.nlr.gov/api/alt-fuel-stations/v1.json"
OSRM = "https://router.project-osrm.org"
FIPS_CODES = dict(item.split(":") for item in (
    "01:AL 02:AK 04:AZ 05:AR 06:CA 08:CO 09:CT 10:DE 11:DC 12:FL "
    "13:GA 15:HI 16:ID 17:IL 18:IN 19:IA 20:KS 21:KY 22:LA 23:ME "
    "24:MD 25:MA 26:MI 27:MN 28:MS 29:MO 30:MT 31:NE 32:NV 33:NH "
    "34:NJ 35:NM 36:NY 37:NC 38:ND 39:OH 40:OK 41:OR 42:PA 44:RI "
    "45:SC 46:SD 47:TN 48:TX 49:UT 50:VT 51:VA 53:WA 54:WV 55:WI 56:WY"
).split())
SOURCES = {
    "stations": "https://developer.nlr.gov/docs/transportation/alt-fuel-stations-v1/all/",
    "boundaries": "https://github.com/topojson/us-atlas",
    "boundary_original": "https://www.census.gov/geographies/mapping-files/time-series/geo/carto-boundary-file.html",
    "roads": "https://project-osrm.org/docs/v26.6.1/http/",
    "osm_attribution": "https://www.openstreetmap.org/copyright",
}


def write_json(name, value):
    (DATA / name).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def cached_json(url, label, headers=None):
    """Store exact response bytes, compressed losslessly, with URL/checksum/date."""
    if "api_key=" in url.lower():
        raise ValueError("Credentials must be supplied in headers.")
    tag = hashlib.sha256(url.encode()).hexdigest()[:12]
    path = RAW / f"{label}_{tag}.json.gz"
    meta_path = RAW / f"{label}_{tag}.metadata.json"
    if path.exists() and meta_path.exists():
        raw = gzip.decompress(path.read_bytes())
        meta = json.loads(meta_path.read_text())
        assert meta["url"] == url and meta["sha256_uncompressed"] == hashlib.sha256(raw).hexdigest()
        return json.loads(raw), meta
    for attempt in range(3):
        try:
            request = Request(url, headers={"User-Agent": "University-EV-public-data-study/1.0", **(headers or {})})
            with urlopen(request, timeout=180) as response:
                raw = response.read()
            result = json.loads(raw)
            if result.get("errors") or result.get("error"):
                raise ValueError("Public service returned an error response.")
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    meta = {"url": url, "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "sha256_uncompressed": hashlib.sha256(raw).hexdigest(), "bytes_uncompressed": len(raw),
            "cache_file": str(path.relative_to(DATA))}
    path.write_bytes(gzip.compress(raw, mtime=0))
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    print("Saved", label, f"({len(raw):,} bytes)", flush=True)
    time.sleep(1)  # Sequential, modest public-service traffic.
    return result, meta


def csv_rows(name, rows, fields=None):
    fields = fields or list(rows[0])
    with (DATA / name).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in row.items() if k in fields})


def decode_boundaries(topology):
    scale, translate = topology["transform"]["scale"], topology["transform"]["translate"]
    arcs, quantized = [], []
    for encoded in topology["arcs"]:
        x = y = 0
        points, integers = [], []
        for dx, dy in encoded:
            x, y = x + dx, y + dy
            integers.append((x, y))
            points.append((x * scale[0] + translate[0], y * scale[1] + translate[1]))
        arcs.append(points)
        quantized.append(integers)
    states = {}
    for geometry in topology["objects"]["states"]["geometries"]:
        code = FIPS_CODES.get(geometry["id"])
        if code is None or code in {"AK", "HI"}:
            continue
        polygons = geometry["arcs"] if geometry["type"] == "MultiPolygon" else [geometry["arcs"]]
        rings, arc_ids = [], set()
        for polygon in polygons:
            decoded = []
            for ring in polygon:
                points = []
                for arc in ring:
                    index = arc if arc >= 0 else ~arc
                    arc_ids.add(index)
                    seq = arcs[index] if arc >= 0 else list(reversed(arcs[index]))
                    points.extend(seq if not points else seq[1:])
                decoded.append(points)
            rings.append(decoded)
        states[code] = {"name": geometry["properties"]["name"], "polygons": rings,
                        "arc_ids": arc_ids, "vertices": {p for i in arc_ids for p in quantized[i]}}
    return states


def inside_ring(point, ring):
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def inside_state(point, state):
    return any(inside_ring(point, poly[0]) and not any(inside_ring(point, hole) for hole in poly[1:])
               for poly in state["polygons"])


def line_intervals(state):
    """Exact segment/boundary crossings on the saved generalized lon/lat polygons."""
    p, r = np.array(LA), np.array(NY) - LA
    cross = lambda a, b: a[0] * b[1] - a[1] * b[0]
    cuts = {0.0, 1.0}
    for polygon in state["polygons"]:
        for ring in polygon:
            for a, b in zip(ring, ring[1:]):
                q, v = np.array(a), np.array(b) - a
                denominator = cross(r, v)
                if abs(denominator) < 1e-12:
                    continue
                t, u = cross(q - p, v) / denominator, cross(q - p, r) / denominator
                if 0 <= t <= 1 and 0 <= u <= 1:
                    cuts.add(float(t))
    cuts = sorted(cuts)
    return [(a, b) for a, b in zip(cuts, cuts[1:]) if b - a > 1e-10 and inside_state(p + (a + b) * r / 2, state)]


def polyline_touched_states(coordinates, states):
    """Test every saved route segment; include boundary-only contacts.

    Matplotlib performs segment intersections in C. Vertex containment handles
    polylines fully inside a polygon; holes are subtracted explicitly.
    This is a geometric test against the saved generalized boundaries, not a
    sample of every Nth route vertex.
    """
    xy = np.asarray(coordinates, dtype=float)
    if xy.ndim != 2 or xy.shape[1] != 2 or len(xy) < 2:
        raise ValueError("Expected a polyline with at least two longitude/latitude points")
    route_path = MplPath(xy)
    touched = []
    for code, state in states.items():
        for polygon in state["polygons"]:
            rings = [MplPath(np.asarray(ring)) for ring in polygon]
            interior = rings[0].contains_points(xy)
            for hole in rings[1:]:
                interior &= ~hole.contains_points(xy)
            if interior.any() or any(ring.intersects_path(route_path, filled=False) for ring in rings):
                touched.append(code)
                break
    return sorted(touched)


# Representative city-center coordinates are explicitly curated inputs, not geocoder results.
CITY_TEXT = """CA|Los Angeles|-118.2437|34.0522
NY|New York City|-74.0060|40.7128
AZ|Phoenix|-112.0740|33.4484
AR|Little Rock|-92.2896|34.7465
CO|Denver|-104.9903|39.7392
CT|Hartford|-72.6851|41.7637
DE|Wilmington|-75.5466|39.7447
DC|Washington|-77.0369|38.9072
FL|Jacksonville|-81.6557|30.3322
GA|Atlanta|-84.3880|33.7490
ID|Boise|-116.2023|43.6150
IL|Chicago|-87.6298|41.8781
IN|Indianapolis|-86.1581|39.7684
IA|Des Moines|-93.6250|41.5868
KS|Wichita|-97.3301|37.6872
KY|Louisville|-85.7585|38.2527
LA|New Orleans|-90.0715|29.9511
ME|Portland|-70.2553|43.6591
MD|Baltimore|-76.6122|39.2904
MA|Boston|-71.0589|42.3601
MI|Detroit|-83.0458|42.3314
MN|Minneapolis|-93.2650|44.9778
MS|Jackson|-90.1848|32.2988
MO|St. Louis|-90.1994|38.6270
MT|Billings|-108.5007|45.7833
NE|Omaha|-95.9345|41.2565
NV|Las Vegas|-115.1398|36.1699
NH|Manchester|-71.4548|42.9956
NJ|Newark|-74.1724|40.7357
NM|Albuquerque|-106.6504|35.0844
NC|Charlotte|-80.8431|35.2271
ND|Fargo|-96.7898|46.8772
OH|Columbus|-82.9988|39.9612
OK|Oklahoma City|-97.5164|35.4676
OR|Portland|-122.6765|45.5231
PA|Philadelphia|-75.1652|39.9526
RI|Providence|-71.4128|41.8240
SC|Charleston|-79.9311|32.7765
SD|Sioux Falls|-96.7311|43.5446
TN|Nashville|-86.7816|36.1627
TX|Dallas|-96.7970|32.7767
UT|Salt Lake City|-111.8910|40.7608
VT|Burlington|-73.2121|44.4759
VA|Richmond|-77.4360|37.5407
WA|Seattle|-122.3321|47.6062
WV|Charleston|-81.6326|38.3498
WI|Milwaukee|-87.9065|43.0389
WY|Cheyenne|-104.8202|41.1400
CA|San Diego|-117.1611|32.7157
CA|San Francisco|-122.4194|37.7749
CA|Barstow|-117.0173|34.8958
AZ|Flagstaff|-111.6513|35.1983
NM|Santa Fe|-105.9378|35.6870
TX|Amarillo|-101.8313|35.2220
TX|Houston|-95.3698|29.7604
OK|Tulsa|-95.9928|36.1540
MO|Kansas City|-94.5786|39.0997
OH|Cincinnati|-84.5120|39.1031
OH|Cleveland|-81.6944|41.4993
PA|Pittsburgh|-79.9959|40.4406
NY|Buffalo|-78.8784|42.8864
NY|Albany|-73.7562|42.6526
IN|South Bend|-86.2520|41.6764
KS|Topeka|-95.6752|39.0473
TN|Memphis|-90.0490|35.1495"""
# Chosen examples, not a ranking or exhaustive tourism inventory. Road-accessible
# representative points, never assumed to provide charging or free parking/access.
TOURISTS = [
    ("CA", "Santa Monica Pier approach", -118.4950, 34.0101, "https://www.santamonicapier.org/"),
    ("CA", "Yosemite Valley visitor area", -119.5800, 37.7489, "https://www.nps.gov/yose/planyourvisit/directions.htm"),
    ("AZ", "Grand Canyon South Rim visitor area", -112.1092, 36.0590, "https://www.nps.gov/grca/planyourvisit/directions_s_rim.htm"),
    ("AZ", "Petrified Forest Painted Desert visitor area", -109.7817, 35.0656, "https://www.nps.gov/pefo/planyourvisit/directions.htm"),
    ("NV", "Hoover Dam visitor approach", -114.7378, 36.0161, "https://www.usbr.gov/lc/hooverdam/"),
    ("UT", "Zion Springdale visitor approach", -112.9870, 37.1980, "https://www.nps.gov/zion/planyourvisit/directions.htm"),
    ("UT", "Arches visitor center approach", -109.6190, 38.6165, "https://www.nps.gov/arch/planyourvisit/directions.htm"),
    ("CO", "Garden of the Gods visitor approach", -104.8708, 38.8780, "https://coloradosprings.gov/garden-gods"),
    ("NM", "Santa Fe Plaza", -105.9377, 35.6870, "https://www.santafenm.gov/"),
    ("TX", "Cadillac Ranch frontage road", -101.9870, 35.1872, "https://www.visitamarillo.com/"),
    ("AR", "Hot Springs national park visitor area", -93.0552, 34.5136, "https://www.nps.gov/hosp/planyourvisit/directions.htm"),
    ("MO", "Gateway Arch downtown approach", -90.1870, 38.6245, "https://www.nps.gov/jeff/planyourvisit/directions.htm"),
    ("IL", "Millennium Park street approach", -87.6245, 41.8826, "https://www.chicago.gov/city/en/depts/dca/supp_info/millennium_park.html"),
    ("TN", "Great Smoky Mountains Sugarlands visitor area", -83.5369, 35.6850, "https://www.nps.gov/grsm/planyourvisit/directions.htm"),
    ("KY", "Mammoth Cave visitor area", -86.1000, 37.1860, "https://www.nps.gov/maca/planyourvisit/directions.htm"),
    ("PA", "Gettysburg visitor center approach", -77.2310, 39.8117, "https://www.nps.gov/gett/planyourvisit/directions.htm"),
    ("NY", "Niagara Falls visitor approach", -79.0620, 43.0840, "https://parks.ny.gov/parks/niagarafalls"),
    ("NJ", "Liberty State Park visitor approach", -74.0488, 40.7043, "https://dep.nj.gov/parksandforests/parks/libertystatepark/"),
    ("WV", "New River Gorge Canyon Rim visitor area", -81.1558, 38.0701, "https://www.nps.gov/neri/planyourvisit/directions.htm"),
    ("VA", "Shenandoah Front Royal entrance approach", -78.1830, 38.9050, "https://www.nps.gov/shen/planyourvisit/directions.htm"),
]


def make_stops(selected):
    rows = []
    for line in CITY_TEXT.splitlines():
        state, name, lon, lat = line.split("|")
        if state in selected:
            rows.append({"id": f"stop_{len(rows):03}", "name": name, "state": state,
                         "kind": "endpoint" if name in {"Los Angeles", "New York City"} else "city_center",
                         "longitude": float(lon), "latitude": float(lat), "has_charger": False,
                         "coordinate_basis": "Curated representative city-center coordinate; OSRM snapping recorded separately",
                         "reference_url": "https://www.openstreetmap.org/"})
    for state, name, lon, lat, source in TOURISTS:
        if state in selected:
            rows.append({"id": f"stop_{len(rows):03}", "name": name, "state": state, "kind": "tourist_stop",
                         "longitude": lon, "latitude": lat, "has_charger": False,
                         "coordinate_basis": "Curated approximate road-access approach; verify entrance/parking before real travel",
                         "reference_url": source})
    old_path = DATA / "city_tourist_nodes.csv"
    if old_path.exists():
        with old_path.open(newline="") as stream:
            previous = {(r["state"], r["name"], r["kind"]): r["id"] for r in csv.DictReader(stream)}
        next_id = max((int(v.removeprefix("stop_")) for v in previous.values()), default=-1) + 1
        for row in rows:
            key = (row["state"], row["name"], row["kind"])
            if key in previous:
                row["id"] = previous[key]
            else:
                row["id"] = f"stop_{next_id:03}"
                next_id += 1
    assert len({r["id"] for r in rows}) == len(rows)
    assert len(rows) <= 100
    assert selected <= {r["state"] for r in rows}
    return rows


def main():
    topology, boundary_meta = cached_json(BOUNDARY_URL, "state_boundaries")
    states = decode_boundaries(topology)
    intervals = {code: line_intervals(state) for code, state in states.items()}
    crossed = sorted((c for c, legs in intervals.items() if legs), key=lambda c: intervals[c][0][0])
    route_url = OSRM + "/route/v1/driving/" + ";".join(f"{lon},{lat}" for lon, lat in [LA, NY]) + "?overview=full&geometries=geojson&steps=false&alternatives=false"
    route, route_meta = cached_json(route_url, "osrm_la_ny_route")
    assert route["code"] == "Ok" and route["routes"]
    main_route = route["routes"][0]
    route_xy = np.array(main_route["geometry"]["coordinates"])
    route_states = polyline_touched_states(route_xy, states)
    # Exact shared topology, including point-only contacts such as Four Corners.
    adjacency = {c: sorted(d for d in states if d != c and states[c]["vertices"] & states[d]["vertices"]) for c in states}
    line_area = set(crossed) | {d for c in crossed for d in adjacency[c]}
    route_area = set(route_states) | {d for c in route_states for d in adjacency[c]}
    selected = line_area | route_area
    added_states = sorted(selected - line_area)
    state_rows = [{"state": c, "name": states[c]["name"],
                   "selection": "crossed" if c in set(crossed) | set(route_states) else "adjacent",
                   "crossed_by_straight_line": c in crossed,
                   "touched_by_osrm_route": c in route_states,
                   "in_straight_line_area": c in line_area,
                   "in_osrm_route_area": c in route_area,
                   "added_by_osrm_route_area": c in added_states,
                   "adjacent_to_crossed": [d for d in crossed if c in adjacency[d]],
                   "adjacent_to_osrm_route": [d for d in route_states if c in adjacency[d]],
                   "line_parameter_intervals": intervals[c]} for c in sorted(selected)]
    write_json("selected_states.json", {"line": [LA, NY], "line_definition": "Straight in EPSG:4326 longitude/latitude; not great-circle or driving route",
        "selection_definition": "Union of straight-line states and OSRM-route states, plus one hop of neighbors of each; neighbors are not expanded recursively",
        "adjacency_definition": "Shared generalized boundary vertex, including point contacts and mapped water boundaries; DC included as state-equivalent if adjacent",
        "route_intersection_definition": "Every saved route segment checked against polygon boundaries, plus vertex containment with holes; includes boundary-only contacts",
        "boundary_source": boundary_meta, "osrm_route_source": route_meta,
        "crossed_west_to_east": crossed, "osrm_route_states": route_states,
        "straight_line_area_states": sorted(line_area), "osrm_route_area_states": sorted(route_area),
        "added_by_osrm_route_area": added_states, "states": state_rows})
    csv_rows("selected_states.csv", state_rows)
    write_json("study_area.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {k: v for k, v in r.items() if k != "line_parameter_intervals"},
         "geometry": {"type": "MultiPolygon", "coordinates": states[r["state"]]["polygons"]}} for r in state_rows] + [
        {"type": "Feature", "properties": {"kind": "selection_line"}, "geometry": {"type": "LineString", "coordinates": [LA, NY]}}]})
    print("Crossed:", ", ".join(crossed), "| selected:", len(selected), ", ".join(sorted(selected)), flush=True)
    print("OSRM route states:", ", ".join(route_states), "| added neighbors:", ", ".join(added_states), flush=True)
    records, station_sources = [], []
    # Preserve original observations and fetch only states not already cached.
    existing = json.loads((DATA / "manifest.json").read_text()) if (DATA / "manifest.json").exists() else {}
    covered = set()
    for old in existing.get("raw_observations", {}).get("afdc", []):
        group = set(old["states"])
        assert group <= selected and not covered & group
        response, meta = cached_json(old["url"], "afdc_" + "_".join(old["states"]),
                                     {"X-Api-Key": os.environ.get("AFDC_API_KEY") or "DEMO_KEY"})
        assert response["total_results"] == len(response["fuel_stations"])
        records.extend(response["fuel_stations"])
        station_sources.append({**meta, "states": old["states"], "total_results": response["total_results"]})
        covered |= group
    missing = sorted(selected - covered)
    groups = [missing[i:i+6] for i in range(0, len(missing), 6)]
    for group in groups:
        params = {"fuel_type": "ELEC", "country": "US", "state": ",".join(group), "status": "E", "access": "public", "limit": "all"}
        response, meta = cached_json(AFDC_URL + "?" + urlencode(sorted(params.items())), "afdc_" + "_".join(group),
                                     {"X-Api-Key": os.environ.get("AFDC_API_KEY") or "DEMO_KEY"})
        assert response["total_results"] == len(response["fuel_stations"]), "Incomplete AFDC response"
        records.extend(response["fuel_stations"])
        station_sources.append({**meta, "states": group, "total_results": response["total_results"]})
        print("AFDC", group, response["total_results"], "stations", flush=True)
    assert len({r["id"] for r in records}) == len(records)
    assert all(r["state"] in selected and r["fuel_type_code"] == "ELEC" and r["access_code"] == "public" and r["status_code"] == "E" for r in records)
    stations = []
    power_options = []
    for r in records:
        options = []
        for index, unit in enumerate(r.get("ev_charging_units") or []):
            for connector, detail in (unit.get("connectors") or {}).items():
                option = {"afdc_id": r["id"], "unit_index": index, "charging_level": unit.get("charging_level"),
                          "connector": connector, "port_count": detail.get("port_count"), "reported_power_kw": detail.get("power_kw")}
                options.append(option)
                power_options.append(option)
        dc_powers = [o["reported_power_kw"] for o in options if o["charging_level"] == "dc_fast" and isinstance(o["reported_power_kw"], (int, float)) and o["reported_power_kw"] > 0]
        lon, lat = r.get("longitude"), r.get("latitude")
        coords_ok = isinstance(lon, (int, float)) and isinstance(lat, (int, float)) and -180 <= lon <= 180 and -90 <= lat <= 90
        stations.append({"id": f"afdc_{r['id']}", "afdc_id": r["id"], "name": r.get("station_name"),
            "state": r["state"], "city": r.get("city"), "street_address": r.get("street_address"), "zip": r.get("zip"),
            "longitude": lon, "latitude": lat, "coordinates_valid": coords_ok,
            "network": r.get("ev_network"), "connector_types": r.get("ev_connector_types") or [],
            "dc_fast_ports": r.get("ev_dc_fast_num"), "level2_ports": r.get("ev_level2_evse_num"), "level1_ports": r.get("ev_level1_evse_num"),
            "has_dc_fast": (r.get("ev_dc_fast_num") or 0) > 0,
            "max_reported_dc_port_kw": max(dc_powers, default=None),
            "restricted_access": r.get("restricted_access"), "access_detail_code": r.get("access_detail_code"),
            "access_hours": r.get("access_days_time"), "pricing": r.get("ev_pricing"), "unverified": r.get("unverified"),
            "status_code": r.get("status_code"), "access_code": r.get("access_code"),
            "date_last_confirmed": r.get("date_last_confirmed"), "updated_at": r.get("updated_at"),
            "connector_power_options": options})
    stations.sort(key=lambda s: s["afdc_id"])
    station_fields = [k for k in stations[0] if k != "connector_power_options"]
    csv_rows("charging_stations.csv", stations, station_fields)
    csv_rows("charger_power_options.csv", power_options, ["afdc_id", "unit_index", "charging_level", "connector", "port_count", "reported_power_kw"])
    csv_rows("dc_fast_stations.csv", [s for s in stations if s["has_dc_fast"]], station_fields)
    # GeoJSON omits long connector option arrays; exact details remain in CSV/raw.
    write_json("charging_stations.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [s["longitude"], s["latitude"]]},
         "properties": {k: v for k, v in s.items() if k not in {"longitude", "latitude", "connector_power_options"}}}
        for s in stations if s["coordinates_valid"]]})
    counts = [{"state": r["state"], "name": r["name"], "selection": r["selection"],
               "stations": sum(s["state"] == r["state"] for s in stations),
               "dc_fast_stations": sum(s["state"] == r["state"] and s["has_dc_fast"] for s in stations),
               "dc_fast_missing_reported_power": sum(s["state"] == r["state"] and s["has_dc_fast"] and s["max_reported_dc_port_kw"] is None for s in stations)} for r in state_rows]
    csv_rows("state_station_counts.csv", counts)
    stops = make_stops(selected)
    coords = ";".join(f"{s['longitude']:.6f},{s['latitude']:.6f}" for s in stops)
    print("Fetching OSRM matrix for", len(stops), "city/tourist nodes", flush=True)
    tables, road_rows = [], []
    # Keep each response to <=25 source rows instead of an enormous station matrix.
    for start in range(0, len(stops), 25):
        source_ids = list(range(start, min(start + 25, len(stops))))
        params = {"annotations": "distance,duration", "sources": ";".join(map(str, source_ids))}
        table, meta = cached_json(OSRM + "/table/v1/driving/" + coords + "?" + urlencode(params), f"osrm_table_{start}")
        assert table["code"] == "Ok" and len(table["durations"]) == len(source_ids)
        tables.append(meta)
        if start == 0:
            assert len(table["destinations"]) == len(stops)
            for stop, waypoint in zip(stops, table["destinations"]):
                stop["osrm_snapped_longitude"], stop["osrm_snapped_latitude"] = waypoint["location"]
                stop["osrm_snap_distance_m"] = waypoint["distance"]
                stop["osrm_road_name"] = waypoint.get("name")
                stop["access_review_required"] = waypoint["distance"] > 100
        for row_index, source in enumerate(source_ids):
            assert len(table["durations"][row_index]) == len(stops)
            assert len(table["distances"][row_index]) == len(stops)
            for target in range(len(stops)):
                if source == target:
                    continue
                metres, seconds = table["distances"][row_index][target], table["durations"][row_index][target]
                road_rows.append({"source": stops[source]["id"], "destination": stops[target]["id"],
                    "source_name": stops[source]["name"], "destination_name": stops[target]["name"],
                    "distance_km": metres / 1000 if metres is not None else None,
                    "driving_time_min": seconds / 60 if seconds is not None else None,
                    "route_found": metres is not None and seconds is not None})
    csv_rows("city_tourist_nodes.csv", stops)
    write_json("city_tourist_nodes.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [s["longitude"], s["latitude"]]}, "properties": s} for s in stops]})
    csv_rows("city_tourist_driving_edges.csv", road_rows)
    write_json("la_ny_driving_route.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"distance_km": main_route["distance"] / 1000, "driving_time_min": main_route["duration"] / 60,
         "basis": "OSRM driving estimate; excludes charging, traffic delays and stops"}, "geometry": main_route["geometry"]}]})
    summary = {"created_at_utc": datetime.now(timezone.utc).isoformat(), "scope": "Data collection only; no EV optimization or feasibility claim",
        "crossed_states_west_to_east": crossed, "selected_states": sorted(selected), "state_count_including_DC_if_selected": len(selected),
        "station_count": len(stations), "dc_fast_station_count": sum(s["has_dc_fast"] for s in stations),
        "dc_fast_stations_missing_reported_power": sum(s["has_dc_fast"] and s["max_reported_dc_port_kw"] is None for s in stations),
        "invalid_station_coordinates": sum(not s["coordinates_valid"] for s in stations),
        "stop_count": len(stops), "stop_kinds": dict(Counter(s["kind"] for s in stops)), "directed_stop_pairs": len(road_rows),
        "unroutable_stop_pairs": sum(not r["route_found"] for r in road_rows),
        "stops_needing_access_review": [s["name"] for s in stops if s["access_review_required"]],
        "la_ny_distance_km": main_route["distance"] / 1000, "la_ny_driving_time_hours": main_route["duration"] / 3600,
        "osrm_route_states": route_states, "osrm_route_area_states": sorted(route_area),
        "straight_line_area_states": sorted(line_area), "states_added_for_osrm_route_neighbors": added_states,
        "osrm_route_states_outside_selection": sorted(set(route_states) - selected),
        "route_state_check": "All saved polyline segments checked against generalized state polygons; includes boundary contacts",
        "sources": SOURCES, "raw_observations": {"boundary": boundary_meta, "afdc": station_sources, "osrm_tables": tables, "osrm_route": route_meta},
        "limitations": ["Snapshot public/operational status is not live availability; no queues or charger reservations.",
            "All connector types and charging levels retained; no Model 3 compatibility filter or invented missing power values.",
            "City/tourist nodes do not enable charging. Coordinates are representative approaches, not surveyed entrances.",
            "Tourist choices are curated examples, not an exhaustive inventory or popularity ranking. Stops are optional.",
            "Road matrix covers city/tourist nodes only; station access roads and station-to-station edges are not collected.",
            "OSRM estimates describe one selected driving route per pair, not all time-energy alternatives or an EV-feasible no-charge leg.",
            "Times exclude charging, traffic delays, sightseeing, entrance/parking restrictions and stop durations.",
            "Line is planar longitude/latitude, not a geodesic; state boundaries are generalized Census-derived 2017 data."]}
    write_json("manifest.json", summary)
    # Static geographic overview, not a routing result.
    fig, ax = plt.subplots(figsize=(16, 7))
    for code, state in states.items():
        face = "#dceaf8" if code in set(crossed) | set(route_states) else "#edf2db" if code in selected else "#f7f7f7"
        for poly in state["polygons"]:
            ax.add_patch(Polygon(poly[0], facecolor=face, edgecolor="#999999", linewidth=.4, zorder=0))
    valid = [s for s in stations if s["coordinates_valid"]]
    ax.scatter([s["longitude"] for s in valid], [s["latitude"] for s in valid], s=.5, c="#587362", alpha=.2, rasterized=True, label="Public operational EV station records")
    ax.plot(*zip(LA, NY), color="#555555", linestyle="--", linewidth=1.5, label="Straight selection line")
    ax.plot(route_xy[:, 0], route_xy[:, 1], color="#c13b25", linewidth=1.5, label="OSRM driving route (no charging plan)")
    for kind, marker, color in [("city_center", "o", "#245b92"), ("tourist_stop", "^", "#8d3698"), ("endpoint", "*", "#111111")]:
        points = [s for s in stops if s["kind"] == kind]
        ax.scatter([s["longitude"] for s in points], [s["latitude"] for s in points], s=20 if kind != "endpoint" else 100, marker=marker, color=color, label=kind.replace("_", " "), zorder=3)
    for name in ["Los Angeles", "New York City", "Albuquerque", "Oklahoma City", "St. Louis", "Chicago", "Pittsburgh"]:
        s = next(s for s in stops if s["name"] == name)
        ax.annotate(name, (s["longitude"], s["latitude"]), xytext=(3, 5), textcoords="offset points", fontsize=8)
    ax.set(xlim=(-125, -67), ylim=(25, 49.8), xlabel="Longitude", ylabel="Latitude",
           title="LA–New York coverage: line/road-route states (blue), one-hop neighbors (green)\nChargers and optional city/tourist nodes; no EV route optimization")
    ax.set_aspect(1 / math.cos(math.radians(38)))
    ax.legend(loc="lower right", fontsize=8)
    fig.text(.01, .01, "Stations: AFDC/NLR | Roads: OSRM / © OpenStreetMap contributors | Boundaries: us-atlas / U.S. Census", fontsize=8)
    fig.tight_layout(rect=(0, .03, 1, 1))
    fig.savefig(DATA / "la_ny_data_overview.png", dpi=170)
    plt.close(fig)
    print(json.dumps({k: v for k, v in summary.items() if k not in {"raw_observations", "limitations", "sources"}}, indent=2), flush=True)


if __name__ == "__main__":
    main()
