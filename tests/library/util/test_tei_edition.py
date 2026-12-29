import re
# noinspection PyPep8Naming
import xml.etree.ElementTree as ET
from typing import cast

import pytest

from scripts.library.util.tei_edition import (AddedQuotationMark, Citation, Date, Division, EditorialMark,
                                              EndOfAnOpener, Expansion, Indent, LemmaMatch, LostPassage,
                                              MilestoneInABlock, Misprint, NestedBlock, Note,
                                              NoteToCheckAgainstThePage, Numeral, QuotedParts, RegularizedSpelling,
                                              Rendition, CodeSwitch, SourceOfTheWordsAfter, SpeakersName, TextBlock,
                                              WorkTitle, read_edition)

_BOOKS_AND_POEMS = ('book', 'poem')
_POEMS = ('poem',)
_BOOKS_CHAPTERS_AND_SECTIONS = ('book', 'chapter', 'section')
_BOOKS = ('book',)
_CHAPTERS = ('chapter',)
_BOOKS_AND_SECTIONS = ('book', 'section')
_SECTIONS = ('section',)
_BOOKS_LETTERS_AND_SECTIONS = ('book', 'letter', 'section')
_LETTERS = ('letter',)
_SPEECHES_AND_SECTIONS = ('speech', 'section')
_LINES_ONLY = ()


def _edition(body: str) -> ET.Element:
    return ET.fromstring(f'<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body>'
                         f'<div type="edition" xml:lang="lat">{body}</div></body></text></TEI>')


def _book(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="book" n="{n}">{content}</div>'


def _poem(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="poem" n="{n}">{content}</div>'


def _chapter(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="chapter" n="{n}">{content}</div>'


def _section(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="section" n="{n}">{content}</div>'


def _act(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="act" n="{n}">{content}</div>'


def _scene(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="scene" n="{n}">{content}</div>'


def _letter(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="letter" n="{n}">{content}</div>'


def _speech(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="speech" n="{n}">{content}</div>'


def _notes(notes) -> tuple:
    """Returns the notes, each text that covers its whole block as a Note"""
    return tuple(Note(note) if isinstance(note, str) else note for note in notes)


def _verse(n: str | None, reference: str, *pieces, marked_for_deletion=False, notes=(), marks=(), expansions=(),
           added_quotation_marks=(), regularized_spellings=(), notes_to_check_against_the_page=(),
           misprints=(), code_switches=(), renditions=(), milestones=()) -> TextBlock:
    return TextBlock('VERS', n, reference, pieces, marked_for_deletion, _notes(notes), marks, (), expansions,
                     added_quotation_marks, regularized_spellings, notes_to_check_against_the_page, misprints,
                     code_switches, renditions, milestones=milestones)


def _paragraph(reference: str, *pieces, notes=(), marks=(), numerals=(), added_quotation_marks=(),
               notes_to_check_against_the_page=(), misprints=(), code_switches=(), renditions=(),
               work_titles=(), dates=(), citations=(), sources_of_the_words_after=(), nested_blocks=(),
               indents=(), ends_of_openers=(), milestones=()) -> TextBlock:
    return TextBlock('PARA', None, reference, pieces, False, _notes(notes), marks, numerals, (),
                     added_quotation_marks, (), notes_to_check_against_the_page, misprints, code_switches,
                     renditions, work_titles, dates, citations, sources_of_the_words_after, nested_blocks, indents,
                     ends_of_openers, milestones=milestones)


def _title(reference: str, text: str, milestones=()) -> TextBlock:
    return TextBlock('TITL', None, reference, (text,), False, (), milestones=milestones)


def test_books_poems_titles_verses_and_paragraphs_get_the_references_of_the_divisions_that_the_edition_cites():
    edition = _edition(_book('1', '<head>Liber Primus</head>'
                                  + _poem('prologus', '<head>PROLOGUS</head><l n="1">Aesopus auctor.</l>')
                                  + _poem('2', '<head>Lupus et agnus.</head><p>Fabula docet.</p>'
                                               '<l n="1">Ad rivum.</l>')))

    assert read_edition(edition, _BOOKS_AND_POEMS, {'prologus': 'PROL'}, {}) == (
        Division('BOOK', '1', (
            _title('1', 'Liber Primus'),
            Division('PROL', 'prologus', (_title('1.prologus', 'PROLOGUS'),
                                          _verse('1', '1.prologus.1', 'Aesopus auctor.')), ()),
            Division('POEM', '2', (_title('1.2', 'Lupus et agnus.'),
                                   TextBlock('PARA', None, '1.2', ('Fabula docet.',), False, ()),
                                   _verse('1', '1.2.1', 'Ad rivum.')), ())), ()),)


def test_a_work_without_books_has_its_poems_at_the_top():
    edition = _edition(_poem('1', '<head>ECLOGA I.</head><l n="1">Tityre, tu</l>')
                       + _poem('2', '<l n="1">Formosum</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_title('1', 'ECLOGA I.'), _verse('1', '1.1', 'Tityre, tu')), ()),
        Division('POEM', '2', (_verse('1', '2.1', 'Formosum'),), ()))


def test_books_that_the_edition_doesnt_cite_are_left_out_of_the_references_and_keep_their_edition_label():
    edition = _edition(_book('lyrics', _poem('14a', '<l n="1">Si qui forte</l><l n="3ff">lectores</l>')))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('BOOK', 'lyrics', (
            Division('POEM', '14a', (_verse('1', '14a.1', 'Si qui forte'), _verse('3ff', '14a.3ff', 'lectores')), ()),
        ), ()),)


def test_line_groups_and_speeches_hold_their_verses_without_an_edition_label_and_a_speaker_is_the_title_of_a_speech():
    edition = _edition(_poem('8', '<lg n="1"><l n="1">Pastorum musam</l><lg><l n="2">Tu mihi</l></lg></lg>'
                                  '<sp><speaker>Damon</speaker><l n="3">Nascere</l><lg><l n="4">Incipe</l></lg></sp>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '8', (
            Division('LGRP', None, (_verse('1', '8.1', 'Pastorum musam'),
                                    Division('LGRP', None, (_verse('2', '8.2', 'Tu mihi'),), ())), ()),
            Division('SPCH', None, (_title('8.3', 'Damon'), _verse('3', '8.3', 'Nascere'),
                                    Division('LGRP', None, (_verse('4', '8.4', 'Incipe'),), ())), ())), ()),)


def test_a_heading_in_a_language_that_isn_t_read_is_a_note_of_its_division():
    edition = _edition(_poem('62', '<lg><head xml:lang="eng" resp="perseus">Youths</head><l n="1">Vesper adest</l>'
                                   '</lg>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '62', (Division('LGRP', None, (_verse('1', '62.1', 'Vesper adest'),), ('Youths',)),), ()),)


def test_quotations_milestones_and_notes_inside_a_verse_leave_the_text_around_them():
    edition = _edition(_poem('2', '<l n="11"><milestone unit="alt_poem_line" n="2a_1"/>Tam <q>gratum <q>est'
                                  '<note>Quoted.</note></q></q> mihi<note resp="perseus">A note.</note> quam ferunt'
                                  '</l><l n="12"><quote n="inscription">DAPHNIS EGO</quote></l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '2', (_verse('11', '2.11', 'Tam “gratum “est”” mihi quam ferunt', notes=('Quoted.', 'A note.'),
                                      added_quotation_marks=(AddedQuotationMark(True, None, 0, 4, 5),
                                                             AddedQuotationMark(True, None, 0, 12, 13),
                                                             AddedQuotationMark(False, None, 0, 16, 17),
                                                             AddedQuotationMark(False, None, 0, 17, 18))),
                               _verse('12', '2.12', 'DAPHNIS EGO')), ()),)


def test_a_quotation_that_merge_continues_goes_on_with_the_last_chain_in_the_chain_that_holds_it():
    edition = _edition(_poem('67', '<l n="36"><q rend="single">cum illa,</q></l>'
                                   '<l n="37"><q rend="single; merge">dixerit hic, <q rend="double">quid nosti,</q></q>'
                                   '</l><l n="38"><q rend="single; merge"><q rend="double; merge">cui licet,</q></q>'
                                   '</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (Division('POEM', '67', (
        _verse('36', '67.36', '“cum illa,', added_quotation_marks=(AddedQuotationMark(True, 'single', 0, 0, 1),)),
        _verse('37', '67.37', 'dixerit hic, “quid nosti,',
               added_quotation_marks=(AddedQuotationMark(True, 'double', 0, 13, 14),)),
        _verse('38', '67.38', 'cui licet,””', added_quotation_marks=(AddedQuotationMark(False, None, 0, 10, 11),
                                                                      AddedQuotationMark(False, None, 0, 11, 12)))),
        ()),)


def test_a_quotation_that_merge_continues_after_no_quotation_raises():
    edition = _edition(_poem('1', '<l n="1"><q rend="merge">Haud incerta cano.</q></l>'))

    with pytest.raises(ValueError, match='the edition > poem 1 > l 1 holds a <q rend="merge"> that continues no '
                                         'quotation before it'):
        read_edition(edition, _POEMS, {}, {})


def test_a_quotation_in_a_heading_in_another_language_is_in_no_chain():
    edition = _edition(_poem('62', '<lg><head xml:lang="eng">The <q>Youths</q></head>'
                                   '<l n="1"><q rend="merge">Vesper adest</q></l></lg>'))

    with pytest.raises(ValueError, match='the edition > poem 62 > lg > l 1 holds a <q rend="merge"> that continues no '
                                         'quotation before it'):
        read_edition(edition, _POEMS, {}, {})


@pytest.mark.parametrize("verse, block", [
    ('<l n="1">ille <foreign xml:lang="grc">Πείπλον</foreign>, hic</l>',
     _verse('1', '1.1', 'ille Πείπλον, hic', code_switches=(CodeSwitch('grc', 0, 5, 0, 12),))),
    ('<l n="1">ut <foreign xml:lang="greek">αἰσχροσεμνίαν</foreign> dicam</l>',
     _verse('1', '1.1', 'ut αἰσχροσεμνίαν dicam', code_switches=(CodeSwitch('grc', 0, 3, 0, 16),))),
    ('<l n="1" xml:lang="grc">ναὶ γάρ.</l>',
     _verse('1', '1.1', 'ναὶ γάρ.', code_switches=(CodeSwitch('grc', 0, 0, 0, 8),))),
    ('<l n="1"><foreign xml:lang="grc">μὰ τὸν <gap reason="lost"/> ʼαπόλλω</foreign>, sed minis.</l>',
     _verse('1', '1.1', 'μὰ τὸν ', LostPassage('lost'), ' ʼαπόλλω, sed minis.',
            code_switches=(CodeSwitch('grc', 0, 0, 2, 8),))),
    ('<l n="1">et <foreign xml:lang="grc">ἡ <num type="point" xml:lang="grc">ᾱ</num> καὶ</foreign> et</l>',
     _verse('1', '1.1', 'et ἡ ᾱ καὶ et', code_switches=(CodeSwitch('grc', 0, 3, 0, 10),))),
    ('<l n="1">et <foreign xml:lang="grc">ἡ <num xml:lang="grc">α\u0305</num> καὶ</foreign> et</l>',
     _verse('1', '1.1', 'et ἡ α\u0305 καὶ et', code_switches=(CodeSwitch('grc', 0, 3, 0, 11),))),
    ('<l n="1">hoc <q rend="single" xml:lang="grc">σύν τε δύ’ ἐρχομένω</q>, et</l>',
     _verse('1', '1.1', 'hoc “σύν τε δύ’ ἐρχομένω”, et',
            added_quotation_marks=(AddedQuotationMark(True, 'single', 0, 4, 5),
                                   AddedQuotationMark(False, None, 0, 24, 25)),
            code_switches=(CodeSwitch('grc', 0, 4, 0, 25),))),
    ('<l n="1"><foreign xml:lang="grc">Πλού- των</foreign> et <foreign xml:lang="grc">ὁδο\u0301ν</foreign></l>',
     _verse('1', '1.1', 'Πλού- των et ὁδο\u0301ν', code_switches=(CodeSwitch('grc', 0, 0, 0, 9),
                                                                  CodeSwitch('grc', 0, 13, 0, 18)))),
], ids=["a Greek foreign", "Greek named greek", "a verse in Greek", "across a lost passage",
        "a Greek numeral in it, plain text", "a Greek numeral with an overline after a letter, which it keeps",
        "a quotation, with its marks", "a hyphen and a combining mark in it"])
def test_an_element_in_greek_or_punic_is_a_code_switch_with_all_that_it_holds(verse, block):
    assert read_edition(_edition(_poem('1', verse)), _POEMS, {}, {}) == (Division('POEM', '1', (block,), ()),)


@pytest.mark.parametrize("verse, block", [
    ('<l n="1">ut <foreign xml:lang="grc">e)mfatikw/teron</foreign> dicam</l>',
     _verse('1', '1.1', 'ut ἐμφατικώτερον dicam', code_switches=(CodeSwitch('grc', 0, 3, 0, 16),))),
    ('<l n="1"><foreign xml:lang="greek">ei) de\\ xari/essai sa/rkes<add>e)k</add> th=s</foreign></l>',
     _verse('1', '1.1', 'εἰ δὲ χαρίεσσαι σάρκεσἐκ τῆς', marks=(EditorialMark('addition', 0, 22, 24),),
            code_switches=(CodeSwitch('grc', 0, 0, 0, 28),))),
    ('<l n="1"><q xml:lang="grc">me/gan d\' e)le/licen<lb/>*)/olumpon.</q> ait</l>',
     _verse('1', '1.1', '“μέγαν δ\' ἐλέλιξεν Ὄλυμπον.” ait',
            added_quotation_marks=(AddedQuotationMark(True, None, 0, 0, 1), AddedQuotationMark(False, None, 0, 27, 28)),
            code_switches=(CodeSwitch('grc', 0, 0, 0, 28),))),
    ('<l n="1">litus <foreign xml:lang="latpunic">ys chon</foreign></l>',
     _verse('1', '1.1', 'litus ys chon', code_switches=(CodeSwitch('xpu-Latn', 0, 6, 0, 13),))),
    ('<l n="1">dixit: <quote xml:lang="grc">ou)k a)\\n ei)=pen: <quote xml:lang="greek">ti/s nu/ moi</quote> '
     'ui(o/s</quote> et</l>',
     _verse('1', '1.1', 'dixit: οὐκ ἂν εἶπεν· τίς νύ μοι υἱός et',
            code_switches=(CodeSwitch('grc', 0, 7, 0, 36),))),
], ids=["a word", "an addition in it", "a quotation with a line break and a capital", "Punic, which isn't Greek",
        "a Greek element inside another, named greek"])
def test_greek_in_beta_code_is_converted_to_greek_script_all_at_once_with_its_elements_ranges_in_it(verse, block):
    assert read_edition(_edition(_poem('1', verse)), _POEMS, {}, {}) == (Division('POEM', '1', (block,), ()),)


def test_greek_in_beta_code_in_a_note_is_converted_to_greek_script():
    edition = _edition(_poem('1', '<l n="13">cognomine litus,<note>litus <app><lem xml:lang="grc">s</lem></app> '
                                  'tellus</note></l><l n="14">et <note n="n24.68.1">et '
                                  '<foreign xml:lang="grc">*s</foreign> ; ex P. </note> terra</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (Division('POEM', '1', (
        _verse('13', '1.13', 'cognomine litus,', notes=(Note('litus ς tellus', 'ς'),)),
        _verse('14', '1.14', 'et  terra', notes=('et Σ ; ex P.',))), ()),)


@pytest.mark.parametrize("verse, error", [
    ('<l n="1">ait <foreign xml:lang="grc">τὰ περὶ τοῦ καθήκοντος q</foreign></l>',
     "the edition > poem 1 > l 1 has Greek both in Greek script and in beta code, in 'καθήκοντος q', which can only be "
     "the edition's mistake."),
    ('<l n="1">ait <foreign xml:lang="grc">DAMAS SCOMBRVS: CTHTH</foreign></l>',
     "the edition > poem 1 > l 1 has 'V' in beta code, in 'DAMAS SCOMBRVS: CTHTH', which no rule of beta code reads, "
     "so it can only be the edition's mistake."),
    ('<l n="1">ait<note>in <foreign xml:lang="grc">)/Agrippan;</foreign></note></l>',
     "the edition > poem 1 > l 1 has ')' in beta code, in ')/Agrippan;', which no rule of beta code reads, so it can "
     "only be the edition's mistake."),
], ids=["both scripts", "a letter outside its table", "a mark before a letter in a note"])
def test_greek_in_both_scripts_or_beta_code_that_no_rule_of_its_table_reads_raises(verse, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_poem('1', verse)), _POEMS, {}, {})


@pytest.mark.parametrize("body, error", [
    (_chapter('1', '<p>rem gere, <foreign xml:lang="grc">ἐμοὶ καὶ</foreign> †<foreign xml:lang="grc">'
                   'μουισ3ασ3αισ3τ στρατηγῶν</foreign>.</p>'),
     "the edition > chapter 1 > p has a digit in its Greek, in 'καὶ †μουισ3ασ3αισ3τ στρατηγῶν.', which can only be "
     "the edition's mistake."),
    (_chapter('1', '<head>Liber <foreign xml:lang="grc">β2</foreign></head><p>Roma</p>'),
     "the edition > chapter 1 > head has a digit in its Greek, in 'Liber β2', which can only be the edition's "
     "mistake."),
    (_poem('1', '<l n="345">sed nοn inultam: si quid ex nostro Hercule </l>'),
     "the edition > poem 1 > l 345 has a Greek letter outside a Greek element, in 'sed nοn inultam:', which can only "
     "be the edition's mistake."),
    (_chapter('1', '<p>ex <foreign xml:lang="grc">μελισσῶνεσ</foreign> καὶ <foreign xml:lang="grc">χηνοτροφεῖα'
                   '</foreign> fructus</p>'),
     "the edition > chapter 1 > p has a Greek letter outside a Greek element, in 'μελισσῶνεσ καὶ χηνοτροφεῖα', which "
     "can only be the edition's mistake."),
    (_poem('1', '<l n="1">Hanno <foreign xml:lang="latpunic">yth αlonim</foreign></l>'),
     "the edition > poem 1 > l 1 has a Greek letter outside a Greek element, in 'yth αlonim', which can only be the "
     "edition's mistake."),
    (_poem('1', '<lg xml:lang="latpunic"><l n="930">Yth αlonim</l></lg>'),
     "the edition > poem 1 > lg > l 930 has a Greek letter outside a Greek element, in 'Yth αlonim', which can only "
     "be the edition's mistake."),
    (_chapter('1', '<head>Liber α</head><p>Roma</p>'),
     "the edition > chapter 1 > head has a Greek letter outside a Greek element, in 'Liber α', which can only be the "
     "edition's mistake."),
    (_chapter('1', '<p>uenarum (<foreign xml:lang="grc">ΑΙΜΟ</foreign><add><foreign xml:lang="grc">Ρ</foreign></add>'
                   '<foreign xml:lang="grc">ΡΟΙΔΑΣ</foreign> profusio.</p>'),
     "the edition > chapter 1 > p has a code-switch against a letter outside it, in "
     "'uenarum (ΑΙΜΟΡΡΟΙΔΑΣ profusio.', which isn't read yet."),
    (_chapter('1', '<p><foreign xml:lang="grc">ἀποστήματα</foreign>Graeci nominant</p>'),
     "the edition > chapter 1 > p has a code-switch against a letter outside it, in "
     "'ἀποστήματαGraeci nominant', which isn't read yet."),
    (_chapter('1', '<p>quam Graeci<foreign xml:lang="grc">mono/ knhmon</foreign> appellant</p>'),
     "the edition > chapter 1 > p has a code-switch against a letter outside it, in "
     "'quam Graeciμονό κνημον', which isn't read yet."),
    (_chapter('1', '<p>nam <foreign xml:lang="grc">διὸς βαλάνου</foreign><note>A note.</note>nomen postea</p>'),
     "the edition > chapter 1 > p has a code-switch against a letter outside it, in "
     "'διὸς βαλάνουnomen postea', which isn't read yet."),
    (_poem('1', '<l n="1">Hanno <foreign xml:lang="latpunic">yth</foreign>que</l>'),
     "the edition > poem 1 > l 1 has a code-switch against a letter outside it, in 'Hanno ythque', "
     "which isn't read yet."),
    (_chapter('1', '<head>Liber <foreign xml:lang="grc">πρῶτος</foreign>que</head><p>Roma</p>'),
     "the edition > chapter 1 > head has a code-switch against a letter outside it, in "
     "'Liber πρῶτοςque', which isn't read yet."),
    (_chapter('1', '<p>verba <foreign xml:lang="grc">ὑγρα\u0323</foreign>que</p>'),
     "the edition > chapter 1 > p has a code-switch against a letter outside it, in "
     "'verba ὑγρα\u0323que', which isn't read yet."),
    (_chapter('1', '<p>uerba <foreign xml:lang="grc">παρ᾽</foreign>que</p>'),
     "the edition > chapter 1 > p has a code-switch against a letter outside it, in "
     "'uerba παρ᾽que', which isn't read yet."),
    (_chapter('1', '<p>quam Graeci<foreign xml:lang="grc">\u0301ολοι</foreign> appellant</p>'),
     "the edition > chapter 1 > p has a code-switch against a letter outside it, in "
     "'quam Graeci\u0301ολοι appellant', which isn't read yet."),
], ids=["a digit in Greek", "a digit in Greek in a heading", "a Greek letter in a Latin word", "an untagged Greek word",
        "a Greek letter in Punic", "a Greek letter in a Punic line group", "a Greek letter in a heading",
        "Greek against Greek", "Greek before a Latin letter", "a Latin letter before Greek",
        "Greek and a Latin letter through a note", "Punic before a Latin letter",
        "Greek before a Latin letter in a heading", "a combining mark at Greek's end before a Latin letter",
        "an elision sign at Greek's end before a Latin letter",
        "a Latin letter before a combining mark at Greek's start"])
def test_a_digit_in_greek_a_greek_letter_outside_it_and_a_code_switch_against_a_letter_outside_it_raise(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _POEMS if body.startswith('<div type="textpart" subtype="poem"') else _CHAPTERS,
                     {}, {})


def test_a_code_switch_with_a_sign_or_a_space_between_it_and_a_letter_outside_it_is_read():
    edition = _edition(_chapter('1', '<p>ait: <foreign xml:lang="grc">ναὶ γάρ</foreign>—et (<foreign xml:lang="grc">'
                                     'ΑΙΜΟ</foreign>) uel</p>'))

    assert read_edition(edition, _CHAPTERS, {}, {}) == (Division('CHAP', '1', (
        _paragraph('1', 'ait: ναὶ γάρ—et (ΑΙΜΟ) uel', code_switches=(CodeSwitch('grc', 0, 5, 0, 12),
                                                                     CodeSwitch('grc', 0, 17, 0, 21))),),
        ()),)


def test_a_line_group_in_punic_is_in_that_language_whatever_its_verses_hold():
    edition = _edition(_poem('1', '<lg type="stanza" xml:lang="latpunic"><l n="930">Yth alonim ualonuth</l>'
                                  '<l n="931">chy mlachthi ych-ibarcu</l></lg>'))

    assert read_edition(edition, _POEMS, {}, {}) == (Division('POEM', '1', (
        Division('LGRP', None, (_verse('930', '1.930', 'Yth alonim ualonuth'),
                                _verse('931', '1.931', 'chy mlachthi ych-ibarcu')), (), (), 'xpu-Latn'),), ()),)


@pytest.mark.parametrize("body, error", [
    (_poem('1', '<lg xml:lang="grc"><l n="1">ναὶ γάρ</l></lg>'),
     "the edition > poem 1 > lg is a division in Greek, which isn't read yet."),
    (_poem('1', '<lg xml:lang="greek"><l n="1">nai\\ ga/r</l></lg>'),
     "the edition > poem 1 > lg is a division in Greek, which isn't read yet."),
    (_poem('1', '<lg xml:lang="latpunic"><l n="1">ys <foreign xml:lang="grc">nai\\</foreign> chon</l></lg>'),
     'the edition > poem 1 > lg holds an element in another language than its code-switch\'s, in <lg '
     'xml:lang="latpunic">, which isn\'t read yet.'),
    (_poem('1', '<l n="1">ait <foreign xml:lang="latpunic">ys <foreign xml:lang="grc">ναὶ</foreign> chon</foreign>'
                '</l>'),
     'the edition > poem 1 > l 1 holds an element in another language than its code-switch\'s, in <foreign '
     'xml:lang="latpunic">, which isn\'t read yet.'),
    (_poem('1', '<l n="1">ait <foreign xml:lang="grc">nai\\ <foreign xml:lang="latpunic">ys chon</foreign> ga/r'
                '</foreign></l>'),
     'the edition > poem 1 > l 1 holds an element in another language than its code-switch\'s, in <foreign '
     'xml:lang="grc">, which isn\'t read yet.'),
    (_poem('1', '<l n="1" xml:lang="grc">ναὶ <foreign xml:lang="latpunic">ys</foreign> γάρ</l>'),
     'the edition > poem 1 > l 1 holds an element in another language than its code-switch\'s, in <l xml:lang="grc">, '
     'which isn\'t read yet.'),
], ids=["a line group in Greek", "a line group in Greek named greek, in beta code", "Greek in a Punic line group",
        "Greek inside Punic", "Punic inside Greek in beta code", "Punic in a Greek verse"])
def test_a_division_in_greek_and_greek_or_punic_inside_the_other_raise(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _POEMS, {}, {})


@pytest.mark.parametrize("body, error", [
    (_poem('1', '<l n="1">ait <foreign xml:lang="grc">nai\\ <q xml:lang="lat">sic</q> ga/r</foreign></l>'),
     'the edition > poem 1 > l 1 holds an element in another language than its code-switch\'s, in <foreign '
     'xml:lang="grc">, which isn\'t read yet.'),
    (_poem('1', '<lg xml:lang="latpunic"><l n="1">ys chon</l><l n="2" xml:lang="lat">illi sunt</l></lg>'),
     'the edition > poem 1 > lg holds an element in another language than its code-switch\'s, in <lg '
     'xml:lang="latpunic">, which isn\'t read yet.'),
], ids=["a Latin quotation inside Greek in beta code", "a Latin verse in a Punic line group"])
def test_an_element_in_latin_inside_a_code_switch_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _POEMS, {}, {})


def test_a_note_in_a_code_switch_is_read_with_an_element_in_another_language_in_it():
    edition = _edition(_poem('1', '<l n="1">Hanno <foreign xml:lang="latpunic">yth<note>ex <foreign xml:lang="grc">'
                                  'ναὶ</foreign></note> alonim</foreign></l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (Division('POEM', '1', (
        _verse('1', '1.1', 'Hanno yth alonim', notes=('ex ναὶ',),
               code_switches=(CodeSwitch('xpu-Latn', 0, 6, 0, 16),)),), ()),)


def test_a_speaker_in_greek_is_a_title_in_that_language():
    edition = _edition(_poem('1', '<sp><speaker xml:lang="grc">Ω</speaker><l n="1">Roma</l></sp>'))

    assert read_edition(edition, _POEMS, {}, {}) == (Division('POEM', '1', (Division('SPCH', None, (
        TextBlock('TITL', None, '1.1', ('Ω',), False, (),
                  code_switches=(CodeSwitch('grc', 0, 0, 0, 1),)),
        _verse('1', '1.1', 'Roma')), ()),), ()),)


def test_a_note_in_another_language_is_read_in_a_verse_and_outside_any_block():
    edition = _edition(_poem('1', '<l n="1">Roma<note xml:lang="eng">Rome.</note></l>'
                                  '<note xml:lang="eng">On the poem.</note>'))

    assert read_edition(edition, _POEMS, {}, {}) == (Division('POEM', '1', (
        _verse('1', '1.1', 'Roma', notes=('Rome.',)),), ('On the poem.',),
        (NoteToCheckAgainstThePage('1', 'On the poem.', ('outside any block',)),)),)


@pytest.mark.parametrize("body, error", [
    (_poem('1', '<l n="1">Roma <foreign xml:lang="lat">est</foreign></l>'),
     "the edition > poem 1 > l 1 holds <foreign>, which isn't read there."),
    (_poem('1', '<l n="1" xml:lang="eng">Rome is</l>'),
     'the edition > poem 1 holds <l xml:lang="eng">, but besides Latin only grc, greek and latpunic are read there.'),
    (_poem('1', '<l n="1">Roma <quote xml:lang="eng">is</quote></l>'),
     'the edition > poem 1 > l 1 holds <quote xml:lang="eng">, but besides Latin only grc, greek and latpunic are '
     'read there.'),
    (_poem('1', '<lg xml:lang="eng"><l n="1">Rome is</l></lg>'),
     'the edition > poem 1 holds <lg xml:lang="eng">, but besides Latin only grc, greek and latpunic are read there.'),
], ids=["a foreign in Latin", "a verse in English", "a quote in English", "a line group in English"])
def test_an_element_in_a_language_that_isn_t_read_raises_outside_a_note_and_a_heading(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _POEMS, {}, {})


def test_a_lost_passage_is_where_the_edition_marks_it():
    edition = _edition(_poem('64', '<l n="23b">progenies, salvete iterum <gap reason="lost" rend=". . ."/></l>'
                                   '<l n="23c"><gap reason="lost"/><note>Lost.</note></l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '64', (_verse('23b', '64.23b', 'progenies, salvete iterum ', LostPassage('lost')),
                                _verse('23c', '64.23c', LostPassage('lost'), notes=('Lost.',))), ()),)


def test_a_verse_that_the_edition_marks_for_deletion_keeps_its_text():
    edition = _edition(_poem('3', '<l n="13">\n  <del>Hac re probatur.</del>\n</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '3', (_verse('13', '3.13', 'Hac re probatur.', marked_for_deletion=True),), ()),)


def test_books_of_chapters_of_sections_hold_paragraphs_with_the_references_of_book_chapter_and_section():
    edition = _edition(_book('1', '<head>COMMENTARIUS PRIMUS</head>'
                                  + _chapter('1', _section('1', '<p>Gallia est omnis divisa.</p>')
                                             + _section('2', '<p>Hi omnes lingua differunt.</p>'))
                                  + _chapter('2', _section('1', '<p>Apud Helvetios.</p>'))))

    assert read_edition(edition, _BOOKS_CHAPTERS_AND_SECTIONS, {}, {}) == (
        Division('BOOK', '1', (
            _title('1', 'COMMENTARIUS PRIMUS'),
            Division('CHAP', '1', (Division('SECT', '1', (_paragraph('1.1.1', 'Gallia est omnis divisa.'),), ()),
                                   Division('SECT', '2', (_paragraph('1.1.2', 'Hi omnes lingua differunt.'),), ())),
                     ()),
            Division('CHAP', '2', (Division('SECT', '1', (_paragraph('1.2.1', 'Apud Helvetios.'),), ()),), ())), ()),)


def test_a_book_holds_verses_with_the_references_of_book_and_line():
    edition = _edition(_book('1', '<head>Liber primus</head><milestone n="1" unit="card"/>'
                                  '<l n="1">In nova fert animus</l><l n="2">corpora</l>')
                       + _book('2', '<l n="1">Regia Solis erat</l>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '1', (_title('1', 'Liber primus'), _verse('1', '1.1', 'In nova fert animus'),
                               _verse('2', '1.2', 'corpora')), ()),
        Division('BOOK', '2', (_verse('1', '2.1', 'Regia Solis erat'),), ()))


def test_chapters_straight_in_the_edition_hold_paragraphs_or_sections():
    edition = _edition('<head>Bellum Iugurthinum</head><pb n="p.53"/>'
                       + _chapter('1', '<p>Falso queritur.</p><p>Nam contra.</p>')
                       + _chapter('2', _section('1', '<p>Germania omnis.</p>')))

    assert read_edition(edition, ('chapter', 'section'), {}, {}) == (
        Division('CHAP', '1', (_paragraph('1', 'Falso queritur.'), _paragraph('1', 'Nam contra.')), ()),
        Division('CHAP', '2', (Division('SECT', '1', (_paragraph('2.1', 'Germania omnis.'),), ()),), ()))


def test_sections_straight_in_the_edition_hold_paragraphs():
    edition = _edition(_section('1', '<p>credo ego vos, iudices, mirari</p>') + _section('2', '<p>quae me igitur</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph('1', 'credo ego vos, iudices, mirari'),), ()),
        Division('SECT', '2', (_paragraph('2', 'quae me igitur'),), ()))


def test_sections_straight_in_a_book_hold_paragraphs():
    edition = _edition(_book('1', _section('1', '<p>Saepe et multum</p>') + _section('2', '<p>ac me quidem</p>')))

    assert read_edition(edition, _BOOKS_AND_SECTIONS, {}, {}) == (
        Division('BOOK', '1', (Division('SECT', '1', (_paragraph('1.1', 'Saepe et multum'),), ()),
                               Division('SECT', '2', (_paragraph('1.2', 'ac me quidem'),), ())), ()),)


def test_a_poem_holds_poems_each_typed_by_its_n_and_cited_as_the_poem_that_holds_it_is():
    edition = _edition(_poem('25', '<head>Epithalamium</head>'
                                   + _poem('praef', '<head>Praefatio</head><l n="1">Carmina per thalamum</l>')
                                   + _poem('1', '<l n="1">Forte Venus</l>')))

    assert read_edition(edition, _POEMS, {'praef': 'PROL'}, {}) == (
        Division('POEM', '25', (
            _title('25', 'Epithalamium'),
            Division('PROL', 'praef', (_title('25.praef', 'Praefatio'),
                                       _verse('1', '25.praef.1', 'Carmina per thalamum')), ()),
            Division('POEM', '1', (_verse('1', '25.1.1', 'Forte Venus'),), ())), ()),)


@pytest.mark.parametrize("body, cited, division_types_by_subtype_used_for_another_kind, divisions", [
    (_book('1', '<pb n="p.2"/><head>Praefatio</head><l n="1">Per quinquennia iam decem,</l>'), _LINES_ONLY, {},
     (Division('BOOK', '1', (_title('1', 'Praefatio'), _verse('1', '1', 'Per quinquennia iam decem,')), ()),)),
    (_section('1', '<head>CONCLUSIO</head><l n="1">Hactenus adscripsi fastos</l>')
     + _section('2', '<head>SUPPUTATIO AB URBE CONDITA</head><l n="11">Annis undecies centum</l>'), _LINES_ONLY,
     {'section': 'POEM'},
     (Division('POEM', '1', (_title('1', 'CONCLUSIO'), _verse('1', '1', 'Hactenus adscripsi fastos')), ()),
      Division('POEM', '2', (_title('11', 'SUPPUTATIO AB URBE CONDITA'),
                             _verse('11', '11', 'Annis undecies centum')), ()))),
    (_act('prologue', _scene('pr', '<head>PROLOGVS</head><sp><l n="1">Hoc agite sultis</l></sp>')), _LINES_ONLY, {},
     (Division('ACT', 'prologue', (Division('SCEN', 'pr', (
         _title('1', 'PROLOGVS'), Division('SPCH', None, (_verse('1', '1', 'Hoc agite sultis'),), ())), ()),), ()),)),
    (_book('lyrics', '<head>Polymetra</head>' + _poem('1', '<l n="1">Cui dono</l>')), _POEMS, {},
     (Division('BOOK', 'lyrics', (_title('1.1', 'Polymetra'),
                                  Division('POEM', '1', (_verse('1', '1.1', 'Cui dono'),), ())), ()),)),
], ids=["a book's heading in a work cited by line", "each section's heading where the verses are numbered through them",
        "a scene's heading before its first speech", "the heading of a book that isn't cited, above poems that are"])
def test_a_heading_above_which_no_division_is_cited_takes_the_reference_of_its_division_s_first_verse(
        body, cited, division_types_by_subtype_used_for_another_kind, divisions):
    assert read_edition(_edition(body), cited, {}, division_types_by_subtype_used_for_another_kind) \
        == divisions


_SECTIONS_ARE_POEMS = {'section': 'POEM'}


def test_a_division_whose_subtype_the_configuration_types_is_read_as_one_of_that_type_and_cited_by_its_own_subtype():
    edition = _edition(_section('pr1', '<head>Praefatio in prosa</head><p n="1">Scio versiculis meis evenire</p>')
                       + _section('1', '<head>IULIUS AUSONIUS PATER</head><l n="1">PRIMUS in his pater Ausonius</l>'))

    assert read_edition(edition, _SECTIONS, {'pr1': 'PROL'}, _SECTIONS_ARE_POEMS) == (
        Division('PROL', 'pr1', (_title('pr1', 'Praefatio in prosa'),
                                 _paragraph('pr1', 'Scio versiculis meis evenire')), ()),
        Division('POEM', '1', (_title('1', 'IULIUS AUSONIUS PATER'),
                               _verse('1', '1.1', 'PRIMUS in his pater Ausonius')), ()))


def test_sections_that_the_configuration_types_as_poems_are_poems_in_a_book_and_in_a_poem():
    edition = _edition(_book('1', _section('pr', '<l n="1">Paulus, praeco Dei</l>')
                                  + _poem('7', '<head>De quadriga marmorea.</head>'
                                          + _section('1', '<l n="1">Quis dedit innumeros</l>')
                                          + _section('2', '<l n="1">Quadriiugos</l>'))))

    assert read_edition(edition, ('book', 'poem', 'section'), {'pr': 'PROL'}, _SECTIONS_ARE_POEMS) == (
        Division('BOOK', '1', (
            Division('PROL', 'pr', (_verse('1', '1.pr.1', 'Paulus, praeco Dei'),), ()),
            Division('POEM', '7', (
                _title('1.7', 'De quadriga marmorea.'),
                Division('POEM', '1', (_verse('1', '1.7.1.1', 'Quis dedit innumeros'),), ()),
                Division('POEM', '2', (_verse('1', '1.7.2.1', 'Quadriiugos'),), ())), ())), ()),)


@pytest.mark.parametrize("body, division_types_by_subtype_used_for_another_kind, error", [
    (_book('2', '<div type="textpart" subtype="chaper" n="pr"><p>Seneca Novato salutem.</p></div>'),
     {'chaper': 'CHAP'},
     'the edition > book 2 holds <div type="textpart" subtype="chaper">, but only poems, chapters, sections and '
     'letters are read there.'),
    ('<div type="textpart" subtype="section"><l n="1">Roma</l></div>', _SECTIONS_ARE_POEMS,
     "A section in the edition has no n."),
    (_section('1', '<l>Roma est.</l>'), _SECTIONS_ARE_POEMS, "A line in the edition > section 1 has no n."),
    (_chapter('1', _section('1', '<l n="1">Roma</l>')), _SECTIONS_ARE_POEMS,
     'the edition > chapter 1 holds <div type="textpart" subtype="section">, which '
     'division_types_by_subtype_used_for_another_kind makes POEM, but only sections are read there.'),
    (_chapter('1', '<p>Roma est.</p>') + _section('2', '<l n="1">Levis est.</l>'), _SECTIONS_ARE_POEMS,
     "the edition holds chapters and sections, but only one kind of division is read in the edition."),
], ids=["a subtype that isn't read, whatever type it's given", "a typed section without n",
        "a verse without n in a typed section", "a section typed as a poem in a chapter",
        "a chapter beside a section typed as a poem"])
def test_a_typed_subtype_raises_as_any_other_with_the_edition_s_own_subtype_in_the_error(
        body, division_types_by_subtype_used_for_another_kind, error):
    with pytest.raises(ValueError, match=re.escape(error)):
        read_edition(_edition(body), ('book', 'chapter', 'section'), {},
                     division_types_by_subtype_used_for_another_kind)


def test_a_poem_and_a_section_that_the_configuration_types_as_a_poem_are_one_kind_of_division_in_a_holder():
    edition = _edition(_poem('1', '<l n="1">Roma est.</l>') + _section('2', '<l n="1">Levis est.</l>'))

    assert read_edition(edition, ('poem', 'section'), {}, _SECTIONS_ARE_POEMS) == (
        Division('POEM', '1', (_verse('1', '1.1', 'Roma est.'),), ()),
        Division('POEM', '2', (_verse('1', '2.1', 'Levis est.'),), ()))


def test_a_satire_is_a_poem_and_a_prologue_a_prologue_one_kind_of_division_cited_by_its_own_subtype():
    edition = _edition('<div n="pr" subtype="prologue" type="textpart"><head>Prologus</head>'
                       '<l n="1">Nec fonte labra prolui caballino</l></div><pb n="p.316"/>'
                       '<div n="2" subtype="satire" type="textpart">'
                       '<l n="1">hunc, Macrine, diem numera meliore lapillo,</l></div>')

    assert read_edition(edition, ('prologue', 'satire'), {}, {}) == (
        Division('PROL', 'pr', (_title('pr', 'Prologus'), _verse('1', 'pr.1', 'Nec fonte labra prolui caballino')), ()),
        Division('POEM', '2', (_verse('1', '2.1', 'hunc, Macrine, diem numera meliore lapillo,'),), ()))


def test_a_preface_is_a_prologue_one_kind_of_division_with_the_sections_that_the_configuration_types_as_poems():
    edition = _edition('<div type="textpart" subtype="preface" n="pr"><pb n="p.274"/>'
                       '<l n="1">Senex fidelis prima credendi via</l></div>'
                       '<div n="1" type="textpart" subtype="section">'
                       '<l n="1">Christe, graves hominum semper miserate labores,</l></div>')

    assert read_edition(edition, ('preface', 'section'), {}, _SECTIONS_ARE_POEMS) == (
        Division('PROL', 'pr', (_verse('1', 'pr.1', 'Senex fidelis prima credendi via'),), ()),
        Division('POEM', '1', (_verse('1', '1.1', 'Christe, graves hominum semper miserate labores,'),), ()))


def test_the_configuration_types_a_satire_by_its_n_and_never_by_its_subtype():
    edition = _edition('<div n="pr" subtype="satire" type="textpart"><l n="1">Nec fonte labra prolui caballino</l>'
                       '</div><div n="1" subtype="satire" type="textpart"><l n="1">hunc, Macrine, diem</l></div>')

    assert read_edition(edition, ('satire',), {'pr': 'PROL'}, {'satire': 'CHAP'}) == (
        Division('PROL', 'pr', (_verse('1', 'pr.1', 'Nec fonte labra prolui caballino'),), ()),
        Division('POEM', '1', (_verse('1', '1.1', 'hunc, Macrine, diem'),), ()))


@pytest.mark.parametrize("body, error", [
    ('<div type="textpart" subtype="preface"><l n="1">Senex fidelis</l></div>', "A preface in the edition has no n."),
    ('<div n="2" subtype="satire" type="textpart"><l>hunc, Macrine</l></div>',
     "A line in the edition > satire 2 has no n."),
    (_chapter('1', '<div n="pr" subtype="prologue" type="textpart"><l n="1">Nec fonte</l></div>'),
     'the edition > chapter 1 holds <div type="textpart" subtype="prologue">, but only sections are read there.'),
    (_book('1', '<l n="1">Roma est.</l>') + '<div n="2" subtype="satire" type="textpart"><l n="1">hunc</l></div>',
     "the edition holds books and satires, but only one kind of division is read in the edition."),
], ids=["a preface without n", "a verse without n in a satire", "a prologue in a chapter", "a satire beside a book"])
def test_a_satire_a_prologue_or_a_preface_raises_with_its_own_subtype_in_the_error(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), ('book', 'prologue', 'satire', 'preface'), {}, {})


def _printed_volume(n: str, content: str) -> str:
    return f'<div type="textpart" subtype="part" n="{n}">{content}</div>'


def test_the_books_of_a_printed_volume_are_the_edition_s_cited_straight_through_it():
    edition = _edition(_printed_volume('1', _book('1', '<head>liber I</head><pb n="1"/>' + _chapter(
                           'pr', _section('1', '<p>facturusne operae pretium sim,</p>'))))
                       + _printed_volume('2', '<pb n="1"/>' + _book('21', '<head>liber XXI</head>' + _chapter(
                           '1', _section('1', '<p>in parte operis mei licet mihi praefari,</p>')))))

    assert read_edition(edition, _BOOKS_CHAPTERS_AND_SECTIONS, {}, {}) == (
        Division('BOOK', '1', (_title('1', 'liber I'), Division('CHAP', 'pr', (Division('SECT', '1', (
            _paragraph('1.pr.1', 'facturusne operae pretium sim,'),), ()),), ())), ()),
        Division('BOOK', '21', (_title('21', 'liber XXI'), Division('CHAP', '1', (Division('SECT', '1', (
            _paragraph('21.1.1', 'in parte operis mei licet mihi praefari,'),), ()),), ())), ()))


@pytest.mark.parametrize("body, error", [
    (_printed_volume('1', '<div type="textpart" subtype="index"><head>Index notarum.</head>'
                          '<p>V = Veronensis saec. V.</p></div>' + _book('1', '<p>facturusne</p>')),
     'the edition holds <div type="textpart" subtype="index">, but only books, poems, chapters, sections, acts, '
     'letters and orations are read there.'),
    (_printed_volume('1', 'Titus Livius' + _book('1', '<p>facturusne</p>')),
     "the edition > part 1 has text outside its parts, which isn't read there."),
    (_book('1', _printed_volume('1', _chapter('1', '<p>facturusne</p>'))),
     'the edition > book 1 holds <div type="textpart" subtype="part">, but only poems, chapters, sections and '
     'letters are read there.'),
    (_printed_volume('1', _printed_volume('2', _book('1', '<p>facturusne</p>'))),
     'the edition holds <div type="textpart" subtype="part">, but only books, poems, chapters, sections, acts, '
     'letters and orations are read there.'),
], ids=["an index in a printed volume", "a printed volume's own text", "a printed volume inside a book",
        "a printed volume inside a printed volume"])
def test_a_printed_volume_s_index_or_text_or_one_inside_a_division_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _BOOKS_CHAPTERS_AND_SECTIONS, {}, {})


@pytest.mark.parametrize("paragraph, pieces, added_quotation_marks", [
    ('<p rend="align(indent)"><label place="margin">(11)</label> <reg>at</reg> quem ad modum, iudices, venerunt?</p>',
     (' at quem ad modum, iudices, venerunt?',), ()),
    ('<p>castellaque vi capta complura <label type="alt_section">(9)</label> incendimus.</p>',
     ('castellaque vi capta complura  incendimus.',), ()),
    ('<p rend="align(indent)"><q rend="single"><label type="alt_section">(21)</label> Atqui qualia sunt haec</q></p>',
     ('“ Atqui qualia sunt haec”',),
     (AddedQuotationMark(True, 'single', 0, 0, 1), AddedQuotationMark(False, None, 0, 24, 25))),
], ids=["in the margin", "of another section", "inside a quotation"])
def test_a_label_of_another_numbering_is_left_out_of_its_paragraph(paragraph, pieces, added_quotation_marks):
    assert read_edition(_edition(_section('9', paragraph)), _SECTIONS, {}, {}) == (
        Division('SECT', '9', (_paragraph('9', *pieces, added_quotation_marks=added_quotation_marks),), ()),)


@pytest.mark.parametrize("body, error", [
    (_section('9', '<label type="alt_section">(9)</label><p>incendimus.</p>'),
     "the edition > section 9 holds <label>, which isn't read in a section."),
    (_section('9', '<label place="margin">(9)</label><p>incendimus.</p>'),
     "the edition > section 9 holds <label>, which isn't read in a section."),
    (_section('2', '<p rend="align(indent)"><milestone unit="alt_letter" n="15"/><label>(15)</label> <reg>quid</reg> '
                   'agit, obsecro te, Attica nostra?</p>'),
     "the edition > section 2 > p holds a <label> without a type, which the edition should give one, or the element "
     "that it stands for."),
    (_section('fragments', '<label rend="align(center)">Fragmenta</label><p>condemnatus est</p>'),
     "the edition > section fragments holds a <label> without a type, which the edition should give one, or the "
     "element that it stands for."),
    (_section('1', '<p>aut cui sermoni nos intervenimus? <label type="gloss">PH.</label> Quaesierat ex me</p>'),
     "the edition > section 1 > p holds <label>, which isn't read there."),
    (_section('1', '<label type="speaker">PH.</label><p>Quaesierat ex me</p>'),
     "the edition > section 1 holds <label>, which isn't read in a section."),
    (_section('1', '<l>aut cui sermoni <label type="speaker">PH.</label> Quaesierat ex me</l>'),
     "the edition > section 1 > l holds <label>, which isn't read there."),
    (_section('1', '<p><said><label>CATO.</label> Rem haud sane difficilem.</said></p>'),
     "the edition > section 1 > p holds a <label> without a type, which the edition should give one, or the element "
     "that it stands for."),
    (_section('1', '<p><said who="#Cato">Rem <label>CATO.</label> haud sane difficilem.</said></p>'),
     "the edition > section 1 > p holds a <label> without a type, which the edition should give one, or the element "
     "that it stands for."),
    (_section('1', '<p><said who="#Cato"><milestone unit="chapter" n="2"/><label>CATO.</label> Rem.</said></p>'),
     "the edition > section 1 > p holds a <label> without a type, which the edition should give one, or the element "
     "that it stands for."),
], ids=["a label of another numbering between two parts", "a label in the margin between two parts",
        "a label without a type in a paragraph", "a label without a type straight in a division",
        "a label of another type", "a speaker's label straight in a division", "a speaker's label in a verse",
        "a label without a type first in a said that names no speaker",
        "a label without a type after the text of a said that names its speaker",
        "a label without a type after a milestone in a said that names its speaker"])
def test_a_label_that_isn_t_another_numbering_or_a_speaker_s_in_a_paragraph_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _SECTIONS, {}, {})


