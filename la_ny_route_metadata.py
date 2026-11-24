"""Explain feasibility on the sampled LA–NY leg network, without new API calls."""
from collections import deque
from math import ceil
import json

import pandas as pd


def reachable_energy(roads, source, initial_units, destination):
    """Feasibility only: keep the highest arrival battery seen at each location.

    Extra battery cannot hurt under the constant-power model. At an available
    charger, a feasible arrival may recharge to capacity before continuing.
    Stop at first arrival at the destination. This does not optimize time.
    """
    best = {source: initial_units}
    queue = deque([source])
    while queue:
        node = queue.popleft()
        if node == destination:
            continue
        departure = roads.capacity if node in roads.chargers else best[node]
        for leg in roads.outgoing[node]:
            arrival = departure - leg.units
            if arrival >= roads.reserve and arrival > best.get(leg.target, -1):
                best[leg.target] = arrival
                queue.append(leg.target)
    return best


def build_route_metadata(roads, answer, replay, road_provenance, collection_manifest):
    """Return tables for sampled stations, actual departures and next-leg options."""
    graph, step = roads.graph, roads.step
    source, destination = answer['source'], answer['destination']
    initial = answer['states'][0][1]
    reachable = reachable_energy(roads, source, initial, destination)
    can_finish = {n: destination in reachable_energy(roads, n, roads.capacity, destination)
                  for n in roads.chargers}
    can_finish[destination] = True
    chosen_stations = {s['node'] for s in replay['stops']}
    station_rows = []
    for node in sorted(roads.chargers):
        data = graph.nodes[node]
        reachable_here = node in reachable
        station_rows.append(dict(id=node, afdc_id=data['afdc_id'], name=data['name'], city=data['city'], state=data['state'],
            longitude=data['longitude'], latitude=data['latitude'], connector=data['connector'],
            network=data['network'], reported_power_kw=data['reported_max_power_kw'],
            effective_power_kw=min(data['reported_max_power_kw'],roads.config['vehicle']['peak_kw']),
            access_hours=data['access_hours'], date_last_confirmed=data['date_last_confirmed'],
            road_snap_m=data['osrm_snap_m'], corridor_offset_km=data['corridor_offset_km'],
            reachable_from_trip_start_grid=reachable_here,
            can_finish_after_charging_grid=can_finish[node],
            on_some_feasible_trip_grid=reachable_here and can_finish[node],
            chosen_charging_stop=node in chosen_stations))
    departures, options = [], []
    battery = initial * step
    elapsed = distance = 0.0
    charge_at_visit = 0.0
    for index, action in enumerate(answer['actions']):
        before, after = answer['states'][index:index+2]
        if action[0] == 'charge':
            target = after[1] * step
            extra = max(0.0, target-battery)
            elapsed += extra / step * roads.charge_cost[before[0]]
            charge_at_visit += extra
            battery += extra
            continue
        leg = action[1]
        node, grid_departure = before
        number = len(departures)+1
        data = graph.nodes[node]
        departure = dict(departure=number, node=node, name=data['name'], city=data['city'], state=data['state'],
            next_node=leg.target, next_name=graph.nodes[leg.target]['name'],
            elapsed_departure_min=elapsed, distance_before_km=distance,
            grid_departure_kwh=grid_departure*step, replay_departure_kwh=battery,
            grid_departure_soc=grid_departure/roads.capacity, charged_here_kwh=charge_at_visit,
            chosen_leg_km=leg.distance_km, chosen_leg_min=leg.minutes,
            chosen_arrival_grid_kwh=(grid_departure-leg.units)*step,
            chosen_arrival_replay_kwh=battery-graph[node][leg.target]['energy_kwh'])
        for candidate in sorted(roads.chargers | {destination}):
            if candidate == node:
                continue
            target = graph.nodes[candidate]
            edge = graph.get_edge_data(node,candidate)
            if edge is None:
                options.append(dict(departure=number, from_id=node, from_name=data['name'], candidate_id=candidate,
                    candidate_name=target['name'], city=target['city'], state=target['state'],
                    is_destination=candidate==destination, chosen_next=candidate==leg.target,
                    reachable_on_planned_grid_battery=False, reachable_on_replay_battery=False,
                    feasible_continuation_grid=False, reason='no_observed_direct_leg'))
                continue
            energy = edge['energy_kwh']
            units = ceil(energy/step)
            grid_arrival = (grid_departure-units)*step
            actual_arrival = battery-energy
            reachable_grid = grid_departure-units >= roads.reserve
            in_full_range = units <= roads.capacity-roads.reserve
            reason = ('reachable' if reachable_grid else 'insufficient_planned_departure_energy'
                      if in_full_range else 'exceeds_full_charge_budget')
            options.append(dict(departure=number, from_id=node, from_name=data['name'], candidate_id=candidate,
                candidate_name=target['name'], city=target['city'], state=target['state'],
                is_destination=candidate==destination, chosen_next=candidate==leg.target,
                distance_km=edge['distance_km'], driving_min=edge['time_min'],
                energy_kwh=energy, conservative_energy_kwh=units*step,
                minimum_departure_kwh=(units+roads.reserve)*step,
                additional_to_planned_departure_kwh=max(0,units+roads.reserve-grid_departure)*step,
                grid_arrival_kwh=grid_arrival, replay_arrival_kwh=actual_arrival,
                grid_reserve_margin_kwh=grid_arrival-roads.reserve*step,
                replay_reserve_margin_kwh=actual_arrival-roads.reserve*step,
                feasible_from_full_charge_grid=in_full_range,
                reachable_on_planned_grid_battery=reachable_grid,
                reachable_on_replay_battery=actual_arrival>=roads.reserve*step-1e-8,
                can_finish_after_charging_grid=can_finish[candidate],
                feasible_continuation_grid=reachable_grid and can_finish[candidate],
                effective_power_kw=min(target['power_kw'],roads.config['vehicle']['peak_kw']) if target['has_charger'] else None,
                reason=reason))
        relevant = [o for o in options if o['departure']==number]
        departure['reachable_station_alternatives_grid'] = sum(o['reachable_on_planned_grid_battery'] and not o['is_destination'] and not o['chosen_next'] for o in relevant)
        departure['feasible_next_choices_grid'] = sum(o['feasible_continuation_grid'] for o in relevant)
        departures.append(departure)
        battery -= graph[node][leg.target]['energy_kwh']
        elapsed += leg.minutes
        distance += leg.distance_km
        charge_at_visit = 0.0
    audit = road_provenance['selection_audit']
    removed = road_provenance['removed_large_snap_nodes']
    summary = dict(scope='Feasibility only in the selected observed leg network; no live availability or national-network optimality claim.',
        definitions=dict(reachable_station='Can reach the station from LA with reserve, allowing earlier charging at selected chargers.',
            feasible_station='Reachable before first arrival in NY and can subsequently reach NY, allowing partial/full charging at selected chargers.',
            next_leg_reachable='One observed no-charge leg fits the planned departure battery and reserve.',
            feasible_next_choice='Next leg is grid-reachable and a subsequent route to NY exists with selected charging.',
            replay_reachable='Fits the higher-precision unrounded replay departure energy; may differ from grid reachability.',
            not_chosen='Not selected by the optimal sampled-grid itinerary; does not imply infeasibility.',
            reserve_margin='Arrival energy minus the minimum reserve. Negative values mean that candidate leg is infeasible at this departure.'),
        source_station_records=collection_manifest['station_count'], source_dc_fast_stations=collection_manifest['dc_fast_station_count'],
        eligible_corridor_candidates=audit['eligible_corridor_candidates'], candidate_filter_exclusions=audit['exclusions'],
        eligible_corridor_stations_not_sampled=audit['eligible_corridor_candidates']-audit['selected_chargers'],
        pre_snap_selected_chargers=audit['selected_chargers'], removed_large_snap_count=len(removed), removed_large_snap_nodes=removed,
        sampled_chargers=len(roads.chargers), sampled_noncharging_nodes=len(graph)-len(roads.chargers),
        reachable_sampled_chargers=sum(r['reachable_from_trip_start_grid'] for r in station_rows),
        feasible_sampled_chargers=sum(r['on_some_feasible_trip_grid'] for r in station_rows),
        chosen_charging_stations=len(chosen_stations), departures=len(departures),
        evaluated_next_leg_options=len(options), config_sha256=roads.config['config_sha256'], step_kwh=step,
        minimum_replay_battery_kwh=replay['minimum_kwh'], reserve_kwh=roads.reserve*step,
        minimum_replay_reserve_margin_kwh=replay['minimum_kwh']-roads.reserve*step,
        final_replay_kwh=battery, reconstructed_replay_time_min=elapsed,
        notes=['Unsampled eligible stations lack collected road edges and are not classified as feasible or infeasible here.',
               'Continuation feasibility does not rank alternative trip times; a reachable alternative can be slower.',
               'Negative arrival energies are hypothetical diagnostics for unreachable choices, never a simulated drive.',
               'Reachability may include backtracking and repeated visits, consistent with the solver model.'])
    return dict(summary=summary, stations=pd.DataFrame(station_rows), departures=pd.DataFrame(departures), options=pd.DataFrame(options))
