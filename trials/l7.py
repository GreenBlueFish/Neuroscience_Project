import l4; from l4 import *
src=open("/tmp/l4.py").read().split('if __name__')[0]
IZ={"name":"izhikevich","C":100,"k":.7,"v_rest":-60,"v_threshold":-40,"v_peak":35,"a":.03,"b":-2,"c":-50,"d":100}
# same task, izhikevich cells, threshold moved by hand every ms
def t(seed,inc,sub,trials,w0=500,wmax=1000,tau=5000.,on=True,cells=10,N=100,k=30,overlap=.5):
    rng=np.random.default_rng(seed)
    n=net([dict(id="a",kind="stellate",cells=N,model=LIF),dict(id="b",kind="stellate",cells=cells,model=IZ),dict(id="i",kind="pv",cells=1,model=LIF)],
     [dict(id="w",**{"from":"a"},to="b",cells="all",weight={"dist":"gaussian","mean":w0,"variance":(w0*.2)**2,"min":0},delay=1.0),
      dict(id="bi",**{"from":"b"},to="i",cells="all",weight=8000,delay=.5),dict(id="ib",**{"from":"i"},to="b",cells="all",weight=3000,delay=.5)],seed=seed)
    p=n._plan.members["b"][0]; names=list(p.settings); base=[p.settings[q].copy() for q in names]; th=np.zeros(cells); seen=0
    perm=rng.permutation(N); keep=int(k*overlap); pats=[perm[:k],np.r_[perm[:keep],perm[k:2*k-keep]]]
    def ms():
        nonlocal th
        t0=n._core.now; n.step(10); s,c=n._core.spikes_since(p.number,t0); th=th*np.exp(-1/tau)+inc*np.bincount(c,minlength=cells)
        rows=[b+th if q=="v_threshold" else b for q,b in zip(names,base)]; n._core.settings(p.number,rows,[])
    def run(m,on):
        learn(n,"w",.01,.0105,wmax,sub=sub,on=int(on)); X=[];Y=[]
        for _ in range(m):
            y=int(rng.integers(2)); act=np.zeros(N,bool); act[pats[y]]=rng.random(k)>=.2; act|=rng.random(N)<.03
            when=rng.integers(0,10,N); t0=n.time
            for m_ in range(100):
                f=np.flatnonzero(act&(when==m_)) if m_<10 else ()
                if len(f): n["a"].fire(f.tolist())
                ms()
                if m_==29: q,c=n["b"].spikes; X.append(np.bincount(c[q>t0],minlength=cells))
            Y.append(y)
        return np.array(X,float),np.array(Y)
    def judge(X,Y):
        h=len(Y)//2; m=[X[:h][Y[:h]==i].mean(0) for i in(0,1)]; d=[((X[h:]-q)**2).sum(1) for q in m]; a,b=[X[Y==i].mean(0) for i in(0,1)]
        return "score %.2f sel %.2f A %d B %d spikes %.1f"%(((d[1]<d[0]).astype(int)==Y[h:]).mean(),(np.abs(a-b)/np.maximum(a+b,1e-9)).mean(),(a>2*b).sum(),(b>2*a).sum(),X.sum(1).mean())
    b=judge(*run(200,False)); run(trials,on); return b+" -> "+judge(*run(200,False))+" theta %.1f"%th.mean()
if __name__=="__main__":
    for s in(1,2,3): print("izh both",s,t(s,1.,.003,600),flush=True)
    for s in(1,2): print("izh plain",s,t(s,0,0,600),flush=True)
    for s in(1,2): print("izh sub only",s,t(s,0,.003,600),flush=True)