def test_a_book_holds_paragraphs_or_line_groups_beside_its_verses():
    edition = _edition(_book('2s', '<head>periocha libri II</head><p>Brutus iure iurando populum adstrinxit</p>')
                       + _book('11', '<l n="452">percussa fide uel pelagi uel tristis Auerni.</l>'
                                     '<lg><l n="453"> <del>namque chaos, caecam quondam sine sidere molem</del> </l>'
                                     '</lg><l n="459">sed quos pulsabat Riphaeum ad Strymona, nerui,</l>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '2s', (_title('2s', 'periocha libri II'),
                                _paragraph('2s', 'Brutus iure iurando populum adstrinxit')), ()),
        Division('BOOK', '11', (
            _verse('452', '11.452', 'percussa fide uel pelagi uel tristis Auerni.'),
            Division('LGRP', None, (_verse('453', '11.453', 'namque chaos, caecam quondam sine sidere molem',
                                           marked_for_deletion=True),), ()),
            _verse('459', '11.459', 'sed quos pulsabat Riphaeum ad Strymona, nerui,')), ()))


def test_a_scene_holds_verses_of_its_own():
    edition = _edition(_act('prologue', _scene('pr', '<milestone unit="card" resp="perseus" n="1"/>'
                                                     '<head>PROLOGVS</head>'
                                                     '<l n="1">Perparvam partem postulat Plautus loci</l>'
                                                     '<lb ed="actscene" n="5"/>'
                                                     '<l n="5">scio rém quidem urbis me ablaturum sine mora;</l>')))

    assert read_edition(edition, _LINES_ONLY, {'prologue': 'PROL'}, {}) == (
        Division('PROL', 'prologue', (Division('SCEN', 'pr', (
            _title('1', 'PROLOGVS'), _verse('1', '1', 'Perparvam partem postulat Plautus loci'),
            _verse('5', '5', 'scio rém quidem urbis me ablaturum sine mora;',
                   milestones=(MilestoneInABlock('line', '5', 0, 0),))), ()),), ()),)


def test_a_line_group_in_a_scene_raises():
    with pytest.raises(ValueError, match="^" + re.escape(
            "the edition > act 1 > scene 1 holds <lg>, which isn't read in a scene.") + "$"):
        read_edition(_edition(_act('1', _scene('1', '<lg><l n="1">Roma est.</l></lg>'))), _LINES_ONLY, {}, {})


@pytest.mark.parametrize("body, cited, divisions", [
    (_book('1', '<l n="780">Thessalis in seros Ditis servaverat usus:</l> <gap reason="omitted"/>'
                '<l n="781">tergeminam cum placat eram Stygiasque supremo</l>'), _BOOKS,
     (Division('BOOK', '1', (
         _verse('780', '1.780', 'Thessalis in seros Ditis servaverat usus:', LostPassage('omitted')),
         _verse('781', '1.781', 'tergeminam cum placat eram Stygiasque supremo')), ()),)),
    (_section('31', '<p>Nam ut sibi duodecim lictores cum fascibus anteire liceret '
                    '<gap reason="lost" rend=". . . . ."/> </p> <gap reason="lost" extent="2 pages"/>'), _SECTIONS,
     (Division('SECT', '31', (_paragraph('31', 'Nam ut sibi duodecim lictores cum fascibus anteire liceret ',
                                         LostPassage('lost'), ' ', LostPassage('lost')),), ()),)),
    (_book('3', '<l n="97">atque oculei partes animantis totius extant.</l><l><gap reason="lost"/></l>'
                '<l n="98">sensum animi certa non esse in parte locatum,</l>'), _BOOKS,
     (Division('BOOK', '3', (_verse('97', '3.97', 'atque oculei partes animantis totius extant.', LostPassage('lost')),
                             _verse('98', '3.98', 'sensum animi certa non esse in parte locatum,')), ()),)),
    ('<l n="165">mersus ut in limo magno sub sideris aestu</l><gap reason="lost" rend=". . . . . . . . ."/>'
     '<l n="166">obuia uibranti carpens grauis aere linguae</l>', _LINES_ONLY,
     (_verse('165', '165', 'mersus ut in limo magno sub sideris aestu', LostPassage('lost')),
      _verse('166', '166', 'obuia uibranti carpens grauis aere linguae'))),
], ids=["a gap after a verse", "a gap after a paragraph", "a verse without n that is only a gap",
        "a gap straight in the edition"])
