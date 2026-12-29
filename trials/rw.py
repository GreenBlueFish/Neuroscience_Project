import numpy as np
# reward rule of the doc: 200 connections, half are followed by a post spike; reward 500 ms later in half of sessions
rng=np.random.default_rng(1)
def go(reward,fade=True):
    w=np.full(100,500.); x=np.zeros(100); y=0.; note=np.zeros(100)
    for tr in range(200):
        good=tr%2==0
        for ms in range(1000):
            x*=np.exp(-1/20); y*=np.exp(-1/20); note*=np.exp(-1/1000)
            arr=np.zeros(100,bool)
            if ms==10: arr[:50]=good; arr[50:]=not good        # group 1 fires in good trials, group 2 in the others
            note[arr]-=y; x[arr]+=1
            if ms==15: note+=x; y+=1                            # the cell fires in both
            if ms==500 and reward(good): w=np.clip(w+.01*1000*reward(good)*note,0,1000)
    return w[:50].mean(),w[50:].mean()
print("reward in good trials",go(lambda g:1 if g else 0)); print("none",go(lambda g:0)); print("minus in bad",go(lambda g:1 if g else -1))
