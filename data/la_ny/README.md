# Los Angeles–New York public-data collection

This folder contains source observations and the sampled road graph for the
LA–New York experiment. Run `../../la_ny_data.ipynb` to review or prepare the
inputs, then `../../la_ny_route.ipynb` to optimize trips and display results.
Source collection does not perform EV routing; derived routing outputs live
separately in `routing/`.

## Geographic selection

Endpoints are representative downtown coordinates: Los Angeles
(-118.2437, 34.0522) and New York City (-74.0060, 40.7128).
The selection line is a straight segment in longitude/latitude (EPSG:4326),
not a great-circle arc or a highway route. Intersect it with the saved
Census-derived generalized state polygons, then add exactly one layer of
neighbors. Also intersect **every segment of the complete OSRM driving route**
with those polygons and add its one layer of neighbors. The study area is the
union of these two corridors; Idaho, Minnesota, South Dakota, and Wyoming are
newly included by the driving-route neighborhood. Adjacency means a shared mapped boundary vertex, including
point-only contacts and mapped water boundaries. This does not recursively
add the neighbors of neighbors. `selected_states.json` records the rules,
line intervals, route-touched states, membership flags for both corridors,
newly added states, and source snapshots.

Boundaries use the versioned `us-atlas` 3.0.1 TopoJSON distribution of the
2017 Census cartographic boundaries. This is adequate for study-area
selection, not a survey of a state boundary. Decoding uses shared topology
so adjacency does not rely on a visual guess.

## Files

- `manifest.json`: counts, retrieval times, source URLs, checksums, limitations,
  overall LA–NY driving estimate, and raw-response inventory.
- `selected_states.csv` / `.json` and `study_area.geojson`: selected states
  and the straight selection line.
- `charging_stations.csv` (and the locally generated, Git-ignored `.geojson`): **all** AFDC station records matching
  selected states, electricity, public access, and operational status.
  Level 1, Level 2, DC-fast, and all connector types are retained.
- `dc_fast_stations.csv`: subset with positive reported DC-fast port counts.
- `charger_power_options.csv`: reported power and connector details per
  charging-unit/connector entry. Null power stays missing. Counts need not
  describe mutually exclusive physical plugs; do not sum connector counts
  to infer simultaneous charging capacity.
- `state_station_counts.csv`: station counts and missing-DC-power counts by state.
- `city_tourist_nodes.csv` / `.geojson`: optional non-charging endpoint,
  city-center, and tourist nodes. Representative coordinates, reference links,
  OSRM-snapped coordinates, snap distances, and access-review flags are recorded.
- `city_tourist_driving_edges.csv`: every ordered pair of distinct city/tourist
  nodes, with OSRM distance in km and driving time in minutes. Null values
  would indicate no route. This is **not** a station-to-station road graph.
- `la_ny_driving_route.geojson`: one OSRM LA–NY road trace with estimated time
  and distance; charging and sightseeing are excluded.
- `la_ny_data_overview.png`: study area, charger records, optional stops, and
  baseline road trace.
- `raw/*.json.gz`: original response bytes compressed losslessly, paired with
  URL, retrieval timestamp, and uncompressed SHA-256 metadata.

## Interpretation

An AFDC record marked operational/public is a dataset observation, not live
charger availability. Retain restricted-access and hours fields for later
screening. Tesla and other networks remain AFDC observations; no first-party
Tesla directory data are merged into this collection. No connector-adapter
compatibility is assumed and no vehicle power cap is applied to reported data.

City/tourist nodes have `has_charger=False`. This deliberately does not infer
charging from proximity to a station. Tourist stops are curated examples,
not a popularity ranking or an exhaustive inventory. Their coordinates are
approximate road approaches, not verified entrances, parking, or admission
permissions. Snap distances over 100 m are flagged, not silently accepted as
precise access locations. Coordinates have not been independently geocoded.

OSRM uses OpenStreetMap roads. Driving estimates omit live traffic, queues,
charging, sightseeing, and other stop durations. Each matrix entry describes
one selected driving route, not every time–energy alternative. Aggregate
connections can pass intermediate chargers and must not be treated as
single-charge legs or range-filtered before exposing those opportunities.
The separate `routing/road_graph.json` now provides the sampled station-to-station
matrix. Actual charger entrance/parking access remains unverified.
The actual LA–NY road trace can differ from the straight selection line.
The manifest records a complete route-segment intersection check against the
saved generalized boundaries, including boundary-only contacts. This replaces
the original sampled check. Generalized polygons still have finite spatial
accuracy; the result is not a surveyed state-boundary determination.

## Reproduce

From the project directory, run `python collect_la_ny_data.py` using the `pde`
environment. Existing exact responses are reused and validated by checksum. After running the
collector directly, enable `REBUILD_ROAD_GRAPH` in the data notebook to update
the derived graph and its source checksum before routing.
Existing AFDC batches are preserved, and only uncovered states are downloaded.
The manifest keeps retrieval dates for every batch, so this is a mixed-time
collection rather than a single simultaneous national snapshot.
New requests are sequential with a pause. The collector uses the public AFDC
`DEMO_KEY`, or `AFDC_API_KEY` from the environment if available. Credentials
are sent only in headers and are not saved in metadata or URLs. It uses
standard-library networking, NumPy, and Matplotlib; no extra GIS dependencies.
Alternatively, use `la_ny_data.ipynb` as the data workflow: its default controls
review saved exports without network requests. Enable `COLLECT_PUBLIC_DATA` to
run the collector and rebuild the sampled road graph, or `REBUILD_ROAD_GRAPH` to
change just the station sample and road matrix. Cached exact responses are reused.
After preparing `routing/road_graph.json`, run `la_ny_route.ipynb` for optimization.

Sources: [AFDC/NLR API](https://developer.nlr.gov/docs/transportation/alt-fuel-stations-v1/all/),
[OSRM](https://project-osrm.org/docs/v26.6.1/http/),
[OpenStreetMap attribution](https://www.openstreetmap.org/copyright),
[us-atlas boundary provenance](https://github.com/topojson/us-atlas).