def test_a_lost_passage_straight_in_a_division_ends_the_verse_or_the_paragraph_right_before_it(body, cited, divisions):
    assert read_edition(_edition(body), cited, {}, {}) == divisions


@pytest.mark.parametrize("body, cited, divisions", [
    (_poem('8', '<gap reason="omitted"/><l n="a"><add>Discutiunt nobis placidos portenta sopores,</add></l>'), _POEMS,
     (Division('POEM', '8', (_verse('a', '8.a', LostPassage('omitted'), 'Discutiunt nobis placidos portenta sopores,',
                                    marks=(EditorialMark('addition', 1, 0, 43),)),), ()),)),
    (_poem('20', '<head>PATER AD FILIUM</head><gap reason="omitted"/>'
                 '<l n="1">debeo et hanc nostris, fili dulcissime, curis</l>'), _POEMS,
     (Division('POEM', '20', (
         _title('20', 'PATER AD FILIUM'),
         _verse('1', '20.1', LostPassage('omitted'), 'debeo et hanc nostris, fili dulcissime, curis')), ()),)),
    (_chapter('1', _section('1', '<gap rend="* * * * * * * * " reason="lost"/> <pb n="p.2"/> '
                                 '<note resp="editor" xml:lang="mul">See p. xxi.</note> '
                                 '<p rend="align(indent)">Annum agens sextum decimum patrem amisit;</p>')),
     ('chapter', 'section'),
     (Division('CHAP', '1', (Division('SECT', '1', (_paragraph('1.1', LostPassage('lost'),
                                                               'Annum agens sextum decimum patrem amisit;'),),
                                      ('See p. xxi.',),
                                      (NoteToCheckAgainstThePage('1.1', 'See p. xxi.', ('outside any block',)),)),),
               ()),)),
], ids=["a gap before a poem's first verse", "a gap after a heading", "a gap before a section's first paragraph"])
def test_a_lost_passage_straight_in_a_division_before_any_part_starts_its_first_verse_or_paragraph(
        body, cited, divisions):
    assert read_edition(_edition(body), cited, {}, {}) == divisions


@pytest.mark.parametrize("body, error", [
    (_act('2', _scene('1', '<sp><speaker>(unknown)</speaker><l><gap reason="lost"/></l></sp>')),
     "the edition > act 2 > scene 1 > sp holds a lost passage with no verse or paragraph right before it, or at its "
     "start right after it, which isn't read there."),
    (_poem('1', '<lg><l n="1">Roma</l></lg><gap reason="lost"/><l n="2">est</l>'),
     "the edition > poem 1 holds a lost passage with no verse or paragraph right before it, or at its start right "
     "after it, which isn't read there."),
    (_book('1', _poem('1', '<l n="1">Roma</l>') + '<gap reason="lost"/>' + _poem('2', '<l n="1">est</l>')),
     "the edition > book 1 holds a lost passage with no verse or paragraph right before it, or at its start right "
     "after it, which isn't read there."),
    (_poem('1', '<gap reason="lost"/><lg><l n="1">Roma</l></lg><l n="2">est</l>'),
     "the edition > poem 1 holds a lost passage with no verse or paragraph right before it, or at its start right "
     "after it, which isn't read there."),
    (_poem('1', '<gap reason="lost"/><head>Carmen</head><l n="1">Roma</l>'),
     "the edition > poem 1 has a title after its text or another title."),
    (_poem('1', '<l n="1">Roma</l><gap/>'), "the edition > poem 1 has a gap whose reason isn't lost, omitted or "
                                            "ellipsis."),
], ids=["a lost line alone in its speech", "a gap after a line group", "a gap between two divisions",
        "a gap before a line group and a verse", "a heading after a gap", "a gap without a reason"])
def test_a_lost_passage_straight_in_a_division_that_belongs_to_no_verse_or_paragraph_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _BOOKS_AND_POEMS, {}, {})


@pytest.mark.parametrize("verse", ['<l>Levis <gap reason="lost"/></l>', '<l><gap reason="lost"/> est</l>'],
                         ids=["before its gap", "after its gap"])
def test_a_verse_without_n_with_text_beside_its_gap_raises_like_any_verse_without_n(verse):
    with pytest.raises(ValueError, match="^" + re.escape("A line in the edition > poem 1 has no n.") + "$"):
        read_edition(_edition(_poem('1', f'<l n="1">Roma</l>{verse}')), _POEMS, {}, {})


def test_a_verse_with_nothing_but_the_lost_passage_before_it_has_no_text():
    with pytest.raises(ValueError, match="^" + re.escape("the edition > poem 1 > l 1 has no text.") + "$"):
        read_edition(_edition(_poem('1', '<gap reason="lost"/><l n="1"> </l>')), _POEMS, {}, {})


@pytest.mark.parametrize("body, cited, divisions", [
    (_book('2', '<head>C. PLINI SECVNDI</head> <head>NATVRALIS HISTORIAE</head> <head>LIBER II</head> '
                '<note place="unspecified">Lib. II.</note>' + _chapter('1', '<p>Mundum et hoc quodcumque</p>')),
     ('book', 'chapter'),
     (Division('BOOK', '2', (_title('2', 'C. PLINI SECVNDI NATVRALIS HISTORIAE LIBER II'),
                             Division('CHAP', '1', (_paragraph('2.1', 'Mundum et hoc quodcumque'),), ())),
               ('Lib. II.',), (NoteToCheckAgainstThePage('2', 'Lib. II.', ('outside any block',)),)),)),
    (_book('7', '<head>C. PLINI SECVNDI</head> <head>LIBRI VII–XV</head> <pb xml:id="v.2.p.1"/> <head>LIBER VII</head>'
           + _chapter('praef', '<p>Mundus</p>')),
     ('book', 'chapter'),
     (Division('BOOK', '7', (_title('7', 'C. PLINI SECVNDI LIBRI VII–XV LIBER VII'),
                             Division('CHAP', 'praef', (_paragraph('7.praef', 'Mundus'),), ())), ()),)),
    (_book('2', '<head rend="align(center)">Paradoxon II</head> <head type="subhead" xml:lang="grc" '
                'rend="align(indent)">ὅτι αὐτάρκης ἡ ἀρετὴ πρὸς εὐδαιμονίαν</head> <head type="subhead" '
                'rend="align(indent)"> <del>In quo virtus sit, ei nihil deesse ad beate vivendum.</del> </head>'
           + _section('16', '<p>nec vero ego M. Regulum aerumnosum nec infelicem putavi;</p>')),
     ('book', 'section'),
     (Division('BOOK', '2', (
         TextBlock('TITL', None, '2', ('Paradoxon II ὅτι αὐτάρκης ἡ ἀρετὴ πρὸς εὐδαιμονίαν  In quo virtus sit, ei '
                                       'nihil deesse ad beate vivendum. ',), False, (),
                   (EditorialMark('deletion', 0, 52, 105),),
                   code_switches=(CodeSwitch('grc', 0, 13, 0, 50),)),
         Division('SECT', '16', (_paragraph('2.16', 'nec vero ego M. Regulum aerumnosum nec infelicem putavi;'),), ())),
               ()),)),
    (_book('2', '<head><del>Liber</del></head> <head>Secundus</head>' + _chapter('1', '<p>Mundum</p>')),
     ('book', 'chapter'),
     (Division('BOOK', '2', (
         TextBlock('TITL', None, '2', ('Liber Secundus',), False, (), (EditorialMark('deletion', 0, 0, 5),)),
         Division('CHAP', '1', (_paragraph('2.1', 'Mundum'),), ())), ()),)),
    (_book('2', '<head xml:lang="grc">ὅτι αὐτάρκης ἡ ἀρετὴ</head>' + _section('16', '<p>nec vero ego</p>')),
     ('book', 'section'),
     (Division('BOOK', '2', (
         TextBlock('TITL', None, '2', ('ὅτι αὐτάρκης ἡ ἀρετὴ',), False, (),
                   code_switches=(CodeSwitch('grc', 0, 0, 0, 20),)),
         Division('SECT', '16', (_paragraph('2.16', 'nec vero ego'),), ())), ()),)),
], ids=["three headings, then a note", "headings with a page break between them",
        "a Greek heading in the row, and a Latin one marked for deletion",
        "a first heading marked for deletion and one that isn't", "a Greek heading alone"])
def test_the_headings_in_a_row_at_a_division_s_top_in_latin_or_greek_are_one_title_with_a_space_between_each_two(
        body, cited, divisions):
    assert read_edition(_edition(body), cited, {}, {}) == divisions


def test_a_cited_division_with_only_a_heading_is_its_title_alone():
    edition = _edition(_book('1', '<head>Liber I</head>') + _book('2', '<l n="1">Roma est.</l>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '1', (_title('1', 'Liber I'),), ()),
        Division('BOOK', '2', (_verse('1', '2.1', 'Roma est.'),), ()))


@pytest.mark.parametrize("body, error", [
    (_book('2', '<head>C. PLINI SECVNDI</head>' + _chapter('1', '<p>Mundum</p>') + '<head>LIBER II</head>'),
     "the edition > book 2 has a title after its text or another title."),
    (_poem('1', '<sp><speaker>Damon</speaker><speaker>Alphesiboeus</speaker><l n="1">Roma</l></sp>'),
     "the edition > poem 1 > sp has a title after its text or another title."),
], ids=["a heading after the first part", "two speakers"])
def test_a_heading_after_its_division_s_first_part_or_a_second_speaker_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _BOOKS_CHAPTERS_AND_SECTIONS, {}, {})


@pytest.mark.parametrize("title_page, first_part, divisions", [
    ('<head rend="align(center)">M. Tulli Ciceroni in Q. Caecilium Oratio</head> '
     '<head rend="align(center)">Quae Divinatio Dicitur</head> ',
     _section('1', '<p rend="align(indent)"><milestone n="1" unit="chapter"/> <reg>si</reg> quis vestrum, iudices</p>'),
     (Division('SECT', '1', (_paragraph('1', ' si quis vestrum, iudices',
                                        milestones=(MilestoneInABlock('chapter', '1', 0, 0),)),), ()),)),
    ('<docAuthor>Flavius Vopiscus Syracusius</docAuthor>',
     _chapter('1', '<p><milestone unit="section" n="1"/> Hilaribus, quibus omnia festa</p>'),
     (Division('CHAP', '1', (_paragraph('1', ' Hilaribus, quibus omnia festa',
                                        milestones=(MilestoneInABlock('section', '1', 0, 0),)),), ()),)),
], ids=["two headings", "an author's name"])
def test_the_edition_s_title_page_before_its_first_part_is_left_out(title_page, first_part, divisions):
    assert read_edition(_edition(title_page + first_part), _BOOKS_CHAPTERS_AND_SECTIONS, {}, {}) == divisions


def test_a_commentary_beside_the_edition_is_left_out():
    edition = ET.fromstring('<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="commentary">'
                            '<div type="textpart" subtype="book" n="1"><list type="simple">'
                            '<item>Praefatur poeta argumentum. <bibl n="Luc. 1.1">1</bibl></item></list></div></div>'
                            '<div xml:lang="lat" type="edition">'
                            + _book('1', '<l n="1">Bella per Emathios plus quam civilia campos</l>')
                            + '</div></body></text></TEI>')

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '1', (_verse('1', '1.1', 'Bella per Emathios plus quam civilia campos'),), ()),)


def test_acts_of_scenes_hold_speeches_whose_speakers_take_the_reference_of_their_first_line():
    edition = _edition(_act('prologue', _scene('pr', '<milestone unit="card" n="1"/>'
                                                     '<sp><speaker>Mercvrivs</speaker><l n="1">Vt vos</l>'
                                                     '<lb ed="actscene" n="5"/><l n="2">emundis</l></sp>'))
                       + _act('1', _scene('1', '<sp><speaker>Sosia</speaker><lg><l n="153">Qui me</l></lg></sp>')))

    assert read_edition(edition, _LINES_ONLY, {'prologue': 'PROL'}, {}) == (
        Division('PROL', 'prologue', (
            Division('SCEN', 'pr', (
                Division('SPCH', None, (
                    _title('1', 'Mercvrivs'), _verse('1', '1', 'Vt vos'),
                    _verse('2', '2', 'emundis', milestones=(MilestoneInABlock('line', '5', 0, 0),))), ()),), ()),), ()),
        Division('ACT', '1', (
            Division('SCEN', '1', (
                Division('SPCH', None, (_title('153', 'Sosia'),
                                        Division('LGRP', None, (_verse('153', '153', 'Qui me'),), ())), ()),), ()),),
                 ()))


def test_the_editors_additions_are_read_where_they_are_and_marked():
    edition = _edition(_book('1', _chapter('1', _section('1', '<p>Hoc <add>ab</add> illo.</p>')))
                       + _book('2', _chapter('1', _section('1', '<p>Erus Amphitruo<add>st</add> occupatus.</p>'))))

    first = _paragraph('1.1.1', 'Hoc ab illo.', marks=(EditorialMark('addition', 0, 4, 6),))
    second = _paragraph('2.1.1', 'Erus Amphitruost occupatus.', marks=(EditorialMark('addition', 0, 14, 16),))
    assert read_edition(edition, _BOOKS_CHAPTERS_AND_SECTIONS, {}, {}) == (
        Division('BOOK', '1', (Division('CHAP', '1', (Division('SECT', '1', (first,), ()),), ()),), ()),
        Division('BOOK', '2', (Division('CHAP', '1', (Division('SECT', '1', (second,), ()),), ()),), ()))


def test_an_addition_after_a_lost_passage_is_found_in_the_piece_after_it():
    edition = _edition(_poem('1', '<l n="1">quo <gap reason="omitted"/> te <add>avortisti</add>?</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_verse('1', '1.1', 'quo ', LostPassage('omitted'), ' te avortisti?',
                                      marks=(EditorialMark('addition', 2, 4, 13),)),), ()),)


def test_a_word_that_the_edition_marks_for_deletion_inside_a_verse_is_read_and_marked():
    edition = _edition(_poem('1', '<l n="237"> <del>vicimus</del> vi feroces.</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_verse('237', '1.237', ' vicimus vi feroces.',
                                      marks=(EditorialMark('deletion', 0, 1, 8),)),), ()),)


def test_an_abbreviation_is_read_without_its_expansion_and_a_line_break_separates_words():
    edition = _edition(_poem('1', '<l n="1">coicerent si <abbr>exercituru\'s<expan> <ex>exerciturus es'
                                  '</ex> </expan></abbr>, quaeso</l><l n="2">Quid hoc sit<lb/>hominis?</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_verse('1', '1.1', "coicerent si exercituru's, quaeso",
                                      expansions=(Expansion('exerciturus es', 0, 13, 25),)),
                               _verse('2', '1.2', 'Quid hoc sit hominis?')), ()),)


def test_sic_and_a_correction_of_the_editors_are_read_and_marked():
    edition = _edition(_poem('8', '<l n="19">quod ut superbo <corr>provoces</corr> ab inguine,</l>')
                       + _poem('9', '<l n="1">lapides ac tela <sic>coicerent</sic></l>')
                       + _poem('10', '<p>Milia passuum <sic>XV</sic>.</p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '8', (_verse('19', '8.19', 'quod ut superbo provoces ab inguine,',
                                      marks=(EditorialMark('correction', 0, 16, 24),)),), ()),
        Division('POEM', '9', (_verse('1', '9.1', 'lapides ac tela coicerent',
                                      marks=(EditorialMark('sic', 0, 16, 25),)),), ()),
        Division('POEM', '10', (_paragraph('10', 'Milia passuum XV.', marks=(EditorialMark('sic', 0, 14, 16),)),), ()))


def test_an_omitted_passage_is_a_lost_passage_with_its_reason_in_a_verse_or_a_paragraph():
    edition = _edition(_poem('1', '<l n="45">deorum <gap reason="omitted"/> architectus</l>'
                                  '<p>tamen <gap reason="lost"/> Caesar</p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_verse('45', '1.45', 'deorum ', LostPassage('omitted'), ' architectus'),
                               _paragraph('1', 'tamen ', LostPassage('lost'), ' Caesar')), ()),)


def test_an_ellipsis_is_an_omitted_passage_wherever_it_is_in_a_verse_or_a_paragraph():
    edition = _edition(_poem('1', '<l n="12"><gap reason="ellipsis" rend=" . . . "/> nam istis qui linguam</l>'
                                  '<p>quos Traianus impensius diligebat,\n<gap reason="ellipsis"/>\n</p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_verse('12', '1.12', LostPassage('omitted'), ' nam istis qui linguam'),
                               _paragraph('1', 'quos Traianus impensius diligebat,\n', LostPassage('omitted'), '\n')),
                 ()),)


def test_a_regularized_word_outside_a_choice_is_read_as_its_text_and_nothing_is_kept_of_its_tag():
    edition = _edition(_section('1', '<p rend="align(indent)"><milestone n="1" unit="chapter"/> <reg>credo</reg> ego '
                                     'vos, <q><reg>iudices</reg>, mirari</q></p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph('1', ' credo ego vos, “iudices, mirari”', added_quotation_marks=(
            AddedQuotationMark(True, None, 0, 16, 17), AddedQuotationMark(False, None, 0, 32, 33)),
                                          milestones=(MilestoneInABlock('chapter', '1', 0, 0),)),), ()),)


def test_names_unclear_letters_and_words_tagged_as_words_are_read_as_their_text_and_a_blank_space_as_nothing():
    edition = _edition(_poem('1', '<l n="940">Ythalonimualoniuthsicorathi<unclear>i</unclear>sthymhim</l>'
                                  '<l n="1199">Quae rés? iam diu édepol sápientiám tuam <space/> haéc quidem '
                                  'abusast.</l><p><name>Curius</name> Dentatus <persName key="Sulla">dictatore '
                                  'Sulla</persName> <placeName key="Bithynia">Bithynia</placeName> <persName n="2">'
                                  '<forename full="yes">Romulus</forename> <surname full="yes">Siluius</surname>'
                                  '</persName> <addName full="yes">Priscum</addName> <genName full="yes">Uolesi filio'
                                  '</genName> <w>volvitque vices</w></p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (
            _verse('940', '1.940', 'Ythalonimualoniuthsicorathiisthymhim'),
            _verse('1199', '1.1199', 'Quae rés? iam diu édepol sápientiám tuam  haéc quidem abusast.'),
            _paragraph('1', 'Curius Dentatus dictatore Sulla Bithynia Romulus Siluius Priscum Uolesi filio volvitque '
                            'vices')), ()),)


def test_a_note_outside_any_block_is_one_to_check_against_the_page_with_its_division_s_reference_and_single_spaces():
    edition = _edition(
        _book('1', _poem('21', '<note resp="perseus">Desunt cetera 18-20.</note><l n="1">Aureli,</l>'))
        + _book('2', '<l n="62">ne seriem rerum scindere cogar, erunt.</l><note n="margin">1. A — K — IAN — F</note>'
                     '<note resp="editor">vulg. \n  <l n="546"><del>qua nimium placui,</del></l>\n</note>'))

    assert read_edition(edition, ('book', 'poem'), {}, {}) == (
        Division('BOOK', '1', (
            Division('POEM', '21', (_verse('1', '1.21.1', 'Aureli,'),), ('Desunt cetera 18-20.',), (
                NoteToCheckAgainstThePage('1.21', 'Desunt cetera 18-20.', ('outside any block',)),)),), ()),
        Division('BOOK', '2', (_verse('62', '2.62', 'ne seriem rerum scindere cogar, erunt.'),),
                 ('1. A — K — IAN — F', 'vulg. \n  qua nimium placui,'), (
                     NoteToCheckAgainstThePage('2', '1. A — K — IAN — F', ('outside any block',)),
                     NoteToCheckAgainstThePage('2', 'vulg. qua nimium placui,', ('outside any block',)))))


@pytest.mark.parametrize("note, text, shapes", [
    ('<note n="Marg" place="unspecified" anchored="true">135</note>', '135', ('marginal',)),
    ('<note type="margin" place="unspecified" anchored="true">A.U.C. 287</note>', 'A.U.C. 287', ('marginal',)),
    ('<note place="marg"><hi rend="italics">LO</hi></note>', 'LO', ('marginal',)),
    ('<note place="unspecified" anchored="true">Mane V | supplendos censet Sudhausius: <quote rend="blockquote">'
     '<l>temptat et ipse gemens</l></quote></note>', 'Mane V | supplendos censet Sudhausius: temptat et ipse gemens',
     ('holding a verse or a paragraph',)),
    ('<note><p>est A</p></note>', 'est A', ('holding a verse or a paragraph',)),
    ('<note place="margin">vulg. <l>temptat</l></note>', 'vulg. temptat',
     ('marginal', 'holding a verse or a paragraph')),
], ids=["marginal by its n, in any case", "marginal by its type", "marginal by its place", "holding a verse",
        "holding a paragraph", "marginal and holding a verse"])
def test_a_block_s_note_that_is_marginal_or_holds_a_verse_or_a_paragraph_is_one_to_check_against_the_page(
        note, text, shapes):
    edition = _edition(_poem('1', f'<l n="467">mene{note} vale<note>Cf. v. 12</note></l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_verse('467', '1.467', 'mene vale', notes=(text, 'Cf. v. 12'),
                                      notes_to_check_against_the_page=(
                                          NoteToCheckAgainstThePage('1.467', text, shapes),)),), ()),)


@pytest.mark.parametrize("verse, text, notes_to_check_against_the_page", [
    ('L. Quin<note>Quin ... T: suppl. Peyron</note><add>ctius</add> pater', 'L. Quinctius pater',
     (NoteToCheckAgainstThePage('1.1', 'Quin ... T: suppl. Peyron', ('between two letters',)),)),
    ('sub terris toto<note>toto d.</note><note>die om. E</note>die.', 'sub terris totodie.',
     (NoteToCheckAgainstThePage('1.1', 'toto d.', ('between two letters',)),
      NoteToCheckAgainstThePage('1.1', 'die om. E', ('between two letters',)))),
    ('consu<note>consulatum B</note><pb n="156"/>latum', 'consulatum',
     (NoteToCheckAgainstThePage('1.1', 'consulatum B', ('between two letters',)),)),
    ('sinum Corinthiacum<note type="margin" place="unspecified">6</note>LXXXV', 'sinum CorinthiacumLXXXV',
     (NoteToCheckAgainstThePage('1.1', '6', ('marginal', 'between two letters')),)),
    ('tradit Iuba<note>Iuba om. D</note> praetermissa<note>praetermissa R</note>, ait<note>ait E</note>',
     'tradit Iuba praetermissa, ait', ()),
    ('<note>Ait A</note>Ait <note>Roma B</note>Roma—<note>est C</note>est', 'Ait Roma—est', ()),
], ids=["inside a word, before an addition", "two in a row", "before a page break", "a marginal one",
        "before a space, before a sign and at its block's end", "at its block's start, after a space and after a sign"])
def test_a_note_between_two_letters_of_its_block_is_one_to_check_against_the_page(
        verse, text, notes_to_check_against_the_page):
    poem = cast(Division, read_edition(_edition(_poem('1', f'<l n="1">{verse}</l>')), _POEMS, {}, {})[0])
    block = cast(TextBlock, poem.parts[0])

    assert (block.name, block.notes_to_check_against_the_page) == (text, notes_to_check_against_the_page)


def test_a_note_between_a_letter_and_a_lost_passage_or_an_added_mark_is_none_to_check_against_the_page():
    edition = _edition(_poem('1', '<l n="1">et levis<note>levis A</note><gap reason="lost"/>que</l>'
                                  '<l n="2">ait<note>ait B</note><q>est</q></l>'))

    poem = cast(Division, read_edition(edition, _POEMS, {}, {})[0])
    assert [block.notes_to_check_against_the_page for block in poem.parts] == [(), ()]


@pytest.mark.parametrize("note, text, notes_to_check_against_the_page", [
    ('<note>dupondium sicel <note place="marg">L</note> quibus</note>', 'dupondium sicel L quibus', ()),
    ('<note>cf. <note><l>temptat et ipse gemens</l></note></note>', 'cf. temptat et ipse gemens',
     (NoteToCheckAgainstThePage('1.467', 'cf. temptat et ipse gemens', ('holding a verse or a paragraph',)),)),
], ids=["a marginal note inside a note that isn't marginal", "a verse in a note inside a note"])
def test_a_note_inside_a_note_is_read_as_text_of_the_note_that_holds_it(note, text, notes_to_check_against_the_page):
    edition = _edition(_poem('1', f'<l n="467">mene{note} vale</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_verse('467', '1.467', 'mene vale', notes=(text,),
                                      notes_to_check_against_the_page=notes_to_check_against_the_page),), ()),)


def test_a_note_with_a_lemma_is_about_the_last_words_before_it_that_match_the_lemma():
    edition = _edition(_poem('1', '<p>cum tot, cum<note><app><lem>cum</lem></app> quom A</note> summi oratores</p>'
                                  '<p>Postea, cum ut hoc intellegatis'
                                  '<note><app><lem>postea cum ut... intellegatis</lem></app> ut om. P</note>'
                                  ' cum<note><w type="lemma">quod</w> quod vos</note>'
                                  '<note><app><lem>nemo ... cum</lem></app> nemo B</note>'
                                  '<note><app><lem/></app> om. C</note>.</p>'
                                  '<p>et levis est<note><app><lem>et levis ... levis est</lem></app> om. D</note></p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (
            _paragraph('1', 'cum tot, cum summi oratores', notes=(Note('cum quom A', 'cum', LemmaMatch(0, 9, 12)),)),
            _paragraph('1', 'Postea, cum ut hoc intellegatis cum.', notes=(
                Note('postea cum ut... intellegatis ut om. P', 'postea cum ut... intellegatis', LemmaMatch(0, 0, 31)),
                Note('quod quod vos', 'quod'), Note('nemo ... cum nemo B', 'nemo ... cum'), Note('om. C', ''))),
            _paragraph('1', 'et levis est', notes=(Note('et levis ... levis est om. D', 'et levis ... levis est'),)),
        ), ()),)


