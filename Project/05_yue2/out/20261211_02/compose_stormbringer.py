#!/usr/bin/env python3
"""'Stormbringer' — G단조 빠른 헤비메탈 연주곡 결정적 작곡기.
♩=150, 4/4, 48마디 ≈ 1:16. 발라드 아님: 갈롭 리프 + 16분 더블킥 + 펜타토닉 트윈 리드.
구조: Intro(4) / Riff-A(8) / Riff-A'(8) / Break(4) / Riff-B(8) / Solo(8) / Outro(4)
'탁함' 방지 설계 (사운드폰트 발음 경쟁 회피):
  - 리듬 기타 = 파워코드(루트+5도)만. 3도·장7도·9도 음정 금지(불협화 뭉개짐 원인).
  - 리드 = 단선율만. 화음 겹침 없음. 솔로 상한 86 = 1현 22프렛.
  - 킥과 베이스는 동일 슬롯 정렬(로킹), 키/코러스 패드 없음(음역 점유 제거).
Gm 펜타토닉: G Bb C D F. 코드: Gm Eb F D Cm Bb.
"""
import random, sys

BPM=150.0; DIV=480; SLOT=DIV//4   # 16분 슬롯, 16슬롯/마디
BEATS=4; NBAR=48
SEED=int(sys.argv[2]) if len(sys.argv)>2 else 7731
rnd=random.Random(SEED)

CHORD={'Gm':43,'Eb':51,'F':41,'D':50,'Cm':48,'Bb':46}
def chords(b):
    if b<=4:   return ['Gm','Gm','Eb','F'][(b-1)%4]                        # Intro (드럼 필+리프 훅)
    if b<=12:  return ['Gm','Gm','Eb','Eb','F','F','Gm','D','Gm','Gm'][(b-5)%10]   # Riff A
    if b<=20:  return ['Gm','Gm','Eb','Eb','F','F','Cm','D','Gm','Gm'][(b-13)%10]  # Riff A'
    if b<=24:  return ['Eb','F','D','D'][(b-21)%4]                          # Break (하프타임 빌드)
    if b<=32:  return ['Gm','Gm','Bb','Bb','Eb','Eb','F','D','Gm','Gm'][(b-25)%10] # Riff B
    if b<=40:  return ['Gm','Eb','F','D'][(b-33)%4]                          # Solo
    return ['Gm','Gm','Eb','F','Gm','Gm','Gm','Gm'][(b-41)%8]               # Outro

PENTA=[0,3,5,7,10]
def penta(i, base=79):     # G5=79 — 솔로 포지션 (상한 86)
    i=max(0,min(7,i))
    oct_,idx=divmod(i,5)
    return min(86, base+12*oct_+PENTA[idx])

lead=[]; rhythm=[]; bass=[]; drums=[]
def add(lst,si,d,p,v=95): lst.append((si,d,p,v))
def bar(b):
    assert 1<=b<=NBAR, b
    return (b-1)*16   # 16분 슬롯/마디 — BEATS(8분 개수)와 혼용 금지

# ===== 리프 풀 (마디당 하나, 곡 전체에서 1회 선택 — 연습 친화 반복) =====
# (slot, dur, interval_from_root) — 파워코드(0) / 단음(7=5도) 만 사용
RIFF_A_POOL=[
  [(0,1,0),(1,1,0),(2,2,0),(4,1,0),(5,1,0),(6,2,0),(8,1,0),(9,1,0),(10,2,0),(12,4,0)],   # 갈롭
  [(0,2,0),(2,1,0),(3,1,0),(4,4,0),(8,1,0),(9,1,0),(10,2,0),(12,2,0),(14,1,0),(15,1,7)], # 갈롭+킬
  [(0,3,0),(3,1,0),(4,2,0),(6,2,0),(8,3,0),(11,1,0),(12,4,0)],                            # 싱코페이트 chug
]
RIFF_B_POOL=[
  [(0,1,0),(2,1,0),(4,1,0),(6,1,0),(8,1,0),(10,1,0),(12,2,0),(14,1,0),(15,1,7)],          # 8분 스팅
  [(0,2,0),(2,2,0),(4,1,0),(5,1,0),(6,4,0),(12,1,0),(13,1,0),(14,2,0)],                   # 하프갈롭
  [(0,1,0),(1,1,0),(2,1,0),(3,1,7),(4,4,0),(8,1,0),(9,1,0),(10,1,0),(11,1,7),(12,4,0)],   # 갈롭 하모닉스风的
]
RIFF_A=RIFF_A_POOL[rnd.randrange(len(RIFF_A_POOL))]
RIFF_B=RIFF_B_POOL[rnd.randrange(len(RIFF_B_POOL))]
BASSPAT=[(0,2,0),(2,1,0),(3,1,0),(4,2,0),(6,2,0),(8,2,0),(10,1,0),(11,1,0),(12,2,0),(14,2,0)]

