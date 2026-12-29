"""Reads the text of a TEI edition, as Perseus encodes its poetry, prose and plays, into divisions and blocks of text.
Raises on any structure that it doesn't read, rather than guessing what the structure means."""
import itertools
import re
import unicodedata
import xml.etree.ElementTree as ET
from typing import Callable, Dict, Iterable, Iterator, List, NamedTuple, Sequence, Set, Tuple, Union, cast

from scripts.library.util.beta_code import in_greek_script

# noinspection HttpUrlsUsage
TEI_NAMESPACE = 'http://www.tei-c.org/ns/1.0'
_TEI = f'{{{TEI_NAMESPACE}}}'
_XML_LANG = '{http://www.w3.org/XML/1998/namespace}lang'
_LANGUAGE_CODES_BY_XML_LANG = {'grc': 'grc', 'greek': 'grc', 'latpunic': 'xpu-Latn'}

_DIVISION_KINDS_BY_HOLDER: Dict[str, Tuple[str, ...]] = {
    'edition': ('book', 'poem', 'chapter', 'section', 'act', 'letter', 'speech'),
    'book': ('poem', 'chapter', 'section', 'letter'),
    'poem': ('poem',),
    'chapter': ('section',),
    'act': ('scene',),
    'letter': ('section',),
    'speech': ('section',),
}
_PARTS_BY_DIVISION_KIND: Dict[str, Tuple[str, ...]] = {
    'edition': ('div', 'l', 'sp', 'stage', 'gap', 'milestone', 'lb', 'pb'),
    'book': ('head', 'div', 'l', 'lg', 'p', 'gap', 'note', 'milestone', 'lb', 'pb'),
    'poem': ('head', 'div', 'l', 'lg', 'sp', 'p', 'gap', 'note', 'milestone', 'lb', 'pb'),
    'chapter': ('head', 'div', 'l', 'lg', 'p', 'quote', 'gap', 'note', 'milestone', 'lb', 'pb', 'bibl'),
    'section': ('head', 'l', 'lg', 'p', 'quote', 'cit', 'gap', 'note', 'milestone', 'lb', 'pb'),
    'act': ('head', 'div'),
    'scene': ('head', 'stage', 'sp', 'l', 'gap', 'note', 'milestone', 'lb', 'pb'),
    'letter': ('head', 'label', 'div', 'l', 'lg', 'p', 'gap', 'note', 'milestone', 'lb', 'pb'),
    'speech': ('head', 'div'),
    'lg': ('head', 'l', 'lg', 'gap', 'note', 'milestone', 'lb', 'pb'),
    'sp': ('speaker', 'l', 'lg', 'p', 'gap', 'note', 'milestone', 'lb', 'pb'),
}
_DIVISION_TYPES_BY_KIND = {'book': 'BOOK', 'poem': 'POEM', 'chapter': 'CHAP', 'section': 'SECT', 'act': 'ACT',
                           'scene': 'SCEN', 'letter': 'LETT', 'speech': 'ORAT', 'lg': 'LGRP', 'sp': 'SPCH'}
_DIVISION_KIND_NAMES = {'edition': 'edition', 'book': 'book', 'poem': 'poem', 'chapter': 'chapter',
                        'section': 'section', 'act': 'act', 'scene': 'scene', 'letter': 'letter', 'speech': 'oration',
                        'lg': 'line group', 'sp': 'speech'}
#: Every edition means these subtypes the same way
_POEM_TYPES_BY_FOLDED_SUBTYPE = {'satire': 'POEM', 'prologue': 'PROL', 'preface': 'PROL'}
#: Nothing of the work's: the edition cites the books inside a printed volume straight through it
_PRINTED_VOLUME_SUBTYPE = 'part'
_NUMBERED_DIVISION_KINDS = ('book', 'poem', 'chapter', 'section', 'act', 'scene', 'letter', 'speech')
_DIVISION_KINDS_TYPED_BY_N = ('poem', 'act')
_DIVISION_KINDS_BY_TYPE = {_DIVISION_TYPES_BY_KIND[kind]: kind for kind in _NUMBERED_DIVISION_KINDS}
_BLOCK_TYPES_BY_TAG = {'head': 'TITL', 'speaker': 'TITL', 'l': 'VERS', 'p': 'PARA'}
_BLOCK_INSIDE_A_PARAGRAPH_TYPES_BY_TAG = {'l': 'VERS', 'lg': 'LGRP', 'p': 'PARA'}
_TAGS_WITHOUT_TEXT_BETWEEN_PARTS = ('milestone', 'lb', 'pb')
#: Citations count by these where no division of the edition holds the unit, Lewis & Short's links among them
_MILESTONE_UNITS_KEPT = ('section', 'chapter')
#: Left out like a page break
_MILESTONE_UNITS_OF_A_PRINT_A_MANUSCRIPT_OR_PERSEUS = ('card', 'line', 'loebline', 'carte', 'mspage', 'volume', 'para')
_MILESTONE_UNITS_WHOSE_N_IS_A_NAME = ('tale', 'meter')
#: Each numbers a work or a few, so it waits for their own steps
_MILESTONE_UNITS_OF_A_SECOND_NUMBERING = ('paragraph', 'vulgate-letter', 'fragment', 'alt', 'alt_poem_line',
                                          'chapter_alt', 'alt_chapter', 'alt_line', 'alt_section', 'chapter2',
                                          'alt_letter', 'oldbooknum', 'oldbook')
#: Suetonius's next life's book at the end of a life, an act B and a book of fragments
_MILESTONE_UNITS_THAT_NUMBER_NO_UNIT_OF_THE_EDITION = ('Book', 'act', 'book')
_MILESTONE_UNITS_LEFT_OUT = (*_MILESTONE_UNITS_OF_A_PRINT_A_MANUSCRIPT_OR_PERSEUS, *_MILESTONE_UNITS_WHOSE_N_IS_A_NAME,
                             *_MILESTONE_UNITS_OF_A_SECOND_NUMBERING,
                             *_MILESTONE_UNITS_THAT_NUMBER_NO_UNIT_OF_THE_EDITION)
#: Plautus's and Terence's old count of lines by act and scene, which citations use
_LINE_BREAK_EDS_KEPT_AS_LINES = ('actscene',)
#: The Cistellaria's four repeat the n of the verse after each
_LINE_BREAK_EDS_LEFT_OUT = ('TLN',)
_TITLE_PAGE_TAGS = ('head', 'docAuthor')
_QUOTATIONS_READ_THROUGH_TAGS = ('quote', 'cit')
_TAGS_OF_A_DIVISION_S_OWN_TEXT = ('l', 'lg', 'sp', 'p', *_QUOTATIONS_READ_THROUGH_TAGS)
_PROSE_DIVISION_KINDS = ('chapter', 'section')
#: No edition has any other element straight in a quotation that a division reads through, so none has a reading there
_PARTS_READ_THROUGH_BY_TAG = {'quote': ('l', 'lg', 'pb'), 'cit': ('quote', 'bibl')}
_NAME_TAGS = ('persName', 'placeName', 'name', 'forename', 'surname', 'addName', 'genName')
#: A <quote> isn't always a quotation, so it gets no marks yet. A <reg> outside a <choice> has no other spelling
#: beside it to keep
_READ_AS_PLAIN_TEXT_TAGS = ('quote', 'reg', *_NAME_TAGS, 'unclear', 'w')
_CODE_SWITCH_FOREIGN_TAGS = ('foreign',)
_TYPOGRAPHY_TAGS = ('hi', 'emph')
_TYPOGRAPHY_RENDS_READ_AS_TEXT = ('uppercase', 'smallcaps')
_RENDITIONS_BY_REND = {'italic': 'italic', 'italics': 'italic', 'ital': 'italic', 'bold': 'bold',
                       'overline': 'overline', 'box': 'box'}
_TYPOGRAPHY_RENDS_READ = (*_TYPOGRAPHY_RENDS_READ_AS_TEXT, *_RENDITIONS_BY_REND)
_RENDITIONS_OF_A_NUMERAL = ('overline', 'box')
_NUMERAL_S_LETTERS = re.compile('[IVXLCDMivxlcdm]+')
_NUMERAL_REND_WORDS_READ = ('overline', 'smallcaps')
_ATTRIBUTES_OF_A_NUMERAL_THAT_STATE_ITS_VALUE = ('n', 'value')
_COMBINING_OVERLINE = '\u0305'
_FRAMED_NUMERAL = re.compile(r'\|([^|]+)\|')
_FRAME_BAR = '|'
_EDITORIAL_MARKS_BY_TAG = {'add': 'addition', 'del': 'deletion', 'corr': 'correction', 'sic': 'sic'}
_WORK_TITLE_TAGS = ('title',)
_DATE_TAGS = ('date',)
_READ_AS_MARKED_TEXT_TAGS = (*_EDITORIAL_MARKS_BY_TAG, 'num', *_WORK_TITLE_TAGS, *_DATE_TAGS)
#: Without <num>, since a numeral follows Latin's rules, and without <date>, since no edition has one there
_READ_AS_MARKED_TEXT_IN_A_CODE_SWITCH_TAGS = (*_EDITORIAL_MARKS_BY_TAG, *_WORK_TITLE_TAGS)
_READ_AS_TEXT_TAGS = (*_READ_AS_PLAIN_TEXT_TAGS, *_CODE_SWITCH_FOREIGN_TAGS, *_TYPOGRAPHY_TAGS,
                      *_READ_AS_MARKED_TEXT_TAGS)
_QUOTATION_TAGS = ('q', 'said')
_TAGS_RENDERED_BY_THEIR_REND = (*_TYPOGRAPHY_TAGS, *_QUOTATION_TAGS, 'quote', 'num', *_CODE_SWITCH_FOREIGN_TAGS)
_CITATION_TAGS = ('cit',)
_SOURCE_TAGS = ('bibl',)
_READ_EACH_IN_ITS_OWN_WAY_TAGS = ('choice', 'abbr', 'lb', 'milestone', 'gap', 'note', *_CITATION_TAGS, *_SOURCE_TAGS)
_LEFT_OUT_TAGS = ('pb', 'space')
#: A note may be in any language, and a heading in a language that isn't read becomes a note
_READ_IN_ANY_LANGUAGE_TAGS = ('head', 'note')
_LABEL_TAGS = ('label',)
_SEGMENT_TAGS = ('seg',)
_INLINE_TAGS = (*_READ_AS_TEXT_TAGS, *_QUOTATION_TAGS, *_READ_EACH_IN_ITS_OWN_WAY_TAGS, *_LEFT_OUT_TAGS, *_LABEL_TAGS)
_INLINE_TAGS_OF_A_PARAGRAPH = (*_INLINE_TAGS, *_BLOCK_INSIDE_A_PARAGRAPH_TYPES_BY_TAG)
_INLINE_TAGS_BY_TYPE_OF_A_BLOCK_INSIDE_A_PARAGRAPH = {'VERS': _INLINE_TAGS,
                                                      'LGRP': ('l', 'lg', 'note'),
                                                      'PARA': _INLINE_TAGS_OF_A_PARAGRAPH}
_HOLDERS_OF_A_VERSE_INSIDE_A_PARAGRAPH_TAGS = ('p', *_QUOTATION_TAGS, 'quote', 'lg')
_HOLDERS_OF_A_PARAGRAPH_INSIDE_A_PARAGRAPH_TAGS = (*_QUOTATION_TAGS, 'quote')
_INDENT_REND_WORDS = ('blockquote', 'align(blockquote)')
_ITALIC_REND_WORDS = tuple(word for word, rendition in _RENDITIONS_BY_REND.items() if rendition == 'italic')
_QUOTE_REND_WORDS_READ = (*_INDENT_REND_WORDS, *_ITALIC_REND_WORDS, 'smallcaps', 'spacing', 'single', 'double', 'merge')
#: A word that the walker doesn't know could be a lost indent
_REND_WORDS_READ_BY_TAG: Dict[str, Tuple[str, ...]] = {
    'quote': _QUOTE_REND_WORDS_READ,
    **dict.fromkeys(_QUOTATION_TAGS, ('single', 'double', 'merge', *_ITALIC_REND_WORDS, 'smallcaps', 'spacing')),
    # A <foreign> that the edition indents is a quote in another language
    'foreign': _QUOTE_REND_WORDS_READ,
}
_INDENTED_TAGS = ('quote', *_CODE_SWITCH_FOREIGN_TAGS)
_LEFT_OUT_OF_AN_ABBREVIATION_TAGS = ('expan',)
#: A misprint's correction can hold a word that the print brackets for deletion
_READ_IN_A_CORRECTION_BESIDE_ITS_MISPRINT_TAGS = ('del',)
_READING_IN_THE_TEXT_BY_CHOICE: Dict[Tuple[str, ...], str] = {('abbr', 'expan'): 'abbr', ('corr', 'sic'): 'corr',
                                                                ('orig', 'reg'): 'orig'}
_OPENING_MARK_PLACEHOLDER, _CLOSING_MARK_PLACEHOLDER = '“', '”'
_LOST_PASSAGE_REASONS_BY_GAP_REASON = {'lost': 'lost', 'omitted': 'omitted', 'ellipsis': 'omitted'}
_BLOCK_TYPES_OF_LOST_PASSAGES_BESIDE_THEM = ('VERS', 'PARA')
_BLOCK_TYPES_NO_EDITION_PRINTS_A_DIGIT_IN = ('VERS', 'PARA')
_DIGIT_WITH_THE_WORDS_AROUND_IT = re.compile(r'(?:\S+\s+)?\S*\d\S*(?:\s+\S+)?')
#: A poet can divide a word between two verses, so a verse's hyphen is a printed line's only with a letter after it
_PRINTED_LINE_S_HYPHEN_BY_BLOCK_TYPE = {'PARA': re.compile(r'(?<=[^\W\d_])-'),
                                        'VERS': re.compile(r'(?<=[^\W\d_])-(?=\s*[^\W\d_])')}
_WORD = re.compile(r'\w+')
#: The printed Loeb of Ovid's Tristia and Ex Ponto leaves a lemma's words out with two dots as well as three
_LEMMA_ELLIPSIS = re.compile(r'\.\s*\.')
_SQUARE_BRACKETS_TAKEN_OUT = str.maketrans('', '', '[]')
#: It stands for an elided vowel, so it's part of its word
_ELISION_SIGN = '᾽'
_CLOSING_SIGNS_SPACED_AFTER_AND_NOT_BEFORE = '.!?:,;)]'
_CLOSING_SIGN_BEFORE_A_LETTER = re.compile(
    rf'[{re.escape(_CLOSING_SIGNS_SPACED_AFTER_AND_NOT_BEFORE)}](?=[^\W\d_])')


class LostPassage(NamedTuple):
    """A place where the edition marks the text as lost, or as left out"""
    reason: str


class EditorialMark(NamedTuple):
    """Part of a block's text that the editor added, corrected or marked for deletion, or that the edition prints as
    its source has it (sic): a range of characters in one of its pieces"""
    kind: str
    piece: int
    start: int
    end: int


