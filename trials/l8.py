import sys; from l4 import *
import l4, L
src=open("/tmp/l4.py").read().split('if __name__')[0]
def variant(a,b):
    g={}; s=src
    for x,y in zip(a,b): assert x in s,x; s=s.replace(x,y)
    exec(s,g); return g["t3"]
base=dict(adapt=1.,sub=.003,trials=600)
which=sys.argv[1]
if which=="a":
    pyr=variant(['dict(id="b",kind="stellate",cells=cells,model=model)'],['dict(id="b",kind="pyramidal",cells=cells,model=model)'])
    for w0 in (800,1200):
        for s in (1,2,3): print("two-part pyramidal w0",w0,s,pyr(s,w0=w0,wmax=2*w0,**base),flush=True)
else:
    for w0 in (400,600,1200,1600):
        for s in (1,2): print("w0",w0,s,t3(s,w0=w0,wmax=2*w0,**base),flush=True)
    for s in (1,2): print("w_max x3",s,t3(s,w0=800,wmax=2400,**base),flush=True)
    for s in (1,2): print("jitter-free/100 trials",s,t3(s,adapt=1.,sub=.003,trials=100),flush=True)
