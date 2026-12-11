# Operations Research 2 Final Project: EV Routing and Station Placement

**Paper:** [EV_Route_Optimization_and_Charging_Station_Placement.pdf](EV_Route_Optimization_and_Charging_Station_Placement.pdf) — Barry Hua, Hannah Qian, Haochen Yang, Mark Yu (December 2026). Source: `results/main.tex`.

Open **routes.ipynb** to find the fastest feasible route and its charging plan. The main example uses direct implicit Dijkstra. The notebook also contains the generator, optional preprocessing, supporting scaling measurements and final validation. Model 3 parameters are in `model_config.json`; charging uses constant power with no taper or stop setup fee.

```sh
git clone https://github.com/TakinaHua/21393_final_project.git
cd 21393_final_project
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m jupyter lab
```

Select the Python environment containing those dependencies as the notebook
kernel (the notebooks use the standard `python3` kernel name).

Change `GRAPH_SIZES`, charger probabilities, road density, seeds, query count and timing repetitions at the beginning of the scaling cell. The grid solves a conservative approximation to continuous charging. Use direct search for a one-off trip; reusable reduction is available for repeated queries when setup can be amortized. The comparisons are supporting implementation measurements, not the project objective.

## Problem 2: station placement

Open **[problem2.ipynb](problem2.ipynb)** for the final placement experiment. It reads saved results by default. The experiment uses one 16-node example and 100 fixed 60-node networks, 50% initial SOC, all ordered distinct demand pairs, and one or two new 150 kW stations under minimum coverage requirements.

Implementation lives in `problem2/`. It reuses the project's `ev_model.py` and `model_config.json`; the placement-specific initial SOC is set separately in `problem2/experiment_config.json`.

From the project root:

```sh
python -B -m problem2.analyze
python -B -m problem2.plot_results
```

To rerun the complete experiment using four processes:

```sh
python -B -m problem2.run_experiment --workers 4 --force
python -B -m problem2.analyze
python -B -m problem2.plot_results
```

Raw inputs and complete trip arrays are in `data/placement/`; analysis exports are in `results/data/placement/`; experimental PNGs are in `results/assets/placement/`. Full reruns require a C++17 compiler. See **[problem2/README.md](problem2/README.md)** for file descriptions, data layout, reproducible versions and validation commands.

The integration adds experiment code and saved data only; it does not add report-generation or LaTeX/PDF files. Existing routing and LA–New York experiment code remains separate.

## LA–New York: two notebooks

Run these separately from the synthetic `routes.ipynb` benchmark:

1. **[la_ny_data.ipynb](la_ny_data.ipynb)** — source observations, study area,
   charger selection and directed road-matrix preparation. Default controls read
   the saved data without network requests. Enable collection/rebuilding at the
   top of the notebook when changing the source data or sample.
2. **[la_ny_route.ipynb](la_ny_route.ipynb)** — load the prepared graph, optimize
   driving plus charging time, inspect station alternatives and export maps and
   results. It does not resample stations or recollect the road matrix. Missing
   chosen-route geometry may be fetched for plotting.

The handoff is `data/la_ny/routing/road_graph.json`. The `.py` files provide
collection and metadata helpers. The routes notebook generates both the
constant-power and illustrative tapered-charging route images in
`results/assets/`. Its taper section exposes the editable SOC/power bands and
reuses the same Dijkstra, replay and plotting functions. Validation is at the end.
