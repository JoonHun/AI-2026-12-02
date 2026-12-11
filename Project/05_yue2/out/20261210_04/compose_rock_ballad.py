#!/usr/bin/env python3
"""록 발라드 연주곡 결정적 작곡기 — 일렉기타2(리드/리듬 파워코드)+베이스+드럼.
Em 키, 76BPM, 4/4, 88마디(약 4:38). 시드 고정으로 재현 가능.
출력: 4트랙 SMF (Lead pc29 overdrive / Rhythm pc30 distortion / Bass pc34 / Drums ch9)
"""
import random, struct, sys

BPM=76.0; DIV=480; SLOT=DIV//4   # 16분 = 120 tick
NBAR=88
rnd=random.Random(42)

# ---------- 화성 (마디별 근음 MIDI, 기타 저음역) ----------
# Em 키 록 발라드: verse Em-Em-C-D-Em-Em-C-G / chorus C-D-Em-Bm 반복
CHORD={
 'Em':40,'C':48,'G':43,'D':50,'Am':45,'Bm':47,
}
def chords(b):  # b: 1-based bar
    if b<=8:   return ['Em','G','C','D','Em','G','C','D'][(b-1)%8]           # intro
    if b<=24:  return ['Em','Em','C','D','Em','Em','C','G'][(b-9)%8]         # verse1
    if b<=40:  return ['C','D','Em','Bm','C','D','Em','Em'][(b-25)%8]        # chorus1
    if b<=48:  return ['Em','C','G','D','Em','C','G','D'][(b-41)%8]          # interlude
    if b<=64:  return ['Em','Em','C','D','Em','Em','C','G'][(b-49)%8]        # verse2
    if b<=80:  return ['C','D','Em','Bm','C','D','Em','Em'][(b-65)%8]        # chorus2
    if b<=84:  return ['Em','C','G','D'][(b-81)%4]                            # solo
    return ['C','D','Em','Em'][(b-85)%4]                                      # outro

PENTA=[0,3,5,7,10]  # Em 펜타토닉
def penta(i, base=64):
    oct_,idx=divmod(i,5)
    return base+12*oct_+PENTA[idx]

# ---------- 파트 생성: (slot_abs, dur_slots, pitch, vel) ----------
lead=[]; rhythm=[]; bass=[]; drums=[]
def add(lst,si,d,p,v=95): lst.append((si,d,p,v))

# ===== INTRO 1-8: 리드 아르페지오 (단선율 8분) + 베이스 저음 만음 =====
ARP={'Em':[52,55,59,64,67,71],'G':[43,47,50,55,59,62],
     'C':[48,52,55,60,64,67],'D':[50,54,57,62,66,69]}
for b in range(1,9):
    tone=ARP[chords(b)]; seq=[0,1,2,3,4,3,2,1]
    for k,idx in enumerate(seq):
        add(lead,(b-1)*16+k*2,2,tone[idx],72+6*(k%2))
    if b>=5:
        r=CHORD[chords(b)]-12
        add(bass,(b-1)*16,8,r,80); add(bass,(b-1)*16+8,6,r,70)

# ===== VERSE 9-24 / 49-64 =====
def verse(b, dense=False):
    r=CHORD[chords(b)]; rb=r-12
    # 리듬: 낮은 다이내믹스 파워서저 (후렴 대비 덤핑)
    if dense and b%2==0:
        for k in range(4): add(rhythm,(b-1)*16+k*4,3,r,72)     # 4분 팜뮤트 feel
        add(rhythm,(b-1)*16+12,4,r+7,70)
    else:
        add(rhythm,(b-1)*16,16,r,68); add(rhythm,(b-1)*16+8,8,r+7,64)
    # 베이스: 8분 루트 패턴
    pat=[0,2,4,6,8,10,12,14]
    for j,k in enumerate(pat):
        if j in (3,7) and rnd.random()<0.4: continue            # 호흡
        p=rb if j%2==0 else (rb+7 if rnd.random()<0.3 else rb)
        add(bass,(b-1)*16+k,2,p,82+8*(j==0))
    # 리드 스파스 응답 (2마디에 한 번 장기음)
    if b%4==0:
        i=rnd.randint(4,9)
        add(lead,(b-1)*16+rnd.choice([8,0]),rnd.choice([6,8]),penta(i),84)

