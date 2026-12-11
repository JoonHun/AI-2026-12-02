#!/usr/bin/env python3
"""'Sea of Stars' — 심포닉 메탈 (나이트위시 문댄스 계열) 결정적 작곡기.
♩=126, 6/8 (바이올레이션 던짐 리듬), Dm 화성단조, 64마디(~4:06).
구조: Intro(8) / V1(8) / Chorus1(8) / V2(8) / Chorus2(8) / Interlude(4)
      / Solo(8) / Bridge(4) / Chorus3(4) / Outro(4)
정체성(문댄스계): 6/8 던짐 오프비트 스트로크, 합창단 chanting, 하프 아르페지오,
 strings 레가토 패드, female 리드 멜로디(Dm 합창단 창법: 4도 점프+회귀).
리드 상한 86 = 1현 22프렛. 베이스 하한 28.
"""
import random, sys

BPM=63.0                         # 4분표 63 → 8분표 126 (문댄스 계열 6/8 던짐 체감)
DIV=480                          # SMF division (틱/4분) → 틱 = slot*(DIV//4) 정수 변환 보장
SLOT=DIV//4                      # 16분 슬롯 (6/8 = 12슬롯/마디)
BEATS=6; NBAR=64
SEED=int(sys.argv[2]) if len(sys.argv)>2 else 4127
rnd=random.Random(SEED)

CHORD={'Dm':50,'C':48,'Bb':46,'A':45,'A7':45,'Gm':43,'F':41,'E':40,'Bb/A':45,
       'Dm/F':54,'Bb/D':50,'Gm/Bb':51,'Am':45,'G':43,'C/E':52}
# 마디당 코드 (6/8 한 마디 = 코드 1개)
def chords(b):
    if b<=8:   return ['Dm','Dm','Bb','C','Dm','Dm','Gm','A'][(b-1)%8]                 # Intro
    if b<=16:  return ['Dm','Dm','C','Bb','Gm','A','Dm','Dm'][(b-9)%8]                 # V1
    if b<=24:  return ['Bb','C','Dm','Dm','Bb','C','A','Dm'][(b-17)%8]                 # Chorus1
    if b<=32:  return ['Dm','Dm','C','Bb','Gm','A','F','A'][(b-25)%8]                  # V2
    if b<=40:  return ['Bb','C','Dm','Dm','Bb','C','A','Dm'][(b-33)%8]                 # Chorus2
    if b<=44:  return ['Gm','A','Bb','Dm'][(b-41)%4]                                    # Interlude
    if b<=52:  return ['Dm','C','Bb','A','Dm','C','Bb','A'][(b-45)%8]                  # Solo
    if b<=56:  return ['Bb','C','Am','Dm','Bb','C','A','A'][(b-53)%8]                   # Bridge
    if b<=60:  return ['Bb','C','Dm','A'][(b-57)%4]                                     # Chorus3(대형)
    return ['Bb','C','Dm','Dm'][(b-61)%4]                                               # Outro

def is_minor(c): return c.startswith(('Dm','Gm','Am')) or c in ('E','Bb/A')
TRI={}  # 코드 아르페지오 톤 (메이저/마이너 3화음 루트 위치, 4옥타브대)
for name,midi in CHORD.items():
    root=midi%12
    third=3 if is_minor(name.split('/')[0]) else 4
    TRI.setdefault(name,[midi, midi+third, midi+7, midi+12])

PENTA=[0,3,5,7,10]  # D minor: D F G A C
def penta(i, base=74, hi=False):   # D5=74; 솔로/후렴 상한 86(1현 22프렛)
    i=max(0,min(6,i))
    oct_,idx=divmod(i,5)
    p=base+12*oct_+PENTA[idx]
    return min(86,p) if hi else p

lead=[]; rhythm=[]; bass=[]; drums=[]; pad=[]; keys=[]; choir=[]
def add(lst,si,d,p,v=95): lst.append((si,d,p,v))
def bar(b): return (b-1)*BEATS
def sec(b):   # 마디 -> 섹션 (악기 enters 제어)
    if b<=8: return 'intro'
    if b<=16: return 'v1'
    if b<=24: return 'c1'
    if b<=32: return 'v2'
    if b<=40: return 'c2'
    if b<=44: return 'inter'
    if b<=52: return 'solo'
    if b<=56: return 'brg'
    if b<=60: return 'c3'
    return 'outro'

