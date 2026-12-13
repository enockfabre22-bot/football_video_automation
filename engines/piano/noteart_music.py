"""
noteart_music.py — Mélodies du domaine public pour le style "note art" (ajouter un air = une entrée de TUNES).

Une mélodie = suite "note:durée" (en temps ; "R" = silence) + des accords "symbole[:durée]" (défaut : chord_beats).
  shift : transposition fixe (demi-tons) pour tenir dans le couloir doré si4-do6 ; bar : 3 pour les airs à 3 temps.
Dans la vidéo, la mélodie tombe sous forme de NOTES DORÉES sur ses vraies touches, et les notes des images sont
accordées sur l'harmonie du moment (tones_at) : on voit tout ce qu'on entend.
"""
STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
CHORDS = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10)}

_JB_A = "E5:1 E5:1 E5:2 E5:1 E5:1 E5:2 E5:1 G5:1 C5:1.5 D5:.5 E5:4 "
_JB_B = "F5:1 F5:1 F5:1.5 F5:.5 F5:1 E5:1 E5:1 E5:.5 E5:.5 E5:1 D5:1 D5:1 E5:1 D5:2 G5:2 "
_JB_C = "F5:1 F5:1 F5:1.5 F5:.5 F5:1 E5:1 E5:1 E5:.5 E5:.5 G5:1 G5:1 F5:1 D5:1 C5:4 "
_DECK_A = "G5:1.5 F5:.5 E5:1 D5:1 C5:1 D5:1 E5:1 C5:1 D5:.5 E5:.5 F5:.5 D5:.5 E5:1.5 D5:.5 C5:1 B4:1 C5:2 "
_CAN = "C5:2 D5:.5 F5:.5 E5:.5 D5:.5 G5:1 G5:1 G5:.5 A5:.5 E5:.5 F5:.5 D5:1 D5:1 D5:.5 F5:.5 E5:.5 D5:.5 "
_ODE = "E5:1 E5:1 F5:1 G5:1 G5:1 F5:1 E5:1 D5:1 C5:1 C5:1 D5:1 E5:1 "
_TW_A = "C5:1 C5:1 G5:1 G5:1 A5:1 A5:1 G5:2 F5:1 F5:1 E5:1 E5:1 D5:1 D5:1 C5:2 "
_TELL = "G4:.25 G4:.25 G4:.5 G4:.25 G4:.25 G4:.5 G4:.25 G4:.25 C5:.5 D5:.5 E5:.5 "
_MIN = ("D5:1 G4:.5 A4:.5 B4:.5 C5:.5 D5:1 G4:1 G4:1 E5:1 C5:.5 D5:.5 E5:.5 F#5:.5 G5:1 G4:1 G4:1 "
        "C5:1 D5:.5 C5:.5 B4:.5 A4:.5 B4:1 C5:.5 B4:.5 A4:.5 G4:.5 ")
_TREE = "G4:1 C5:.75 C5:.25 C5:1 D5:1 E5:.75 E5:.25 E5:1.5 E5:.5 D5:.5 E5:.5 F5:1 B4:1 D5:1 C5:1 "
_BELL = "C6:1 B5:.5 C6:.5 A5:1 "
_SPRING = "E5:.5 E5:.5 E5:.5 D5:.25 C5:.25 G5:1.5 G5:.25 F5:.25 "
_SUS = "E5:1 G5:1 G5:1.5 A5:.5 G5:1 E5:1 C5:1.5 D5:.5 "

