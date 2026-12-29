import sys,time,copy,numpy as np
sys.path.insert(0,"/tmp"); src=open("/tmp/task2.py").read().replace("/home/claude/neuroscience_project","/tmp/proto").split('if __name__')[0]; exec(src)
def L(net,wires,on,ap,am,wmax,sub):
    for w in wires:
        x=net._plan.wires[w]; net._core.learn(x.number,on,ap,am,20,20,wmax,0,sub,net._plan.ends[x.target][1])
def go(seed,train,ap,sub,mult,wires,am=0.,k=451):
    c=chip(seed); rng=np.random.default_rng(seed+50); net=Engine(P,c,save_every=None,keep_spikes=2000); n=902
    perm=rng.permutation(n); pats=(perm[:k],perm[k:2*k]); net.run(200)
    regs=("area1/L4.exc","area1/L23.exc","area1/L5.exc")
    def trials(m,on):
        L(net,wires,int(on),ap,am,87.8*mult,sub); X={r:[] for r in regs};Y=[]
        for _ in range(m):
            y=int(rng.integers(2)); t0=net.time
            for s in range(4): net["relay_first"].fire(pats[y]); net.run(3)
            net.run(38); g=net.recent(t0)
            for r in regs: X[r].append(np.bincount(g[r][1],minlength=len(net[r].v)).astype(float))
            Y.append(y); net.run(100)
        return {r:np.array(v) for r,v in X.items()},np.array(Y)
    def rep(XY): return " ".join(f"{r[6:]}:{near(x,XY[1]):.2f}/{ridge(x,XY[1],.1):.2f}({x.sum(1).mean():.0f})" for r,x in XY[0].items())
    t=time.time(); a=rep(trials(160,False)); t1=time.time(); trials(train,True); t2=time.time(); b=rep(trials(160,False))
    w=net[wires[-1]].weight; print(f"seed{seed} train{train} ap{ap} sub{sub} x{mult} | {a} -> {b} | w {w.mean():.0f} max {(w>87.8*mult*.95).mean():.2f} zero {(w<1).mean():.2f} | eval {t1-t:.0f}s train {t2-t1:.0f}s",flush=True)
A="area1/L4.exc-to-L23.exc"
if __name__=="__main__":
    go(1,300,.005,.0015,3,[A]); go(1,300,.005,.003,3,[A]); go(1,300,.01,.004,5,[A])
