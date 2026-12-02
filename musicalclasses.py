'''
musicalclasses contains classes for musical objects such as Scales, chord creation
etc.  They also handle creation and deletion of PyQt graphical items
'''
import logging
import re
import time
from collections import deque
from enum import property, Enum, Flag
from math import cos, radians, sin

import mido
from PyQt6.QtCore import QObject, QPointF, Qt, QThread, pyqtSignal

from PyQt6.QtWidgets import  QMessageBox

from utils import Cumulative, drawText, Pos, drawCircle, drawLine, Pens

logger = logging.getLogger(__name__)

sharp = '<sup>#</sup>'
flat = '<sup>♭</sup>'
# allKeys stores sharps and flats as one HTML enharmonic, e.g. F#/Gb.
_ENHARMONIC_KEY = re.compile(
        '^([A-G])' + re.escape(sharp) + '/([A-G])' + re.escape(flat) + '$')
_PLAIN_KEY = re.compile(r'^([A-G])([#b])$')


class ChordLevel(Enum):
    OFF = 0
    BASIC_ACCORD = 1
    ADV_ACCORD = 2
    ALL = 3


class ChordSymbol(Enum):
    RAW = 0
    JAZZ = 1
    COMMON = 2


class Scale:
    '''
    The scale class encapsulates all data and methods for a particular scale family with
    variable mode and key signature.
    param name:  The name of the scale family
    param scaleDef: A two element list containing:
                                firstModeIntervals in scaledef[0]
                                list of mode names in scaleDef[1]
    param scene:  The pyQt6 scene

    Note: firstModeIntervals are the intervals for the first (0 index) mode in semitones between the
          root tone - > 2nd scale degree,   2nd scale degree -> 3rd,
          3rd -> 4th, .... last scale degree -> root.  If there are 7 notes in a
          scale then there will be 7 intervals.  For octave scales the sum of the intervals = 12
          EX: Diatonic: Ionion mode (Maj): [2, 2, 1, 2, 2, 2, 1]
    '''
    allKeys = ["None", "C", "C" + sharp + '/D' + flat, "D", "D" + sharp + "/E" + flat, "E", "F",
               "F" + sharp + "/G" + flat, "G", "G" + sharp + "/A" + flat, "A", "A" + sharp + "/B" + flat, "B"]

    def __init__(self, name, scaleDef, scene):
        self.name = name
        logger.info(f"Scale created: {name}")
        logger.debug(scaleDef)
        self.modes = scaleDef[1]
        self.firstModeIntervals = deque(scaleDef[0])
        self.modeIndx = 0
        self.scene = scene
        self._key = None
        self._noteSemitonePositions = []
        self._notes = []
        self.CalculateModeNotePositions()
        self.CalculateNoteNames()
        self.graphicItems = []
        self.labelGroups = []
        self.noteMidiNum = dict(zip(Scale.allKeys, [0, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71]))

    @property
    def numOfNotes(self):
        return len(self.firstModeIntervals)

    @property
    def mode(self):
        return self.modes[self.modeIndx]

    @mode.setter
    def mode(self, amode):
        try:
            self.modeIndx = self.modes.index(amode)
        except:
            logger.warning('Bad mode recalled')
        self.CalculateModeNotePositions()
        self.CalculateNoteNames()
        self.deleteGraphicItems()

    @staticmethod
    def canonicalKey(name):
        """Map a plain key name onto the spelling stored in Scale.allKeys.

        Find Scale types names such as 'F#' or 'Db'. allKeys stores those
        accidentals as one HTML enharmonic ('F<sup>#</sup>/G<sup>♭</sup>').
        Naturals and names that are already stored are returned unchanged.
        """
        if not isinstance(name, str) or name in Scale.allKeys:
            return name
        plain = _PLAIN_KEY.match(name)
        if not plain:
            return name
        letter, accidental = plain.group(1), plain.group(2)
        for stored in Scale.allKeys:
            enharmonic = _ENHARMONIC_KEY.match(stored)
            if not enharmonic:
                continue
            if accidental == '#' and letter == enharmonic.group(1):
                return stored
            if accidental == 'b' and letter == enharmonic.group(2):
                return stored
        return name

    @property
    def key(self):
        return self._key

    @key.setter
    def key(self, newKey):
        # 'None' is Scale.allKeys[0]; 'none' is the legacy settings default.
        if newKey in (None, 'None', 'none'):
            self._key = None
        else:
            self._key = Scale.canonicalKey(newKey)
        self.CalculateNoteNames()
        self.deleteGraphicItems()

    @property
    def notes(self):
        return self._notes

    @property
    def noteSemitonePositions(self):
        return self._noteSemitonePositions

    def CalculateModeNotePositions(self):
        self._noteSemitonePositions = self.getModeDegRelPositions(self.modeIndx)
        logger.debug(f" scale index = {self._noteSemitonePositions}")

    def getModeDegRelPositions(self, modeIndx, scaledeg=1):
        rotIntvls = self.firstModeIntervals.copy()
        rotIntvls.rotate(-(self.modeIndx + scaledeg - 1))
        rotIntvls.appendleft(0)
        return Cumulative(list(rotIntvls))

    def CalculateNoteNames(self):
        """Given the root note the 12 notes are reordered starting with the root note.
        Note that the first item in Scale.keys is 'none' that is why Scale.keys[1:] is
        used below as it starts with 'C'  """
        if self._key == "none" or not self._key:
            # no note was selected for the root, relative scale members will be shown with roman numerals
            self._notes = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII'][:self.numOfNotes]
        else:
            # construct a chromatic list of 12 notes starting with the root
            offset = Scale.allKeys[1:].index(Scale.canonicalKey(self._key))
            self._notes = [Scale.allKeys[1:][(i + offset) % len(Scale.allKeys[1:])] for i, x in
                           enumerate(Scale.allKeys[1:])]
            self._notes = [self.notes[i] for i in self._noteSemitonePositions[:-1]]

    def drawScale(self, centerPt, rs, angOffset, pen, chordLevel, chorder, alignNote=None):
        '''
        This method draws the scale centered at x0, y0 with a radius of rs,
        an angular offset (root position), QPen to use (color, etc), chordlevel to display (simple, all, etc.),
        and if the scale should be realigned to some other root position reference note. (None for primary,
        primary root note for reference scale)
        '''
        # delete current scale graphics
        self.deleteGraphicItems()

        # If this is a reference scale (alignNote), calculate the semitone
        # delta required to align notes between the primary and reference.
        if alignNote:
            semitoneDelta = (Scale.allKeys.index(Scale.canonicalKey(self._key)) -
                             Scale.allKeys.index(Scale.canonicalKey(alignNote)))
        else:
            semitoneDelta = 0

        rt = 0.97 * rs
        if logger.getEffectiveLevel() == logging.DEBUG:
            refPtItem = drawCircle(self.scene, centerPt, 2 * rt, Pens().blue)
            self.graphicItems.append(refPtItem)

        # # statrPt is used to draw the side of the scale polygon.
        # startPt = QPointF(rs * cos(radians(angOffset + (semitoneDelta * 30))) + x0,
        #            rs * sin(radians(angOffset + (semitoneDelta * 30))) + y0)

        # scaleDeg starts with 0, not 1
        # note: increease in scale degree is CW while angle is CCW
        for scaleDeg, semitoneIndx in enumerate(self._noteSemitonePositions):
            a = radians(angOffset - (semitoneIndx + semitoneDelta) * 30)

            # coordinates of scale vertex at semitone position
            x = rs * cos(a) + centerPt.x()
            y = rs * sin(a) + centerPt.y()
            vtxPt = QPointF(x, y)

            # xt and yt are the text reference point that all text is to lie within radial to x0, y0
            xt = rt * cos(a) + centerPt.x()
            yt = rt * sin(a) + centerPt.y()

            refPt = QPointF(xt, yt)

            # This section calculates the chords for the current scaledeg and draws them
            if semitoneIndx < 12:
                noteName = self.notes[scaleDeg]
                logger.debug(f"========== {noteName} ==========")
                relchordtonepos = self.getModeDegRelPositions(self.modeIndx, scaleDeg + 1)

                logger.debug(f"INPUT TO CHORDER:  has {relchordtonepos}")
                chNames, hoverTexts = chorder.getChordNames(noteName, relchordtonepos)

                tmpgitems = []
                popuplist = []
                for cindx, chName in enumerate(chNames):
                    # This is where the graphical text items are created, all at the same point
                    if cindx == 0:
                        gitem = drawText(self.scene, QPointF(xt, yt),
                                         chName, size=14, position=Pos.RADIAL_IN,
                                         refPt=centerPt, pen=pen)
                        self.graphicItems.append(gitem)
                        tmpgitems.append(gitem)

                    # if len(hoverTexts[cindx]) > 0:
                    #     gitem.setToolTip(hoverTexts[cindx])

                    if cindx > 0:
                        if chorder.chordLevel == ChordLevel.ALL:
                            popuplist.append([chName, hoverTexts[cindx]])
                        else:
                            gitem = drawText(self.scene, QPointF(xt, yt), chName, size=14, pen=pen)
                            self.graphicItems.append(gitem)
                            tmpgitems.append(gitem)
                            gitem.setToolTip(hoverTexts[cindx])

                # No catalogued chord on this degree: the degree label is already drawn.
                # An empty popup list has no [label, hover] entry for the dropdown.
                if chorder.chordLevel == ChordLevel.ALL and popuplist:
                    gitem = drawText(self.scene, QPointF(xt, yt), popuplist, size=14, pen=pen)
                    self.graphicItems.append(gitem)
                    tmpgitems.append(gitem)

                # Labels are collected here and placed later by layout_scale_labels
                # once both the primary and reference scales have been drawn.
                self.labelGroups.append({
                    "vtx": vtxPt,
                    "center": centerPt,
                    "rs": rs,
                    "angle": a,
                    "slot": (semitoneIndx + semitoneDelta) % 12,
                    "items": list(tmpgitems),
                    "is_ref": bool(alignNote),
                    "scale": self,
                })

            scpt = QPointF(x, y)
            # Draw a small circle at the scaledeg  vertex
            self.graphicItems.append(drawCircle(self.scene, scpt, 10, pen))

            # if ref scale (alignNote) draw an additional circle to identify the root
            if scaleDeg == 0 and alignNote:
                self.graphicItems.append(drawCircle(self.scene, scpt, 16, pen))

            # draw a side of the scale polygon
            if scaleDeg > 0:
                self.graphicItems.append(drawLine(self.scene, startPt, scpt, pen=pen))
            startPt = QPointF(x, y)

    def deleteGraphicItems(self):
        logger.debug(f'deleting scale {len(self.graphicItems)} items')
        for anItem in self.graphicItems:
            self.scene.removeItem(anItem)
            del anItem
        self.graphicItems = []
        self.labelGroups = []

    def playNote(self, port, midiNote, duration):
        # Send MIDI message (e.g., note on)
        logger.debug(midiNote)
        msg = mido.Message('note_on', note=midiNote, velocity=127)
        port.send(msg)
        time.sleep(duration)
        # Send MIDI message (e.g., note off)
        msg = mido.Message('note_off', note=midiNote, velocity=0)
        port.send(msg)

    def playScale(self, midiPortName, progNum, tempo, octaves, scalePatterns):
        # Open here so a missing port is reported on the GUI thread.
        # Note I/O runs on a worker so time.sleep in playNote cannot freeze the UI.
        port = None
        started = False
        try:
            try:
                port = mido.open_output(midiPortName)
            except OSError as exc:
                _midi_alert("MIDI Port ERROR",
                            "You must select a valid MIDI device's input port from Midi settings"
                            f"\n\n{exc}")
                return

            if self._key in (None, "", "none", "None"):
                _midi_alert("MIDI Play ERROR",
                            "You must select a key note for the scale root first")
                return

            try:
                tempo_value = float(tempo)
            except (TypeError, ValueError):
                tempo_value = 0
            if tempo_value <= 0:
                _midi_alert("MIDI Tempo ERROR", "Tempo must be greater than 0.")
                return
            render_tempo = tempo if isinstance(tempo, (int, float)) else tempo_value

            def render(port=port, progNum=progNum, tempo=render_tempo,
                       octaves=octaves, scalePatterns=scalePatterns):
                self._render_scale(port, progNum, tempo, octaves, scalePatterns)

            player = _MidiPlayer(port, render)
            self._midi_alerts().hold(player)
            player.start()
            started = True
        finally:
            if port is not None and not started:
                _close_port(port)

    def _render_scale(self, port, progNum, tempo, octaves, scalePatterns):
        # Set the program change message
        program_change = mido.Message('program_change', program=progNum, channel=0,
                                      time=10)  # Change to instrument 12 on channel 0
        port.send(program_change)

        noteDuration = 60 / tempo
        octaveOffsets = [0, 12, 24]

        # make assending semitone offsets from key
        keyNum = self.noteMidiNum[self.key]
        noteNumberSequence = [keyNum + st + octOff for octOff in octaveOffsets for st in
                              self.noteSemitonePositions[:-1]]
        noteNumberSequence.append(keyNum + 12 + octaveOffsets[-1])

        numOfNotesToPlay = ((len(self.noteSemitonePositions) - 1) * octaves) + 1

        reversedNoteNumberSequence = list(reversed(noteNumberSequence))
        logger.debug(reversedNoteNumberSequence)
        revIndxToStartFrom = len(reversedNoteNumberSequence) - numOfNotesToPlay

        if MidiPattern.LINEAR_UP in scalePatterns:
            for anote in noteNumberSequence[:numOfNotesToPlay]:
                self.playNote(port, anote, noteDuration)

        if MidiPattern.LINEAR_DOWN in scalePatterns:
            for anote in reversedNoteNumberSequence[revIndxToStartFrom:]:
                self.playNote(port, anote, noteDuration)

        if MidiPattern.PATTERN_UP in scalePatterns:
            for indx, anote in enumerate(noteNumberSequence[:numOfNotesToPlay]):
                self.playNote(port, anote, noteDuration)
                if indx < numOfNotesToPlay - 1:
                    self.playNote(port, noteNumberSequence[indx + 2], noteDuration)
                    #self.playNote(port, noteNumberSequence[indx + 2], noteDuration)

        if MidiPattern.PATTERN_DOWN in scalePatterns:
            for indx, anote in enumerate(reversedNoteNumberSequence[revIndxToStartFrom:]):
                self.playNote(port, reversedNoteNumberSequence[revIndxToStartFrom + indx - 2], noteDuration)
               # self.playNote(port, reversedNoteNumberSequence[revIndxToStartFrom + indx - 1], noteDuration)
                self.playNote(port, anote, noteDuration)

        if MidiPattern.ARPEGGIO_UP in scalePatterns:
            for indx, anote in enumerate(noteNumberSequence[:numOfNotesToPlay]):
                self.playNote(port, anote, noteDuration)
                self.playNote(port, noteNumberSequence[indx + 2], noteDuration)
                self.playNote(port, noteNumberSequence[indx + 4], noteDuration)

        if MidiPattern.ARPEGGIO_DOWN in scalePatterns:
            for indx, anote in enumerate(reversedNoteNumberSequence[revIndxToStartFrom:]):
                self.playNote(port, reversedNoteNumberSequence[revIndxToStartFrom + indx - 4], noteDuration)
                self.playNote(port, reversedNoteNumberSequence[revIndxToStartFrom + indx - 2], noteDuration)
                self.playNote(port, anote, noteDuration)

    def _midi_alerts(self):
        alerts = getattr(self, "_midiAlerts", None)
        if alerts is None:
            alerts = _MidiAlerts()
            self._midiAlerts = alerts
        return alerts