# ===== CHORUS 25-40 / 65-80 =====
def chorus(b, hi=False):
    r=CHORD[chords(b)]
    # 리듬: 8분 파워코드 스트로크 (옥타브 교대)
    for k in range(8):
        add(rhythm,(b-1)*16+k*2,2, r+(12 if k in(3,5) else 0),96+(k==0)*10)
    if b%4==0: add(rhythm,(b-1)*16+14,2,r,92)                    # 업비트 익스센션
    # 베이스: 8분 루트 + 5도 통과음
    for k in range(8):
        p=rb_=(r-12)
        if k in (2,6) and rnd.random()<0.5: p=rb_+7
        add(bass,(b-1)*16+k*2,2,p,95 if k==0 else 88)
    # 리드 멜로디: 모티프 워크 (단선율)
    base=rnd.randint(5,7) if not hi else rnd.randint(6,9)
    slots=[(0,2),(2,2),(4,2),(6,2),(8,4),(12,4)]
    if rnd.random()<0.4: slots=[(0,2),(2,2),(4,4),(8,2),(10,2),(12,4)]
    i=base
    for k,d in slots:
        if rnd.random()<0.15: continue                            # 호흡(쉼)
        i=max(3,min(9,i+rnd.choice([-2,-1,-1,1,1,2])))
        add(lead,(b-1)*16+k,d,penta(i),96+(k==0)*8)
    if b%8==0: add(lead,(b-1)*16+14,2,penta(min(i+1,9)),92)              # 응답 꼬리

# ===== INTERLUDE 41-48: 리드 모티프 + 베이스, 리듬 반음꼴 패드 =====
for b in range(41,49):
    r=CHORD[chords(b)]
    add(rhythm,(b-1)*16,8,r,70); add(rhythm,(b-1)*16+8,8,r+12,66)
    for k in range(4): add(bass,(b-1)*16+k*4,3,r-12,86)
    i=rnd.randint(7,9)
    for k,d in [(0,4),(4,2),(6,2),(8,4),(12,4)]:
        if rnd.random()<0.2: continue
        i=max(5,min(9,i+rnd.choice([-1,1,2])))
        add(lead,(b-1)*16+k,d,penta(i),90)

for b in range(9,25):  verse(b,False)
for b in range(49,65): verse(b,True)
for b in range(25,41): chorus(b,False)
for b in range(65,81): chorus(b,True)

# ===== SOLO 81-84: 고음 16분 런 =====
for b in range(81,85):
    r=CHORD[chords(b)]
    for k in range(8): add(rhythm,(b-1)*16+k*2,2,r+(12 if k%4==1 else 0),100)
    for k in range(8): add(bass,(b-1)*16+k*2,2,r-12,96 if k==0 else 90)
    i=9
    for k in range(0,16,2):
        if rnd.random()<0.25: continue
        i=max(8,min(9,i+rnd.choice([-2,1,2,2,-1])))
        add(lead,(b-1)*16+k,rnd.choice([1,2]),penta(i),104)
    if b==84: add(lead,(b-1)*16+8,8,penta(9),108)                # 클라이맥스 장기음

# ===== OUTRO 85-88 =====
for b in range(85,89):
    r=CHORD[chords(b)]
    add(rhythm,(b-1)*16,16,r,88); add(rhythm,(b-1)*16,16,r+7,84)
    add(bass,(b-1)*16,16,r-12,90)
    if b==85: add(lead,(b-1)*16,12,penta(9),92)
    if b==88: add(lead,(b-1)*16,16,penta(7),96)                   # 마지막 Em 장기음

# ===== 드럼 =====
def d_add(b,slot,p,v): drums.append(((b-1)*16+slot,1,p,v))
K,S,H,C=36,38,42,49
def fill(b):
    for k in range(9,16): d_add(b,k,S,90+ (k-9)*2)
    d_add(b,14,47,100); d_add(b,15,45,100)
for b in range(9,89):
    mode='verse' if (9<=b<=24 or 41<=b<=48) else 'rock'
    if 85<=b: mode='outro'
    if mode=='outro':
        if b==85: d_add(b,0,K,105); d_add(b,0,C,112)
        if b==88: d_add(b,0,K,110); d_add(b,0,S,105); d_add(b,0,C,115)
        continue
    for k in range(0,16,2): d_add(b,k,H,64 if mode=='verse' else 80)
    if mode=='verse':
        d_add(b,0,K,92); d_add(b,8,K,88); d_add(b,4,S,88); d_add(b,12,S,92)
    else:
        d_add(b,0,K,104); d_add(b,7,K,92); d_add(b,8,K,98)
        d_add(b,4,S,102); d_add(b,12,S,106)
        if b%2==0: d_add(b,10,H,84)
    if b==9 or (b-1)%8==0: d_add(b,0,C,110)                        # 사이클 크래시
    if b%8==0: fill(b)

