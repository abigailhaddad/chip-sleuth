import json,re,subprocess,time,collections,urllib.parse
Z='data/research/nvidia_saw/hunt_'
import chipnames
AL=[n for n in chipnames.WATCH if n != "L20A"]  # L20A is also an ordinary L20 variant
RX=re.compile(r'\b('+'|'.join(AL)+r')\b')
def gh(path):
    p=subprocess.run(['gh','api',path],capture_output=True,text=True)
    try: return json.loads(p.stdout)
    except Exception: return {'err':(p.stderr or p.stdout)[:150]}
found={}
for a in AL:
    for kind in ('issue','pr'):
        for page in (1,2,3):
            q=urllib.parse.quote(f'"{a}" is:{kind}')
            d=gh(f'search/issues?q={q}&per_page=100&page={page}'); time.sleep(2.2)
            if 'items' not in d: print('search err',a,kind,page,d.get('err'),flush=True); break
            for it in d['items']:
                m=re.match(r'https://api.github.com/repos/([^/]+/[^/]+)/',it['url']); found[(m[1],it['number'])]=1
            if len(d['items'])<100: break
print('candidate threads',len(found),flush=True)
json.dump(sorted(found),open(Z+'cands.json','w'))
A='author{login ... on User{company}} authorAssociation createdAt body userContentEdits(first:30){nodes{diff}}'
C='comments(first:100){totalCount nodes{'+A+'}}'
rows=[];errs=0
def who(x): return (x.get('author') or {}).get('login') or '?'
def texts(x): return [x.get('body') or '']+[e.get('diff') or '' for e in (x.get('userContentEdits') or {}).get('nodes',[])]
def nv(a,assoc=''):
    a=a or {}; return 'nvidia' in (a.get('company') or '').lower() or 'nvidia' in (a.get('login') or '').lower()
for repo,n in sorted(found):
    o,r=repo.split('/')
    if o.upper()=='NVIDIA': continue
    rv='reviews(first:60){nodes{'+A+'}} reviewThreads(first:50){nodes{comments(first:15){nodes{'+A+'}}}}'
    q='{repository(owner:"%s",name:"%s"){issueOrPullRequest(number:%d){... on Issue{title %s %s} ... on PullRequest{title %s %s mergedBy{login ... on User{company}} %s}}}}'%(o,r,n,A,C,A,C,rv)
    p=subprocess.run(['gh','api','graphql','-f','query='+q],capture_output=True,text=True)
    try: t=json.loads(p.stdout)['data']['repository']['issueOrPullRequest']; assert t
    except Exception: errs+=1; continue
    items=[t]+t['comments']['nodes']+t.get('reviews',{}).get('nodes',[])+[c for th in t.get('reviewThreads',{}).get('nodes',[]) for c in th['comments']['nodes']]
    hits=sorted([(x['createdAt'],x,sorted({m for s in texts(x) for m in RX.findall(s)})) for x in items if any(RX.search(s) for s in texts(x))],key=lambda h:h[0])
    if not hits: continue
    first,x,_=hits[0]
    resp={}
    for y in items:
        a=y.get('author') or {}
        if y['createdAt']>first and who(y)!=who(x) and nv(a) and 'bot' not in a.get('login','').lower():
            resp.setdefault(who(y),(a.get('company'),y['createdAt'][:10]))
    rows.append({'thread':f'{repo}#{n}','first':first[:10],'by':who(x),'names':sorted({m for h in hits for m in h[2]}),'nvidia_replies':resp,'title':t['title'][:80],'over100':t['comments']['totalCount']>100})
json.dump(rows,open(Z+'rows.json','w'))
print('read',len(found)-errs,'errs',errs,'with alias text',len(rows),'with nvidia reply',sum(bool(r['nvidia_replies']) for r in rows),flush=True)