def riff(b, RIFF):
    r=CHORD[chords(b)]
    for k,d,iv in RIFF:
        add(rhythm,bar(b)+k,d,r+iv,96+(0 if k%2 else 4))
    for k,d,iv in BASSPAT:
        p=r-12+iv
        if p<28: p+=12
        add(bass,bar(b)+k,d,p,94 if k==0 else 86)
    if b%4==3:   # 마디 끝 8분 업비트 킥동조 (로킹)
        add(bass,bar(b)+14,2,r-12+7 if r-24+7>=28 else r-12,88)

for b in range(5,13): riff(b,RIFF_A)
for b in range(13,21): riff(b,RIFF_A)
for b in range(25,33): riff(b,RIFF_B)

# ===== Intro 1-4: 리프 훅 (드럼 오픈 필) =====
for b in range(1,5):
    r=CHORD[chords(b)]
    if b>=2:
        for k,d,iv in RIFF_A[:8]:
            add(rhythm,bar(b)+k,d,r+iv,92+(0 if k%2 else 4))
        for k,d,iv in BASSPAT[:6]:
            add(bass,bar(b)+k,d,max(28,r-12+iv),88 if k==0 else 82)
    add(lead,bar(b),4,penta(2),84)      # 훅 모티프 단음 (낮은 볼륨, 리드 프레이즈)
    if b==4:
        for k,d,i in [(8,2,4),(10,2,3),(12,4,2)]: add(lead,bar(b)+k,d,penta(i),92)

# ===== Break 21-24: 하프타임 + 빌드 (리듬 chug만, 패드 없음) =====
CHUG=[(0,4,0),(4,2,0),(6,2,0),(8,4,0),(12,2,0),(14,2,0)]
for b in range(21,25):
    r=CHORD[chords(b)]
    for k,d,iv in CHUG: add(rhythm,bar(b)+k,d,r,94+(0 if k%4 else 6))
    add(bass,bar(b),8,max(28,r-12),90); add(bass,bar(b)+8,8,max(28,r-12),84)
    if b==24:   # 빌드: 16분 chug + 스네어롤
        for k in range(0,16,1): add(rhythm,bar(b)+k,1,r,90+k)
        add(lead,bar(b),16,penta(5),96)

# ===== Solo 33-40: 4마디 릭 2세트 (단선율, 22프렛 이내) =====
SOLO_POOL=[
 [ [(0,2,0),(2,1,1),(3,1,2),(4,2,3),(6,2,2),(8,2,0),(10,1,1),(11,1,2),(12,4,3)],
   [(0,1,3),(1,1,2),(2,1,1),(3,1,2),(4,4,3),(8,2,5),(10,2,3),(12,2,2),(14,2,1)],
   [(0,2,5),(2,2,3),(4,1,2),(5,1,3),(6,2,5),(8,4,7),(12,4,5)],
   [(0,4,7),(4,2,5),(6,2,3),(8,2,2),(10,2,3),(12,4,5)] ],
 [ [(0,2,3),(2,2,2),(4,1,1),(5,1,2),(6,2,3),(8,2,5),(10,1,3),(11,1,2),(12,4,0)],
   [(0,1,5),(1,1,3),(2,2,5),(4,4,7),(8,2,5),(10,1,3),(11,1,2),(12,2,3),(14,2,2)],
   [(0,3,2),(3,1,3),(4,2,5),(6,2,7),(8,2,5),(10,2,3),(12,4,2)],
   [(0,2,1),(2,2,2),(4,2,3),(6,2,5),(8,4,7),(12,4,5)] ],
]
SOLO=SOLO_POOL[rnd.randrange(len(SOLO_POOL))]
for bi,b in enumerate(range(33,41)):
    r=CHORD[chords(b)]
    for k in range(0,16,2):   # 솔로 백킹: 8분 파워코드
        add(rhythm,bar(b)+k,2,r+(12 if k%4==0 else 0),102)
    for k in range(0,16,2):
        add(bass,bar(b)+k,2,max(28,r-12),96 if k==0 else 90)
    lick=SOLO[bi%4]
    for k,d,i in lick: add(lead,bar(b)+k,d,penta(i),110)
if True:
    add(lead,bar(40)+12,4,86,116)   # 클라이맥스 (1현 22프렛)

# ===== Outro 41-44: 대형 Gm + 마무리 리프 =====
for b in range(41,45):
    r=CHORD[chords(b)]
    add(rhythm,bar(b),8,r,100); add(rhythm,bar(b),8,r+7,94)     # 루트+5도 파워코드
    add(rhythm,bar(b)+8,8,r,98); add(rhythm,bar(b)+8,8,r+7,92)
    add(bass,bar(b),16,max(28,r-12),96)
    if b==44:
        add(rhythm,bar(b),16,r,104); add(rhythm,bar(b),16,r+7,100)
        add(lead,bar(b),16,penta(0),104)   # 마지막 단음
    elif b==41:
        add(lead,bar(b),8,penta(5),100)