TUNES = {
    # ------------------------------------------------------------ Noël et Nouvel An
    "jingle_bells": {"name": "Jingle Bells", "melody": _JB_A + _JB_B + _JB_A + _JB_C,
                     "chords": "C C C C F C D7 G7 C C C C F C G7 C", "chord_beats": 4},
    "jingle_bells_short": {"name": "Jingle Bells", "melody": _JB_A + _JB_C, "chords": "C C C C F C G7 C", "chord_beats": 4},
    "deck_the_halls": {
        "name": "Deck the Halls",
        "melody": _DECK_A * 2 + "D5:1.5 E5:.5 F5:1 D5:1 E5:1.5 F5:.5 G5:1 D5:1 E5:.5 F#5:.5 G5:1 A5:.5 B5:.5 C6:1 "
                  "B5:1 A5:1 G5:2 G5:1.5 F5:.5 E5:1 D5:1 C5:1 D5:1 E5:1 C5:1 A5:.5 A5:.5 A5:.5 A5:.5 G5:1.5 F5:.5 "
                  "E5:1 D5:1 C5:2",
        "chords": "C C C C G7 C G7 C C C C C G7 C G7 C G7 G7 C G C D7 G G C C C C F C G7 C", "chord_beats": 2},
    "god_rest_ye": {
        "name": "God Rest Ye Merry Gentlemen",
        "melody": "D5:1 A5:1 A5:1 G5:1 F5:1 E5:1 D5:1 C5:1 D5:1 E5:1 F5:1 G5:1 A5:4 " * 2,
        "chords": "Dm Dm Dm C Bb C A A Dm Dm Dm C Bb C A A", "chord_beats": 2},
    "we_wish_you": {
        "name": "We Wish You a Merry Christmas", "shift": 5, "bar": 3,
        "melody": "G4:1 C5:1 C5:.5 D5:.5 C5:.5 B4:.5 A4:1 A4:1 A4:1 D5:1 D5:.5 E5:.5 D5:.5 C5:.5 B4:1 G4:1 G4:1 "
                  "E5:1 E5:.5 F5:.5 E5:.5 D5:.5 C5:1 A4:1 G4:.5 G4:.5 A4:1 D5:1 B4:1 C5:2 "
                  "G4:1 C5:1 C5:1 C5:1 B4:2 B4:1 C5:1 B4:1 A4:1 G4:2 D5:1 E5:1 D5:1 C5:1 G5:1 G4:1 G4:.5 G4:.5 "
                  "A4:1 D5:1 B4:1 C5:2",
        "chords": "C:4 F:3 D7:3 G:3 C:3 F:3 F:1 D7:1 G7:1 C:2 C:4 G:3 D7:3 G:3 C:3 C:3 F:1 D7:1 G7:1 C:2"},
    "o_christmas_tree": {
        "name": "O Christmas Tree", "shift": 3, "bar": 3,
        "melody": _TREE * 2 + "R:.5 G5:.5 G5:.5 E5:.5 A5:1.5 G5:.5 G5:.5 F5:.5 F5:1 R:.5 F5:.5 F5:.5 D5:.5 G5:1.5 F5:.5 "
                  "F5:.5 E5:.5 E5:1 " + _TREE,
        "chords": "C:4 C:3 G7:3 C:2 C:4 C:3 G7:3 C:2 C:3 G7:3 G7:3 C:3 C:4 C:3 G7:3 C:2"},
    "joy_to_the_world": {
        "name": "Joy to the World",
        "melody": "C6:1 B5:.75 A5:.25 G5:1.5 F5:.5 E5:1 D5:1 C5:1.5 G5:.5 A5:1.5 A5:.5 B5:1.5 B5:.5 C6:1.5 C6:.5 "
                  "C6:.5 B5:.5 A5:.5 G5:.5 G5:.75 F5:.25 E5:.5 C6:.5 C6:.5 B5:.5 A5:.5 G5:.5 G5:.75 F5:.25 E5:.5 E5:.5 "
                  "E5:.5 E5:.5 E5:.5 E5:.25 F5:.25 G5:1.5 F5:.25 E5:.25 D5:.5 D5:.5 D5:.5 D5:.25 E5:.25 F5:1.5 E5:.25 D5:.25 "
                  "C5:.5 C6:1 A5:.5 G5:.75 F5:.25 E5:.5 F5:.5 E5:1 D5:1 C5:4",
        "chords": "C C G7 C F G7 C C C C C C C G7 G7 C C G7 C C", "chord_beats": 2},
    "carol_of_the_bells": {
        "name": "Carol of the Bells", "bar": 3,
        "melody": _BELL * 8 + "E5:.5 F#5:.5 G#5:.5 A5:.5 B5:.5 C6:.5 B5:1 A5:1 E5:1 " * 2 + _BELL * 4,
        "chords": "Am C F C Am C F Am E7 Am E7 Am Am C F Am", "chord_beats": 3},
    "auld_lang_syne": {
        "name": "Auld Lang Syne", "shift": 3,
        "melody": "G4:1 C5:1.5 C5:.5 C5:1 E5:1 D5:1.5 C5:.5 D5:1 E5:1 C5:1.5 C5:.5 E5:1 G5:1 A5:3 A5:1 "
                  "G5:1.5 E5:.5 E5:1 C5:1 D5:1.5 C5:.5 D5:1 E5:1 C5:1.5 A4:.5 A4:1 G4:1 C5:3 "
                  "A5:1 G5:1.5 E5:.5 E5:1 C5:1 D5:1.5 C5:.5 D5:1 A5:1 G5:1.5 E5:.5 E5:1 G5:1 A5:3 A5:1 "
                  "G5:1.5 E5:.5 E5:1 C5:1 D5:1.5 C5:.5 D5:1 E5:1 C5:1.5 A4:.5 A4:1 G4:1 C5:3",
        "chords": "C:5 G7:4 C:4 F:4 C:4 G7:4 F:3 G7:1 C:3 F:1 C:4 G7:4 C:4 F:4 C:4 G7:4 F:3 G7:1 C:3"},
    # ------------------------------------------------------------ grands classiques
    "can_can": {
        "name": "Can-Can (Offenbach)",
        "melody": (_CAN + "C5:.5 C6:.5 B5:.5 A5:.5 G5:.5 F5:.5 E5:.5 D5:.5 " + _CAN + "C5:.5 G5:.5 D5:.5 E5:.5 C5:2 ") * 2,
        "chords": ("C G7 C C G7 G7 C G7 C G7 C C G7 G7 C C " * 2).strip(), "chord_beats": 2},
    "mountain_king": {
        "name": "In the Hall of the Mountain King (Grieg)",
        "melody": "A4:.5 B4:.5 C5:.5 D5:.5 E5:.5 C5:.5 E5:1 D#5:.5 B4:.5 D#5:1 D5:.5 A#4:.5 D5:1 "
                  "A4:.5 B4:.5 C5:.5 D5:.5 E5:.5 C5:.5 E5:.5 A5:.5 G5:.5 E5:.5 C5:.5 E5:.5 G5:2 ",
        "chords": "Am Am B7 A#m Am Am C C", "chord_beats": 2},
    "ode_to_joy": {
        "name": "Ode to Joy (Beethoven)",
        "melody": _ODE + "E5:1.5 D5:.5 D5:2 " + _ODE + "D5:1.5 C5:.5 C5:2 D5:1 D5:1 E5:1 C5:1 D5:1 E5:.5 F5:.5 E5:1 C5:1 "
                  "D5:1 E5:.5 F5:.5 E5:1 D5:1 C5:1 D5:1 G4:2 " + _ODE + "D5:1.5 C5:.5 C5:2",
        "chords": "C C G7 G7 C C C G C C G7 G7 C C G7 C G C G C G C D7 G C C G7 G7 C C G7 C", "chord_beats": 2},
    "twinkle": {
        "name": "Twinkle Twinkle Little Star",
        "melody": _TW_A + "G5:1 G5:1 F5:1 F5:1 E5:1 E5:1 D5:2 " * 2 + _TW_A,
        "chords": "C C F C F C G7 C C F C G7 C F C G7 C C F C F C G7 C", "chord_beats": 2},
    "eine_kleine": {
        "name": "Eine kleine Nachtmusik (Mozart)",
        "melody": "F5:1 R:.5 C5:.5 F5:1 R:.5 C5:.5 F5:.5 C5:.5 F5:.5 A5:.5 C6:1 R:1 "
                  "Bb5:1 R:.5 G5:.5 Bb5:1 R:.5 G5:.5 Bb5:.5 G5:.5 E5:.5 G5:.5 C5:1 R:1",
        "chords": "F F C7 C7", "chord_beats": 4},
    "william_tell": {
        "name": "William Tell Overture (Rossini)", "shift": 5,
        "melody": _TELL + "G4:.25 G4:.25 G4:.5 G4:.25 G4:.25 C5:.5 E5:.25 E5:.25 D5:.5 B4:.5 G4:.5 "
                  + _TELL + "C5:.25 E5:.25 G5:1.25 F5:.25 E5:.25 D5:.25 C5:.5 E5:.5 C5:.5",
        "chords": "C C C G7 C C C C", "chord_beats": 2},
    "turkish_march": {
        "name": "Turkish March (Mozart)",
        "melody": "B4:.25 A4:.25 G#4:.25 A4:.25 C5:1 D5:.25 C5:.25 B4:.25 C5:.25 E5:1 F5:.25 E5:.25 D#5:.25 E5:.25 "
                  "B5:.25 A5:.25 G#5:.25 A5:.25 B5:.25 A5:.25 G#5:.25 A5:.25 C6:1 A5:.5 C6:.5 B5:.5 A5:.5 G5:.5 A5:.5 "
                  "B5:.5 A5:.5 G5:.5 A5:.5 B5:.5 A5:.5 G5:.5 F#5:.5 E5:1",
        "chords": "Am Am Am Am Em Em Em Em", "chord_beats": 2},
    "fur_elise": {
        "name": "Für Elise (Beethoven)", "bar": 3,
        "melody": "E5:.5 D#5:.5 E5:.5 D#5:.5 E5:.5 B4:.5 D5:.5 C5:.5 A4:1 C4:.5 E4:.5 A4:.5 B4:1 E4:.5 G#4:.5 B4:.5 C5:1 "
                  "E4:.5 E5:.5 D#5:.5 E5:.5 D#5:.5 E5:.5 B4:.5 D5:.5 C5:.5 A4:1 C4:.5 E4:.5 A4:.5 B4:1 E4:.5 C5:.5 B4:.5 "
                  "A4:1.5 B4:.5 C5:.5 D5:.5 E5:1.5",
        "chords": "Am Am E7 Am Am Am E7 C", "chord_beats": 3},
    "minuet_in_g": {
        "name": "Minuet in G (Petzold)", "shift": 5, "bar": 3,
        "melody": _MIN + "F#4:1 G4:.5 A4:.5 B4:.5 G4:.5 A4:3 " + _MIN + "A4:1 B4:.5 A4:.5 G4:.5 F#4:.5 G4:3",
        "chords": "G G C G Am G D7 D7 G G C G Am G D7 G", "chord_beats": 3},
    "toreador": {
        "name": "Toreador Song (Bizet)", "shift": 12,
        "melody": "C5:1 D5:.75 C5:.25 A4:1 A4:1 A4:.75 G4:.25 A4:.75 Bb4:.25 A4:2 Bb4:1 G4:.75 C5:.25 A4:2 "
                  "F4:1 D4:.75 G4:.25 C4:2",
        "chords": "F F F F C7 F Bb C", "chord_beats": 2},
    "symphony_5": {
        "name": "Symphony No. 5 (Beethoven)",
        "melody": "R:.5 G5:.5 G5:.5 G5:.5 Eb5:2 R:.5 F5:.5 F5:.5 F5:.5 D5:2 "
                  "R:.5 G5:.5 G5:.5 G5:.5 Eb5:.5 Ab5:.5 Ab5:.5 Ab5:.5 G5:.5 Eb6:.5 Eb6:.5 Eb6:.5 C6:2",
        "chords": "Cm:4 G:4 Cm:8"},
    "swan_lake": {
        "name": "Swan Lake (Tchaikovsky)", "shift": 3,
        "melody": "E5:2 A4:.5 B4:.5 C5:.5 D5:.5 E5:1.5 C5:.5 E5:1.5 C5:.5 E5:1.5 A4:.5 C5:.5 A4:.5 F4:.5 C5:.5 A4:4",
        "chords": "Am Am F Am", "chord_beats": 4},
    "spring": {
        "name": "Spring (Vivaldi)",
        "melody": "C5:.5 " + _SPRING * 2 + "E5:.5 F5:.25 G5:.25 F5:.5 E5:.5 D5:1 G4:.5",
        "chords": "C:4 C:4 C:2 G7:2"},
    "entertainer": {
        "name": "The Entertainer (Joplin)", "shift": -5,
        "melody": "D5:.25 D#5:.25 E5:.25 C6:.5 E5:.25 C6:.5 E5:.25 C6:1.5 C6:.25 D6:.25 D#6:.25 E6:.25 C6:.25 D6:.25 E6:.5 "
                  "B5:.25 D6:.5 C6:1.5 D5:.25 D#5:.25 E5:.25 C6:.5 E5:.25 C6:.5 E5:.25 C6:1.75 A5:.25 G5:.25 "
                  "F#5:.25 A5:.25 C6:.25 E6:.5 D6:.25 C6:.25 A5:.25 D6:1.5",
        "chords": "C:4 C:1 G7:1 C:2 C:4 D7:2 G7:2"},
    # ------------------------------------------------------------ airs populaires
    "yankee_doodle": {
        "name": "Yankee Doodle", "shift": 5,
        "melody": "C5:1 C5:1 D5:1 E5:1 C5:1 E5:1 D5:1 G4:1 C5:1 C5:1 D5:1 E5:1 C5:2 B4:2 C5:1 C5:1 D5:1 E5:1 F5:1 E5:1 "
                  "D5:1 C5:1 B4:1 G4:1 A4:1 B4:1 C5:2 C5:2",
        "chords": "C G7 C G7 C F G7 C", "chord_beats": 4},
    "oh_susanna": {
        "name": "Oh! Susanna",
        "melody": "C5:.5 D5:.5 " + _SUS + "E5:1 E5:1 D5:1 C5:1 D5:3 C5:.5 D5:.5 " + _SUS + "E5:1 E5:1 D5:1 D5:1 C5:3 "
                  "F5:2 F5:2 A5:1 A5:2 A5:1 G5:1 G5:1 E5:1 C5:1 D5:3 C5:.5 D5:.5 " + _SUS + "E5:1 E5:1 D5:1 D5:1 C5:3 R:1",
        "chords": "C:13 G7:4 C:10 G7:2 C:3 F:8 C:4 G7:4 C:10 G7:2 C:4"},
    "when_the_saints": {
        "name": "When the Saints Go Marching In",
        "melody": "R:1 C5:1 E5:1 F5:1 G5:4 R:1 C5:1 E5:1 F5:1 G5:4 R:1 C5:1 E5:1 F5:1 G5:2 E5:2 C5:2 E5:2 D5:4 "
                  "R:1 E5:1 E5:1 D5:1 C5:3 C5:1 E5:2 G5:1 G5:1 F5:4 R:2 E5:1 F5:1 G5:2 E5:2 C5:2 D5:2 C5:4",
        "chords": "C C C C C C C G7 C C C7 F C C G7 C", "chord_beats": 4},
    "la_cucaracha": {
        "name": "La Cucaracha",
        "melody": "R:.5 C5:.5 C5:.5 C5:.5 F5:1 A5:1 R:.5 C5:.5 C5:.5 C5:.5 F5:1 A5:1 "
                  "F5:.5 F5:.5 E5:.5 E5:.5 D5:.5 D5:.5 C5:1 R:.5 C5:.5 C5:.5 C5:.5 E5:1 G5:1 R:.5 C5:.5 C5:.5 C5:.5 E5:1 G5:1 "
                  "C6:.5 D6:.5 C6:.5 Bb5:.5 A5:.5 G5:.5 F5:1",
        "chords": "F F C7 C7 C7 F", "chord_beats": 4},
    "drunken_sailor": {
        "name": "Drunken Sailor",
        "melody": "A5:1 A5:.5 A5:.5 A5:1 A5:.5 A5:.5 A5:1 D5:1 F5:1 A5:1 G5:1 G5:.5 G5:.5 G5:1 G5:.5 G5:.5 G5:1 C5:1 E5:1 G5:1 "
                  "A5:1 A5:.5 A5:.5 A5:1 A5:.5 A5:.5 A5:1 B5:1 C6:1 D6:1 C6:1 A5:1 G5:1 E5:1 D5:2 D5:2",
        "chords": "Dm Dm C C Dm Dm Am Dm", "chord_beats": 4},
    "bridal_chorus": {
        "name": "Bridal Chorus (Wagner)",
        "melody": "C5:1 F5:.75 F5:.25 F5:2 C5:1 G5:.75 E5:.25 F5:2",
        "chords": "F:4 C7:2 F:2"},
    "happy_birthday": {
        "name": "Happy Birthday to You", "bar": 3,
        "melody": "C5:.75 C5:.25 D5:1 C5:1 F5:1 E5:2 C5:.75 C5:.25 D5:1 C5:1 G5:1 F5:2 C5:.75 C5:.25 C6:1 A5:1 F5:1 E5:1 D5:1 "
                  "Bb5:.75 Bb5:.25 A5:1 F5:1 G5:1 F5:2",
        "chords": "F:4 C7:6 F:6 Bb:3 F:2 C7:1 F:2"},
}


