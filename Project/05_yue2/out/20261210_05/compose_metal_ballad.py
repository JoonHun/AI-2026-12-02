#!/usr/bin/env python3
"""하드 메탈 발라드 결정적 작곡기 — 일렉기타2(리드/리듬)+베이스+드럼.
Em 키, 74BPM, 4/4, 92마디(약 4:57). 시드 1337.
구조: 인트로 클린 아르페지오 → 베이스 16분 팜뮤트 릭 → 오픈 파워코드 폭발 코러스(발라드 고음 멜로디)
     → 12마디 솔로(4마디 릭 3단계 확장 — 연습용) → 대형 마무리.
리드 상한 86 = 1현 22프렛 (연주 가능).
"""
import random, sys

BPM=74.0; DIV=480; SLOT=DIV//4; NBAR=92
SEED=int(sys.argv[2]) if len(sys.argv)>2 else 1337
rnd=random.Random(SEED)

CHORD={'Em':40,'C':48,'G':43,'D':50,'Am':45,'Bm':47}
def chords(b):
    if b<=8:   return ['Em','Em','C','D','Em','Em','G','D'][(b-1)%8]          # intro 클린
    if b<=24:  return ['Em','Em','C','D','Em','Em','G','D'][(b-9)%8]         # verse1 (릭)
    if b<=40:  return ['C','D','Em','Em','C','D','G','Em',
                       'C','D','Am','Bm','C','D','Em','Em'][(b-25)%16]       # chorus1 (오픈)
    if b<=44:  return ['Em','C','G','D'][(b-41)%4]                            # interlude
    if b<=60:  return ['Em','Em','C','D','Em','Em','G','D'][(b-45)%8]         # verse2
    if b<=76:  return ['C','D','Em','Em','C','D','G','Em',
                       'C','D','Am','Bm','C','D','Em','Em'][(b-61)%16]        # chorus2
    if b<=88:  return ['Em','C','G','D'][(b-77)%4]                            # solo 12마디
    return ['C','D','Em','Em'][(b-89)%4]                                      # outro

PENTA=[0,3,5,7,10]
def penta(i, base=76):        # 76,79,81,83,86 — Em 펜타토닉 고음역 (22프렛 이내)
    oct_,idx=divmod(i,5)
    return base+12*oct_+PENTA[idx]

lead=[]; rhythm=[]; bass=[]; drums=[]
def add(lst,si,d,p,v=95): lst.append((si,d,p,v))

# ===== INTRO 1-8: 클린 아르페지오 (단선율) + 베이스 5-8 =====
ARP={'Em':[52,55,59,64,67,71],'C':[48,52,55,60,64,67],
     'G':[43,47,50,55,59,62],'D':[50,54,57,62,66,69]}
for b in range(1,9):
    tone=ARP[chords(b)]; seq=[0,1,2,3,4,3,2,1]
    for k,idx in enumerate(seq):
        add(lead,(b-1)*16+k*2,2,tone[idx],70+6*(k%2))
    if b>=5:
        r=CHORD[chords(b)]-12
        add(bass,(b-1)*16,8,r,80); add(bass,(b-1)*16+8,6,r,70)

# ===== VERSE: 저음 16분 팜뮤트 릭 (풀에서 시드 선택) =====
RIFF_POOL=[
  [(0,1,0),(1,1,0),(2,2,0),(4,1,0),(5,1,0),(6,2,0),(8,1,0),(9,1,0),
   (10,2,0),(12,2,7),(14,2,0)],
  [(0,2,0),(2,1,0),(3,1,7),(4,2,0),(6,2,12),(8,1,0),(9,1,0),(10,1,0),
   (11,1,7),(12,4,0)],
  [(0,1,0),(1,1,0),(2,1,0),(3,1,7),(4,4,0),(8,1,0),(9,1,0),(10,1,0),
   (11,1,12),(12,2,0),(14,2,7)],
]
RIFF=RIFF_POOL[rnd.randrange(len(RIFF_POOL))]
BASS_POOL=[
  [(0,2,0),(4,2,0),(6,2,7),(8,2,0),(12,2,0),(14,2,12)],
  [(0,2,0),(2,2,0),(6,2,0),(8,2,7),(10,2,0),(14,2,0)],
]
BASSPAT=BASS_POOL[rnd.randrange(len(BASS_POOL))]
def verse(b, var=False):
    r=CHORD[chords(b)]; rb=r-12
    for k,d,iv in RIFF:
        iv2=iv if (k<12 or not var) else (12 if k==12 else iv)
        add(rhythm,(b-1)*16+k,d,r+iv2,86+(0 if k%2 else 4))
    if var and b%4==0: add(rhythm,(b-1)*16+13,1,r+7,84)
    for k,d,iv in BASSPAT:
        p=rb+iv
        if p<28: p+=12
        add(bass,(b-1)*16+k,d,p,88 if k==0 else 80)
    if b%8==7:  # 릭 끝 테일(리드 저음 응답은 금지: 고음만)
        add(lead,(b-1)*16+12,4,penta(rnd.randint(0,2)),88)

