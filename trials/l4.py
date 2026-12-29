from L import *
class Adapt:
    settings={"C":250,"tau_m":10,"E_leak":-65,"threshold":-50,"reset":-65,"refractory":2,"step":1.0,"tau_t":5000.}
    resting="E_leak"; variables={"theta":0.0}
    def slope(self,v,th,I,s): return (s.E_leak-v)/s.tau_m+I/s.C, -th/s.tau_t
    def spikes(self,v,th,s): return v>=s.threshold+th
    def after_spike(self,v,th,s): return s.reset, th+s.step
def t3(seed,adapt=0.,ap=.01,am=.0105,trials=300,overlap=.5,cells=10,learnon=True,soft=0,sub=0,w0=800,wmax=1600,inh=3000,N=100,k=30,miss=.2,extra=.03,verbose=0):
    rng=np.random.default_rng(seed)
    model={"name":"plugin:Adapt","step":adapt,"tau_t":5000.} if adapt else LIF
    n=net([dict(id="a",kind="stellate",cells=N,model=LIF),dict(id="b",kind="stellate",cells=cells,model=model),dict(id="i",kind="pv",cells=1,model=LIF)],
     [dict(id="w",**{"from":"a"},to="b",cells="all",weight={"dist":"gaussian","mean":w0,"variance":(w0*.2)**2,"min":0},delay=1.0),
      dict(id="bi",**{"from":"b"},to="i",cells="all",weight=8000,delay=.5),dict(id="ib",**{"from":"i"},to="b",cells="all",weight=inh,delay=.5)],seed=seed,models={"Adapt":Adapt} if adapt else None)
    perm=rng.permutation(N); keep=int(k*overlap); pats=[perm[:k],np.r_[perm[:keep],perm[k:2*k-keep]]]
    def run(m,on):
        learn(n,"w",ap,am,wmax,soft=soft,sub=sub,on=int(on)); X=[];Y=[]
        for _ in range(m):
            y=int(rng.integers(2)); act=np.zeros(N,bool); act[pats[y]]=rng.random(k)>=miss; act|=rng.random(N)<extra
            when=rng.integers(0,10,N); t0=n.time
            for ms in range(10):
                f=np.flatnonzero(act&(when==ms)); 
                if len(f): n["a"].fire(f.tolist())
                n.step(10)
            n.run(20); t,c=n["b"].spikes; X.append(np.bincount(c[t>t0],minlength=cells)); Y.append(y); n.run(70)
        return np.array(X,float),np.array(Y)
    def judge(X,Y):
        h=len(Y)//2; m=[X[:h][Y[:h]==i].mean(0) for i in(0,1)]
        d=[((X[h:]-q)**2).sum(1) for q in m]; a,b=[X[Y==i].mean(0) for i in(0,1)]
        sel=np.abs(a-b)/np.maximum(a+b,1e-9); live=(a+b)>.05
        return "score %.2f sel %.2f live %d prefA %d B %d spikes %.1f"%(((d[1]<d[0]).astype(int)==Y[h:]).mean(),sel[live].mean() if live.any() else 0,live.sum(),(live&(a>2*b)).sum(),(live&(b>2*a)).sum(),X.sum(1).mean())
    b=judge(*run(200,False)); run(trials,learnon); return b+"  ->  "+judge(*run(200,False))
if __name__=="__main__":
    for name,kw in dict(plain={},adapt=dict(adapt=1.),adapt3=dict(adapt=3.),soft=dict(soft=1),sub=dict(sub=.003),adaptsub=dict(adapt=1.,sub=.003),off=dict(learnon=False)).items():
        for s in (1,2): print(name,s,t3(s,**kw),flush=True)