def test_two_dots_or_more_spaced_or_not_even_across_lines_stand_for_the_words_that_a_lemma_leaves_out():
    edition = _edition(_poem('1', '<l n="53">unus in hoc nemo est populo,'
                                  '<note><app><lem>nemo . . populo</lem></app> populo vix est</note></l>'
                                  '<l n="55">ille ego Romanus vates'
                                  '<note><app><lem>ille .\n          . vates</lem></app> om. A</note></l>'
                                  '<l n="59">quia me meruisse videbam'
                                  '<note><app><lem>quia . . . videbam</lem></app> quoniam videbar</note></l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (
            _verse('53', '1.53', 'unus in hoc nemo est populo,',
                   notes=(Note('nemo . . populo populo vix est', 'nemo . . populo', LemmaMatch(0, 12, 27)),)),
            _verse('55', '1.55', 'ille ego Romanus vates',
                   notes=(Note('ille .\n          . vates om. A', 'ille .\n          . vates', LemmaMatch(0, 0, 22)),)),
            _verse('59', '1.59', 'quia me meruisse videbam',
                   notes=(Note('quia . . . videbam quoniam videbar', 'quia . . . videbam', LemmaMatch(0, 0, 24)),)),
        ), ()),)


def test_one_dot_in_a_lemma_is_punctuation_and_leaves_out_no_words():
    edition = _edition(_poem('1', '<l n="1">tum Roma, tum Caesar'
                                  '<note><app><lem>Roma. Caesar</lem></app> om. B</note></l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (
            _verse('1', '1.1', 'tum Roma, tum Caesar', notes=(Note('Roma. Caesar om. B', 'Roma. Caesar'),)),
        ), ()),)


def test_an_abbreviation_in_a_choice_is_read_as_printed_with_the_edition_s_expansion_over_its_characters():
    edition = _edition(_poem('1', '<l n="176"><choice><abbr>locutu\'s</abbr><expan>locutu<ex>s e</ex>s</expan>'
                                  '</choice> ilico</l><l n="177"><del><choice> <abbr>L.</abbr> '
                                  '<expan>L<ex>ucio</ex></expan> </choice></del> Sulla</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_verse('176', '1.176', "locutu's ilico", expansions=(Expansion('locutus es', 0, 0, 8),)),
                               _verse('177', '1.177', 'L. Sulla', marks=(EditorialMark('deletion', 0, 0, 2),),
                                      expansions=(Expansion('Lucio', 0, 0, 2),))), ()),)


def test_a_choice_of_two_spellings_is_read_as_printed_with_the_regularized_one_over_its_characters():
    edition = _edition(_book('3', '<l n="234">nec calor est quisquam, cui non sit mixtus et <choice><reg>aer</reg>'
                                  '<orig>aër</orig></choice>;</l><l n="235">nec <choice><orig>Larissaeus</orig>'
                                  '<reg>Larisaeus</reg></choice> Achilles,</l>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '3', (
            _verse('234', '3.234', 'nec calor est quisquam, cui non sit mixtus et aër;',
                   regularized_spellings=(RegularizedSpelling('aer', 0, 46, 49),)),
            _verse('235', '3.235', 'nec Larissaeus Achilles,',
                   regularized_spellings=(RegularizedSpelling('Larisaeus', 0, 4, 14),))), ()),)


def test_a_choice_of_a_misprint_and_its_correction_is_read_as_corrected_with_the_misprint_over_its_characters():
    edition = _edition(_book('12', '<l n="211">inclusit patribusque dedit <choice><sic>gesture</sic> '
                                   '<corr>gestare</corr></choice> Latinis.</l>')
                       + _book('13', '<p><choice><sic>Exempium</sic> <corr>exemplum</corr></choice>  Epicuri referam.'
                                     '</p><p>eadem rerum disparilitas quae <choice><corr>fuit</corr><sic>fruit</sic>'
                                     '</choice> in illis</p><p>uxor grave accesserat <choice> <corr>incentivum</corr> '
                                     '<sic>incentivu</sic> </choice>, germanitate</p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '12', (_verse('211', '12.211', 'inclusit patribusque dedit gestare Latinis.',
                                       misprints=(Misprint('gesture', 0, 27, 34),)),), ()),
        Division('BOOK', '13', (
            _paragraph('13', 'exemplum  Epicuri referam.', misprints=(Misprint('Exempium', 0, 0, 8),)),
            _paragraph('13', 'eadem rerum disparilitas quae fuit in illis', misprints=(Misprint('fruit', 0, 30, 34),)),
            _paragraph('13', 'uxor grave accesserat incentivum, germanitate',
                       misprints=(Misprint('incentivu', 0, 22, 32),))), ()))


def test_a_deletion_in_a_misprint_s_correction_is_read_with_the_misprint_over_the_correction_s_characters():
    edition = _edition(_book('26', '<p>a Marcello ei traditae erant, <choice> <sic>habuit;</sic> '
                                   '<corr><del>habuit</del>:</corr> </choice> postea rem impigre</p>')
                       + _book('40', '<p>si non impetrassent, tum separatim <choice> <sic>cos</sic> '
                                     '<corr><del>eos</del></corr> </choice> ab illis se consulturos.</p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '26', (_paragraph('26', 'a Marcello ei traditae erant, habuit: postea rem impigre',
                                           marks=(EditorialMark('deletion', 0, 30, 36),),
                                           misprints=(Misprint('habuit;', 0, 30, 37),)),), ()),
        Division('BOOK', '40', (_paragraph('40', 'si non impetrassent, tum separatim eos ab illis se consulturos.',
                                           marks=(EditorialMark('deletion', 0, 35, 38),),
                                           misprints=(Misprint('cos', 0, 35, 38),)),), ()))


def test_a_regularized_word_in_an_addition_is_no_spelling_beside_the_addition_s_text():
    edition = _edition(_section('35', '<p><add><reg>quid</reg> fac</add>erem, si</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '35', (_paragraph('35', 'quid facerem, si', marks=(EditorialMark('addition', 0, 0, 8),)),),
                 ()),)


def test_a_page_break_is_left_out_wherever_it_is_and_one_inside_a_word_leaves_it_whole():
    root = ET.fromstring('<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><pb n="1"/><div type="edition">'
                         '<pb n="2"/>' + _book('1', '<pb n="3"/><head>Liber</head>' + _chapter('1', _section('1', (
                             '<pb n="4"/><p>plurima beneficia, sum<pb n="160"/>ma</p>'))))
                         + '</div></body></text></TEI>')

    assert read_edition(root, _BOOKS_CHAPTERS_AND_SECTIONS, {}, {}) == (
        Division('BOOK', '1', (_title('1', 'Liber'), Division('CHAP', '1', (
            Division('SECT', '1', (_paragraph('1.1.1', 'plurima beneficia, summa'),), ()),), ())), ()),)


def test_the_heading_with_the_works_title_straight_in_the_edition_is_left_out():
    edition = _edition('<head>Amores</head>' + _book('1', _poem('1', '<l n="1">Arma gravi numero</l>')))

    assert read_edition(edition, _BOOKS_AND_POEMS, {}, {}) == (
        Division('BOOK', '1', (Division('POEM', '1', (_verse('1', '1.1.1', 'Arma gravi numero'),), ()),), ()),)


@pytest.mark.parametrize("before", ['<lb/>', '<milestone unit="card" n="1"/>', '<pb n="1"/><lb/>'],
                         ids=["a line break", "a milestone", "a page break and a line break"])
def test_the_heading_with_the_works_title_is_left_out_after_what_is_left_out_between_parts_too(before):
    edition = _edition(f'{before}<head>Ciris</head><l n="1">Etsi me uario</l>')

    assert read_edition(edition, _LINES_ONLY, {}, {}) == (_verse('1', '1', 'Etsi me uario'),)


def test_a_milestone_of_a_second_numbering_of_chapters_is_left_out():
    edition = _edition(_section('42', '<milestone unit="alt_chapter" n="13"/><p>Iam de artificiis</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '42', (_paragraph('42', 'Iam de artificiis'),), ()),)


def test_verses_straight_in_the_edition_are_cited_by_their_n():
    edition = _edition('<pb xml:id="p.103"/><l n="1"><milestone unit="alt" n="1"/>Tempus ad hoc</l><lb/>'
                       '<l n="2">omne fuit Musae</l>')

    assert read_edition(edition, _LINES_ONLY, {}, {}) == (_verse('1', '1', 'Tempus ad hoc'),
                                                      _verse('2', '2', 'omne fuit Musae'))


def test_speeches_straight_in_the_edition_hold_their_verses():
    edition = _edition('<milestone n="1" unit="card"/><pb n="p.51"/>'
                       '<sp><speaker>Hecvba</speaker><l n="1">Quicumque regno fidit</l></sp>'
                       '<milestone n="2" unit="card"/><sp><speaker>Chorvs</speaker><l n="67">Non rude vulgus</l></sp>')

    assert read_edition(edition, _LINES_ONLY, {}, {}) == (
        Division('SPCH', None, (_title('1', 'Hecvba'), _verse('1', '1', 'Quicumque regno fidit')), ()),
        Division('SPCH', None, (_title('67', 'Chorvs'), _verse('67', '67', 'Non rude vulgus')), ()))


def test_a_milestone_between_the_divisions_of_the_edition_starts_the_next_block_and_breaks_there_are_left_out():
    edition = _edition('<head>ORATIO CVM SENATVI GRATIAS EGIT</head><milestone n="1" unit="chapter"/>'
                       + _section('1', '<p>Si, patres conscripti</p>') + '<lb/><pb n="2"/>'
                       + _section('2', '<p>quod si parentes</p>') + '<milestone n="2" unit="chapter"/>'
                       + _section('3', '<p>nec enim plus</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph('1', 'Si, patres conscripti',
                                          milestones=(MilestoneInABlock('chapter', '1', 0, 0),)),), ()),
        Division('SECT', '2', (_paragraph('2', 'quod si parentes'),), ()),
        Division('SECT', '3', (_paragraph('3', 'nec enim plus',
                                          milestones=(MilestoneInABlock('chapter', '2', 0, 0),)),), ()))


def test_a_milestone_of_a_section_or_a_chapter_is_kept_at_its_place_in_the_text_and_another_unit_s_left_out():
    edition = _edition(_book('2', '<p>Contra gravis. <milestone unit="section" n="3"/><milestone unit="section" n="4"/>'
                                  'Mali etiam <milestone unit="card" n="2"/>est. '
                                  '<milestone unit="chapter" n="2"/></p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '2', (_paragraph('2', 'Contra gravis. Mali etiam est. ', milestones=(
            MilestoneInABlock('section', '3', 0, 15), MilestoneInABlock('section', '4', 0, 15),
            MilestoneInABlock('chapter', '2', 0, 31))),), ()),)


def test_a_line_break_of_the_old_count_by_act_and_scene_is_a_space_and_the_start_of_a_line_and_another_ed_s_a_space():
    edition = _edition(_act('2', _scene('2', '<sp><speaker>Sosia</speaker>'
                                             '<l n="577">domi ego sum, inquam, écquid audis? <lb ed="actscene" n="30"/>'
                                             'et apud te adsum Sosia idem.</l>'
                                             '<lb ed="TLN" n="578"/><l n="578">satin hoc plane</l></sp>')))

    assert read_edition(edition, _LINES_ONLY, {}, {}) == (
        Division('ACT', '2', (Division('SCEN', '2', (Division('SPCH', None, (
            _title('577', 'Sosia'),
            _verse('577', '577', 'domi ego sum, inquam, écquid audis?  et apud te adsum Sosia idem.',
                   milestones=(MilestoneInABlock('line', '30', 0, 37),)),
            _verse('578', '578', 'satin hoc plane')), ()),), ()),), ()),)


def test_a_line_of_the_old_count_after_a_speaker_starts_the_first_verse_and_one_after_the_last_verse_follows_it():
    edition = _edition(_act('1', _scene('1', '<sp><speaker>Mercvrivs</speaker><lb ed="actscene" n="275"/>'
                                             '<l n="277">Perge, Nox, ut occepisti</l><lb ed="actscene" n="280"/></sp>'
                                             '<sp><speaker>Sosia</speaker><l n="278">Optume.</l></sp>')))

    assert read_edition(edition, _LINES_ONLY, {}, {}) == (
        Division('ACT', '1', (Division('SCEN', '1', (
            Division('SPCH', None, (_title('277', 'Mercvrivs'), _verse(
                '277', '277', 'Perge, Nox, ut occepisti',
                milestones=(MilestoneInABlock('line', '275', 0, 0), MilestoneInABlock('line', '280', 1, 0)))), ()),
            Division('SPCH', None, (_title('278', 'Sosia'), _verse('278', '278', 'Optume.')), ())), ()),), ()),)


def test_a_milestone_of_a_unit_that_the_dataset_leaves_out_may_stand_inside_a_division_of_that_unit():
    edition = _edition(_book('frag', '<milestone unit="book" n="frag"/><p>Hildebertus Cenomanensis</p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', 'frag', (_paragraph('frag', 'Hildebertus Cenomanensis'),), ()),)


@pytest.mark.parametrize("division, error", [
    (_book('1', '<p>Antiochia et <milestone unit="sectin" n="5"/>Alexandria</p>'),
     "the edition > book 1 > p holds <milestone unit=\"sectin\">, a unit in none of the walker's lists."),
    (_book('1', '<milestone unit="alt_chpater" n="13"/><p>Antiochia et Alexandria</p>'),
     "the edition > book 1 holds <milestone unit=\"alt_chpater\">, a unit in none of the walker's lists."),
    (_book('1', '<p>Antiochia <lb ed="TNL" n="5"/>et Alexandria</p>'),
     "the edition > book 1 > p holds <lb ed=\"TNL\">, an ed in none of the walker's lists."),
    (_book('1', '<p>Antiochia <milestone unit="section"/>et Alexandria</p>'),
     "A section's <milestone> in the edition > book 1 > p has no n."),
    (_book('1', '<milestone unit="chapter" n=""/><p>Antiochia et Alexandria</p>'),
     "A chapter's <milestone> in the edition > book 1 has no n."),
    (_book('1', '<l n="1">Antiochia <lb ed="actscene"/>et Alexandria</l>'),
     "A line's <lb> in the edition > book 1 > l 1 has no n."),
    (_section('28', '<p>illa <milestone unit="section" n="29(fr)"/>vero</p>'),
     "the edition > section 28 holds <milestone unit=\"section\" n=\"29(fr)\">, but a section can't hold the start of "
     "another section."),
    (_chapter('3', _section('1', '<p>Sed <milestone unit="chapter" n="4"/>ego</p>')),
     "the edition > chapter 3 holds <milestone unit=\"chapter\" n=\"4\">, but a chapter can't hold the start of "
     "another chapter."),
], ids=["an unknown unit in a block", "an unknown unit between parts", "an unknown ed of a line break",
        "a section without an n", "a chapter with an empty n", "a line without an n", "a section in a section",
        "a chapter in a section of a chapter"])
def test_a_milestone_raises_on_a_unit_or_an_ed_of_no_list_on_a_kept_one_without_an_n_and_inside_its_own_unit(
        division, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(division), _BOOKS_CHAPTERS_AND_SECTIONS, {}, {})


def test_titles_and_paragraphs_read_what_verses_read():
    edition = _edition(_poem('1', '<head>Roma <gap reason="lost"/> <add>est</add></head>'
                                  '<p>Fabula<note>Nota.</note> <q>docet</q><lb/>hominem <del>bene</del>.'
                                  '<milestone unit="para"/></p>')
                       + _poem('2', '<p><del>Fabula docet.</del></p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (
            TextBlock('TITL', None, '1', ('Roma ', LostPassage('lost'), ' est'), False, (),
                      (EditorialMark('addition', 2, 1, 4),)),
            _paragraph('1', 'Fabula “docet” hominem bene.', notes=('Nota.',),
                       marks=(EditorialMark('deletion', 0, 23, 27),),
                       added_quotation_marks=(AddedQuotationMark(True, None, 0, 7, 8),
                                              AddedQuotationMark(False, None, 0, 13, 14)))),
                 ()),
        Division('POEM', '2', (TextBlock('PARA', None, '2', ('Fabula docet.',), True, ()),), ()))


def test_a_numeral_that_the_edition_tags_is_marked_also_inside_what_the_editor_marks():
    edition = _edition(_book('3', _chapter('2', _section('3', '<p>anguste <sic><num>xv</num> milia</sic> militum, '
                                                              '<del>circiter <num>d</num></del> equites</p>'))))

    assert read_edition(edition, _BOOKS_CHAPTERS_AND_SECTIONS, {}, {}) == (
        Division('BOOK', '3', (Division('CHAP', '2', (Division('SECT', '3', (_paragraph(
            '3.2.3', 'anguste xv milia militum, circiter d equites',
            marks=(EditorialMark('sic', 0, 8, 16), EditorialMark('deletion', 0, 26, 36)),
            numerals=(Numeral(0, 8, 10, ()), Numeral(0, 35, 36, ()))),), ()),), ()),), ()),)


def test_a_tagged_numeral_has_each_value_that_its_n_and_its_value_state_as_the_edition_types_them():
    edition = _edition(_chapter('1', '<p>anno <num value="0120">CXX</num>, HS <num n="unclear">cccↄ</num> et '
                                     '<num n="15" value="XV">xv</num> et <num>x</num></p>'))

    assert read_edition(edition, _CHAPTERS, {}, {}) == (
        Division('CHAP', '1', (_paragraph(
            '1', 'anno CXX, HS cccↄ et xv et x',
            numerals=(Numeral(0, 5, 8, ('0120',)), Numeral(0, 13, 17, ('unclear',)), Numeral(0, 21, 23, ('15', 'XV')),
                      Numeral(0, 27, 28, ()))),), ()),)


def test_an_editorial_mark_around_a_page_break_and_a_quotation_is_one_mark():
    edition = _edition(_poem('1', '<p>tum <add>ma<pb n="2"/>gis <q>ait</q></add> ille</p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_paragraph('1', 'tum magis “ait” ille', marks=(EditorialMark('addition', 0, 4, 15),),
                                          added_quotation_marks=(AddedQuotationMark(True, None, 0, 10, 11),
                                                                 AddedQuotationMark(False, None, 0, 14, 15))),), ()),)


def test_typography_in_capitals_is_read_as_its_text_and_a_line_of_the_old_count_between_speeches_starts_the_next():
    edition = _edition(_act('1', _scene('1', '<sp><speaker>Lygdamus</speaker><l n="29"><hi rend="uppercase">Lygdamus '
                                             'hic</hi> <emph rend="uppercase">situs</emph> est</l></sp>'
                                             '<lb ed="actscene" n="5"/>'
                                             '<sp><speaker>Neaera</speaker><l n="30">dolor</l></sp>')))

    assert read_edition(edition, _LINES_ONLY, {}, {}) == (
        Division('ACT', '1', (Division('SCEN', '1', (
            Division('SPCH', None, (_title('29', 'Lygdamus'), _verse('29', '29', 'Lygdamus hic situs est')), ()),
            Division('SPCH', None, (_title('30', 'Neaera', milestones=(MilestoneInABlock('line', '5', 0, 0),)),
                                    _verse('30', '30', 'dolor')), ())), ()),), ()),)


def test_small_capitals_are_read_as_their_text():
    edition = _edition(_poem('1', '<p>sed pessimum remanet. <hi rend="smallcaps">Vale.</hi></p>'
                                  '<p>tribuno plebis rogante <emph rend="smallcaps"><reg>velitis</reg> ivbeatisne'
                                  '</emph> Fidulii</p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_paragraph('1', 'sed pessimum remanet. Vale.'),
                               _paragraph('1', 'tribuno plebis rogante velitis ivbeatisne Fidulii')), ()),)


def test_italics_and_bold_are_read_as_their_text_in_the_range_of_their_element_and_a_quotation_s_with_its_marks():
    edition = _edition(_poem('1', '<p>suadentibus <hi rend="italics">namque</hi> amicis, <emph rend="italic">ne</emph> '
                                  '<hi rend="ital">exspectas</hi> <hi rend="bold">vitium</hi></p>'
                                  '<p>faces: <q rend="italic">Hic quaerite Troiam;</q> <quote rend="merge; italic">'
                                  'oderint</quote> <q rend="single">ave</q></p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (
            _paragraph('1', 'suadentibus namque amicis, ne exspectas vitium',
                       renditions=(Rendition('italic', 0, 12, 18), Rendition('italic', 0, 27, 29),
                                   Rendition('italic', 0, 30, 39), Rendition('bold', 0, 40, 46))),
            _paragraph('1', 'faces: “Hic quaerite Troiam;” oderint “ave”',
                       added_quotation_marks=(AddedQuotationMark(True, None, 0, 7, 8),
                                              AddedQuotationMark(False, None, 0, 28, 29),
                                              AddedQuotationMark(True, 'single', 0, 38, 39),
                                              AddedQuotationMark(False, None, 0, 42, 43)),
                       renditions=(Rendition('italic', 0, 7, 29), Rendition('italic', 0, 30, 37)))), ()),)


def test_italics_inside_italics_are_two_ranges():
    edition = _edition(_poem('1', '<p><emph rend="italic">uidelicet <hi rend="italic">uitium</hi> est</emph></p>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '1', (_paragraph('1', 'uidelicet uitium est', renditions=(
            Rendition('italic', 0, 0, 20), Rendition('italic', 0, 10, 16))),), ()),)


def test_an_overline_or_a_box_around_a_numeral_s_letters_and_an_overline_in_a_numeral_s_rend_are_read_in_their_ranges():
    edition = _edition(_chapter('1', '<p>ut Mucianus tradit, <hi rend="overline">CCCCL</hi> de HS '
                                     '<num rend="smallcaps; overline">dc</num>, eique <emph rend="box"><num>cccc</num>'
                                     '</emph> in singulos annos</p>'))

    assert read_edition(edition, _CHAPTERS, {}, {}) == (
        Division('CHAP', '1', (_paragraph(
            '1', 'ut Mucianus tradit, CCCCL de HS dc, eique cccc in singulos annos',
            numerals=(Numeral(0, 32, 34, ()), Numeral(0, 42, 46, ())),
            renditions=(Rendition('overline', 0, 20, 25), Rendition('overline', 0, 32, 34),
                        Rendition('box', 0, 42, 46))),), ()),)


def test_a_numeral_s_typed_overlines_and_frame_are_renditions_of_its_letters_and_its_numeral_characters_letters():
    edition = _edition(_chapter('1', '<p>domum <num n="35,000" rend="smallcaps">x̅x̅x̅v̅</num> emit HS '
                                     '<num n="13,400,000" rend="smallcaps">|ⅽ̅ⅹ̅ⅹ̅ⅹ̅ⅰ̅ⅰ̅ⅰ̅ⅰ̅|</num>, solutione HS '
                                     '<num n="20,600" rend="smallcaps">ⅹ̅ⅹ̅dc</num> equites '
                                     '<num rend="smallcaps">∞ ⅰↄ ⅽⅽⅽ</num></p>'))

    assert read_edition(edition, _CHAPTERS, {}, {}) == (
        Division('CHAP', '1', (_paragraph(
            '1', 'domum xxxv emit HS cxxxiiii, solutione HS xxdc equites ∞ iↄ ccc',
            numerals=(Numeral(0, 6, 10, ('35,000',)), Numeral(0, 19, 27, ('13,400,000',)),
                      Numeral(0, 42, 46, ('20,600',)), Numeral(0, 55, 63, ())),
            renditions=(Rendition('overline', 0, 6, 10), Rendition('box', 0, 19, 27),
                        Rendition('overline', 0, 42, 44))),), ()),)


@pytest.mark.parametrize("typography, error", [
    ('latam <hi rend="overline">CCCXXV.</hi>',
     "the edition > chapter 1 > p holds <hi rend=\"overline\"> around 'CCCXXV.', but only a numeral's letters are "
     "read under an overline or in a box."),
    ('eique <emph rend="box">quadringenta</emph> in annos',
     "the edition > chapter 1 > p holds <emph rend=\"box\"> around 'quadringenta', but only a numeral's letters are "
     "read under an overline or in a box."),
], ids=["an overline", "a box"])
def test_an_overline_or_a_box_around_anything_but_a_numeral_s_letters_raises(typography, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_chapter('1', f'<p>{typography}</p>')), _CHAPTERS, {}, {})


def test_a_word_of_a_numeral_s_rend_but_overline_and_smallcaps_raises():
    with pytest.raises(ValueError, match="^" + re.escape(
            "the edition > chapter 1 > p holds <num rend=\"smallcaps; italic\">, but only overline and smallcaps are "
            "read in a numeral's rend.") + "$"):
        read_edition(_edition(_chapter('1', '<p>de HS <num rend="smallcaps; italic">dc</num></p>')), _CHAPTERS, {}, {})


def test_a_roman_numeral_character_outside_a_numeral_raises():
    with pytest.raises(ValueError, match="^" + re.escape(
            "the edition > chapter 1 > p has a Roman numeral character outside a <num>, in 'equites ⅽⅽⅽ fecit', which "
            "isn't read yet.") + "$"):
        read_edition(_edition(_chapter('1', '<p>additis equites ⅽⅽⅽ fecit</p>')), _CHAPTERS, {}, {})


@pytest.mark.parametrize("paragraph, words", [
    ('a Gadibus |<hi rend="overline">XIII</hi>|. Lusitania', 'Gadibus |XIII|. Lusitania'),
    ('templum HS |<hi rend="overline">CCCC</hi><note>CCCC J.</note>| manibus', 'HS |CCCC| manibus'),
    ('a Gadibus |<hi rend="overline">XIII</hi> passuum', 'Gadibus |XIII passuum'),
    ('a Gadibus <hi rend="overline">XIII</hi>| passuum', 'Gadibus XIII| passuum'),
    ('HS |<hi rend="overline">CXLVII</hi><note><hi rend="overline">CXLVII</hi>| J.</note> domo', 'HS |CXLVII domo'),
], ids=["two bars", "two bars through a note", "a bar before it", "a bar after it", "its other bar in a note"])
def test_a_bar_that_touches_an_overline_outside_a_numeral_raises(paragraph, words):
    with pytest.raises(ValueError, match="^" + re.escape(
            f"the edition > chapter 1 > p has a bar that touches an overline outside a <num>, in {words!r}, which "
            f"isn't read yet.") + "$"):
        read_edition(_edition(_chapter('1', f'<p>{paragraph}</p>')), _CHAPTERS, {}, {})


def test_a_title_in_a_sentence_is_read_as_its_text_in_its_range_in_greek_too():
    edition = _edition(_book('1', '<p>qui in <title>Oratore</title> tuo caves</p>'
                                  '<p>librum abstuli <title> <foreign xml:lang="grc">Νίκωνος περὶ Πολυφαγίας</foreign> '
                                  '</title>. O medicum</p>'
                                  '<p>scripta <title xml:lang="grc">Ἁλιευτικὰ</title> et</p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '1', (
            _paragraph('1', 'qui in Oratore tuo caves', work_titles=(WorkTitle(0, 7, 14),)),
            _paragraph('1', 'librum abstuli  Νίκωνος περὶ Πολυφαγίας . O medicum',
                       code_switches=(CodeSwitch('grc', 0, 16, 0, 39),), work_titles=(WorkTitle(0, 15, 40),)),
            _paragraph('1', 'scripta Ἁλιευτικὰ et', code_switches=(CodeSwitch('grc', 0, 8, 0, 17),),
                       work_titles=(WorkTitle(0, 8, 17),))), ()),)


