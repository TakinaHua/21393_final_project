// Exact implicit Dijkstra for multiple destinations sharing one source/SOC.
#include <vector>
#include <queue>
#include <tuple>
#include <cmath>
#include <limits>
#include <algorithm>
extern "C" int placement_times(int n,int m,const int* offsets,const int* targets,
 const int* units,const double* minutes,const double* power,int cap,int reserve,
 double step,int source,int initial,int nt,const int* destinations,double* answer){
 const double inf=std::numeric_limits<double>::infinity();
 std::vector<double> dist(n*(cap+1),inf);std::vector<bool> pending(n,false);
 std::fill(answer,answer+n,inf);int remaining=0;
 for(int k=0;k<nt;++k)if(!pending[destinations[k]]){pending[destinations[k]]=true;++remaining;}
 using Entry=std::pair<double,int>;
 std::priority_queue<Entry,std::vector<Entry>,std::greater<Entry>> queue;
 int start=source*(cap+1)+initial;dist[start]=0;queue.push({0,start});
 auto relax=[&](int state,double value){if(value<dist[state]){dist[state]=value;queue.push({value,state});}};
 while(!queue.empty()){
  auto [elapsed,state]=queue.top();queue.pop();if(elapsed!=dist[state])continue;
  int node=state/(cap+1),battery=state%(cap+1);
  if(pending[node]){pending[node]=false;answer[node]=elapsed;if(--remaining==0)break;}
  if(power[node]>0&&battery<cap)relax(state+1,elapsed+60*step/power[node]);
  for(int e=offsets[node];e<offsets[node+1];++e){
   int b=battery-units[e];if(b>=reserve)relax(targets[e]*(cap+1)+b,elapsed+minutes[e]);
  }
 }
 return 0;
}