class Numeral(NamedTuple):
    """Part of a block's text that the edition tags as a numeral: a range of characters in one of its pieces"""
    piece: int
    start: int
    end: int
    values_stated_by_the_edition: Tuple[str, ...]


class Expansion(NamedTuple):
    """An <expan>'s text, and where its abbreviation is printed: a range of characters in one of its block's pieces"""
    text: str
    piece: int
    start: int
    end: int


class SpeakersName(NamedTuple):
    """The name in a speaker's label's n, and where the label is printed: a range of characters in one of its block's
    pieces"""
    text: str
    piece: int
    start: int
    end: int


class RegularizedSpelling(NamedTuple):
    """A <reg>'s text, and where the spelling that it regularizes is printed: a range of characters in one of its
    block's pieces"""
    text: str
    piece: int
    start: int
    end: int


class Misprint(NamedTuple):
    """A <sic>'s text, and where the correction beside it stands: a range of characters in one of its block's pieces"""
    text: str
    piece: int
    start: int
    end: int


class Rendition(NamedTuple):
    """Part of a block's text that the edition prints in a rendition of its own, italics or bold, an overline or a box,
    capitals or small capitals: a range of characters in one of its pieces"""
    kind: str
    piece: int
    start: int
    end: int


class WorkTitle(NamedTuple):
    """Part of a block's text that the edition tags as the title of a work: a range of characters in one of its
    pieces"""
    piece: int
    start: int
    end: int


class Date(NamedTuple):
    """A range of characters in one piece of a block, with the standard form from the date's optional when attribute"""
    when: str | None
    piece: int
    start: int
    end: int


class Citation(NamedTuple):
    """A quotation that the edition gives with its source, the text of the <bibl> beside it in its <cit>: from a place
    in one of its block's pieces to a place in the same piece or a later one"""
    source: str
    first_piece: int
    start: int
    last_piece: int
    end: int


class SourceOfTheWordsAfter(NamedTuple):
    """A source that the edition gives in the n of an empty <bibl>, for the words after it: its place in one of its
    block's pieces"""
    source: str
    piece: int
    place: int


class Milestone(NamedTuple):
    """The start of a section, a chapter or a line, in a numbering that the dataset keeps beside the divisions"""
    unit: str
    n: str


class MilestoneInABlock(NamedTuple):
    """A milestone in a block's text, or right before or after it: a place in one of its pieces, or after its last"""
    unit: str
    n: str
    piece: int
    place: int


class EndOfAnOpener(NamedTuple):
    """Where an opener ends in a paragraph's text: a place in one of the paragraph's pieces"""
    piece: int
    place: int


class CodeSwitch(NamedTuple):
    """A passage of a block's text in another language than Latin"""
    language: str
    first_piece: int
    start: int
    last_piece: int
    end: int


class AddedQuotationMark(NamedTuple):
    """Where the producer adds a mark to a tagged quotation, before its chain's first element or after its last: a
    character in one of its block's pieces"""
    opens: bool
    pair_by_rend: str | None
    piece: int
    start: int
    end: int


class LemmaMatch(NamedTuple):
    """Where a note's lemma matches the words before it: a range of characters in one of its block's pieces"""
    piece: int
    start: int
    end: int


class Note(NamedTuple):
    """A note of a block's: its text, and the lemma that says which of the block's words it's about, when it has one"""
    text: str
    lemma: str | None = None
    lemma_match: LemmaMatch | None = None


class NoteToCheckAgainstThePage(NamedTuple):
    reference: str
    text: str
    shapes: Tuple[str, ...]


class NestedBlock(NamedTuple):
    """A verse, a line group or a paragraph inside a paragraph, with the blocks inside it: from a place in one of the
    paragraph's pieces to a place in the same piece or a later one, where a lost passage's place is its piece's start"""
    typ: str
    first_piece: int
    start: int
    last_piece: int
    end: int
    nested_blocks: Tuple['NestedBlock', ...] = ()
    indexes_of_the_notes_inside: Tuple[int, ...] = ()

    def holds(self, piece: int, place: int) -> bool:
        return (self.first_piece, self.start) <= (piece, place) < (self.last_piece, self.end)

    def name_in(self, pieces: Tuple[Union[str, LostPassage], ...]) -> str:
        return _name_of(_pieces_from_to(pieces, (self.first_piece, self.start), (self.last_piece, self.end)))

    def place_in_name_of_the_mark_at(self, pieces: Tuple[Union[str, LostPassage], ...], piece: int,
                                     place_in_piece: int) -> int:
        name_that_ends_with_the_mark = _name_of(
            _pieces_from_to(pieces, (self.first_piece, self.start), (piece, place_in_piece + 1)))
        return len(name_that_ends_with_the_mark) - 1


class Indent(NamedTuple):
    """A quote that the edition indents, a blockquote, from a place in one of the paragraph's pieces to a place in the
    same piece or a later one, where a lost passage's place is its piece's start"""
    first_piece: int
    start: int
    last_piece: int
    end: int

    def holds(self, piece: int, place: int) -> bool:
        return (self.first_piece, self.start) <= (piece, place) < (self.last_piece, self.end)


class TextBlock(NamedTuple):
    """A verse, title or paragraph: text that the reader starts on a line of its own"""
    typ: str
    edition_label: str | None
    reference: str
    pieces: Tuple[Union[str, LostPassage], ...]
    marked_for_deletion: bool
    notes: Tuple[Note, ...]
    marks: Tuple[EditorialMark, ...] = ()
    numerals: Tuple[Numeral, ...] = ()
    expansions: Tuple[Expansion, ...] = ()
    added_quotation_marks: Tuple[AddedQuotationMark, ...] = ()
    regularized_spellings: Tuple[RegularizedSpelling, ...] = ()
    notes_to_check_against_the_page: Tuple[NoteToCheckAgainstThePage, ...] = ()
    misprints: Tuple[Misprint, ...] = ()
    code_switches: Tuple[CodeSwitch, ...] = ()
    renditions: Tuple[Rendition, ...] = ()
    work_titles: Tuple[WorkTitle, ...] = ()
    dates: Tuple[Date, ...] = ()
    citations: Tuple[Citation, ...] = ()
    sources_of_the_words_after: Tuple[SourceOfTheWordsAfter, ...] = ()
    nested_blocks: Tuple[NestedBlock, ...] = ()
    indents: Tuple[Indent, ...] = ()
    ends_of_openers: Tuple[EndOfAnOpener, ...] = ()
    speakers_names: Tuple[SpeakersName, ...] = ()
    milestones: Tuple[MilestoneInABlock, ...] = ()

    @property
    def name(self) -> str:
        return _name_of(self.pieces)

    def place_in_name_of_the_mark_at(self, piece: int, place_in_piece: int) -> int:
        # noinspection PyUnnecessaryCast
        name_that_ends_with_the_mark = _name_of(
            (*self.pieces[:piece], cast(str, self.pieces[piece])[:place_in_piece + 1]))
        return len(name_that_ends_with_the_mark) - 1


# Editions type dots as text, and none has them between square brackets
_LOST_PASSAGE_IN_A_NAME = '[...]'


def _name_of(pieces: Sequence[Union[str, LostPassage]]) -> str:
    """Whitespace in the XML is layout"""
    text_with_its_lost_passages = ''.join(
        _LOST_PASSAGE_IN_A_NAME if isinstance(piece, LostPassage) else piece for piece in pieces)
    return _with_single_spaces_inside_and_none_around(text_with_its_lost_passages)


def _with_single_spaces_inside_and_none_around(text: str) -> str:
    return ' '.join(text.split())


def _pieces_from_to(pieces: Sequence[Union[str, LostPassage]], start: Tuple[int, int],
                    end: Tuple[int, int]) -> Tuple[Union[str, LostPassage], ...]:
    """Returns the pieces between two places, cut to them, with each lost passage whose place is between them"""
    (first_piece, first_place), (last_piece, last_place) = start, end
    return tuple(piece if isinstance(piece, LostPassage) else
                 piece[first_place if index == first_piece else 0:last_place if index == last_piece else len(piece)]
                 for index, piece in enumerate(pieces) if first_piece <= index <= last_piece
                 and (isinstance(piece, str) or start <= (index, 0) < end))


class QuotedParts(NamedTuple):
    """The parts of a division that a quote or a citation straight in it holds, from its first to its last, and what
    they get together: the quote's indent and its language, or the citation's source"""
    first_part: int
    last_part: int
    is_indented: bool = False
    language: str | None = None
    source: str | None = None

    @property
    def gets_supplementary_rows(self) -> bool:
        return self.is_indented or self.language is not None or self.source is not None


class Division(NamedTuple):
    """A book, poem, prologue, epilogue, chapter, section, act, scene, letter, oration, line group or speech"""
    typ: str
    edition_label: str | None
    parts: Tuple[Union['Division', TextBlock], ...]
    notes: Tuple[str, ...]
    notes_to_check_against_the_page: Tuple[NoteToCheckAgainstThePage, ...] = ()
    code_switch_language: str | None = None
    quoted_parts: Tuple[QuotedParts, ...] = ()
    whens_of_the_letter_s_dateline: Tuple[str, ...] = ()

    @property
    def title(self) -> TextBlock | None:
        first = self.parts[0]
        return first if isinstance(first, TextBlock) and first.typ == 'TITL' else None


class _QuotationMarkToAdd(NamedTuple):
    opens: bool
    pair_by_rend: str | None


class _MarkedText(NamedTuple):
    """Some of a block's text and the elements that mark it, innermost first, until it's joined with the text around
    it"""
    text: str
    marking: Tuple[ET.Element, ...] = ()
    holds_the_place_of: _QuotationMarkToAdd | None = None
    code_switch_element: ET.Element | None = None
    rendition_typed_with_characters: str | None = None
    source_of_the_words_after: str | None = None
    ends_an_opener: bool = False
    milestone_after: Milestone | None = None


class _QuotationChains(NamedTuple):
    """By id: the quotation elements that open a chain, with the pair that its rend gives, those that close one, those
    whose rend has merge with no chain before them to continue, and the last speaker before each said with a who"""
    opening: Dict[int, str | None]
    closing: Set[int]
    continuing_nothing: Set[int]
    last_speaker_before: Dict[int, str | None]


class _InlineNote(NamedTuple):
    """A <note> where it is in a block's text, until it's found where its lemma matches"""
    text: str
    lemma: str | None
    shapes_to_check_against_the_page: Tuple[str, ...]


class _EdgeOfANestedBlock(NamedTuple):
    """Where a block inside a paragraph starts or ends in the paragraph's text"""
    typ: str
    starts: bool


class _PlacedEdgeOfANestedBlock(NamedTuple):
    typ: str
    starts: bool
    piece: int
    place: int
    notes_before: int


class _EdgeOfAnIndent(NamedTuple):
    """Where an indented quote starts or ends in the paragraph's text"""
    starts: bool


class _PlacedEdgeOfAnIndent(NamedTuple):
    starts: bool
    piece: int
    place: int


class _SpeakersLabel(NamedTuple):
    """A speaker's label in a paragraph's text, with the pieces of its own text and the element that holds it, until the
    paragraph is split into its speeches"""
    pieces: '_InlinePieces'
    holder: ET.Element


_InlinePiece = Union[_MarkedText, LostPassage, _InlineNote, _EdgeOfANestedBlock, _EdgeOfAnIndent, _SpeakersLabel]
_InlinePieces = List[_InlinePiece]


class _Speech(NamedTuple):
    """The pieces of a speaker's label in a paragraph, and of the words after it, up to the next label or the
    paragraph's end"""
    label: _InlinePieces
    words: _InlinePieces


class _PiecesOfABlock(NamedTuple):
    """A block's pieces before they're joined, with the place that its errors name, its n and its reference"""
    where: str
    n: str | None
    reference: str
    is_deleted: bool
    pieces: _InlinePieces


class _MarkedRange(NamedTuple):
    marking: ET.Element
    piece: int
    start: int
    end: int


class _JoinedText(NamedTuple):
    pieces: Tuple[Union[str, LostPassage], ...]
    marked_ranges: Tuple[_MarkedRange, ...]
    notes: Tuple[Note, ...]
    added_quotation_marks: Tuple[AddedQuotationMark, ...]
    texts_and_shapes_of_notes_to_check_against_the_page: Tuple[Tuple[str, Tuple[str, ...]], ...]
    ranges_of_the_code_switches: Tuple[_MarkedRange, ...]
    renditions_typed_with_characters: Tuple[Rendition, ...]
    sources_of_the_words_after: Tuple[SourceOfTheWordsAfter, ...]
    edges_of_nested_blocks: Tuple[_PlacedEdgeOfANestedBlock, ...]
    edges_of_indents: Tuple[_PlacedEdgeOfAnIndent, ...]
    ends_of_openers: Tuple[EndOfAnOpener, ...]
    milestones: Tuple[MilestoneInABlock, ...]


def read_edition(root: ET.Element, cited_division_subtypes: Tuple[str, ...], types_by_n: Dict[str, str],
                 division_types_by_subtype_used_for_another_kind: Dict[str, str]
                 ) -> Tuple[Union[Division, TextBlock], ...]:
    """Returns the divisions of the edition, or its verses and speeches when it holds them straight, with their types
    and references set by the work's configuration"""
    body = root.find(f'{_TEI}text/{_TEI}body')
    if body is None:
        raise ValueError("The TEI file has no <text><body>.")
    editions = [child for child in _children(body, 'the body') if _tag(child) != 'pb' and not _is_a_commentary(child)]
    if len(editions) != 1 or _tag(editions[0]) != 'div' or editions[0].get('type') != 'edition':
        raise ValueError('The body must hold one <div type="edition"> and nothing else.')
    children = _without_the_title_page(_without_printed_volumes(_children(editions[0], 'the edition')))
    return _parts_and_notes(children, 'edition', 'the edition', (), cited_division_subtypes, types_by_n,
                            division_types_by_subtype_used_for_another_kind, _quotation_chains(body), False).parts


def _is_a_commentary(element: ET.Element) -> bool:
    """EpiDoc's division for a commentary beside the edition, which is nothing of the work's"""
    return _tag(element) == 'div' and element.get('type') == 'commentary'


def _without_the_title_page(children: List[ET.Element]) -> List[ET.Element]:
    """Returns the edition's children without its headings and its author's name before its first part, both in its
    header too"""
    first_part = next((position for position, child in enumerate(children)
                       if _tag(child) not in (*_TITLE_PAGE_TAGS, *_TAGS_WITHOUT_TEXT_BETWEEN_PARTS)), len(children))
    return [child for child in children[:first_part] if _tag(child) not in _TITLE_PAGE_TAGS] + children[first_part:]


def _without_printed_volumes(children: List[ET.Element]) -> List[ET.Element]:
    """Returns the edition's children with the children of each printed volume in its place"""
    return [part for child in children
            for part in (_children(child, f"the edition > {_PRINTED_VOLUME_SUBTYPE} {child.get('n')}")
                         if _is_a_printed_volume(child) else (child,))]