# Pitch-class letter positions, and the letter distance used for each
# upward semitone interval. The tritone is spelled as a diminished fifth
# (C+6 = Gb), matching the Nydana inversion names.
_LETTER_PC = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
_LETTERS = 'CDEFGAB'
_LETTER_STEPS = (0, 1, 1, 2, 2, 3, 4, 4, 5, 5, 6, 6)
_FIFTHS_FROM_C = {
    'Fb': -8, 'Cb': -7, 'Gb': -6, 'Db': -5, 'Ab': -4, 'Eb': -3, 'Bb': -2,
    'F': -1, 'C': 0, 'G': 1, 'D': 2, 'A': 3, 'E': 4, 'B': 5,
    'F#': 6, 'C#': 7, 'G#': 8, 'D#': 9, 'A#': 10, 'E#': 11, 'B#': 12,
}
_BASS_TOKEN = re.compile(r'^(R_?)([+-]\d+)?$')
_CHORD_TOKEN = re.compile(r'^(maj|min|sev|dim)([+-]\d+)?$')


def _plain_note_name(name):
    """Strip Scale.allKeys HTML so C<sup>#</sup>/D<sup>♭</sup> becomes C#/Db."""
    if not isinstance(name, str):
        return ''
    text = name.replace(sharp, '#').replace(flat, 'b')
    return re.sub(r'<[^>]+>', '', text).strip()


