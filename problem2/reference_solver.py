"""Independent Python state-search reference for the final 50%-SOC experiment."""
from heapq import heappush,heappop
import math

def reference(graph,selected,source):
 cap,reserve,step=300,30,.25
 distances={(source,150):0.};queue=[(0.,source,150)];answer={}
 while queue:
  elapsed,u,b=heappop(queue)
  if elapsed!=distances[u,b]:continue
  if u not in answer:answer[u]=elapsed
  power=150 if u in selected else ((graph.nodes[u]['power_kw'] or 0) if graph.nodes[u]['has_charger'] else 0)
  actions=[]
  if power and b<cap:actions.append((u,b+1,60*step/min(power,250)))
  for v,e in graph[u].items():
   energy=math.ceil(e['energy_kwh']/step)
   if b-energy>=reserve:actions.append((v,b-energy,e['time_min']))
  for v,energy,minutes in actions:
   candidate=elapsed+minutes
   if candidate<distances.get((v,energy),math.inf):
    distances[v,energy]=candidate;heappush(queue,(candidate,v,energy))
 return answer