def test_a_date_is_read_as_its_text_in_its_range_with_its_when_where_it_has_one():
    edition = _edition(_book('1', '<p>Filiolo me auctum scito <date when="-0065">L. Iulio Caesare, C. Marcio Figulo '
                                  'consulibus</date>, <date>pridie Kal. Febr.</date></p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '1', (_paragraph(
            '1', 'Filiolo me auctum scito L. Iulio Caesare, C. Marcio Figulo consulibus, pridie Kal. Febr.',
            dates=(Date('-0065', 0, 24, 69), Date(None, 0, 71, 88))),), ()),)


def test_a_citation_is_read_as_its_quotations_with_its_source_and_a_source_in_an_empty_bibl_s_n_at_its_place():
    edition = _edition(_chapter('4', '<p><cit> <bibl>Lactant. Div.\n Inst. 5.18.4</bibl> <quote>Vult plane virtus '
                                     'honorem<gap reason="lost"/> . Quam tamen</quote> </cit></p>'
                                     '<p><cit> <bibl/> <quote>Nostrae contra duo decim tabulae</quote> </cit></p>'
                                     '<p><cit><quote rend="spacing">commentarios scripsit</quote></cit></p>'
                                     '<p>benedicti, <bibl n="Eph. IV, 30."/> nolite contristare</p>'
                                     '<p><bibl n="Ies. V, 4."/> decursum thesaurum</p>'
                                     '<p>habere thesaurum. <bibl n="Matth. VI. 21."/></p>'))

    assert read_edition(edition, _CHAPTERS, {}, {}) == (
        Division('CHAP', '4', (
            _paragraph('4', '  Vult plane virtus honorem', LostPassage('lost'), ' . Quam tamen ',
                       citations=(Citation('Lactant. Div. Inst. 5.18.4', 0, 0, 2, 14),)),
            _paragraph('4', '  Nostrae contra duo decim tabulae '),
            _paragraph('4', 'commentarios scripsit'),
            _paragraph('4', 'benedicti,  nolite contristare',
                       sources_of_the_words_after=(SourceOfTheWordsAfter('Eph. IV, 30.', 0, 11),)),
            _paragraph('4', ' decursum thesaurum',
                       sources_of_the_words_after=(SourceOfTheWordsAfter('Ies. V, 4.', 0, 0),)),
            _paragraph('4', 'habere thesaurum. ',
                       sources_of_the_words_after=(SourceOfTheWordsAfter('Matth. VI. 21.', 0, 18),))), ()),)


def test_a_citation_s_bibl_with_text_and_an_n_gives_its_source_once():
    edition = _edition(_section('5', '<p>Et rursus: <cit><quote>Pura nec obtunsis per caelum cornibus ibit.</quote> '
                                     '<bibl n="Verg. G. 432">Verg. G. 432</bibl></cit> Solebat autem.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '5', (_paragraph(
            '5', 'Et rursus: Pura nec obtunsis per caelum cornibus ibit.  Solebat autem.',
            citations=(Citation('Verg. G. 432', 0, 11, 0, 55),)),), ()),)


def test_an_empty_bibl_straight_in_a_chapter_is_left_out():
    edition = _edition(_chapter('4', '<p>deo materia</p><bibl n="Cap. V."/><p>Sed deus deus est</p>'))

    assert read_edition(edition, _CHAPTERS, {}, {}) == (
        Division('CHAP', '4', (_paragraph('4', 'deo materia'), _paragraph('4', 'Sed deus deus est')), ()),)


@pytest.mark.parametrize("chapter, where", [
    ('<p><bibl>Priscian 6.1.5</bibl> hoc iudicium sic exspectatur</p>', 'the edition > chapter 4 > p'),
    ('<p>deo materia</p><bibl>Cap. V.</bibl><p>Sed deus deus est</p>', 'the edition > chapter 4'),
], ids=["in a paragraph", "straight in a chapter"])
def test_a_bibl_with_text_outside_a_cit_raises(chapter, where):
    with pytest.raises(ValueError, match="^" + re.escape(
            f"{where} holds a <bibl> with text outside a <cit>, which isn't read, since only a <cit> ties a source to "
            f"its words.") + "$"):
        read_edition(_edition(_chapter('4', chapter)), _CHAPTERS, {}, {})


@pytest.mark.parametrize("paragraph, error", [
    ('inminentes <hi rend="italics">ad</hi><hi rend="italics">Capuam</hi> esse',
     "the edition > book 1 > p has two italic elements that touch inside a word, in 'inminentes adCapuam esse', which "
     "can only be the edition's mistake."),
    ('cum <hi rend="italics">alii manendum in Romanae</hi><pb n="256"/><hi rend="italics">societatis</hi> fide',
     "the edition > book 1 > p has two italic elements that touch inside a word, in 'in Romanaesocietatis fide', "
     "which can only be the edition's mistake."),
    ('non ignobiliorem <hi rend="overline">IIII</hi><hi rend="overline">CCCLXXXX</hi> passuum',
     "the edition > book 1 > p has two overline elements that touch inside a word, in "
     "'ignobiliorem IIIICCCLXXXX passuum', which can only be the edition's mistake."),
    ('inminentes <hi rend="smallcaps">ad</hi><hi rend="smallcaps">Capuam</hi> esse',
     "the edition > book 1 > p has two smallcaps elements that touch inside a word, in 'inminentes adCapuam esse', "
     "which can only be the edition's mistake."),
    ('inminentes <emph rend="uppercase">AD</emph><hi rend="uppercase">CAPVAM</hi> esse',
     "the edition > book 1 > p has two uppercase elements that touch inside a word, in 'inminentes ADCAPVAM esse', "
     "which can only be the edition's mistake."),
], ids=["two italics", "through a page break", "two overlines", "two in small capitals", "two in capitals"])
def test_two_elements_of_one_rendition_that_touch_inside_a_word_raise(paragraph, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_book('1', f'<p>{paragraph}</p>')), _BOOKS, {}, {})


def test_two_elements_of_two_renditions_that_touch_inside_a_word_are_read():
    edition = _edition(_book('1', '<p>lacte et <hi rend="bold">Fdha</hi><hi rend="italics">v</hi> late</p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '1', (_paragraph('1', 'lacte et Fdhav late', renditions=(
            Rendition('bold', 0, 9, 13), Rendition('italic', 0, 13, 14))),), ()),)


def test_two_elements_of_one_rendition_that_end_and_start_at_the_same_place_of_two_pieces_are_read():
    edition = _edition(_book('1', '<p><hi rend="italics">adque</hi><gap reason="lost"/>ille <hi rend="italics">facit'
                                  '</hi></p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '1', (_paragraph('1', 'adque', LostPassage('lost'), 'ille facit', renditions=(
            Rendition('italic', 0, 0, 5), Rendition('italic', 2, 5, 10))),), ()),)


@pytest.mark.parametrize("paragraph, text, renditions", [
    ('ausuros <hi rend="italics">fuisse —</hi><hi rend="italics">socios</hi> esse', 'ausuros fuisse —socios esse',
     (Rendition('italic', 0, 8, 16), Rendition('italic', 0, 16, 22))),
    ('ausuros <hi rend="italics">fuisse</hi><hi rend="italics">, socios</hi> esse', 'ausuros fuisse, socios esse',
     (Rendition('italic', 0, 8, 14), Rendition('italic', 0, 14, 22))),
], ids=["a sign at the first one's end", "a sign at the second one's start"])
def test_two_elements_of_one_rendition_that_touch_at_a_sign_are_read(paragraph, text, renditions):
    assert read_edition(_edition(_book('1', f'<p>{paragraph}</p>')), _BOOKS, {}, {}) == (
        Division('BOOK', '1', (_paragraph('1', text, renditions=renditions),), ()),)


@pytest.mark.parametrize("typography, opening_tag", [
    ('<hi rend="sup">2</hi>', '<hi rend="sup">'),
    ('<hi rend="7">milia</hi>', '<hi rend="7">'),
    ('<hi>milia</hi>', '<hi rend="">'),
], ids=["a superscript", "a 7", "no rend"])
def test_typography_of_another_rend_raises(typography, opening_tag):
    with pytest.raises(ValueError, match=re.escape(
            f"the edition > poem 1 > l 1 holds {opening_tag}, but only uppercase, smallcaps, italic, italics, ital, "
            f"bold, overline and box typography is read there.")):
        read_edition(_edition(_poem('1', f'<l n="1">sunt {typography} passuum</l>')), _POEMS, {}, {})


@pytest.mark.parametrize("body, cited, error", [
    (_poem('1', '<l n="1">Roma <foreign>est</foreign></l>'), _POEMS,
     "the edition > poem 1 > l 1 holds <foreign>, which isn't read there."),
    (_poem('1', '<l n="1"><gap reason="illegible"/></l>'), _POEMS, "the edition > poem 1 > l 1 has a gap whose reason "
                                                                  "isn't lost, omitted or ellipsis."),
    (_poem('1', 'Roma est.<l n="1">Roma</l>'), _POEMS, "the edition > poem 1 has text outside its parts"),
    (_poem('1', '<l>Roma est.</l>'), _POEMS, "A line in the edition > poem 1 has no n."),
    ('<div type="textpart" subtype="poem"><l n="1">Roma</l></div>', _POEMS, "A poem in the edition has no n."),
    (_book('1', _poem('1', '<l n="1">Roma</l>')) + _poem('2', '<l n="1">est</l>'), _POEMS,
     "the edition holds books and poems, but only one kind of division is read in the edition."),
    (_poem('1', _book('1', '<l n="1">Roma</l>')), _POEMS,
     'the edition > poem 1 holds <div type="textpart" subtype="book">, but only poems are read there.'),
    (_book('1', _book('2', _poem('1', '<l n="1">Roma</l>'))), _POEMS,
     'the edition > book 1 holds <div type="textpart" subtype="book">, but only poems, chapters, sections and letters '
     'are read there.'),
    ('<div type="textpart" subtype="actio" n="1"><p>Roma</p></div>', _POEMS,
     'the edition holds <div type="textpart" subtype="actio">, but only books, poems, chapters, sections, acts, '
     'letters and orations are read there.'),
    (_poem('1', '<lg><sp><speaker>Damon</speaker><l n="1">Roma</l></sp></lg>'), _POEMS,
     "the edition > poem 1 > lg holds <sp>, which isn't read in a line group."),
    (_poem('1', '<lg><p>Roma est.</p></lg>'), _POEMS, "the edition > poem 1 > lg holds <p>, which isn't read in a line "
                                                      "group."),
    (_poem('1', '<l n="1">Roma</l><head>Carmen</head>'), _POEMS, "the edition > poem 1 has a title after its text or "
                                                                 "another title."),
    (_poem('1', '<l n="1"> </l>'), _POEMS, "the edition > poem 1 > l 1 has no text."),
    (_section('1', '<p>Roma est.</p><p> </p>'), _SECTIONS, "the edition > section 1 > p has no text."),
    (_poem('1', '<note>Desunt cetera.</note>'), _POEMS, "the edition > poem 1 has no text."),
    (_section('praef', '<head>Ausonius Gregorio filio sal.</head><p n="pr">En umquam vidisti</p>'), _LINES_ONLY,
     "the edition > section praef > p would have no reference, with no cited division above it."),
    (_book('1', '<head>Praefatio</head>'), _LINES_ONLY, "the edition > book 1 has no text."),
    ('', _POEMS, "the edition has no text."),
    (_book('1', _poem('1', '<l n="1">Roma</l>') + _chapter('1', _section('1', '<p>est</p>'))), _POEMS,
     "the edition > book 1 holds chapters and poems, but only one kind of division is read in the book."),
    (_book('1', _chapter('1', _section('1', '<l n="1">Roma</l>'))), _BOOKS_CHAPTERS_AND_SECTIONS,
     "the edition > book 1 > chapter 1 > section 1 holds <l n=\"1\">, but a numbered verse is read in a section or a "
     "chapter only where the work's configuration types the division as a poem."),
    (_book('1', _chapter('1', _chapter('2', _section('1', '<p>Roma</p>')))), _BOOKS_CHAPTERS_AND_SECTIONS,
     'the edition > book 1 > chapter 1 holds <div type="textpart" subtype="chapter">, but only sections are read '
     'there.'),
    (_scene('1', '<sp><speaker>Sosia</speaker><l n="1">Roma</l></sp>'), _LINES_ONLY,
     'the edition holds <div type="textpart" subtype="scene">, but only books, poems, chapters, sections, acts, '
     'letters and orations are read there.'),
    ('<div type="textpart" subtype="act">' + _scene('1', '<sp><l n="1">Roma</l></sp>') + '</div>', _LINES_ONLY,
     "An act in the edition has no n."),
    (_poem('1', '<sp><speaker>Sosia</speaker></sp>'), _POEMS, "the edition > poem 1 > sp has no text."),
    (_poem('1', '<l n="1">Roma <expan>est</expan></l>'), _POEMS,
     "the edition > poem 1 > l 1 holds <expan>, which isn't read there."),
    (_poem('1', '<l n="1"><abbr>L.</abbr> Sulla</l>'), _POEMS,
     "the edition > poem 1 > l 1 holds an <abbr> without an <expan>, which isn't read there."),
    (_poem('1', '<l n="1">Roma<note><app><lem>Roma</lem></app> <w type="lemma">Roma</w> A</note></l>'), _POEMS,
     "the edition > poem 1 > l 1 holds a note with 2 lemmas, but only one is read there."),
    (_poem('1', '<l n="1">Roma</l><note><app><lem>Roma</lem></app> A</note>'), _POEMS,
     "the edition > poem 1 holds a note with a lemma outside a verse, title or paragraph, which isn't read there."),
    (_poem('1', '<l n="1"><persName>BYRRHIA, <roleName>servus.</roleName></persName></l>'), _POEMS,
     "the edition > poem 1 > l 1 holds <roleName>, which isn't read there."),
    (_poem('1', '<l n="245">ubí fuisti? ubí <choice><expan><abbr>lustratu\'s</abbr><ex>lustratus es</ex></expan>'
                '</choice>?</l>'), _POEMS,
     "the edition > poem 1 > l 245 holds a <choice> of <expan>, which isn't read there."),
    (_book('40', '<p>tum separatim <choice> <sic>cos</sic> <corr><add>eos</add></corr> </choice> ab illis</p>'), _BOOKS,
     "the edition > book 40 > p holds <add>, which isn't read there."),
    (_poem('1', '<l n="234">mixtus et <choice><reg>aer</reg><orig><del>aër</del></orig></choice>;</l>'), _POEMS,
     "the edition > poem 1 > l 234 holds <del>, which isn't read there."),
    (_poem('1', '<l n="1"><choice><abbr>locutu<hi rend="uppercase">\'</hi>s</abbr><expan>locutus es</expan>'
                '</choice></l>'), _POEMS, "the edition > poem 1 > l 1 holds <hi>, which isn't read there."),
    (_poem('1', '<l n="1"><choice><abbr>locutu\'s<expan>locutus es</expan></abbr><expan>locutus es</expan>'
                '</choice></l>'), _POEMS, "the edition > poem 1 > l 1 holds <expan>, which isn't read there."),
    (_poem('1', '<l n="1"><choice>locutu\'s <abbr>locutu\'s</abbr><expan>locutus es</expan></choice></l>'), _POEMS,
     "the edition > poem 1 > l 1 has text outside its parts, which isn't read there."),
    (_poem('1', '<l n="1">Roma</l>') + '<head>Quae Divinatio Dicitur</head>' + _poem('2', '<l n="1">est</l>'), _POEMS,
     "the edition holds <head>, which isn't read in the edition."),
    (_poem('1', '<l n="1">Roma</l>') + '<docAuthor>Flavius Vopiscus Syracusius</docAuthor>'
     + _poem('2', '<l n="1">est</l>'), _POEMS, "the edition holds <docAuthor>, which isn't read in the edition."),
    (_act('front', '<l n="cast">Roma</l>'), _LINES_ONLY,
     "the edition > act front holds <l>, which isn't read in an act."),
    (_poem('1', '<lg><l n="1">Roma</l></lg>' + _poem('2', '<l n="1">est</l>')), _POEMS,
     "the edition > poem 1 holds divisions and <lg>, but only divisions or text of its own are read in a poem, not "
     "both."),
    (_poem('1', _poem('2', '<l n="1">Roma</l>') + '<sp><speaker>Fictor</speaker><l n="2">est</l></sp>'), _POEMS,
     "the edition > poem 1 holds divisions and <sp>, but only divisions or text of its own are read in a poem, not "
     "both."),
    (_book('1', '<l n="1">Roma</l>' + _poem('1', '<l n="1">est</l>')), _BOOKS_AND_POEMS,
     "the edition > book 1 holds divisions and <l>, but only divisions or text of its own are read in a book, not "
     "both."),
    (_book('1', _chapter('1', '<p>Roma</p>' + _section('1', '<p>est</p>'))), _BOOKS_CHAPTERS_AND_SECTIONS,
     "the edition > book 1 > chapter 1 holds divisions and <p>, but only divisions or text of its own are read in a "
     "chapter, not both."),
    (_poem('1', _poem('2', '<l n="1">Roma</l>') + '<l n="1">est</l>'), _POEMS,
     "the edition > poem 1 holds divisions and <l>, but only divisions or text of its own are read in a poem, not "
     "both."),
    ('<note>Desunt cetera.</note>' + _poem('1', '<l n="1">Roma</l>'), _POEMS,
     "the edition holds <note>, which isn't read in the edition."),
    ('<lg><l n="1">Roma</l></lg>', _LINES_ONLY, "the edition holds <lg>, which isn't read in the edition."),
    ('<p>Roma est.</p>', _LINES_ONLY, "the edition holds <p>, which isn't read in the edition."),
    ('<l n="1">Roma</l>' + _poem('1', '<l n="1">est</l>'), _POEMS,
     "the edition holds divisions and <l>, but only divisions or text of its own are read in the edition, not both."),
], ids=["an element in a verse that isn't read",
        "a gap for another reason", "text outside a verse", "a verse without n", "a poem without n",
        "books and poems at the top", "a book in a poem", "a book in a book", "another subtype",
        "a speech in a line group", "a paragraph in a line group",
        "a title after a verse",
        "a verse without text", "a paragraph of white space", "a poem without text",
        "a paragraph under no division that the edition cites",
        "a heading without text under no division that the edition cites",
        "an empty edition", "a book of poems and chapters", "a numbered verse in a section", "a chapter in a chapter",
        "a scene at the top", "an act without n", "a speech without what is said",
        "an expansion outside an abbreviation", "an abbreviation without its expansion", "a note with two lemmas",
        "a note with a lemma between verses",
        "a role in a name", "a choice of an expansion alone", "an addition in a choice's correction",
        "a deletion in a choice's printed spelling", "an element in a choice's abbreviation",
        "an expansion in a choice's abbreviation",
        "text in a choice outside its readings", "a heading after the edition's first part",
        "an author's name after the edition's first part",
        "a verse in an act",
        "a poem of a line group and poems", "a poem of poems and a speech",
        "a book of verses and poems", "a chapter of paragraphs and sections", "a poem of poems and verses",
        "a note in the edition", "a line group in the edition", "a paragraph in the edition",
        "an edition of verses and poems"])
def test_a_structure_that_isnt_read_raises(body, cited, error):
    with pytest.raises(ValueError, match=re.escape(error)):
        read_edition(_edition(body), cited, {}, {})


@pytest.mark.parametrize("body, cited, error", [
    ('<l n="455">per quas revexi nobilem regum manum 455</l>', (),
     "the edition > l 455 has a digit in its text, in 'manum 455', which can only be the edition's mistake."),
    (_chapter('2', '<p>Fuit vir forma conspicuus, ingenio 1 clarus</p>'), ('chapter',),
     "the edition > chapter 2 > p has a digit in its text, in 'ingenio 1 clarus', which can only be the edition's "
     "mistake."),
    (_chapter('9', '<p>exclamatque a1nens dolore</p>'), ('chapter',),
     "the edition > chapter 9 > p has a digit in its text, in 'exclamatque a1nens dolore', which can only be the "
     "edition's mistake."),
], ids=["a verse", "a paragraph", "inside a word"])
def test_a_digit_in_the_text_of_a_verse_or_a_paragraph_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


@pytest.mark.parametrize("body, cited, error", [
    (_book('1', '<l n="18">signa nec Arctoos ausim spirare <note target="n.v.1.342.1" place="unspecified" '
                'anchored="true"/> triumphos</l>'), _BOOKS,
     "the edition > book 1 > l 18 holds an empty note, which the edition should fill or leave out."),
    (_poem('1', '<l n="6">ne populum extrema totiens exoret <note n="1"/> harena,</l>'), _POEMS,
     "the edition > poem 1 > l 6 holds an empty note, which the edition should fill or leave out."),
    (_poem('1', '<l n="6">ne populum extrema totiens exoret <note n="1"> </note> harena,</l>'), _POEMS,
     "the edition > poem 1 > l 6 holds an empty note, which the edition should fill or leave out."),
    (_book('7', '<l n="308">messe Coroniam, Baccho Glisanta colentes.</l><note target="n.v.2.154.3" '
                'place="unspecified" anchored="true"/>'), _BOOKS,
     "the edition > book 7 holds an empty note, which the edition should fill or leave out."),
], ids=["the call of a note whose text is written somewhere else", "the call of a note that the edition lacks",
        "a note of whitespace alone", "between two verses"])
def test_an_empty_note_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


@pytest.mark.parametrize("body, cited, error", [
    (_chapter('2', '<p>dulci tamen oblectabat solacio, ali-\n quando se victurum</p>'), _CHAPTERS,
     "the edition > chapter 2 > p has a hyphen after a letter in its text, in 'solacio, ali- quando', which can only "
     "be the edition's mistake."),
    (_chapter('2', '<p>ut simulanti trans-\n</p>'), _CHAPTERS,
     "the edition > chapter 2 > p has a hyphen after a letter in its text, in 'simulanti trans-', which can only be "
     "the edition's mistake."),
    (_chapter('34', '<p>quos circummunitos superius demonstra-\\ imus, eruptionem</p>'), _CHAPTERS,
     "the edition > chapter 34 > p has a hyphen after a letter in its text, in 'superius demonstra-\\\\ imus,', which "
     "can only be the edition's mistake."),
    (_poem('10', '<l n="6">et hoc negat Tryphonis-aemuli domum</l>'), _POEMS,
     "the edition > poem 10 > l 6 has a hyphen after a letter in its text, in 'negat Tryphonis-aemuli domum', which "
     "can only be the edition's mistake."),
    (_poem('10', '<l n="6">et hoc negat Tryphonis- aemuli</l>'), _POEMS,
     "the edition > poem 10 > l 6 has a hyphen after a letter in its text, in 'negat Tryphonis- aemuli', which can "
     "only be the edition's mistake."),
], ids=["in a paragraph, before a letter of its next line", "at the end of a paragraph",
        "in a paragraph, before a sign", "in a verse, before a letter", "in a verse, before a space and a letter"])
def test_a_hyphen_after_a_letter_in_a_paragraph_or_with_a_letter_next_in_a_verse_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


def test_a_hyphen_after_a_space_or_a_sign_in_a_paragraph_is_read():
    edition = _edition(_chapter('2', '<p>Roma - ut ait -, levis (-) est.</p>'))

    assert read_edition(edition, _CHAPTERS, {}, {}) == (
        Division('CHAP', '2', (_paragraph('2', 'Roma - ut ait -, levis (-) est.'),), ()),)


def test_a_hyphen_at_the_end_of_a_verse_or_before_a_sign_in_it_and_one_in_a_heading_are_read():
    edition = _edition(_poem('11', '<head>LIBRI I-VI</head><l n="11">horribile aequor, ulti-</l>'
                                   '<l n="12">mosque Britannos -, et</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '11', (_title('11', 'LIBRI I-VI'), _verse('11', '11.11', 'horribile aequor, ulti-'),
                                _verse('12', '11.12', 'mosque Britannos -, et')), ()),)


@pytest.mark.parametrize("body, cited, error", [
    (_chapter('97', '<p>Thapsitanis HS |X̅X̅, conventui eorum</p>'), _CHAPTERS,
     "the edition > chapter 97 > p has a combining mark in its text, in 'HS |X̅X̅, conventui', which isn't "
     "read yet."),
    (_poem('1', '<l n="983">quid me <gap reason="lost"/> am me rog&#x0323;ạs?</l>'), _POEMS,
     "the edition > poem 1 > l 983 has a combining mark in its text, in 'me rog̣ạs?', which isn't read yet."),
    (_poem('1', '<head>LIBER X̅</head><l n="1">Roma</l>'), _POEMS,
     "the edition > poem 1 > head has a combining mark in its text, in 'LIBER X̅', which isn't read yet."),
    (_poem('1', '<sp><speaker>ME̅NAECHMVS</speaker><l n="1">Roma</l></sp>'), _POEMS,
     "the edition > poem 1 > sp > speaker has a combining mark in its text, in 'ME̅NAECHMVS', which isn't read yet."),
    (_chapter('1', '<p>tradit HS <num>∞\u0305</num></p>'), _CHAPTERS,
     "the edition > chapter 1 > p has a combining mark in its text, in 'HS ∞\u0305', which isn't read yet."),
], ids=["in a paragraph", "in a verse", "in a heading", "in a speaker", "in a numeral, an overline after no letter"])
def test_a_combining_mark_in_the_text_of_any_block_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


@pytest.mark.parametrize("body, cited, error", [
    (_book('3', '<p>munimentum libertati, <choice><sic>[rem</sic><corr>rem</corr></choice><choice>'
                '<sic>intermissam]</sic><corr>intermissam</corr></choice> repararent, cum interim</p>'), _BOOKS,
     "the edition > book 3 > p has a correction that touches a letter outside its <choice>, in "
     "'libertati, remintermissam repararent,', which can only be the edition's mistake."),
    (_book('25', '<p>in Siciliam eos traduci atque ibi militare, <choice><sic>done</sic> <corr>donec</corr></choice>in '
                 'Italia bellum esset</p>'), _BOOKS,
     "the edition > book 25 > p has a correction that touches a letter outside its <choice>, in "
     "'militare, donecin Italia', which can only be the edition's mistake."),
    (_poem('1', '<l n="1">Itáque póstquam est Ó<choice><corr>Orcho</corr><sic>rcho</sic></choice> tráditús '
                'thesaúro,</l>'), _POEMS,
     "the edition > poem 1 > l 1 has a correction that touches a letter outside its <choice>, in "
     "'est ÓOrcho tráditús', which can only be the edition's mistake."),
    (_book('32', '<p>Romanorum autem honoris causa <choice><sic>Peraeaj</sic><corr>Peraean</corr></choice><pb n="87"/>'
                 '<choice><sic>IThodiis</sic><corr>Rhodiis</corr></choice> et naves Attalo</p>'), _BOOKS,
     "the edition > book 32 > p has a correction that touches a letter outside its <choice>, in "
     "'causa PeraeanRhodiis et', which can only be the edition's mistake."),
], ids=["against another correction", "against the word after it", "against the letter before it",
        "through a page break"])