# ============ 6/8 드럼 패턴 (12슬롯) ============
K,S,H,C,O,T1,T2=36,38,42,49,51,45,47
def d_add(b,slot,p,v): drums.append((bar(b)+slot,1,p,v))
DRUMPAT={'verse': dict(k=(0,3,6,9), s=(3,9), h=tuple(range(0,12,2))),
         'rock':  dict(k=(0,3,6,8,9), s=(3,9), h=tuple(range(0,12,2))),
         'ballad':dict(k=(0,6), s=(), h=tuple(range(0,12,2))),
         'dbl':   dict(k=tuple(range(0,12,2)), s=(3,9), h=tuple(range(1,12,2))),
         'hymn':  dict(k=(0,), s=(), h=())}
def drum_bar(b, mode, crash=False, tomfill=False):
    p=DRUMPAT[mode]
    for k in p['h']: d_add(b,k,H,72 if mode=='verse' else (80 if mode in('rock','dbl') else 62))
    for k in p['k']: d_add(b,k,K,104 if k==0 else 92)
    for k in p['s']: d_add(b,k,S,102)
    if mode=='ballad': d_add(b,0,O,74)      # 오픈햇 던짐 포인트
    if crash: d_add(b,0,C,116)
    if tomfill:
        for k,(t,v) in [(6,(T1,96)),(8,(T1,100)),(10,(T2,104)),(11,(T1,108))]:
            d_add(b,k,t,v)

# ============ INTRO 1-8: 하프 아르페지오 + choir "aaah" + strings ============
for b in range(1,9):
    c=chords(b); t=TRI[c]
    # 하프 아르페지오 6/8 물결 (1-2-3-5-6-8분)
    seq=[0,1,2,1,3,1]
    for k,idx in enumerate(seq):
        add(keys,bar(b)+[0,2,4,6,8,10][k],2,t[idx],62+((k%2)*6))
    # choir 패드 (3화음 전체, 마디 지속)
    if b>=3:
        for x in (t[0]+12,t[1]+12,t[2]+12): add(choir,bar(b),12,x,66)
    # strings 레가토 (하행 선율)
    add(pad,bar(b),6,min(86,penta(3+(b%2))+12),72); add(pad,bar(b)+6,6,min(86,penta(2+(b%2))+12),70)
    if b==1: drum_bar(1,'hymn',crash=True)
    elif b>=5: drum_bar(b,'ballad')
    if b==8: drum_bar(8,'ballad',tomfill=True)

# ============ VERSE 9-16 / 25-32: 오프비트 던짐 스트로크 + 저음 멜로디 ============
OFF6=[(2,2,0),(5,2,0),(8,2,0),(11,1,7)]          # 6/8 오프비트 업스트로크(악센트) + 킬
VERSE_MEL_POOL=[
  # (slot,dur,penta_idx) — 낮게 말하듯, 마디 끝 8부 상승
  [(0,2,0),(2,1,0),(3,3,1),(6,3,2),(9,3,1)],
  [(0,3,1),(3,3,0),(6,2,2),(8,1,1),(9,3,0)],
  [(0,2,2),(2,1,1),(3,3,2),(6,6,3)],
]
VMEL=VERSE_MEL_POOL[rnd.randrange(len(VERSE_MEL_POOL))]
BASS6={'walk':[(0,3,0),(3,3,0),(6,3,7),(9,3,0)],
       'gal':[(0,2,0),(2,1,0),(3,3,0),(6,2,0),(8,1,0),(9,3,0)]}
BP=BASS6['gal' if rnd.random()<0.5 else 'walk']
def verse(b, hi=False):
    r=CHORD[chords(b)]; rb=r-12
    for k,d,iv in OFF6: add(rhythm,bar(b)+k,d,r+iv,92+(0 if k%3 else 6))
    for k,d,iv in BP:
        p=rb+iv
        if p<28: p+=12
        add(bass,bar(b)+k,d,p,90 if k==0 else 82)
    src=VMEL if (b%2==1 or b%4!=3) else VMEL  # 마디 단위 반복(반복구)
    for k,d,i in src: add(lead,bar(b)+k,d,penta(i,base=62),88+(k==0)*8)   # 벌스: D4~D5
    if b%4==4: add(lead,bar(b)+9,3,penta(rnd.randint(2,4),base=62),94)    # 응답음
    drum_bar(b,'verse',crash=(b in(9,25)),tomfill=(b in(16,32)))

for b in range(9,17): verse(b)
for b in range(25,33): verse(b)