def pitch(name):
    """'F#5' -> 78"""
    p, i = STEP[name[0]], 1
    while name[i] in "#b":
        p += 1 if name[i] == "#" else -1
        i += 1
    return p + 12 * (int(name[i:]) + 1)


def chord(symbol):
    """'Dm' -> (fondamentale, [notes de l'accord]) en classes 0..11"""
    p, rest = STEP[symbol[0]], symbol[1:]
    while rest and rest[0] in "#b":
        p += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    return p % 12, [(p + i) % 12 for i in CHORDS[rest]]


def parse(tune_id):
    """-> ([(temps, durée, hauteur)], [accord par temps], durée en temps)"""
    tune, mel, length = TUNES[tune_id], [], 0.0
    tr = tune.get("shift", 0)
    for tok in tune["melody"].split():
        name, dur = tok.split(":")
        if name != "R":
            mel.append((length, float(dur), pitch(name) + tr))
        length += float(dur)
    per_beat = []
    for tok in tune["chords"].split():
        sym, _, n = tok.partition(":")
        root, tones = chord(sym)
        per_beat += [((root + tr) % 12, [(x + tr) % 12 for x in tones])] * int(n or tune["chord_beats"])
    if abs(length - len(per_beat)) > 1e-6:
        raise ValueError(f"{tune_id} : {length} temps de mélodie, {len(per_beat)} temps d'accords")
    return mel, per_beat, len(per_beat)


