from l4 import *
g=sys.argv[1]
S=(1,2,3,4,5)
if g=="a":
    for s in S: print("both",s,t3(s,adapt=1.,sub=.003),flush=True)
    for s in S: print("both-1000",s,t3(s,adapt=1.,sub=.003,trials=1000),flush=True)
    for s in S[:3]: print("noinh",s,t3(s,adapt=1.,sub=.003,inh=0),flush=True)
else:
    for s in S: print("both-nolearn",s,t3(s,adapt=1.,sub=.003,learnon=False),flush=True)
    for s in S: print("same-pattern",s,t3(s,adapt=1.,sub=.003,overlap=1.),flush=True)
    for s in S[:3]: print("sub.002",s,t3(s,adapt=1.,sub=.002),flush=True)
    for s in S[:3]: print("sub.005",s,t3(s,adapt=1.,sub=.005),flush=True)
    for s in S[:3]: print("no-am",s,t3(s,adapt=1.,sub=.003,am=0),flush=True)
    for s in S[:3]: print("ov.8",s,t3(s,adapt=1.,sub=.003,overlap=.8,trials=1000),flush=True)