def test_a_correction_that_touches_a_letter_outside_its_choice_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


def test_a_correction_whose_sign_touches_a_letter_outside_its_choice_is_read():
    edition = _edition(_book('4', '<p>quas quantasque res C. Canuleium <choice><sic>adgressum!</sic>'
                                  '<corr>adgressum—</corr></choice><choice><sic>conluvionem</sic>'
                                  '<corr>conluuionem</corr></choice> gentium</p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '4', (_paragraph('4', 'quas quantasque res C. Canuleium adgressum—conluuionem gentium',
                                          misprints=(Misprint('adgressum!', 0, 33, 43),
                                                     Misprint('conluvionem', 0, 43, 54))),), ()),)


@pytest.mark.parametrize("misprint, correction", [
    ('[rem', 'rem'), ('intermissam]', 'intermissam'), ('[turbarum', 'turbarum'), ('seditionum]', 'seditionum'),
    ('[consulum', 'consulum'), ('horum].', 'horum.'), ('[iam', 'iam'), ('propinquum]', 'propinquum'),
    ('hoste]', 'hoste'), ('creatus.]', 'creatus.'), ('[rem', 'rem ')])
def test_a_correction_that_only_takes_a_square_bracket_out_of_its_misprint_raises(misprint, correction):
    edition = _edition(_book('4', f'<p>nisi forte <choice><sic>{misprint}</sic> <corr>{correction}</corr></choice> '
                                  f'dicitis</p>'))

    with pytest.raises(ValueError, match="^" + re.escape(
            f"the edition > book 4 > p has a correction that only takes a square bracket out of its misprint, in "
            f"'forte {correction.strip()} dicitis', which can only be a deletion without its <del>.") + "$"):
        read_edition(edition, _BOOKS, {}, {})


@pytest.mark.parametrize("reading, text, marks, misprint", [
    ('<choice><sic>turn</sic> <corr>tum</corr></choice>', 'tum', (), Misprint('turn', 0, 11, 14)),
    ('<choice><sic>[prae]</sic> <corr>publice</corr></choice>', 'publice', (), Misprint('[prae]', 0, 11, 18)),
    ('<choice><sic>[cilius</sic> <corr>Icilius</corr></choice>', 'Icilius', (), Misprint('[cilius', 0, 11, 18)),
    ('<choice><sic>[numquam</sic> <corr>nunquam</corr></choice>', 'nunquam', (), Misprint('[numquam', 0, 11, 18)),
    ('<choice><sic>[Valerius</sic> <corr>Ualerius</corr></choice>', 'Ualerius', (),
     Misprint('[Valerius', 0, 11, 19)),
    ('<choice><sic>[dies]</sic> <corr>dies.</corr></choice>', 'dies.', (), Misprint('[dies]', 0, 11, 16)),
    ('<choice><sic>a]ienarum</sic> <corr>alienarum</corr></choice>', 'alienarum', (),
     Misprint('a]ienarum', 0, 11, 20)),
    ('<del><choice><sic>[Veientium</sic> <corr>Ueientium</corr></choice> regem</del>', 'Ueientium regem',
     (EditorialMark('deletion', 0, 11, 26),), Misprint('[Veientium', 0, 11, 20)),
    ('<del>hoc <choice><sic>dicitis]</sic> <corr>dicitis:</corr></choice></del>', 'hoc dicitis:',
     (EditorialMark('deletion', 0, 11, 23),), Misprint('dicitis]', 0, 15, 23)),
    ('<del><choice><sic>[ventum</sic> <corr>uentum</corr></choice> sit</del>', 'uentum sit',
     (EditorialMark('deletion', 0, 11, 21),), Misprint('[ventum', 0, 11, 17)),
    ('<del><choice><sic>[interiecta</sic> <corr>interiecta</corr></choice> inter Romam et Arpos</del>',
     'interiecta inter Romam et Arpos', (EditorialMark('deletion', 0, 11, 42),), Misprint('[interiecta', 0, 11, 21)),
    ('<del><choice><sic>in]ZZZ</sic> <corr>parte</corr></choice></del>', 'parte',
     (EditorialMark('deletion', 0, 11, 16),), Misprint('in]ZZZ', 0, 11, 16)),
    ('<del><choice><sic>[rem]</sic> <corr>rem</corr></choice></del>', 'rem',
     (EditorialMark('deletion', 0, 11, 14),), Misprint('[rem]', 0, 11, 14)),
], ids=["no bracket at all", "another word", "a letter for the bracket", "another letter too", "a u for the v too",
        "a period for one", "a letter for the bracket inside the word", "in a deletion, a u for the v too",
        "in a deletion, a colon for it", "in a deletion, a u for the v", "in a deletion", "in a deletion, another word",
        "in a deletion of its own"])
def test_a_correction_that_does_more_than_take_a_square_bracket_out_or_that_a_deletion_holds_is_read(
        reading, text, marks, misprint):
    edition = _edition(_book('4', f'<p>nisi forte {reading} dicitis</p>'))

    assert read_edition(edition, _BOOKS, {}, {}) == (
        Division('BOOK', '4', (_paragraph('4', f'nisi forte {text} dicitis', marks=marks, misprints=(misprint,)),),
                 ()),)


@pytest.mark.parametrize("paragraph, words", [
    ('<p>nisi forte <add><choice><sic>[rem</sic> <corr>rem</corr></choice></add> dicitis</p>', 'forte rem dicitis'),
    ('<p><del>nisi forte hoc</del> <gap reason="lost"/> <choice><sic>[rem</sic> <corr>rem</corr></choice> dicitis</p>',
     'rem dicitis'),
], ids=["in an addition", "after a lost passage, past a deletion before it"])
def test_a_correction_that_only_takes_a_square_bracket_out_raises_where_no_deletion_of_its_own_piece_holds_it(
        paragraph, words):
    with pytest.raises(ValueError, match="^" + re.escape(
            f"the edition > book 4 > p has a correction that only takes a square bracket out of its misprint, in "
            f"{words!r}, which can only be a deletion without its <del>.") + "$"):
        read_edition(_edition(_book('4', paragraph)), _BOOKS, {}, {})


def test_a_correction_that_only_takes_a_square_bracket_out_raises_in_a_block_that_is_all_one_deletion_too():
    edition = _edition(_book('4', '<p><del>nisi forte <choice><sic>[rem</sic> <corr>rem</corr></choice> '
                                  'dicitis</del></p>'))

    with pytest.raises(ValueError, match="^" + re.escape(
            "the edition > book 4 > p has a correction that only takes a square bracket out of its misprint, in "
            "'forte rem dicitis', which can only be a deletion without its <del>.") + "$"):
        read_edition(edition, _BOOKS, {}, {})


@pytest.mark.parametrize("paragraph, words", [
    ('<p>nisi forte <choice><sic>tum</sic> <corr>tum</corr></choice> dicitis</p>', 'forte tum dicitis'),
    ('<p>nisi forte <choice><sic>tum</sic> <corr>tum </corr></choice>dicitis</p>', 'forte tum dicitis'),
    ('<p>nisi forte <del><choice><sic>et</sic> <corr>et</corr></choice> molientem <choice><sic>Hannibalem</sic> '
     '<corr>Hannibalem</corr></choice></del> dicitis</p>', 'forte et molientem'),
    ('<p>nisi forte <del><choice><sic>duas</sic> <corr>duas</corr></choice></del> dicitis</p>', 'forte duas dicitis'),
    ('<p><del>nisi forte <choice><sic>tum</sic> <corr>tum</corr></choice> dicitis</del></p>', 'forte tum dicitis'),
], ids=["outside a deletion", "with a space at the end of the <corr>", "at each end of a deletion",
        "alone in a deletion", "in a block that is all one deletion"])
def test_a_correction_that_changes_nothing_raises_inside_a_deletion_or_not(paragraph, words):
    with pytest.raises(ValueError, match="^" + re.escape(
            f"the edition > book 4 > p has a <choice> whose <sic> and <corr> hold the same text, in {words!r}, "
            f"which can only be the edition's mistake.") + "$"):
        read_edition(_edition(_book('4', paragraph)), _BOOKS, {}, {})


@pytest.mark.parametrize("body, cited, error", [
    (_poem('12', '<l n="6">non credis mihi?crede Pollioni</l>'), _POEMS,
     "the edition > poem 12 > l 6 has a closing sign straight before a letter, in 'credis mihi?crede Pollioni', which "
     "isn't read yet."),
    (_section('103', '<p>tu quoque, domine Maxime,reum apud te</p>'), _SECTIONS,
     "the edition > section 103 > p has a closing sign straight before a letter, in 'domine Maxime,reum apud', which "
     "isn't read yet."),
    (_poem('1', '<head>Liber.Secundus</head><l n="1">Roma</l>'), _POEMS,
     "the edition > poem 1 > head has a closing sign straight before a letter, in 'Liber.Secundus', which isn't read "
     "yet."),
    (_poem('1', '<lg type="stanza" xml:lang="latpunic"><l n="945">donobun.huneccilthumucommucroluful</l></lg>'),
     _POEMS,
     "the edition > poem 1 > lg > l 945 has a closing sign straight before a letter, in "
     "'donobun.huneccilthumucommucroluful', which isn't read yet."),
    (_book('4', '<p>quas quantasque res C. Canuleium <choice><sic>adgressum!</sic><corr>adgressum.</corr></choice>'
                '<choice><sic>conluvionem</sic><corr>conluuionem</corr></choice> gentium</p>'), _BOOKS,
     "the edition > book 4 > p has a closing sign straight before a letter, in 'Canuleium adgressum.conluuionem "
     "gentium', which isn't read yet."),
    (_book('1', '<p>praestitisse, non sibi.<milestone unit="section" n="17"/>XX rerum dignarum</p>'), _BOOKS,
     "the edition > book 1 > p has a closing sign straight before a letter, in 'non sibi.XX rerum', which isn't read "
     "yet."),
    (_section('21', '<p>Cn. Iulius L.F. et Q. Flavius</p>'), _SECTIONS,
     "the edition > section 21 > p has a closing sign straight before a letter, in 'Iulius L.F. et', which isn't read "
     "yet."),
    (_book('13', '<l n="502">quam metuendus Achilles!rsquo; nunc</l>'), _BOOKS,
     "the edition > book 13 > l 502 has a closing sign straight before a letter, in 'metuendus Achilles!rsquo; nunc', "
     "which isn't read yet."),
    (_section('3', '<p>verba haec sunt:<foreign xml:lang="grc">Τὴν δὲ</foreign> dixit</p>'), _SECTIONS,
     "the edition > section 3 > p has a closing sign straight before a letter, in 'haec sunt:Τὴν δὲ', which isn't "
     "read yet."),
    (_section('24', '<p>quoniam me vocat, venio;populum Romanum</p>'), _SECTIONS,
     "the edition > section 24 > p has a closing sign straight before a letter, in 'vocat, venio;populum Romanum', "
     "which isn't read yet."),
    (_chapter('4', '<p>et quidem sub Nerone. Nec(??)tepidior vis</p>'), _CHAPTERS,
     "the edition > chapter 4 > p has a closing sign straight before a letter, in 'Nerone. Nec(??)tepidior vis', "
     "which isn't read yet."),
    (_book('9', '<p>Romanos ex Lautulis fugisse[n]t.</p>'), _BOOKS,
     "the edition > book 9 > p has a closing sign straight before a letter, in 'Lautulis fugisse[n]t.', which isn't "
     "read yet."),
], ids=["a question mark in a verse", "a comma in a paragraph", "a period in a heading",
        "a period in a code-switch", "a period at a correction's end", "a period through a milestone",
        "a period inside an abbreviation of two words", "an exclamation mark", "a colon before a Greek letter",
        "a semicolon", "a closing parenthesis", "a closing square bracket inside a word"])
def test_a_closing_sign_straight_before_a_letter_in_the_text_of_any_block_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


def test_a_closing_sign_before_a_lost_passage_and_a_closing_quotation_mark_before_a_letter_are_read():
    edition = _edition(_poem('4', '<l n="79">dixere <q>vale</q>partique.<gap reason="lost"/>dedere</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '4', (_verse('79', '4.79', 'dixere “vale”partique.', LostPassage('lost'), 'dedere',
                                      added_quotation_marks=(AddedQuotationMark(True, None, 0, 7, 8),
                                                             AddedQuotationMark(False, None, 0, 12, 13))),), ()),)


def test_a_digit_in_a_heading_or_in_a_note_is_read():
    edition = _edition(_poem('10', '<head>Sancti Romani Martyris contra Gentiles Dicta.1</head>'
                                   '<l n="1">Romane, Christi fortis<note>v. 12</note> adsertor Dei,</l>'))

    assert read_edition(edition, _POEMS, {}, {}) == (
        Division('POEM', '10', (_title('10', 'Sancti Romani Martyris contra Gentiles Dicta.1'),
                                _verse('1', '10.1', 'Romane, Christi fortis adsertor Dei,', notes=('v. 12',))), ()),)


def test_a_body_without_one_edition_raises():
    root = ET.fromstring('<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body>'
                         '<div type="textpart" subtype="poem" n="1"><l n="1">Roma</l></div></body></text></TEI>')

    with pytest.raises(ValueError, match=re.escape('The body must hold one <div type="edition"> and nothing else.')):
        read_edition(root, _POEMS, {}, {})


def test_a_verse_or_a_line_group_inside_a_paragraph_is_a_block_inside_it_over_its_own_text_with_no_label():
    edition = _edition(_section('1', '<p>Non vacat. <quote><l>Adspice qui coeant,</l> <l n="2">Ferrum acuant.</l>'
                                     '</quote> Magno animo <lg><l>Roma est</l> <l>levis.</l></lg> est.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Non vacat. Adspice qui coeant, Ferrum acuant. Magno animo Roma est levis. est.',
            nested_blocks=(NestedBlock('VERS', 0, 11, 0, 30), NestedBlock('VERS', 0, 31, 0, 45),
                           NestedBlock('LGRP', 0, 58, 0, 73, (NestedBlock('VERS', 0, 58, 0, 66),
                                                               NestedBlock('VERS', 0, 67, 0, 73))))),), ()),)


def test_a_verse_inside_a_paragraph_holds_the_marks_added_around_it_and_the_closing_signs_right_after_it():
    edition = _edition(_section('1', '<p>Ut tu <q>naufragio <quote><l>saxis fixus,</l> <l>latere penderes,</l></quote>'
                                     '</q> ut ait, et: <q><quote><l>Non ulla,</l></quote> ait</q> illud Acci:<quote> '
                                     '<l>Probae datae</l> <l>Fruges énitent</l> </quote>, sic animi.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Ut tu “naufragio saxis fixus, latere penderes,” ut ait, et: “Non ulla, ait” illud Acci: Probae datae '
                 'Fruges énitent , sic animi.',
            added_quotation_marks=(AddedQuotationMark(True, None, 0, 6, 7), AddedQuotationMark(False, None, 0, 46, 47),
                                   AddedQuotationMark(True, None, 0, 60, 61),
                                   AddedQuotationMark(False, None, 0, 74, 75)),
            nested_blocks=(NestedBlock('VERS', 0, 17, 0, 29), NestedBlock('VERS', 0, 30, 0, 47),
                           NestedBlock('VERS', 0, 60, 0, 70), NestedBlock('VERS', 0, 88, 0, 100),
                           NestedBlock('VERS', 0, 101, 0, 117))),), ()),)


@pytest.mark.parametrize("paragraph, pieces, added_quotation_marks, nested_blocks", [
    ('<p>Ut ait: <q><quote><l>nam is <gap reason="omitted"/></l></quote></q>. Et.</p>',
     ('Ut ait: “nam is ', LostPassage('omitted'), '”. Et.'),
     (AddedQuotationMark(True, None, 0, 8, 9), AddedQuotationMark(False, None, 2, 0, 1)),
     (NestedBlock('VERS', 0, 8, 2, 2),)),
    ('<p>Ait <quote><l>Roma est</l> <l>, levis</l></quote> et.</p>', ('Ait Roma est , levis et.',), (),
     (NestedBlock('VERS', 0, 4, 0, 12), NestedBlock('VERS', 0, 13, 0, 20))),
    ('<p>Ait <quote><l>Roma <q> </q></l> <l><q rend="merge">est</q></l></quote> et.</p>',
     ('Ait Roma “  est” et.',), (AddedQuotationMark(True, None, 0, 9, 10), AddedQuotationMark(False, None, 0, 15, 16)),
     (NestedBlock('VERS', 0, 4, 0, 11), NestedBlock('VERS', 0, 12, 0, 16))),
    ('<p>Ait <quote><l>Roma <q>est</q></l> <l><q rend="merge"> </q>levis</l></quote> et.</p>',
     ('Ait Roma “est  ”levis et.',),
     (AddedQuotationMark(True, None, 0, 9, 10), AddedQuotationMark(False, None, 0, 15, 16)),
     (NestedBlock('VERS', 0, 4, 0, 13), NestedBlock('VERS', 0, 14, 0, 21))),
], ids=["the mark and the sign after a verse that ends with a lost passage", "a sign that starts the verse after",
        "a mark added at a verse's end", "a mark added at a verse's start, after white space"])
def test_a_verse_inside_a_paragraph_takes_no_mark_or_sign_of_another_verse(paragraph, pieces, added_quotation_marks,
                                                                          nested_blocks):
    assert read_edition(_edition(_section('1', paragraph)), _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph('1', *pieces, added_quotation_marks=added_quotation_marks,
                                          nested_blocks=nested_blocks),), ()),)


def test_a_line_group_inside_a_paragraph_holds_line_groups_like_one_straight_in_a_division():
    edition = _edition(_section('1', '<p>Roma <lg><l>est</l> <lg><l>levis</l></lg></lg></p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Roma est levis',
            nested_blocks=(NestedBlock('LGRP', 0, 5, 0, 14, (
                NestedBlock('VERS', 0, 5, 0, 8),
                NestedBlock('LGRP', 0, 9, 0, 14, (NestedBlock('VERS', 0, 9, 0, 14),)))),)),), ()),)


def test_a_mark_added_around_a_line_group_inside_a_paragraph_is_its_and_its_verse_s():
    edition = _edition(_section('1', '<p>Ut ait: <q><lg><l>Roma est</l> <l>levis.</l></lg></q> et.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Ut ait: “Roma est levis.” et.',
            added_quotation_marks=(AddedQuotationMark(True, None, 0, 8, 9), AddedQuotationMark(False, None, 0, 24, 25)),
            nested_blocks=(NestedBlock('LGRP', 0, 8, 0, 25, (NestedBlock('VERS', 0, 8, 0, 17),
                                                              NestedBlock('VERS', 0, 18, 0, 25))),)),), ()),)


def test_a_lost_passage_at_the_edge_of_a_verse_inside_a_paragraph_is_the_verse_s_and_a_lost_line_is_a_verse():
    edition = _edition(_section('1', '<p>Ut ait: <quote><l>nam is <gap reason="omitted"/></l> '
                                     '<l> <gap reason="omitted"/> </l> <l><gap reason="lost"/> est</l></quote> '
                                     'et.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Ut ait: nam is ', LostPassage('omitted'), '  ', LostPassage('omitted'), '  ', LostPassage('lost'),
            ' est et.',
            nested_blocks=(NestedBlock('VERS', 0, 8, 1, 1), NestedBlock('VERS', 2, 1, 4, 1),
                           NestedBlock('VERS', 4, 2, 6, 4))),), ()),)


@pytest.mark.parametrize("body, cited, error", [
    (_section('1', '<p>Roma <quote><l/></quote> est.</p>'), _SECTIONS, "the edition > section 1 > p > l has no text."),
    (_section('1', '<p>Roma <lg>est <l>levis</l></lg></p>'), _SECTIONS,
     "the edition > section 1 > p > lg has text outside its parts, which isn't read there."),
    (_poem('1', '<l n="1">Roma <q><l>est</l></q></l>'), _POEMS,
     "the edition > poem 1 > l 1 holds <l>, which isn't read there."),
    (_section('1', '<p>Roma <quote><l>est <q><l>levis</l></q></l></quote></p>'), _SECTIONS,
     "the edition > section 1 > p > l holds <l>, which isn't read there."),
    (_poem('1', '<head>Roma <lg><l>est</l></lg></head><l n="1">levis</l>'), _POEMS,
     "the edition > poem 1 > head holds <lg>, which isn't read there."),
    (_section('1', '<p>Roma <hi rend="italic"><l>est</l></hi></p>'), _SECTIONS,
     "the edition > section 1 > p holds <l>, which isn't read there."),
    (_section('1', '<p>Roma <persName><lg><l>est</l></lg></persName></p>'), _SECTIONS,
     "the edition > section 1 > p holds <lg>, which isn't read there."),
], ids=["an empty verse inside a paragraph", "a line group with text of its own inside a paragraph",
        "a verse inside a verse", "a verse inside a verse inside a paragraph", "a line group inside a title",
        "a verse in a paragraph's italics", "a line group in a paragraph's name"])
def test_a_verse_or_a_line_group_that_is_no_block_inside_a_paragraph_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


@pytest.mark.parametrize("tag", ['milestone', 'lb', 'pb', 'space'])
def test_a_milestone_a_break_or_a_blank_space_straight_in_a_line_group_inside_a_paragraph_raises(tag):
    with pytest.raises(ValueError, match="^" + re.escape(
            f"the edition > section 1 > p > lg holds <{tag}>, which isn't read there.") + "$"):
        read_edition(_edition(_section('1', f'<p>Roma <lg><l>est</l> <{tag}/> <l>levis</l></lg></p>')), _SECTIONS,
                     {}, {})


def test_a_hyphen_at_the_end_of_a_verse_inside_a_paragraph_is_read():
    edition = _edition(_section('1', '<p>Roma <quote><l>horribile ulti-</l> <l>mosque Britannos</l></quote> est.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Roma horribile ulti- mosque Britannos est.',
            nested_blocks=(NestedBlock('VERS', 0, 5, 0, 20), NestedBlock('VERS', 0, 21, 0, 37))),), ()),)


@pytest.mark.parametrize("paragraph, error", [
    ('<p>Roma <quote><l>ali-quando</l></quote> est.</p>',
     "the edition > section 1 > p has a hyphen after a letter in its text, in 'ali-quando', which can only be the "
     "edition's mistake."),
    ('<p>ut simulanti trans- <quote><l>Roma est</l></quote></p>',
     "the edition > section 1 > p has a hyphen after a letter in its text, in 'simulanti trans-', which can only be "
     "the edition's mistake."),
    ('<p>Roma <quote><p>ulti- mosque</p></quote></p>',
     "the edition > section 1 > p has a hyphen after a letter in its text, in 'ulti- mosque', which can only be the "
     "edition's mistake."),
], ids=["in a verse inside a paragraph, before a letter", "in a paragraph's own text, before a verse",
        "in a paragraph inside a paragraph, before a space"])
def test_a_hyphen_inside_a_paragraph_raises_by_the_rule_of_the_block_that_holds_it(paragraph, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_section('1', paragraph)), _SECTIONS, {}, {})


_TWO_VERSES_THAT_TOUCH = (NestedBlock('VERS', 0, 4, 0, 12), NestedBlock('VERS', 0, 13, 0, 18))


@pytest.mark.parametrize("paragraph, block", [
    ('<p>Ait <quote><l>Roma est</l><l>levis</l></quote> et.</p>',
     _paragraph('1', 'Ait Roma est levis et.', nested_blocks=_TWO_VERSES_THAT_TOUCH)),
    ('<p>Ait <quote><l>Roma est</l><note>Roma] Rome</note><l>levis</l></quote> et.</p>',
     _paragraph('1', 'Ait Roma est levis et.', notes=('Roma] Rome',), nested_blocks=_TWO_VERSES_THAT_TOUCH)),
    ('<p>Ait <quote><l>Roma est</l><bibl n="Enn. ann. 1"/><l>levis</l></quote> et.</p>',
     _paragraph('1', 'Ait Roma est levis et.',
                sources_of_the_words_after=(SourceOfTheWordsAfter('Enn. ann. 1', 0, 12),),
                nested_blocks=_TWO_VERSES_THAT_TOUCH)),
    ('<p>Ait <quote><lg><l>Roma est</l></lg><lg><l>levis</l></lg></quote> et.</p>',
     _paragraph('1', 'Ait Roma est levis et.', nested_blocks=(
         NestedBlock('LGRP', 0, 4, 0, 12, (NestedBlock('VERS', 0, 4, 0, 12),)),
         NestedBlock('LGRP', 0, 13, 0, 18, (NestedBlock('VERS', 0, 13, 0, 18),))))),
    ('<p>Ait <quote><l>Roma est</l><gap reason="lost"/><l>levis</l></quote> et.</p>',
     _paragraph('1', 'Ait Roma est', LostPassage('lost'), 'levis et.',
                nested_blocks=(NestedBlock('VERS', 0, 4, 0, 12), NestedBlock('VERS', 2, 0, 2, 5)))),
], ids=["two verses", "two verses with a note between them", "two verses with an empty source between them",
        "two line groups", "two verses with a lost passage between them, which takes no space"])
def test_two_blocks_inside_a_paragraph_that_touch_get_a_space_between_them(paragraph, block):
    assert read_edition(_edition(_section('1', paragraph)), _SECTIONS, {}, {}) == (Division('SECT', '1', (block,), ()),)


def test_a_sign_at_the_end_of_a_verse_inside_a_paragraph_against_the_text_after_it_raises():
    with pytest.raises(ValueError, match="^" + re.escape(
            "the edition > section 1 > p has a closing sign straight before a letter, in 'Roma est.Levis et.', which "
            "isn't read yet.") + "$"):
        read_edition(_edition(_section('1', '<p>Ait <quote><l>Roma est.</l></quote>Levis et.</p>')), _SECTIONS, {},
                     {})


def test_a_block_inside_a_paragraph_holds_the_notes_inside_it_and_inside_its_blocks():
    edition = _edition(_section('1', '<p>Ait<note>a</note> <quote><lg><l>Roma<note>b</note> est</l><note>c</note> '
                                     '<l>levis</l></lg></quote> et<note>d</note>.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Ait Roma est levis et.', notes=('a', 'b', 'c', 'd'),
            nested_blocks=(NestedBlock('LGRP', 0, 4, 0, 18, (NestedBlock('VERS', 0, 4, 0, 12, (), (1,)),
                                                             NestedBlock('VERS', 0, 13, 0, 18)), (1, 2)),)),), ()),)


