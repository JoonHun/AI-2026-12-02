#!/usr/bin/env python3
"""G단조 헤비 메탈 발라드 'Iron Prayer' — 결정적 작곡기 (시드 인자).
♩=66, 4/4, 72마디(~4:21). Gm-Eb-F-D 진행, 갈롭 릭, 브레이다운, 더블킥.
구조: Intro(클린) / V1(갈롭) / Chorus1(오픈+발라드 멜로디) / Breakdown(chug)
      / V2(갈롭 변주) / Chorus2(장식) / Solo 12마디(4마디 릭×3) / Outro(대형 코드)
리드 상한 86 = 1현 22프렛. Gm 펜타토닉: 74,77,79,81,84,86.
"""
import random, sys

BPM=66.0; DIV=480; SLOT=DIV//4; NBAR=72
SEED=int(sys.argv[2]) if len(sys.argv)>2 else 2027
rnd=random.Random(SEED)

CHORD={'Gm':43,'Eb':51,'F':41,'D':50,'Cm':48,'Bb':46}
def chords(b):
    if b<=6:   return ['Gm','Gm','Eb','F','Gm','Gm'][(b-1)%6]                 # intro
    if b<=18:  return ['Gm','Gm','Gm','Gm','Eb','Eb','F','F',
                       'Gm','Gm','Cm','D','Gm','Gm'][(b-7)%12]                # verse1
    if b<=26:  return ['Eb','F','Gm','Gm','Eb','F','D','D'][(b-19)%8]         # chorus1
    if b<=32:  return ['Gm','Gm','D','D','Eb','F'][(b-27)%6]                  # breakdown
    if b<=44:  return ['Gm','Gm','Gm','Gm','Eb','Eb','F','F',
                       'Gm','Gm','Cm','D','Gm','Gm'][(b-33)%12]               # verse2
    if b<=52:  return ['Eb','F','Gm','Gm','Eb','F','D','D'][(b-45)%8]         # chorus2
    if b<=64:  return ['Gm','Eb','F','D'][(b-53)%4]                           # solo
    return ['Gm','Gm','Cm','Gm','Eb','F','D','Gm'][(b-65)%8]                  # outro

PENTA=[0,3,5,7,10]
def penta(i, base=74):                      # 74,77,79,81,84,(86) — 22프렛 이내
    i=max(0,min(5,i))
    oct_,idx=divmod(i,5)
    return base+12*oct_+PENTA[idx]

lead=[]; rhythm=[]; bass=[]; drums=[]
def add(lst,si,d,p,v=95): lst.append((si,d,p,v))
def bar(b): return (b-1)*16

# ===== INTRO 1-6: 클린 아르페지오 (단선율) + 베이스 5- =====
ARP={'Gm':[55,58,62,65,67,70],'Eb':[51,55,58,63,67,70],
     'F':[53,57,60,65,69,72],'Cm':[48,51,55,60,63,67],'D':[50,54,57,62,66,69]}
for b in range(1,7):
    tone=ARP[chords(b)]; seq=[0,1,2,3,4,3,2,1]
    for k,idx in enumerate(seq):
        add(lead,bar(b)+k*2,2,tone[idx],70+6*(k%2))
    if b>=5:
        r=CHORD[chords(b)]-12
        add(bass,bar(b),8,r,80); add(bass,bar(b)+8,6,r,70)

# ===== VERSE: 갈롭 릭 (풀에서 시드 선택) =====
GALLOP_POOL=[
  [(0,1,0),(1,1,0),(2,2,0),(4,1,0),(5,1,0),(6,2,0),(8,1,0),(9,1,0),
   (10,2,0),(12,2,0),(14,1,0),(15,1,7)],
  [(0,1,0),(1,1,0),(2,1,0),(3,1,12),(4,4,0),(8,1,0),(9,1,0),(10,1,0),
   (11,1,12),(12,4,0)],
]
GALLOP=GALLOP_POOL[rnd.randrange(len(GALLOP_POOL))]
BASSPAT=[(0,2,0),(3,2,0),(4,2,7),(6,2,0),(8,2,0),(11,2,0),(12,2,7),(14,2,0)]
def verse(b, hi=False):
    r=CHORD[chords(b)]+(12 if hi and b%4>=2 else 0); rb=CHORD[chords(b)]-12
    for k,d,iv in GALLOP:
        add(rhythm,bar(b)+k,d,r+iv,90+(0 if k%2 else 5))
    for k,d,iv in BASSPAT:
        p=rb+iv
        if p<28: p+=12
        add(bass,bar(b)+k,d,p,90 if k==0 else 82)
    if b%6==6: add(lead,bar(b)+12,4,penta(rnd.randint(0,2)),90)   # 고음 응답(단선율)

