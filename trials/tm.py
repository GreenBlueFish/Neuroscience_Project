import sys,time; sys.path.insert(0,"/tmp")
from col import *
net=Engine(P,chip(1),save_every=None,keep_spikes=2000); pl=net._plan
W=[w for w in pl.wires if pl.wires[w].number>=0]; n={w:len(net[w].weight) for w in W}
print("L4-L23",n[A],"all",sum(n.values()))
E_=[w for w in W if w.startswith("area1/") and ".exc-to-" in w and w.endswith(".exc")]; print("exc-exc",len(E_),sum(n[w] for w in E_))
net.run(300)
def T():
    t=time.time(); s0=net._core.now; net.run(1000); return time.time()-t
print("off %.2f s per s"%T()); L(net,[A],1,1e-9,1e-9,1e9,0); print("one wire %.2f"%T()); L(net,E_,1,1e-9,1e-9,1e9,0); print("all exc-exc %.2f"%T())