def _is_a_printed_volume(element: ET.Element) -> bool:
    return (_tag(element) == 'div' and element.get('type') == 'textpart'
            and element.get('subtype') == _PRINTED_VOLUME_SUBTYPE)


def _quotation_chains(body: ET.Element) -> _QuotationChains:
    """Returns the body's chains of quotations in marks: one whose rend has merge continues the last chain in the chain
    that holds it, in Perseus's sense of merge, and the last speaker before each said with a who"""
    last_chain_in: Dict[int | None, int] = {}
    last_element_of: Dict[int, int] = {}
    opening: Dict[int, str | None] = {}
    continuing_nothing: Set[int] = set()
    speakers_in_order: List[str] = []
    last_speaker_before: Dict[int, str | None] = {}

    def visit(element: ET.Element, holder: int | None):
        for child in element:
            tag = _tag(child)
            rend = child.get('rend') or ''
            merges = re.search(r'\bmerge\b', rend) is not None
            is_a_quotation_in_marks = _is_a_quotation_in_marks(child)
            if is_a_quotation_in_marks and merges and holder not in last_chain_in:
                continuing_nothing.add(id(child))
            if _is_a_said_that_names_the_speaker(child):
                last_speaker_before[id(child)] = speakers_in_order[-1] if speakers_in_order else None
                speakers_in_order.append(cast(str, child.get('who')))
            if is_a_quotation_in_marks:
                chain = last_chain_in.get(holder, id(child)) if merges else id(child)
                if not merges:
                    opening[chain] = next((pair for pair in ('single', 'double')
                                           if re.search(rf'\b{pair}\b', rend)), None)
                last_chain_in[holder] = chain
                last_element_of[chain] = id(child)
                visit(child, chain)
            elif tag not in ('note', 'expan') and not (tag == 'head' and _is_in_a_language_not_read(child)):
                visit(child, holder)

    visit(body, None)
    return _QuotationChains(opening, set(last_element_of.values()), continuing_nothing, last_speaker_before)


def _tag(element: ET.Element) -> str:
    return element.tag.removeprefix(_TEI) if isinstance(element.tag, str) else ''


def _children(element: ET.Element, where: str) -> List[ET.Element]:
    """Returns the element's children, and raises when it has text outside them"""
    _raise_on_text_outside_the_parts_of(element, where)
    return list(element)


def _raise_on_text_outside_the_parts_of(element: ET.Element, where: str):
    if (element.text or '').strip() or any((child.tail or '').strip() for child in element):
        raise ValueError(f"{where} has text outside its parts, which isn't read there.")


def _raise_on_parts_not_read(children: List[ET.Element], holder: str, where: str):
    """Raises on a child that the holder doesn't hold, in a language not read, or a <bibl> with text outside a <cit>"""
    for child in children:
        if _tag(child) not in _PARTS_BY_DIVISION_KIND[holder]:
            raise _not_read(child, where, f"in {_name_with_its_article(_DIVISION_KIND_NAMES[holder])}")
        if _is_in_a_language_not_read(child) and _tag(child) not in _READ_IN_ANY_LANGUAGE_TAGS:
            raise _in_a_language_not_read(child, where)
        if _is_a_source_with_text(child):
            raise _source_with_text_outside_a_citation(where)


def _single_division_kind_held(children: List[ET.Element], holder: str, where: str,
                               division_types_by_subtype_used_for_another_kind: Dict[str, str]) -> str | None:
    """Returns the kind of the divisions among the children of the edition or of a division, or None when there are
    none. Raises on a division of a kind outside the holder's kinds"""
    divisions = [child for child in children if _tag(child) == 'div']
    kinds = {_textpart_kind(child, holder, where, division_types_by_subtype_used_for_another_kind)
             for child in divisions}
    if len(kinds) > 1:
        subtypes = sorted({cast(str, child.get('subtype')) for child in divisions})
        raise ValueError(f"{where} holds {' and '.join(map(_plural, subtypes))}, but only one kind of "
                         f"division is read in the {_DIVISION_KIND_NAMES[holder]}.")
    return kinds.pop() if kinds else None


def _textpart_kind(element: ET.Element, holder: str, where: str,
                   division_types_by_subtype_used_for_another_kind: Dict[str, str]) -> str:
    """Returns the kind that the division is read as: its subtype's, a poem for another name of one, or, for a subtype
    of a numbered kind, the kind of the type that the work's configuration gives it"""
    subtype = element.get('subtype', '')
    is_typed = subtype in _NUMBERED_DIVISION_KINDS and subtype in division_types_by_subtype_used_for_another_kind
    kind = (_DIVISION_KINDS_BY_TYPE[division_types_by_subtype_used_for_another_kind[subtype]] if is_typed
            else 'poem' if subtype in _POEM_TYPES_BY_FOLDED_SUBTYPE else subtype)
    kinds = _DIVISION_KINDS_BY_HOLDER[holder]
    if _tag(element) != 'div' or element.get('type') != 'textpart' or kind not in kinds:
        typed = f", which division_types_by_subtype_used_for_another_kind makes " \
                f"{division_types_by_subtype_used_for_another_kind[subtype]}" if is_typed else ''
        raise ValueError(f"{where} holds <{_tag(element)} type=\"{element.get('type', '')}\" subtype=\"{subtype}\">"
                         f"{typed}, but only {_listed(kinds)} are read there.")
    return kind


def _listed(kinds: Tuple[str, ...]) -> str:
    """Returns the kinds in plain words, such as books, poems and acts"""
    names = [_plural(_DIVISION_KIND_NAMES[kind]) for kind in kinds]
    return f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else names[0]


def _plural(name: str) -> str:
    # Of the division names and subtypes, only speech ends in a sibilant
    return f"{name}es" if name.endswith('ch') else f"{name}s"


def _name_with_its_article(name: str) -> str:
    return 'the edition' if name == 'edition' else f"{'an' if name[0] in 'aeiou' else 'a'} {name}"


def _division(element: ET.Element, kind: str, where: str, cited: Tuple[str, ...],
              cited_division_subtypes: Tuple[str, ...], types_by_n: Dict[str, str],
              division_types_by_subtype_used_for_another_kind: Dict[str, str],
              chains: _QuotationChains, in_a_code_switch: bool, verses_are_quoted: bool = False,
              in_greek: bool = False) -> Division:
    """Returns the division, read as one of the kind given. The edition cites it, and an error finds it, by its own
    subtype"""
    n = element.get('n')
    subtype = element.get('subtype', '')
    if kind in _NUMBERED_DIVISION_KINDS:
        if not n:
            subtype_s_name = _DIVISION_KIND_NAMES.get(subtype) or subtype
            raise ValueError(f"{_name_with_its_article(subtype_s_name).capitalize()} in {where} has no n.")
        where = f"{where} > {subtype} {n}"
        cited = cited + (n,) if subtype in cited_division_subtypes else cited
    else:
        where = f"{where} > {kind}"
    milestone_of_its_own_unit = next((inner for inner in _elements_outside_notes(element)
                                      if _tag(inner) == 'milestone' and inner.get('unit') == subtype), None)
    if subtype in _MILESTONE_UNITS_KEPT and milestone_of_its_own_unit is not None:
        raise ValueError(f"{where} holds <milestone unit=\"{subtype}\" "
                         f"n=\"{milestone_of_its_own_unit.get('n') or ''}\">, but a {subtype} can't hold the start of "
                         f"another {subtype}.")
    typ = ((types_by_n.get(n or '') if kind in _DIVISION_KINDS_TYPED_BY_N else None)
           or _POEM_TYPES_BY_FOLDED_SUBTYPE.get(subtype) or _DIVISION_TYPES_BY_KIND[kind])
    language = _language_of_a_code_switch(element, in_a_code_switch, where)
    if language == 'grc':
        raise ValueError(f"{where} is a division in Greek, which isn't read yet.")
    read = _parts_and_notes(_children(element, where), kind, where, cited, cited_division_subtypes, types_by_n,
                            division_types_by_subtype_used_for_another_kind, chains,
                            in_a_code_switch or language is not None, verses_are_quoted, in_greek)
    return Division(typ, n if kind in _NUMBERED_DIVISION_KINDS else None, read.parts, read.notes,
                    read.notes_to_check_against_the_page, language, read.quoted_parts,
                    read.whens_of_the_letter_s_dateline)


def _language_of_a_code_switch(element: ET.Element, in_a_code_switch: bool, where: str) -> str | None:
    """Returns the language of the code-switch that the element starts, if it starts one, and raises on an element in
    another language inside it, notes aside"""
    language = None if in_a_code_switch else _LANGUAGE_CODES_BY_XML_LANG.get(element.get(_XML_LANG, ''))
    if language is not None and any(_LANGUAGE_CODES_BY_XML_LANG.get(inner.get(_XML_LANG, ''), language) != language
                                    or inner.get(_XML_LANG) == 'lat' for inner in _elements_outside_notes(element)):
        raise ValueError(f"{where} holds an element in another language than its code-switch's, in <{_tag(element)} "
                         f"xml:lang=\"{element.get(_XML_LANG)}\">, which isn't read yet.")
    return language


def _elements_outside_notes(element: ET.Element) -> Iterator[ET.Element]:
    for child in element:
        if _tag(child) != 'note':
            yield child
            yield from _elements_outside_notes(child)


def _in_a_language_not_read(element: ET.Element, where: str) -> ValueError:
    *codes, last = _LANGUAGE_CODES_BY_XML_LANG
    return ValueError(f"{where} holds <{_tag(element)} xml:lang=\"{element.get(_XML_LANG)}\">, but besides Latin only "
                      f"{', '.join(codes)} and {last} are read there.")


def _is_in_a_language_not_read(element: ET.Element) -> bool:
    return element.get(_XML_LANG) not in (None, 'lat', *_LANGUAGE_CODES_BY_XML_LANG)


class _PartsAndNotes(NamedTuple):
    parts: Tuple[Union[Division, TextBlock], ...]
    notes: Tuple[str, ...]
    notes_to_check_against_the_page: Tuple[NoteToCheckAgainstThePage, ...]
    quoted_parts: Tuple[QuotedParts, ...]
    whens_of_the_letter_s_dateline: Tuple[str, ...]


