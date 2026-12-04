"""Problem 2 inputs and inner grid router. Only the final experiment is exposed."""
import sys,os,json,hashlib,ctypes,subprocess,math,shutil,tempfile
sys.dont_write_bytecode=True
from pathlib import Path
from itertools import combinations
from collections import defaultdict
import numpy as np
import networkx as nx
from ev_model import load_model_config,vehicle_parameters
ROOT=Path(__file__).resolve().parent
PROJECT=ROOT.parent
OUT=PROJECT/'data/placement';ASSETS=PROJECT/'results/assets/placement'
CONTROL=json.loads((ROOT/'experiment_config.json').read_text())
SEEDS=CONTROL['seeds'];DENSITIES=CONTROL['densities']
POWER_CHOICES=[50,75,100,150,250];STEP=CONTROL['step'];NEW_POWER=CONTROL['new_station_kw']

def compile_solver():
 source=ROOT/'placement_solver.cpp';cache=Path(tempfile.gettempdir())/'21393-problem2-solver';cache.mkdir(exist_ok=True)
 binary=cache/('solver_'+hashlib.sha256(source.read_bytes()).hexdigest()[:16]+('.dylib' if sys.platform=='darwin' else '.so'))
 if not binary.exists():
  compiler=os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++')
  if not compiler:raise RuntimeError('A C++17 compiler (clang++ or g++) is required.')
  subprocess.run([compiler,'-std=c++17','-O3','-shared','-fPIC',str(source),'-o',str(binary)],check=True)
 lib=ctypes.CDLL(str(binary));f=lib.placement_times
 ip=ctypes.POINTER(ctypes.c_int);dp=ctypes.POINTER(ctypes.c_double)
 f.argtypes=[ctypes.c_int,ctypes.c_int,ip,ip,ip,dp,dp,ctypes.c_int,ctypes.c_int,ctypes.c_double,ctypes.c_int,ctypes.c_int,ctypes.c_int,ip,dp]
 return f

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def clean(x):
 if isinstance(x,dict):return {str(k):clean(v) for k,v in x.items()}
 if isinstance(x,(list,tuple)):return [clean(v) for v in x]
 if isinstance(x,(np.integer,)):return int(x)
 if isinstance(x,(np.floating,float)):return float(x) if math.isfinite(x) else None
 return x

def save(path,x):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(clean(x),indent=2,allow_nan=False)+'\n')

class Router:
 def __init__(self,graph,step=STEP):
  self.graph=graph;self.nodes=list(graph);self.index={u:i for i,u in enumerate(self.nodes)}
  self.step=step;vehicle=vehicle_parameters(load_model_config());self.cap=round(vehicle['battery_kwh']/step);self.reserve=round(vehicle['battery_kwh']*vehicle['reserve_fraction']/step)
  offsets=[0];targets=[];units=[];minutes=[]
  for u in self.nodes:
   for v,e in graph[u].items():
    targets.append(self.index[v]);units.append(math.ceil(e['energy_kwh']/step));minutes.append(e['time_min'])
   offsets.append(len(targets))
  self.offsets=np.array(offsets,dtype=np.int32);self.targets=np.array(targets,dtype=np.int32);self.units=np.array(units,dtype=np.int32);self.minutes=np.array(minutes,dtype=np.float64)
  self.powers=np.array([min(250,graph.nodes[u].get('power_kw',0) or 0) if graph.nodes[u].get('has_charger') else 0 for u in self.nodes],dtype=np.float64)
  self.f=compile_solver()
 def evaluate(self,selected,demands,soc):
  powers=self.powers.copy()
  for u in selected:powers[self.index[u]]=NEW_POWER
  bysource=defaultdict(list)
  for i,(s,d) in enumerate(demands):bysource[s].append((i,d))
  times=np.full(len(demands),np.inf);ip=ctypes.POINTER(ctypes.c_int);dp=ctypes.POINTER(ctypes.c_double)
  for source,items in bysource.items():
   dest=np.array([self.index[d] for _,d in items],dtype=np.int32);answer=np.empty(len(self.nodes),dtype=np.float64)
   self.f(len(self.nodes),len(self.targets),self.offsets.ctypes.data_as(ip),self.targets.ctypes.data_as(ip),self.units.ctypes.data_as(ip),self.minutes.ctypes.data_as(dp),powers.ctypes.data_as(dp),self.cap,self.reserve,self.step,self.index[source],round(soc*self.cap),len(dest),dest.ctypes.data_as(ip),answer.ctypes.data_as(dp))
   for i,d in items:times[i]=answer[self.index[d]]
  return times

def corridor():
 g=nx.DiGraph();powers={'u2':50,'u5':75,'l2':150,'l5':150}
 for row,y in [('u',1),('l',0)]:
  for j in range(8):
   u=f'{row}{j}';g.add_node(u,pos=(j,y),has_charger=u in powers,power_kw=powers.get(u))
 rho=vehicle_parameters(load_model_config())['consumption_kwh_per_km']
 def road(u,v,km,forward,back):
  for a,b,speed in [(u,v,forward),(v,u,back)]:g.add_edge(a,b,distance_km=km,speed_kph=speed,time_min=60*km/speed,energy_kwh=rho*km)
 for j,km in enumerate([80,90,70,100,80,90,80]):
  road(f'u{j}',f'u{j+1}',km,100,90)
  road(f'l{j}',f'l{j+1}',km+10,80,85)
 for j,km in [(0,25),(3,35),(5,30),(7,25)]:road(f'u{j}',f'l{j}',km,60,65)
 candidates=['u1','u4','u6','l1','l4','l6'];terminals=['u0','l0','u3','l3','u7','l7']
 demands=[(s,d) for s in terminals for d in terminals if s!=d]
 return g,candidates,demands

def random_map(n,seed):
 g=nx.DiGraph();rng=np.random.default_rng(seed);candidate_rng=np.random.default_rng(seed+100)
 candidates=sorted(map(int,candidate_rng.choice(n,8,replace=False)))
 draws=np.random.default_rng(seed+1).random(n);powers=np.random.default_rng(seed+2).choice(POWER_CHOICES,n)
 for u in range(n):g.add_node(u,station_draw=float(draws[u]),potential_power=float(powers[u]),has_charger=False,power_kw=None)
 links=set(nx.fast_gnp_random_graph(n,min(1,2/(n-1)),seed=seed+3).edges())
 for u in range(1,n):links.add(tuple(sorted((int(rng.integers(u)),u))))
 road_rng=np.random.default_rng(seed+4);rho=vehicle_parameters(load_model_config())['consumption_kwh_per_km']
 for u,v in sorted(links):
  km=float(road_rng.choice([70,80,90,100,110,120]))
  for a,b in [(u,v),(v,u)]:
   speed=float(road_rng.choice([60,80,100]));g.add_edge(a,b,distance_km=km,speed_kph=speed,time_min=60*km/speed,energy_kwh=rho*km)
 pool=[(s,d) for s in range(n) for d in range(n) if s!=d]
 return g,candidates,pool

def set_density(g,candidates,density):
 g=g.copy()
 for u in g:
  flag=u not in candidates and g.nodes[u]['station_draw']<density
  g.nodes[u].update(has_charger=flag,power_kw=g.nodes[u]['potential_power'] if flag else None)
 return g

def configurations(candidates):return [()] + [(u,) for u in candidates]+list(combinations(candidates,2))

def export_instance(g,candidates,demands):return dict(nodes=[dict(id=u,**d) for u,d in g.nodes(data=True)],roads=[dict(source=u,target=v,**d) for u,v,d in g.edges(data=True)],candidates=candidates,demands=demands)