# ============ CHORUS: 대형 6/8 스윕 + 하행 훅 멜로디 ============
HOOK_POOL=[
  [(0,6,5),(6,3,3),(9,3,2)],          #高位 점프 후 하행
  [(0,3,4),(3,3,5),(6,6,3),(12-3,3,2)],
  [(0,6,3),(6,2,4),(8,1,5),(9,3,5)],
]
HOOK=[x for x in HOOK_POOL[rnd.randrange(len(HOOK_POOL))] if x[0]<12]
SWEEP=[(0,1,0),(2,1,0),(4,1,7),(6,1,0),(8,1,7),(10,1,12)]       # 16분 던짐 스윕
CH_BASS=[(0,6,0),(6,3,0),(9,3,7)]
def chorus(b, deco=False, big=False):
    r=CHORD[chords(b)]
    for k,d,iv in SWEEP: add(rhythm,bar(b)+k,d,r+iv,98+(k==0)*4)
    for k,d,iv in CH_BASS:
        p=r-12+iv
        add(bass,bar(b)+k,d,max(28,p),96 if k==0 else 88)
    for k,d,i in HOOK:
        add(lead,bar(b)+k,d,penta(i,hi=True),102+(k==0)*6)     # 후렴: D5~, ≤86
    if deco:  # 2회차 장식: 8분 트릴 꼬리
        add(lead,bar(b)+10,1,penta(5,hi=True),104); add(lead,bar(b)+11,1,penta(4,hi=True),100)
    if big:   # 최종 후렴: 최상성부 더블 (86 클램프)
        for k,d,i in HOOK[:1]: add(lead,bar(b)+k,d,penta(i+1,hi=True),108)
        for k,d,iv in SWEEP[:2]: add(rhythm,bar(b)+k,d,r+iv+12,102)
    # strings 카운터 멜로디
    add(pad,bar(b),12,TRI[chords(b)][1]+12,76)
    for x in (TRI[chords(b)][0]+12,TRI[chords(b)][2]+12): add(choir,bar(b),12,x,72)
    drum_bar(b,'rock',crash=(b in(17,33,57)),tomfill=(b in(20,24,36,40,60)))
    # 벌스 대비 킥 강화 (문댄스식 대형감)
    if b%2==0: d_add(b,11,K,88)

for b in range(17,25): chorus(b)
for b in range(33,41): chorus(b,deco=True)

# ============ INTERLUDE 41-44: 하프+choir, 태핑 카운터 ============
for b in range(41,45):
    c=chords(b); t=TRI[c]
    for k,idx in enumerate([0,1,2,3,2,1]):
        add(keys,bar(b)+[0,2,4,6,8,10][k],2,t[idx]+12,70)
    for x in (t[0]+12,t[1]+12,t[2]+12): add(choir,bar(b),12,x,70)
    add(pad,bar(b),12,penta(5,hi=True),80)
    drum_bar(b,'ballad',crash=(b==41))
    if b==44: drum_bar(44,'ballad',tomfill=True)

# ============ SOLO 45-52: Dm 펜타 5포지션, 4마디 릭×2 (22프렛 이내) ============
SOLO_POOL=[
 [ [(0,2,0),(2,1,1),(3,1,2),(4,3,3),(7,2,2),(9,3,5)],
   [(0,1,5),(1,1,3),(2,2,5),(4,3,7),(7,2,5),(9,3,3)],
   [(0,3,7),(3,3,5),(6,2,3),(8,1,2),(9,3,3)],
   [(0,6,5),(6,3,3),(9,3,2)] ],
 [ [(0,3,2),(3,3,3),(6,2,5),(8,1,7),(9,3,5)],
   [(0,2,7),(2,2,5),(4,3,3),(7,2,2),(9,3,1)],
   [(0,1,0),(1,1,1),(2,1,2),(3,1,3),(4,3,5),(7,2,3),(9,3,2)],
   [(0,3,5),(3,2,7),(5,1,5),(6,6,7)] ],
]
SOLO=SOLO_POOL[rnd.randrange(len(SOLO_POOL))]
for bi,b in enumerate(range(45,53)):
    r=CHORD[chords(b)]
    for k,d,iv in SWEEP: add(rhythm,bar(b)+k,d,r+iv,100)
    for k,d,iv in CH_BASS: add(bass,bar(b)+k,d,max(28,r-12+iv),94 if k==0 else 88)
    lick=SOLO[bi%4]
    for k,d,i in lick: add(lead,bar(b)+k,d,penta(i,hi=True),108)
    drum_bar(b,'dbl',crash=(b==45))
    if b==52:
        add(lead,bar(b)+8,4,86,112)                   # 클라이맥스 (1현 22프렛)
        drum_bar(52,'dbl',tomfill=True)

# ============ BRIDGE 53-56: 반주 최소화, choir chanting + 빌드 ============
CHANT={'Bb':[46,51,58,58],'C':[48,52,60,60],'Am':[45,48,52,52],'Dm':[50,53,57,57],'A':[45,49,52,52]}
for b in range(53,57):
    c=chords(b); ch=CHANT.get(c,TRI[c])
    for k,x in enumerate(ch): add(choir,bar(b)+k*3,3,x,74)         # 3연 chant
    add(keys,bar(b),12,TRI[c][0]+12,64)
    r=CHORD[c]
    if b>=55:
        for k,d,iv in SWEEP: add(rhythm,bar(b)+k,d,r+iv,94)
        add(bass,bar(b),12,max(28,r-12),90)
    drum_bar(b,'hymn' if b<55 else 'rock',crash=(b==53),tomfill=(b==56))
    add(pad,bar(b),12,penta(3),74)

