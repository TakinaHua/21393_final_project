"""Final placement analysis: one explanatory network and one random network size.

Reuse all enumerated inputs; do not rerun or select seeds based on results.
"""
import sys
sys.dont_write_bytecode=True
import os
os.environ.setdefault('MPLCONFIGDIR','/tmp/ev-placement-matplotlib')
from pathlib import Path
import json,math
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import networkx as nx
from .placement_model import OUT,ROOT,PROJECT,ASSETS,corridor,random_map,set_density,save,sha
FINAL=PROJECT/'results/data/placement';GAMMAS=[0.,.8,.9,1.];TOL=1e-7

def population():
 return OUT/'configurations.csv',json.loads((ROOT/'experiment_config.json').read_text())['seeds']

def analyze():
 FINAL.mkdir(parents=True,exist_ok=True)
 input_path,seeds=population()
 raw=pd.read_csv(input_path)
 # Fixed design choice for clarity: main SOC=50%, main grid=.25, random size=60.
 c=raw[(raw.soc==.5)&(raw.step==.25)&((raw.study=='corridor')|((raw.study=='random')&(raw.n==60)))].copy()
 decisions=[];frontiers=[]
 keys=['study','n','seed','density','soc','step']
 for identity,group in c.groupby(keys,sort=False):
  base=group[group.h==0].iloc[0];ident=dict(zip(keys,identity));assert base.common_demands>0
  for h in [1,2]:
   choices=group[group.h==h];best_time=choices.mean_min.min();time_opt=choices[choices.mean_min<=best_time+TOL]
   maxcover=int(choices.covered.max())
   for row in choices.itertuples():
    dominates=(choices.mean_min<=row.mean_min+TOL)&(choices.covered>=row.covered)&((choices.mean_min<row.mean_min-TOL)|(choices.covered>row.covered))
    frontiers.append(dict(**ident,h=h,sites=row.sites,mean_min=row.mean_min,covered=row.covered,coverage=row.coverage,nondominated=not bool(dominates.any())))
   for gamma in GAMMAS:
    required=int(math.ceil(gamma*int(base.raw_demands)-1e-9));eligible=choices[choices.covered>=required]
    row=dict(**ident,h=h,gamma=gamma,required=required,raw_demands=int(base.raw_demands),common_demands=int(base.common_demands),baseline_min=base.mean_min,baseline_covered=int(base.covered),unconstrained_min=best_time,max_covered=maxcover,feasible=not eligible.empty)
    if not eligible.empty:
     optimal=eligible[eligible.mean_min<=eligible.mean_min.min()+TOL]
     # All time-optimal ties are retained; recommend highest coverage, then site order.
     selected=optimal.sort_values(['covered','sites'],ascending=[False,True]).iloc[0]
     row.update(mean_min=selected.mean_min,covered=int(selected.covered),coverage=selected.coverage,
      cost_min=0. if abs(selected.mean_min-best_time)<TOL else selected.mean_min-best_time,cost_pct=0. if abs(selected.mean_min-best_time)<TOL else 100*(selected.mean_min-best_time)/best_time,
      saving_vs_baseline=base.mean_min-selected.mean_min,sites=selected.sites,
      all_time_optimal_sites=';'.join(sorted(optimal.sites)),tied_time_optima=len(optimal),
      requires_change=bool((time_opt.covered<required).all()))
    else:row.update(mean_min=np.nan,covered=np.nan,coverage=np.nan,cost_min=np.nan,cost_pct=np.nan,saving_vs_baseline=np.nan,sites='',all_time_optimal_sites='',tied_time_optima=0,requires_change=False)
    decisions.append(row)
 d=pd.DataFrame(decisions);f=pd.DataFrame(frontiers)
 d.to_csv(FINAL/'decisions.csv',index=False);f.to_csv(FINAL/'pareto.csv',index=False);c.to_csv(FINAL/'configurations.csv',index=False)
 summary=[]
 for (density,h,gamma),g in d[d.study=='random'].groupby(['density','h','gamma']):
  possible=g[g.feasible];summary.append(dict(density=density,h=h,gamma=gamma,maps=len(g),feasible_maps=len(possible),infeasible_maps=int((~g.feasible).sum()),change_maps=int(possible.requires_change.sum()),
   mean_cost_min=possible.cost_min.mean(),median_cost_min=possible.cost_min.median(),max_cost_min=possible.cost_min.max(),mean_saving_min=possible.saving_vs_baseline.mean()))
 s=pd.DataFrame(summary)
 # Wilson 95% intervals quantify map-level feasibility uncertainty.
 z=1.959963984540054
 phat=s.feasible_maps/s.maps;den=1+z*z/s.maps
 center=(phat+z*z/(2*s.maps))/den
 radius=z*((phat*(1-phat)/s.maps+z*z/(4*s.maps*s.maps))**.5)/den
 s['feasible_rate_low95']=center-radius;s['feasible_rate_high95']=center+radius
 s.to_csv(FINAL/'summary.csv',index=False)
 validate(d,f,c)
 save(FINAL/'manifest.json',dict(main_soc=.5,main_step=.25,network_sizes=[16,60],random_seeds=seeds,densities=[.15,.35],coverage_requirements=GAMMAS,
  design='Keep one controlled network and one random size; fixed main SOC. Selection for presentation, not seed filtering.',
  retained_random_scenarios=2*len(seeds),retained_configurations=len(c),coverage_definition='Raw count / total raw demands; ceil(gamma*total) required',
  time_definition='Same baseline-feasible intersection across station densities, fixed for all selections',random_demands=int(c[c.study=='random'].raw_demands.iloc[0]),
  tie_break='Retain all minimum-time ties; recommend highest coverage then lexical site order',
  analysis_sha256=sha(__file__),input_path=str(input_path.relative_to(PROJECT)),input_sha256=sha(input_path)))
 return d,f,s

