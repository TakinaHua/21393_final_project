"""Sample a charger corridor and cache OSRM legs for the LA–NY experiment.

This constructs an observed, restricted leg network, not a complete road map.
Charging can occur only at the selected station endpoints of a driving leg.
"""
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from collections import Counter
import csv
import gzip
import hashlib
import json
import time

import networkx as nx
import numpy as np

PROJECT = Path(__file__).resolve().parent
SOURCE = PROJECT / 'data' / 'la_ny'
OUTPUT = SOURCE / 'routing'
SERVER = 'https://router.project-osrm.org'
CONTROLS = dict(connector='TESLA', minimum_dc_kw=50, require_24h=True,
                max_corridor_offset_km=30, anchor_spacing_km=60,
                target_chargers=80, max_optional_stops=18, max_snap_m=100)


def read_csv(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def save_json(name, data):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / name).write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')


def cached_osrm(url, label):
    raw_dir = OUTPUT / 'raw'
    raw_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode()).hexdigest()[:12]
    path = raw_dir / f'{label}_{key}.json.gz'
    meta_path = raw_dir / f'{label}_{key}.metadata.json'
    if path.exists() and meta_path.exists():
        raw = gzip.decompress(path.read_bytes())
        meta = json.loads(meta_path.read_text())
        if meta['sha256'] != hashlib.sha256(raw).hexdigest() or meta['url'] != url:
            raise ValueError('OSRM cache checksum/URL mismatch')
        return json.loads(raw), meta
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={'User-Agent': 'University-EV-corridor-study/1.0'}), timeout=180) as response:
                raw = response.read()
            result = json.loads(raw)
            if result.get('code') != 'Ok':
                raise ValueError(f'OSRM returned {result.get("code")}')
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    meta = dict(url=url, retrieved_at_utc=datetime.now(timezone.utc).isoformat(),
                sha256=hashlib.sha256(raw).hexdigest(), cache_file=str(path.relative_to(OUTPUT)))
    path.write_bytes(gzip.compress(raw, mtime=0))
    meta_path.write_text(json.dumps(meta, indent=2) + '\n')
    print('Collected', label, flush=True)
    time.sleep(1)
    return result, meta


def route_reference():
    route = json.loads((SOURCE / 'la_ny_driving_route.geojson').read_text())['features'][0]['geometry']['coordinates']
    xy = np.array(route, dtype=float)
    scale = np.array([111.32 * np.cos(np.deg2rad(38)), 111.32])
    km = xy * scale
    progress = np.r_[0, np.cumsum(np.linalg.norm(np.diff(km, axis=0), axis=1))]
    # Deterministic ~2 km samples for selecting candidates only; road costs come from OSRM.
    sample = np.unique(np.r_[np.searchsorted(progress, np.arange(0, progress[-1], 2)), len(xy)-1])
    return xy[sample], progress[sample], scale


def choose_locations():
    powers = {}
    for option in read_csv(SOURCE / 'charger_power_options.csv'):
        if (option['connector'] == CONTROLS['connector'] and option['charging_level'] == 'dc_fast'
                and float(option['port_count'] or 0) > 0 and float(option['reported_power_kw'] or 0) >= CONTROLS['minimum_dc_kw']):
            key = option['afdc_id']
            powers[key] = max(powers.get(key, 0), float(option['reported_power_kw']))
    reference, progress, scale = route_reference()
    reference_km = reference * scale
    candidates, excluded = [], Counter()
    for row in read_csv(SOURCE / 'charging_stations.csv'):
        if row['afdc_id'] not in powers:
            excluded['no_reported_native_connector_dc_power'] += 1
            continue
        if row['restricted_access'] != 'False' or row['access_detail_code'] or row['unverified'] == 'True':
            excluded['restricted_or_unverified'] += 1
            continue
        hours = " ".join(row['access_hours'].lower().split()).rstrip(".")
        accepted_hours = {"24 hours daily", "24 hours daily. open to teslas only",
                          "24 hours daily. nacs partner enabled", "24 hours daily. open to all vehicles"}
        if CONTROLS['require_24h'] and hours not in accepted_hours:
            excluded['hours_require_review'] += 1
            continue
        xy = np.array([float(row['longitude']), float(row['latitude'])])
        distances = np.linalg.norm(reference_km - xy * scale, axis=1)
        closest = int(distances.argmin())
        if distances[closest] > CONTROLS['max_corridor_offset_km']:
            excluded['outside_sampled_corridor'] += 1
            continue
        candidates.append(dict(id=row['id'], name=row['name'], city=row['city'], state=row['state'],
            afdc_id=int(row['afdc_id']), longitude=xy[0], latitude=xy[1], has_charger=True,
            power_kw=powers[row['afdc_id']], reported_max_power_kw=powers[row['afdc_id']],
            connector=CONTROLS['connector'], kind='charger', network=row['network'],
            access_hours=row['access_hours'], date_last_confirmed=row['date_last_confirmed'],
            corridor_offset_km=float(distances[closest]), progress_km=float(progress[closest])))
    candidates.sort(key=lambda r: r['afdc_id'])
    selected = {}
    anchors = np.arange(0, progress[-1] + CONTROLS['anchor_spacing_km'], CONTROLS['anchor_spacing_km'])
    # Pick one geographically close charger per anchor, modestly preferring higher power.
    alternatives = []
    for anchor in anchors:
        ranking = sorted(candidates, key=lambda r: (abs(r['progress_km']-anchor) + 2*r['corridor_offset_km']
                                                   + 10*(250/min(r['power_kw'],250)-1), r['afdc_id']))
        selected[ranking[0]['id']] = ranking[0]
        alternatives.extend(ranking[1:3])
    for row in alternatives:
        if len(selected) >= CONTROLS['target_chargers']:
            break
        selected[row['id']] = row
    chargers = sorted(selected.values(), key=lambda r: (r['progress_km'], r['afdc_id']))
    # Representative optional stops; no obligation to visit and no charging enabled.
    stops = []
    endpoints = []
    for row in read_csv(SOURCE / 'city_tourist_nodes.csv'):
        location = dict(id=row['id'], name=row['name'], city=row['name'], state=row['state'],
                        longitude=float(row['longitude']), latitude=float(row['latitude']),
                        has_charger=False, power_kw=None, kind=row['kind'])
        if row['kind'] == 'endpoint':
            endpoints.append(location)
        else:
            distance = np.linalg.norm(reference_km - np.array([location['longitude'], location['latitude']])*scale, axis=1).min()
            if distance <= CONTROLS['max_corridor_offset_km']:
                stops.append((float(distance), location))
    optional = [row for _, row in sorted(stops, key=lambda p: (p[0], p[1]['id']))[:CONTROLS['max_optional_stops']]]
    locations = endpoints + chargers + optional
    if len(locations) > 100:
        raise ValueError('Sample exceeds the public OSRM 100-coordinate experiment limit')
    return locations, dict(eligible_corridor_candidates=len(candidates), selected_chargers=len(chargers),
                           optional_noncharging_nodes=len(optional), exclusions=dict(excluded))


