# Final project: EV networks and charging

## Scope and status

This folder is an exploratory project about EV routing and charging-station
placement. Historical drafts are not part of this repository; they do not
constitute a finalized algorithm or approved specification.
Keep model assumptions, experimental choices, and established results distinct.

The active workflow lives in `routes.ipynb`, with ordinary code cells for the
generator, reductions and solver. Use pandas DataFrames for tables; do not use
HTML/CSS, code-inspection displays or source-code display widgets.
Keep functions and explanations readable and runnable from top to bottom.

## Presentation focus

Lead with finding the fastest feasible road route and partial-charging plan.
Direct implicit search is the default for a one-off trip. Keep preprocessing as
an optional repeated-query efficiency measure, with a brief explanation rather
than a central single-versus-universal comparison. Retain scaling measurements
as supporting evidence and do not claim reduction is always faster.

## Current high-level pipeline

1. Build a directed road graph with both charging and non-charging nodes.
   Start with the exact eight-node, 24-arc example in the LaTeX road table,
   including all directional speeds and charger powers. Also provide separate,
   seeded randomized instances with configurable size, charger probability, road
   density, distance, speed, consumption, and charger power choices.
2. Reduce paths through non-charging nodes to arcs between retained nodes.
   Pair-specific reduction retains chargers and the query endpoints. The reusable
   method caches access/exit/direct paths for every physical endpoint. Retention
   does not enable charging.
3. Store the original road path and sum distance, driving time, and energy.
   Stop a path at each retained node so a replacement arc never hides a
   charging opportunity. Preserve directed asymmetry.
4. Preserve nondominated time-energy alternatives as parallel reduced arcs.
   Keeping only the shortest-distance or fastest path can change later routing
   decisions. Equal alternatives may be merged under the current model.
5. Delete an arc only when its no-charge energy exceeds the full-charge
   budget after reserve. Preserve isolated retained nodes and do not mutate
   the input graph.
6. Explore battery-aware routing, partial charging, and station placement
   separately after this preprocessing is checked. Those techniques remain
   open; do not silently settle charging discretization or placement policy.

## Representation and assumptions

- NetworkX `DiGraph` for physical roads. The clean implementation stores
  parallel reduced alternatives as immutable `Leg` records in adjacency tuples;
  the archived prototype used `MultiDiGraph`. The active generator and solver
  assume a directed physical graph without parallel original roads.
- Nodes: `has_charger`, `power_kw`, and optional plotting `pos`.
- Road edges: `distance_km`, `speed_kph`, `time_min`, `energy_kwh`.
- Reduced `Leg` records: summed distance/time/energy plus original vertex `path`.
- Distances, driving times, and energy requirements are strictly positive.
  Current energy model: `energy_kwh = consumption_kwh_per_km * distance_km`.
  Time is `60 * distance_km / speed_kph` minutes.
- Current vehicle defaults live in model_config.json and are loaded through
  the small ev_model.py config loader. Use the Model 3 capacity, consumption,
  reserve and peak-power cap there. Capacity and consumption remain estimates.
- The active objective is driving plus constant-power charging, with no taper
  or per-stop setup fee. The LA--NY routes notebook also produces a separate
  illustrative taper sensitivity; its assumed curve is not measured Model 3 data.
- Keep code concise. Avoid repetitive defensive type/input guards. Keep the
  energy-grid alignment and battery-feasibility conditions needed by the model.
  Put assertions and correctness checks in the final validation section.
- Round energy upward once per physical road before reduction. Aggregate those
  same integer consumptions, rather than rounding a shortcut total. All compared
  methods solve the same conservative grid problem. Do not claim continuous
  optimality from grid equality or feasible unrounded-energy replay.
- Keep implicit routing for the measured experiments. A tiny explicit state
  graph is allowed as a teaching visualization, separate from Model 3 results. Both normal and
  reduced repeated-query baselines reuse common road preparation once.
- Universal reduction caches no-charge labels from every physical node, including
  intermediate destinations, stopping at chargers. The charger core is smaller;
  endpoint-cache storage still covers physical nodes. Query-time attachments are
  lookups, not a new road search or precomputed all-pairs battery answers.