def test_the_paragraphs_of_a_quotation_inside_a_paragraph_are_blocks_inside_it_with_the_marks_that_touch_them():
    edition = _edition(_section('1', '<p>Exponenda est: <quote><p>Philippus Aristoteli salutem dicit.</p> '
                                     '<p>Filium mihi genitum scito.</p></quote></p>')
                       + _section('2', '<p>Tum ego animo: <q>\n <p>Anne adhuc eget?</p>\n '
                                       '<p>Quid igitur censes? exclamare:</p>\n </q>\n</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Exponenda est: Philippus Aristoteli salutem dicit. Filium mihi genitum scito.',
            nested_blocks=(NestedBlock('PARA', 0, 15, 0, 50), NestedBlock('PARA', 0, 51, 0, 77))),), ()),
        Division('SECT', '2', (_paragraph(
            '2', 'Tum ego animo: “\n Anne adhuc eget?\n Quid igitur censes? exclamare:\n ”\n',
            added_quotation_marks=(AddedQuotationMark(True, None, 0, 15, 16),
                                   AddedQuotationMark(False, None, 0, 68, 69)),
            nested_blocks=(NestedBlock('PARA', 0, 15, 0, 34), NestedBlock('PARA', 0, 36, 0, 69))),), ()))


def test_a_paragraph_inside_a_paragraph_holds_verses_and_a_lost_passage_belongs_to_the_innermost_block():
    edition = _edition(_section('1', '<p>Ait: <quote><p>Roma est: <quote><l>levis <gap reason="lost"/></l></quote>'
                                     '</p></quote> et.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Ait: Roma est: levis ', LostPassage('lost'), ' et.',
            nested_blocks=(NestedBlock('PARA', 0, 5, 1, 1, (NestedBlock('VERS', 0, 15, 1, 1),)),)),), ()),)


@pytest.mark.parametrize("body, cited, error", [
    (_section('1', '<p>Roma <p>est</p></p>'), _SECTIONS,
     "the edition > section 1 > p holds <p>, which isn't read there."),
    (_section('1', '<p>Roma <q><hi rend="italic"><p>est</p></hi></q></p>'), _SECTIONS,
     "the edition > section 1 > p holds <p>, which isn't read there."),
    (_section('1', '<p>Roma <quote><p>est <p>levis</p></p></quote></p>'), _SECTIONS,
     "the edition > section 1 > p > p holds <p>, which isn't read there."),
    (_section('1', '<p>Roma <quote><p> </p></quote></p>'), _SECTIONS, "the edition > section 1 > p > p has no text."),
    (_poem('1', '<l n="1">Roma <q><p>est</p></q></l>'), _POEMS,
     "the edition > poem 1 > l 1 holds <p>, which isn't read there."),
], ids=["straight in a paragraph", "in a rendition inside a quotation", "straight in a paragraph inside a paragraph",
        "empty, in a quotation", "in a quotation inside a verse"])
def test_a_paragraph_that_isn_t_straight_in_a_quotation_inside_a_paragraph_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


def test_an_indented_quote_of_text_inside_a_paragraph_is_a_paragraph_inside_it_and_one_without_an_indent_is_text():
    edition = _edition(_section('1', '<p>Senex, hoc modo: <quote rend="align(blockquote)"> <lb/>Eo pacto et gnati '
                                     'vitam <lb/>Cognosces et quid facere. </quote> itaque.</p>')
                       + _section('2', '<p>Ait: <quote>Roma est</quote> et.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph(
            '1', 'Senex, hoc modo:   Eo pacto et gnati vitam  Cognosces et quid facere.  itaque.',
            nested_blocks=(NestedBlock('PARA', 0, 17, 0, 70),), indents=(Indent(0, 17, 0, 70),)),), ()),
        Division('SECT', '2', (_paragraph('2', 'Ait: Roma est et.'),), ()))


@pytest.mark.parametrize("paragraph, pieces, added_quotation_marks, nested_blocks, indents", [
    ('<p>Ut tu <q>naufragio <quote rend="align(blockquote); single"><l>saxis fixus,</l> <l>latere penderes,</l>'
     '</quote></q> ut ait.</p>',
     ('Ut tu “naufragio saxis fixus, latere penderes,” ut ait.',),
     (AddedQuotationMark(True, None, 0, 6, 7), AddedQuotationMark(False, None, 0, 46, 47)),
     (NestedBlock('VERS', 0, 17, 0, 29), NestedBlock('VERS', 0, 30, 0, 47)), (Indent(0, 17, 0, 47),)),
    ('<p>Ait: <quote rend="blockquote"><l>Roma</l>, inquit, <l>est</l></quote> et.</p>',
     ('Ait: Roma, inquit, est et.',), (), (NestedBlock('VERS', 0, 5, 0, 10), NestedBlock('VERS', 0, 19, 0, 22)),
     (Indent(0, 5, 0, 22),)),
    ('<p>Ait: <quote rend="blockquote"><l>Roma est <gap reason="lost"/></l></quote>. Et.</p>',
     ('Ait: Roma est ', LostPassage('lost'), '. Et.'), (), (NestedBlock('VERS', 0, 5, 2, 1),), (Indent(0, 5, 2, 1),)),
], ids=["with the marks of a quotation around it, In Pisonem's shape", "with words between its verses",
        "with a lost passage and a sign at its end"])
def test_an_indented_quote_of_verses_covers_them_with_the_marks_and_signs_that_touch_them(
        paragraph, pieces, added_quotation_marks, nested_blocks, indents):
    assert read_edition(_edition(_section('1', paragraph)), _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph('1', *pieces, added_quotation_marks=added_quotation_marks,
                                          nested_blocks=nested_blocks, indents=indents),), ()),)


@pytest.mark.parametrize("body, cited, error", [
    (_poem('1', '<l n="1">Ait: <quote rend="blockquote">Roma</quote></l>'), _POEMS,
     "the edition > poem 1 > l 1 > quote is indented inside a verse or a title, which isn't read there."),
    (_poem('1', '<head>Ait <quote rend="blockquote">Roma</quote></head><l n="1">est</l>'), _POEMS,
     "the edition > poem 1 > head > quote is indented inside a verse or a title, which isn't read there."),
    (_section('1', '<p>Ait: <quote><l>Roma <quote rend="blockquote">est</quote></l></quote></p>'), _SECTIONS,
     "the edition > section 1 > p > l > quote is indented inside a verse or a title, which isn't read there."),
    (_section('1', '<p>Ait: <quote rend="blockquote"> <lb/> </quote> et.</p>'), _SECTIONS,
     "the edition > section 1 > p > quote has no text."),
], ids=["in a verse", "in a title", "in a verse inside a paragraph", "with no text"])
def test_an_indented_quote_outside_a_paragraph_s_text_or_with_no_text_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


def test_an_indented_quote_inside_another_keeps_its_own_end():
    edition = _edition(_section('1', '<p>Ait: <quote rend="blockquote">Roma est: <quote rend="blockquote">levis.'
                                     '</quote> Et iam.</quote></p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph('1', 'Ait: Roma est: levis. Et iam.',
                                          nested_blocks=(NestedBlock('PARA', 0, 15, 0, 21),),
                                          indents=(Indent(0, 5, 0, 29), Indent(0, 15, 0, 21))),), ()),)


def test_verses_without_an_n_and_line_groups_straight_in_a_section_or_a_chapter_are_read_beside_its_paragraphs():
    edition = _edition(_chapter('1', '<p>Ait:</p> <l>Roma est,</l> <l>levis est.</l> <p>Et.</p>')
                       + _chapter('2', '<lg><l>Roma</l> <l>est</l></lg>'))

    assert read_edition(edition, _CHAPTERS, {}, {}) == (
        Division('CHAP', '1', (_paragraph('1', 'Ait:'), _verse(None, '1', 'Roma est,'), _verse(None, '1', 'levis est.'),
                               _paragraph('1', 'Et.')), ()),
        Division('CHAP', '2', (Division('LGRP', None, (_verse(None, '2', 'Roma'), _verse(None, '2', 'est')), ()),), ()))


def test_a_quote_or_a_citation_straight_in_a_section_is_read_through_with_its_indent_and_its_source():
    edition = _edition(_section('1', '<head>Ennius</head><p>Ennius quoque:</p> <quote rend="blockquote"> <pb n="2"/> '
                                     '<l>cum saxum sciciderit.</l></quote> <gap reason="lost"/> '
                                     '<p>Valerius scripsit.</p>')
                       + _section('2', '<p>Roma.</p> <cit> <bibl>Non. 262M</bibl> <quote>duas sibi res defuisse '
                                       '<gap reason="lost"/> </quote> </cit>')
                       + _section('3', '<p>Tragicum illud:</p> <quote>oderint, dum metuant. </quote>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_title('1', 'Ennius'), _paragraph('1', 'Ennius quoque:'),
                               _verse(None, '1', 'cum saxum sciciderit.', LostPassage('lost')),
                               _paragraph('1', 'Valerius scripsit.')), (),
                 quoted_parts=(QuotedParts(2, 2, is_indented=True),)),
        Division('SECT', '2', (_paragraph('2', 'Roma.'), _paragraph('2', 'duas sibi res defuisse ', LostPassage('lost'),
                                                                     ' ')), (),
                 quoted_parts=(QuotedParts(1, 1, source='Non. 262M'),)),
        Division('SECT', '3', (_paragraph('3', 'Tragicum illud:'), _paragraph('3', 'oderint, dum metuant. ')), ()))


def test_a_quote_in_greek_straight_in_a_section_holds_its_verses_in_its_code_switch():
    edition = _edition(_section('1', '<p>Ait:</p> <quote xml:lang="grc"><l>μῆνιν ἄειδε ὁδο\u0301ν</l> <lg>'
                                     '<l>Πηληιάδεω</l></lg></quote>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph('1', 'Ait:'), _verse(None, '1', 'μῆνιν ἄειδε ὁδο\u0301ν'),
                               Division('LGRP', None, (_verse(None, '1', 'Πηληιάδεω'),), ())), (),
                 quoted_parts=(QuotedParts(1, 2, language='grc'),)),)


def test_a_quote_of_text_straight_in_a_section_is_a_paragraph_with_its_rendition():
    edition = _edition(_section('1', '<p>Ait:</p> <quote rend="italic">oderint, dum metuant.</quote>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '1', (_paragraph('1', 'Ait:'), _paragraph('1', 'oderint, dum metuant.',
                                                                   renditions=(Rendition('italic', 0, 0, 21),))), ()),)


@pytest.mark.parametrize("body, cited, error", [
    (_section('1', '<p>Ait:</p> <quote><l n="1">Roma</l></quote>'), _SECTIONS,
     "the edition > section 1 holds <l n=\"1\">, but a numbered verse is read in a section or a chapter only where the "
     "work's configuration types the division as a poem."),
    (_chapter('1', '<lg><l n="1">Roma</l></lg>'), _CHAPTERS,
     "the edition > chapter 1 > lg holds <l n=\"1\">, but a numbered verse is read in a section or a chapter only "
     "where the work's configuration types the division as a poem."),
    (_book('1', '<p>Roma</p> <l>est</l>'), _BOOKS, "A line in the edition > book 1 has no n."),
    (_section('1', '<quote>Roma <l>est</l></quote>'), _SECTIONS,
     "the edition > section 1 > quote has text outside its parts, which isn't read there."),
    (_section('1', '<quote><head>Roma</head> <l>est</l></quote>'), _SECTIONS,
     "the edition > section 1 > quote holds <head>, which isn't read there."),
    (_section('1', '<cit><bibl>Non. 262M</bibl> <p>Roma est.</p></cit>'), _SECTIONS,
     "the edition > section 1 > cit holds <p>, which isn't read there."),
    (_section('1', '<quote xml:lang="grc"><l>menin aeide</l></quote>'), _SECTIONS,
     "the edition > section 1 > quote is in Greek with Latin letters, but a quotation of blocks in Greek is read only "
     "in Greek script."),
    (_chapter('1', _section('1', '<p>Roma</p>') + '<quote>est</quote>'), _BOOKS_CHAPTERS_AND_SECTIONS,
     "the edition > chapter 1 holds divisions and <quote>, but only divisions or text of its own are read in a "
     "chapter, not both."),
    (_section('1', '<p>Ait:</p> <quote><l>Roma</l> <gap reason="lost"/> <l>est</l></quote>'), _SECTIONS,
     "the edition > section 1 > quote holds <gap>, which isn't read there."),
    (_section('1', '<p>Ait:</p> <quote><l>Roma</l> <note>Enn.</note></quote>'), _SECTIONS,
     "the edition > section 1 > quote holds <note>, which isn't read there."),
    (_section('1', '<p>Ait:</p> <cit><quote><l>Roma</l></quote> <note>Enn.</note></cit>'), _SECTIONS,
     "the edition > section 1 > cit holds <note>, which isn't read there."),
    (_section('1', '<p>Ait:</p> <quote><p>Roma est.</p></quote>'), _SECTIONS,
     "the edition > section 1 > quote holds <p>, which isn't read there."),
    (_section('1', '<p>Ait:</p> <quote><milestone unit="card" n="2"/> <l>Roma</l></quote>'), _SECTIONS,
     "the edition > section 1 > quote holds <milestone>, which isn't read there."),
    (_section('1', '<p>Ait:</p> <quote><l>Roma</l> <lb/> <l>est</l></quote>'), _SECTIONS,
     "the edition > section 1 > quote holds <lb>, which isn't read there."),
    (_section('1', '<p>Ait:</p> <cit><milestone unit="card" n="2"/> <quote>Roma est.</quote></cit>'), _SECTIONS,
     "the edition > section 1 > cit holds <milestone>, which isn't read there."),
    (_section('1', '<p>Ait:</p> <cit><lb/> <quote>Roma est.</quote></cit>'), _SECTIONS,
     "the edition > section 1 > cit holds <lb>, which isn't read there."),
    (_section('1', '<p>Ait:</p> <cit><pb n="2"/> <quote>Roma est.</quote></cit>'), _SECTIONS,
     "the edition > section 1 > cit holds <pb>, which isn't read there."),
    (_chapter('1', '<p>Ait:</p> <cit><quote>Roma est.</quote></cit>'), _CHAPTERS,
     "the edition > chapter 1 holds <cit>, which isn't read in a chapter."),
    (_section('1', '<p>Ait:</p> <quote><l xml:lang="eng">Rome is</l></quote>'), _SECTIONS,
     "the edition > section 1 > quote holds <l xml:lang=\"eng\">, but besides Latin only grc, greek and latpunic are "
     "read there."),
], ids=["a numbered verse in a quote", "a numbered verse in a line group", "a verse without an n in a book",
        "a quote of text and verses", "a heading in a quote", "a paragraph straight in a citation",
        "a quote in Greek of verses in Latin letters", "a quote beside sections", "a lost passage in a quote",
        "a note in a quote", "a note in a citation", "a paragraph in a quote", "a milestone in a quote",
        "a line break in a quote", "a milestone in a citation", "a line break in a citation",
        "a page break in a citation", "a citation straight in a chapter", "a verse in English in a quote"])
def test_a_quotation_straight_in_a_section_or_a_chapter_that_isn_t_read_through_raises(body, cited, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


def test_a_foreign_that_the_edition_indents_is_an_indented_quote_and_one_in_italics_gets_them():
    edition = _edition(_section('9', '<p>Doctores quoque: <foreign xml:lang="grc" rend="blockquote">Ἄνδρα μοι '
                                     '“ἔννεπε,” Μοῦσα</foreign> et.</p>')
                       + _section('10', '<p>Ait †<foreign xml:lang="grc" rend="smallcaps">πορπαπυμνα</foreign>† et '
                                        '<foreign xml:lang="grc" rend="italic">ἔπη</foreign>.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '9', (_paragraph('9', 'Doctores quoque: Ἄνδρα μοι “ἔννεπε,” Μοῦσα et.',
                                          code_switches=(CodeSwitch('grc', 0, 17, 0, 42),),
                                          nested_blocks=(NestedBlock('PARA', 0, 17, 0, 42),),
                                          indents=(Indent(0, 17, 0, 42),)),), ()),
        Division('SECT', '10', (_paragraph('10', 'Ait †πορπαπυμνα† et ἔπη.',
                                           code_switches=(CodeSwitch('grc', 0, 5, 0, 15),
                                                          CodeSwitch('grc', 0, 20, 0, 23)),
                                           renditions=(Rendition('italic', 0, 20, 23),)),), ()))


@pytest.mark.parametrize("content, error", [
    ('<p>Ait <quote rend="align(blockquote">Roma</quote>.</p>',
     "the edition > section 1 > p holds <quote rend=\"align(blockquote\">, but only blockquote, align(blockquote), "
     "italic, italics, ital, smallcaps, spacing, single, double and merge are read in the rend of a <quote>."),
    ('<cit><quote rend="aign(blockquote)"><l>Roma</l></quote></cit>',
     "the edition > section 1 holds <quote rend=\"aign(blockquote)\">, but only blockquote, align(blockquote), italic, "
     "italics, ital, smallcaps, spacing, single, double and merge are read in the rend of a <quote>."),
    ('<p>Ait:</p> <quote rend="smallcaos">Roma est.</quote>',
     "the edition > section 1 holds <quote rend=\"smallcaos\">, but only blockquote, align(blockquote), italic, "
     "italics, ital, smallcaps, spacing, single, double and merge are read in the rend of a <quote>."),
    ('<p>Ait <q rend="undirect">Roma</q>.</p>',
     "the edition > section 1 > p holds <q rend=\"undirect\">, but only single, double, merge, italic, italics, ital, "
     "smallcaps and spacing are read in the rend of a <q>."),
    ('<p><q rend="block" >Etiam nunc,</q> inquit, <q rend="block">regredi possumus;</q></p>',
     "the edition > section 1 > p holds <q rend=\"block\">, but only single, double, merge, italic, italics, ital, "
     "smallcaps and spacing are read in the rend of a <q>."),
    ('<p>Ait <foreign xml:lang="grc" rend="bold">ἔπη</foreign>.</p>',
     "the edition > section 1 > p holds <foreign rend=\"bold\">, but only blockquote, align(blockquote), italic, "
     "italics, ital, smallcaps, spacing, single, double and merge are read in the rend of a <foreign>."),
    ('<p><said who="#Cato" rend="block">Roma est.</said></p>',
     "the edition > section 1 > p holds <said rend=\"block\">, but only single, double, merge, italic, italics, ital, "
     "smallcaps and spacing are read in the rend of a <said>."),
], ids=["a misspelled indent of a quote in a paragraph", "a misspelled indent of a quote in a citation in a section",
        "misspelled small capitals of a quote of text in a section", "undirect on a q", "block on a q",
        "bold on a foreign", "block on a said"])
def test_a_word_of_a_quote_s_a_q_s_a_said_s_or_a_foreign_s_rend_outside_its_closed_list_raises(content, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_section('1', content)), _SECTIONS, {}, {})


@pytest.mark.parametrize("quotation", [
    *(f'<quote rend="{word}">Roma est</quote>' for word in ('blockquote', 'align(blockquote)', 'italic', 'italics',
                                                            'ital', 'smallcaps', 'spacing', 'single', 'double',
                                                            'merge')),
    *(f'<q rend="{word}">Roma est</q>' for word in ('single', 'double', 'italic', 'italics', 'ital', 'smallcaps',
                                                    'spacing')),
    '<q>Roma</q> <q rend="merge">est</q>',
])
def test_each_word_of_a_quote_s_or_a_q_s_closed_list_is_read(quotation):
    read_edition(_edition(_section('1', f'<p>Ait {quotation} et.</p>')), _SECTIONS, {}, {})


def test_a_letter_s_greeting_is_its_title_and_its_dateline_a_note_with_the_when_of_its_date():
    edition = _edition(_book('4', _letter('1', '<label type="opener" rend="align(center)"> <seg type="dateline">Scr. '
                                               'in Laterio aut <placeName>Arcano Q. Ciceronis</placeName> circ. Non. '
                                               'Apr. a. <date when="-0049">705 (49)</date>.</seg> <seg type="salute">'
                                               'M. CICERO S. D. SER. SVLPICIO.</seg></label>'
                                               + _section('1', '<p>Cum ego.</p>'))
                                  + _letter('2', '<label rend="opener"> <seg rend="dateline">Scr. in Formiano '
                                                 '<date>v K. Apr.</date> a. 705 (49).</seg> <seg rend="salute">CICERO '
                                                 'IMP. S. D. CAESARI IMP.</seg></label>'
                                                 + _section('1', '<p>Ut legi.</p>'))
                                  + _letter('3', '<head rend="align(center)" type="salutatio">Seneca Lucilio suo '
                                                 'salutem</head>' + _section('1', '<p>Ita fac.</p>'))))

    assert read_edition(edition, _BOOKS_LETTERS_AND_SECTIONS, {}, {}) == (
        Division('BOOK', '4', (
            Division('LETT', '1', (_title('4.1', 'M. CICERO S. D. SER. SVLPICIO.'),
                                   Division('SECT', '1', (_paragraph('4.1.1', 'Cum ego.'),), ())),
                     ('Scr. in Laterio aut Arcano Q. Ciceronis circ. Non. Apr. a. 705 (49).',),
                     whens_of_the_letter_s_dateline=('-0049',)),
            Division('LETT', '2', (_title('4.2', 'CICERO IMP. S. D. CAESARI IMP.'),
                                   Division('SECT', '1', (_paragraph('4.2.1', 'Ut legi.'),), ())),
                     ('Scr. in Formiano v K. Apr. a. 705 (49).',)),
            Division('LETT', '3', (_title('4.3', 'Seneca Lucilio suo salutem'),
                                   Division('SECT', '1', (_paragraph('4.3.1', 'Ita fac.'),), ())), ())), ()),)


def test_a_letter_straight_in_the_edition_holds_verses_line_groups_and_paragraphs_of_its_own():
    edition = _edition(_letter('19', '<head>Ausonius Paulino</head><p>Ausonius Paulino sal.</p><l n="1">Ver erat</l>'
                                     '<lg><l n="2">et Roma</l></lg>') + _letter('20', '<l n="1">Roma est</l>'))

    assert read_edition(edition, _LETTERS, {}, {}) == (
        Division('LETT', '19', (_title('19', 'Ausonius Paulino'), _paragraph('19', 'Ausonius Paulino sal.'),
                                _verse('1', '19.1', 'Ver erat'),
                                Division('LGRP', None, (_verse('2', '19.2', 'et Roma'),), ())), ()),
        Division('LETT', '20', (_verse('1', '20.1', 'Roma est'),), ()))


def test_a_letter_reads_its_lost_passage_and_note_and_leaves_out_its_milestone_line_break_and_page_break():
    edition = _edition(_letter('20', '<milestone unit="vulgate-letter" n="1"/><head>PATER AD FILIUM</head><lb/>'
                                     '<note xml:lang="ger">Corellius überlebt Domitian um einen Tag.</note>'
                                     '<gap reason="omitted"/><l n="1">debeo et hanc nostris</l><pb n="p.2"/>'
                                     '<l n="2">historiam</l>'))

    assert read_edition(edition, _LETTERS, {}, {}) == (Division('LETT', '20', (
        _title('20', 'PATER AD FILIUM'), _verse('1', '20.1', LostPassage('omitted'), 'debeo et hanc nostris'),
        _verse('2', '20.2', 'historiam')), ('Corellius überlebt Domitian um einen Tag.',),
        (NoteToCheckAgainstThePage('20', 'Corellius überlebt Domitian um einen Tag.', ('outside any block',)),)),)


def test_an_opener_inside_a_paragraph_is_its_text_with_its_greeting_and_the_place_where_it_ends():
    edition = _edition(_section('3', '<p n="1"><label n="opener"><add>Theodosius Ausonio salutem.</add></label> Amor '
                                     'meus.</p><p>Misit: <quote rend="single"><label rend="opener"> <seg '
                                     'rend="salute">CAESAR OPPIO salutem</seg> </label> veni.</quote></p>'
                                     '<p><label type="opener"><seg type="salute">CICERO PLANCO salutem</seg></label> '
                                     'vidi.</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '3', (_paragraph('3', 'Theodosius Ausonio salutem. Amor meus.',
                                          marks=(EditorialMark('addition', 0, 0, 27),),
                                          ends_of_openers=(EndOfAnOpener(0, 27),)),
                               _paragraph('3', 'Misit:  CAESAR OPPIO salutem  veni.',
                                          ends_of_openers=(EndOfAnOpener(0, 29),)),
                               _paragraph('3', 'CICERO PLANCO salutem vidi.',
                                          ends_of_openers=(EndOfAnOpener(0, 21),))), ()),)


@pytest.mark.parametrize("body, cited, error", [
    (_letter('1', '<label rend="opener"><seg rend="dateline">Scr. Romae.</seg> <emph rend="salute">M. CICERO S. D. '
                  'P. LENTVLO PROCOS.</emph></label>' + _section('1', '<p>Ego.</p>')), _LETTERS,
     "the edition > letter 1 > label holds <emph>, which isn't read there."),
    (_letter('1', '<label rend="opener">Scr. Romae. <seg rend="salute">Cicero Attico salutem</seg></label>'
                  + _section('1', '<p>Ego.</p>')), _LETTERS,
     "the edition > letter 1 > label has text outside its parts, which isn't read there."),
    (_letter('31', '<l n="18">ut fecere</l><label>Ausonio Paulinus</label><l n="19">Quid abdicatas</l>'), _LETTERS,
     "the edition > letter 31 holds a <label> without a type, which the edition should give one, or the element that "
     "it stands for."),
    (_letter('1', '<head>Ad Atticum</head><label rend="opener"><seg rend="salute">Cicero Attico salutem</seg></label>'
                  + _section('1', '<p>Ego.</p>')), _LETTERS,
     "the edition > letter 1 has a title after its text or another title."),
    (_letter('1', '<label rend="opener"><seg rend="salute">Cicero Attico salutem</seg></label><head>Ad Atticum</head>'
                  + _section('1', '<p>Ego.</p>')), _LETTERS,
     "the edition > letter 1 has a title after its text or another title."),
    (_letter('1', _section('1', '<p>Ego.</p>') + '<label rend="opener"><seg rend="salute">Cicero Attico '
                                                  'salutem</seg></label>'), _LETTERS,
     "the edition > letter 1 has a title after its text or another title."),
    (_section('1', '<p>Amor <label rend="opener"><seg rend="dateline">Scr. Romae.</seg></label> meus.</p>'), _SECTIONS,
     "the edition > section 1 > p holds <seg>, which isn't read there."),
    (_section('1', '<p>Amor <seg rend="salute">Caesar Oppio salutem</seg> meus.</p>'), _SECTIONS,
     "the edition > section 1 > p holds <seg>, which isn't read there."),
    (_section('1', '<l>Amor <label rend="opener"><seg rend="salute">Caesar Oppio salutem</seg></label></l>'), _SECTIONS,
     "the edition > section 1 > l holds a <label> without a type, which the edition should give one, or the element "
     "that it stands for."),
    ('<label rend="opener">Diocletiano Augusto Aelius Spartianus suus sal.</label>' + _section('1', '<p>Ego.</p>'),
     _SECTIONS,
     "the edition holds a <label> without a type, which the edition should give one, or the element that it stands "
     "for."),
    (_section('1', '<label type="opener">Item eiusdem ad eundem</label><p>Postulas.</p>'), _SECTIONS,
     "the edition > section 1 holds <label>, which isn't read in a section."),
], ids=["an opener's greeting in an emph", "an opener's text outside its greeting and its dateline",
        "a label in a letter that isn't its opener", "a greeting after a heading", "a heading after a greeting",
        "an opener after the letter's text", "a dateline inside a paragraph", "a greeting outside an opener",
        "an opener inside a verse", "an opener straight in the edition", "an opener straight in a section"])