def _parts_and_notes(children: List[ET.Element], holder: str, where: str, cited: Tuple[str, ...],
                     cited_division_subtypes: Tuple[str, ...], types_by_n: Dict[str, str],
                     division_types_by_subtype_used_for_another_kind: Dict[str, str], chains: _QuotationChains,
                     in_a_code_switch: bool,
                     verses_are_quoted: bool = False, in_greek: bool = False) -> _PartsAndNotes:
    """Returns the divisions and blocks that the children of the edition or of a division are, its title first, with
    the blocks of the quotations that it reads through, its notes, its notes to check against the page and its dates"""
    _raise_on_parts_not_read(children, holder, where)
    division_kind = _single_division_kind_held(children, holder, where, division_types_by_subtype_used_for_another_kind)
    part_with_the_division_s_own_text = next(
        (child for child in children if _tag(child) in _TAGS_OF_A_DIVISION_S_OWN_TEXT), None)
    if division_kind is not None and part_with_the_division_s_own_text is not None:
        raise ValueError(f"{where} holds divisions and <{_tag(part_with_the_division_s_own_text)}>, but only divisions "
                         f"or text of its own are read in {_name_with_its_article(_DIVISION_KIND_NAMES[holder])}, not "
                         f"both.")
    are_quoted = verses_are_quoted or holder in _PROSE_DIVISION_KINDS
    paragraphs_are_of_sections = _holds_paragraphs_of_sections(children, holder)
    parts: List[Union[Division, TextBlock]] = []
    notes: List[str] = []
    notes_to_check_against_the_page: List[NoteToCheckAgainstThePage] = []
    # A speaker, a letter's greeting, a scene's stage direction, or the headings in a row before the first part, but not
    # the ones that become notes
    title_elements: List[ET.Element] = []
    lost_passages_before_the_first_block: List[LostPassage] = []
    quoted_parts: List[QuotedParts | None] = []
    whens_of_the_letter_s_dateline: List[str] = []
    places_of_the_speeches_that_end_a_paragraph: Set[int] = set()
    milestones_by_the_number_of_parts_before: Dict[int, List[Milestone]] = {}

    def read(child: ET.Element, child_in_a_code_switch: bool, child_in_greek: bool):
        tag = _tag(child)
        # TEI allows a <gap> beside a division's verses, so the edition has no mistake to fix, and one read as a verse
        # would need an n, absent from the page
        if tag == 'gap' or _is_a_lost_line(child):
            lost_passage = _lost_passage(child if tag == 'gap' else child[0], where)
            part_before = parts[-1] if parts else None
            if isinstance(part_before, TextBlock) and part_before.typ in _BLOCK_TYPES_OF_LOST_PASSAGES_BESIDE_THEM:
                parts[-1] = part_before._replace(pieces=(*part_before.pieces, lost_passage))
            elif isinstance(part_before, Division) and len(parts) - 1 in places_of_the_speeches_that_end_a_paragraph:
                parts[-1] = _speech_with_a_lost_passage_at_its_end(part_before, lost_passage)
            elif part_before is None:
                lost_passages_before_the_first_block.append(lost_passage)
            else:
                raise _lost_passage_of_no_block(where)
        elif tag == 'note':
            if _lemma(child, where) is not None:
                raise ValueError(f"{where} holds a note with a lemma outside a verse, title or paragraph, which isn't "
                                 "read there.")
            text = _note_text(child, where)
            notes.append(text)
            notes_to_check_against_the_page.append(
                NoteToCheckAgainstThePage('.'.join(cited), ' '.join(text.split()), ('outside any block',)))
        elif tag == 'head' and _is_in_a_language_not_read(child):
            notes.append(''.join(child.itertext()).strip())
        elif tag in ('head', 'speaker') or tag == 'stage' and holder == 'scene':
            add_to_the_title(child)
        elif _is_an_opener(child):
            read_the_opener(child)
        elif tag in _LABEL_TAGS:
            raise _not_read(child, where, f"in {_name_with_its_article(_DIVISION_KIND_NAMES[holder])}")
        elif tag in ('div', 'lg', 'sp') and lost_passages_before_the_first_block:
            raise _lost_passage_of_no_block(where)
        elif tag == 'div':
            parts.append(_division(child, cast(str, division_kind), where, cited, cited_division_subtypes,
                                   types_by_n, division_types_by_subtype_used_for_another_kind, chains,
                                   child_in_a_code_switch))
        elif tag in ('lg', 'sp'):
            parts.append(_division(child, tag, where, cited, cited_division_subtypes, types_by_n,
                                   division_types_by_subtype_used_for_another_kind, chains, child_in_a_code_switch,
                                   are_quoted, child_in_greek))
        elif tag == 'p' and paragraphs_are_of_sections:
            parts.extend(_sections_of_a_paragraph(child, where, cited, cited_division_subtypes, chains,
                                                  child_in_a_code_switch, child_in_greek))
        elif tag == 'l':
            parts.append(_block((child,), 'VERS', where, cited, chains, child_in_a_code_switch,
                                lost_passages_before=tuple(lost_passages_before_the_first_block),
                                is_quoted=are_quoted, in_greek=child_in_greek))
            lost_passages_before_the_first_block.clear()
        elif tag == 'p':
            add_the_parts_of_a_paragraph(_paragraph_and_its_speeches(
                child, where, cited, chains, child_in_a_code_switch, tuple(lost_passages_before_the_first_block),
                child_in_greek))
            lost_passages_before_the_first_block.clear()
        elif tag in _QUOTATIONS_READ_THROUGH_TAGS:
            read_through(child, child_in_a_code_switch, child_in_greek)
        elif tag == 'milestone':
            keep_for_the_next_part(_kept_milestone(child, where))
        elif tag == 'lb':
            keep_for_the_next_part(_kept_milestone_of_a_line_break(child, where))

    def keep_for_the_next_part(milestone: Milestone | None):
        parts_before_once_the_title_is_first = len(parts) + len(title_elements[:1])
        if milestone is not None:
            milestones_by_the_number_of_parts_before.setdefault(parts_before_once_the_title_is_first, []).append(
                milestone)

    def add_the_parts_of_a_paragraph(parts_of_the_paragraph: List[Union[TextBlock, Division]]):
        parts.extend(parts_of_the_paragraph)
        if isinstance(parts[-1], Division):
            places_of_the_speeches_that_end_a_paragraph.add(len(parts) - 1)

    def add_to_the_title(element: ET.Element):
        """Adds a heading to the headings before it, or else takes the element for the whole title"""
        is_a_heading_after_headings = _tag(element) == 'head' and all(_tag(each) == 'head' for each in title_elements)
        if parts or lost_passages_before_the_first_block or title_elements and not is_a_heading_after_headings:
            raise ValueError(f"{where} has a title after its text or another title.")
        title_elements.append(element)

    def read_the_opener(opener: ET.Element):
        """Reads a letter's greeting as its title, and its dateline as its note, with the when of each date in it"""
        opener_s_where = f"{where} > {_tag(opener)}"
        for part in _children(opener, opener_s_where):
            if _is_a_greeting(part):
                add_to_the_title(part)
            elif _is_a_dateline(part):
                notes.append(_note_text(part, opener_s_where))
                whens_of_the_letter_s_dateline.extend(
                    when for date in part.iter(f'{_TEI}date') if (when := date.get('when')) is not None)
            else:
                raise _not_read(part, opener_s_where, 'there')

    def read_through(quotation: ET.Element, quotation_in_a_code_switch: bool, quotation_in_greek: bool):
        """Reads the verses and paragraphs of the quotation as the division's, or a quote of text as a paragraph"""
        tag = _tag(quotation)
        _raise_on_a_rend_word_not_read(quotation, where)
        position = len(quoted_parts)
        quoted_parts.append(None)
        first = len(parts)
        language = None
        if tag == 'quote' and not any(_tag(part) in _TAGS_OF_A_DIVISION_S_OWN_TEXT for part in quotation):
            add_the_parts_of_a_paragraph(_paragraph_and_its_speeches(
                quotation, where, cited, chains, quotation_in_a_code_switch,
                tuple(lost_passages_before_the_first_block)))
            lost_passages_before_the_first_block.clear()
        else:
            quotation_s_where = f"{where} > {tag}"
            _raise_on_text_outside_the_parts_of(quotation, quotation_s_where)
            language = _language_of_a_code_switch(quotation, quotation_in_a_code_switch, quotation_s_where)
            if language == 'grc' and _has_a_latin_letter(quotation):
                raise ValueError(f"{quotation_s_where} is in Greek with Latin letters, but a quotation of blocks in "
                                 f"Greek is read only in Greek script.")
            for part in quotation:
                if _tag(part) not in _PARTS_READ_THROUGH_BY_TAG[tag]:
                    raise _not_read(part, quotation_s_where, 'there')
                if _is_in_a_language_not_read(part) and _tag(part) not in _READ_IN_ANY_LANGUAGE_TAGS:
                    raise _in_a_language_not_read(part, quotation_s_where)
                read(part, quotation_in_a_code_switch or language is not None,
                     quotation_in_greek or language == 'grc')
        quoted = QuotedParts(first, len(parts) - 1, _is_indented(quotation), language,
                             _source_of_a_citation(quotation) or None if tag == 'cit' else None)
        if len(parts) > first and quoted.gets_supplementary_rows:
            quoted_parts[position] = quoted
        else:
            del quoted_parts[position]

    for child_element in children:
        read(child_element, in_a_code_switch, in_greek)
    if lost_passages_before_the_first_block:
        raise _lost_passage_of_no_block(where)
    title_takes_the_first_block_s_reference = \
        bool(title_elements) and (not cited or _tag(title_elements[0]) == 'speaker')
    first_said = next(_blocks_said(parts), None)
    if first_said is None and (title_takes_the_first_block_s_reference or not parts and not title_elements):
        raise ValueError(f"{where} has no text.")
    if title_elements:
        parts.insert(0, _block(title_elements, 'TITL', where, cited, chains, in_a_code_switch,
                               cast(TextBlock, first_said).reference
                               if title_takes_the_first_block_s_reference else None,
                               is_a_letter_s_title=holder == 'letter'))
    for parts_before, milestones in milestones_by_the_number_of_parts_before.items():
        if parts_before < len(parts):
            parts[parts_before] = _with_milestones_at_the_start(parts[parts_before], milestones)
        else:
            parts[-1] = _with_milestones_at_the_end(cast(TextBlock, parts[-1]), milestones)
    places_after_the_title = len(title_elements[:1])
    return _PartsAndNotes(tuple(parts), tuple(notes), tuple(notes_to_check_against_the_page), tuple(
        each._replace(first_part=each.first_part + places_after_the_title,
                      last_part=each.last_part + places_after_the_title)
        for each in quoted_parts if each is not None), tuple(whens_of_the_letter_s_dateline))


def _with_milestones_at_the_start(part: Union[Division, TextBlock], milestones: List[Milestone]
                                  ) -> Union[Division, TextBlock]:
    if isinstance(part, Division):
        return part._replace(parts=(_with_milestones_at_the_start(part.parts[0], milestones), *part.parts[1:]))
    return part._replace(milestones=_placed_at(milestones, 0, 0) + part.milestones)


def _with_milestones_at_the_end(block: TextBlock, milestones: List[Milestone]) -> TextBlock:
    return block._replace(milestones=block.milestones + _placed_at(milestones, len(block.pieces), 0))


def _placed_at(milestones: List[Milestone], piece: int, place: int) -> Tuple[MilestoneInABlock, ...]:
    return tuple(MilestoneInABlock(milestone.unit, milestone.n, piece, place) for milestone in milestones)


def _kept_milestone(milestone: ET.Element, where: str) -> Milestone | None:
    """Returns the unit and the n of a <milestone>, where the dataset keeps its numbering. Raises on a unit in none of
    the walker's lists"""
    unit = milestone.get('unit') or ''
    if unit not in (*_MILESTONE_UNITS_KEPT, *_MILESTONE_UNITS_LEFT_OUT):
        raise ValueError(f"{where} holds <milestone unit=\"{unit}\">, a unit in none of the walker's lists.")
    return _milestone_numbered_by(milestone, unit, where) if unit in _MILESTONE_UNITS_KEPT else None


def _kept_milestone_of_a_line_break(line_break: ET.Element, where: str) -> Milestone | None:
    """Returns the line and its n where an <lb> starts one of the old count by act and scene. Raises on an ed in none
    of the walker's lists"""
    ed = line_break.get('ed')
    if ed is not None and ed not in (*_LINE_BREAK_EDS_KEPT_AS_LINES, *_LINE_BREAK_EDS_LEFT_OUT):
        raise ValueError(f"{where} holds <lb ed=\"{ed}\">, an ed in none of the walker's lists.")
    return _milestone_numbered_by(line_break, 'line', where) if ed in _LINE_BREAK_EDS_KEPT_AS_LINES else None


def _milestone_numbered_by(element: ET.Element, unit: str, where: str) -> Milestone:
    n = element.get('n')
    if not n:
        raise ValueError(f"A {unit}'s <{_tag(element)}> in {where} has no n.")
    return Milestone(unit, n)


def _holds_paragraphs_of_sections(children: List[ET.Element], holder: str) -> bool:
    """A holder of sections whose paragraph holds a section's <seg> reads each of its paragraphs as sections, since it
    holds divisions or text of its own, not both"""
    return 'section' in (_DIVISION_KINDS_BY_HOLDER.get(holder) or ()) and any(
        _is_a_section_segment(part) for child in children if _tag(child) == 'p' for part in child)


def _sections_of_a_paragraph(paragraph: ET.Element, where: str, cited: Tuple[str, ...],
                             cited_division_subtypes: Tuple[str, ...], chains: _QuotationChains,
                             in_a_code_switch: bool, in_greek: bool) -> List[Division]:
    """Returns a section for each <seg> of the paragraph, with the seg's text for its paragraph"""
    paragraph_s_where = f"{where} > p"
    sections: List[Division] = []
    for segment in _children(paragraph, paragraph_s_where):
        if not _is_a_section_segment(segment):
            raise _not_read(segment, paragraph_s_where, 'there')
        if _is_in_a_language_not_read(segment):
            raise _in_a_language_not_read(segment, paragraph_s_where)
        n = segment.get('n')
        if not n:
            raise ValueError(f"A section in {where} has no n.")
        section_s_cited = cited + (n,) if 'section' in cited_division_subtypes else cited
        sections.append(Division('SECT', n, tuple(_paragraph_and_its_speeches(
            segment, f"{where} > section {n}", section_s_cited, chains, in_a_code_switch, in_greek=in_greek)), ()))
    return sections


def _is_a_lost_line(element: ET.Element) -> bool:
    """A verse without an n that is only a lost passage: the page gives a lost line no number"""
    children = list(element)
    return (_tag(element) == 'l' and not element.get('n') and len(children) == 1 and _tag(children[0]) == 'gap'
            and not (element.text or '').strip() and not (children[0].tail or '').strip())


def _speech_with_a_lost_passage_at_its_end(speech: Division, lost_passage: LostPassage) -> Division:
    """The lost passage after a paragraph belongs to its last block, which is the words of the speech that ends it"""
    words = cast(TextBlock, speech.parts[-1])
    return speech._replace(parts=(*speech.parts[:-1], words._replace(pieces=(*words.pieces, lost_passage))))


def _lost_passage_of_no_block(where: str) -> ValueError:
    return ValueError(f"{where} holds a lost passage with no verse or paragraph right before it, or at its start right "
                      f"after it, which isn't read there.")


def _blocks_said(parts: Sequence[Union[Division, TextBlock]]) -> Iterator[TextBlock]:
    """Yields the verses and paragraphs among the parts, also inside their divisions, in reading order"""
    for part in parts:
        if isinstance(part, Division):
            yield from _blocks_said(part.parts)
        elif part.typ != 'TITL':
            yield part


def _block(elements: Sequence[ET.Element], typ: str, where: str, cited: Tuple[str, ...], chains: _QuotationChains,
           in_a_code_switch: bool, reference: str | None = None,
           lost_passages_before: Tuple[LostPassage, ...] = (), is_quoted: bool = False,
           in_greek: bool = False, is_a_letter_s_title: bool = False) -> TextBlock:
    """Returns the block of the element, or of a title's headings in a row with a space between each two, with the
    reference given, or else one made of what's cited and a verse's n, and with the lost passages given at its start"""
    return _text_block(typ, _pieces_of_a_block(elements, typ, where, cited, chains, in_a_code_switch, reference,
                                                is_quoted),
                       lost_passages_before, in_a_code_switch, in_greek, is_a_letter_s_title)


def _paragraph_and_its_speeches(paragraph: ET.Element, where: str, cited: Tuple[str, ...], chains: _QuotationChains,
                                in_a_code_switch: bool, lost_passages_before: Tuple[LostPassage, ...] = (),
                                in_greek: bool = False) -> List[Union[TextBlock, Division]]:
    """Returns the paragraph of the element, or else the paragraph of its words before the first speaker's label, if
    any, and the speech of each label, with the label for its title and the words after it for its paragraph"""
    read = _pieces_of_a_block((paragraph,), 'PARA', where, cited, chains, in_a_code_switch)
    words_before, speeches = _words_before_and_speeches(read.pieces, paragraph, read.where)
    starts_with_a_speech = bool(speeches) and all(_is_white_space(piece) for piece in words_before)
    if starts_with_a_speech and lost_passages_before:
        raise _lost_passage_of_no_block(where)
    if starts_with_a_speech:
        speeches[0] = speeches[0]._replace(label=[*_milestones_among(words_before), *speeches[0].label])
    parts: List[Union[TextBlock, Division]] = []
    if not starts_with_a_speech:
        parts.append(_text_block('PARA', read._replace(pieces=words_before), lost_passages_before, in_a_code_switch,
                                 in_greek))
    for speech in speeches:
        title = _text_block('TITL', read._replace(where=f"{read.where} > label", pieces=speech.label), (),
                            in_a_code_switch, in_greek)
        words = _text_block('PARA', read._replace(pieces=speech.words), (), in_a_code_switch, in_greek)
        parts.append(Division('SPCH', None, (title, words), ()))
    return parts


def _pieces_of_a_block(elements: Sequence[ET.Element], typ: str, where: str, cited: Tuple[str, ...],
                       chains: _QuotationChains, in_a_code_switch: bool, reference: str | None = None,
                       is_quoted: bool = False) -> _PiecesOfABlock:
    """Returns the pieces of the block's elements, with a space between each two, and its n and its reference"""
    element = elements[0]
    tag = _tag(element)
    n = element.get('n') if typ == 'VERS' else None
    if typ == 'VERS' and is_quoted and n:
        raise ValueError(f"{where} holds <l n=\"{n}\">, but a numbered verse is read in a section or a chapter only "
                         f"where the work's configuration types the division as a poem.")
    if typ == 'VERS' and not n and not is_quoted:
        raise ValueError(f"A line in {where} has no n.")
    where = f"{where} > {tag}" + (f" {n}" if n else '')
    reference = reference or '.'.join(cited + ((n,) if n else ()))
    if not reference:
        raise ValueError(f"{where} would have no reference, with no cited division above it.")
    deletions = [_whole_deletion(each) for each in elements]
    is_deleted = all(deletion is not None for deletion in deletions)
    tags = _INLINE_TAGS_OF_A_PARAGRAPH if typ == 'PARA' else _INLINE_TAGS
    return _PiecesOfABlock(where, n, reference, is_deleted, _with_a_space_between(
        _inline_of_a_block(each, cast(ET.Element, deletion) if is_deleted else each, where, tags, chains,
                           in_a_code_switch)
        for each, deletion in zip(elements, deletions)))


