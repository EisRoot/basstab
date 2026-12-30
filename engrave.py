"""A4 bass clef and aligned four-string tablature, with bar-wise repeat rests."""
from __future__ import annotations
import os, sys, subprocess, json, re
from pathlib import Path
import fitz
from lilypond import executable
from edition import (BARS, ROOT, WORK, STEMS, SHORT, CUES, pitchnames, stamp, mmss)
from rhythm import Score

TEMPDIR=ROOT.parent/'tmp'/'pdfs'
TEMPDIR.mkdir(exist_ok=True,parents=True)
KEYS=[{}, {1:4,78:1,142:4},{1:1},{1:0},{1:1},{1:-3},{1:2},{1:-4}]
KEY_GPU={0:'a',1:'e',2:'b',3:'fis',4:'cis',-1:'d',-2:'g',-3:'c',-4:'f'}
def ly_pitch(i,n):
    name=pitchnames(i)[n%12]
    octv=n//12-4
    return name[0].lower()+{'':'','#':'is','b':'es'}[name[1:]]+("'"*octv if octv>=0 else ','*(-octv))

def notation(s,p,tab):
    if p.rest:return 'r'+p.dur
    h=s.hits[p.note]
    t=ly_pitch(s.i,h.midi)+p.dur
    if tab:t+='\\'+str(h.string)
    if not p.tail:t+='~'
    if s.close(p):t+=')'
    tech=s.tech(p)
    if tech in ['H','P']:
        t+='('
        if tab:t+=r'^\markup \with-color #petrol \sans \bold \fontsize #-3 "'+tech+'"'
    if tech=='slide':t+=r'\glissando'
    if tech in ('up','down','scoop') and not tab:
        if tech=='scoop':t+=r'^\markup \italic \teeny "sl. in"'
        elif tech=='down':t+=r'^\markup \italic \teeny "sl. down"'
        else:t+=r'^\markup \italic \teeny "sl. up"'
    return t

# Start pages at phrase boundaries before long tones, rests or new variations.
START_PAGES=[(),(39,77,117,152),(29,71,115,145),(55,89),(37,63),(21,47),(41,81,117),(58,114,154)]
def ly_body(s,tab=False):
    lines=[];k=0;i=s.i;last=None
    while k<len(s.bars):
        b=s.bars[k];m=b.number;tokens=[]
        if not tab:
            if m in KEYS[i]:tokens+=[r'\key '+KEY_GPU[KEYS[i][m]]+r' \minor']
            if last is None or last.bpm!=b.bpm:tokens+=[r'\tempo 4 = '+str(b.bpm)]
            if m in CUES[i]:
                tokens+=[r'\mark \markup \with-color #petrol \fontsize #-2 \sans \bold "'+mmss(stamp(i,b.tick))+'"']
        if last is None or (last.num,last.den)!=(b.num,b.den):
            tokens.append(r'\time '+f'{b.num}/{b.den}')
            if b.den==8:
                tokens.append(r"\set Timing.beatStructure = 3,3")
        rest=s.mrest(k)
        if rest:
            tokens.append({(4,4):'R1',(6,8):'R2.',(6,4):'R1.'}[b.num,b.den]+('*'+str(rest) if rest>1 else ''))
            k+=rest
        else:
            for p in s.parts[k]:
                if p.tri and p.tick%24==0:tokens.append(r'\tuplet 3/2 {')
                tokens.append(notation(s,p,tab))
                if p.tri and p.end%24==0:tokens.append('}')
            k+=1
        if k<len(s.bars):
            tokens.append('|')
            if not tab and k+1 in START_PAGES[i]:tokens.append(r'\pageBreak')
            if not tab and not rest and s.parts[k-1][-1].tail and s.tech(s.parts[k-1][-1]) in ('slide','H','P'):
                tokens.append(r'\noBreak')
        else:tokens.append(r'\bar "|."')
        lines.append('    '+' '.join(tokens)+f' % {m}')
        last=b
    return '\n'.join(lines)

