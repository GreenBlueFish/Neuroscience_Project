from l4 import *
def go(seed,npat=2,cells=10,order="mixed",trials=600,rest=0,noise=0,extra_trials=0,relearn=True,N=100,k=30,overlap=.5,w0=800,inh=3000,disjoint=False):
    rng=np.random.default_rng(seed)
    n=net([dict(id="a",kind="stellate",cells=N,model=LIF),dict(id="b",kind="stellate",cells=cells,model={"name":"plugin:Adapt","step":1.,"tau_t":5000.}),dict(id="i",kind="pv",cells=1,model=LIF)],
     [dict(id="w",**{"from":"a"},to="b",cells="all",weight={"dist":"gaussian","mean":w0,"variance":(w0*.2)**2,"min":0},delay=1.0),
      dict(id="bi",**{"from":"b"},to="i",cells="all",weight=8000,delay=.5),dict(id="ib",**{"from":"i"},to="b",cells="all",weight=inh,delay=.5)],seed=seed,models={"Adapt":Adapt})
    perm=rng.permutation(N)
    if npat==2: kp=int(k*overlap); pats=[perm[:k],np.r_[perm[:kp],perm[k:2*k-kp]]]
    else: pats=[rng.choice(N,k,replace=False) for _ in range(npat)]
    def L(on): learn(n,"w",.01,.0105,2*w0,sub=.003,on=int(on))
    def run(m,on,which=None,ex=.03,none=False):
        L(on); X=[];Y=[]
        for _ in range(m):
            y=int(rng.integers(npat)) if which is None else which; act=np.zeros(N,bool)
            if not none: act[pats[y]]=rng.random(k)>=.2
            act|=rng.random(N)<ex; when=rng.integers(0,10,N); t0=n.time
            for ms in range(10):
                f=np.flatnonzero(act&(when==ms))
                if len(f): n["a"].fire(f.tolist())
                n.step(10)
            n.run(20); t,c=n["b"].spikes; X.append(np.bincount(c[t>t0],minlength=cells)); Y.append(y); n.run(70)
        return np.array(X,float),np.array(Y)
    def score():
        X,Y=run(200,False); h=100; m=[X[:h][Y[:h]==i].mean(0) for i in range(npat)]
        d=np.array([((X[h:]-q)**2).sum(1) for q in m]); return "%.2f(%.1f)"%((d.argmin(0)==Y[h:]).mean(),X.sum(1).mean())
    out=[score()]
    if order=="mixed": run(trials,True)
    else:
        for i in range(npat): run(trials//npat,True,i)
    out.append(score())
    if rest: L(False); n.run(rest); out.append("rest "+score())
    if noise: run(noise,True,ex=.1,none=True); out.append("noise "+score())
    if extra_trials: run(extra_trials,True); out.append("more "+score())
    return " -> ".join(out)
g=sys.argv[1]; S=(1,2,3)
if g=="a":
    for s in S: print("rest 30s",s,go(s,rest=30000),flush=True)
    for s in S: print("then 600 noise",s,go(s,noise=600),flush=True)
    for s in S: print("then 3000 more",s,go(s,extra_trials=3000),flush=True)
    for s in S: print("one after other",s,go(s,order="seq"),flush=True)
else:
    for s in S: print("5 pats 10 cells",s,go(s,npat=5,trials=1500),flush=True)
    for s in S: print("5 pats 30 cells",s,go(s,npat=5,cells=30,trials=1500),flush=True)
    for s in S: print("10 pats 50 cells",s,go(s,npat=10,cells=50,trials=3000),flush=True)
