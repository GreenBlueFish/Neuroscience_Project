from L import *
IZ={'name':'izhikevich'}
import time
# T1: correlated half wins. 100 sources firing Poisson; first half share events
def t1(seed,shuffle=False,ap=.005,am=.00525,T=100000,w0=200,wmax=400,ratehz=15):
    N=100; n=net([dict(id="a",kind="stellate",cells=N,model=LIF),dict(id="b",kind="stellate",cells=1,model=IZ)],
     [dict(id="w",**{"from":"a"},to="b",cells="all",weight=w0,delay=1.0)],seed=seed)
    learn(n,"w",ap,am,wmax)
    rng=np.random.default_rng(seed); ms=0
    p=ratehz/1000
    for ms in range(T):
        f=rng.random(N)<p
        if not shuffle:
            ev=rng.random()<p; f[:50]=(rng.random(50)<p*.3)|(ev and rng.random(50)<.7)
        if f.any(): n["a"].fire(np.flatnonzero(f).tolist())
        n.step(10)
    w=n["w"].weight; b=n["b"].spikes[0]
    return w[:50].mean(),w[50:].mean(),len(b)/2
for s in (1,2,3): 
    t=time.time(); print("corr",s,t1(s,T=60000),"%.0fs"%(time.time()-t),flush=True)
print("control",t1(1,True,T=60000))