START=r'''\version "2.24.3"
#(set-default-paper-size "a4")
#(set-global-staff-size STAFFSIZE)
#(define petrol (rgb-color 0.02 0.35 0.32))
\paper {
  top-margin = 25\mm
  bottom-margin = 17\mm
  left-margin = 14\mm
  right-margin = 14\mm
  ragged-last-bottom = ##f
  print-page-number = ##f
  oddHeaderMarkup = ##f
  evenHeaderMarkup = ##f
  oddFooterMarkup = ##f
  evenFooterMarkup = ##f
  top-system-spacing = #'((basic-distance . 9) (minimum-distance . 8) (padding . 1.0) (stretchability . 0))
  last-bottom-spacing = #'((basic-distance . 5) (minimum-distance . 4) (padding . 0.5) (stretchability . 0))
  system-system-spacing = #'((basic-distance . 17) (minimum-distance . 14) (padding . 4) (stretchability . 10))
}
\header { tagline = ##f }
normalPart = \compressMMRests {
  \clef "bass_8"
  \numericTimeSignature
  \set Score.barNumberVisibility = #all-bar-numbers-visible
  \override Score.BarNumber.break-visibility = ##(#f #t #t)
  \override Score.BarNumber.font-size = #-1
  \override Score.BarNumber.font-family = #'sans
  \override Score.BarNumber.color = #(rgb-color 0.20 0.32 0.33)
  \override Score.BarNumber.padding = #1.2
  \override Score.MetronomeMark.font-size = #-1
  \override Score.RehearsalMark.self-alignment-X = #LEFT
  \override Score.RehearsalMark.break-align-symbols = #'(time-signature key-signature bar-line)
  \override Score.RehearsalMark.padding = #1.2
  \override Score.RehearsalMark.extra-offset = #'(0.6 . 0)
  \override Staff.MultiMeasureRest.expand-limit = #1
  \override Staff.MultiMeasureRestNumber.font-size = #0
  \override Staff.MultiMeasureRest.minimum-length = #10
  \override Glissando.minimum-length = #2
  \override Glissando.springs-and-rods = #ly:spanner::set-spacing-rods
  \override Glissando.breakable = ##t
  \accidentalStyle modern-cautionary
ORDINARY
}
bassTab = \compressMMRests {
  \revert TabStaff.Glissando.stencil
  \revert TabStaff.TextScript.stencil
  \revert TabStaff.MultiMeasureRest.stencil
  \revert TabStaff.MultiMeasureRestNumber.stencil
  \override TabStaff.MultiMeasureRest.expand-limit = #1
  \override TabStaff.MultiMeasureRestNumber.font-size = #-1
  \override TabStaff.MultiMeasureRest.minimum-length = #10
  \override TabVoice.TabNoteHead.font-size = #1.7
  \override TabVoice.TabNoteHead.font-series = #'bold
  \override TabStaff.StaffSymbol.color = #(rgb-color 0.25 0.32 0.33)
  \override TabStaff.Glissando.breakable = ##t
  \override TabStaff.Glissando.thickness = #1.9
  \override TabStaff.Glissando.color = #petrol
  \override TabStaff.Slur.color = #petrol
  \override TabStaff.StaffSymbol.staff-space = #1.7
  \override TabVoice.TabNoteHead.details.tied-properties.break-visibility = #begin-of-line-visible
  \override TabVoice.TabNoteHead.details.tied-properties.parenthesize = ##t
  \slurUp
TABLINE
}
\score {
  \new StaffGroup <<
    \new Staff { \normalPart }
    \new TabStaff \with { stringTunings = #bass-tuning } { \bassTab }
  >>
  \layout {
    indent = 0\mm
    short-indent = 0\mm
    ragged-last = ##f
    \context {
      \Score
      \override SpacingSpanner.base-shortest-duration = #(ly:make-moment 1/16)
      \override SpacingSpanner.common-shortest-duration = #(ly:make-moment 1/16)
      \override SpacingSpanner.shortest-duration-space = #2.3
    }
    \context {
      \StaffGroup
      \override StaffGrouper.staff-staff-spacing = #'((basic-distance . 11) (padding . 2.3) (minimum-distance . 9) (stretchability . 0.5))
    }
  }
}
'''
def source(i,size=15.5):
    s=Score(i)
    return START.replace('STAFFSIZE',str(size)).replace('ORDINARY',ly_body(s)).replace('TABLINE',ly_body(s,True))

def make(i,size=15.5):
    base=TEMPDIR/STEMS[i];ly=base.with_suffix('.ly')
    ly.write_text(source(i,size))
    with base.with_suffix('.log').open('w') as log:
        proc=subprocess.run([str(executable()),'-dno-point-and-click','-o',str(base),str(ly)],stdout=log,stderr=subprocess.STDOUT,
                            cwd=TEMPDIR)
    msg=base.with_suffix('.log').read_text()
    print(STEMS[i],proc.returncode,msg.count('warning:'),'warnings',msg.count('error:'),'errors')
    if proc.returncode:
        print(msg[:1400]);return
    with fitz.open(base.with_suffix('.pdf')) as doc:
        print('pages',len(doc),'size',base.with_suffix('.pdf').stat().st_size)
        for k,p in enumerate(doc):
            p.get_pixmap(matrix=fitz.Matrix(1.65,1.65)).save(str(base)+f'-{k+1}.png')
if __name__=='__main__':
    for a in sys.argv[1:] or range(1,8):
        make(int(a),float(os.environ.get('STAFFSIZE','15.5')))