def build_corridor_graph(config):
    from ev_model import vehicle_parameters
    locations, audit = choose_locations()
    tables = []
    # Exclude large road snaps and recollect the smaller matrix if necessary.
    removed = []
    for attempt in range(2):
        coords = ';'.join(f"{r['longitude']:.6f},{r['latitude']:.6f}" for r in locations)
        observations = []
        responses = []
        for start in range(0, len(locations), 25):
            params = dict(annotations='distance,duration', sources=';'.join(map(str,range(start,min(start+25,len(locations))))))
            table, meta = cached_osrm(SERVER+'/table/v1/driving/'+coords+'?'+urlencode(params), f'table_{start}')
            observations.append(meta)
            responses.append((start, table))
        bad = {r['id'] for r, w in zip(locations, responses[0][1]['destinations']) if w['distance'] > CONTROLS['max_snap_m']}
        if not bad:
            tables = observations
            break
        if attempt == 1 or any(r['kind']=='endpoint' and r['id'] in bad for r in locations):
            raise ValueError(f'Locations need road-access review: {sorted(bad)}')
        removed.extend(r for r in locations if r['id'] in bad)
        locations = [r for r in locations if r['id'] not in bad]
    for row, waypoint in zip(locations, responses[0][1]['destinations']):
        row.update(osrm_snap_m=waypoint['distance'], osrm_snapped_longitude=waypoint['location'][0],
                   osrm_snapped_latitude=waypoint['location'][1])
    graph = nx.DiGraph(name='LA–NY sampled OSRM charger-leg network')
    for row in locations:
        graph.add_node(row['id'], **row, pos=(row['longitude'], row['latitude']))
    rho = vehicle_parameters(config)['consumption_kwh_per_km']
    for start, table in responses:
        for local, times in enumerate(table['durations']):
            origin = locations[start+local]['id']
            for target_index, seconds in enumerate(times):
                target = locations[target_index]['id']
                metres = table['distances'][local][target_index]
                if origin != target and seconds is not None and metres is not None and metres > 0 and seconds > 0:
                    graph.add_edge(origin,target,distance_km=metres/1000,time_min=seconds/60,
                                   energy_kwh=rho*metres/1000, speed_kph=3.6*metres/seconds)
    provenance = dict(controls=CONTROLS, selection_audit=audit, removed_large_snap_nodes=removed,
        source_collection_manifest_sha256=hashlib.sha256((SOURCE/'manifest.json').read_bytes()).hexdigest(),
        config_sha256=config['config_sha256'], osrm_tables=tables,
        limitation='Sampled station-leg network; each OSRM leg is driven without charging internally. Not a detailed physical-road graph or a globally optimal US itinerary.',
        access_assumption='OSRM snapped road points represent station access within 100 m; local driveway/parking travel and actual entrance access are unverified.')
    save_json('selected_locations.json',locations)
    save_json('road_graph.json',dict(nodes=locations, edges=[dict(source=u,target=v,**d) for u,v,d in graph.edges(data=True)], provenance=provenance))
    save_json('road_manifest.json',provenance)
    return graph, provenance


def collect_plan_geometry(graph, route):
    coords=';'.join(f"{graph.nodes[node]['longitude']:.6f},{graph.nodes[node]['latitude']:.6f}" for node in route)
    observation,meta=cached_osrm(SERVER+'/route/v1/driving/'+coords+'?overview=full&geometries=geojson&steps=false&continue_straight=false','chosen_route')
    return observation,meta