def _words_before_and_speeches(pieces: _InlinePieces, paragraph: ET.Element, where: str
                               ) -> Tuple[_InlinePieces, List[_Speech]]:
    """Splits a paragraph's pieces at each speaker's label. Raises on a label inside an element that can't hold one"""
    words_before: _InlinePieces = []
    speeches: List[_Speech] = []
    for piece in pieces:
        if isinstance(piece, _SpeakersLabel) and not _can_hold_a_speaker_s_label(piece.holder, paragraph):
            raise ValueError(f"{where} holds a speaker's label in a <{_tag(piece.holder)}>, which isn't read there.")
        if isinstance(piece, _SpeakersLabel):
            speeches.append(_Speech(piece.pieces, []))
        else:
            (speeches[-1].words if speeches else words_before).append(piece)
    return words_before, speeches


def _can_hold_a_speaker_s_label(element: ET.Element, paragraph: ET.Element) -> bool:
    """The paragraph, or a <said> that names its speaker or a <quote> without a rend straight in it: elsewhere a label
    would split the quotation, the block or the rendition that holds it"""
    is_straight_in_the_paragraph = any(child is element for child in paragraph)
    return element is paragraph or is_straight_in_the_paragraph and (
            _is_a_said_that_names_the_speaker(element) or _tag(element) == 'quote' and not element.get('rend'))


def _milestones_among(pieces: _InlinePieces) -> _InlinePieces:
    return [piece for piece in pieces if isinstance(piece, _MarkedText) and piece.milestone_after is not None]


def _is_white_space(piece: _InlinePiece) -> bool:
    return isinstance(piece, _MarkedText) and not piece.text.strip()


def _text_block(typ: str, block: _PiecesOfABlock, lost_passages_before: Tuple[LostPassage, ...],
                in_a_code_switch: bool, in_greek: bool, is_a_letter_s_title: bool = False) -> TextBlock:
    where = block.where
    # TEI gives the white space between two verses no meaning, so an edition can write none between their words
    joined = _joined(_with_a_space_between_the_blocks_that_touch([*lost_passages_before, *block.pieces]))
    nested_blocks = _nested_blocks(joined)
    indents = _indents(joined)
    own_pieces = joined.pieces[len(lost_passages_before):]
    if not any(isinstance(piece, LostPassage) or piece.strip() for piece in own_pieces):
        raise ValueError(f"{where} has no text.")
    code_switches = _code_switches(joined.ranges_of_the_code_switches)
    digit_in_greek = _first_character_in_greek(joined.pieces, code_switches, str.isdecimal)
    if digit_in_greek is not None:
        raise ValueError(f"{where} has a digit in its Greek, in {_words_around(digit_in_greek)!r}, which can only be "
                         f"the edition's mistake.")
    greek_letter = None if in_greek else _first_greek_letter_outside_greek(joined.pieces, code_switches)
    if greek_letter is not None:
        raise ValueError(f"{where} has a Greek letter outside a Greek element, in {_words_around(greek_letter)!r}, "
                         f"which can only be the edition's mistake.")
    letter_against_a_code_switch = _first_letter_against_a_code_switch(joined.pieces, code_switches)
    if letter_against_a_code_switch is not None:
        raise ValueError(f"{where} has a code-switch against a letter outside it, in "
                         f"{_words_around(letter_against_a_code_switch)!r}, which isn't read yet.")
    texts = tuple(piece for piece in joined.pieces if isinstance(piece, str))
    digit = _DIGIT_WITH_THE_WORDS_AROUND_IT.search(' '.join(texts))
    if (typ in _BLOCK_TYPES_NO_EDITION_PRINTS_A_DIGIT_IN or is_a_letter_s_title) and digit is not None:
        raise ValueError(f"{where} has a digit in its text, in {digit.group()!r}, which can only be the edition's "
                         f"mistake.")
    pieces_of_latin = () if in_a_code_switch else joined.pieces
    hyphen = next((found for block_typ, own_text in _own_text_of_each_block(
        typ, (0, 0), (len(pieces_of_latin), 0), nested_blocks, pieces_of_latin)
                   if (found := _first_printed_line_s_hyphen(own_text, code_switches, block_typ)) is not None), None)
    if hyphen is not None:
        raise ValueError(f"{where} has a hyphen after a letter in its text, in {_words_around(hyphen)!r}, which can "
                         f"only be the edition's mistake.")
    combining_mark = _first_combining_mark(pieces_of_latin, code_switches)
    if combining_mark is not None:
        raise ValueError(f"{where} has a combining mark in its text, in {_words_around(combining_mark)!r}, which "
                         f"isn't read yet.")
    misprints = tuple(Misprint(text, piece, start, end) for text, piece, start, end in _kept_readings(joined, 'sic'))
    correction_against_a_letter = _first_correction_against_a_letter(joined.pieces, misprints)
    if correction_against_a_letter is not None:
        raise ValueError(f"{where} has a correction that touches a letter outside its <choice>, in "
                         f"{_words_around(correction_against_a_letter)!r}, which can only be the edition's mistake.")
    correction_that_changes_nothing = _first_correction_that_changes_nothing(joined.pieces, misprints)
    if correction_that_changes_nothing is not None:
        raise ValueError(f"{where} has a <choice> whose <sic> and <corr> hold the same text, in "
                         f"{_words_around(correction_that_changes_nothing)!r}, "
                         f"which can only be the edition's mistake.")
    marks = tuple(EditorialMark(_EDITORIAL_MARKS_BY_TAG[_tag(marking)], piece, start, end)
                  for marking, piece, start, end in joined.marked_ranges if _tag(marking) in _EDITORIAL_MARKS_BY_TAG)
    bracket_taken_out = _first_correction_that_only_takes_out_a_bracket(joined.pieces, misprints, marks)
    if bracket_taken_out is not None:
        raise ValueError(f"{where} has a correction that only takes a square bracket out of its misprint, in "
                         f"{_words_around(bracket_taken_out)!r}, which can only be a deletion without its <del>.")
    sign_before_a_letter = _first_closing_sign_before_a_letter(joined.pieces)
    if sign_before_a_letter is not None:
        raise ValueError(f"{where} has a closing sign straight before a letter, in "
                         f"{_words_around(sign_before_a_letter)!r}, which isn't read yet.")
    numerals = tuple(Numeral(piece, start, end, tuple(marking.attrib[attribute]
                                                      for attribute in _ATTRIBUTES_OF_A_NUMERAL_THAT_STATE_ITS_VALUE
                                                      if attribute in marking.attrib))
                     for marking, piece, start, end in joined.marked_ranges if _tag(marking) == 'num')
    # A <num>'s Roman numeral characters are letters by now, so any left stands outside one
    numeral_character = _first_roman_numeral_character(joined.pieces)
    if numeral_character is not None:
        raise ValueError(f"{where} has a Roman numeral character outside a <num>, in "
                         f"{_words_around(numeral_character)!r}, which isn't read yet.")
    expansions = tuple(Expansion(text, piece, start, end)
                       for text, piece, start, end in _kept_readings(joined, 'expan'))
    speakers_names = tuple(SpeakersName(marking.attrib['n'], piece, start, end)
                           for marking, piece, start, end in joined.marked_ranges
                           if _tag(marking) in _LABEL_TAGS and 'n' in marking.attrib)
    regularized_spellings = tuple(RegularizedSpelling(text, piece, start, end)
                                  for text, piece, start, end in _kept_readings(joined, 'reg'))
    notes_to_check_against_the_page = tuple(
        NoteToCheckAgainstThePage(block.reference, ' '.join(text.split()), shapes)
        for text, shapes in joined.texts_and_shapes_of_notes_to_check_against_the_page)
    renditions = (*(Rendition(rendition, piece, start, end) for marking, piece, start, end in joined.marked_ranges
                    if (rendition := _rendition_of(marking)) is not None),
                  *joined.renditions_typed_with_characters)
    overline_that_touches_a_bar = _first_overline_that_touches_a_bar(joined.pieces, renditions)
    if overline_that_touches_a_bar is not None:
        raise ValueError(f"{where} has a bar that touches an overline outside a <num>, in "
                         f"{_words_around(overline_that_touches_a_bar)!r}, which isn't read yet.")
    capitals_and_small_capitals = tuple(Rendition(rendition, piece, start, end)
                                        for marking, piece, start, end in joined.marked_ranges
                                        for rendition in _renditions_read_as_text_of(marking))
    rendition_against_its_kind = _first_rendition_against_another_of_its_kind_inside_a_word(
        joined.pieces, renditions + capitals_and_small_capitals)
    if rendition_against_its_kind is not None:
        raise ValueError(f"{where} has two {rendition_against_its_kind.kind} elements that touch inside a word, in "
                         f"{_words_around(rendition_against_its_kind.first_letter)!r}, which can only be the "
                         f"edition's mistake.")
    work_titles = tuple(WorkTitle(piece, start, end)
                        for marking, piece, start, end in joined.marked_ranges if _tag(marking) in _WORK_TITLE_TAGS)
    ranges_of_dates = (each for each in joined.marked_ranges if _tag(each.marking) in _DATE_TAGS)
    dates = tuple(Date(marking.get('when'), piece, start, end) for marking, piece, start, end in ranges_of_dates)
    citations = tuple(Citation(source, first.piece, first.start, last.piece, last.end)
                      for first, last in _first_and_last_ranges_of_each_element(
                          tuple(each for each in joined.marked_ranges if _tag(each.marking) in _CITATION_TAGS))
                      if (source := _source_of_a_citation(first.marking)))
    return TextBlock(typ, block.n, block.reference, joined.pieces, block.is_deleted, joined.notes, marks, numerals,
                     expansions, joined.added_quotation_marks, regularized_spellings, notes_to_check_against_the_page,
                     misprints, code_switches, renditions, work_titles, dates, citations,
                     joined.sources_of_the_words_after, nested_blocks, indents, joined.ends_of_openers, speakers_names,
                     joined.milestones)


def _inline_of_a_block(element: ET.Element, read: ET.Element, where: str, tags: Tuple[str, ...],
                       chains: _QuotationChains, in_a_code_switch: bool) -> _InlinePieces:
    """Returns the pieces of a block's element, marked with the code-switch that the element starts, if it starts one"""
    is_a_code_switch = _language_of_a_code_switch(element, in_a_code_switch, where) is not None
    pieces = _inline(read, where, tags, chains, in_a_code_switch or is_a_code_switch)
    if _rendition_of(element) is not None or _renditions_read_as_text_of(element):
        pieces = [_marked_by(piece, element) for piece in pieces]
    return _in_the_code_switch_of(element, pieces, where) if is_a_code_switch else pieces


def _inline_of_a_block_inside_a_paragraph(element: ET.Element, where: str, chains: _QuotationChains,
                                          in_a_code_switch: bool) -> _InlinePieces:
    """Returns the pieces of a verse, a line group or a paragraph inside a paragraph, between the edges of its start and
    its end"""
    typ = _BLOCK_INSIDE_A_PARAGRAPH_TYPES_BY_TAG[_tag(element)]
    where = f"{where} > {_tag(element)}"
    if typ == 'LGRP':
        _raise_on_text_outside_the_parts_of(element, where)
    pieces = _inline(element, where, _INLINE_TAGS_BY_TYPE_OF_A_BLOCK_INSIDE_A_PARAGRAPH[typ], chains, in_a_code_switch)
    if not any(isinstance(piece, LostPassage) or isinstance(piece, _MarkedText) and piece.text.strip()
               for piece in pieces):
        raise ValueError(f"{where} has no text.")
    return [_EdgeOfANestedBlock(typ, starts=True), *pieces, _EdgeOfANestedBlock(typ, starts=False)]


class _PlacesThatTouchAnEdge(NamedTuple):
    """The edges of the blocks inside a paragraph, and the marks added to its quotations"""
    starts: Set[Tuple[int, int]]
    ends: Set[Tuple[int, int]]
    opening_marks: Set[Tuple[int, int]]
    closing_marks: Set[Tuple[int, int]]


def _places_that_touch_an_edge(joined: _JoinedText) -> _PlacesThatTouchAnEdge:
    return _PlacesThatTouchAnEdge(
        {(edge.piece, edge.place) for edge in joined.edges_of_nested_blocks if edge.starts},
        {(edge.piece, edge.place) for edge in joined.edges_of_nested_blocks if not edge.starts},
        {(mark.piece, mark.start) for mark in joined.added_quotation_marks if mark.opens},
        {(mark.piece, mark.start) for mark in joined.added_quotation_marks if not mark.opens})


def _nested_blocks(joined: _JoinedText) -> Tuple[NestedBlock, ...]:
    """Returns the blocks inside the paragraph, each with the marks added to a quotation and the closing signs that
    touch it"""
    places = _places_that_touch_an_edge(joined)
    blocks_inside_each_open_block: List[List[NestedBlock]] = [[]]
    open_edges: List[_PlacedEdgeOfANestedBlock] = []
    for edge in joined.edges_of_nested_blocks:
        if edge.starts:
            open_edges.append(edge)
            blocks_inside_each_open_block.append([])
        else:
            opening = open_edges.pop()
            start = _start_before_the_marks_that_touch_the_block(joined.pieces, (opening.piece, opening.place),
                                                                 places.opening_marks, places.ends)
            end = _end_after_the_marks_and_signs_that_touch_the_block(joined.pieces, (edge.piece, edge.place),
                                                                      places.closing_marks, places.starts)
            blocks_inside = tuple(blocks_inside_each_open_block.pop())
            blocks_inside_each_open_block[-1].append(NestedBlock(
                edge.typ, *start, *end, blocks_inside, tuple(range(opening.notes_before, edge.notes_before))))
    return tuple(blocks_inside_each_open_block[0])


def _indents(joined: _JoinedText) -> Tuple[Indent, ...]:
    """Returns the indented quotes of the paragraph in reading order, each with the marks added to a quotation and the
    closing signs that touch it, like the blocks at its edges, so that it holds every token of the rows inside it"""
    places = _places_that_touch_an_edge(joined)
    starts_of_the_indents: List[Tuple[int, int]] = []
    ends_by_start: Dict[Tuple[int, int], Tuple[int, int]] = {}
    open_starts: List[Tuple[int, int]] = []
    for edge in joined.edges_of_indents:
        if edge.starts:
            start = _start_before_the_marks_that_touch_the_block(joined.pieces, (edge.piece, edge.place),
                                                                 places.opening_marks, places.ends)
            starts_of_the_indents.append(start)
            open_starts.append(start)
        else:
            ends_by_start[open_starts.pop()] = _end_after_the_marks_and_signs_that_touch_the_block(
                joined.pieces, (edge.piece, edge.place), places.closing_marks, places.starts)
    return tuple(Indent(*start, *ends_by_start[start]) for start in starts_of_the_indents)


