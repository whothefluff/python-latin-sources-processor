"""Converts Greek that an edition types in beta code to Greek script. Beta code has a Latin letter for each Greek letter
and a sign for each mark"""
import itertools
import re
import unicodedata
from typing import List, NamedTuple, Sequence, cast

_GREEK_LETTERS_BY_BETA_CODE = dict(zip('abgdezhqiklmncoprstufxyw', 'αβγδεζηθικλμνξοπρστυφχψω'))
_COMBINING_MARKS_BY_BETA_CODE = {')': '̓', '(': '̔', '/': '́', '\\': '̀', '=': '͂',
                                 '|': 'ͅ', '+': '̈'}
# An s before an apostrophe isn't a final sigma, since the apostrophe belongs to its word
_A_LETTER = re.compile(r"(?P<asterisk>\*(?P<marks_before>[)(/\\=|+]*))?(?P<letter>(?i:[abgdezhqiklmncoprstufxyw]))"
                       r"(?P<marks_after>[)(/\\=|+]*)(?P<final_sigma>(?<=s)(?:2|(?![A-Za-z*'])))?")
_BETA_CODE_THAT_NO_RULE_READS = re.compile(r'[A-Za-z0-9*)(/\\=|+]')


class _Unit(NamedTuple):
    """The beta code of one character of Greek script: a letter with its marks, or any other character"""
    start: int
    end: int
    greek_script: str


def in_greek_script(pieces: Sequence[str], where: str) -> List[str]:
    """Returns the pieces of a Greek element's text in Greek script, converted together from beta code when the text has
    a Latin letter. Raises on Greek in both scripts, and on beta code with a character outside its rules"""
    text = ''.join(pieces)
    first_latin_letter = next((place for place, character in enumerate(text) if _is_a_latin_letter(character)), None)
    return list(pieces) if first_latin_letter is None else _from_beta_code(pieces, text, first_latin_letter, where)


def _from_beta_code(pieces: Sequence[str], text: str, first_latin_letter: int, where: str) -> List[str]:
    """Returns each piece in Greek script, with each letter in the piece that holds the start of its beta code"""
    if any(_is_a_greek_letter(character) for character in text):
        raise ValueError(f"{where} has Greek both in Greek script and in beta code, in "
                         f"{_words_around(text, first_latin_letter)!r}, which can only be the edition's mistake.")
    units = _units(text)
    unread = next((unit for unit in units if _BETA_CODE_THAT_NO_RULE_READS.search(unit.greek_script)), None)
    if unread is not None:
        raise ValueError(f"{where} has {text[unread.start]!r} in beta code, in {_words_around(text, unread.start)!r}, "
                         f"which no rule of beta code reads, so it can only be the edition's mistake.")
    edges = [0, *itertools.accumulate(len(piece) for piece in pieces)]
    places_in_greek_script = [sum(len(unit.greek_script) for unit in units if unit.start < edge) for edge in edges]
    greek_script = ''.join(unit.greek_script for unit in units)
    return [greek_script[start:end] for start, end in itertools.pairwise(places_in_greek_script)]


def _is_a_greek_letter(character: str) -> bool:
    return character.isalpha() and unicodedata.name(character, '').startswith('GREEK')


def _is_a_latin_letter(character: str) -> bool:
    return character.isalpha() and unicodedata.name(character, '').startswith('LATIN')


def _units(text: str) -> List[_Unit]:
    """Splits beta code into its letters, each with its marks, and the characters between them"""
    letters = {letter.start(): letter for letter in _A_LETTER.finditer(text)}
    units: List[_Unit] = []
    place = 0
    while place < len(text):
        letter = letters.get(place)
        units.append(_Unit(place, letter.end(), _greek_letter(letter)) if letter is not None
                     else _Unit(place, place + 1, '·' if text[place] == ':' else text[place]))
        place = units[-1].end
    return units


def _greek_letter(letter: re.Match[str]) -> str:
    small = 'ς' if letter['final_sigma'] is not None else _GREEK_LETTERS_BY_BETA_CODE[letter['letter'].lower()]
    marks = ''.join(_COMBINING_MARKS_BY_BETA_CODE[mark]
                    for mark in (letter['marks_before'] or '') + letter['marks_after'])
    is_capital = letter['asterisk'] is not None or letter['letter'].isupper()
    return unicodedata.normalize('NFC', (small.upper() if is_capital else small) + marks)


def _words_around(text: str, place: int) -> str:
    """Returns the word that holds the character at the place, with the word before it and the word after it"""
    before = cast(re.Match[str], re.search(r'(?:\S+\s+)?\S*\Z', text[:place])).group()
    after = cast(re.Match[str], re.match(r'\S*(?:\s+\S+)?', text[place + 1:])).group()
    return ' '.join((before + text[place] + after).split())
