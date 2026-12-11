"""Read-only audit: recompute routing, selections, tables and plain figures."""
from pathlib import Path
import sys, os, json, math, time, hashlib, ctypes, subprocess, runpy, shutil, tempfile, argparse
sys.dont_write_bytecode=True
for key in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS']:os.environ[key]='1'
ROOT=Path(__file__).resolve().parent
PROJECT=ROOT.parent
sys.path.insert(0,str(PROJECT))
import numpy as np
import pandas as pd
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
from .placement_model import random_map,corridor,set_density,configurations,Router
from .reference_solver import reference
from . import placement_model as experiment

FINAL=PROJECT/'results/data/placement'
ALL=PROJECT/'data/placement'
ASSETS=PROJECT/'results/assets/placement'
AUDIT=Path(tempfile.gettempdir())/('21393-new-p2-audit-'+hashlib.sha256(str(PROJECT).encode()).hexdigest()[:8]);AUDIT.mkdir(parents=True,exist_ok=True)
LIB=AUDIT/('fresh_solver.dylib' if sys.platform=='darwin' else 'fresh_solver.so')
TOL=1e-7
STRICT_FIGURES=False

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def fresh_library():
    lib=ctypes.CDLL(str(LIB));f=lib.placement_times
    ip=ctypes.POINTER(ctypes.c_int);dp=ctypes.POINTER(ctypes.c_double)
    f.argtypes=[ctypes.c_int,ctypes.c_int,ip,ip,ip,dp,dp,ctypes.c_int,ctypes.c_int,
        ctypes.c_double,ctypes.c_int,ctypes.c_int,ctypes.c_int,ip,dp]
    return f

def recalculate(seed):
    # Always compute from roads with a freshly compiled library, never reuse NPZ.
    experiment.compile_solver=fresh_library
    g,k,_=random_map(60,seed)
    demands=[(s,d) for s in range(60) for d in range(60) if s!=d]
    selections=configurations(k);fresh=[]
    for alpha in [.15,.35]:
        router=Router(set_density(g,k,alpha))
        fresh.append(np.array([router.evaluate(s,demands,.5) for s in selections]))
    fresh=np.array(fresh)
    with np.load(ALL/'raw'/f'map_{seed}.npz') as z:
        old=z['times'];assert list(z['candidates'])==k
    assert np.array_equal(np.isfinite(fresh),np.isfinite(old)),seed
    finite=np.isfinite(old)
    err=float(np.abs(fresh[finite]-old[finite]).max())
    assert err<TOL,(seed,err)
    assert np.all(fresh[1]<=fresh[0]+TOL)
    mask=np.isfinite(fresh[:,0,:]).all(axis=0);assert mask.any()
    rows=[]
    for di,alpha in enumerate([.15,.35]):
        for si,selected in enumerate(selections):
            rows.append(dict(study='random',n=60,seed=seed,density=alpha,soc=.5,step=.25,
                sites='|'.join(map(str,selected)) or 'none',h=len(selected),
                covered=int(np.isfinite(fresh[di,si]).sum()),coverage=float(np.isfinite(fresh[di,si]).mean()),
                mean_min=float(fresh[di,si,mask].mean()),common_demands=int(mask.sum()),raw_demands=3540))
    return rows,err,dict(seed=seed,roads=len(g.edges),candidates=k)

def audit_corridor():
    experiment.compile_solver=fresh_library
    g,k,demands=corridor();selections=configurations(k)
    # This network is rebuilt independently of the plotting generator.
    expected_edges={}
    def edge(u,v,km,fwd,rev):
        rho=26/(100*1.609344)
        for a,b,speed in [(u,v,fwd),(v,u,rev)]:
            expected_edges[a,b]=(km,speed,60*km/speed,rho*km)
    for j,km in enumerate([80,90,70,100,80,90,80]):
        edge(f'u{j}',f'u{j+1}',km,100,90);edge(f'l{j}',f'l{j+1}',km+10,80,85)
    for j,km in [(0,25),(3,35),(5,30),(7,25)]:edge(f'u{j}',f'l{j}',km,60,65)
    assert set(g.edges)==set(expected_edges) and len(g.edges)==36
    for uv,values in expected_edges.items():
        assert np.allclose([g.edges[uv][n] for n in ['distance_km','speed_kph','time_min','energy_kwh']],values)
    times=[];independent=0
    for s in selections:
        router=Router(g);actual=router.evaluate(s,demands,.5)
        bysource={u:reference(g,s,u) for u in dict(demands)}
        expected=np.array([bysource[u].get(v,np.inf) for u,v in demands])
        assert np.allclose(actual,expected,atol=TOL,rtol=1e-10)
        times.append(expected);independent+=len(demands)
    times=np.array(times);mask=np.isfinite(times[0]);assert mask.sum()==22
    rows=[]
    for i,s in enumerate(selections):
        rows.append(dict(study='corridor',n=16,seed=0,density=0.,soc=.5,step=.25,
            sites='|'.join(s) or 'none',h=len(s),covered=int(np.isfinite(times[i]).sum()),
            coverage=float(np.isfinite(times[i]).mean()),mean_min=float(times[i,mask].mean()),
            common_demands=22,raw_demands=30))
    return rows,independent

