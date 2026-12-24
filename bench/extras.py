import subprocess,sys,re,os,random
ctags,bci,repo,ext,kind,cnt=sys.argv[1:7]
g=set()
for l in subprocess.run([ctags,"-R","-f","-","--fields=+K","--excmd=number","."],cwd=repo,capture_output=True).stdout.decode(errors="replace").splitlines():
    p=l.split("\t")
    if len(p)>=4 and (m:=re.match(r"\d+",p[2])): g.add((os.path.normpath(p[1]),int(m.group(0)),p[0]))
ex=[]
for l in subprocess.run([bci,"defs","."],cwd=repo,capture_output=True).stdout.decode(errors="replace").splitlines():
    p=l.split("\t")
    if p[0].endswith(ext) and p[3]==kind and (os.path.normpath(p[0]),int(p[1]),p[2]) not in g: ex.append(p)
random.seed(1); print(len(ex))
for p in random.sample(ex,min(int(cnt),len(ex))):
    print(p[0],p[1],p[2],"|",subprocess.run(["sed","-n",p[1]+"p",os.path.join(repo,p[0])],capture_output=True).stdout.decode(errors="replace").strip()[:100])