def _start_before_the_marks_that_touch_the_block(pieces: Tuple[Union[str, LostPassage], ...], start: Tuple[int, int],
                                                 opening_marks: Set[Tuple[int, int]],
                                                 ends: Set[Tuple[int, int]]) -> Tuple[int, int]:
    """Returns the place of the first opening mark added before the block with nothing but white space between them, or
    the block's start where there's none, without crossing another block's end"""
    piece, place = start
    text = pieces[piece] if isinstance(pieces[piece], str) else ''
    first = start
    while place > 0 and (piece, place) not in ends and (text[place - 1].isspace()
                                                        or (piece, place - 1) in opening_marks):
        place -= 1
        first = (piece, place) if (piece, place) in opening_marks else first
    return first


def _end_after_the_marks_and_signs_that_touch_the_block(pieces: Tuple[Union[str, LostPassage], ...],
                                                        end: Tuple[int, int],
                                                        closing_marks: Set[Tuple[int, int]],
                                                        starts: Set[Tuple[int, int]]) -> Tuple[int, int]:
    """Returns the place after the last closing mark added after the block and the closing signs right after them,
    with only white space between, or the block's end where there's none, without crossing another block's start"""
    # A block that ends with a lost passage has the text after it in the next piece
    piece, place = (end[0] + 1, 0) if isinstance(pieces[end[0]], LostPassage) else end
    text = pieces[piece] if piece < len(pieces) and isinstance(pieces[piece], str) else ''
    last = end
    while place < len(text) and (piece, place) not in starts and (text[place].isspace()
                                                                  or (piece, place) in closing_marks):
        last = (piece, place + 1) if (piece, place) in closing_marks else last
        place += 1
    while place < len(text) and (piece, place) not in starts \
            and text[place] in _CLOSING_SIGNS_SPACED_AFTER_AND_NOT_BEFORE:
        place += 1
        last = (piece, place)
    return last


def _own_text_of_each_block(typ: str, start: Tuple[int, int], end: Tuple[int, int],
                            nested_blocks: Tuple[NestedBlock, ...], pieces: Tuple[Union[str, LostPassage], ...]
                            ) -> Iterator[Tuple[str, Tuple[Union[str, LostPassage], ...]]]:
    """Yields the type and the text of the block from start to end, with a space for each character of the blocks
    inside it, and the same for each of them"""
    yield typ, tuple(piece if isinstance(piece, LostPassage)
                     else _with_spaces_outside_the_own_text(index, piece, start, end, nested_blocks)
                     for index, piece in enumerate(pieces))
    for nested in nested_blocks:
        yield from _own_text_of_each_block(nested.typ, (nested.first_piece, nested.start),
                                           (nested.last_piece, nested.end), nested.nested_blocks, pieces)


def _with_spaces_outside_the_own_text(index: int, text: str, start: Tuple[int, int], end: Tuple[int, int],
                                      nested_blocks: Tuple[NestedBlock, ...]) -> str:
    characters = list(text)
    for (first_piece, first_place), (last_piece, last_place) in (
            ((0, 0), start), (end, (index + 1, 0)),
            *(((nested.first_piece, nested.start), (nested.last_piece, nested.end)) for nested in nested_blocks)):
        if first_piece <= index <= last_piece:
            from_place = first_place if index == first_piece else 0
            to_place = last_place if index == last_piece else len(text)
            characters[from_place:to_place] = ' ' * (to_place - from_place)
    return ''.join(characters)


def _in_the_code_switch_of(element: ET.Element, pieces: _InlinePieces, where: str) -> _InlinePieces:
    """Returns the pieces with their text in the element's code-switch, and a Greek code-switch's text in Greek
    script"""
    texts = [piece.text for piece in pieces if isinstance(piece, _MarkedText)]
    read = iter(in_greek_script(texts, where) if _is_greek(element) else texts)
    return [piece._replace(text=next(read), code_switch_element=element)
            if isinstance(piece, _MarkedText) else piece for piece in pieces]


def _is_greek(element: ET.Element) -> bool:
    return _LANGUAGE_CODES_BY_XML_LANG.get(element.get(_XML_LANG, '')) == 'grc'


def _code_switches(ranges: Tuple[_MarkedRange, ...]) -> Tuple[CodeSwitch, ...]:
    """Returns each element's code-switch, from the start of its first range to the end of its last"""
    return tuple(CodeSwitch(_LANGUAGE_CODES_BY_XML_LANG[cast(str, first.marking.get(_XML_LANG))],
                            first.piece, first.start, last.piece, last.end)
                 for first, last in _first_and_last_ranges_of_each_element(ranges))


def _first_and_last_ranges_of_each_element(ranges: Tuple[_MarkedRange, ...]
                                           ) -> List[Tuple[_MarkedRange, _MarkedRange]]:
    ranges_by_element: Dict[int, List[_MarkedRange]] = {}
    for marked_range in ranges:
        ranges_by_element.setdefault(id(marked_range.marking), []).append(marked_range)
    return [(ranges_of_one[0], ranges_of_one[-1]) for ranges_of_one in ranges_by_element.values()]


def _source_of_a_citation(citation: ET.Element) -> str:
    """Returns the text of the <cit>'s <bibl>, with its spaces collapsed, or nothing where it has none"""
    source = citation.find(f'{_TEI}bibl')
    return ' '.join(''.join(source.itertext()).split()) if source is not None else ''


def _with_a_space_between(pieces_of_each: Iterable[_InlinePieces]) -> _InlinePieces:
    return [piece for position, pieces in enumerate(pieces_of_each)
            for piece in ([_MarkedText(' ')] if position else []) + pieces]


def _with_a_space_between_the_blocks_that_touch(pieces: _InlinePieces) -> _InlinePieces:
    spaced: _InlinePieces = []
    follows_a_block_s_end = False
    for piece in pieces:
        if isinstance(piece, _EdgeOfANestedBlock):
            spaced += [_MarkedText(' ')] if piece.starts and follows_a_block_s_end else []
            follows_a_block_s_end = not piece.starts
        elif isinstance(piece, LostPassage) or isinstance(piece, _MarkedText) and piece.text:
            follows_a_block_s_end = False
        spaced.append(piece)
    return spaced


class _CharacterOfAText(NamedTuple):
    text: str
    place: int


def _first_printed_line_s_hyphen(pieces: Tuple[Union[str, LostPassage], ...],
                                 code_switches: Tuple[CodeSwitch, ...], typ: str) -> _CharacterOfAText | None:
    pattern = _PRINTED_LINE_S_HYPHEN_BY_BLOCK_TYPE.get(typ)
    return None if pattern is None else next(
        (_CharacterOfAText(piece, hyphen.start()) for index, piece in enumerate(pieces) if isinstance(piece, str)
         for hyphen in pattern.finditer(piece) if _is_latin(index, hyphen.start(), code_switches)), None)


def _first_combining_mark(pieces: Tuple[Union[str, LostPassage], ...],
                          code_switches: Tuple[CodeSwitch, ...]) -> _CharacterOfAText | None:
    return next((_CharacterOfAText(piece, place) for index, piece in enumerate(pieces) if isinstance(piece, str)
                 for place, character in enumerate(piece)
                 if unicodedata.category(character).startswith('M') and _is_latin(index, place, code_switches)), None)


def _is_latin(piece: int, place: int, code_switches: Tuple[CodeSwitch, ...]) -> bool:
    return _code_switch_at(piece, place, code_switches) is None


def _code_switch_at(piece: int, place: int, code_switches: Tuple[CodeSwitch, ...]) -> CodeSwitch | None:
    return next((code_switch for code_switch in code_switches
                 if (code_switch.first_piece, code_switch.start) <= (piece, place)
                 < (code_switch.last_piece, code_switch.end)), None)


def _is_in_greek(piece: int, place: int, code_switches: Tuple[CodeSwitch, ...]) -> bool:
    code_switch = _code_switch_at(piece, place, code_switches)
    return code_switch is not None and code_switch.language == 'grc'


def _first_character_in_greek(pieces: Tuple[Union[str, LostPassage], ...],
                              code_switches: Tuple[CodeSwitch, ...],
                              is_one: Callable[[str], bool]) -> _CharacterOfAText | None:
    return next((_CharacterOfAText(piece, place) for index, piece in enumerate(pieces) if isinstance(piece, str)
                 for place, character in enumerate(piece)
                 if is_one(character) and _is_in_greek(index, place, code_switches)), None)


def _first_greek_letter_outside_greek(pieces: Tuple[Union[str, LostPassage], ...],
                                      code_switches: Tuple[CodeSwitch, ...]) -> _CharacterOfAText | None:
    # A block of a division in another language has no code-switch of its own, so a Greek letter in it is outside
    # Greek: right for a division in Punic, and one in Greek raises earlier. A quotation in Greek that a division reads
    # through holds its blocks in its code-switch
    return next((_CharacterOfAText(piece, place) for index, piece in enumerate(pieces) if isinstance(piece, str)
                 for place, character in enumerate(piece)
                 if _is_a_greek_letter(character) and not _is_in_greek(index, place, code_switches)), None)


def _is_a_greek_letter(character: str) -> bool:
    return character.isalpha() and unicodedata.name(character, '').startswith('GREEK')


def _first_letter_against_a_code_switch(pieces: Tuple[Union[str, LostPassage], ...],
                                        code_switches: Tuple[CodeSwitch, ...]) -> _CharacterOfAText | None:
    """Returns the first letter outside a code-switch that touches the code-switch's first or last letter, notes
    aside"""
    return next((letter for code_switch in code_switches for letter in _letters_against(pieces, code_switch)), None)


def _letters_against(pieces: Tuple[Union[str, LostPassage], ...],
                     code_switch: CodeSwitch) -> Iterator[_CharacterOfAText]:
    first, last = pieces[code_switch.first_piece], pieces[code_switch.last_piece]
    start, end = code_switch.start, code_switch.end
    if start > 0 and first[start - 1].isalpha() and _is_part_of_a_letter(first[start]):
        yield _CharacterOfAText(first, start - 1)
    if end < len(last) and _is_part_of_a_letter(last[end - 1]) and last[end].isalpha():
        yield _CharacterOfAText(last, end)


def _is_part_of_a_letter(character: str) -> bool:
    return character.isalpha() or unicodedata.category(character).startswith('M') or character == _ELISION_SIGN


def _first_correction_against_a_letter(pieces: Tuple[Union[str, LostPassage], ...],
                                       misprints: Tuple[Misprint, ...]) -> _CharacterOfAText | None:
    """Returns the first letter at either end of a misprint's correction that touches a letter outside its <choice>"""
    ends = ((pieces[misprint.piece], place_inside, place_outside) for misprint in misprints
            for place_inside, place_outside in ((misprint.start, misprint.start - 1), (misprint.end - 1, misprint.end)))
    return next((_CharacterOfAText(text, place_inside) for text, place_inside, place_outside in ends
                 if text[place_inside:place_inside + 1].isalpha() and text[place_outside:place_outside + 1].isalpha()),
                None)


def _first_correction_that_changes_nothing(pieces: Tuple[Union[str, LostPassage], ...],
                                           misprints: Tuple[Misprint, ...]) -> _CharacterOfAText | None:
    """Returns the first character of the first correction with the same words as the misprint beside it"""
    corrections = ((misprint, pieces[misprint.piece]) for misprint in misprints)
    return next((_CharacterOfAText(text, misprint.start) for misprint, text in corrections
                 if text[misprint.start:misprint.end].split() == misprint.text.split()), None)


def _first_correction_that_only_takes_out_a_bracket(pieces: Tuple[Union[str, LostPassage], ...],
                                                    misprints: Tuple[Misprint, ...],
                                                    marks: Tuple[EditorialMark, ...]) -> _CharacterOfAText | None:
    """Returns the first character of the first correction that only takes square brackets out of its misprint, outside
    the block's deletions"""
    # The print's square brackets mark a deletion, so a correction inside a <del> keeps it
    deletions = tuple(mark for mark in marks if mark.kind == 'deletion')
    corrections = ((misprint, pieces[misprint.piece]) for misprint in misprints)
    return next((_CharacterOfAText(text, misprint.start) for misprint, text in corrections
                 if _is_the_misprint_without_its_square_brackets(text[misprint.start:misprint.end], misprint.text)
                 and not any(_holds(deletion, misprint) for deletion in deletions)), None)


def _is_the_misprint_without_its_square_brackets(correction: str, misprint: str) -> bool:
    without_brackets = misprint.translate(_SQUARE_BRACKETS_TAKEN_OUT)
    return without_brackets != misprint and without_brackets.split() == correction.split()


def _holds(deletion: EditorialMark, misprint: Misprint) -> bool:
    return deletion.piece == misprint.piece and deletion.start <= misprint.start and misprint.end <= deletion.end


def _first_closing_sign_before_a_letter(pieces: Tuple[Union[str, LostPassage], ...]) -> _CharacterOfAText | None:
    return next((_CharacterOfAText(piece, sign.start()) for piece in pieces if isinstance(piece, str)
                 for sign in _CLOSING_SIGN_BEFORE_A_LETTER.finditer(piece)), None)


class _RenditionAgainstItsKind(NamedTuple):
    kind: str
    first_letter: _CharacterOfAText


def _first_rendition_against_another_of_its_kind_inside_a_word(
        pieces: Tuple[Union[str, LostPassage], ...],
        renditions: Tuple[Rendition, ...]) -> _RenditionAgainstItsKind | None:
    """Returns the first rendition whose first letter follows the last letter of another rendition of its kind, with
    nothing between them"""
    return next((_RenditionAgainstItsKind(rendition.kind, _CharacterOfAText(piece, rendition.start))
                 for index, piece in enumerate(pieces) if isinstance(piece, str)
                 for rendition in renditions if rendition.piece == index
                 and any((other.kind, other.piece, other.end) == (rendition.kind, index, rendition.start)
                         for other in renditions)
                 and piece[rendition.start - 1].isalpha() and piece[rendition.start].isalpha()), None)


def _first_roman_numeral_character(pieces: Tuple[Union[str, LostPassage], ...]) -> _CharacterOfAText | None:
    return next((_CharacterOfAText(piece, place) for piece in pieces if isinstance(piece, str)
                 for place, character in enumerate(piece) if _is_a_roman_numeral_character(character)), None)


def _first_overline_that_touches_a_bar(pieces: Tuple[Union[str, LostPassage], ...],
                                       renditions: Tuple[Rendition, ...]) -> _CharacterOfAText | None:
    return next((_CharacterOfAText(piece, rendition.start)
                 for index, piece in enumerate(pieces) if isinstance(piece, str)
                 for rendition in renditions if (rendition.kind, rendition.piece) == ('overline', index)
                 and _touches_a_bar(piece, rendition.start, rendition.end)), None)


def _touches_a_bar(text: str, start: int, end: int) -> bool:
    return _FRAME_BAR in (text[start - 1:start], text[end:end + 1])


def _words_around(character: _CharacterOfAText) -> str:
    """Returns the word that holds the character, with the word before it and the word after it"""
    before = cast(re.Match[str], re.search(r'(?:\S+\s+)?\S*\Z', character.text[:character.place])).group()
    after = cast(re.Match[str], re.match(r'\S*(?:\s+\S+)?', character.text[character.place + 1:])).group()
    return _with_single_spaces_inside_and_none_around(before + character.text[character.place] + after)