def _parse_single(plain):
    match = re.fullmatch(r'([A-G])(#{1,2}|b{1,2})?', plain)
    if not match:
        return None
    marks = match.group(2) or ''
    acc = marks.count('#') - marks.count('b')
    return match.group(1), acc


def _parse_pitch(name):
    """Return (letter, accidental) for a note name, or None if it is not a pitch."""
    plain = _plain_note_name(name)
    if '/' in plain:
        left, right = (part.strip() for part in plain.split('/', 1))
        left_d = abs(_FIFTHS_FROM_C.get(left, 99))
        right_d = abs(_FIFTHS_FROM_C.get(right, 99))
        chosen = left if left_d <= right_d else right
        return _parse_single(chosen)
    return _parse_single(plain)


def _format_pitch(letter, acc):
    name = letter + ('#' * acc if acc > 0 else 'b' * (-acc) if acc < 0 else '')
    # Collapse double accidentals and E#/B#/Fb/Cb to a simple 12-note name.
    if abs(acc) >= 2 or name in ('E#', 'B#', 'Fb', 'Cb'):
        preferred = ('C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B')
        return preferred[(_LETTER_PC[letter] + acc) % 12]
    return name


def _spell_from(letter, acc, semitones):
    """Spell letter/acc plus a semitone offset, using ordinary interval letters."""
    steps = semitones % 12
    target_letter = _LETTERS[(_LETTERS.index(letter) + _LETTER_STEPS[steps]) % 7]
    target_pc = (_LETTER_PC[letter] + acc + semitones) % 12
    target_acc = target_pc - _LETTER_PC[target_letter]
    if target_acc > 6:
        target_acc -= 12
    elif target_acc < -6:
        target_acc += 12
    return _format_pitch(target_letter, target_acc)