class Medley:
    """Suite de sections {"tune", "beats", "bpm": [début, fin], "transpose"} -> mélodie, accords, tempo en temps absolus.
    melody_shift : transposition de la seule mélodie (déplace le couloir doré d'octaves entières)."""

    def __init__(self, sections, lead, melody_shift=0):
        self.melody, self.chords = [], []
        times, beat, t = [lead], 0, lead
        for s in sections:
            mel, per_beat, length = parse(s["tune"])
            tr = s.get("transpose", 0)
            for i in range(s["beats"]):
                root, tones = per_beat[i % length]
                self.chords.append(((root + tr) % 12, [(x + tr) % 12 for x in tones]))
                b0, b1 = s["bpm"]
                t += 60 / (b0 * (b1 / b0) ** (i / max(1, s["beats"] - 1)))
                times.append(t)
            for k in range(0, s["beats"], length):
                self.melody += [(beat + k + b, min(d, s["beats"] - k - b), p + tr + melody_shift)
                                for b, d, p in mel if k + b < s["beats"]]
            beat += s["beats"]
            home = [(x + tr) % 12 for x in per_beat[0][1][:3]]
            self.home = ((per_beat[0][0] + tr) % 12, home)           # accord de la tonalité, pour le final
        self.beats, self.times = beat, times

    def tones_at(self, beat):
        """Accord du temps donné ; après le dernier temps (final) : l'accord de la tonalité d'arrivée."""
        return self.home if beat >= self.beats else self.chords[max(0, int(beat))]
