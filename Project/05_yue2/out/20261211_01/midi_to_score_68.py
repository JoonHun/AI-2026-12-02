#!/usr/bin/env python3
# 원곡 SMF(6/8, 12슬롯/마디) -> MusicXML + gp5 직접 생성 (결정적, 4/4 강عدم 사용 금지)
# midi_to_score.py의 GP5 규칙(SKILL)을 6/8 그리드로 일반화:
#   QT=960(4분), measure=1440틱(6/8), 비트=16분 240틱, 12슬롯, note.value==fret,
#   드럼 value==킷번호, 동일 슬롯 현번호 중복 금지, sustained merge 없음(--no-merge 전제).
import sys, os
sys.path.insert(0,'/home/joons/Project/05_yue2/pipe')
import gp5_tripletfix  # writeMeasureHeaders 버그 우회 (필수: guitarpro使用前 import)
import guitarpro as gp
from midi_to_score import read_smf, snap, pick, decompose, STD6, BASS4, KIT, is_drums, is_bass, is_piano

SLOTS=12; Q4=4; QT=960; DIV=480   # DIV = 작곡기 SMF division (틱/4분)
def bar_start(mi): return 2*QT + mi*SLOTS*240

def to_musicxml(parts, bpm, title, out_xml):
    from music21 import chord, meter, tempo, stream, note as m21note, metadata as md
    from fractions import Fraction
    score=stream.Score(); score.insert(0, md.Metadata(title=title))
    for p in parts:
        part=stream.Part(partName=p['name'])
        part.insert(0, tempo.MetronomeMark(number=bpm))
        notes=p['snapped']; nb=max(1, -(-max((si+d for si,d,_ in notes), default=SLOTS)//SLOTS))
        by={}
        for si,d,p_ in notes: by.setdefault(si//SLOTS,[]).append((si,d,p_))
        for bi in range(nb):
            bar=stream.Measure(number=bi+1); bar.insert(0, meter.TimeSignature('6/8'))
            rel=Fraction(0)
            ons=sorted(set(si for si,_,_ in by.get(bi,[])))
            for si in ons:
                roff=Fraction(si%SLOTS,4)
                if roff>rel:
                    rr=m21note.Rest(); rr.duration.quarterLength=float(roff-rel)
                    bar.insert(float(rel), rr)
                grp=[(pp,d) for s2,d,pp in by[bi] if s2==si]
                d=min(max(d for _,d in grp), SLOTS-si%SLOTS)
                ps=sorted(set(pp for pp,_ in grp))
                n=chord.Chord([m21note.Note(midi=x).pitch for x in ps]) if len(ps)>1 \
                  else m21note.Note(midi=ps[0])
                n.duration.quarterLength=float(Fraction(d,4))
                bar.insert(float(roff), n); rel=roff+Fraction(d,4)
            if rel<3:
                rr=m21note.Rest(); rr.duration.quarterLength=float(3-rel)
                bar.insert(float(rel), rr)
            part.insert(bi*3, bar)
        # 마디 길이 정합성 검사: 6/8 = 3.0 quarter. 어긋나면 조용히 넘기지 않고 실패.
        for bar in part.getElementsByClass('Measure'):
            if abs(bar.duration.quarterLength - 3.0) > 1e-6:
                raise ValueError(f"part '{p['name']}' measure {bar.number} QL={bar.duration.quarterLength} != 3.0")
        score.insert(0, part)
    score.write('musicxml', fp=out_xml)

def to_gp5(parts, bpm, title, out_gp5):
    nb=max(max((si//SLOTS for si,_,_ in p['snapped']), default=0)+1 for p in parts)
    song=gp.Song(title=title, artist="Hermes", album="Sea of Stars",
                 words="Hermes", music="Hermes", tab="Hermes",
                 tempoName="Symphonic 6/8", tempo=int(round(bpm)))
    song.measureHeaders=[]
    # 섹션 마커는 라이브러리 왕복 버그(Marker→tripletFeel 스트림 불일치)로 보류
    for i in range(nb):
        h=gp.MeasureHeader(number=i+1,start=bar_start(i),
            timeSignature=gp.TimeSignature(6,gp.Duration(8,False),[3,3]))
        h.tripletFeel=gp.TripletFeel.none
        song.measureHeaders.append(h)
    song.tracks=[]
    for no,p in enumerate(parts, start=1):
        name=p['name']; d=is_drums(name); b=is_bass(name)
        tr=gp.Track(song, number=no, name=name, fretCount=24, offset=0)
        # 트랙 첫 마디 tripletFeel = 라이브러리 버그 회피(MeasureHeader 미복사) — 의도된 값
        song.measureHeaders[0].tripletFeel=gp.TripletFeel.none
        tuning=[0]*6 if d else (BASS4 if b else STD6)
        tr.strings=[gp.GuitarString(i+1,tuning[i]) for i in range(6)]
        inst=0 if d else (33 if b else (0 if is_piano(name) else 25))
        bank=120 if d else (0 if is_piano(name) else 121)
        ch=8 if d else min(no-1,7)
        tr.channel=gp.MidiChannel(channel=ch,effectChannel=1,instrument=inst,
                                  volume=104,balance=64,chorus=2,reverb=4,
                                  phaser=0,tremolo=0,bank=bank)
        tr.measures=[]
        by={}
        for si,du,m in p['snapped']: by.setdefault(si//SLOTS,{}).setdefault(si%SLOTS,[]).append(m)
        for mi in range(nb):
            m=gp.Measure(tr,song.measureHeaders[mi])
            v0,v1=gp.Voice(m),gp.Voice(m); m.voices=[v0,v1]
            base=bar_start(mi)
            slots=by.get(mi,{})
            occ=sorted(slots)
            pos=0
            def add_rest(upto_slots):
                nonlocal pos
                if pos>=upto_slots: return
                span=upto_slots-pos
                for val,dot,sl in decompose(span):
                    bt=gp.Beat(v0,notes=[],duration=gp.Duration(val,dot),effect=gp.BeatEffect())
                    bt.start=base+pos*240
                    if b: bt.octave=gp.Octave.ottavaBassa
                    bt.status=gp.BeatStatus.normal
                    v0.beats.append(bt); pos+=sl
            for j,k in enumerate(occ):
                add_rest(k)
                nxt=occ[j+1] if j+1<len(occ) else SLOTS
                span=min(nxt-k,SLOTS-k)
                used=set(); placed_notes=[]
                for midi in sorted(set(slots[k])):
                    if d:
                        sn=KIT.get(midi,4); tries=0
                        while sn in used and tries<6: sn=6 if sn<=1 else sn-1; tries+=1
                        used.add(sn); placed_notes.append((midi,sn,midi))
                    else:
                        tun=BASS4 if b else STD6
                        lo_f=2 if b else (3 if 'lead' in name.lower() else 0)
                        sf=pick(midi,tun,lo_f,22,used) or pick(midi,tun,0,22,used)
                        if not sf: continue
                        used.add(sf[0])
                        placed_notes.append((midi,sf[0],sf[1]))
                for val,dot,sl in decompose(span):
                    bt=gp.Beat(v0,notes=[],duration=gp.Duration(val,dot),effect=gp.BeatEffect())
                    bt.start=base+pos*240
                    if b: bt.octave=gp.Octave.ottavaBassa
                    bt.status=gp.BeatStatus.normal
                    for midi,sn,fr in placed_notes:
                        bt.notes.append(gp.Note(beat=bt,value=fr,velocity=gp.Velocities.default,
                                                string=sn,type=gp.NoteType.normal))
                    v0.beats.append(bt); pos+=sl
            add_rest(SLOTS)
            e=gp.Beat(v1,notes=[],duration=gp.Duration(4,False),effect=gp.BeatEffect())
            e.start=base; e.status=gp.BeatStatus.empty; v1.beats=[e]
            tr.measures.append(m)
        song.tracks.append(tr)
    gp.write(song,out_gp5)

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument('mids', nargs='+')
    ap.add_argument('--bpm', type=float, required=True)
    ap.add_argument('--title', default='Sea of Stars')
    ap.add_argument('--out', required=True)
    a=ap.parse_args()
    parts=[]
    for mp in a.mids:
        tracks,t,div=read_smf(mp)
        grid=t if t else 120.0
        for name,notes,prog,defprog in tracks:
            if not name: continue
            parts.append({'name':name,'notes':notes,'_grid':grid,'_div':div})
    for p in parts:
        # 그리드 복원: 작곡기는 slot*(DIV//4) 정수 틱으로 쓴다.
        # div==DIV 이면 slot = tick*4//div 정확 복원(부동소수 BPM 라운딩 무관).
        div0=p['_div']
        if div0==DIV:
            def q(x,_=None):
                return x*4//div0
        else:
            grid=p['_grid']; k=4.0*a.bpm/(div0*grid)
            def q(x,_k=k):
                v=x*_k; f=v-int(v)
                if f>1-1e-4: return int(v)+1
                if f<1e-4: return int(v)
                return round(v)
        clipped=[]
        for s,e,pt,v,ch in p['notes']:
            si=q(s); d=max(1,q(e-s))
            d=min(d, SLOTS-(si%SLOTS))
            clipped.append((si,d,pt))
        p['snapped']=clipped
    # 드럼 외 지속음 병합 없음(작곡기 MIDI는 이미 의도된 리듬)
    for p in parts:
        ns=p['notes']
        print(f"[{p['name']}] {len(ns)}음 range={(min(n[2] for n in ns),max(n[2] for n in ns)) if ns else '-'}")
    to_musicxml(parts,a.bpm,a.title,a.out+'.musicxml')
    to_gp5(parts,a.bpm,a.title,a.out+'.gp5')
    print("WROTE",a.out+'.musicxml',os.path.getsize(a.out+'.musicxml'),"/",a.out+'.gp5',os.path.getsize(a.out+'.gp5'),"bpm=",a.bpm)
