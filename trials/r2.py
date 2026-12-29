import sys; sys.argv=["r1","x0"]
src=open("/tmp/r1.py").read().split("g=sys.argv")[0]; exec(src)
for s in (1,2,3): print("one after other",s,go(s,order="seq"),flush=True)
