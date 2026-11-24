# Operations Research 2 Final Project: EV Routing

Open **routes.ipynb** to find the fastest feasible route and its charging plan. The main example uses direct implicit Dijkstra. The notebook also contains the generator, optional preprocessing, supporting scaling measurements and final validation. Model 3 parameters are in `model_config.json`; charging uses constant power with no taper or stop setup fee.

```sh
cd 21393_final_project
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m jupyter lab
```

Select the Python environment containing those dependencies as the notebook
kernel. The saved notebooks were run with the local `pde` kernel; a different
kernel name is fine when the dependencies are installed.

Change `GRAPH_SIZES`, charger probabilities, road density, seeds, query count and timing repetitions at the beginning of the scaling cell. The grid solves a conservative approximation to continuous charging. Use direct search for a one-off trip; reusable reduction is available for repeated queries when setup can be amortized. The comparisons are supporting implementation measurements, not the project objective.

## Overleaf

**`results/` is the complete Overleaf folder.** Upload that folder's contents, or zip its contents and upload the ZIP as a new project. Select `main.tex` as the main document. It compiles without Python or access to the parent folder.

```text
results/
  main.tex
  assets/       figures
  data/         measured JSON and CSV tables
```

After rerunning the notebook, update the report with:

```sh
python build_findings.py
```

Compiled report PDFs, LaTeX auxiliary files and HTML previews are not kept in the working project.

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
