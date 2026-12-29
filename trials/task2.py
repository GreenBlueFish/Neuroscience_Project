import sys,copy,time,json,numpy as np
sys.path[:0]=["/home/claude/neuroscience_project","/home/claude/neuroscience_project/engine"]
from colengine import Engine
from colfile import read
import pathlib
P=pathlib.Path("/home/claude/neuroscience_project/examples/two-areas.col.json"); base=read(P)
def chip(seed,p=None,w=None,calm=True,n=2000,split=False):
    c=copy.deepcopy(base)
    c["chips"]=[dict(c["chips"][0],n=n,calm=calm)]
    c["populations"]=[q for q in c["populations"] if q["id"]=="relay_first"]
    c["devices"]=[]; c["wires"]=[q for q in c["wires"] if q["from"]=="relay_first" and q["to"].startswith("area1")]
    c["run"]={"seed":seed}
    for q in c["wires"]:
        if p: q["p_scale"]=p
        if w: q["weight"]={"dist":"gaussian","mean":87.8*w,"variance":77.44*w*w,"min":0}
    return c
def run(c,trials=160,k=451,overlap=0,noise=0.,gap=100,spk=4,seed=5):
    rng=np.random.default_rng(seed); net=Engine(P,c); n=902
    perm=rng.permutation(n); A=perm[:k]; keep=int(overlap*k); B=np.r_[A[:keep],perm[k:k+k-keep]]
    net.run(200); regs=("area1/L4.exc","area1/L23.exc","area1/L5.exc"); X={(r,w):[] for r in regs for w in(20,50)};Y=[]
    for t in range(trials):
        y=int(rng.integers(2)); on=(A,B)[y]; on=on[rng.random(len(on))>=noise]; t0=net.time
        for s in range(spk): net["relay_first"].fire(on); net.run(3)
        net.run(50-3*spk); g=net.recent(t0)
        for r in regs:
            tt,cc=g[r]
            for w in(20,50): X[r,w].append(np.bincount(cc[tt<=t0+w],minlength=len(net[r].v)).astype(float))
        Y.append(y); net.run(gap)
    return {k:np.array(v) for k,v in X.items()},np.array(Y)
def ridge(X,Y,lam):
    X=np.sqrt(X); h=len(Y)//2; m=X[:h].mean(0); Z=X-m; y=Y*2.-1
    K=Z[:h]@Z[:h].T; a=np.linalg.solve(K+lam*np.trace(K)/h*np.eye(h),y[:h]-y[:h].mean())
    return ((Z[h:]@(Z[:h].T@a)+y[:h].mean()>0)==(Y[h:]==1)).mean()
def near(X,Y):
    h=len(Y)//2; Z=X/np.maximum(np.linalg.norm(X,axis=1,keepdims=True),1); m=[Z[:h][Y[:h]==i].mean(0) for i in(0,1)]
    m=[q/np.linalg.norm(q) for q in m]; return ((Z[h:]@m[1]>Z[h:]@m[0])==(Y[h:]==1)).mean()
def show(name,c,**kw):
    t=time.time(); X,Y=run(c,**kw)
    print(name," ".join(f"{r[6:]}@{w}:{near(x,Y):.2f}/{ridge(x,Y,.1):.2f}({x.sum(1).mean():.0f})" for (r,w),x in X.items()),"%.0fs"%(time.time()-t),flush=True)
if __name__=="__main__":
    print(base["wires"][0], [w for w in chip(1)["wires"]])
    show("default",chip(1)); show("sparse p*.2 w*5",chip(1,.2,5)); show("sparse p*.1 w*10",chip(1,.1,10))
    show("nocalm-off",chip(1,calm=False),trials=100)