def _whole_deletion(element: ET.Element) -> ET.Element | None:
    """Returns the <del> that holds all of the element's text, if one does"""
    children = list(element)
    whole = (len(children) == 1 and _tag(children[0]) == 'del' and not (element.text or '').strip()
             and not (children[0].tail or '').strip())
    return children[0] if whole else None


def _inline(element: ET.Element, where: str, tags: Tuple[str, ...], chains: _QuotationChains,
            in_a_code_switch: bool) -> _InlinePieces:
    """Returns the element's text, with its lost passages, its notes and its milestones where they are, the elements
    that mark its parts and the code-switches that hold them. Raises on any element that isn't one of tags, on
    typography whose rend isn't read, and on an element in a language that isn't read yet.
    A line break separates two words, a page break joins the text around it, an abbreviation is read as printed,
    without its expansion, and so is a word without the regularized spelling beside it, a misprint is read as its
    correction, and a quotation has the places of the marks that open and close its chain."""
    pieces: _InlinePieces = [_MarkedText(element.text or '')]
    is_a_paragraph_s_text = tags == _INLINE_TAGS_OF_A_PARAGRAPH
    for child in element:
        tag = _tag(child)
        is_a_paragraph_s_opener = _is_an_opener(child) and is_a_paragraph_s_text
        is_a_paragraph_s_opener_or_greeting = (is_a_paragraph_s_opener
                                               or _is_a_greeting(child) and _is_an_opener(element))
        is_a_paragraph_s_speaker_s_label = is_a_paragraph_s_text and _is_a_speaker_s_label(child, element)
        if tag not in tags and not is_a_paragraph_s_opener_or_greeting \
                or tag in _LABEL_TAGS and not _is_a_label_of_another_numbering(child) \
                and not is_a_paragraph_s_opener_or_greeting and not is_a_paragraph_s_speaker_s_label \
                or tag in _CODE_SWITCH_FOREIGN_TAGS and child.get(_XML_LANG) not in _LANGUAGE_CODES_BY_XML_LANG \
                or _is_a_verse_outside_its_holders(child, element) \
                or _is_a_paragraph_outside_a_quotation(child, element):
            raise _not_read(child, where, 'there')
        if _is_in_a_language_not_read(child) and tag not in _READ_IN_ANY_LANGUAGE_TAGS:
            raise _in_a_language_not_read(child, where)
        if tag in _TYPOGRAPHY_TAGS and child.get('rend') not in _TYPOGRAPHY_RENDS_READ:
            *rends, last = _TYPOGRAPHY_RENDS_READ
            raise ValueError(f"{where} holds <{tag} rend=\"{child.get('rend', '')}\">, but only {', '.join(rends)} "
                             f"and {last} typography is read there.")
        if _is_a_source_with_text(child) and _tag(element) not in _CITATION_TAGS:
            raise _source_with_text_outside_a_citation(where)
        if tag == 'num' and not set(_rend_words(child)) <= set(_NUMERAL_REND_WORDS_READ):
            raise ValueError(f"{where} holds <num rend=\"{child.get('rend')}\">, but only "
                             f"{' and '.join(_NUMERAL_REND_WORDS_READ)} are read in a numeral's rend.")
        _raise_on_a_rend_word_not_read(child, where)
        is_a_code_switch = _language_of_a_code_switch(child, in_a_code_switch, where) is not None
        read_in_a_code_switch = in_a_code_switch or is_a_code_switch
        is_rendered = _rendition_of(child) is not None or bool(_renditions_read_as_text_of(child))
        read: _InlinePieces
        if is_a_paragraph_s_speaker_s_label:
            read = [_SpeakersLabel([_marked_by(piece, child)
                                    for piece in _inline(child, where, _INLINE_TAGS, chains, read_in_a_code_switch)],
                                   element)]
        elif tag in _READ_AS_TEXT_TAGS or is_a_paragraph_s_opener_or_greeting:
            marking_tags = _READ_AS_MARKED_TEXT_IN_A_CODE_SWITCH_TAGS if read_in_a_code_switch \
                else _READ_AS_MARKED_TEXT_TAGS
            is_a_numeral = tag == 'num' and not read_in_a_code_switch
            read = [_marked_by(read_piece, child) if tag in marking_tags or is_rendered else read_piece
                    for piece in _inline(child, where, tags, chains, read_in_a_code_switch)
                    for read_piece in (_numeral_s_characters_read(piece) if is_a_numeral else [piece])]
            text_read = ''.join(piece.text for piece in read if isinstance(piece, _MarkedText))
            if tag in _TYPOGRAPHY_TAGS and _rendition_of(child) in _RENDITIONS_OF_A_NUMERAL \
                    and not _NUMERAL_S_LETTERS.fullmatch(text_read):
                raise ValueError(f"{where} holds <{tag} rend=\"{child.get('rend')}\"> around {text_read!r}, but only "
                                 f"a numeral's letters are read under an overline or in a box.")
            if _is_indented(child):
                read = _indented(read, f"{where} > {tag}", is_in_a_paragraph_s_text=is_a_paragraph_s_text)
            if is_a_paragraph_s_opener:
                read.append(_MarkedText('', ends_an_opener=True))
        elif tag in _QUOTATION_TAGS:
            read = [_marked_by(piece, child) if is_rendered else piece
                    for piece in _quoted(child, where, tags, chains, read_in_a_code_switch)]
        elif tag == 'choice':
            reading = _reading_in_the_text_of(child, where)
            tags_read_in_the_reading = _READ_IN_A_CORRECTION_BESIDE_ITS_MISPRINT_TAGS if _tag(reading) == 'corr' else ()
            read = [_marked_by(piece, child)
                    for piece in _inline(reading, where, tags_read_in_the_reading, chains, read_in_a_code_switch)]
        elif tag == 'abbr':
            # TODO(whothefluff): Amphitruo, Curculio and Menaechmi put the <expan> inside its <abbr>, where TEI has the
            #  two side by side in a <choice>. Read as a <choice> until their editions are fixed
            if child.find(f'{_TEI}expan') is None:
                raise ValueError(f"{where} holds an <abbr> without an <expan>, which isn't read there.")
            read = [_marked_by(piece, child)
                    for piece in _inline(child, where, _LEFT_OUT_OF_AN_ABBREVIATION_TAGS, chains,
                                         read_in_a_code_switch)]
        elif tag in _CITATION_TAGS:
            read = [_marked_by(piece, child) for piece in _inline(child, where, tags, chains, read_in_a_code_switch)]
        elif tag in _SOURCE_TAGS and _tag(element) in _CITATION_TAGS:
            read = []
        elif tag in _SOURCE_TAGS:
            read = [_MarkedText('', source_of_the_words_after=child.get('n'))]
        elif tag in _BLOCK_INSIDE_A_PARAGRAPH_TYPES_BY_TAG:
            read = _inline_of_a_block_inside_a_paragraph(child, where, chains, read_in_a_code_switch)
        elif tag == 'lb':
            read = [_MarkedText(' '), _MarkedText('', milestone_after=_kept_milestone_of_a_line_break(child, where))]
        elif tag == 'milestone':
            read = [_MarkedText('', milestone_after=_kept_milestone(child, where))]
        elif tag == 'gap':
            read = [_lost_passage(child, where)]
        elif tag == 'note':
            read = [_InlineNote(_note_text(child, where), _lemma(child, where),
                                _shapes_to_check_against_the_page(child))]
        else:
            read = []
        pieces.extend(_in_the_code_switch_of(child, read, where) if is_a_code_switch else read)
        pieces.append(_MarkedText(child.tail or ''))
    return pieces


def _has_a_latin_letter(element: ET.Element) -> bool:
    """Whether the element's text outside its notes has a letter of the Latin script"""
    return any(character.isalpha() and unicodedata.name(character, '').startswith('LATIN')
               for text in _texts_outside_notes(element) for character in text)


def _texts_outside_notes(element: ET.Element) -> Iterator[str]:
    yield element.text or ''
    for child in element:
        if _tag(child) != 'note':
            yield from _texts_outside_notes(child)
        yield child.tail or ''


def _raise_on_a_rend_word_not_read(element: ET.Element, where: str):
    words_read = _REND_WORDS_READ_BY_TAG.get(_tag(element))
    if words_read is not None and not set(_rend_words(element)) <= set(words_read):
        *words, last = words_read
        raise ValueError(f"{where} holds <{_tag(element)} rend=\"{element.get('rend')}\">, but only {', '.join(words)} "
                         f"and {last} are read in the rend of a <{_tag(element)}>.")


def _is_indented(element: ET.Element) -> bool:
    return _tag(element) in _INDENTED_TAGS and any(word in _INDENT_REND_WORDS for word in _rend_words(element))


def _indented(pieces: _InlinePieces, where: str, is_in_a_paragraph_s_text: bool) -> _InlinePieces:
    """Returns the pieces of an indented quote between the edges of its indent, and between those of a paragraph where
    it holds text and no block"""
    if not is_in_a_paragraph_s_text:
        raise ValueError(f"{where} is indented inside a verse or a title, which isn't read there.")
    holds_a_block = any(isinstance(piece, _EdgeOfANestedBlock) for piece in pieces)
    if not holds_a_block and not any(isinstance(piece, LostPassage) or isinstance(piece, _MarkedText)
                                     and piece.text.strip() for piece in pieces):
        raise ValueError(f"{where} has no text.")
    paragraph = pieces if holds_a_block \
        else [_EdgeOfANestedBlock('PARA', starts=True), *pieces, _EdgeOfANestedBlock('PARA', starts=False)]
    return [_EdgeOfAnIndent(starts=True), *paragraph, _EdgeOfAnIndent(starts=False)]


def _is_a_verse_outside_its_holders(element: ET.Element, holder: ET.Element) -> bool:
    return _tag(element) in ('l', 'lg') and _tag(holder) not in _HOLDERS_OF_A_VERSE_INSIDE_A_PARAGRAPH_TAGS


def _is_a_paragraph_outside_a_quotation(element: ET.Element, holder: ET.Element) -> bool:
    return _tag(element) == 'p' and _tag(holder) not in _HOLDERS_OF_A_PARAGRAPH_INSIDE_A_PARAGRAPH_TAGS


def _is_a_source_with_text(element: ET.Element) -> bool:
    return _tag(element) in _SOURCE_TAGS and bool(''.join(element.itertext()).strip())


def _source_with_text_outside_a_citation(where: str) -> ValueError:
    """Returns the error for a <bibl> with text outside a <cit>, whose source no element ties to its words"""
    return ValueError(f"{where} holds a <bibl> with text outside a <cit>, which isn't read, since only a <cit> ties a "
                      f"source to its words.")


def _lost_passage(gap: ET.Element, where: str) -> LostPassage:
    reason = _LOST_PASSAGE_REASONS_BY_GAP_REASON.get(gap.get('reason', ''))
    if reason is None:
        *reasons, last = _LOST_PASSAGE_REASONS_BY_GAP_REASON
        raise ValueError(f"{where} has a gap whose reason isn't {', '.join(reasons)} or {last}.")
    return LostPassage(reason)


def _is_a_label_of_another_numbering(label: ET.Element) -> bool:
    return (label.get('type') or '').startswith('alt_') or label.get('place') == 'margin'


def _is_an_opener(element: ET.Element) -> bool:
    return _tag(element) in _LABEL_TAGS and 'opener' in (element.get('rend'), element.get('type'), element.get('n'))


def _is_a_greeting(element: ET.Element) -> bool:
    return _tag(element) in _SEGMENT_TAGS and 'salute' in (element.get('rend'), element.get('type'))


def _is_a_dateline(element: ET.Element) -> bool:
    return _tag(element) in _SEGMENT_TAGS and 'dateline' in (element.get('rend'), element.get('type'))


def _is_a_section_segment(element: ET.Element) -> bool:
    return _tag(element) in _SEGMENT_TAGS and element.get('type') == 'section'


def _is_a_speaker_s_label(element: ET.Element, holder: ET.Element) -> bool:
    """A label of type speaker, or one that starts a <said> that names its speaker"""
    return _tag(element) in _LABEL_TAGS and (
            element.get('type') == 'speaker'
            or _is_a_said_that_names_the_speaker(holder) and element is holder[0] and not (holder.text or '').strip())


def _is_a_said_that_names_the_speaker(element: ET.Element) -> bool:
    return _tag(element) == 'said' and bool(element.get('who'))


def _starts_with_a_speaker_s_label(element: ET.Element) -> bool:
    return len(element) > 0 and _is_a_speaker_s_label(element[0], element) and not (element.text or '').strip()


def _is_a_quotation_in_marks(element: ET.Element) -> bool:
    """A <q>, or a <said> that doesn't name its speaker: a speaker's words have no marks"""
    return _tag(element) in _QUOTATION_TAGS and not _is_a_said_that_names_the_speaker(element)


def _not_read(element: ET.Element, where: str, place: str) -> ValueError:
    """Returns the error for an element that isn't read in the place given, which names the edition's fix for a label
    without a type: code can't tell its heading from a number"""
    if _tag(element) in _LABEL_TAGS and element.get('type') is None and not _is_a_label_of_another_numbering(element):
        return ValueError(f"{where} holds a <label> without a type, which the edition should give one, or the element "
                          f"that it stands for.")
    return ValueError(f"{where} holds <{_tag(element)}>, which isn't read {place}.")


def _quoted(element: ET.Element, where: str, tags: Tuple[str, ...], chains: _QuotationChains,
            in_a_code_switch: bool) -> _InlinePieces:
    """Returns the quotation's text between the places of its chain's marks, where it opens or closes the chain.
    Raises on a merge with no chain to continue, and on a said with no label first of another speaker than the last"""
    if id(element) in chains.continuing_nothing:
        raise ValueError(f"{where} holds a <{_tag(element)} rend=\"{element.get('rend')}\"> that continues no "
                         f"quotation before it, which isn't read there.")
    # Read first: a label after a milestone or text raises as itself, not as a said with no label first
    text = _inline(element, where, tags, chains, in_a_code_switch)
    if _is_a_said_that_names_the_speaker(element) and not _starts_with_a_speaker_s_label(element):
        last_speaker = chains.last_speaker_before[id(element)]
        if last_speaker != element.get('who'):
            raise _said_with_no_label_first_of_another_speaker(element, last_speaker, where)
    opening_mark = _QuotationMarkToAdd(opens=True, pair_by_rend=chains.opening.get(id(element)))
    closing_mark = _QuotationMarkToAdd(opens=False, pair_by_rend=None)
    opening = [_MarkedText(_OPENING_MARK_PLACEHOLDER, holds_the_place_of=opening_mark)] \
        if id(element) in chains.opening else []
    closing = [_MarkedText(_CLOSING_MARK_PLACEHOLDER, holds_the_place_of=closing_mark)] \
        if id(element) in chains.closing else []
    return [*opening, *text, *closing]