def resolve_nydana_tooltip(recipes, root_name):
    """Turn Nydana recipes such as 'R_, min-4' into button names for root_name.

    Offsets are in fifths from the pressed bass column; after R_ they count
    from the counterbass column (the sounding note minus 4 semitones).
    + is sharpward, - is flatward. Optional buttons stay in parentheses.
    """
    if isinstance(recipes, str):
        recipes = [recipes]
    parsed = _parse_pitch(root_name)
    if parsed is None:
        return '\n'.join(recipes)
    return '\n'.join(_resolve_nydana_recipe(recipe, root_name, parsed)
                     for recipe in recipes)


def _resolve_nydana_recipe(recipe, root_name, parsed_root):
    root_letter, root_acc = parsed_root
    root_label = _plain_note_name(root_name)
    origin_letter, origin_acc = parsed_root
    parts = []
    for raw in recipe.split(','):
        token = raw.strip()
        if not token:
            continue
        optional = token.startswith('(') and token.endswith(')')
        inner = token[1:-1].strip() if optional else token
        bass = _BASS_TOKEN.fullmatch(inner)
        chord = _CHORD_TOKEN.fullmatch(inner)
        if bass:
            is_counter = bass.group(1) == 'R_'
            shift = int(bass.group(2) or 0)
            sounding = root_label if shift == 0 else _spell_from(root_letter, root_acc, shift)
            label = f'{sounding} {"counterbass" if is_counter else "bass"}'
            if is_counter:
                column = _spell_from(root_letter, root_acc, shift - 4)
                origin_letter, origin_acc = _parse_single(column)
            elif shift == 0:
                origin_letter, origin_acc = parsed_root
            else:
                origin_letter, origin_acc = _parse_single(sounding)
        elif chord:
            steps = int(chord.group(2) or 0)
            column = _spell_from(origin_letter, origin_acc, steps * 7)
            label = f'{column} {chord.group(1)}'
        else:
            label = inner
        if optional:
            label = f'({label})'
        parts.append(label)
    return ' + '.join(parts)