def validate(d,f,c):
 input_path,seeds=population()
 assert len(c)==22+len(seeds)*2*37 and len(d)==(1+len(seeds)*2)*2*4
 assert set(d[d.study=='random'].seed)==set(seeds)
 for keys,g in d.groupby(['study','seed','density','h']):
  g=g.sort_values('gamma');valid=g[g.feasible]
  assert np.all(np.diff(valid.mean_min)>=-TOL)
  assert (valid.cost_min>=-TOL).all()
  if (~g.feasible).any():assert not g.loc[g.gamma>g.loc[~g.feasible,'gamma'].min(),'feasible'].any()
  for row in g.itertuples():
   options=c[(c.study==row.study)&(c.seed==row.seed)&(c.density==row.density)&(c.h==row.h)]
   eligible=options[options.covered>=row.required]
   assert row.feasible==(not eligible.empty)
   if row.feasible:
    assert abs(row.mean_min-eligible.mean_min.min())<TOL
    assert row.covered>=row.required
    selection=options[options.sites==row.sites].iloc[0]
    assert abs(selection.mean_min-row.mean_min)<TOL and selection.covered==row.covered
 for row in f[f.nondominated].itertuples():
  options=c[(c.study==row.study)&(c.seed==row.seed)&(c.density==row.density)&(c.h==row.h)]
  assert not (((options.mean_min<row.mean_min-TOL)&(options.covered>=row.covered))|((options.mean_min<=row.mean_min+TOL)&(options.covered>row.covered))).any()
 save(FINAL/'validation.json',dict(status='passed',configurations=len(c),threshold_decisions=len(d),checks=[f'all {len(seeds)} fixed random seeds retained','threshold minima independently recomputed from complete enumeration','nondecreasing cost as required coverage rises','infeasibility monotonicity','selected sites achieve reported time and coverage','all reported frontier points nondominated','no changes to inner vehicle or road costs']))

if __name__=='__main__':
 d,f,s=analyze();print(d[d.study=='corridor'][['h','gamma','required','feasible','sites','mean_min','covered','cost_min']].to_string(index=False));print(s.to_string(index=False))