# ===== 드럼 =====
K,S,H,C,O,T1,T2=36,38,42,49,51,45,47
def d_add(b,slot,p,v): drums.append((bar(b)+slot,1,p,v))
def fill(b):
    for k in range(10,16): d_add(b,k,S,96+(k-10)*2)
    d_add(b,14,T2,106); d_add(b,15,T1,108)
for b in range(1,45):
    if b<=4: mode='intro'
    elif b<=20: mode='gallop'
    elif b<=24: mode='half'
    elif b<=32: mode='gallop'
    elif b<=40: mode='dbl'
    else: mode='outro'
    if mode=='gallop':
        for k in range(0,16,2): d_add(b,k,H,74)
        d_add(b,0,K,108); d_add(b,1,K,90); d_add(b,2,K,88)
        d_add(b,8,K,104); d_add(b,9,K,88)
        d_add(b,4,S,104); d_add(b,12,S,106)
        if b%2==0: d_add(b,7,K,90)
    elif mode=='half':   # 브레이크: 하프타임 헤비
        d_add(b,0,K,114); d_add(b,6,K,96); d_add(b,8,S,112); d_add(b,12,K,100)
        for k in range(0,16,4): d_add(b,k,H,58)
    elif mode=='dbl':    # 솔로: 16분 더블킥
        for k in range(0,16,2): d_add(b,k,H,84)
        for k in range(0,16,2): d_add(b,k,K,98+(k%4==0)*8)
        d_add(b,4,S,108); d_add(b,12,S,108)
    elif mode=='intro':
        if b==1:
            for k in range(0,16,2): d_add(b,k,S,70+k*2)   # 스네어롤 오픈
            d_add(b,0,C,118)
        else:
            for k in range(0,16,2): d_add(b,k,H,70)
            d_add(b,0,K,104); d_add(b,4,S,100); d_add(b,8,K,100); d_add(b,12,S,102)
    else:
        if b==41: d_add(b,0,K,116); d_add(b,0,C,120); d_add(b,8,S,110)
        if b==44: d_add(b,0,K,118); d_add(b,0,S,112); d_add(b,0,C,122)
        continue
    if b in (5,25) or (b-5)%8==0: d_add(b,0,C,116)
    if b%8==4 and b<=32: fill(b)
    if b==32: fill(b)     # 솔로 직전 대형 필
    if b==40: fill(b)

# ---------- SMF (format1, 5트랙) ----------
def vlq(n):
    out=bytes([n&0x7f]); n>>=7
    while n: out=bytes([(n&0x7f)|0x80])+out; n>>=7
    return out
def track(ch,prog,name,notes):
    ev=[]
    for si,d,p,v in notes:
        assert 0<p<128,(name,si,p)
        assert (si+d) <= NBAR*16, (name, si, d, p)  # 마디 수 초과 라이터 방지 (16슬롯/마디)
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
    data+=vlq(0)+b'\xff\x58\x04\x04\x02\x18\x08'   # 4/4
    data+=vlq(0)+b'\xff\x03'+vlq(len(name))+name.encode()
    data+=vlq(0)+b'\xff\x2f\x00'
    return b'MTrk'+len(data).to_bytes(4,'big')+data

tracks=[trk_meta('Stormbringer'),
        track(0,29,'Lead',lead),
        track(1,30,'Rhythm',rhythm),
        track(2,33,'Bass',bass),
        track(9,None,'Drums',drums)]
hdr=b'MThd'+(6).to_bytes(4,'big')+(1).to_bytes(2,'big')+len(tracks).to_bytes(2,'big')+(DIV).to_bytes(2,'big')
path=sys.argv[1]
open(path,'wb').write(hdr+b''.join(tracks))
dur=NBAR*4*60/BPM
mx=max(p for _,_,p,_ in lead); mn=min(p for _,_,p,_ in bass)
print(f"WROTE {path} | seed={SEED} bars={NBAR} bpm={BPM} 4/4 dur={int(dur//60)}:{int(dur%60):02d}")
for nm,l in [('Lead',lead),('Rhythm',rhythm),('Bass',bass),('Drums',drums)]:
    last=max(si+d for si,d,p,_ in l) if l else 0
    rng=(min(p for _,_,p,_ in l),max(p for _,_,p,_ in l)) if l else '-'
    print(f"  {nm:8s} {len(l):4d}음 range={rng} last_slot={last} ({(last+15)//16}마디 사용)")
print(f"CHECK lead<=86: {'PASS' if mx<=86 else 'FAIL'} ({mx}) / bass>=28: {'PASS' if mn>=28 else 'FAIL'} ({mn})")