# ===== CHORUS: 오픈 파워코드 + 발라드 고음 멜로디 =====
HOOK_POOL=[
  [(0,4,3),(4,2,2),(6,2,1),(8,4,2),(12,4,0)],        # 하강형
  [(0,2,0),(2,2,2),(4,4,3),(8,2,4),(10,2,3),(12,4,2)],  # 상승-정점-하강
  [(0,4,4),(4,2,3),(6,2,2),(8,4,3),(12,2,2),(14,2,1)],  # 고음 유지형
]
HOOK=HOOK_POOL[rnd.randrange(len(HOOK_POOL))]
def chorus(b, hi=False):
    r=CHORD[chords(b)]
    add(rhythm,(b-1)*16,8,r,100); add(rhythm,(b-1)*16,8,r+7,96)
    add(rhythm,(b-1)*16+8,8,r+(12 if b%2 else 0),98); add(rhythm,(b-1)*16+8,8,r+7,94)
    rb=r-12
    for k in range(8):
        p=rb if k%2==0 else (rb+7 if rnd.random()<0.4 else rb)
        add(bass,(b-1)*16+k*2,2,p,96 if k==0 else 88)
    off=0
    if hi: off=0                                        # 이미 고음역; 대신 장식음 추가
    for k,d,i in HOOK:
        i=max(0,min(4,i+off))
        add(lead,(b-1)*16+k,d,penta(i),100+(k==0)*8)
    if b%4==3: add(lead,(b-1)*16+14,2,penta(rnd.randint(1,4)),96)   # 응답 음표
    if b%8==0 and hi: add(lead,(b-1)*16+12,4,penta(4),104)          # 장식 클라이맥스

for b in range(9,25):  verse(b,False)
for b in range(45,61): verse(b,True)
for b in range(25,41): chorus(b,False)
for b in range(61,77): chorus(b,True)

# ===== INTERLUDE 41-44 =====
for b in range(41,45):
    r=CHORD[chords(b)]
    add(rhythm,(b-1)*16,16,r,76)
    add(bass,(b-1)*16,16,r-12,82)

# ===== SOLO 77-88: 4마디 릭 3단계 (풀에서 시드 선택) =====
SOLO_POOL=[
 [ [(0,2,0),(2,2,1),(4,2,2),(6,2,3),(8,4,4),(12,2,3),(14,2,2)],                 # 상승 런
   [(0,1,4),(1,1,3),(2,2,4),(4,2,2),(6,2,3),(8,1,4),(9,1,3),(10,2,2),(12,4,1)], # 16분 믹스
   [(0,4,4),(4,2,3),(6,2,4),(8,8,4)] ],                                          # 클라이맥스
 [ [(0,2,4),(2,2,3),(4,4,2),(8,2,1),(10,2,2),(12,4,0)],                          # 하강 런
   [(0,2,2),(2,1,3),(3,1,4),(4,4,3),(8,2,4),(10,2,3),(12,2,2),(14,2,3)],
   [(0,2,1),(2,2,2),(4,2,3),(6,2,4),(8,8,4)] ],
 [ [(0,1,0),(1,1,2),(2,2,1),(4,1,3),(5,1,2),(6,2,4),(8,2,3),(10,1,4),(11,1,3),(12,4,2)],
   [(0,4,2),(4,2,3),(6,2,4),(8,4,3),(12,4,4)],
   [(0,4,3),(4,4,4),(8,4,2),(12,4,4)] ],
]
SOLO_SET=SOLO_POOL[rnd.randrange(len(SOLO_POOL))]
SOLO_L1,SOLO_L2,SOLO_L3=SOLO_SET
for bi,b in enumerate(range(77,89)):
    r=CHORD[chords(b)]
    for k in range(8): add(rhythm,(b-1)*16+k*2,2,r+(12 if k%4==1 else 0),102)
    for k in range(8): add(bass,(b-1)*16+k*2,2,r-12,98 if k==0 else 92)
    lick=SOLO_L1 if bi<4 else (SOLO_L2 if bi<8 else SOLO_L3)
    for k,d,i in lick:
        if d==0: continue
        add(lead,(b-1)*16+k,d,penta(max(0,min(4,i))),106)
    if b==88: add(lead,(b-1)*16+4,12,penta(2),110)                                   # 하강 마무리