for b in range(7,19):  verse(b,False)
for b in range(33,45): verse(b,True)

# ===== CHORUS: 오픈 파워코드 + 발라드 멜로디 (훅 풀) =====
HOOK_POOL=[
  [(0,4,3),(4,2,2),(6,2,1),(8,4,2),(12,4,0)],
  [(0,2,0),(2,2,2),(4,4,3),(8,2,5),(10,2,3),(12,4,2)],
  [(0,4,5),(4,2,3),(6,2,2),(8,4,3),(12,2,2),(14,2,1)],
]
HOOK=HOOK_POOL[rnd.randrange(len(HOOK_POOL))]
def chorus(b, deco=False):
    r=CHORD[chords(b)]
    add(rhythm,bar(b),8,r,100); add(rhythm,bar(b),8,r+7,96)
    add(rhythm,bar(b)+8,8,r+(12 if b%2 else 0),98); add(rhythm,bar(b)+8,8,r+7,94)
    rb=CHORD[chords(b)]-12
    for k in range(8):
        p=rb if k%2==0 else (rb+7 if rnd.random()<0.4 else rb)
        add(bass,bar(b)+k*2,2,p,96 if k==0 else 88)
    for k,d,i in HOOK:
        add(lead,bar(b)+k,d,penta(i),100+(k==0)*8)
    if b%4==2: add(lead,bar(b)+14,2,penta(rnd.randint(2,5)),96)
    if deco and b%4==0: add(lead,bar(b)+12,4,penta(5),104)        # 장식 클라이맥스

for b in range(19,27): chorus(b,False)
for b in range(45,53): chorus(b,True)

# ===== BREAKDOWN 27-32: 초저음 chug (연습 코어) =====
CHUG=[(0,2,0),(2,1,0),(4,2,0),(6,1,0),(8,2,0),(10,1,0),(12,2,0),(14,2,0)]
for b in range(27,33):
    r=CHORD[chords(b)]
    for k,d,iv in CHUG: add(rhythm,bar(b)+k,d,r,96+(0 if k%4 else 6))
    rb=r-12
    for k in range(0,16,4): add(bass,bar(b)+k,4,rb,94)

# ===== SOLO 53-64: 4마디 릭 3세트 (풀에서 시드 선택) =====
SOLO_POOL=[
 [ [(0,2,0),(2,2,1),(4,2,2),(6,2,3),(8,4,5),(12,2,3),(14,2,2)],
   [(0,1,5),(1,1,3),(2,2,5),(4,2,2),(6,2,3),(8,1,5),(9,1,3),(10,2,2),(12,4,1)],
   [(0,4,5),(4,2,3),(6,2,5),(8,8,5)] ],
 [ [(0,2,5),(2,2,3),(4,4,2),(8,2,1),(10,2,2),(12,4,0)],
   [(0,2,2),(2,1,3),(3,1,5),(4,4,3),(8,2,5),(10,2,3),(12,2,2),(14,2,3)],
   [(0,2,1),(2,2,2),(4,2,3),(6,2,5),(8,8,5)] ],
 [ [(0,1,0),(1,1,2),(2,2,1),(4,1,3),(5,1,2),(6,2,5),(8,2,3),(10,1,5),(11,1,3),(12,4,2)],
   [(0,4,2),(4,2,3),(6,2,5),(8,4,3),(12,4,5)],
   [(0,4,3),(4,4,5),(8,4,2),(12,4,5)] ],
]
SOLO_L1,SOLO_L2,SOLO_L3=SOLO_POOL[rnd.randrange(len(SOLO_POOL))]
for bi,b in enumerate(range(53,65)):
    r=CHORD[chords(b)]
    for k in range(8): add(rhythm,bar(b)+k*2,2,r+(12 if k%4==1 else 0),104)
    for k in range(8): add(bass,bar(b)+k*2,2,r-12,98 if k==0 else 92)
    lick=SOLO_L1 if bi<4 else (SOLO_L2 if bi<8 else SOLO_L3)
    for k,d,i in lick: add(lead,bar(b)+k,d,penta(i),108)
    if b==64: add(lead,bar(b)+4,12,penta(3),112)

