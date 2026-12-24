import subprocess,sys,re,os
ctags,bci,repo,ext,kinds=sys.argv[1:6]
r=subprocess.run([ctags,"-R","-f","-","--fields=+KsS","--excmd=number","."],cwd=repo,capture_output=True).stdout.decode(errors="replace")
b=set()
for l in subprocess.run([bci,"defs","."],cwd=repo,capture_output=True).stdout.decode(errors="replace").splitlines():
    p=l.split("\t"); b.add((os.path.normpath(p[0]),int(p[1]),p[2]))
n=0
for l in r.splitlines():
    p=l.split("\t")
    if len(p)<4 or not p[1].endswith(ext): continue
    m=re.match(r"\d+",p[2]); k=p[3]
    if k in kinds.split(",") and (os.path.normpath(p[1]),int(m.group(0)),p[0]) not in b:
        print(p[1],m.group(0),p[0],k,"|",subprocess.run(["sed","-n",m.group(0)+"p",os.path.join(repo,p[1])],capture_output=True).stdout.decode(errors="replace").strip()[:90]); n+=1
        if n>=int(sys.argv[6]): break