# ===== OUTRO 89-92: 대형 코드 =====
for b in range(89,93):
    r=CHORD[chords(b)]
    add(rhythm,(b-1)*16,16,r,94); add(rhythm,(b-1)*16,16,r+7,90); add(rhythm,(b-1)*16,16,r+12,86)
    add(bass,(b-1)*16,16,r-12,94)
    if b==89: add(lead,(b-1)*16,8,penta(4),100)
    if b==91: add(lead,(b-1)*16,12,penta(2),96)
    if b==92: add(lead,(b-1)*16,16,penta(0),98)

# ===== 드럼 =====
def d_add(b,slot,p,v): drums.append(((b-1)*16+slot,1,p,v))
K,S,H,C,T1,T2=36,38,42,49,45,47
def fill(b, heavy=False):
    for k in range(9,16): d_add(b,k,S,94+(k-9)*2)
    d_add(b,14,T2,104); d_add(b,15,T1,106)
    if heavy: d_add(b,12,T1,102)
for b in range(9,93):
    if b<=24: mode='half'          # verse half-time (헤비)
    elif b<=40: mode='rock'        # chorus 풀
    elif b<=44: mode='half'
    elif b<=60: mode='half'
    elif b<=76: mode='rock'
    elif b<=88: mode='rock'        # solo
    else: mode='outro'
    if mode=='half':
        for k in range(0,16,2): d_add(b,k,H,62)
        d_add(b,0,K,98); d_add(b,6,K,88); d_add(b,8,S,96); d_add(b,14,K,86)
    elif mode=='rock':
        for k in range(0,16,2): d_add(b,k,H,84)
        if b%2==0: d_add(b,1,H,76); d_add(b,9,H,76)
        d_add(b,0,K,108); d_add(b,7,K,96); d_add(b,8,K,102); d_add(b,3,K,92)
        d_add(b,4,S,106); d_add(b,12,S,108)
    else: # outro
        if b==89: d_add(b,0,K,112); d_add(b,0,C,118)
        if b==92: d_add(b,0,K,114); d_add(b,0,S,108); d_add(b,0,C,120)
        continue
    if b==9 or (b-1)%8==0: d_add(b,0,C,114)
    if b%8==0 and b<89: fill(b, heavy=(61<=b<=88))
    if b==76: fill(b, heavy=True)   # 솔로 직전 대형 필

# ---------- SMF (format1, 5트랙) ----------
def vlq(n):
    out=bytes([n&0x7f]); n>>=7
    while n: out=bytes([(n&0x7f)|0x80])+out; n>>=7
    return out
def track(ch,prog,name,notes):
    ev=[]
    for si,d,p,v in notes:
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
    data+=vlq(0)+b'\xff\x03'+vlq(len(name))+name.encode()
    data+=vlq(0)+b'\xff\x2f\x00'
    return b'MTrk'+len(data).to_bytes(4,'big')+data

tracks=[trk_meta('MetalBallad'),
        track(0,29,'Lead',lead), track(1,30,'Rhythm',rhythm), track(2,34,'Bass',bass),
        track(9,None,'Drums',drums)]
hdr=b'MThd'+(6).to_bytes(4,'big')+(1).to_bytes(2,'big')+len(tracks).to_bytes(2,'big')+(DIV).to_bytes(2,'big')
path=sys.argv[1] if len(sys.argv)>1 else 'out/20261210_05/metalballad_src.mid'
open(path,'wb').write(hdr+b''.join(tracks))
dur=NBAR*4*60/BPM
mx=max(p for _,_,p,_ in lead); mn=min(p for _,_,p,_ in bass)
print(f"WROTE {path} | bars={NBAR} bpm={BPM} dur={int(dur//60)}:{int(dur%60):02d}")
print(f"Lead {len(lead)} (max {mx}, 허용 86 {'PASS' if mx<=86 else 'FAIL'}) / Rhythm {len(rhythm)} / Bass {len(bass)} (min {mn}, 허용 28 {'PASS' if mn>=28 else 'FAIL'}) / Drums {len(drums)}")
