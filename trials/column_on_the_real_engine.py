import sys,time,json,copy; R="/home/claude/neuroscience_project"; sys.path[:0]=[R,R+"/engine"]
import numpy as np, pathlib
from colengine import Engine
from colfile import read
src=open("/tmp/task2.py").read(); exec(src[src.index("def ridge"):src.index("def show")])
E=pathlib.Path(R)/"examples"; A="area1/L4.exc-to-L23.exc"; pool="area1/L23.exc"
def go(seed,train,ps=.1,sub=.003,adapt=1.,ap=.01,am=.0105,k=451,tag=""):
    q=read(E/"pd14.col.json"); d=pathlib.Path(f"/tmp/ct/{tag}{seed}{train}{ps}{sub}{adapt}"); d.mkdir(exist_ok=True)
    for w in q["wires"]:
        if w["id"]=="L4.exc-to-L23.exc":
            w["p"]*=ps; w["weight"]={"dist":"gaussian","mean":175.6/ps,"variance":308.35/ps**2,"min":0}
            w["learning"]={"rule":"stdp","a_plus":ap,"a_minus":am,"tau_plus":20,"tau_minus":20,"w_max":351.2/ps,"spike_cost":sub}
    for p in q["populations"]:
        if p["id"]=="L23.exc" and adapt: p["adaptive_threshold"]={"step":adapt,"tau":5000}
    (d/"pd14.col.json").write_text(json.dumps(q)); c=read(E/"two-areas.col.json")
    c["chips"]=[c["chips"][0]|{"n":2000,"calm":True}]; c["populations"]=[x for x in c["populations"] if x["id"]=="relay_first"]
    c["devices"]=[]; c["wires"]=[x for x in c["wires"] if x["from"]=="relay_first" and x["to"].startswith("area1")]; c["run"]={"seed":seed}
    net=Engine(d/"two.col.json",c,save_every=None,keep_spikes=2000); rng=np.random.default_rng(seed+50); perm=rng.permutation(902); pats=(perm[:k],perm[k:2*k]); net.run(200)
    regs=("area1/L4.exc",pool)
    def trials(m,on):
        net.learning=on; X={r:[] for r in regs};Y=[]
        for _ in range(m):
            y=int(rng.integers(2)); t0=net.time
            for s in range(4): net["relay_first"].fire(pats[y]); net.run(3)
            net.run(38); g=net.recent(t0)
            for r in regs: X[r].append(np.bincount(g[r][1],minlength=net[r].cells).astype(float))
            Y.append(y); net.run(100); net.edits.clear(); net._undo.clear()
        return {r:np.array(v) for r,v in X.items()},np.array(Y)
    rep=lambda XY:" ".join(f"{r[6:]}:{near(x,XY[1]):.2f}/{ridge(x,XY[1],.1):.2f}({(x>0).mean():.2f})" for r,x in XY[0].items())
    trials(60,False); t=time.time(); b=rep(trials(160,False)); trials(train,True); e=rep(trials(160,False)); w=net[A].weight
    print(f"{tag} seed{seed} train{train} | {b} -> {e} | w/w0 {w.mean()/(175.6/ps):.2f} max {(w>.95*351.2/ps).mean():.2f} zero {(w<1).mean():.2f} | {time.time()-t:.0f}s",flush=True)
if __name__=="__main__":
    if sys.argv[1]=="a":
        for s in range(1,6): go(s,400)
    else:
        for s in range(1,4): go(s,1500)
