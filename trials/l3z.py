from L import *
IZ={'name':'izhikevich'}
# T2 order: 100 inputs in sequence over 20 ms, every 100 ms. first spike time before/after
def t2(seed,mix=False,T=200,w0=200,wmax=400,ap=.01,am=.0105):
    N=100; n=net([dict(id="a",kind="stellate",cells=N,model=LIF),dict(id="b",kind="stellate",cells=1,model=IZ)],
     [dict(id="w",**{"from":"a"},to="b",cells="all",weight=w0,delay=1.0)],seed=seed); learn(n,"w",ap,am,wmax)
    rng=np.random.default_rng(seed); first=[]
    for tr in range(T):
        t0=n.time; order=np.arange(N) if not mix else rng.permutation(N)
        for k in range(20):
            n["a"].fire(order[k*5:k*5+5].tolist()); n.step(10)
        n.run(80); s=n["b"].spikes[0]; s=s[s>t0]; first.append(s[0]-t0 if len(s) else np.nan)
    w=n["w"].weight; return "first spike %.1f -> %.1f ms"%(np.nanmean(first[:5]),np.nanmean(first[-5:])),[int(w[i:i+20].mean()) for i in range(0,100,20)]
for s in (1,2,3): print(t2(s))
for s in (1,2,3): print("mixed",t2(s,True))
