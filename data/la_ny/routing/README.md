# LA–New York routing experiment

Prepare or review inputs with `../../../la_ny_data.ipynb`, then run
`../../../la_ny_route.ipynb` in order with the `pde` kernel. The data notebook
owns station selection and road-matrix collection. The routes notebook loads
`road_graph.json` and applies the current `routes.ipynb` preparation, implicit
Dijkstra and unrounded-energy replay functions. It leaves the synthetic benchmark
and Overleaf report separate. Its supporting taper section generates the second
route image with editable illustrative SOC/power bands. Both images are created
by ordinary cells using the same solver and plotting function.

The saved run uses 92 location nodes: 80 selected native-Tesla DC stations
plus 12 non-charging nodes (including downtown LA and New York). There are
8,372 observed directed OSRM driving legs, of which 1,422 pass the full-charge
grid budget. Station sampling is deterministic along the saved OSRM corridor;
it does not include every charger in the 36-state collection.

The grid optimum is approximately 53.176 hours. The feasible unrounded replay
uses approximately 4,509.8 km, 50.501 hours driving, 2.668 hours charging and
13 charging stops (53.169 hours total). Minimum replay battery is about 7.600
kWh, above the configured 7.5 kWh reserve. These are model outputs, not measured
travel times. See `la_ny_result.json` for full precision and the model checksum.

## Interpretation

- Shared Model 3 capacity/consumption/reserve, 0.25 kWh grid and constant charging
  power capped by the vehicle peak. No taper, queues or per-stop setup fee.
- Selection requires reported positive `TESLA` DC connector ports and known
  connector-specific power of at least 50 kW. No CCS adapter is assumed.
- Public operational status, unrestricted access, verification and explicit
  24-hour opening notes are checked from the AFDC snapshot. Compatible notes
  include “Open to Teslas only,” “NACS partner enabled” and “Open to all vehicles.”
  Unknown hours or other qualifications are excluded.
- City/tourist nodes remain non-charging and optional; the fastest route has
  no obligation to visit them.
- Selection uses approximate corridor distances for sampling only. Road costs
  are observed OSRM directed distances/durations. Snaps above 100 m are removed.
  Shorter snaps do not independently establish driveway/parking/entrance access;
  travel beyond the snapped road point is omitted.
- Each supplied driving leg is one selected OSRM route and is driven without
  charging internally. Other intermediate charging opportunities and alternate
  road routes are outside that leg's model. Range filtering therefore defines
  the sampled leg network; it is not a claim that the full physical road network
  was reduced without loss.
- Optimality is **only for this sampled network and conservative discrete grid**.
  Unrounded replay is feasible under the distance-energy model, not a certified
  continuous optimum or fastest nationwide EV trip.

## Outputs

- `la_ny_result.json`: result, grid battery states, replay, charging stops,
  driving legs, method/configuration checksums, selection and source metadata.
- `charging_plan.csv`: named stations, AFDC IDs, effective power, arrival and
  departure energy, energy charged, and charging minutes.
- `driving_legs.csv`: chosen directed legs with distance, time and energy.
- `chosen_route.geojson` / `.png`: individually observed OSRM road traces and
  constant-power overview plot with the battery trajectory.
- `taper_comparison/`: the illustrative taper result, charging/driving CSVs,
  comparison table and second route image. The routes notebook generates this
  together with the baseline and saves both images into `results/assets/`.
- `selected_locations.json`, `road_graph.json`, `road_manifest.json`: sampled
  input nodes, all observed edges, snapping/access exclusions, controls and
  source-collection checksum.
- `raw/`: exact compressed OSRM matrix and geometry responses with URL,
  retrieval date and checksum. Earlier sampling responses remain cached for
  reproducibility; the manifest identifies the responses used by the saved run.

Collection helpers live in `../../../collect_la_ny_roads.py`. In the data notebook,
set `REBUILD_ROAD_GRAPH=True` and edit `SAMPLING` to change the sample; existing
exact response caches are reused. The routes notebook never rebuilds this matrix,
but it may fetch a missing chosen-route geometry when drawing the map. No new
packages were installed.

## Validation

The notebook's final section checks grid transitions, reserve/capacity,
station-only compatible charging, unrounded replay energy conservation,
geometry/matrix agreement, and equality with a separately materialized
NetworkX battery-state graph. Reference construction is validation only,
excluded from the reported implicit search time. Every notebook cell executed
successfully in order.

## Station feasibility and alternatives

Notebook section 7 adds metadata without new API requests; section 8 generates
the taper comparison and section 9 validates both charging models:

- `sampled_station_metadata.csv` / `.geojson`: all sampled chargers, ratings,
  source dates, snapping, reachability from LA, ability to continue to NY,
  and whether the fastest plan actually uses them.
- `departure_metadata.csv`: planned/replayed departure energy and SOC,
  elapsed trip time, next stop, arrival energy, and alternative counts.
- `station_feasibility_by_departure.csv`: every sampled charger and NY as
  next-leg candidates at every actual departure. Includes energy required,
  minimum departure energy, grid and replay arrival battery, reserve margin,
  extra energy needed, reachability, continuation feasibility, and reason.
- `route_metadata.json`: definitions, counts, filtering/sampling exclusions,
  access-review exclusions, and minimum reserve margin. It is also embedded
  in `la_ny_result.json`.
- `feasible_stations.png`: map for the notebook's selected departure. Change
  `FEASIBILITY_DEPARTURE` (starting at 1) to inspect another departure.

A globally reachable sampled station is not necessarily within range of the
battery at a particular departure. An unchosen station can still be feasible.
Continuation permits future charging and repeated visits, but stops at first
arrival in NY. Times are not optimized again for each alternative; the display
orders feasible choices by driving time only. Unsampled eligible stations have
no collected edges here and are not labeled infeasible. Negative hypothetical
arrival values in the CSV explain infeasible candidate legs; no such leg is
executed in the saved plan.

The metadata calculation is separately implemented in
`../../../la_ny_route_metadata.py`. Its reachability and continuation flags are
checked against the independent battery-state reference graph in the notebook's
final validation section.
