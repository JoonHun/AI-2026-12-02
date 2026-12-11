#!/usr/bin/env python3
# 「사랑을 위하여」 (orchestral 풀버전) MusicXML — 보컬+리듬기타(파워코드)+리드기타(간주리프/솔로)
# out/orchestral_transcribed.abc 의 세그먼트 구조를 1:1 보존. 조성 Dm, BPM 82 (원본 ABC 기준).
import os, re
from music21 import (stream, note, chord as mc, key, tempo, metadata,
                     layout, clef as m21clef, expressions)

BPM = 82
SRC = "out/orchestral_transcribed.abc"
TUNE = [40, 45, 50, 55, 59, 64]
# 분수 비정상 길이를 정수 비트로 스냅 (음악21 MusicXML 변환이 분수 beat 을 거부함)
SNAP = [0.125, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0]
def snap_ql(q):
    if q <= 0: return 0.5
    return min(SNAP, key=lambda s: abs(s - q))
ROOT_SEMI = {'C':0,'D':2,'E':4,'F':5,'G':7,'A':9,'B':11}
LET = dict(ROOT_SEMI)

def abc_to_midi(acc, n, com):
    m = 60 + LET[n.upper()]
    if n.isupper(): m -= 12
    return m + acc.count('^') - acc.count('_') - com.count(',')

def parse_root(code):
    m = re.match(r'([A-G][#b]?)', code.split('/')[0])
    r = m.group(1)
    return (ROOT_SEMI[r[0]] + (1 if '#' in r else -1 if 'b' in r else 0)) % 12

def power_fret(code):
    return (parse_root(code) - 2) % 12

def tok_notes(barstr, shift=False):
    s = re.sub(r'"[^"]*"', '', barstr)
    if s.strip() in ('Z','Z4','Z2','Z|','Z4|','Z2|',''):
        return [(None, 4.0)]
    toks = re.findall(r'([_^=]*)([A-Ga-g])(,*)(\d*)', s)
    toks = [t for t in toks if t[1] not in 'Z']
    out=[]; tot=0
    for acc,n,com,dur in toks:
        q=snap_ql((int(dur) if dur else 1)/8.0)
        midi=abc_to_midi(acc,n,com)
        # 기타 리드 음역: 62 이상은 한 옥타브 내려 오픈포지션(12프렛 이내)으로
        if shift and midi >= 62: midi -= 12
        out.append((midi, q)); tot+=q
    if tot < 4.0-1e-6:
        out.append((None, snap_ql(4.0-tot)))
    elif tot > 4.0+1e-6:
        # 합이 4박을 넘으면 앞쪽 음부터 4박에 맞춰 자름
        acc2=0; tmp=[]
        for midi,q in out:
            if acc2+q>4.0+1e-6: tmp.append((midi, snap_ql(max(4.0-acc2,0.125)))); break
            tmp.append((midi,q)); acc2+=q
        out=tmp if acc2>0 else out[:1]
    return out

def flatten(path):
    lines=open(path).read().splitlines()
    voice=None; V=[]; I=[]; codes=[]
    for ln in lines:
        if ln.startswith('V: Vocal'): voice='V'; continue
        if ln.startswith('V: Ins'): voice='I'; continue
        if ln.startswith('V:') or ln.startswith('M:') or ln.startswith('%') or ln.startswith('X:') or ln.startswith('T:') or ln.startswith('L:') or ln.startswith('Q:') or ln.startswith('K:'):
            voice=None; continue
        if ln.strip() and voice:
            for b in [x for x in ln.split('|') if x.strip()]:
                cs=re.findall(r'"([^"]+)"',b); code=cs[-1] if cs else None
                if voice=='V': V.append(b); codes.append(code)
                else: I.append(b)
    while len(I)<len(V): I.append('Z')
    n=len(V); return V[:n], I[:n], codes[:n]

V,I,codes=flatten(SRC)
NBARS=len(V)
last=None
for i,c in enumerate(codes):
    if c: last=c
    elif last: codes[i]=last
codes=[c or 'Dm' for c in codes]

score=stream.Score()
score.insert(0, tempo.MetronomeMark(number=BPM))
md=metadata.Metadata(); md.title="사랑을 위하여 (Symphonic Metal Full)"
md.composer="Kim Jong-hwan / arr. Hermes (YuE2)"; score.insert(0,md)
score.insert(0, key.KeySignature(-1))

pv=stream.Part(); pv.partName="Vocal (Melody)"
pr=stream.Part(); pr.partName="Rhythm Guitar (Drop D)"
pl=stream.Part(); pl.partName="Lead Guitar (Lick/Solo)"

for i in range(NBARS):
    num=i+1
    mv=stream.Measure(number=num)
    for midi,q in tok_notes(V[i]):
        if midi is None: mv.append(note.Rest(quarterLength=q))
        else:
            x=note.Note(); x.pitch.midi=midi; x.quarterLength=q; mv.append(x)
    mv.insert(0, expressions.TextExpression(codes[i]))
    pv.append(mv)
    mr=stream.Measure(number=num); mr.append(m21clef.TabClef())
    fr=power_fret(codes[i])
    for _ in range(8):
        c=mc.Chord([TUNE[0]+fr,TUNE[1]+fr+2,TUNE[2]+fr+4]); c.quarterLength=0.5; mr.append(c)
    pr.append(mr)
    ml=stream.Measure(number=num); ml.append(m21clef.TabClef())
    for midi,q in tok_notes(I[i], shift=True):
        if midi is None: ml.append(note.Rest(quarterLength=q))
        else:
            x=note.Note(); x.pitch.midi=midi; x.quarterLength=q; ml.append(x)
    pl.append(ml)

def inject_staff_details(path):
    # music21 10.5.2 MusicXML writer 가 TAB 음표에 <string>/<fret> 을 쓰지 않는다.
    # 악기를 6현 기타로 못 알아본 MuseScore 가 모든 TAB 숫자를 1로 고정 렌더링하는 버그를
    # 막으려면 <attributes> 에 staff-details 6줄 튜닝을 명시해야 한다.
    import re
    x = open(path).read()
    tunings = [(40,'D',None,2),(45,'A',None,2),(50,'D',None,3),(55,'G',None,3),(59,'B',None,3),(64,'E',None,4)]
    def sd():
        s = '          <staff-details>\n            <staff-lines>6</staff-lines>\n'
        for i,(m,st,al,oc) in enumerate(tunings):
            s += f'            <staff-tuning line="{i+1}">\n              <tuning-step>{st}</tuning-step>\n'
            if al: s += f'              <tuning-alter>{al}</tuning-alter>\n'
            s += f'              <tuning-octave>{oc}</tuning-octave>\n            </staff-tuning>\n'
        s += '          </staff-details>\n'
        return s
    parts = [m.start() for m in re.finditer(r'<part id="P', x)]
    for idx in (2,1):  # rhythm, lead (0=vocal)
        ae = x.find('</attributes>', parts[idx])
        x = x[:ae] + sd() + x[ae:]
    open(path,'w').write(x)

layout.StaffGroup([pv,pr,pl], symbol="brace", barTogether=True)
for p in (pv,pr,pl):
    score.insert(0, p)
os.makedirs("out", exist_ok=True)
out="out/sarangeul_orchestral_transcribed.musicxml"
score.write("musicxml", out)
inject_staff_details(out)
print("WROTE", out, os.path.getsize(out), "bytes")
print("총 마디:", NBARS, "| 코드(앞12):", codes[:12])
s2=__import__('music21').converter.parse(out)
for p in s2.parts: print("  ", p.partName, len(p.getElementsByClass('Measure')), "bars")
