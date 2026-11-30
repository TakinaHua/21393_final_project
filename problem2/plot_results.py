"""Experimental figures from the saved experiment; no optimization is rerun."""
from pathlib import Path
import sys, os
sys.dont_write_bytecode = True
os.environ.setdefault('MPLCONFIGDIR', '/tmp/ev-placement-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import networkx as nx
import pandas as pd
import numpy as np
from .placement_model import PROJECT, ASSETS, corridor, random_map, set_density

DATA = PROJECT / 'results/data/placement'
ASSETS.mkdir(parents=True,exist_ok=True)
BLUE, AMBER, TEAL = '#386581', '#AF7B3E', '#427D74'
plt.rcParams.update({'font.family':'serif', 'font.serif':['STIXGeneral'],
    'mathtext.fontset':'stix', 'font.size':10, 'axes.titlesize':11,
    'axes.labelsize':10, 'axes.linewidth':.7, 'xtick.labelsize':9,
    'ytick.labelsize':9, 'legend.fontsize':9, 'pdf.fonttype':42,
    'figure.facecolor':'white', 'savefig.facecolor':'white'})

def save(fig, name):
    fig.savefig(ASSETS / f'placement_final_{name}.png', dpi=220, bbox_inches='tight', pad_inches=.08)
    plt.close(fig)

def key(marker, face, edge, label):
    return Line2D([], [], linestyle='none', marker=marker, markersize=6,
        markerfacecolor=face, markeredgecolor=edge, label=label)

def small_network():
    g, candidates, _ = corridor()
    pos=nx.get_node_attributes(g,'pos')
    fig,ax=plt.subplots(figsize=(8,2.7))
    nx.draw_networkx_edges(g,pos,arrows=False,width=.9,edge_color='.55',ax=ax)
    existing=[u for u in g if g.nodes[u]['has_charger']]
    plain=[u for u in g if u not in candidates and u not in existing]
    for nodes,shape,face,edge in [(plain,'o','white','.5'),(candidates,'o','white',AMBER),(existing,'s',TEAL,TEAL)]:
        nx.draw_networkx_nodes(g,pos,nodelist=nodes,node_shape=shape,node_color=face,
            edgecolors=edge,linewidths=1,node_size=360,ax=ax)
    for nodes,color in [(plain+candidates,'black'),(existing,'white')]:
        labels={u:rf'${u[0]}_{{{u[1:]}}}$' for u in nodes}
        nx.draw_networkx_labels(g,pos,labels=labels,font_size=10,font_color=color,ax=ax)
    for u in existing:
        x,y=pos[u]
        ax.text(x,y-.25,f"{g.nodes[u]['power_kw']} kW",ha='center',va='top',fontsize=9,
            bbox=dict(facecolor='white',edgecolor='none',pad=.8))
    ax.set_xlim(-.35,7.35);ax.set_ylim(-.45,1.25);ax.axis('off')
    fig.legend(handles=[key('o','white','.5','Road location'),key('s',TEAL,TEAL,'Existing station'),
        key('o','white',AMBER,'Candidate site')],loc='lower center',ncol=3,frameon=False,
        bbox_to_anchor=(.5,-.015))
    fig.subplots_adjust(left=.025,right=.975,top=.98,bottom=.18)
    save(fig,'network')

def frontier():
    f=pd.read_csv(DATA/'pareto.csv');c=pd.read_csv(DATA/'configurations.csv')
    base=c[(c.study=='corridor')&(c.h==0)].iloc[0]
    fig,axes=plt.subplots(1,2,figsize=(8,3.5),sharey=True)
    for ax,h in zip(axes,[1,2]):
        part=f[(f.study=='corridor')&(f.h==h)]
        ax.scatter(part.coverage*100,part.mean_min,s=22,color='.8',edgecolors='.65',linewidths=.4)
        pts=part[part.nondominated].sort_values(['covered','mean_min']).drop_duplicates(['covered','mean_min'])
        first,last=pts.iloc[0],pts.iloc[-1]
        ax.annotate('',xy=(last.coverage*100,last.mean_min),xytext=(first.coverage*100,first.mean_min),
            arrowprops=dict(arrowstyle='->',color='.45',linestyle='--',lw=.9))
        for r,col,ha,offset in [(first,BLUE,'left',(7,8) if h==2 else (7,-24)),(last,AMBER,'right',(-6,10))]:
            ax.scatter(r.coverage*100,r.mean_min,s=40,color=col,zorder=4)
            label=r.sites.replace('|',', ')
            ax.annotate(f'{label}\n{r.mean_min:.1f}',(r.coverage*100,r.mean_min),
                xytext=offset,textcoords='offset points',ha=ha,fontsize=9,
                bbox=dict(facecolor='white',edgecolor='none',pad=.5))
        ax.scatter(base.coverage*100,base.mean_min,marker='x',s=27,color='.4')
        ax.annotate('No construction',(base.coverage*100,base.mean_min),xytext=(5,5),
            textcoords='offset points',fontsize=8,color='.3')
        ax.set_title(f'({"a" if h==1 else "b"}) '+('One new station' if h==1 else 'Two new stations'))
        ax.set_xlim(70,104);ax.set_ylim(198,229)
        ax.set_xticks([75,85,95,100]);ax.set_yticks([200,210,220])
        ax.set_xlabel('Trips served (%)');ax.spines[['top','right']].set_visible(False)
        ax.grid(axis='y',color='.9',linewidth=.5);ax.set_axisbelow(True)
    axes[0].set_ylabel('Mean time on fixed existing trips (min)')
    fig.tight_layout(w_pad=1.5)
    save(fig,'frontier')

def large_network():
    g,candidates,_=random_map(60,21393);g=set_density(g,candidates,.15)
    pos=nx.spring_layout(g,seed=21393,k=.42,iterations=600)
    d=pd.read_csv(DATA/'decisions.csv')
    e=d[(d.study=='random')&(d.seed==21393)&(d.density==.15)&(d.h==2)]
    free=e[e.gamma==0].iloc[0];required=e[e.gamma==.8].iloc[0]
    a=set(map(int,free.sites.split('|')));b=set(map(int,required.sites.split('|')))
    fig,ax=plt.subplots(figsize=(8,4.9))
    nx.draw_networkx_edges(g,pos,ax=ax,arrows=False,edge_color='.72',width=.65)
    existing=[u for u in g if g.nodes[u]['has_charger']]
    plain=[u for u in g if u not in candidates and u not in existing]
    nx.draw_networkx_nodes(g,pos,nodelist=plain,node_color='.85',edgecolors='.6',linewidths=.4,node_size=45,ax=ax)
    nx.draw_networkx_nodes(g,pos,nodelist=existing,node_shape='s',node_color=TEAL,node_size=70,ax=ax)
    rest=[u for u in candidates if u not in a|b]
    nx.draw_networkx_nodes(g,pos,nodelist=rest,node_color='white',edgecolors='.3',node_size=180,linewidths=.8,ax=ax)
    for nodes,color in [(a-b,BLUE),(b-a,AMBER),(a&b,TEAL)]:
        nx.draw_networkx_nodes(g,pos,nodelist=list(nodes),node_color=color,edgecolors='white',linewidths=.7,node_size=210,ax=ax)
    nx.draw_networkx_labels(g,pos,labels={u:str(u) for u in rest},font_size=8,ax=ax)
    nx.draw_networkx_labels(g,pos,labels={u:str(u) for u in a|b},font_size=9,font_color='white',ax=ax)
    ax.axis('off');ax.margins(.07)
    ax.legend(handles=[key('s',TEAL,TEAL,'Existing station'),key('o','white','.3','Other candidate'),
        key('o',BLUE,BLUE,'Time optimum only'),key('o',AMBER,AMBER,'80% coverage only'),
        key('o',TEAL,TEAL,'Both plans')],loc='upper left',bbox_to_anchor=(1.0,1.0),frameon=False,
        labelspacing=.9,handletextpad=.5)
    def line(row,label):
        return f"{label}: {{{row.sites.replace('|', ', ')}}}; {row.covered:.0f}/3540 served; {row.mean_min:.3f} min"
    fig.text(.09,.075,line(free,'Time optimum'),fontsize=9)
    fig.text(.09,.035,line(required,'Coverage at least 80%'),fontsize=9)
    fig.subplots_adjust(left=.025,right=.73,top=.98,bottom=.14)
    save(fig,'random_example')

def repeated():
    d=pd.read_csv(DATA/'decisions.csv')
    groups=[(.15,1),(.15,2),(.35,1),(.35,2)];gammas=[.8,.9,1.]
    counts=np.zeros((4,3));means=np.zeros((4,3))
    for i,(alpha,h) in enumerate(groups):
        for j,gamma in enumerate(gammas):
            g=d[(d.study=='random')&(d.density==alpha)&(d.h==h)&(d.gamma==gamma)]
            v=g[g.feasible];counts[i,j]=len(v);means[i,j]=v.cost_min.mean()
    fig,axes=plt.subplots(1,2,figsize=(8,3.25))
    for k,(ax,values,vmax,title) in enumerate(zip(axes,[counts,means],[100,3],
            ['(a) Feasible maps (out of 100)','(b) Mean extra time (min)'])):
        ax.imshow(values,cmap='Greys',vmin=0,vmax=vmax*3,aspect='auto')
        for i in range(4):
            for j in range(3):
                label=f'{int(values[i,j])}/100' if k==0 else f'{values[i,j]:.2f}'
                ax.text(j,i,label,ha='center',va='center',fontsize=10)
        ax.set_xticks(range(3),['80%','90%','100%'])
        ax.set_yticks(range(4),[r'$0.15,\ 1$',r'$0.15,\ 2$',r'$0.35,\ 1$',r'$0.35,\ 2$'])
        ax.set_ylabel(r'$(\alpha,h)$');ax.set_xlabel(r'Required coverage $\gamma$')
        ax.set_title(title,pad=10)
        ax.set_xticks(np.arange(-.5,3,1),minor=True);ax.set_yticks(np.arange(-.5,4,1),minor=True)
        ax.grid(which='minor',color='white',linewidth=1.2);ax.tick_params(which='both',length=0)
        for sp in ax.spines.values():sp.set_visible(False)
    fig.tight_layout(w_pad=2)
    save(fig,'random')

if __name__=='__main__':
    small_network();frontier();large_network();repeated()