def archived(seed):
    from .run_experiment import summarize
    g,k,_=random_map(60,seed)
    with np.load(ALL/'raw'/f'map_{seed}.npz',allow_pickle=False) as z:
        times=z['times'];assert list(z['candidates'])==k
    return summarize(seed,k,times),0.,dict(seed=seed,roads=len(g.edges),candidates=k)

def main(rerun=False):
    begin=time.perf_counter();report={'status':'running','checks':[]}
    manifest=json.loads((ALL/'manifest.json').read_text());seeds=manifest['seeds']
    assert len(seeds)==len(set(seeds))==100
    for key,name in [('solver_sha256','placement_solver.cpp'),('generator_sha256','placement_model.py'),('runner_sha256','run_experiment.py')]:
        assert manifest[key]==digest(ROOT/name)
    assert manifest['model_sha256']==digest(PROJECT/'model_config.json')
    assert manifest['controls_sha256']==digest(ROOT/'experiment_config.json')
    assert manifest['instances_sha256']==digest(ALL/'instances.json')
    before={p:digest(p) for p in FINAL.glob('*.csv')}
    subprocess.run([(os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++')),'-std=c++17','-O3','-shared','-fPIC',str(ROOT/'placement_solver.cpp'),'-o',str(LIB)],check=True)
    rows=[];max_error=0.;maps=[]
    with ProcessPoolExecutor(max_workers=4,mp_context=mp.get_context('spawn')) as pool:
        for i,(local,err,metadata) in enumerate(pool.map(recalculate if rerun else archived,seeds,chunksize=1),1):
            rows.extend(local);max_error=max(max_error,err);maps.append(metadata)
            if i%10==0:print(f'Checked {i}/100 maps'+(f'; fresh maximum error {max_error:.3g} min' if rerun else ' from complete raw arrays'),flush=True)
    cor,independent=audit_corridor();rows=cor+rows
    report.update(raw_random_trip_answers_checked=100*2*37*3540,fresh_random_trip_answers=100*2*37*3540 if rerun else 0,fresh_max_error_min=max_error if rerun else None,
        independent_corridor_trip_answers=independent)
    print('Controlled network: all 22 configurations independently reproduced',flush=True)
    actual=pd.DataFrame(rows)
    saved=pd.read_csv(FINAL/'configurations.csv')
    keys=['study','seed','density','sites']
    joined=actual.merge(saved,on=keys,suffixes=('_new','_saved'),validate='one_to_one')
    assert len(joined)==len(actual)==len(saved)==7422
    for name in ['n','soc','step','h','covered','coverage','mean_min','common_demands','raw_demands']:
        assert np.allclose(joined[name+'_new'],joined[name+'_saved'],atol=TOL,rtol=1e-10),name
    report['configurations_recomputed']=len(actual)
    # Independent table of constrained minima; does not call placement_tradeoff.analyze.
    checks=[];frontier=[]
    for ident,group in actual.groupby(['study','seed','density']):
        study,seed,alpha=ident
        for h in [1,2]:
            choices=group[group.h==h];lowest=choices.mean_min.min()
            free=choices[choices.mean_min<=lowest+TOL]
            for r in choices.itertuples():
                dominated=any((o.mean_min<=r.mean_min+TOL and o.covered>=r.covered and
                    (o.mean_min<r.mean_min-TOL or o.covered>r.covered)) for o in choices.itertuples())
                frontier.append((study,seed,alpha,h,r.sites,not dominated))
            for gamma in [0.,.8,.9,1.]:
                required=math.ceil(gamma*int(group.raw_demands.iloc[0])-1e-9)
                ok=choices[choices.covered>=required]
                r=dict(study=study,seed=seed,density=alpha,h=h,gamma=gamma,feasible=len(ok)>0)
                if len(ok):
                    best=ok.mean_min.min();ties=ok[ok.mean_min<=best+TOL]
                    selected=ties.sort_values(['covered','sites'],ascending=[False,True]).iloc[0]
                    r.update(sites=selected.sites,mean_min=selected.mean_min,covered=int(selected.covered),
                        cost_min=max(0.,selected.mean_min-lowest),requires_change=bool((free.covered<required).all()),
                        all_time_optimal_sites=';'.join(sorted(ties.sites)))
                checks.append(r)
    decisions=pd.DataFrame(checks);stored=pd.read_csv(FINAL/'decisions.csv')
    join=decisions.merge(stored,on=['study','seed','density','h','gamma'],suffixes=('_new','_saved'),validate='one_to_one')
    assert len(join)==1608 and (join.feasible_new==join.feasible_saved).all()
    ok=join[join.feasible_new]
    for n in ['mean_min','covered','cost_min']:assert np.allclose(ok[n+'_new'],ok[n+'_saved'],atol=TOL,rtol=1e-10),n
    for n in ['sites','requires_change','all_time_optimal_sites']:assert (ok[n+'_new']==ok[n+'_saved']).all(),n
    stored_frontier=pd.read_csv(FINAL/'pareto.csv').set_index(['study','seed','density','h','sites'])
    assert len(frontier)==len(stored_frontier)
    for *key,value in frontier:assert bool(stored_frontier.loc[tuple(key),'nondominated'])==value
    summary=pd.read_csv(FINAL/'summary.csv')
    for r in summary.itertuples():
        g=decisions[(decisions.study=='random')&(decisions.density==r.density)&(decisions.h==r.h)&(decisions.gamma==r.gamma)]
        valid=g[g.feasible]
        assert len(g)==r.maps==100 and len(valid)==r.feasible_maps
        assert int(valid.requires_change.sum())==r.change_maps
        assert math.isclose(float(valid.cost_min.mean()),r.mean_cost_min,abs_tol=TOL)
    report.update(decisions_recomputed=len(decisions),summary_rows_checked=len(summary),pareto_configurations_checked=len(frontier))
    # Additional Python-only route checks, including five widely spaced seeds.
    independent=0
    for index in [0,1,2,50,99]:
        seed=seeds[index];g,k,_=random_map(60,seed);selections=configurations(k)
        with np.load(ALL/'raw'/f'map_{seed}.npz') as z:times=z['times']
        for di,alpha in enumerate([.15,.35]):
            graph=set_density(g,k,alpha)
            for ci in [0,1,36]:
                for source in [0,59]:
                    answer=reference(graph,selections[ci],source)
                    for dest in range(60):
                        if source==dest:continue
                        od=source*59+dest-(dest>source)
                        assert math.isclose(answer.get(dest,np.inf),times[di,ci,od],abs_tol=TOL,rel_tol=1e-10)
                        independent+=1
    report['independent_random_trip_answers']=independent
    # Regenerate the exact plotted objects into temporary files, preserving assets.
    ns=runpy.run_module('problem2.plot_results',run_name='audit_only')
    records={}
    def inspect_figure(fig,name):
        from PIL import Image
        path=AUDIT/f'{name}.png';fig.savefig(path,dpi=220,bbox_inches='tight',pad_inches=.08)
        a=np.asarray(Image.open(path).convert('RGBA'))
        b=np.asarray(Image.open(ASSETS/f'placement_final_{name}.png').convert('RGBA'))
        # Rendering depends on fonts and library versions, so pixel identity is
        # only checked on request (--strict-figures); by default the regenerated
        # figure must have the saved image's size.
        if STRICT_FIGURES:
            assert a.shape==b.shape and np.array_equal(a,b),('figure_pixels',name)
        else:
            assert a.shape[2]==b.shape[2] and abs(a.shape[0]-b.shape[0])<=0.02*b.shape[0] and abs(a.shape[1]-b.shape[1])<=0.02*b.shape[1],('figure_size',name)
        texts=[t.get_text() for ax in fig.axes for t in ax.texts]+[t.get_text() for t in fig.texts]
        records[name]=texts
        import matplotlib.pyplot as plt
        plt.close(fig)
    ns['small_network'].__globals__['save']=inspect_figure
    for name in ['small_network','frontier','large_network','repeated']:ns[name]()
    report['figures_pixel_identical' if STRICT_FIGURES else 'figures_regenerated']=list(records)
    report['figure_labels']=records
    g,k,_=random_map(60,21393);g=set_density(g,k,.15)
    assert len(g)==60 and len(g.edges)==216 and sum(g.nodes[u]['has_charger'] for u in g)==7 and len(k)==8
    assert all(g.has_edge(v,u) for u,v in g.edges)
    report['example_60']=dict(nodes=60,directed_roads=216,existing_stations=7,candidates=k)
    report['controlled_results']=decisions[decisions.study=='corridor'].fillna('').to_dict('records')
    report['example_60_results']=decisions[(decisions.study=='random')&(decisions.seed==21393)&(decisions.density==.15)&(decisions.h==2)].fillna('').to_dict('records')
    for path,old_hash in before.items():assert digest(path)==old_hash,path
    report.update(status='passed',elapsed_seconds=time.perf_counter()-begin,
        checks=['fresh C++ solver compiled from current source',('26,196,000 raw routing answers rerun without cache' if rerun else '26,196,000 saved raw routing answers aggregated and checked'),
        'all configuration means and coverages rederived','all threshold optima, ties, change-required flags and aggregates independently recomputed',
        'independent Python reference searches',('four current figures regenerated with identical pixels' if STRICT_FIGURES else 'four current figures regenerated at the saved image size'),
        'input CSVs unchanged'])
    (FINAL/'validation').mkdir(exist_ok=True)
    (FINAL/'validation/full_audit.json').write_text(json.dumps(report,indent=2))
    print('PASS',json.dumps({k:v for k,v in report.items() if k not in ['figure_labels','controlled_results','example_60_results','checks']},indent=2),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rerun',action='store_true',help='Additionally recompute all raw route answers without cache')
    parser.add_argument('--strict-figures',action='store_true',help='Require regenerated figures to be pixel-identical to the saved PNGs (only reliable with the original fonts and library versions)')
    args=parser.parse_args()
    STRICT_FIGURES=args.strict_figures
    main(args.rerun)
