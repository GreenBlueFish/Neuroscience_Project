from l4 import *
S=(1,2,3,4,5)
for nm,kw in dict(plain=dict(trials=1000),adaptonly=dict(adapt=1.,trials=1000),subonly=dict(sub=.003,trials=1000)).items():
    for s in S: print(nm+"-1000",s,t3(s,**kw),flush=True)
