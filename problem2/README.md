# Problem 2: Charging-Station Placement

Open `problem2.ipynb` in the project root. It reads saved results by default. Run all commands below from the project root (`21393_final_project`).

This module runs the final experiment: one controlled 16-node network and 100 fixed 60-node networks, 50% initial SOC, 150 kW new stations, and a conservative 0.25 kWh energy grid. It evaluates one- and two-station selections under minimum coverage requirements of 0%, 80%, 90%, and 100%. Each random network uses all 3,540 ordered origin-destination pairs. Mean time is evaluated on a fixed baseline-feasible set R0; coverage is evaluated on the complete demand set R.

## Files

| File | Purpose |
|---|---|
| `placement_model.py` | Road and candidate generation, existing-station assignment, and the routing interface |
| `placement_solver.cpp` | Implicit location-battery Dijkstra used to evaluate each station selection |
| `run_experiment.py` | Exhaustive single-site and pair enumeration with complete trip answers |
| `analyze.py` | Coverage-constrained selections, time-optimal ties, extra time, and aggregates |
| `plot_results.py` | Four experimental PNG figures |
| `verify.py` | Raw-answer, placement, aggregate, independent-reference, and plotting checks |
| `reference_solver.py` | Independent Python state search for cross-checking |
| `experiment_config.json` | Seeds, station densities, initial SOC, grid spacing, and new-station power |
| `requirements.txt` | Exact dependency versions used for validation, provided for reproducibility |

The module reuses `ev_model.py` and `model_config.json` from the project root. **Problem 2 uses the initial SOC of 0.5 specified in its own experiment configuration.** The full-charge default in the shared vehicle configuration remains available to the other experiments. Placement runs use no road preprocessing, taper, queues, or fixed stop overhead.

## Common commands

Recompute placement decisions from the complete saved configuration table:

```sh
python -B -m problem2.analyze
```

Regenerate the experimental figures:

```sh
python -B -m problem2.plot_results
```

Rerun all networks, then analyze and plot:

```sh
python -B -m problem2.run_experiment --workers 4 --force
python -B -m problem2.analyze
python -B -m problem2.plot_results
```

Full routing runs require a C++17 compiler. The module selects `clang++` or `g++` automatically; `CXX` can override this choice. Shared-library compilation supports macOS and Linux. Compiled libraries and validation images are written to the system temporary directory. A full four-process run took approximately two minutes in the original environment. Without `--force`, the runner reuses caches matching the relevant source files and parameters. Reading saved results and plotting do not require a compiler.

## Data and results

- `data/placement/instances.json`: physical roads, candidate sites, potential station attributes, and demand definitions.
- `data/placement/raw/map_<seed>.npz`: complete raw time arrays with shape `(2,37,3540)`. Station densities are ordered as 0.15 and 0.35; configurations are ordered as the empty selection, eight single sites, and 28 unordered pairs.
- The trip index is `s*59+d-(d>s)`, excluding `s==d`. Times are in minutes; `np.inf` indicates an infeasible trip.
- `data/placement/configurations.csv`: aggregates for the complete configuration enumeration.
- `data/placement/manifest.json`: experiment controls and checksums for the source files and shared vehicle configuration.
- `results/data/placement/decisions.csv`: the optimum or infeasibility for each coverage requirement.
- `results/data/placement/summary.csv`: aggregates across the 100 maps. Mean extra time conditions on feasibility and includes zero-cost feasible maps.
- `results/data/placement/pareto.csv`: nondominance indicators for each selection.
- `results/assets/placement/`: four experimental figures.

## Validation

Check all saved raw arrays, placement decisions, aggregates, and figures, including 4,200 trip comparisons against an independent Python implementation:

```sh
python -B -m problem2.verify
```

Additionally recompute all 26,196,000 random-network trip answers without using caches:

```sh
python -B -m problem2.verify --rerun
```

Figure rendering depends on installed fonts and library versions, so by default the four regenerated figures are only checked against the saved images' size. Add `--strict-figures` to require pixel-identical images (reliable only in the original environment).

Validation records are written to `results/data/placement/validation/`. Validation does not modify the result CSV files. The full uncached check took approximately two minutes in the original environment. Optimality is restricted to the specified inputs, candidate set, and conservative energy grid; it does not certify an exact continuous-charging optimum.

This module contains no report generation, LaTeX, PDF files, earlier 30-node experiments, 80%-SOC branch, or legacy 12-trip sampling entry point.
