"""Reproduce only the final 16-node + 100 x 60-node placement experiment."""
import sys,os
sys.dont_write_bytecode=True
for key in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS']:os.environ.setdefault(key,'1')
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import multiprocessing as mp
import argparse,json,time
import numpy as np
import pandas as pd
from .placement_model import (ROOT,PROJECT,OUT,CONTROL,Router,corridor,random_map,set_density,
    configurations,export_instance,compile_solver,sha,save)

DENSITIES=CONTROL['densities'];SOC=CONTROL['soc'];N=CONTROL['n']

def signature():
    files=[ROOT/'placement_solver.cpp',ROOT/'placement_model.py',ROOT/'run_experiment.py',
        PROJECT/'ev_model.py',PROJECT/'model_config.json',ROOT/'experiment_config.json']
    return ''.join(sha(path) for path in files)


def summarize(seed,candidates,times):
    selections=configurations(candidates);mask=np.isfinite(times[:,0,:]).all(axis=0)
    assert times.shape==(2,37,3540) and mask.any() and not np.isnan(times).any()
    assert np.all(times[1]<=times[0]+1e-7)
    lookup={s:i for i,s in enumerate(selections)};rows=[]
    for di,density in enumerate(DENSITIES):
        for i,selected in enumerate(selections):
            for u in candidates:
                larger=tuple(v for v in candidates if v in set(selected)|{u})
                if len(larger)<=2:assert np.all(times[di,lookup[larger]]<=times[di,i]+1e-7)
            assert np.isfinite(times[di,i,mask]).all()
            rows.append(dict(study='random',n=N,seed=seed,density=density,soc=SOC,
                step=CONTROL['step'],sites='|'.join(map(str,selected)) or 'none',h=len(selected),
                mean_min=float(times[di,i,mask].mean()),coverage=float(np.isfinite(times[di,i]).mean()),
                covered=int(np.isfinite(times[di,i]).sum()),common_demands=int(mask.sum()),raw_demands=3540))
    return rows

def worker(seed,force=False):
    started=time.perf_counter();g,k,demands=random_map(N,seed)
    assert len(demands)==3540
    path=OUT/'raw'/f'map_{seed}.npz';sig=signature();cached=False
    if path.exists() and not force:
        with np.load(path,allow_pickle=False) as z:
            if str(z['signature'])==sig:
                times=z['times'].copy();cached=True
    if not cached:
        arrays=[]
        for density in DENSITIES:
            router=Router(set_density(g,k,density))
            arrays.append(np.array([router.evaluate(s,demands,SOC) for s in configurations(k)]))
        times=np.array(arrays)
        temporary=path.with_suffix('.tmp.npz')
        np.savez_compressed(temporary,times=times,candidates=np.array(k),signature=np.array(sig))
        temporary.replace(path)
    return dict(seed=seed,rows=summarize(seed,k,times),cached=cached,seconds=time.perf_counter()-started)

def corridor_rows():
    g,k,demands=corridor();router=Router(g)
    times=np.array([router.evaluate(s,demands,SOC) for s in configurations(k)])
    mask=np.isfinite(times[0]);assert mask.sum()==22
    rows=[]
    for i,s in enumerate(configurations(k)):
        rows.append(dict(study='corridor',n=16,seed=0,density=0.,soc=SOC,step=CONTROL['step'],
            sites='|'.join(s) or 'none',h=len(s),mean_min=float(times[i,mask].mean()),
            coverage=float(np.isfinite(times[i]).mean()),covered=int(np.isfinite(times[i]).sum()),
            common_demands=int(mask.sum()),raw_demands=len(demands)))
    return rows

def input_snapshot():
    g,k,demands=corridor();records=[dict(id='corridor',**export_instance(g,k,demands))]
    for seed in CONTROL['seeds']:
        g,k,_=random_map(N,seed);record=export_instance(g,k,[]);record.pop('demands')
        record.update(id=f'random-60-{seed}',demand_definition='All 3540 ordered pairs of distinct vertices')
        records.append(record)
    return records

def run(workers=4,force=False):
    begin=time.perf_counter();(OUT/'raw').mkdir(parents=True,exist_ok=True);compile_solver()
    rows=corridor_rows();timings=[]
    with ProcessPoolExecutor(max_workers=workers,mp_context=mp.get_context('spawn')) as pool:
        for i,result in enumerate(pool.map(partial(worker,force=force),CONTROL['seeds'],chunksize=1),1):
            rows.extend(result['rows']);timings.append({k:v for k,v in result.items() if k!='rows'})
            if i%10==0:print(f'Completed {i}/100 maps',flush=True)
    assert len(rows)==7422
    pd.DataFrame(rows).to_csv(OUT/'configurations.csv',index=False)
    save(OUT/'instances.json',input_snapshot())
    pd.DataFrame(timings).to_csv(OUT/'timings.csv',index=False)
    save(OUT/'manifest.json',dict(status='complete',random_maps=100,seeds=CONTROL['seeds'],
        n=N,soc=SOC,densities=DENSITIES,grid_step=CONTROL['step'],new_station_kw=CONTROL['new_station_kw'],
        demand='All 3540 ordered distinct pairs per random map; 30 controlled-network pairs',
        common_time_population='Intersection of baseline-feasible pairs across the two station densities',
        storage='NPZ times[2,37,3540]; OD index s*59+d-(d>s)',
        solver_sha256=sha(ROOT/'placement_solver.cpp'),generator_sha256=sha(ROOT/'placement_model.py'),
        runner_sha256=sha(__file__),model_sha256=sha(PROJECT/'model_config.json'),
        controls_sha256=sha(ROOT/'experiment_config.json'),instances_sha256=sha(OUT/'instances.json'),
        elapsed_seconds=time.perf_counter()-begin,workers=workers))
    print(f'Complete: 7422 configurations, {time.perf_counter()-begin:.1f} seconds',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--force',action='store_true',help='Recompute all routing answers without using the cache')
    args=parser.parse_args();run(args.workers,args.force)