- Exports record model checksum, objective overrides, experiment controls and
  raw trial timings for reproducibility. Add correctness checks only at the end
  of the main notebook; do not interleave them with presentation experiments.
- results/ is the self-contained Overleaf project. Its entry point is
  results/main.tex; figures go in results/assets/ and measured exports in
  results/data/. Use only relative paths within that folder. build_findings.py
  refreshes measured tables without requiring an archived draft as input.
  Keep the report self-contained: define the eight-location example with its
  topology, complete directional road data, charger powers and query inputs.
  Do not refer readers to a removed draft or notebook for essential inputs.
  Preserve the completed LA--New York setup/results and the planned station-placement sections.
- Do not leave compiled report PDFs, HTML previews, duplicate ZIPs, LaTeX
  auxiliary files or Python caches in the active project. Compile for checks
  into a temporary directory outside the project.
- Keep exactly two active LA--NY notebooks: `la_ny_data.ipynb` for source
  collection, charger sampling and road-matrix preparation; `la_ny_route.ipynb`
  for loading the saved graph, optimization, station metadata and maps. The
  handoff is `data/la_ny/routing/road_graph.json`. Data collection/rebuilding is
  opt-in; reviewing the data uses saved observations by default. Routing does
  not resample or rebuild matrices; plotting may fetch missing route geometry.
  Generate both constant-power and taper route images in `la_ny_route.ipynb`,
  with ordinary code cells, editable SOC/power bands, a shared solver/replay/plot
  implementation and final validation. Do not require a separate script to make
  the taper image. Leave this workflow separate from the synthetic benchmark.
- Filtering checks individual legs, not whole-trip feasibility or feasibility
  from a specified initial battery. Expose intermediate chargers before
  filtering long aggregate connections.
- Random instances use a local seed and a bidirectional spanning tree plus
  optional additional roads. The road graph is strongly connected, but the
  charger graph may become disconnected after filtering. Plot positions do
  not determine road distances. Opposite roads share distance but may differ
  in speed.
- Multiobjective label search can require exponentially many labels. Reduction
  may increase edge counts; do not imply that fewer nodes guarantee speedups.
- Later station placement needs explicit candidates, powers, demand pairs,
  weights, and policies for unserved demand. Do not invent them as established
  project inputs.

## Dependencies and validation

The user's registered Jupyter kernel is `pde`. NetworkX 3.7, NumPy, Matplotlib,
pandas, nbformat, nbclient, and ipykernel are available; the user installed NetworkX
during setup. The notebook documents `%pip install networkx` for other kernels;
a fresh environment also needs Matplotlib, NumPy and pandas. Do not silently install
packages into the user's kernel.

Run every notebook cell in order. Keep small tests for the LaTeX transcription,
seed reproducibility, nested station masks, directed travel, parallel
time-energy tradeoffs, retained endpoints, stopping at intermediate chargers,
reserve boundaries, disconnected/empty graphs, and path reconstruction.
Compare reduction against independent exhaustive simple-path enumeration on
tiny random graphs. Render and inspect example plots. Keep any future routing
claims separate from these preprocessing checks.


## Integrated Problem 2 experiment

- The authorized final placement workflow is `problem2.ipynb`, supported by the `problem2` Python package. Commands run from the project root with `python -B -m problem2.<module>`.
- Use the shared root `ev_model.py` and `model_config.json`. The placement SOC override is 50% in `problem2/experiment_config.json`; do not change the routing experiment's default SOC.
- Preserve the final 16-node example and 100 fixed 60-node maps, all 3,540 ordered pairs per random map, two station densities, and exhaustive one-/two-station evaluation under coverage constraints. These assumptions are already authorized, not open choices.
- Raw placement inputs and arrays live in `data/placement/`, final results in `results/data/placement/`, and experimental PNGs in `results/assets/placement/`.
- This integration is for experiments only. Do not introduce Problem 2 LaTeX/PDF/report-generation files. Solver binaries and verification temporary files belong in the system temporary directory.
- Existing Problem 1 and LA–New York code is independent of the placement module and must remain runnable.
