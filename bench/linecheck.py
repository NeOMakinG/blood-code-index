import subprocess,sys,os
bci,repo=sys.argv[1:3]
bad=0;tot=0;ex=[]
cache={}
for l in subprocess.run([bci,"defs","."],cwd=repo,capture_output=True).stdout.decode(errors="replace").splitlines():
    f,n,name,_=l.split("\t"); n=int(n)
    if f not in cache: cache[f]=open(os.path.join(repo,f),"rb").read().decode("utf8","replace").split("\n")
    L=cache[f]; tot+=1
    if n-1>=len(L) or name not in L[n-1]:
        bad+=1
        if len(ex)<5: ex.append((f,n,name))
print(repo,"defs",tot,"line-mismatch",bad,ex)
