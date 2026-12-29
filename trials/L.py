import sys,numpy as np,pathlib
sys.path[:0]=["/tmp/proto","/tmp/proto/engine"]
from colengine import Engine
P=pathlib.Path("/tmp/proto/examples/pair.col.json")
LIF={"name":"lif","C":250,"tau_m":10,"E_leak":-65,"threshold":-50,"reset":-65,"refractory":2}
def net(pops,wires,devices=(),seed=1,models=None):
    c={"format":1,"name":"t","run":{"seed":seed},"populations":[dict(layer="L4",**p) for p in pops],"wires":list(wires),"devices":list(devices)}
    return Engine(P,c,models=models,save_every=None,keep_spikes=2000)
def learn(n,w,ap,am,wmax,tp=20,tm=20,soft=0,sub=0,on=1):
    x=n._plan.wires[w]; n._core.learn(x.number,on,ap,am,tp,tm,wmax,soft,sub,n._plan.ends[x.target][1])