def test_an_opener_outside_a_letter_s_parts_and_outside_a_paragraph_s_text_or_with_other_parts_raises(body, cited,
                                                                                                         error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


@pytest.mark.parametrize("body, error", [
    ('<div type="textpart" subtype="letter">' + _section('1', '<p>Ego.</p>') + '</div>',
     "A letter in the edition has no n."),
    (_letter('1', _letter('2', _section('1', '<p>Ego.</p>'))),
     'the edition > letter 1 holds <div type="textpart" subtype="letter">, but only sections are read there.'),
    (_letter('1', _chapter('2', _section('1', '<p>Ego.</p>'))),
     'the edition > letter 1 holds <div type="textpart" subtype="chapter">, but only sections are read there.'),
], ids=["a letter without n", "a letter of letters", "a letter of chapters"])
def test_a_letter_without_n_or_of_another_kind_of_division_than_sections_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _LETTERS, {}, {})


@pytest.mark.parametrize("body, error", [
    (_letter('27', '<head>AN EUNDEM CUM ILLE AD ALIA MAGIS RESPONDERET NEQUE SE VENTURUM POL1.ICERETUR</head>'
                   '<l n="1">discutimus, Pauline, iugum</l>'),
     "the edition > letter 27 > head has a digit in its text, in 'VENTURUM POL1.ICERETUR', which can only be the "
     "edition's mistake."),
    (_letter('17', '<label rend="opener"><seg rend="salute">CICERO S. D. SER. 5VLPICIO.</seg></label>'
                   + _section('1', '<p>Curius a me diligitur.</p>')),
     "the edition > letter 17 > seg has a digit in its text, in 'SER. 5VLPICIO.', which can only be the edition's "
     "mistake."),
], ids=["a heading", "a greeting"])
def test_a_digit_in_a_letter_s_title_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _LETTERS, {}, {})


def test_a_speech_of_a_collection_is_an_oration_of_sections_with_its_heading_for_its_title():
    edition = _edition('<head>M. TVLLI CICERONIS ORATIONES</head>'
                       + _speech('1', '<head>IN M. ANTONIVM ORATIO PHILIPPICA PRIMA</head>'
                                      + _section('1', '<p>Antequam de re publica.</p>'))
                       + _speech('2', '<head>ORATIO SECVNDA</head>' + _section('1', '<p>Quonam meo fato.</p>')))

    assert read_edition(edition, _SPEECHES_AND_SECTIONS, {}, {}) == (
        Division('ORAT', '1', (_title('1', 'IN M. ANTONIVM ORATIO PHILIPPICA PRIMA'),
                               Division('SECT', '1', (_paragraph('1.1', 'Antequam de re publica.'),), ())), ()),
        Division('ORAT', '2', (_title('2', 'ORATIO SECVNDA'),
                               Division('SECT', '1', (_paragraph('2.1', 'Quonam meo fato.'),), ())), ()))


@pytest.mark.parametrize("body, error", [
    ('<div type="textpart" subtype="speech">' + _section('1', '<p>Quod si quis.</p>') + '</div>',
     "An oration in the edition has no n."),
    (_speech('1', '<p>Antequam de re publica.</p>'),
     "the edition > speech 1 holds <p>, which isn't read in an oration."),
    (_speech('1', _chapter('2', _section('1', '<p>Antequam de re publica.</p>'))),
     'the edition > speech 1 holds <div type="textpart" subtype="chapter">, but only sections are read there.'),
    (_book('1', _speech('1', _section('1', '<p>Antequam de re publica.</p>'))),
     'the edition > book 1 holds <div type="textpart" subtype="speech">, but only poems, chapters, sections and '
     'letters are read there.'),
    (_book('1', '<p>Antequam de re publica.</p>') + _speech('2', _section('1', '<p>Quonam meo fato.</p>')),
     "the edition holds books and speeches, but only one kind of division is read in the edition."),
], ids=["a speech without n", "a speech of paragraphs", "a speech of chapters", "a speech in a book",
        "a speech beside a book"])
def test_a_speech_without_n_of_paragraphs_or_of_chapters_or_inside_or_beside_a_book_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _SPEECHES_AND_SECTIONS, {}, {})


@pytest.mark.parametrize("part, error", [
    ('<note>In senatu habita.</note>', "the edition > speech 1 holds <note>, which isn't read in an oration."),
    ('<milestone unit="chapter" n="1"/>', "the edition > speech 1 holds <milestone>, which isn't read in an oration."),
    ('<lb/>', "the edition > speech 1 holds <lb>, which isn't read in an oration."),
    ('<pb n="p.2"/>', "the edition > speech 1 holds <pb>, which isn't read in an oration."),
], ids=["a note", "a milestone", "a line break", "a page break"])
def test_a_note_a_milestone_a_line_break_or_a_page_break_in_an_oration_raises(part, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_speech('1', '<head>ORATIO SECVNDA</head>' + part
                                      + _section('1', '<p>Quonam meo fato.</p>'))), _SPEECHES_AND_SECTIONS, {}, {})


def test_a_paragraph_of_section_segs_is_its_sections_each_cited_by_its_n_with_a_paragraph_of_its_text():
    edition = _edition(_chapter('1', '<p> <seg type="section" n="1">Miltiades, Cimonis filius.</seg> '
                                     '<seg type="section" n="2">Cuius generis.</seg> </p>')
                       + _chapter('2', '<p><seg type="section" n="1">Ita.</seg></p>'))

    assert read_edition(edition, ('chapter', 'section'), {}, {}) == (
        Division('CHAP', '1', (Division('SECT', '1', (_paragraph('1.1', 'Miltiades, Cimonis filius.'),), ()),
                               Division('SECT', '2', (_paragraph('1.2', 'Cuius generis.'),), ())), ()),
        Division('CHAP', '2', (Division('SECT', '1', (_paragraph('2.1', 'Ita.'),), ()),), ()))


def test_a_book_s_paragraphs_of_section_segs_are_its_sections_after_its_title():
    edition = _edition(_book('Lep', '<head>Oratio Lepidi</head><p><seg type="section" n="1">Clementia.</seg></p>'
                                    '<pb n="p.147"/><p><seg type="section" n="2">Satellites.</seg></p>'))

    assert read_edition(edition, _BOOKS_AND_SECTIONS, {}, {}) == (
        Division('BOOK', 'Lep', (_title('Lep', 'Oratio Lepidi'),
                                 Division('SECT', '1', (_paragraph('Lep.1', 'Clementia.'),), ()),
                                 Division('SECT', '2', (_paragraph('Lep.2', 'Satellites.'),), ())), ()),)


@pytest.mark.parametrize("body, cited, error", [
    (_chapter('1', '<p>Ita <seg type="section" n="1">Miltiades.</seg></p>'), _CHAPTERS,
     "the edition > chapter 1 > p has text outside its parts, which isn't read there."),
    (_chapter('1', '<p>Ita.</p><p><seg type="section" n="1">Miltiades.</seg></p>'), _CHAPTERS,
     "the edition > chapter 1 > p has text outside its parts, which isn't read there."),
    (_chapter('1', '<p><seg type="section" n="1">Miltiades.</seg><pb n="p.2"/></p>'), _CHAPTERS,
     "the edition > chapter 1 > p holds <pb>, which isn't read there."),
    (_chapter('1', '<p><seg type="section">Miltiades.</seg></p>'), _CHAPTERS,
     "A section in the edition > chapter 1 has no n."),
    (_chapter('1', '<p><seg type="section" n="1" xml:lang="eng">Miltiades.</seg></p>'), _CHAPTERS,
     'the edition > chapter 1 > p holds <seg xml:lang="eng">, but besides Latin only grc, greek and latpunic are '
     'read there.'),
    (_chapter('1', '<p><seg type="section" n="1">Milti4ades.</seg></p>'), _CHAPTERS,
     "the edition > chapter 1 > section 1 > seg has a digit in its text, in 'Milti4ades.', which can only be the "
     "edition's mistake."),
    (_chapter('1', '<p><seg type="section" n="1">Miltiades.</seg></p>' + _section('2', '<p>Ita.</p>')), _CHAPTERS,
     "the edition > chapter 1 holds divisions and <p>, but only divisions or text of its own are read in a chapter, "
     "not both."),
    (_chapter('1', '<gap reason="lost"/><p><seg type="section" n="1">Miltiades.</seg></p>'), _CHAPTERS,
     "the edition > chapter 1 holds a lost passage with no verse or paragraph right before it, or at its start "
     "right after it, which isn't read there."),
    (_chapter('1', '<p><seg type="section" n="1">Miltiades.</seg></p><gap reason="lost"/>'), _CHAPTERS,
     "the edition > chapter 1 holds a lost passage with no verse or paragraph right before it, or at its start "
     "right after it, which isn't read there."),
    (_poem('1', '<p><seg type="section" n="1">Miltiades.</seg></p>'), _POEMS,
     "the edition > poem 1 > p holds <seg>, which isn't read there."),
    (_section('1', '<p><seg type="section" n="1">Miltiades.</seg></p>'), _SECTIONS,
     "the edition > section 1 > p holds <seg>, which isn't read there."),
], ids=["text outside the segs", "a paragraph without segs beside them", "a page break beside the segs",
        "a seg without n", "a seg in a language that isn't read", "a digit in a seg",
        "a division beside a paragraph of segs", "a lost passage before a paragraph of segs",
        "a lost passage after a paragraph of segs", "a paragraph of segs in a poem",
        "a paragraph of segs in a section"])
def test_a_paragraph_of_section_segs_with_anything_else_beside_them_or_where_no_section_is_read_raises(body, cited,
                                                                                                     error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), cited, {}, {})


def test_a_stage_direction_is_the_title_of_its_scene():
    edition = _edition(_act('1', _scene('1', '<milestone unit="card" resp="perseus" n="28"/> '
                                             '<stage>(SIMO. SOSIA.)</stage> <sp><speaker>SI.</speaker>'
                                             '<l n="28">Vos istaec intro auferte.</l></sp>')))

    assert read_edition(edition, _LINES_ONLY, {}, {}) == (
        Division('ACT', '1', (Division('SCEN', '1', (
            _title('28', '(SIMO. SOSIA.)'),
            Division('SPCH', None, (_title('28', 'SI.'), _verse('28', '28', 'Vos istaec intro auferte.')), ())), ()),
        ), ()),)


def test_a_stage_direction_straight_in_the_edition_is_left_out():
    edition = _edition('<sp><speaker>AN.</speaker><l n="813">quo non nata iacent.</l></sp> '
                       '<stage>Andromacha Senex Astyanax</stage> <sp><speaker>AN.</speaker>'
                       '<l n="814">Quid, o fidelis.</l></sp>')

    assert read_edition(edition, _LINES_ONLY, {}, {}) == (
        Division('SPCH', None, (_title('813', 'AN.'), _verse('813', '813', 'quo non nata iacent.')), ()),
        Division('SPCH', None, (_title('814', 'AN.'), _verse('814', '814', 'Quid, o fidelis.')), ()))


@pytest.mark.parametrize("body, error", [
    (_act('1', _scene('1', '<sp><speaker>SI.</speaker><l n="28">Vos.</l></sp><stage>(SIMO. SOSIA.)</stage>')),
     "the edition > act 1 > scene 1 has a title after its text or another title."),
    (_act('1', _scene('1', '<head>Scaena prima</head><stage>(SIMO. SOSIA.)</stage><l n="28">Vos.</l>')),
     "the edition > act 1 > scene 1 has a title after its text or another title."),
    (_act('1', '<stage>(SIMO. SOSIA.)</stage>' + _scene('1', '<l n="28">Vos.</l>')),
     "the edition > act 1 holds <stage>, which isn't read in an act."),
    (_act('1', _scene('1', '<sp><speaker>SI.</speaker><stage>(SIMO. SOSIA.)</stage><l n="28">Vos.</l></sp>')),
     "the edition > act 1 > scene 1 > sp holds <stage>, which isn't read in a speech."),
], ids=["after the scene's text", "after the scene's heading", "in an act", "in a speech"])
def test_a_stage_direction_after_its_scene_s_text_or_title_or_in_an_act_or_a_speech_raises(body, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(body), _LINES_ONLY, {}, {})


@pytest.mark.parametrize("part, error", [
    ('<note>Desunt cetera.</note>', "the edition > act 1 holds <note>, which isn't read in an act."),
    ('<milestone unit="card" n="1"/>', "the edition > act 1 holds <milestone>, which isn't read in an act."),
    ('<lb/>', "the edition > act 1 holds <lb>, which isn't read in an act."),
    ('<pb n="p.2"/>', "the edition > act 1 holds <pb>, which isn't read in an act."),
], ids=["a note", "a milestone", "a line break", "a page break"])
def test_a_note_a_milestone_a_line_break_or_a_page_break_in_an_act_raises(part, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_act('1', '<head>ACTVS I</head>' + part + _scene('1', '<l n="28">Vos.</l>'))),
                     _LINES_ONLY, {}, {})


def test_a_speaker_s_label_in_a_paragraph_is_the_title_of_a_speech_of_the_words_after_it_up_to_the_next_label():
    edition = _edition(_section('62', '<p>Et Scipio: Tum magis adsentiare, Laeli. <label type="speaker">L.</label> '
                                      'Quaenam ista sunt? <label type="speaker">S.</label> Tum ille: Videsne?</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (Division('SECT', '62', (
        _paragraph('62', 'Et Scipio: Tum magis adsentiare, Laeli. '),
        Division('SPCH', None, (_title('62', 'L.'), _paragraph('62', ' Quaenam ista sunt? ')), ()),
        Division('SPCH', None, (_title('62', 'S.'), _paragraph('62', ' Tum ille: Videsne?')), ())), ()),)


def test_a_said_that_names_its_speaker_is_its_words_without_marks_and_its_first_label_the_title_of_their_speech():
    edition = _edition(_section('4', '<p rend="align(indent)"> <milestone unit="chapter" n="2"/>'
                                     '<said who="#Scipio Aemilianus"><label rend="smallcaps">SCIPIO.</label> Saepe '
                                     'numero admirari soleo.</said></p> <p rend="align(indent)">'
                                     '<said who="#Marcus Porcius Cato"><label rend="smallcaps">CATO.</label> Rem haud '
                                     'sane difficilem.</said></p> <p rend="align(indent)">'
                                     '<said who="#Marcus Porcius Cato" rend="merge">quocirca si sapientiam meam '
                                     'admirari soletis.</said></p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (Division('SECT', '4', (
        Division('SPCH', None, (_title('4', 'SCIPIO.', milestones=(MilestoneInABlock('chapter', '2', 0, 0),)),
                                _paragraph('4', ' Saepe numero admirari soleo.')), ()),
        Division('SPCH', None, (_title('4', 'CATO.'), _paragraph('4', ' Rem haud sane difficilem.')), ()),
        _paragraph('4', 'quocirca si sapientiam meam admirari soletis.')), ()),)


def test_a_said_with_no_label_goes_on_with_the_words_of_the_last_said_s_speaker_from_the_division_before():
    edition = _edition(_section('4', '<p><said who="#Marcus Porcius Cato"><label>CATO.</label> Rem.</said></p>')
                       + _section('5', '<p><said who="#Marcus Porcius Cato" rend="merge">quocirca.</said></p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (
        Division('SECT', '4', (Division('SPCH', None, (_title('4', 'CATO.'), _paragraph('4', ' Rem.')), ()),), ()),
        Division('SECT', '5', (_paragraph('5', 'quocirca.'),), ()))


@pytest.mark.parametrize("content, error", [
    ('<p><said who="#Scipio Aemilianus"><label>SCIPIO.</label> Saepe.</said></p> '
     '<p><said who="#Marcus Porcius Cato" rend="merge">quocirca.</said></p>',
     "the edition > section 1 > p holds a <said who=\"#Marcus Porcius Cato\"> that doesn't start with a label, "
     "after a <said who=\"#Scipio Aemilianus\">, but only the last speaker's words are read without one."),
    ('<p><said who="#Scipio Aemilianus"><label>SCIPIO.</label> Saepe.</said></p> '
     '<p><said who="#Scipio Aemilianus">numero.</said></p> <p><said who="#Marcus Porcius Cato">quocirca.</said></p>',
     "the edition > section 1 > p holds a <said who=\"#Marcus Porcius Cato\"> that doesn't start with a label, "
     "after a <said who=\"#Scipio Aemilianus\">, but only the last speaker's words are read without one."),
    ('<p><said who="#Marcus Porcius Cato" rend="merge">quocirca.</said></p>',
     "the edition > section 1 > p holds a <said who=\"#Marcus Porcius Cato\"> that doesn't start with a label, "
     "with no <said> with a who before it, but only the last speaker's words are read without one."),
    ('<p><said who="#Scipio Aemilianus"><label>SCIPIO.</label> Saepe <note><said who="#Marcus Porcius Cato">Rem.'
     '</said></note> soleo.</said></p> <p><said who="#Marcus Porcius Cato" rend="merge">quocirca.</said></p>',
     "the edition > section 1 > p holds a <said who=\"#Marcus Porcius Cato\"> that doesn't start with a label, "
     "after a <said who=\"#Scipio Aemilianus\">, but only the last speaker's words are read without one."),
    ('<p><said who="#Scipio Aemilianus"><label>SCIPIO.</label> Saepe.</said></p> '
     '<p><said who="#Marcus Porcius Cato">quocirca <label type="speaker">CATO.</label> Rem.</said></p>',
     "the edition > section 1 > p holds a <said who=\"#Marcus Porcius Cato\"> that doesn't start with a label, "
     "after a <said who=\"#Scipio Aemilianus\">, but only the last speaker's words are read without one."),
    ('<p><said who="#Scipio Aemilianus"><label>SCIPIO.</label> Saepe.</said></p> '
     '<p><said who="#Marcus Porcius Cato"><milestone unit="chapter" n="2"/>quocirca.</said></p>',
     "the edition > section 1 > p holds a <said who=\"#Marcus Porcius Cato\"> that doesn't start with a label, "
     "after a <said who=\"#Scipio Aemilianus\">, but only the last speaker's words are read without one."),
], ids=["after another speaker's label", "after another speaker's said with no label", "with no said before it",
        "after another speaker's label and a said in a note", "with its label of a type after its text",
        "with a milestone first"])
def test_a_said_with_no_label_that_names_another_speaker_than_the_said_before_it_or_follows_none_raises(content,
                                                                                                         error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_section('1', content)), _SECTIONS, {}, {})


def test_a_said_that_names_no_speaker_is_a_quotation_in_marks_like_a_q():
    edition = _edition(_chapter('3', '<p><seg type="section" n="4">faceret, <said>matrem</said> inquit. at ille '
                                     '<said>merito</said> inquit <said>facio: nam pater.</said></seg></p>'))

    assert read_edition(edition, _CHAPTERS + _SECTIONS, {}, {}) == (Division('CHAP', '3', (Division('SECT', '4', (
        _paragraph('3.4', 'faceret, “matrem” inquit. at ille “merito” inquit “facio: nam pater.”',
                   added_quotation_marks=(AddedQuotationMark(True, None, 0, 9, 10),
                                          AddedQuotationMark(False, None, 0, 16, 17),
                                          AddedQuotationMark(True, None, 0, 34, 35),
                                          AddedQuotationMark(False, None, 0, 41, 42),
                                          AddedQuotationMark(True, None, 0, 50, 51),
                                          AddedQuotationMark(False, None, 0, 68, 69))),), ()),), ()),)


def test_the_name_in_a_speaker_s_label_s_n_is_kept_over_the_label_s_words():
    edition = _edition(_section('1', '<p><label type="speaker" rend="smallcaps" n="Cicero">C.</label> Quid tu?</p>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (Division('SECT', '1', (Division('SPCH', None, (
        _title('1', 'C.')._replace(speakers_names=(SpeakersName('Cicero', 0, 0, 2),)),
        _paragraph('1', ' Quid tu?')), ()),), ()),)


def test_the_lost_passages_after_a_paragraph_that_ends_with_a_speech_end_the_speech_s_words():
    edition = _edition(_section('62', '<p>Ait. <label type="speaker">L.</label> Video, inquit. <gap reason="lost"/> '
                                      '</p> <gap reason="lost"/> <gap reason="lost"/>'))

    assert read_edition(edition, _SECTIONS, {}, {}) == (Division('SECT', '62', (
        _paragraph('62', 'Ait. '),
        Division('SPCH', None, (_title('62', 'L.'), _paragraph(
            '62', ' Video, inquit. ', LostPassage('lost'), ' ', LostPassage('lost'), LostPassage('lost'))), ())), ()),)


@pytest.mark.parametrize("body, cited, divisions", [
    (_chapter('3', '<p><seg type="section" n="4"><label type="speaker">L.</label> Video.</seg></p>'),
     _CHAPTERS + _SECTIONS,
     (Division('CHAP', '3', (Division('SECT', '4', (
         Division('SPCH', None, (_title('3.4', 'L.'), _paragraph('3.4', ' Video.')), ()),), ()),), ()),)),
    (_section('48', '<quote><label type="speaker">M.</label> Quam igitur relinquis? <label type="speaker">S.</label> '
                    'Tum ille: Quid?</quote>'),
     _SECTIONS,
     (Division('SECT', '48', (
         Division('SPCH', None, (_title('48', 'M.'), _paragraph('48', ' Quam igitur relinquis? ')), ()),
         Division('SPCH', None, (_title('48', 'S.'), _paragraph('48', ' Tum ille: Quid?')), ())), ()),)),
    (_section('48', '<p> <quote> <label type="speaker">M.</label> Quam igitur relinquis? '
                    '<label type="speaker">S.</label> Tum ille: Quid? <gap reason="lost"/> </quote> <pb n="p.352"/> '
                    '<gap reason="lost"/> </p>'),
     _SECTIONS,
     (Division('SECT', '48', (
         Division('SPCH', None, (_title('48', 'M.'), _paragraph('48', ' Quam igitur relinquis? ')), ()),
         Division('SPCH', None, (_title('48', 'S.'), _paragraph(
             '48', ' Tum ille: Quid? ', LostPassage('lost'), '   ', LostPassage('lost'), ' ')), ())), ()),)),
], ids=["in a section's seg", "in a quote of text straight in a section",
        "in a quote without a rend straight in a paragraph, De re publica's shape"])
def test_a_speaker_s_label_in_any_paragraph_of_a_division_is_the_title_of_a_speech(body, cited, divisions):
    assert read_edition(_edition(body), cited, {}, {}) == divisions


@pytest.mark.parametrize("content, error", [
    ('<p>Ait <q>Roma <label type="speaker">L.</label> est.</q></p>',
     "the edition > section 1 > p holds a speaker's label in a <q>, which isn't read there."),
    ('<p>Ait <said>Roma <label type="speaker">L.</label> est.</said></p>',
     "the edition > section 1 > p holds a speaker's label in a <said>, which isn't read there."),
    ('<p>Ait <q><said who="#Laelius"><label>L.</label> Roma est.</said></q></p>',
     "the edition > section 1 > p holds a speaker's label in a <said>, which isn't read there."),
    ('<p>Ait <q><p>Roma <label type="speaker">L.</label> est.</p></q></p>',
     "the edition > section 1 > p holds a speaker's label in a <p>, which isn't read there."),
    ('<p>Ait <quote rend="blockquote"><label type="speaker">L.</label> Roma est.</quote></p>',
     "the edition > section 1 > p holds a speaker's label in a <quote>, which isn't read there."),
    ('<p>Ait <quote rend="italic"><label type="speaker">L.</label> Roma est.</quote></p>',
     "the edition > section 1 > p holds a speaker's label in a <quote>, which isn't read there."),
    ('<p>Ait <q><quote><label type="speaker">L.</label> Roma est.</quote></q></p>',
     "the edition > section 1 > p holds a speaker's label in a <quote>, which isn't read there."),
    ('<p><hi rend="italic"><label type="speaker">L.</label></hi> Roma est.</p>',
     "the edition > section 1 > p holds a speaker's label in a <hi>, which isn't read there."),
], ids=["inside a quotation", "inside a said that names no speaker",
        "first in a said that names its speaker inside a quotation", "inside a paragraph of a quotation",
        "inside an indented quote", "inside a quote in italics", "inside a quote inside a quotation",
        "inside a rendition"])
def test_a_speaker_s_label_inside_another_element_of_its_paragraph_raises(content, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_section('1', content)), _SECTIONS, {}, {})


@pytest.mark.parametrize("content, error", [
    ('<p>Ait. <label type="speaker"></label> Video.</p>', "the edition > section 1 > p > label has no text."),
    ('<p>Video, inquit. <label type="speaker">L.</label> </p>', "the edition > section 1 > p has no text."),
    ('<p>Ait. <label type="speaker"><l>L.</l></label> Video.</p>',
     "the edition > section 1 > p holds <l>, which isn't read there."),
    ('<p>Ait. <label type="speaker">L. <label type="speaker">S.</label></label> Video.</p>',
     "the edition > section 1 > p holds <label>, which isn't read there."),
    ('<gap reason="lost"/><p><label type="speaker">L.</label> Video.</p>',
     "the edition > section 1 holds a lost passage with no verse or paragraph right before it, or at its start right "
     "after it, which isn't read there."),
], ids=["with no words in it", "with no words after it", "with a verse inside it", "with a label inside it",
        "after a lost passage before its paragraph"])
def test_a_speaker_s_label_with_no_words_in_it_or_after_it_or_a_part_inside_it_or_a_lost_passage_before_it_raises(
        content, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        read_edition(_edition(_section('1', content)), _SECTIONS, {}, {})