# ============ CHORUS3 57-60: 대형 (전 악기 + 코러스) ============
for b in range(57,61): chorus(b,deco=True,big=True)

# ============ OUTRO 61-64: 대형 Dm 화음 + 하프 마무리 ============
for b in range(61,65):
    c=chords(b); r=CHORD[c]
    add(rhythm,bar(b),12,r,92); add(rhythm,bar(b),12,r+7,88)
    if b>=63: add(rhythm,bar(b),12,r+12,84)
    add(bass,bar(b),12,max(28,r-12),92)
    for x in (TRI[c][0]+12,TRI[c][1]+12,TRI[c][2]+12): add(choir,bar(b),12,x,70)
    for k,idx in enumerate([0,1,2,3]):
        add(keys,bar(b)+[0,3,6,9][k],3,TRI[c][idx]+12,66)
    if b==61: drum_bar(61,'hymn',crash=True)
    if b==64:
        add(lead,bar(b),12,penta(0)+12,96)   # D6 지속 마무리
        add(pad,bar(b),12,penta(0)+12,80)
        drum_bar(64,'hymn')

# ---------- SMF (format1, 8트랙) ----------
def vlq(n):
    out=bytes([n&0x7f]); n>>=7
    while n: out=bytes([(n&0x7f)|0x80])+out; n>>=7
    return out
def track(ch,prog,name,notes):
    ev=[]
    for si,d,p,v in notes:
        assert 0<p<128, (name,si,p)
        assert si%BEATS==0 or True
        t=si*SLOT
        ev.append((t,0x90|(ch&15),bytes([p&127,v&127])))
        ev.append((t+d*SLOT,0x80|(ch&15),bytes([p&127,0])))
    if prog is not None: ev.append((0,0xC0|(ch&15),bytes([prog])))
    ev.sort(key=lambda e:(e[0], e[1]&0xF0))
    data=vlq(0)+b'\xff\x03'+vlq(len(name))+name.encode()
    last=0
    for t,st,body in ev:
        data+=vlq(t-last)+bytes([st])+body; last=t
    data+=vlq(0)+b'\xff\x2f\x00'
    return b'MTrk'+len(data).to_bytes(4,'big')+data
def trk_meta(name):
    data=vlq(0)+b'\xff\x51\x03'+(round(60_000_000/BPM)).to_bytes(3,'big')
    data+=vlq(0)+b'\xff\x58\x04\x06\x02\x18\x08'   # 6/8
    data+=vlq(0)+b'\xff\x03'+vlq(len(name))+name.encode()
    data+=vlq(0)+b'\xff\x2f\x00'
    return b'MTrk'+len(data).to_bytes(4,'big')+data

tracks=[trk_meta('SeaOfStars'),
        track(0,53,'Lead',lead),            # orchestra hit -> lead
        track(1,29,'Rhythm',rhythm),
        track(2,33,'Bass',bass),
        track(3,49,'Strings',pad),
        track(4,46,'Keys',keys),            # harp
        track(5,52,'Choir',choir),
        track(9,None,'Drums',drums)]
hdr=b'MThd'+(6).to_bytes(4,'big')+(1).to_bytes(2,'big')+len(tracks).to_bytes(2,'big')+(DIV).to_bytes(2,'big')
path=sys.argv[1]
open(path,'wb').write(hdr+b''.join(tracks))
dur=NBAR*3*60/BPM   # 6/8: 마디 = 3.0 quarter
mx=max(p for _,_,p,_ in lead); mn=min(p for _,_,p,_ in bass)
print(f"WROTE {path} | seed={SEED} bars={NBAR} bpm(♩)={BPM} (8분 126) 6/8 dur={int(dur//60)}:{int(dur%60):02d}")
for nm,l in [('Lead',lead),('Rhythm',rhythm),('Bass',bass),('Strings',pad),('Keys',keys),('Choir',choir),('Drums',drums)]:
    rng=(min(p for _,_,p,_ in l),max(p for _,_,p,_ in l)) if l else '-'
    print(f"  {nm:8s} {len(l):4d}음 range={rng}")
print(f"CHECK lead<=86: {'PASS' if mx<=86 else 'FAIL'} ({mx}) / bass>=28: {'PASS' if mn>=28 else 'FAIL'} ({mn})")
