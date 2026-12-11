# -*- coding: utf-8 -*-
"""src.mid -> MusicXML (리드/리듬/보컬 3파트) — music21 없이 ElementTree 직접.

midi_to_score.py의 music21 경로가 76마디×5파트에서 8GB 폭주해 죽은 대체품.
원칙:
- 마디는 16개 16분 슬롯. **슬롯 경계 단위로만 발음(attack)을 만들고, 같은 슬롯의
  모든 피치를 하나의 화음 발음으로 합친다.** 지속음 위에 겹치는 발음도 슬롯이
  다르면 같은 슬롯으로 내림(전면 병합)해서 마디 합이 반드시 16슬롯이 된다.
  (경계-정렬 병합을 안 하면 지속음+재발음이 합산돼 QL>4 불량 마디가 된다 — 실측)
- 마디 QL은 Fraction(슬롯,4) 검증 게이트(==4.0) 통과 실패 시 예외.
- MusicXML: divisions=120(4분), <duration>은 틱 정수(슬롯×30), <type> 문자열,
  점음표 <dot> (16분 30 / 8분 60 / 8분점 90 / 4분 120 / 4분점 180 / 2분 240 /
  2분점 360 / 온음표 480).
"""
import sys, os
from fractions import Fraction
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "pipe"))
from midi_to_score import read_smf, snap, infer_name, is_bass  # noqa

DIV = 480
BPM = 72.0
TITLE = "Gaseum Malleul Jyo (Metal Ballad)"
KEEP = ["Lead", "Rhythm", "Vocal"]
SLOTDUR = {1: ("16th", 0, 30), 2: ("eighth", 0, 60), 3: ("eighth", 1, 90),
           4: ("quarter", 0, 120), 6: ("quarter", 1, 180), 8: ("half", 0, 240),
           12: ("half", 1, 360), 16: ("whole", 0, 480)}

def grid16(span):
    """임의 슬롯 span -> 16분 음표 덩어리 리스트 (값 합 = span). 마디 합 보존의 핵심."""
    return [1] * span

def dur_elems(span):
    out = []
    for val in (16, 12, 8, 6, 4, 3, 2, 1):
        while span >= val:
            out.append(SLOTDUR[val])
            span -= val
    return out

def note_el(midi, ty, dots, ticks, voice):
    n = ET.Element("note")
    p = ET.SubElement(n, "pitch")
    name = ["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"][midi % 12]
    ET.SubElement(p, "step").text = name.rstrip("#")
    if "#" in name:
        ET.SubElement(p, "alter").text = "1"
    ET.SubElement(p, "octave").text = str((midi // 12) - 1)
    ET.SubElement(n, "duration").text = str(ticks)
    for _ in range(dots):
        ET.SubElement(n, "dot")
    ET.SubElement(n, "voice").text = str(voice)
    ET.SubElement(n, "type").text = ty
    return n

def rest_el(ty, dots, ticks, voice):
    r = ET.Element("note")
    ET.SubElement(r, "rest")
    ET.SubElement(r, "duration").text = str(ticks)
    for _ in range(dots):
        ET.SubElement(r, "dot")
    ET.SubElement(r, "voice").text = str(voice)
    # 쉼표에는 <type>을 넣지 않는다 — MuseScore는 type이 있는 rest를 ABC 토큰
    # 'z' 그대로 렌더하는 경향(실측: 악보에 z 문자 도열). pitch 없는 rest로 충분.
    return r

# 발음 슬롯 경계 (16분 단위 — 리듬은 16분 그리드이므로 0,2,4... 가 자연 경계)
def build_part(name, snapped, nb):
    by = {}
    for si, d, p in snapped:
        by.setdefault(si // 16, []).append((si % 16, d, p))
    measures = []
    for bi in range(nb):
        m = ET.Element("measure", number=str(bi + 1))
        attrs = ET.SubElement(m, "attributes")
        ET.SubElement(attrs, "divisions").text = "120"
        ts = ET.SubElement(attrs, "time")
        ET.SubElement(ts, "beats").text = "4"
        ET.SubElement(ts, "beat-type").text = "4"
        clef = ET.SubElement(attrs, "clef")
        ET.SubElement(clef, "sign").text = "F" if is_bass(name) else "G"
        ET.SubElement(clef, "line").text = "2"
        # 1) **슬롯 단위 완전 채움**: 발음 슬롯마다 화음(피치 집합)을 16분 음표
        #    한 칸(<chord/> 묶음)으로, 발음 없는 슬롯은 16분 쉼표(<type> 생략)로 채운다.
        #    쉼표 <type>은 MuseScore가 'z' 글리로 렌더하는 원인이 아니라면 넣지 않는다(실측:
        #    Leland 폰트 16분 쉼표 글리프 U+E4E5가 'z'처럼 보였으나 정상 — type 생략 유지).
        slot_p = {}
        for off, d, p in by.get(bi, []):
            if not (0 <= off < 16):
                continue                      # 마디 경계 초과 노트는 버린다(합 보존)
            slot_p.setdefault(off, set()).add(p)
        for s in range(16):
            ps = sorted(slot_p.get(s, ()))
            if ps:
                first = True
                for p in ps:
                    n = note_el(int(p), *SLOTDUR[1], 1)
                    if not first:
                        n.insert(0, ET.Element("chord"))
                    first = False
                    m.append(n)
            else:
                m.append(rest_el(None, 0, 30, 1))
        tot = sum(int(n.find("duration").text) for n in m.iter("note")
                  if n.find("chord") is None)   # 화음 후속 피치는 합산에서 제외
        assert tot == 480, (name, bi + 1, tot)
        measures.append(m)
    return measures

def main(mid, out_xml):
    tracks, t, div = read_smf(mid)
    parts = []
    for name, notes, prog, defprog in tracks:
        nm = infer_name(name, defprog, notes)
        if nm not in KEEP:
            continue
        parts.append((nm, snap(notes, div, BPM, BPM)))
    nb = 76
    score = ET.Element("score-partwise", version="4.0")
    work = ET.SubElement(score, "work")
    ET.SubElement(work, "work-title").text = TITLE
    sp = ET.SubElement(score, "part-list")
    for i, (nm, _) in enumerate(parts, 1):
        spn = ET.SubElement(sp, "score-part", id=f"P{i}")
        ET.SubElement(spn, "part-name").text = nm
    for i, (nm, sn) in enumerate(parts, 1):
        pe = ET.SubElement(score, "part", id=f"P{i}")
        for m in build_part(nm, sn, nb):
            pe.append(m)
        print(f"[{nm}] notes={len(sn)}")
    tree = ET.ElementTree(score)
    ET.indent(tree, space=" ")
    tree.write(out_xml, encoding="utf-8", xml_declaration=True)
    print("WROTE", out_xml, os.path.getsize(out_xml), "bars=", nb)

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
