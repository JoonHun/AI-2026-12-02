#!/usr/bin/env python3
# guitarpro 라이브러리 버그 우회 패치:
#  GP3File.writeMeasureHeaders는 measure.header를 쓰기 직전
#  tripletFeel을 song.tracks[0].measures[0].tripletFeel로 덮어쓴다
#  (writeSong의 _tripletFeel 초기화 지연 때문에 모든 마디 헤더가 track1 measure1 값으로 씌여짐).
#  MeasureHeader 자체의 tripletFeel(=none)을 보존하도록 쓴다.
import guitarpro as gp
from guitarpro.gp3 import GP3File

def writeMeasureHeaders(self, measures):
    previous = None
    for measure in measures:
        self._currentMeasureNumber = measure.number
        self.writeMeasureHeader(measure.header, previous)
        previous = measure.header
    self._currentMeasureNumber = None

GP3File.writeMeasureHeaders = writeMeasureHeaders
