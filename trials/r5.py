import sys,json,time; a=sys.argv[1:]; sys.path.insert(0,"/tmp")
exec(open("/tmp/col.py").read().split('A="area1')[0])
def go(seed,ps,step,train,gain=1.,sub=.003,ap=.01,am=.0105,ratio=2.,k=451):
    q=json.load(open("/tmp/proto/examples/pd14.col.json")); nm=f"tmp{gain}{ps}{step}{seed}{train}.col.json"
    for w in q["wires"]:
        if w["from"]=="L4.exc" and w["to"]=="L23.exc":
            w["p"]=w["p"]*ps; w["weight"]={"dist":"gaussian","mean":175.6*gain/ps,"variance":308.35/ps**2,"min":0}
    json.dump(q,open("/tmp/proto/examples/"+nm,"w")); c=chip(seed); c["chips"][0]["use"]=nm
    net=Engine(P,c,save_every=None,keep_spikes=2000); A="area1/L4.exc-to-L23.exc"; pool="area1/L23.exc"
    rng=np.random.default_rng(seed+50); perm=rng.permutation(902); pats=(perm[:k],perm[k:2*k]); wmax=175.6*gain/ps*ratio
    p=net._plan.members[pool][0]; names=list(p.settings); base=[p.settings[x].copy() for x in names]; n=p.cells if isinstance(p.cells,int) else len(net[pool].v); th=np.zeros(n)
    def ms(m):
        nonlocal th
        if not step: net.run(m); return
        for _ in range(m):
            t0=net._core.now; net.step(10); s,cc=net._core.spikes_since(p.number,t0); th=th*np.exp(-1/5000)+step*np.bincount(cc,minlength=n)
            net._core.settings(p.number,[b+th if x=="threshold" else b for x,b in zip(names,base)],[])
    ms(200); regs=("area1/L4.exc",pool)
    def trials(m,on):
        L(net,[A],int(on),ap,am,wmax,sub); X={r:[] for r in regs};Y=[]
        for _ in range(m):
            y=int(rng.integers(2)); t0=net.time
            for s in range(4): net["relay_first"].fire(pats[y]); ms(3)
            ms(38); g=net.recent(t0)
            for r in regs: X[r].append(np.bincount(g[r][1],minlength=len(net[r].v)).astype(float))
            Y.append(y); ms(100)
        return {r:np.array(v) for r,v in X.items()},np.array(Y)
    rep=lambda XY:" ".join(f"{r[6:]}:{near(x,XY[1]):.2f}/{ridge(x,XY[1],.1):.2f}({x.mean():.2f} per cell)" for r,x in XY[0].items())
    trials(60,False); t=time.time(); b=rep(trials(160,False)); trials(train,True); e=rep(trials(160,False)); w=net[A].weight
    print(f"seed{seed} density x{ps} adapt{step} train{train} gain{gain} sub{sub} | {b} -> {e} | w/w0 {w.mean()/(175.6*gain/ps):.2f} max {(w>.95*wmax).mean():.2f} zero {(w<1).mean():.2f} | {time.time()-t:.0f}s",flush=True)
for x in a: go(*[float(v) if '.' in v else int(v) for v in x.split(",")])