class Chorder():
    def __init__(self, scene, chordSymbology, level=ChordLevel.OFF):
        self.scene = scene
        self.symbology = chordSymbology
        self.chordLevel = level
        self.graphicItems = []

    @property
    def chordLevel(self):
        return self.level

    @chordLevel.setter
    def chordLevel(self, newLevel):
        self.level = newLevel

    @property
    def symbology(self):
        return self.chordsymbology

    @symbology.setter
    def symbology(self, newSym):
        self.chordsymbology = newSym

        if self.chordsymbology == ChordSymbol.RAW:
            self.rep = {'q': 'q'}
        elif self.chordsymbology == ChordSymbol.COMMON:
            self.rep = {'sev': '<sup>7</sup>'}
        elif self.chordsymbology == ChordSymbol.JAZZ:
            self.rep = {'dim': '<sup>o</sup>', 'aug': '<sup>+</sup>', 'sev': '<sup>7</sup>',
                        'maj': '<span class="music-symbol" style="font-family: Arial Unicode MS, Lucida Sans Unicode;">Δ</span>',
                        'min': '-'}
        else:
            Exception("Chorder error due to chordsymbology unknow")

    def chordformater(self, raw):
        ''' reformats chord to a specific symbology'''
        rep = dict((re.escape(k), v) for k, v in self.rep.items())
        pattern = re.compile("|".join(rep.keys()))
        text = pattern.sub(lambda m: rep[re.escape(m.group(0))], raw)
        return text

    def getChordNames(self, noteName, relchordTonePos):
        '''
        This method takes a scale, the scale degree and the note at that scale degree and returns a string
        of chords at Note that fit in the scale.  This provides an aid in music composition as to what chords
        can be used within a particular scale.   There are multiple levels:
        Simple:min, maj, 7th, dim and aug
        all: min[6 7 M7], maj[6 7], 7th[b5], aug, dim, sus2 ...

        13th chords define the basic chord types.  If the 13th is missing, then the 9th, 7th, and triad are checked.
        All thes chords are named by the highest note. Ex Cmaj13, Cmaj9, Cmaj7, Cmaj, C13, C9, C7, Cmin13, Cmin9, Cmin

        maj13 =
        min13
        dom13 =


        '''

        basicChordTypes = {(4, 7, 10): {'7': ['R, sev']},
                           (4, 7): {'maj': ['R, maj']},
                           (3, 7): {'min': ['R, min']},
                           (3, 6): {'dim': ['R, dim']}}

        advChordTypes  = {(4, 8): {'aug': ['R-4, sev+4']}, (2, 7): {'7sus2': ['R, min+1']}}

        nydanaIntervals = {(0, 4, 7): {'maj': ['R, maj']},
                           (0, 3, 7): {'min': ['R, min']},
                           (0, 4, 7, 10): {'7': ['R, sev']},
                           (4, 8): {'aug': ['R-4, sev+4']},
                           (0, 3, 6): {'dim': ['R, dim', 'R, dim-3', 'R_, dim+1'], 'm(-5)': ['R, dim-3', 'R_, dim+1']},
                           (0, 2, 7, 10): {'7sus2': ['R, min+1'], '9(≠3)': ['R, min+1']},
                           (0, 3, 6, 9): {'dim7': ['R, dim-3, dim', 'R_, dim-2, (dim+1)', 'R_, dim-2, (dim-5)']},
                           (0, 2, 4, 8): {'(+5, 9)': ['R_, sev-4']},
                           (0, 4, 7, 9): {'6': ['R, min+3, (maj)'], '6/R+4': ['R+4, min-1, (maj-4)'],
                                          '6/R+7': ['R+7, min+2, (maj-1)'],
                                          '6/R+9': ['R+9, maj-3, (min)', 'R_+9, maj+1']},
                           (0, 1, 4, 7, 9): {'6(m9)': ['R, maj+3, (maj)']},
                           (0, 4, 6, 9): {'6(-5)': ['R_, dim-5, min-5']},
                           (0, 4, 7, 10): {'7': ['R, sev, (maj)', 'R, dim+1, (maj)'], '7/R+10': ['R+10, maj+2']},
                           (0, 1, 4, 7, 10): {'7(m9)': ['R, maj, dim-2', 'R, sev, dim-2'],
                                              '7(m9)/R+10': ['R+10, dim, maj+2']},
                           (0, 1, 7, 10): {'7(≠3, m9)': ['R, dim-2']},
                           (0, 3, 4, 7, 10): {'7(m10)': ['R, min, sev', 'R, min, dim+1', 'R, maj-3, sev'],
                                              '7(m10)/R+7': ['R+7, min-1, dim', 'R+7, min-1, sev-1']},
                           (0, 4, 9, 10): {'7(13)': ['R, sev, min+3']},
                           (0, 4, 6, 10): {'7(-5)': ['R, sev-6', 'R_, sev-2']},
                           (0, 3, 4, 6, 10): {'7(-5, m10)': ['R, dim-3, sev']},
                           (0, 4, 6, 8, 10): {'7(+5, +11)': ['R, sev-4, sev']},

                           (0, 1, 5, 7, 10): {'7sus4(m9)': ['R, min-2, dim-2'], '11(m9)': ['R, min-2, (dim-2)']},
                           (0, 2, 4, 7, 10): {'9': ['R, maj, min+1', 'R, sev, min+1', 'R, min+1, dim+1'],
                                              '9/R+2': ['R+2, maj-2, dim-1'], '9/R+7': ['R+7, min, sev-1']},
                           (0, 2, 4, 6, 10): {'9(-5)': ['R, sev, sev+2']},
                           (0, 2, 4, 8, 10): {'9(+5)': ['R, sev-2, sev', 'R_, sev-4, sev+2']},
                           (0, 2, 8, 10): {'9(≠3, +5)': ['R, sev-2']},
                           (0, 2, 5, 7, 10): {'9sus4': ['R, maj-2, min+1'], '11': ['R, maj-2, (min+1)']},
                           (0, 2, 5, 8, 10): {'11(+5)': ['R, maj-2, dim-1', 'R, maj-2, min-1']},
                           (0, 2, 6, 7, 10): {'11(+11)': ['R, min+1, sev+2']},
                           (0, 2, 4, 7, 9, 10): {'13': ['R, min+1, min+3'], '13/R+4': ['R+4, min-3, min-1']},
                           (0, 2, 4, 5, 9, 10): {'13': ['R, sev, min+2']}, (0, 4, 5, 9, 10): {'13': ['R, maj-1, sev']},
                           (0, 2, 5, 7, 9, 10): {'13(≠3)': ['R, maj-1, min+1', 'R, min+1, min+2']},
                           (0, 2, 5, 9, 10): {'13(≠3)': ['R, maj-1, maj-2']},
                           (0, 1, 4, 9, 10): {'13(m9)': ['R, sev, maj+3']},
                           (0, 2, 4, 6, 9, 10): {'13(+11)': ['R, sev, maj+2']},
                           (0, 2, 4, 6, 7, 9, 10): {'13(+11)': ['R, dim+1, maj+2']},
                           (0, 4, 6, 9, 10): {'13(+11)': ['R, sev, dim+3']},
                           (0, 4, 7, 11): {'maj7': ['R, min+4, (maj)', 'R_, min-4']},
                           (0, 4, 8, 11): {'maj7(+5)': ['R, maj+4']},
                           (0, 2, 4, 7, 11): {'maj9': ['R, maj, maj+1', 'R, maj+1, min+4'],
                                              'maj9/R+2': ['R+2, maj-1, maj-2']},
                           (0, 2, 7, 11): {'maj9(≠3)': ['R, maj+1']},
                           (0, 2, 4, 8, 11): {'maj9(+5)': ['R_, maj-4, sev-4', 'R_, sev-4, dim-3']},
                           (0, 2, 5, 11): {'maj11': ['R, dim+2']}, (0, 2, 5, 7, 11): {'maj11': ['R, maj+1, sev+1']},
                           (0, 2, 5, 8, 11): {'maj11(+5)': ['R_, dim, (dim-3)', 'R, min-1, dim+2', 'R, dim-1, dim+2']},
                           (0, 2, 4, 7, 9, 11): {'maj13': ['R, maj+1, min+3']},
                           (0, 4, 7, 9, 11): {'maj13': ['R_, min-4, min-5']},
                           (0, 2, 5, 7, 9, 11): {'maj13(≠3)': ['R, maj-1, maj+1']},
                           (0, 2, 4, 6, 7, 9, 11): {'maj13(+11)': ['R, maj+2, min+4']},
                           (0, 2, 4, 6, 9, 11): {'maj13(+11)': ['R_, min-5, min-3']},
                           (0, 1, 3, 7): {'m(m9)': ['R, sev-3, (min)', 'R_, sev+1']},
                           (0, 3, 6, 8): {'m(-5, m6)': ['R_, maj, sev']},
                           (0, 2, 3, 6): {'m(-5, 9)': ['R, dim-3, sev+2']},
                           (0, 3, 8): {'m(+5)': ['R, maj-4', 'R_, maj']},
                           (0, 3, 7, 9): {'m6': ['R, dim, (min)'], 'm6/R+3': ['R_+3, dim-5, (min-5)'],
                                          'm6/R+7': ['R+7, dim-1, (min-1)'],
                                          'm6/R+9': ['R+9, min-3, (dim-3)', 'R_+9, min+1, (dim+1)']},
                           (0, 1, 3, 7, 9): {'m6(m9)': ['R, min, sev+3']},
                           (0, 3, 7, 10): {'m7': ['R, maj-3, (min)', 'R_, maj+1'], 'm7/R+10': ['R+10, min+2, (maj-1)']},
                           (0, 1, 3, 7, 10): {'m7(m9)': ['R, maj-3, sev-3', 'R, sev-3, dim-2', 'R, maj-3, dim-2']},
                           (0, 3, 6, 10): {'m7(-5)': ['R, min-3', 'R_, min+1'], 'm7(-5)/R+3': ['R+3, min, dim'],
                                           'm7(-5)/R+6': ['R_+6, min-5, dim-5'],
                                           'm7(-5)/R+10': ['R+10, dim-1, (min-1)']},
                           (0, 3, 6, 8, 10): {'m7(-5, m6)': ['R_, maj, min+1']},
                           (0, 2, 3, 7, 10): {'m9': ['R, min, min+1', 'R, maj-3, min+1'],
                                              'm9/R+2': ['R+2, min-2, min-1', 'R+2, maj-5, min-2']},
                           (0, 2, 3, 5, 7, 10): {'m9/R+5': ['R+5, min+1, min+2'],
                                                 'm11': ['R, maj-2, min', 'R, maj-3, maj-2']},
                           (0, 2, 3, 6, 10): {'m9(-5)': ['R, min-3, sev+2']},
                           (0, 2, 3, 7, 9, 10): {'m13': ['R, min+1, dim']},
                           (0, 3, 7, 9, 10): {'m13': ['R, maj-3, dim', 'R_, maj+1, dim+4']},
                           (0, 2, 3, 6, 9, 10): {'m13(+11)': ['R, min-3, maj+2']},
                           (0, 3, 6, 9, 10): {'m13(+11)': ['R_, min+1, dim-2']},
                           (0, 2, 3, 5, 8, 10): {'m13(m13)': ['R, maj-4, maj-2']},
                           (0, 3, 6, 11): {'mMaj7(-5)': ['R_, maj-3, (dim+1)']},
                           (0, 3, 8, 11): {'mMaj7(+5)': ['R_, min, (maj)']},
                           (0, 2, 3, 7, 11): {'mMaj9': ['R, min, maj+1']},
                           (0, 2, 3, 8, 11): {'mMaj9(+5)': ['R_, dim-3, min']},
                           (0, 3, 5, 7, 11): {'mMaj11': ['R, min, sev+1']},
                           (0, 2, 3, 5, 7, 11): {'mMaj11': ['R, min, dim+2']},
                           (0, 2, 3, 6, 11): {'mMaj11(+11)': ['R_, maj-3, min-3', 'R_, maj-3, sev-6']},
                           (0, 3, 5, 7, 9, 11): {'mMaj13': ['R, dim, sev+1']},
                           (0, 2, 3, 7, 9, 11): {'mMaj13': ['R, maj+1, dim']},
                           (0, 2, 3, 5, 9, 11): {'mMaj13': ['R, dim, dim+2']},
                           (0, 3, 6, 9, 11): {'mMaj13(+11)': ['R_, maj-3, sev-3', 'R_, maj-3, dim-5', 'R_, dim-5, sev-3']},
                           (0, 3, 5, 8, 11): {'mMaj13(m13)': ['R_, maj, dim', 'R_, min, dim', 'R, min-4, min-1']}}

        chordNames = [f'<p>{noteName} </p>']
        hoverText = ['']

        logger.debug(f'ChordLevel: {self.level}')

        if self.level == ChordLevel.BASIC_ACCORD:
            chordTypes = basicChordTypes
        elif self.level == ChordLevel.ADV_ACCORD:
            chordTypes = {**basicChordTypes, **advChordTypes }
        elif self.level == ChordLevel.ALL:
            chordTypes = nydanaIntervals

        if self.level != ChordLevel.OFF:
            # cName = ''
            # htxt = ''
            for ctindx, achdtypints in enumerate(chordTypes):
                if all(elem in relchordTonePos for elem in achdtypints):
                    for chdName in chordTypes[achdtypints]:
                        fullChdNam = self.chordformater(chdName)
                        htxt = chordTypes[achdtypints][chdName]
                        chordNames.append(fullChdNam)
                        hoverText.append(resolve_nydana_tooltip(htxt, noteName))
                    #
                    # if len(cName) == 0:
                    #     chordNames.append(fullChdNam)
                    # else:
                    #     chordNames.append(', ' + fullChdNam)

            #
            # if len(cName) == 0:
            #     cName = f'<p>{noteName}: {relchordTonePos} </p>'
            # else:
            #     cName = f'<p>{noteName}: ' + cName + '</p>'

        return (chordNames, hoverText)

    def drawChordKey(self, x, y):
        self.deleteGraphicItems()
        if self.symbology == ChordSymbol.RAW:
            return
        elif self.symbology == ChordSymbol.COMMON:
            txtgi = drawText(self.scene, QPointF(x, y), "7 = dom 7th chord", 12, Pos.RIGHT_CENTER)
        elif self.symbology == ChordSymbol.JAZZ:
            txtgi = drawText(self.scene, QPointF(x, y), "Δ = maj\n- = min\n+ = aug\n7 = dom 7th ", 12, Pos.RIGHT_CENTER)
        self.graphicItems.append(txtgi)

    def deleteGraphicItems(self):
        for anItem in self.graphicItems:
            self.scene.removeItem(anItem)
            del anItem
        self.graphicItems = []