# ===== OUTRO 65-72: 대형 코드 =====
for b in range(65,73):
    r=CHORD[chords(b)]
    add(rhythm,bar(b),16,r,96); add(rhythm,bar(b),16,r+7,92); add(rhythm,bar(b),16,r+12,88)
    add(bass,bar(b),16,r-12,94)
    if b==65: add(lead,bar(b),8,penta(5),100)
    if b==69: add(lead,bar(b),12,penta(3),96)
    if b==72: add(lead,bar(b),16,penta(0),98)

# ===== 드럼 =====
def d_add(b,slot,p,v): drums.append((bar(b)+slot,1,p,v))
K,S,H,C,T1,T2=36,38,42,49,45,47
def fill(b, dbl=False):
    for k in range(9,16): d_add(b,k,S,94+(k-9)*2)
    d_add(b,14,T2,104); d_add(b,15,T1,106)
    if dbl:
        for k in (0,2,4,6,8,12): d_add(b,k,T1,106)   # tom 더블트림(더블킥 느낌)
for b in range(7,73):
    if b<=18: mode='gallop'
    elif b<=26: mode='rock'
    elif b<=32: mode='bd'
    elif b<=44: mode='gallop'
    elif b<=52: mode='rock'
    elif b<=64: mode='dbl'
    else: mode='outro'
    if mode=='gallop':
        for k in range(0,16,2): d_add(b,k,H,68)
        d_add(b,0,K,104); d_add(b,1,K,88); d_add(b,2,K,86)
        d_add(b,8,K,100); d_add(b,9,K,86)
        d_add(b,4,S,100); d_add(b,12,S,102)
    elif mode=='rock':
        for k in range(0,16,2): d_add(b,k,H,84)
        if b%2==0: d_add(b,1,H,76); d_add(b,9,H,76)
        d_add(b,0,K,108); d_add(b,7,K,96); d_add(b,8,K,102); d_add(b,3,K,92)
        d_add(b,4,S,106); d_add(b,12,S,108)
    elif mode=='bd':   # 브레이다운: 하프타임 + chug 동조 킥
        for k in range(0,16,4): d_add(b,k,H,60)
        d_add(b,0,K,112); d_add(b,2,K,96); d_add(b,6,K,100); d_add(b,8,K,112); d_add(b,14,K,98)
        d_add(b,8,S,110)
    elif mode=='dbl':  # 솔로: 16분 더블킥 질주
        for k in range(0,16,2): d_add(b,k,H,80)
        for k in range(0,16,2): d_add(b,k,K,94+(k%4==0)*10)
        d_add(b,4,S,104); d_add(b,12,S,106)
    else:
        if b==65: d_add(b,0,K,114); d_add(b,0,C,118)
        if b==72: d_add(b,0,K,116); d_add(b,0,S,108); d_add(b,0,C,120)
        continue
    if b in (7,27) or (b-7)%8==0: d_add(b,0,C,114)
    if b%8==6 and b<65: fill(b, dbl=(b>=45))
    if b==52: fill(b, dbl=True)    # 솔로 직전 대형 필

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

tracks=[trk_meta('IronPrayer'),
        track(0,29,'Lead',lead), track(1,30,'Rhythm',rhythm), track(2,34,'Bass',bass),
        track(9,None,'Drums',drums)]
hdr=b'MThd'+(6).to_bytes(4,'big')+(1).to_bytes(2,'big')+len(tracks).to_bytes(2,'big')+(DIV).to_bytes(2,'big')
path=sys.argv[1]
open(path,'wb').write(hdr+b''.join(tracks))
dur=NBAR*4*60/BPM
mx=max(p for _,_,p,_ in lead); mn=min(p for _,_,p,_ in bass)
print(f"WROTE {path} | seed={SEED} bars={NBAR} bpm={BPM} dur={int(dur//60)}:{int(dur%60):02d}")
print(f"Lead {len(lead)} (max {mx}, 허용 86 {'PASS' if mx<=86 else 'FAIL'}) / Rhythm {len(rhythm)} / Bass {len(bass)} (min {mn}, 허용 28 {'PASS' if mn>=28 else 'FAIL'}) / Drums {len(drums)}")
