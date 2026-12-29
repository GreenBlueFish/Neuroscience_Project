from L import *
# exactness: hand formula, two cells, one synapse
n=net([dict(id="a",kind="stellate",cells=1,model=LIF,parts=1),dict(id="b",kind="stellate",cells=1,model=LIF,parts=1)],
 [dict(id="w",**{"from":"a"},to="b",cells="all",weight=50,delay=1.0)])
learn(n,"w",.01,.012,200)
rng=np.random.default_rng(0); ta=sorted(rng.choice(np.arange(30,3000),40,False)); tb=sorted(rng.choice(np.arange(30,3000),40,False))
ta=[t for i,t in enumerate(ta) if i==0 or t-ta[i-1]>25]; tb=[t for i,t in enumerate(tb) if i==0 or t-tb[i-1]>25]
sa=set(ta); sb=set(tb)
for s in range(3100):
    if s+1 in sa: n["a"].fire([0])
    if s+1 in sb: n["b"].fire([0])
    n.step()
w=50.; got=n["w"].weight[0]
A=(n["a"].spikes[0]/.1).round().astype(int); B=(n["b"].spikes[0]/.1).round().astype(int); print(len(A),len(ta),len(B),len(tb))
ev=sorted([(t+10,1,'a') for t in A if t+10<3100]+[(t,2,'b') for t in B]); 
for t,_,k in ev:
    if k=='a': # seen in the step after t+10 done -> matched at now=t+10 before advancing: post spikes up to t+10
        w=min(max(w-.012*200*sum(np.exp(-(t-b)*.1/20) for b in B if b<=t),0),200)
    else: w=min(max(w+.01*200*sum(np.exp(-(t-(a+10))*.1/20) for a in A if a+10<t),0),200)
print(got,w)