class StradellaBass():
    def __init__(self, scene, x0, y0, pen):
        self.scene = scene
        self.x0 = x0
        self.y0 = y0
        self.pen = pen
        self.graphicItems = []

    def draw_Stradella(self, notePositions, showStradella):
        self.deleteGraphicItems()

        if showStradella:
            # Draws the bass and couter-bass rows relative to each other
            buttonR = 23
            spacing = 2.25 * buttonR
            numOfRows = 14
            xOffset = (numOfRows * spacing) / 2
            rOffset = buttonR / 2
            yOffset = spacing / 2
            intervlIndcies = ['R', 'm2', 'M2', 'm3', 'M3', 'P4', 'T', 'P5', 'm6', 'M6', 'm7', 'M7']
            keyints = [['P4', 'R', 'P5', 'M2', 'M6', 'M3', 'M7', 'T', 'm2', 'm6', 'm3', 'm7', 'P4', 'R'],
                       ['m2', 'm6', 'm3', 'm7', 'P4', 'R', 'P5', 'M2', 'M6', 'M3', 'M7', 'T', 'm2', 'm6']]
            for xindx in range(numOfRows):
                for yindx in range(2):
                    sx = self.x0 + (xindx * spacing) - xOffset + (yindx * rOffset)
                    sy = self.y0 - (yindx * spacing) + yOffset
                    text = keyints[yindx][xindx]
                    if intervlIndcies.index(text) in notePositions:
                        pen = self.pen.black
                    else:
                        pen = self.pen.lightGray
                    spt = QPointF(sx, sy)
                    self.graphicItems.append(drawCircle(self.scene, spt, 2 * buttonR, pen))

                    self.graphicItems.append(drawText(self.scene, spt, text, size=16, pen=pen))

    def deleteGraphicItems(self):
        logger.debug(f'deleting scale {len(self.graphicItems)} items')
        for anItem in self.graphicItems:
            self.scene.removeItem(anItem)
            del anItem
        self.graphicItems = []