# ---------- SMF writer (format1, 5트랙: tempo + 4파트) ----------
def vlq(n):
    out=bytes([n&0x7f]); n>>=7
    while n: out=bytes([(n&0x7f)|0x80])+out; n>>=7
    return out
def trk(events):
    events.sort(key=lambda e:(e[0], e[2][0]&0xF0==0x80 and 0 or 1))  # tick, (off 먼저)
    data=b''; last=0
    for t,ch,body in events:
        data+=vlq(t-last)+bytes([ch|body[0]])+bytes(body[1:]); last=t
    data+=vlq(0)+b'\xff\x2f\x00'
    return b'MTrk'+len(data).to_bytes(4,'big')+data

def part_track(ch,prog,name,notes):
    ev=[(0,ch,[0xC0,prog])]
    for si,d,p,v in notes:
        t=si*SLOT
        ev.append((t,ch,[0x90,p,v]))
        ev.append((t+d*SLOT,ch,[0x80,p,0]))
    body=trk(ev)
    nm=b'\xff\x03'+vlq(len(name))+name.encode()
    data=vlq(0)+nm+body[len(vlq(0)+b'\xff\x2f\x00'):]  # noop safeguard
    # 간단히: name 이벤트 앞, 종료 이벤트 유지
    data=vlq(0)+nm+trk(ev)[4:]
    return b'MTrk'+len(data).to_bytes(4,'big')+data

tempo_ev=[(0,0,[0xFF,0x51]+[3]+list((round(60_000_000/BPM)).to_bytes(3,'big')))]
# meta는 별도 직렬화 (ch 바이트와 combine 불가) -> 수동
def trk_meta(name):
    data=vlq(0)+b'\xff\x51\x03'+(round(60_000_000/BPM)).to_bytes(3,'big')
    data+=vlq(0)+b'\xff\x03'+vlq(len(name))+name.encode()
    data+=vlq(0)+b'\xff\x2f\x00'
    return b'MTrk'+len(data).to_bytes(4,'big')+data

def track(ch,prog,name,notes):
    ev=[]
    for si,d,p,v in notes:
        t=si*SLOT
        ev.append((t,0x90|(ch&15),bytes([p&127,v&127])))
        ev.append((t+d*SLOT,0x80|(ch&15),bytes([p&127,0])))
    ev.append((0,0xC0|(ch&15),bytes([prog])))
    ev.sort(key=lambda e:(e[0], e[1]&0xF0))
    data=vlq(0)+b'\xff\x03'+vlq(len(name))+name.encode()
    data+=vlq(0)+b'\xff\xc0' if False else b''
    last=0
    for t,st,body in ev:
        data+=vlq(t-last)+bytes([st])+body; last=t
    data+=vlq(0)+b'\xff\x2f\x00'
    return b'MTrk'+len(data).to_bytes(4,'big')+data

tracks=[trk_meta('RockBallad'),
        track(0,29,'Lead',lead), track(1,30,'Rhythm',rhythm),
        track(2,34,'Bass',bass), track(4,0,'Drums',[(s,d,p,v) for s,d,p,v in drums])]
# 드럼은 ch9
def track9(name,notes):
    ev=[]
    for si,d,p,v in notes:
        t=si*SLOT
        ev.append((t,0x99,bytes([p&127,v&127])))
        ev.append((t+d*SLOT,0x89,bytes([p&127,0])))
    ev.sort(key=lambda e:(e[0], e[1]&0xF0))
    data=vlq(0)+b'\xff\x03'+vlq(len(name))+name.encode()
    last=0
    for t,st,body in ev:
        data+=vlq(t-last)+bytes([st])+body; last=t
    data+=vlq(0)+b'\xff\x2f\x00'
    return b'MTrk'+len(data).to_bytes(4,'big')+data
tracks[4]=track9('Drums',drums)

hdr=b'MThd'+(6).to_bytes(4,'big')+(1).to_bytes(2,'big')+len(tracks).to_bytes(2,'big')+(DIV).to_bytes(2,'big')
out=hdr+b''.join(tracks)
path=sys.argv[1] if len(sys.argv)>1 else 'out/20261210_04/rockballad_src.mid'
open(path,'wb').write(out)
dur=NBAR*4*60/BPM
print(f"WROTE {path} {len(out)}B | bars={NBAR} bpm={BPM} dur={dur:.0f}s ({int(dur//60)}:{int(dur%60):02d})")
print(f"Lead {len(lead)} / Rhythm {len(rhythm)} / Bass {len(bass)} / Drums {len(drums)}")
