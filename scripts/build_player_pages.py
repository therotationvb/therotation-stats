"""Builds site/lovb_players.json, the data behind therotationvb.com/players (and lovb_player_links.json, which names have a page): one entry per LOVB player, from our own files
(pro_scores.json, pro_scores_2026.json, pro_leaders*.json, lovb_home.json) plus lovb_player_facts.json, which is kept by hand
(colleges, positions, name changes, 2027 roster spots, stories, videos). It reads no website.

A player gets a page only when named under "cleared" in lovb_player_facts.json: that list is added to by hand after a check.
Anyone in a box score who isn't on it is printed and left off. Exits with an error, writing nothing, if a season total
doesn't match the published leader lists.
"""
import json,os,re,sys,unicodedata
from collections import defaultdict
from datetime import datetime,timedelta
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo
R=Path(__file__).resolve().parent.parent
def J(f):  # this run's fresh copy in site/ first, then the published one
    p=R/'site'/f
    return json.loads((p if p.exists() else R/f).read_text())
F=json.loads((R/'lovb_player_facts.json').read_text());SAME=F['same'];CLEARED=set(F['cleared'])
NOW=os.environ.get('NOW') or datetime.now(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M:%SZ')
MON=['Jan.','Feb.','March','April','May','June','July','Aug.','Sept.','Oct.','Nov.','Dec.']
day=lambda s:MON[int(s[5:7])-1]+' '+str(int(s[8:10]))
FULL={'Los Angeles':'LA Orbit','San Francisco':'San Francisco Signal'}
full=lambda t:FULL.get(t,'LOVB '+t)
slug=lambda n:re.sub(r'[^a-z0-9]+','-',re.sub(r"[\"'’]",'',unicodedata.normalize('NFKD',n.replace('ł','l').replace('Ł','L')).encode('ascii','ignore').decode().lower())).strip('-')
S27,S26,HOME=J('pro_scores.json')['matches'],J('pro_scores_2026.json')['matches'],J('lovb_home.json')['matches']
P=defaultdict(list);POS={}
for season,ms in (('2027',S27),('2026',S26)):
    for m in ms:
        for side,other in (('host','guest'),('guest','host')):
            g=m['golden_set'];us=m[side+'_sets']-(g==side);them=m[other+'_sets']-(g==other)
            for p in m['teams'][side]['players']:
                n=SAME.get(p['name'],p['name'])
                if not p['sets']: continue
                P[n].append(dict(season=season,stage=m['stage'],date=m['date'],id=m['match'],team=m['teams'][side]['name'],opp=m['teams'][other]['name'],at=side=='guest',us=us,them=them,**{k:p[k] or 0 for k in('sets','k','e','ta','a','sa','d','b')}))
                if p['pos']: POS.setdefault(n,p['pos'])
THRU=day(max(m['date'] for m in S27))
WAIT=sorted(n for n in P if n not in CLEARED)
if WAIT: print('::warning::New in the box scores, no player page until checked:',', '.join(WAIT))
ALL=P;P={n:v for n,v in P.items() if n in CLEARED}
KEYS=('sets','k','e','ta','a','sa','d','b')
def tot(rows):
    t={k:sum(r[k] for r in rows) for k in KEYS};t['m']=len(rows);return t
def pct(v): return re.sub(r'^(-?)0\.',r'\1.','%.3f'%v)
hit=lambda t:pct((t['k']-t['e'])/t['ta']) if t['ta'] else None
per=lambda v,t:str(Decimal(v/t['sets']).quantize(Decimal('0.01'),ROUND_HALF_UP))  # rounds like the Stats page (3.125 is 3.13)
W=dict(k=('kill','kills'),a=('assist','assists'),d=('dig','digs'),b=('block','blocks'),sa=('ace','aces'))
say=lambda k,v:'%d %s'%(v,W[k][v!=1])
KEY={'OH':'k','OPP':'k','MB':'b','S':'a','L':'d','':'k'}
SHOW={'OH':'k d b','OPP':'k b d','MB':'k b','S':'a d','L':'d a','':'k d a b'}
NAME={'OH':'Outside hitter','OPP':'Opposite','MB':'Middle blocker','S':'Setter','L':'Libero','':''}
def line(r,pos):
    o=[]
    for k in SHOW[pos].split():
        if r[k]: o.append(say(k,r[k]))
        if k=='k' and r['season']=='2027' and r['k'] and r['ta']>=5 and pos not in('S','L'): o.append(hit(r)+' hitting')
    if r['sa']>=2: o.append(say('sa',r['sa']))
    return ', '.join(o[:4]) or 'Played %d set%s'%(r['sets'],'s'*(r['sets']!=1))
def srow(label,team,rows):
    t=tot(rows);return [label,team,t['m'],t['sets'],t['k'],hit(t) if all(r['season']=='2027' for r in rows) else None,t['a'],t['d'],t['b'],t['sa']]
def ordi(n): return '%d%s'%(n,'th' if 10<=n%100<=20 else {1:'st',2:'nd',3:'rd'}.get(n%10,'th'))
RANK=defaultdict(lambda:defaultdict(list));LEAD={}
STAT=dict(kills='k',assists='a',digs='d',blocks='b',aces='sa')
for season,f in (('2027','pro_leaders.json'),('2026','pro_leaders_2026.json')):
    d=J(f);LEAD[season]=d
    for s,m in d['boards'].items():
        vals=[(r['v'],r) for r in m['total']]
        for v,r in vals:
            rk=1+sum(x>v for x,_ in vals)
            if rk<=10: RANK[SAME.get(r['name'],r['name'])][season].append((rk,'%s in %s'%(ordi(rk),s),v,s))
REC=defaultdict(lambda:[0,0])
for m in S27:
    REC[m['host']][m['host_sets']<m['guest_sets']]+=1;REC[m['guest']][m['guest_sets']<m['host_sets']]+=1
CH={'Yahoo! Sports':'Yahoo Sports Network','Fandango':'Fandango'}
def nextm(t):
    for m in sorted((m for m in HOME if m['home'] and m['away']),key=lambda m:m['start']):
        if m['start']>NOW and t in(m['home'],m['away']):
            d=datetime.fromisoformat(m['start'].replace('Z','+00:00')).astimezone(ZoneInfo('America/New_York'))
            w=(m.get('watch') or {}).get('label')
            return '%s, %s, %s %s'%(('at ' if t==m['away'] else 'against ')+full(m['home'] if t==m['away'] else m['away']),day(d.strftime('%Y-%m-%d')),d.strftime('%-I:%M %p').replace(':00',''),'ET')+(', on '+CH.get(w,w) if w else '')
OUT={};gaps=dict(college=[],pos=[],team=[])
SRC={'S':['Volleyball on SI, 2027 roster stories','https://www.si.com/onsi/volleyball/pro'],'O':['LOVB Nebraska roster release','https://www.oursportscentral.com/services/releases/lovb-nebraska-announces-2026-27-roster/n-6388437']}
CUR={}
for n,rows in P.items():
    a=[r for r in rows if r['season']=='2027'];CUR[n]=max(a,key=lambda r:r['date'])['team'] if a else F['roster27'].get(n)
for n,rows in sorted(P.items()):
    pos=POS.get(n) or F['pos'].get(n,'');pos=pos if pos in KEY else '';cut=F['last'].get(n,1);w=n.split();first,last=' '.join(w[:-cut]),' '.join(w[-cut:])
    a=sorted((r for r in rows if r['season']=='2027'),key=lambda r:r['date'],reverse=True)
    b=[r for r in rows if r['season']=='2026' and r['stage']=='regular'];c=[r for r in rows if r['season']=='2026' and r['stage']!='regular'];z=b+c
    t27=CUR[n];t26=z[0]['team'] if z else None
    col=F['college'].get(n);prev=F['prev'].get(n);k=KEY[pos]
    if not pos: gaps['pos'].append(n)
    up=F['came'].get(n);now=None if t27 else F['now'].get(n)
    if not col and not up: gaps['college'].append(n)
    if not t27 and not now: gaps['team'].append(n)
    path=[full(t26)] if t26 else []
    if t27 and full(t27) not in path: path.append(full(t27))
    use=a if a and (len(a)>=3 or not b) else (b or c);t=tot(use);yr=use[0]['season']
    lab='%s LOVB %s, %d match%s'%(yr,'playoffs' if use is c else 'regular season',t['m'],'es'*(t['m']!=1))
    I={'OH':[['k'],'k/','hit','d'],'OPP':[['k'],'k/','hit','b'],'MB':[['b'],'b/','k','hit'],'S':[['a'],'a/','d','b'],'L':[['d'],'d/','a','sets'],'':[['k'],'d','a','b']}[pos]
    items=[]
    for i in I:
        i=i[0] if isinstance(i,list) else i
        if i=='hit' and yr=='2026': i='sa'
        if i=='hit': items.append([hit(t) or '–','hitting'])
        elif i=='sets': items.append([str(t['sets']),'set' if t['sets']==1 else 'sets'])
        elif i.endswith('/'): items.append([per(t[i[0]],t),W[i[0]][1]+' per set'])
        else: items.append([str(t[i]),W[i][t[i]!=1]])
    R3=[]
    if a:R3.append(srow('2027',full(a[0]['team']),a))
    if c:R3.append(srow('2026 playoffs',full(t26),c))
    if b:R3.append(srow('2026',full(t26),b))
    note=[]
    if a:note.append('2027 is through '+THRU+('' if THRU.endswith('.') else '.'))
    note.append('We have LOVB numbers from 2026 on, so the 2025 season isn\'t here.')
    if z:note.append('2026 hitting percentages are left off, because our 2026 numbers don\'t include blocked attacks.')
    g={'level':'LOVB','pro':True,'rows':R3,'note':' '.join(note)}
    if len(R3)>1:g['total']=srow('Total','2026 and 2027' if a and z else '2026',rows)
    lists=[]
    def mrow(r,best,season):
        return [day(r['date']),('at ' if r['at'] else '')+full(r['opp']),('W' if r['us']>r['them'] else 'L')+' %d-%d'%(r['us'],r['them']),line(r,pos),('Season high in '+W[k][1]) if best and r[k]==best else ('Playoffs' if r['stage']!='regular' else ''),r['id'] if season=='2027' else '']
    if a:lists.append({'title':'2027, match by match','rows':[mrow(r,max(x[k] for x in a) if len(a)>=3 else 0,'2027') for r in a]})
    if z:
        top=sorted(z,key=lambda r:(-r[k],-(r['k']+r['b']+r['sa']+r['d']/10+r['a']/10),r['date']))[:5];top=[r for r in top if r[k]] or top[:1]
        lists.append({'title':'Best matches of 2026' if len(z)>5 else '2026 matches','rows':[mrow(r,max(x[k] for x in z) if len(z)>=3 else 0,'2026') for r in top]})
    ranks=[]
    for y in('2027','2026'):
        for rk,txt,v,s in sorted(RANK[n][y]):
            if y=='2026' or rk<=3: ranks.append([y,txt[0].upper()+txt[1:],'%d'%v])
    if t27 and a:
        w,l=REC[t27];nx=nextm(t27)
        nxt={'title':'Team: '+full(t27),'text':'%d-%d in 2027 through %s.%s'%(w,l,THRU,' Next match: '+nx+'.' if nx else ''),'links':[['/where-to-watch','Where to watch'],['/pro-scores#standings','LOVB standings']]}
        ml='Playing for %s in 2027.'%full(t27)
    elif t27:
        nx=nextm(t27)
        nxt={'title':'Team: '+full(t27),'text':'Named to the 2027 roster, with no match played through %s.%s'%(THRU,' The team\'s next match: '+nx+'.' if nx else ''),'links':[['/where-to-watch','Where to watch'],['/pro-scores#standings','LOVB standings']]}
        ml='On the 2027 roster of %s.'%full(t27)
    else:
        nxt={'title':'Last LOVB team: '+full(t26),'text':'Played there in 2026. We have no 2027 LOVB match for this player.','links':[['/pro-scores','LOVB scores']]};ml='Played for %s in 2026.'%full(t26)
        if now: nxt['text']=now[0]+' Played for %s in 2026.'%full(t26);ml+=' '+now[0]
    road=[]
    if col:road.append(['College',col[1],''])
    elif up:road.append([up[0],up[1],''])
    if prev:road.append(['Before',prev,''])
    if z:
        ts=tot(z);road.append(['2026',full(t26),'%d matches, %s%s.'%(ts['m'],say(k,ts[k]),', with '+str(len(c))+' in the playoffs' if c else '') if ts['m']!=1 else '1 match.'])
    if n in F['aka']: ml+=' Formerly %s.'%F['aka'][n]
    if t27:road.append(['2027',full(t27),('%d match%s so far, %s.'%(len(a),'es'*(len(a)!=1),say(k,tot(a)[k]))) if a else 'Named to the roster.'])
    st=[{x:s[x] for x in('slug','title','by','date')} for s in F['stories'] if n in s['players']]
    vd=[F['videos'][r['id']] for r in a if r['id'] in F['videos']]
    src=[['LOVB box scores','https://www.lovb.com'],['our LOVB Scores page','https://www.therotationvb.com/pro-scores']]
    # The 2026 credit (volleydata, CC BY 4.0) is written by the page itself for anyone with 2026 stats: CR26 in the /players code.
    if col:src.append(['College: '+col[2],col[3]] if col[0]=='X' else SRC[col[0]])
    elif up:src.append([up[0]+': '+up[2],up[3]])
    if n in F['roster27src'] and not a:src.append(['2027 team: '+F['roster27src'][n][0],F['roster27src'][n][1]])
    if now:src.append(['This season: '+now[1],now[2]])
    if n in F['pos_src']:src.append(['Position: '+F['pos_src'][n][0],F['pos_src'][n][1]])
    e=dict(first=first,last=last,pos=NAME[pos],p=pos,college=col[1] if col else '',up=up[:2] if up else None,aka=F['aka'].get(n,''),team=full(t27) if t27 else '',was=full(t26) if t26 else '',path=path,moveLine=ml,headline=dict(label=lab,items=items),next=nxt,stats=[g],best=lists,ranks=ranks,road=road if len(road)>1 else [],honors=[],stories=st,videos=vd,sources=src,checked=F['checked'])
    # list table: matches, sets, kills, assists, digs, blocks, aces; regular season only, so it equals the leader lists
    e['tot']={y:[t_[x] for x in('m','sets','k','a','d','b','sa')] for y,x_ in(('2027',a),('2026',b)) if x_ for t_ in [tot(x_)]}
    OUT[slug(n)]=e
assert len(OUT)==len(P)
for n,x in F['extra'].items():  # height, honors and a fuller timeline, where kept by hand
    if slug(n) in OUT: OUT[slug(n)].update(x)
# checks: totals against the published leader lists. ALL, not P: the leader lists also hold players who have no page yet.
bad=0;n0=0
for season,d in LEAD.items():
    seen=defaultdict(int)
    for s_,m in d['boards'].items():
        for x in m['total']: seen[(SAME.get(x['name'],x['name']),s_)]+=x['v']
    for (n,s_),v in seen.items():
        mine=sum(r_[STAT[s_]] for r_ in ALL.get(n,()) if r_['season']==season and r_['stage']=='regular');n0+=1
        if mine!=v: bad+=1;print('DIFF',season,n,s_,'list',v,'box scores',mine)
print(len(OUT),'players;',n0,'season totals checked,',bad,'differ')
for k_,v in gaps.items():
    if v: print('no',k_,'yet:',', '.join(v))
if bad: sys.exit('Totals differ from the leader lists; nothing written.')
o=R/'site';o.mkdir(exist_ok=True)
(o/'lovb_players.json').write_text(json.dumps(dict(through=THRU,players=OUT),ensure_ascii=False,separators=(',',':')))
# lovb_player_links.json: every name used in our stats that has a page, so the Stats page, box scores and home page can link it.
# Set "links" to false in lovb_player_facts.json to turn every such link back into plain text.
LINKS={n:slug(n) for n in P};LINKS.update({a:slug(n) for a,n in SAME.items() if n in P})
(o/'lovb_player_links.json').write_text(json.dumps(LINKS if F.get('links',True) else {},ensure_ascii=False,separators=(',',':'),sort_keys=True))