def _said_with_no_label_first_of_another_speaker(said: ET.Element, last_speaker: str | None,
                                                 where: str) -> ValueError:
    """Returns the error for a said with a who and no label first after another speaker's said or none: the who gets
    no row, so the said's words would go under the last speech's title unseen"""
    after = f"after a <said who=\"{last_speaker}\">" if last_speaker is not None \
        else "with no <said> with a who before it"
    return ValueError(f"{where} holds a <said who=\"{said.get('who')}\"> that doesn't start with a label, {after}, "
                      f"but only the last speaker's words are read without one.")


def _marked_by(piece: _InlinePiece, element: ET.Element) -> _InlinePiece:
    """Returns the text with the element among those that mark it, or the lost passage or note as it is"""
    return piece._replace(marking=piece.marking + (element,)) if isinstance(piece, _MarkedText) else piece


def _rendition_of(element: ET.Element) -> str | None:
    """Returns the dataset's name for the rendition that a word of the element's rend gives its letters"""
    words = _rend_words(element) if _tag(element) in _TAGS_RENDERED_BY_THEIR_REND else []
    return next((_RENDITIONS_BY_REND[word] for word in words if word in _RENDITIONS_BY_REND), None)


def _renditions_read_as_text_of(element: ET.Element) -> List[str]:
    words = _rend_words(element) if _tag(element) in _TAGS_RENDERED_BY_THEIR_REND else []
    return [word for word in words if word in _TYPOGRAPHY_RENDS_READ_AS_TEXT]


def _rend_words(element: ET.Element) -> Sequence[str]:
    return (element.get('rend') or '').replace(';', ' ').split()


class _RenderedCharacter(NamedTuple):
    character: str
    rendition: str | None


def _numeral_s_characters_read(piece: _InlinePiece) -> _InlinePieces:
    """Returns a numeral's text with Unicode's Roman numeral characters read as their letters, and with the overlines
    and the frames that the edition types as characters read as the renditions of the letters under them"""
    if not isinstance(piece, _MarkedText):
        return [piece]
    text = ''.join(unicodedata.normalize('NFKC', character) if _is_a_roman_numeral_character(character)
                   else character for character in piece.text)
    return [_numeral_s_piece_of_one_rendition(piece, rendition, run)
            for rendition, run in itertools.groupby(_rendered_characters(text), key=lambda each: each.rendition)]


def _numeral_s_piece_of_one_rendition(piece: _MarkedText, rendition: str | None,
                                      run: Iterable[_RenderedCharacter]) -> _InlinePiece:
    return piece._replace(text=''.join(each.character for each in run), rendition_typed_with_characters=rendition)


def _is_a_roman_numeral_character(character: str) -> bool:
    return 'ROMAN NUMERAL' in unicodedata.name(character, '')


def _rendered_characters(numeral: str) -> List[_RenderedCharacter]:
    """Returns a numeral's characters, each with the rendition that the characters typed around it give, which leave
    the text: an overline after a letter, and two bars around all of them for a box, with the overlines for its top"""
    frame = _FRAMED_NUMERAL.fullmatch(numeral)
    framed = frame.group(1) if frame is not None else numeral
    overlined = [_RenderedCharacter(character, 'overline' if _is_overlined(framed, place) else None)
                 for place, character in enumerate(framed) if not _is_an_overline_after_a_letter(framed, place)]
    return [character._replace(rendition='box') for character in overlined] if frame is not None else overlined


def _is_overlined(text: str, place: int) -> bool:
    return text[place + 1:place + 2] == _COMBINING_OVERLINE


def _is_an_overline_after_a_letter(text: str, place: int) -> bool:
    return text[place] == _COMBINING_OVERLINE and text[place - 1:place].isalpha()


def _reading_in_the_text_of(choice: ET.Element, where: str) -> ET.Element:
    """Returns the reading of a <choice> that is the text: the <abbr> beside its <expan>, the <orig> beside its <reg>,
    or the <corr> beside its <sic>. Raises on any other <choice>"""
    readings = tuple(sorted(_tag(reading) for reading in _children(choice, where)))
    if readings not in _READING_IN_THE_TEXT_BY_CHOICE:
        raise ValueError(f"{where} holds a <choice> of {' and '.join(f'<{tag}>' for tag in readings)}, which isn't "
                         f"read there.")
    return cast(ET.Element, choice.find(f'{_TEI}{_READING_IN_THE_TEXT_BY_CHOICE[readings]}'))


def _kept_readings(joined: _JoinedText, tag: str) -> Iterator[Tuple[str, int, int, int]]:
    """Yields the text of each <expan>, <reg> or <sic>, whichever the tag is, that a <choice> has beside the reading
    in the text, or that an <abbr> holds, with its spaces collapsed, and the piece and the range of characters of
    the reading in the text"""
    for marking, piece, start, end in joined.marked_ranges:
        reading = marking.find(f'{_TEI}{tag}') if _tag(marking) in ('choice', 'abbr') else None
        if reading is not None:
            yield ' '.join(''.join(reading.itertext()).split()), piece, start, end


def _joined(inline_pieces: _InlinePieces) -> _JoinedText:
    joined: List[Union[str, LostPassage]] = []
    ranges_by_element_id_and_piece: Dict[Tuple[int, int], Tuple[ET.Element, int, int]] = {}
    ranges_by_code_switch_id_and_piece: Dict[Tuple[int, int], Tuple[ET.Element, int, int]] = {}
    notes: List[Note] = []
    texts_and_shapes_of_notes_to_check_against_the_page: List[Tuple[str, Tuple[str, ...]]] = []
    added_quotation_marks: List[AddedQuotationMark] = []
    renditions_typed_with_characters: List[Rendition] = []
    sources_of_the_words_after: List[SourceOfTheWordsAfter] = []
    edges_of_nested_blocks: List[_PlacedEdgeOfANestedBlock] = []
    edges_of_indents: List[_PlacedEdgeOfAnIndent] = []
    ends_of_openers: List[EndOfAnOpener] = []
    milestones: List[MilestoneInABlock] = []
    for position, inline_piece in enumerate(inline_pieces):
        last = joined[-1] if joined else None
        if isinstance(inline_piece, _InlineNote):
            text_before = last if isinstance(last, str) else ''
            notes.append(_note(inline_piece, text_before, len(joined) - 1))
            text_after = _text_joined_after(inline_pieces, position)
            stands_between_two_letters = text_before[-1:].isalpha() and text_after[:1].isalpha()
            shapes = (*inline_piece.shapes_to_check_against_the_page,
                      *(('between two letters',) if stands_between_two_letters else ()))
            if shapes:
                texts_and_shapes_of_notes_to_check_against_the_page.append((inline_piece.text, shapes))
        elif isinstance(inline_piece, LostPassage):
            joined.append(inline_piece)
        elif isinstance(inline_piece, _EdgeOfANestedBlock):
            edges_of_nested_blocks.append(_PlacedEdgeOfANestedBlock(
                inline_piece.typ, inline_piece.starts, *_place_of_an_edge(joined, inline_piece.starts), len(notes)))
        elif isinstance(inline_piece, _EdgeOfAnIndent):
            edges_of_indents.append(_PlacedEdgeOfAnIndent(inline_piece.starts,
                                                          *_place_of_an_edge(joined, inline_piece.starts)))
        elif isinstance(inline_piece, _MarkedText) and inline_piece.text and isinstance(last, str):
            joined[-1] = last + inline_piece.text
        elif isinstance(inline_piece, _MarkedText) and inline_piece.text:
            joined.append(inline_piece.text)
        source_of_the_words_after = inline_piece.source_of_the_words_after \
            if isinstance(inline_piece, _MarkedText) else None
        if source_of_the_words_after is not None:
            piece, place = (len(joined) - 1, len(last)) if isinstance(last, str) else (len(joined), 0)
            sources_of_the_words_after.append(SourceOfTheWordsAfter(source_of_the_words_after, piece, place))
        if isinstance(inline_piece, _MarkedText) and inline_piece.ends_an_opener:
            ends_of_openers.append(EndOfAnOpener(*_place_of_an_edge(joined, starts=True)))
        milestone = inline_piece.milestone_after if isinstance(inline_piece, _MarkedText) else None
        if milestone is not None:
            milestones.append(MilestoneInABlock(milestone.unit, milestone.n, *_place_of_an_edge(joined, starts=True)))
        if isinstance(inline_piece, _MarkedText) and inline_piece.text:
            index, end = len(joined) - 1, len(cast(str, joined[-1]))
            for element in inline_piece.marking:
                _extend_the_range(ranges_by_element_id_and_piece, element, index, end - len(inline_piece.text), end)
            code_switch = inline_piece.code_switch_element
            if code_switch is not None:
                _extend_the_range(ranges_by_code_switch_id_and_piece, code_switch, index,
                                  end - len(inline_piece.text), end)
            quotation_mark_to_add = inline_piece.holds_the_place_of
            if quotation_mark_to_add is not None:
                added_quotation_marks.append(AddedQuotationMark(
                    quotation_mark_to_add.opens, quotation_mark_to_add.pair_by_rend, index, end - 1, end))
            rendition = inline_piece.rendition_typed_with_characters
            if rendition is not None:
                renditions_typed_with_characters.append(
                    Rendition(rendition, index, end - len(inline_piece.text), end))
    return _JoinedText(tuple(joined), _ranges(ranges_by_element_id_and_piece), tuple(notes),
                       tuple(added_quotation_marks), tuple(texts_and_shapes_of_notes_to_check_against_the_page),
                       _ranges(ranges_by_code_switch_id_and_piece), tuple(renditions_typed_with_characters),
                       tuple(sources_of_the_words_after), tuple(edges_of_nested_blocks), tuple(edges_of_indents),
                       tuple(ends_of_openers), tuple(milestones))


def _place_of_an_edge(joined: List[Union[str, LostPassage]], starts: bool) -> Tuple[int, int]:
    """Returns the place right after the text joined so far, where a lost passage's place is its piece's start"""
    last = joined[-1] if joined else None
    if isinstance(last, str):
        return len(joined) - 1, len(last)
    return (len(joined), 0) if starts else (len(joined) - 1, 1)


def _extend_the_range(ranges_by_element_id_and_piece: Dict[Tuple[int, int], Tuple[ET.Element, int, int]],
                      element: ET.Element, index: int, start: int, end: int):
    """Extends the element's range in the piece to end, or starts a range from start to end if the element has none
    there"""
    first = ranges_by_element_id_and_piece.get((id(element), index), (element, start, end))[1]
    ranges_by_element_id_and_piece[(id(element), index)] = (element, first, end)


def _ranges(ranges_by_element_id_and_piece: Dict[Tuple[int, int], Tuple[ET.Element, int, int]]
            ) -> Tuple[_MarkedRange, ...]:
    return tuple(_MarkedRange(element, index, start, end)
                 for (_, index), (element, start, end) in ranges_by_element_id_and_piece.items())


def _text_joined_after(inline_pieces: _InlinePieces, position: int) -> str:
    """Returns the first text after the piece at the position, which the walker joins to the text before it, or nothing
    where a lost passage comes first"""
    following = next((piece for piece in inline_pieces[position + 1:]
                      if isinstance(piece, LostPassage) or isinstance(piece, _MarkedText) and piece.text), None)
    return following.text if isinstance(following, _MarkedText) else ''


def _lemma(note: ET.Element, where: str) -> str | None:
    """Returns the words of the text that the note is about, as its <lem> or <w type="lemma"> repeats them. Raises on a
    note with more than one"""
    lemmas = [*note.iterfind(f'.//{_TEI}app/{_TEI}lem'), *note.iterfind(f'.//{_TEI}w[@type="lemma"]')]
    if len(lemmas) > 1:
        raise ValueError(f"{where} holds a note with {len(lemmas)} lemmas, but only one is read there.")
    return ''.join(_texts_in_greek_script(lemmas[0], where)) if lemmas else None


def _note(note: _InlineNote, text_before: str, piece_index: int) -> Note:
    """Returns the note, with where its lemma matches text_before, when it does. text_before is the block's text before
    the note since its last lost passage, so a lemma that matches only words before that matches nothing"""
    lemma = note.lemma
    match_range = _range_of_last_words_matching_regardless_of_case_and_punctuation(lemma, text_before) \
        if lemma is not None else None
    return Note(note.text, lemma, LemmaMatch(piece_index, *match_range) if match_range is not None else None)


def _range_of_last_words_matching_regardless_of_case_and_punctuation(lemma: str, text: str) -> Tuple[int, int] | None:
    """Returns the range of text over the last words that the lemma matches, where two dots or more (... or . .) split
    the lemma into runs that match in order and share no word"""
    text_words = list(_WORD.finditer(text))
    lowered_text_words = [word.group().lower() for word in text_words]
    lemma_runs = [run for run in (_WORD.findall(stretch.lower()) for stretch in _LEMMA_ELLIPSIS.split(lemma)) if run]
    if not lemma_runs:
        return None
    run_starts: List[int] = []
    next_run_start = len(text_words)
    for run in reversed(lemma_runs):
        run_start = next((index for index in range(next_run_start - len(run), -1, -1)
                          if lowered_text_words[index:index + len(run)] == run), None)
        if run_start is None:
            return None
        run_starts.insert(0, run_start)
        next_run_start = run_start
    return text_words[run_starts[0]].start(), text_words[run_starts[-1] + len(lemma_runs[-1]) - 1].end()


def _shapes_to_check_against_the_page(note: ET.Element) -> Tuple[str, ...]:
    is_marginal = any('marg' in note.get(attribute, '').lower() for attribute in ('n', 'type', 'place'))
    holds_a_verse_or_a_paragraph = note.find(f'.//{_TEI}l') is not None or note.find(f'.//{_TEI}p') is not None
    return tuple(shape for shape, applies in (('marginal', is_marginal),
                                              ('holding a verse or a paragraph', holds_a_verse_or_a_paragraph))
                 if applies)


def _note_text(note: ET.Element, where: str) -> str:
    kept_milestone_inside_the_note = next((milestone for milestone in note.iter(f'{_TEI}milestone')
                                           if _kept_milestone(milestone, where) is not None), None)
    if kept_milestone_inside_the_note is not None:
        unit = kept_milestone_inside_the_note.get('unit')
        raise ValueError(f"{where} holds a note with <milestone unit=\"{unit}\" "
                         f"n=\"{kept_milestone_inside_the_note.get('n')}\">, but a {unit} can't start inside a note.")
    text = ''.join(_texts_in_greek_script(note, where)).strip()
    if not text:
        raise ValueError(f"{where} holds an empty note, which the edition should fill or leave out.")
    return text


def _texts_in_greek_script(element: ET.Element, where: str) -> Iterator[str]:
    """Yields the element's texts in order, with each Greek element's whole text converted to Greek script"""
    if _is_greek(element):
        yield from in_greek_script([''.join(element.itertext())], where)
    else:
        yield element.text or ''
        for child in element:
            yield from _texts_in_greek_script(child, where)
            yield child.tail or ''
