"""Update results/main.tex and its figures from the notebook's measured exports."""
import json
import math
import re
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

PROJECT = Path(__file__).resolve().parent
RESULTS = PROJECT / 'results'


def latex_table(rows, columns, caption, label, counts=()):
    table = pd.DataFrame(rows)[list(columns)].copy()
    for key in table.columns:
        if key == 'probability':
            table[key] = table[key].map(lambda p: f'{100 * p:g}\\%')
        elif key in counts:
            table[key] = table[key].map(lambda n: f'{n:,.0f}')
        elif pd.api.types.is_numeric_dtype(table[key]):
            table[key] = table[key].map(lambda n: f'{n:,.3f}')
    source = table.rename(columns=columns).to_latex(
        index=False, escape=False, caption=caption, label=label, position='H',
        column_format='l' + 'r' * (len(columns) - 1),
    )
    return source.rstrip().replace(r'\begin{table}[H]', r'\begin{table}[H]' + '\n' + r'\centering\small' + '\n' + r'\setlength{\tabcolsep}{4pt}')


def la_ny_tables():
    """Summarize the completed sampled-corridor experiment from bundled results."""
    folder = RESULTS / 'data/la_ny'
    result = json.loads((folder / 'la_ny_result.json').read_text())
    graph = json.loads((folder / 'road_graph.json').read_text())
    plan = result['replay']
    reserve = result['vehicle']['battery_kwh'] * result['vehicle']['reserve_fraction']
    usable = sum(math.ceil(e['energy_kwh'] / result['step_kwh']) * result['step_kwh']
                 <= result['vehicle']['battery_kwh'] - reserve for e in graph['edges'])
    chargers = sum(node['has_charger'] for node in graph['nodes'])
    network = [
        dict(metric='Eligible existing corridor chargers', value=f"{result['route_metadata']['eligible_corridor_candidates']:,}"),
        dict(metric='Sampled chargers', value=f"{chargers:,}"),
        dict(metric='Non-charging locations (including endpoints)', value=f"{len(graph['nodes']) - chargers:,}"),
        dict(metric='Total location nodes', value=f"{len(graph['nodes']):,}"),
        dict(metric='Observed directed driving legs', value=f"{len(graph['edges']):,}"),
        dict(metric='Legs within the full-charge grid budget', value=f"{usable:,}"),
    ]
    metrics = [
        dict(metric='Driving distance', value=f"{plan['distance_km']:,.1f} km"),
        dict(metric='Grid-optimal trip', value=f"{result['grid_time_min']/60:.3f} h"),
        dict(metric='Feasible replay trip', value=f"{plan['time_min']/60:.3f} h"),
        dict(metric='Replay driving', value=f"{plan['driving_min']/60:.3f} h"),
        dict(metric='Replay charging', value=f"{plan['charging_min']/60:.3f} h"),
        dict(metric='Charging visits', value=str(len(plan['stops']))),
        dict(metric='Replay energy supplied', value=f"{sum(s['energy_kwh'] for s in plan['stops']):.3f} kWh"),
        dict(metric='Minimum replay battery', value=f"{plan['minimum_kwh']:.3f} kWh"),
        dict(metric='Final replay battery', value=f"{plan['final_kwh']:.3f} kWh"),
        dict(metric='Implicit search (one run)', value=f"{result['search_ms']:.3f} ms"),
        dict(metric='Settled / discovered states', value=f"{result['settled_states']:,} / {result['discovered_states']:,}"),
    ]
    stops = [dict(stop=s['stop'], afdc=str(s['afdc_id']), place=f"{s['city']}, {s['state']}",
                  power=s['effective_kw'], arrival=s['arrival_kwh'],
                  departure=s['departure_kwh'], added=s['charged_kwh'], minutes=s['charging_min'])
             for s in result['charging_stops']]
    return {
        'tab:la-ny-network': latex_table(network, dict(metric='Network input', value='Count'),
            'Size of the sampled LA--New York location network. A retained leg must fit the 67.5 kWh full-charge budget after upward rounding.', 'tab:la-ny-network'),
        'tab:la-ny-results': latex_table(metrics, dict(metric='Metric', value='Value'),
            'LA--New York routing results on the sampled network. Trip durations are converted from minutes to hours. Search time excludes data collection, road preparation, plotting and independent reference checks.', 'tab:la-ny-results'),
        'tab:la-ny-charging': latex_table(stops,
            dict(stop='Stop', place='City, state', afdc='AFDC ID', power='kW', arrival='Arrival', departure='Departure', added='Added', minutes='Min'),
            'Charging plan for the feasible unrounded-energy replay. AFDC IDs identify the stations. Arrival, departure and added energy are in kWh; the last column is charging minutes. Stop numbers match the route figure.',
            'tab:la-ny-charging', counts=('stop','power')),
    }