def _close_port(port):
    if port is None:
        return
    try:
        port.close()
    except Exception:
        logger.exception("Failed to close MIDI port")


def _midi_alert(title, text):
    msgBox = QMessageBox()
    msgBox.setText(text)
    msgBox.setWindowTitle(title)
    msgBox.setIcon(QMessageBox.Icon.Critical)
    msgBox.setStandardButtons(QMessageBox.StandardButton.Ok)
    msgBox.exec()


class _MidiAlerts(QObject):
    """GUI-thread receiver for worker errors. The worker never touches widgets."""

    def __init__(self):
        super().__init__()
        self.players = []
        self.latest = None

    def hold(self, player):
        self.players.append(player)
        self.latest = player
        player.failed.connect(self.show_error, Qt.ConnectionType.QueuedConnection)
        player.finished.connect(self.drop, Qt.ConnectionType.QueuedConnection)

    def drop(self):
        player = self.sender()
        try:
            self.players.remove(player)
        except ValueError:
            pass

    def show_error(self, title, text):
        _midi_alert(title, text)


class _MidiPlayer(QThread):
    failed = pyqtSignal(str, str)

    def __init__(self, port, render):
        super().__init__()
        self._port = port
        self._render = render

    def run(self):
        try:
            self._render()
        except OSError as exc:
            self.failed.emit(
                "MIDI Port ERROR",
                "The MIDI port could not be used. It may have been disconnected.\n\n" + str(exc),
            )
        except KeyError:
            self.failed.emit(
                "MIDI Play ERROR",
                "You must select a key note for the scale root first",
            )
        except Exception as exc:
            self.failed.emit(
                "MIDI Play ERROR",
                f"MIDI playback failed.\n\n{type(exc).__name__}: {exc}",
            )
        finally:
            port = self._port
            self._port = None
            _close_port(port)


class MidiPattern(Flag):
    # supports: opts = MidiPattern.LINEAR_UP | MidiPattern.LINEAR_DOWN; MidiPattern.PATTERN_UP in opts
    # NONE is 0 so newPattern can OR from it without setting a stray bit.
    # The other values stay at the old auto() powers of two.
    NONE = 0
    LINEAR_UP = 2
    LINEAR_DOWN = 4
    PATTERN_UP = 8
    PATTERN_DOWN = 16
    ARPEGGIO_UP = 32
    ARPEGGIO_DOWN = 64