def build():
    findings = json.loads((RESULTS / 'data/implicit_findings.json').read_text())
    status = findings['validation_status']
    if not isinstance(status, dict) or status.get('status') != 'passed':
        raise ValueError('Run the final notebook validation before updating the findings.')
    source = (RESULTS / 'main.tex').read_text()
    pair, controls = findings['pair'], findings['controls']
    plan = pair['replay']
    vehicle = findings['model']['vehicle']
    tables = la_ny_tables()
    tables['tab:model3-scenario'] = latex_table([
        dict(parameter='Reference vehicle', value=f"{vehicle['reference_year']} {vehicle['name']}"),
        dict(parameter='Usable battery estimate', value=f"{vehicle['battery_kwh']:g} kWh"),
        dict(parameter='Consumption proxy', value=f"{vehicle['consumption_kwh_per_km']:.6f} kWh/km"),
        dict(parameter='Reserve', value=f"{100*vehicle['reserve_fraction']:g}\\% ({vehicle['battery_kwh']*vehicle['reserve_fraction']:g} kWh)"),
        dict(parameter='Default initial SOC', value=f"{100*controls['initial_socs'][0]:g}\\%"),
        dict(parameter='Alternative initial SOC', value=f"{100*controls['initial_socs'][-1]:g}\\%"),
        dict(parameter='Vehicle peak power cap', value=f"{vehicle['peak_kw']:g} kW"),
        dict(parameter='Battery grid', value=f"{findings['model']['step_kwh']:g} kWh"),
        dict(parameter='Charging objective', value='Constant power; no taper or stop setup fee'),
    ], dict(parameter='Parameter',value='Value'),
        'Shared Model 3 scenario. Reserve and numerical grid are experiment policies.', 'tab:model3-scenario')
    if plan:
        tables['tab:routing-result'] = latex_table([
            dict(metric='Distance', value=f"{plan['distance_km']:g} km"),
            dict(metric='Grid-optimal trip', value=f"{pair['original_grid_min']:.3f} min"),
            dict(metric='Feasible replay trip', value=f"{plan['time_min']:.3f} min"),
            dict(metric='Replay driving', value=f"{plan['driving_min']:.3f} min"),
            dict(metric='Replay charging', value=f"{plan['charging_min']:.3f} min"),
            dict(metric='Replay energy supplied', value=f"{sum(stop['energy_kwh'] for stop in plan['stops']):.3f} kWh"),
            dict(metric='Replay final battery', value=f"{plan['final_kwh']:.3f} kWh"),
        ], dict(metric='Metric', value='Value'),
            'Grid-optimal trip time and feasible unrounded-energy replay for the eight-location network. Replay values use the same road sequence with adjusted charging.', 'tab:routing-result')
        stops = [dict(station=str(stop['node']), arrival=stop['arrival_kwh'],
                      departure=stop['departure_kwh'], added=stop['energy_kwh'],
                      minutes=stop['charging_min']) for stop in plan['stops']]
        tables['tab:charging-stops'] = latex_table(stops,
            dict(station='Station', arrival='Arrival (kWh)', departure='Departure (kWh)',
                 added='Added (kWh)', minutes='Charge (min)'),
            'Charging actions in the feasible replay. Passing another station does not require charging there.',
            'tab:charging-stops')
    tables['tab:universal-timing'] = latex_table(findings['reusable_scaling'],
        dict(nodes='$N$', probability=r'$\alpha$', original_query='Orig. query', reduced_query='Red. query',
             original_total='Orig. batch', reduced_total='Red. batch', batch_speedup='Ratio'),
        r'Routing runtimes in milliseconds; $N$ is physical node count and $\alpha$ is charger probability. Each batch contains 32 queries. Query columns are medians across queries, seeds and repetitions; batch columns are medians of complete batch times. Ratio is the median of original/reduced batch time for paired trials. A ratio above one favors reduction.',
        'tab:universal-timing', counts=('nodes',))

    def update_table(match):
        label = re.search(r'\\label\{([^}]+)\}', match[0])
        return tables.get(label[1], match[0]) if label else match[0]

    source = re.sub(r'\\begin\{table\}\[H\].*?\\end\{table\}', update_table, source, flags=re.S)
    description = (
        'The saved run uses physical sizes ' + ', '.join(f'{n:,}' for n in controls['graph_sizes'])
        + '; charger probabilities ' + ', '.join(f'{100*p:g}\\%' for p in controls['charger_probabilities'])
        + f"; expected extra degree {controls['extra_mean_degree']:g}; seeds "
        + ', '.join(map(str, controls['seeds']))
        + f"; {controls['query_count']} distinct endpoint/SOC queries per map; and "
        + f"{controls['timing_repeats']} timing repetitions. "
        + 'Each query has distinct origin and destination nodes; initial SOC alternates between 100\\% and 80\\%. These queries measure routing runtime and do not define placement demand weights.'
    )
    source = re.sub(r'The saved run uses physical sizes.*?(?:experiment cell[s]?\.|placement demand weights\.)',
                    lambda _: description, source, flags=re.S)
    plan = pair['replay']
    if plan:
        route = '$' + r'\to '.join(map(str, plan['route'])) + '$'
        example = (
            r"the eight-location network in Figure~\ref{fig:example-network} and Table~\ref{tab:example-roads}"
            if pair['map'] == 'paper' else "the random-network example"
        )
        paragraph = (
            f"For {example}, the fastest grid route is {route}, covering {plan['distance_km']:g} km. "
            f"Implicit search returns {pair['original_grid_min']:.3f} minutes "
            f"on the {pair['step_kwh']:g} kWh grid. Unrounded-energy replay takes {plan['time_min']:.3f} minutes: "
            f"{plan['driving_min']:.3f} driving and {plan['charging_min']:.3f} charging. "
            f"Its final energy is {plan['final_kwh']:.3f} kWh. This result excludes taper and stop setup."
        )
        source = re.sub(r'For (?:the saved |the eight-location network |the random-network example).*?This result excludes taper and stop setup\.', lambda _: paragraph, source, flags=re.S)
    wins = sum(row['batch_speedup'] > 1 for row in findings['reusable_scaling'])
    sentence = (f"Including all preprocessing, universal reduction improved the measured {controls['query_count']}-query total "
                f"in {wins} of {len(findings['reusable_scaling'])} size/probability settings.")
    source = re.sub(r'Including all preprocessing, universal reduction improved.*?size/probability settings\.',
                    lambda _: sentence, source, flags=re.S)
    fig, axes = plt.subplots(1, 2, figsize=(6.8,3.2), sharey=True, layout='constrained')
    for probability in controls['charger_probabilities']:
        rows = sorted((r for r in findings['reusable_scaling'] if r['probability'] == probability),
                      key=lambda r: r['nodes'])
        for ax, key in zip(axes, ('original_query', 'reduced_query')):
            ax.plot([r['nodes'] for r in rows], [r[key] for r in rows],
                    'o-', label=f'{probability:.0%} chargers')
    for ax, title in zip(axes, ('Direct implicit search', 'After reusable reduction')):
        ax.set(xscale='log', yscale='log', xlabel='Physical road nodes', title=title)
        ax.set_xticks(controls['graph_sizes'])
        ax.set_xticklabels([f'{n:,}' for n in controls['graph_sizes']])
        ax.grid(alpha=.2)
        ax.legend(fontsize=7)
    axes[0].set_ylabel('Median query time (ms)')
    fig.savefig(RESULTS / 'assets/routing_scaling.png', dpi=200)
    plt.close(fig)
    (RESULTS / 'data/model_config.json').write_bytes((PROJECT / 'model_config.json').read_bytes())
    (RESULTS / 'main.tex').write_text(source)
    print('Updated fastest-route results and supporting scaling in results/main.tex')


if __name__ == '__main__':
    build()
