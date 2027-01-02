import logging
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import pytest
import requests
from latin_numerals import Kind, Token, forms_of, value_of

from scripts.common.services import MACRONIZER_URL
from scripts.library import process_work
from scripts.library.util.abbreviations import starts_with_a_stem_of
from scripts.library.util.proper_noun import ProperNounState
from scripts.library.util.spelling import LetterConvention
from scripts.library.util.token_classification import TokenType

_CARMEN_FILES = Path(__file__).parent / 'fixtures' / 'carmen'
# u and v apart, i for both i and j
_CARMEN_LETTERS = LetterConvention(uv_lowercase="uv", uv_capitals="UV", ij_lowercase="i", ij_capitals="I")
_CARMEN_WORK = process_work.WorkConfiguration(
    edition_urn='urn:cts:latinLit:fict001.fict001.fict-lat1', work_name='Carmen Fictoris', author_name='Fictor Novus',
    cited_division_subtypes=('book', 'poem'), types_by_n={}, division_types_by_subtype_used_for_another_kind={},
    letter_convention=_CARMEN_LETTERS, spellings_beyond_the_letter_convention_by_printed_word={},
    is_a_numeral_by_idx_of_the_token_that_could_be_a_word={},
    is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={},
    period_ends_the_sentence_by_idx_of_the_numeral_before_it={},
    is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={},
    idx_of_the_month_by_idx_of_the_day_s_first_token={},
    chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={},
    idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={},
    first_idxs_of_days_whose_count_is_checked_against_the_text=[], expansions={},
    macronizations_of_words_printed_short={}, cited_edition_urns_by_idx_of_the_title_s_first_token={},
    unsettled_printed_marks={}, quotations_inside_printed_marks_by_idx_of_the_opening_mark={},
    notes_checked_against_the_page=[], proper_noun_overrides={},
    author_abbreviations=('Fict.',), work_abbreviations=('Carm.', 'C. F.'),
    work_about_file=str(_CARMEN_FILES / 'work_about.txt'), author_about_file=str(_CARMEN_FILES / 'author_about.txt'),
    author_image_file=str(_CARMEN_FILES / 'author_image.bin'))


@pytest.fixture(autouse=True)
def _forget_morpheus_answers():
    process_work._answers_by_spelling.clear()
    for cached in (process_work._morpheus_reading, process_work.determine_proper_noun_state):
        cached.cache_clear()


class _Response:
    status_code = 201

    def __init__(self, analyses):
        self.analyses = analyses

    def json(self):
        return self.analyses


class _Inflection(NamedTuple):
    """An inflection with its stem and suffix as Morpheus writes them, such as 'ob:jurg' and 'a_bat'"""
    stem: str
    suffix: str | None = None
    pofs: str | None = None
    mood: str | None = None


class _Entry(NamedTuple):
    headword: str
    inflections: tuple


def _entry(headword, *surfaces):
    """Returns an entry for the headword with one inflection per surface. A surface is a stem, a stem and a suffix, or
    an _Inflection"""
    return _Entry(headword, surfaces)


def _inflection(surface) -> _Inflection:
    if isinstance(surface, _Inflection):
        return surface
    return _Inflection(surface) if isinstance(surface, str) else _Inflection(*surface)


def _inflection_in_json(inflection: _Inflection) -> dict:
    suffix = {"suff": {"$": inflection.suffix}} if inflection.suffix else {}
    return {"term": {"stem": {"$": inflection.stem}, **suffix},
            **({"pofs": {"$": inflection.pofs}} if inflection.pofs else {}),
            **({"mood": {"$": inflection.mood}} if inflection.mood else {})}


def _one_or_a_list(items: list):
    """Returns a single item without a list around, like the API"""
    return items[0] if len(items) == 1 else items


def _analysis(answer) -> dict:
    """Returns Morpheus's analysis for an _Entry, or for a list of surfaces with the headword x"""
    entry = answer if isinstance(answer, _Entry) else _Entry("x", tuple(answer))
    inflections = [_inflection_in_json(_inflection(surface)) for surface in entry.inflections]
    body = {"rest": {"entry": {"dict": {"hdwd": {"$": entry.headword}}, "infl": _one_or_a_list(inflections)}}}
    return {"RDF": {"Annotation": {"Body": body} if inflections else {}}}


def _morpheus(monkeypatch, answers) -> list:
    """Makes Morpheus give each word in answers that answer, and any other word no analysis.
    Returns the words of each request, in order."""
    words_by_request = []

    def post(url, json, params, timeout):
        words_by_request.append(json)
        return _Response([_analysis(answers.get(word, [])) for word in json])

    monkeypatch.setattr(requests, "post", post)
    return words_by_request


@pytest.mark.parametrize("word", ["seque", "Seque", "SEQUE"])
def test_find_enclitic_finds_a_common_word_enclitic_in_any_case(monkeypatch, word):
    _morpheus(monkeypatch, {"seque": _entry("sui", "se")})

    assert process_work.find_enclitic(word, _CARMEN_LETTERS) == "que"


@pytest.mark.parametrize("word", ["Caesarque", "caesarque"])
def test_find_enclitic_finds_a_proper_noun_enclitic_in_any_case(monkeypatch, word):
    _morpheus(monkeypatch, {"Caesarque": _entry("Caesar", ("Caesa^r", "*"))})

    assert process_work.find_enclitic(word, _CARMEN_LETTERS) == "que"


@pytest.mark.parametrize("word, expected", [("iam", "jam"), ("Iam", "Jam"), ("voluit", "voluit"), ("ait", "ait")])
def test_spelled_with_morpheus_letters_takes_morpheus_j_and_keeps_the_edition_u(monkeypatch, word, expected):
    _morpheus(monkeypatch, {"iam": ["jam"], "voluit": ["voluit", "volvit"], "ait": ["ait"]})

    assert process_work.spelled_with_morpheus_letters(word, _CARMEN_LETTERS) == expected


def test_a_host_that_morpheus_spells_with_j_gets_its_enclitic(monkeypatch):
    _morpheus(monkeypatch, {"iamque": ["jam"]})

    assert (process_work.find_enclitic("Iamque", _CARMEN_LETTERS),
            process_work.spelled_with_morpheus_letters("Iamque", _CARMEN_LETTERS)) == ("que", "Jamque")


def test_a_word_gets_what_the_letters_of_its_work_give_it_whatever_another_work_got_before(monkeypatch):
    _morpheus(monkeypatch, {"iamque": ["jam"]})
    i_and_j_apart = _CARMEN_LETTERS._replace(ij_lowercase="ij", ij_capitals="IJ")

    assert [(process_work.find_enclitic("Iamque", letters),
             process_work.spelled_with_morpheus_letters("Iamque", letters))
            for letters in (_CARMEN_LETTERS, i_and_j_apart, _CARMEN_LETTERS)] == [
        ("que", "Jamque"), (None, "Iamque"), ("que", "Jamque")]


@pytest.mark.parametrize("stem, suffix, expected", [("ob:jurg", "a_bat", "objurgabat"), ("vi^r", "*", "vir")])
def test_a_surface_form_leaves_out_the_prefix_and_empty_suffix_marks(stem, suffix, expected):
    assert process_work._lowercase_surface_form_without_morpheus_marks(
        _inflection_in_json(_Inflection(stem, suffix))) == expected


@pytest.mark.parametrize("word, expected", [("obiurgabat", "objurgabat"), ("Obiurgabat", "Objurgabat")])
def test_a_compound_that_morpheus_spells_with_j_gets_it(monkeypatch, word, expected):
    _morpheus(monkeypatch, {"obiurgabat": [("ob:jurg", "a_bat")]})

    assert process_work.spelled_with_morpheus_letters(word, _CARMEN_LETTERS) == expected


@pytest.mark.parametrize("word, host, expected", [("obiurgatque", ("ob:jurg", "at"), "objurgatque"),
                                                  ("virque", ("vi^r", "*"), "virque")])
def test_a_compound_host_or_a_host_without_a_suffix_gets_its_enclitic(monkeypatch, word, host, expected):
    _morpheus(monkeypatch, {word: [host]})

    assert process_work.find_enclitic(word, _CARMEN_LETTERS) == "que"
    assert process_work.spelled_with_morpheus_letters(word, _CARMEN_LETTERS) == expected


@pytest.mark.parametrize("unreachable", ["musaque", "musa"], ids=["the word", "its host"])
def test_a_request_to_morpheus_that_fails_raises_and_leaves_nothing_cached(monkeypatch, unreachable):
    _morpheus(monkeypatch, {"musa": _entry("musa", ("mu^s", "a"))})
    answer = requests.post

    def post(url, json, params, timeout):
        if unreachable in json:
            raise requests.exceptions.ConnectionError(f"No answer for '{unreachable}'")
        return answer(url, json=json, params=params, timeout=timeout)

    monkeypatch.setattr(requests, "post", post)
    with pytest.raises(requests.exceptions.ConnectionError):
        process_work.find_enclitic("musaque", _CARMEN_LETTERS)
    monkeypatch.setattr(requests, "post", answer)

    assert process_work.find_enclitic("musaque", _CARMEN_LETTERS) == "que"


def test_the_spellings_are_divided_among_requests(monkeypatch):
    monkeypatch.setattr(process_work, "_SPELLINGS_PER_REQUEST", 3)
    asked = _morpheus(monkeypatch, {})

    process_work._ask_morpheus_at_once_for_the_readings_of(["musa", "arma", "Musa"])

    assert asked == [["musa", "Musa", "arma"], ["Arma"]]


def test_a_word_is_asked_for_with_each_host_that_a_reading_can_need(monkeypatch):
    asked = _morpheus(monkeypatch, {"musa": _entry("musa", ("mu^s", "a"))})

    process_work._ask_morpheus_at_once_for_the_readings_of(["Musaque", "ne", "agedum"])

    assert [process_work.find_enclitic(word, _CARMEN_LETTERS) for word in ("Musaque", "ne", "agedum")] == [
        "que", None, None]
    assert asked == [["musaque", "Musaque", "musa", "Musa", "musaq", "Musaq", "ne", "Ne", "agedum", "Agedum", "age",
                      "Age"]]


def test_a_capitalized_word_is_asked_for_apart_from_the_lowercase_forms(monkeypatch):
    requested_params = []

    def post(url, json, params, timeout):
        requested_params.append(params)
        return _Response([_analysis([]) for _ in json])

    monkeypatch.setattr(requests, "post", post)
    process_work.find_enclitic("Seque", _CARMEN_LETTERS)

    assert {params["strictCase"] for params in requested_params} == {"1"}


# Morpheus splits iove as io and ve, and knows Iove whole, under Juppiter
_IO = _entry("io", _Inflection("i^o", pofs="exclamation"))
_IOVE = {"iove": _IO, "io": _IO, "Iove": _entry("Juppiter", ("Jov", "e"))}


def test_a_word_that_morpheus_knows_whole_in_one_case_has_no_enclitic(monkeypatch):
    _morpheus(monkeypatch, _IOVE)

    assert process_work.find_enclitic("Iove", _CARMEN_LETTERS) is None
    assert process_work.spelled_with_morpheus_letters("Iove", _CARMEN_LETTERS) == "Jove"


def test_a_word_that_morpheus_knows_whole_only_as_a_name_is_a_name(monkeypatch):
    _morpheus(monkeypatch, _IOVE)

    assert process_work.determine_proper_noun_state("Iove", True, False, _CARMEN_LETTERS) == (ProperNounState.YES,
                                                                                               ProperNounState.YES)


def test_an_adjective_from_a_name_that_the_edition_prints_lowercase_is_common(monkeypatch):
    # Phaedrus 4.6.10, tartareo specu: Morpheus has only the proper adjective Tartareus, under its capitalized stem
    _morpheus(monkeypatch, {"Tartareo": _entry("Tartareus", ("Tartare^", "o_"))})

    assert process_work.determine_proper_noun_state("tartareo", False, False, _CARMEN_LETTERS) == (
        ProperNounState.YES, ProperNounState.NO)


def test_a_common_word_with_a_capital_inside_a_sentence_is_a_proper_use_of_it(monkeypatch):
    # A personification: Phaedrus's Religio at 4.11.4
    _morpheus(monkeypatch, {"religio": _entry("religio", ("re^li^gi^", "o_"))})

    assert process_work.determine_proper_noun_state("Religio", False, False, _CARMEN_LETTERS) == (
        ProperNounState.NO, ProperNounState.EITHER)


def test_a_word_that_morpheus_knows_whole_in_one_case_is_read_without_an_answer_for_a_host(monkeypatch):
    asked = _morpheus(monkeypatch, _IOVE)

    process_work.find_enclitic("Iove", _CARMEN_LETTERS)
    process_work.morpheus_surfaces("iove", _CARMEN_LETTERS)
    process_work.determine_proper_noun_state("Iove", True, False, _CARMEN_LETTERS)

    assert asked == [["iove"], ["Iove"]]


def test_a_split_in_one_case_still_asks_for_the_host_in_the_other(monkeypatch):
    asked = _morpheus(monkeypatch, {"jubetque": _entry("jubeo", ("jub", "et"))})

    assert process_work.find_enclitic("Jubetque", _CARMEN_LETTERS) == "que"
    assert asked == [["jubetque"], ["Jubetque"], ["Jubet"]]


def test_a_name_that_only_the_capitalized_host_has_counts(monkeypatch):
    _morpheus(monkeypatch, {"venereque": _entry("venio", ("ve_n", "e_re")), "Venere": _entry("Venus", ("Vener", "e"))})

    assert process_work.find_enclitic("Venereque", _CARMEN_LETTERS) == "que"
    assert process_work.determine_proper_noun_state("Venereque", False, False, _CARMEN_LETTERS) == (
        ProperNounState.EITHER, ProperNounState.YES)


def test_a_word_that_neither_case_knows_gets_the_enclitic_of_a_host_that_answers(monkeypatch):
    asked = _morpheus(monkeypatch, {"musa": _entry("musa", ("mu^s", "a"))})

    assert process_work.find_enclitic("Musaque", _CARMEN_LETTERS) == "que"
    assert process_work.morpheus_surfaces("Musaque", _CARMEN_LETTERS) == {"musa"}
    assert asked == [["musaque"], ["Musaque"], ["musa"], ["Musa"]]


_AGE = _Inflection("ag", "e", mood="imperative")
_AGE_AS_A_NOUN = _Inflection("ag", "e", pofs="noun")


@pytest.mark.parametrize("word, answers, expected", [
    ("agedum", {"agedum": _entry("ago", _AGE)}, "dum"),
    ("ehodum", {"ehodum": _entry("eho", _Inflection("eho", pofs="exclamation"))}, "dum"),
    ("agedum", {"agedum": _entry("x", _AGE_AS_A_NOUN), "age": _entry("ago", _AGE)}, "dum"),
    ("agedum", {"agedum": _entry("x", _AGE_AS_A_NOUN), "age": _entry("x", _AGE_AS_A_NOUN)}, None),
    ("vixdum", {"vix": _entry("vix", _Inflection("vix", pofs="adverb"))}, "dum"),
    ("agedum", {"age": _entry("x", _AGE_AS_A_NOUN)}, None),
])
def test_dum_is_an_enclitic_only_after_an_imperative_an_interjection_or_an_adverb(monkeypatch, word, answers,
                                                                                    expected):
    _morpheus(monkeypatch, answers)

    assert process_work.find_enclitic(word, _CARMEN_LETTERS) == expected
    assert bool(process_work.morpheus_surfaces(word, _CARMEN_LETTERS)) == (expected is not None)


_CARMEN = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Carmen</title><author>Fictor</author></titleStmt></fileDesc>
  </teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1"><div type="textpart" subtype="poem" n="1">
    <l n="1">Levis et levis est.</l>
    <l n="2">Est levis, levis.</l>
    <l n="3">iacere et iacere iam.</l>
  </div></div></div></body></text>
</TEI>"""
_CARMEN_ANALYSES = {word: _entry(headword, surface)
                    for word, headword, surface in [("levis", "levis", "levis"), ("et", "et", "et"),
                                                    ("est", "sum", "est"), ("iacere", "jaceo", "jacere"),
                                                    ("iam", "jam", "jam"), ("i", "eo", "i")]}
# Certain of levis as lĕvis in the first verse and as lēvis in the second, except for the last levis, of iacere as
# jacēre and as jacere, and of iam
_CARMEN_MACRONIZED = [("Levis", "Levis", 0), ("et", "et", 0), ("levis", "levis", 0), ("est", "est", 0), (".", ".", 0),
                      ("Est", "Est", 0), ("levis", "lēvis", 0), (",", ",", 0), ("levis", "levis", 2), (".", ".", 0),
                      ("iacere", "iacēre", 0), ("et", "et", 0), ("iacere", "iacere", 0), ("iam", "iam", 0),
                      (".", ".", 0)]


def _macronizer_answers(monkeypatch, macronized):
    """Makes the macronizer answer any text with macronized, a list of (word, macronized word, mask)."""
    monkeypatch.setattr(process_work, "macronize_text", lambda text: [
        process_work.TokenResult(word=word, is_word=word.isalpha(), macronized=macronized, uncertainty_mask=mask,
                                 candidates=[])
        for word, macronized, mask in macronized])


def _process_carmen(monkeypatch, output_dir, xml=_CARMEN, macronized=_CARMEN_MACRONIZED, work=_CARMEN_WORK):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    process_work.determine_proper_noun_state.cache_clear()
    _macronizer_answers(monkeypatch, macronized)
    process_work.process_verse(xml, output_dir, work)


@pytest.fixture
def carmen(monkeypatch, tmp_path):
    _process_carmen(monkeypatch, tmp_path)
    return tmp_path


def _rows(csv_path, *dropped_columns):
    return sorted(map(tuple, pd.read_csv(csv_path).drop(columns=list(dropped_columns)).values.tolist()))


def test_each_certain_occurrence_of_a_word_that_the_work_macronizes_in_two_ways_gets_its_own_macronization(carmen):
    assert _rows(carmen / "work_macronizations.csv", "workId") == [
        (0, "Levis", 0), (2, "levis", 0), (6, "lēvis", 0), (8, "levis", 2), (10, "jacēre", 0), (12, "jacere", 0)]


def test_only_the_macronizations_that_the_certain_occurrences_agree_on_are_unambiguous(carmen):
    assert _rows(carmen / "unambiguous_macronizations.csv") == [
        (",", ","), (".", "."), ("est", "est"), ("et", "et"), ("jam", "jam")]


def test_a_request_to_the_macronizer_that_fails_raises_and_writes_nothing(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    process_work.determine_proper_noun_state.cache_clear()

    answer_of_morpheus = requests.post

    def post(url, **request):
        if url == MACRONIZER_URL:
            raise requests.exceptions.ConnectionError("No answer from the macronizer")
        return answer_of_morpheus(url, **request)

    monkeypatch.setattr(requests, "post", post)

    with pytest.raises(requests.exceptions.ConnectionError):
        process_work.process_verse(_CARMEN, tmp_path, _CARMEN_WORK)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("macronized, error", [
    (_CARMEN_MACRONIZED[:-2], "ran out before 'iam'"),
    (_CARMEN_MACRONIZED + [("et", "et", 0)], "returned 1 more results than the text has tokens, from 'et'"),
], ids=["fewer results", "more results"])
def test_macronizer_results_that_dont_match_the_text_raise_and_write_nothing(monkeypatch, tmp_path, macronized, error):
    with pytest.raises(RuntimeError, match=error):
        _process_carmen(monkeypatch, tmp_path, macronized=macronized)
    assert list(tmp_path.iterdir()) == []


def test_a_work_and_the_validation_each_ask_morpheus_once_for_all_new_words(monkeypatch, tmp_path):
    asked = _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_answers(monkeypatch, _CARMEN_MACRONIZED)

    process_work.process_verse(_CARMEN, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(_CARMEN, tmp_path, _CARMEN_WORK)

    # Validation reads the words with Morpheus's letters
    assert asked == [["levis", "Levis", "et", "Et", "est", "Est", "iacere", "Iacere", "iam", "Iam"],
                     ["jacere", "Jacere", "jam", "Jam"]]


def test_a_problem_of_the_configuration_stops_the_work_before_any_request_to_morpheus(monkeypatch, tmp_path):
    asked = _morpheus(monkeypatch, _CARMEN_ANALYSES)

    with pytest.raises(ValueError, match="proper_noun_overrides has idx 0"):
        process_work.process_verse(_CARMEN, tmp_path, _CARMEN_WORK._replace(
            proper_noun_overrides={0: ("Fictor", ProperNounState.YES)}))
    assert asked == []


_CARMEN_WITH_GAPS = _CARMEN.replace('<l n="2">Est levis, levis.</l>', '<l n="2"><gap reason="lost"/></l>\n'
                                    '    <l n="3">Est levis, levis.</l>').replace(
    '<l n="3">iacere et iacere iam.</l>', '<l n="4">iacere et iacere iam.</l>\n    <l n="5"><gap reason="lost"/></l>')


# The second verse loses its end
_CARMEN_WITH_A_LOST_END = _CARMEN.replace('<l n="2">Est levis, levis.</l>',
                                          '<l n="2">Est levis, levis.<gap reason="lost"/></l>')


def test_a_lost_passage_inside_a_verse_passes_validation(monkeypatch, tmp_path):
    _process_carmen(monkeypatch, tmp_path, xml=_CARMEN_WITH_A_LOST_END)

    process_work.validate_csv_files(_CARMEN_WITH_A_LOST_END, tmp_path, _CARMEN_WORK)

    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [("GAP", 0, 10, 10, "lost")]


def test_validation_refuses_a_lost_passage_whose_supplementary_row_is_missing(monkeypatch, tmp_path):
    _process_carmen(monkeypatch, tmp_path, xml=_CARMEN_WITH_A_LOST_END)
    supplementary = pd.read_csv(tmp_path / "work_content_supplementary.csv")
    supplementary[supplementary["typ"] != "GAP"].to_csv(tmp_path / "work_content_supplementary.csv", index=False)

    with pytest.raises(ValueError, match="^" + re.escape(
            "Validation errors found:\n"
            "    Expected exactly one supplementary entry for gap tag at idx 10, found 0") + "$"):
        process_work.validate_csv_files(_CARMEN_WITH_A_LOST_END, tmp_path, _CARMEN_WORK)


@pytest.mark.parametrize("word", ["nan", "null", "NA", "None"])
def test_a_word_that_pandas_takes_for_a_missing_value_passes_validation_as_a_word(monkeypatch, tmp_path, word):
    carmen_with_the_word = _CARMEN.replace("iacere et iacere iam.", f"iacere {word} iacere iam.")
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    process_work.determine_proper_noun_state.cache_clear()
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(carmen_with_the_word, tmp_path, _CARMEN_WORK)

    process_work.validate_csv_files(carmen_with_the_word, tmp_path, _CARMEN_WORK)


def test_a_verse_that_is_only_a_word_that_pandas_takes_for_a_missing_value_passes_validation(monkeypatch, tmp_path):
    carmen_with_the_verse = _CARMEN.replace("iacere et iacere iam.", "nan")
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    process_work.determine_proper_noun_state.cache_clear()
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(carmen_with_the_verse, tmp_path, _CARMEN_WORK)

    process_work.validate_csv_files(carmen_with_the_verse, tmp_path, _CARMEN_WORK)


def test_lost_lines_get_no_macronizer_results(monkeypatch, tmp_path):
    _process_carmen(monkeypatch, tmp_path, xml=_CARMEN_WITH_GAPS)

    assert _rows(tmp_path / "work_macronizations.csv", "workId") == [
        (0, "Levis", 0), (2, "levis", 0), (7, "lēvis", 0), (9, "levis", 2), (11, "jacēre", 0), (13, "jacere", 0)]


# The edition marks the third verse for deletion
_CARMEN_WITH_A_DELETION = _CARMEN.replace('<l n="3">iacere et iacere iam.</l>',
                                          '<l n="3">\n      <del>iacere et iacere iam.</del>\n    </l>')


def test_a_poem_ends_at_the_last_token_of_its_last_verse(monkeypatch, tmp_path):
    _process_carmen(monkeypatch, tmp_path, xml=_CARMEN_WITH_A_DELETION)

    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv")
    assert list(zip(subdivisions["typ"], subdivisions["fromIndex"], subdivisions["toIndex"])) == [
        ("BOOK", 0, 14), ("POEM", 0, 14), ("VERS", 0, 4), ("VERS", 5, 9), ("VERS", 10, 14)]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [("EDIT", 0, 10, 14, "deletion")]


@pytest.mark.parametrize("column", ["fromIndex", "toIndex"])
@pytest.mark.parametrize("index", ["", "14.5", "14.0", "1.4e1", "x"],
                         ids=["missing", "a fraction", "a whole decimal", "scientific notation", "a letter"])
def test_validation_refuses_a_supplementary_index_that_is_no_integer(monkeypatch, tmp_path, column, index):
    _process_carmen(monkeypatch, tmp_path, xml=_CARMEN_WITH_A_DELETION)
    path = tmp_path / "work_content_supplementary.csv"
    pd.read_csv(path).assign(**{column: index}).to_csv(path, index=False)

    with pytest.raises(ValueError, match="^" + re.escape(
            f"work_content_supplementary.csv has a {column} that is missing or no integer.") + "$"):
        process_work.validate_csv_files(_CARMEN_WITH_A_DELETION, tmp_path, _CARMEN_WORK)


_STRUCTURES = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Carmen</title><author>Fictor</author></titleStmt></fileDesc>
  </teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">
    <div type="textpart" subtype="poem" n="1">
      <head>Carmen</head>
      <lg>
        <head xml:lang="eng">Youths</head>
        <l n="1">Roma <q>est</q> levis<note>A note.</note></l>
        <l n="2">et <gap reason="lost"/></l>
      </lg>
      <sp>
        <speaker>Fictor</speaker>
        <l n="3">levis est.</l>
      </sp>
    </div>
    <note>On the book.</note>
  </div></div></body></text>
</TEI>"""


def _macronizer_echoes(monkeypatch):
    """Makes the macronizer certain of every token as it's written. Returns the texts asked for, in order."""
    asked = []

    def macronize_text(text):
        asked.append(text)
        return [process_work.TokenResult(word=token, is_word=token.isalpha(), macronized=token, uncertainty_mask=0,
                                         candidates=[])
                for token in re.findall(r'\w+|[^\w\s]', text)]

    monkeypatch.setattr(process_work, "macronize_text", macronize_text)
    return asked


_STRUCTURES_WORK = _CARMEN_WORK._replace(notes_checked_against_the_page=[('1', 'On the book.')])


@pytest.fixture
def structures(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_STRUCTURES, tmp_path, _STRUCTURES_WORK)
    return tmp_path


def test_line_groups_and_speeches_are_subdivisions_and_divisions_end_at_their_last_token(structures):
    subdivisions = pd.read_csv(structures / "work_content_subdivisions.csv", dtype={"editionLabel": str})
    types_by_node = dict(zip(subdivisions["node"], subdivisions["typ"]))

    assert [(typ, cnt, None if pd.isna(name) else name, types_by_node.get(parent), from_index, to_index,
             None if pd.isna(label) else label)
            for typ, cnt, name, parent, from_index, to_index, label in zip(
                subdivisions["typ"], subdivisions["cnt"], subdivisions["name"], subdivisions["parent"],
                subdivisions["fromIndex"], subdivisions["toIndex"], subdivisions["editionLabel"])] == [
        ("BOOK", 0, None, None, 0, 11, "1"),
        ("POEM", 0, "Carmen", "BOOK", 0, 11, "1"),
        ("TITL", 0, "Carmen", "POEM", 0, 0, None),
        ("LGRP", 0, None, "POEM", 1, 7, None),
        ("VERS", 0, "Roma “est” levis", "LGRP", 1, 5, "1"),
        ("VERS", 1, "et [...]", "LGRP", 6, 7, "2"),
        ("SPCH", 0, "Fictor", "POEM", 8, 11, None),
        ("TITL", 0, "Fictor", "SPCH", 8, 8, None),
        ("VERS", 0, "levis est.", "SPCH", 9, 11, "3"),
    ]


def test_a_title_and_the_block_after_it_start_sentences_and_a_lost_passage_is_a_token(structures):
    contents = pd.read_csv(structures / "work_contents.csv", dtype={"word": str, "sourceReference": str},
                           keep_default_na=False)

    assert list(zip(contents["idx"], contents["word"], contents["sourceReference"], contents["sentenceIdx"],
                    contents["wordIdx"])) == [
        (0, "Carmen", "1.1", 0, "0"), (1, "Roma", "1.1.1", 1, "0"), (2, "“", "1.1.1", 1, ""),
        (3, "est", "1.1.1", 1, "1"), (4, "”", "1.1.1", 1, ""), (5, "levis", "1.1.1", 1, "2"),
        (6, "et", "1.1.2", 1, "3"), (7, "", "1.1.2", 1, ""), (8, "Fictor", "1.1.3", 2, "0"),
        (9, "levis", "1.1.3", 3, "0"), (10, "est", "1.1.3", 3, "1"), (11, ".", "1.1.3", 3, ""),
    ]


def test_notes_and_headings_in_another_language_cover_what_holds_them_and_a_lost_passage_covers_its_token(
        structures):
    assert pd.read_csv(structures / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["NOTE", 0, 1, 5, "A note."], ["GAP", 0, 7, 7, "lost"], ["NOTE", 1, 1, 7, "Youths"],
        ["NOTE", 2, 0, 11, "On the book."]]


# A ‘ in the line group, which code can't follow, and a quotation in the speech after it
_STRUCTURES_WITH_A_QUOTATION_AFTER_A_SINGLE_MARK = _STRUCTURES.replace('<l n="2">et', '<l n="2">‘et').replace(
    '<l n="3">levis est.', '<l n="3"><q>levis</q> est.')


def test_a_printed_mark_that_code_cant_follow_counts_in_its_poem_and_not_only_in_its_line_group_or_speech(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError, match=re.escape(
            f"{_CARMEN_WORK.edition_urn} 1.1.3: the quotation that opens at idx 10, in '“levis” est.', comes after a "
            f"printed mark that code can't follow")):
        process_work.process_verse(_STRUCTURES_WITH_A_QUOTATION_AFTER_A_SINGLE_MARK, tmp_path, _STRUCTURES_WORK)
    assert not any(tmp_path.iterdir())


_GRAECA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Graeca</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition">
    <div type="textpart" subtype="book" n="1">
      <head>Liber <foreign xml:lang="grc">κατ᾽ ἐξοχήν</foreign></head>
      <div type="textpart" subtype="chapter" n="1">
        <p>Ille <foreign xml:lang="grc">παρ᾽ ὁδο\u0301ν</foreign> ait: <foreign xml:lang="grc">ναὶ γάρ.</foreign> Et
          <foreign xml:lang="grc">δείδιμεν· ἐν δοιῇ;</foreign> dixit.</p>
        <p>Scribit <q rend="single" xml:lang="grc">σύν τε δύ’ ἐρχομένω</q> et <foreign xml:lang="grc">ἡ <num
          type="point" xml:lang="grc">ᾱ</num></foreign> mihi.</p>
      </div>
    </div>
    <div type="textpart" subtype="book" n="2">
      <head>Liber 2</head>
      <lg xml:lang="latpunic"><l n="1">ys's chon ych-ibarcu</l><l n="2">ualónuth’ æt <gap reason="lost"/></l></lg>
      <l n="3">Dixit <foreign xml:lang="latpunic">ys chon</foreign>.</l>
    </div>
  </div></body></text>
</TEI>"""
_GRAECA_WORK = _CARMEN_WORK._replace(cited_division_subtypes=('book', 'chapter'),
                                     spellings_beyond_the_letter_convention_by_printed_word={'chon': 'chonn'})


class _Graeca(NamedTuple):
    output_dir: Path
    requests_to_morpheus: list
    texts_asked_of_the_macronizer: list


@pytest.fixture
def graeca(monkeypatch, tmp_path) -> _Graeca:
    requests_to_morpheus = _morpheus(monkeypatch, {})
    texts_asked_of_the_macronizer = _macronizer_echoes(monkeypatch)
    process_work.process_verse(_GRAECA, tmp_path, _GRAECA_WORK)
    return _Graeca(tmp_path, requests_to_morpheus, texts_asked_of_the_macronizer)


def _tokens(output_dir) -> list:
    contents = pd.read_csv(output_dir / "work_contents.csv", dtype={"word": str, "properNounState": str},
                           keep_default_na=False)
    return list(zip(contents["idx"], contents["word"], contents["tokenType"], contents["properNounState"],
                    contents["sentenceIdx"], contents["wordIdx"], contents["ictusBitMask"]))


def test_a_code_switch_s_words_are_of_type_6_and_its_tokens_have_no_state_and_no_word_index(graeca):
    assert _tokens(graeca.output_dir)[:32] == [
        (0, "Liber", 1, "2", 0, "0", 0), (1, "κατ᾽", 6, "", 0, "", 0), (2, "ἐξοχήν", 6, "", 0, "", 0),
        (3, "Ille", 1, "2", 1, "0", 0), (4, "παρ᾽", 6, "", 1, "", 0), (5, "ὁδο\u0301ν", 6, "", 1, "", 0),
        (6, "ait", 1, "0", 1, "1", 0), (7, ":", 4, "", 1, "", 0), (8, "ναὶ", 6, "", 1, "", 0),
        (9, "γάρ", 6, "", 1, "", 0), (10, ".", 4, "", 1, "", 0),
        (11, "Et", 1, "2", 2, "0", 0), (12, "δείδιμεν", 6, "", 2, "", 0), (13, "·", 4, "", 2, "", 0),
        (14, "ἐν", 6, "", 2, "", 0), (15, "δοιῇ", 6, "", 2, "", 0), (16, ";", 4, "", 2, "", 0),
        (17, "dixit", 1, "0", 2, "1", 0), (18, ".", 4, "", 2, "", 0),
        (19, "Scribit", 1, "2", 3, "0", 0), (20, "‘", 4, "", 3, "", 0), (21, "σύν", 6, "", 3, "", 0),
        (22, "τε", 6, "", 3, "", 0), (23, "δύ", 6, "", 3, "", 0), (24, "'", 4, "", 3, "", 0),
        (25, "ἐρχομένω", 6, "", 3, "", 0), (26, "’", 4, "", 3, "", 0), (27, "et", 1, "0", 3, "1", 0),
        (28, "ἡ", 6, "", 3, "", 0), (29, "ᾱ", 6, "", 3, "", 0), (30, "mihi", 1, "0", 3, "2", 0),
        (31, ".", 4, "", 3, "", 0)]


def test_none_of_latin_s_rules_applies_in_another_language(graeca):
    assert _tokens(graeca.output_dir)[32:] == [
        (32, "Liber", 1, "2", 4, "0", 0), (33, "2", 6, "", 4, "", 0), (34, "ys", 6, "", 5, "", 0),
        (35, "'", 4, "", 5, "", 0), (36, "s", 6, "", 5, "", 0), (37, "chon", 6, "", 5, "", 0),
        (38, "ych-ibarcu", 6, "", 5, "", 0), (39, "ualónuth", 6, "", 5, "", 0), (40, "'", 4, "", 5, "", 0),
        (41, "æt", 6, "", 5, "", 0), (42, "", 6, "", 5, "", 0), (43, "Dixit", 1, "2", 5, "0", 0),
        (44, "ys", 6, "", 5, "", 0), (45, "chon", 6, "", 5, "", 0), (46, ".", 4, "", 5, "", 0)]


def test_each_code_switch_and_each_division_in_another_language_has_one_lang_row(graeca):
    assert pd.read_csv(graeca.output_dir / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["LANG", 0, 1, 2, "grc"], ["LANG", 1, 4, 5, "grc"], ["LANG", 2, 8, 10, "grc"], ["LANG", 3, 12, 16, "grc"],
        ["LANG", 4, 20, 26, "grc"], ["LANG", 5, 28, 29, "grc"], ["GAP", 0, 42, 42, "lost"],
        ["LANG", 6, 34, 42, "xpu-Latn"], ["LANG", 7, 44, 45, "xpu-Latn"]]


def test_another_language_is_kept_away_from_morpheus_and_from_the_macronizer(graeca):
    assert graeca.requests_to_morpheus == [["liber", "Liber", "ille", "Ille", "ait", "Ait", "et", "Et", "dixit",
                                            "Dixit", "scribit", "Scribit", "mihi", "Mihi"]]
    assert graeca.texts_asked_of_the_macronizer == ["Liber\nIlle ait : Et dixit .\nScribit et mihi .\nLiber 2\n\n\n"
                                                    "Dixit ."]


def test_a_sign_in_a_code_switch_keeps_its_printed_text_for_its_macronization_and_a_token_of_type_6_gets_none(graeca):
    assert _rows(graeca.output_dir / "unambiguous_macronizations.csv") == [
        ("'", "'"), (".", "."), (":", ":"), (";", ";"), ("·", "·"), ("‘", "‘"), ("’", "’")]
    assert [idx for idx, _, _ in _rows(graeca.output_dir / "work_macronizations.csv", "workId")] == [
        0, 3, 6, 11, 17, 19, 27, 30, 32, 43]


def test_a_work_with_code_switches_passes_validation(graeca):
    process_work.validate_csv_files(_GRAECA, graeca.output_dir, _GRAECA_WORK)


def test_validation_refuses_two_lang_rows_that_overlap(graeca):
    supplementary_path = graeca.output_dir / "work_content_supplementary.csv"
    supplementary = pd.read_csv(supplementary_path)
    supplementary.loc[supplementary["cnt"].eq(6) & supplementary["typ"].eq("LANG"), "fromIndex"] = 29
    supplementary.to_csv(supplementary_path, index=False)

    with pytest.raises(ValueError, match="^" + re.escape(
            "Validation errors found:\n"
            "    The LANG row over idx 29 to 42 overlaps one before it.") + "$"):
        process_work.validate_csv_files(_GRAECA, graeca.output_dir, _GRAECA_WORK)


_BETA_CODE = _GRAECA.replace(
    '<p>Scribit <q rend="single" xml:lang="grc">σύν τε δύ’ ἐρχομένω</q>',
    '<p>Scribit <foreign xml:lang="grc">e)gw\\ d\' e)sko/phs\' a)\\n</foreign>, et '
    '<foreign xml:lang="grc">sa/rkes<add>e)k</add> <foreign xml:lang="grc">th=s</foreign></foreign> '
    '<q xml:lang="grc">*)/olumpon</q>')


def test_the_producer_and_its_checks_convert_greek_in_beta_code_to_greek_script(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_BETA_CODE, tmp_path, _GRAECA_WORK)
    supplementary = pd.read_csv(tmp_path / "work_content_supplementary.csv").drop(columns="workId").values.tolist()

    assert [token[:3] for token in _tokens(tmp_path)[19:37]] == [
        (19, "Scribit", 1), (20, "ἐγὼ", 6), (21, "δ", 6), (22, "'", 4), (23, "ἐσκόπησ", 6), (24, "'", 4), (25, "ἂν", 6),
        (26, ",", 4), (27, "et", 1), (28, "σάρκεσἐκ", 6), (29, "τῆς", 6), (30, "“", 4), (31, "Ὄλυμπον", 6),
        (32, "”", 4), (33, "et", 1), (34, "ἡ", 6), (35, "ᾱ", 6), (36, "mihi", 1)]
    assert [row for row in supplementary if row[2] in range(19, 37)] == [
        ["EDIT", 0, 28, 28, "addition"], ["LANG", 4, 20, 25, "grc"], ["LANG", 5, 28, 29, "grc"],
        ["LANG", 6, 30, 32, "grc"], ["LANG", 7, 34, 35, "grc"]]
    process_work.validate_csv_files(_BETA_CODE, tmp_path, _GRAECA_WORK)


_STANZAS = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Stanzae</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">
    <lg xml:lang="latpunic"><l n="1">ys chon</l><lg><l n="2">ych ibarcu</l></lg></lg>
    <l n="3">Dixit.</l>
  </div></div></body></text>
</TEI>"""


def test_a_line_group_inside_a_line_group_in_punic_is_in_punic_too(monkeypatch, tmp_path):
    work = _CARMEN_WORK._replace(cited_division_subtypes=('book',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_STANZAS, tmp_path, work)

    assert [token[:3] for token in _tokens(tmp_path)] == [
        (0, "ys", 6), (1, "chon", 6), (2, "ych", 6), (3, "ibarcu", 6), (4, "Dixit", 1), (5, ".", 4)]
    assert pd.read_csv(tmp_path / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["LANG", 0, 0, 3, "xpu-Latn"]]


# A lost passage before a Greek word with the elision sign, which Latin's pattern would cut in two
_LACUNA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Lacuna</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">
    <div type="textpart" subtype="chapter" n="1">
      <p>Ait <gap reason="lost"/> <foreign xml:lang="grc">παρ᾽ ἡμῖν</foreign> dixit.</p>
    </div>
  </div></div></body></text>
</TEI>"""


def test_a_block_s_name_splits_each_run_after_a_lost_passage_by_the_pattern_of_its_language(monkeypatch, tmp_path):
    work = _CARMEN_WORK._replace(cited_division_subtypes=('book', 'chapter'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_LACUNA, tmp_path, work)

    process_work.validate_csv_files(_LACUNA, tmp_path, work)


_PARADOXA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Paradoxa</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="2">
    <head rend="align(center)">Paradoxon secundum</head> <head type="subhead" xml:lang="grc" rend="align(indent)">ὅτι
      <q>αὐτάρκης</q> ἡ ἀρετὴ</head> <head type="subhead" rend="align(indent)"> <del>In quo virtus sit.</del> </head>
    <div type="textpart" subtype="section" n="16"><p>nec vero ego Regulum aerumnosum putavi;</p></div>
  </div></div></body></text>
</TEI>"""


def test_a_greek_heading_in_a_row_is_part_of_its_division_s_title_under_its_lang_row(monkeypatch, tmp_path):
    work = _CARMEN_WORK._replace(cited_division_subtypes=('book', 'section'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_PARADOXA, tmp_path, work)

    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv")
    assert list(zip(subdivisions["typ"], subdivisions["name"], subdivisions["fromIndex"], subdivisions["toIndex"]))[
           :2] == [("BOOK", "Paradoxon secundum ὅτι “αὐτάρκης” ἡ ἀρετὴ In quo virtus sit.", 0, 19),
                   ("TITL", "Paradoxon secundum ὅτι “αὐτάρκης” ἡ ἀρετὴ In quo virtus sit.", 0, 12)]
    assert pd.read_csv(tmp_path / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["EDIT", 0, 8, 12, "deletion"], ["LANG", 0, 2, 7, "grc"]]
    process_work.validate_csv_files(_PARADOXA, tmp_path, work)


_COMMENTARIUS = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Commentarius</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">
    <head>Liber</head>
    <div type="textpart" subtype="chapter" n="1">
      <div type="textpart" subtype="section" n="1"><p>Levis, <add>et</add> iace<add>re</add> est.</p></div>
      <div type="textpart" subtype="section" n="2"><p><add>Et</add> iam <gap reason="lost"/> est.</p></div>
    </div>
  </div></div></body></text>
</TEI>"""
_COMMENTARIUS_WORK = _CARMEN_WORK._replace(cited_division_subtypes=('book', 'chapter', 'section'))


def _subdivision_rows(output_dir):
    """Returns each subdivision as (typ, cnt, the type of its parent, fromIndex, toIndex, editionLabel)"""
    subdivisions = pd.read_csv(output_dir / "work_content_subdivisions.csv", dtype={"editionLabel": str})
    types_by_node = dict(zip(subdivisions["node"], subdivisions["typ"]))
    return [(typ, cnt, types_by_node.get(parent), from_index, to_index, None if pd.isna(label) else label)
            for typ, cnt, parent, from_index, to_index, label in zip(
                subdivisions["typ"], subdivisions["cnt"], subdivisions["parent"], subdivisions["fromIndex"],
                subdivisions["toIndex"], subdivisions["editionLabel"])]


def _references(output_dir):
    contents = pd.read_csv(output_dir / "work_contents.csv", dtype={"word": str, "sourceReference": str},
                           keep_default_na=False)
    return list(zip(contents["word"], contents["sourceReference"]))


def test_books_of_chapters_of_sections_of_paragraphs_with_additions_and_lost_passages_pass_validation(monkeypatch,
                                                                                                       tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_COMMENTARIUS, tmp_path, _COMMENTARIUS_WORK)
    process_work.validate_csv_files(_COMMENTARIUS, tmp_path, _COMMENTARIUS_WORK)

    assert _subdivision_rows(tmp_path) == [
        ("BOOK", 0, None, 0, 11, "1"), ("TITL", 0, "BOOK", 0, 0, None), ("CHAP", 0, "BOOK", 1, 11, "1"),
        ("SECT", 0, "CHAP", 1, 6, "1"), ("PARA", 0, "SECT", 1, 6, None), ("SECT", 1, "CHAP", 7, 11, "2"),
        ("PARA", 0, "SECT", 7, 11, None)]
    assert _references(tmp_path) == [
        ("Liber", "1"), ("Levis", "1.1.1"), (",", "1.1.1"), ("et", "1.1.1"), ("jacere", "1.1.1"), ("est", "1.1.1"),
        (".", "1.1.1"), ("Et", "1.1.2"), ("jam", "1.1.2"), ("", "1.1.2"), ("est", "1.1.2"), (".", "1.1.2")]


def test_an_addition_gets_an_edit_row_over_the_tokens_that_it_is_part_of(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_COMMENTARIUS, tmp_path, _COMMENTARIUS_WORK)

    assert pd.read_csv(tmp_path / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["EDIT", 0, 3, 3, "addition"], ["EDIT", 1, 4, 4, "addition"], ["GAP", 0, 9, 9, "lost"],
        ["EDIT", 2, 7, 7, "addition"]]


_NUMERI = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Numeri</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1"><head>Liber</head>
    <div type="textpart" subtype="chapter" n="1">
      <div type="textpart" subtype="section" n="1">
        <p>Est <gap reason="lost"/> <num>vi</num> et vi, <num>vi</num>.</p>
      </div>
    </div>
  </div></div></body></text>
</TEI>"""


def _words_types_states_and_expansions(output_dir) -> list:
    contents = pd.read_csv(output_dir / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    return list(zip(contents["word"], contents["tokenType"], contents["properNounState"], contents["expansion"]))


def test_a_numeral_by_its_spelling_or_by_the_edition_s_tag_is_one_wherever_its_block_is_whatever_morpheus_answers(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {**_CARMEN_ANALYSES, "vi": _entry("vis", "vi"), "xii": _entry("duodecim", "xii")})
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Est <gap reason="lost"/> <num>vi</num> et xii, IIX.</p>', _NUMERI)

    process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={7: True},
        expansions={3: 'sex', 5: 'duodecim', 7: 'octo'}))

    assert _words_types_states_and_expansions(tmp_path) == [
        ("Liber", 1, "2", ""), ("Est", 1, "0", ""), ("", 6, "", ""), ("vi", 3, "0", "sex"), ("et", 1, "0", ""),
        ("xii", 3, "0", "duodecim"), (",", 4, "", ""), ("IIX", 3, "0", "octo"), (".", 4, "", "")]


_NUMERI_AUT_VERBA = re.sub(r'<p>.*</p>', '<p>Milia vi et vi, C quoque et III S, dedit.</p>', _NUMERI)
_NUMERI_AUT_VERBA_WORK = _COMMENTARIUS_WORK._replace(
    is_a_numeral_by_idx_of_the_token_that_could_be_a_word={2: True, 4: False, 6: False, 10: False},
    expansions={2: 'sex', 9: 'tria'})


def test_a_token_that_could_be_a_numeral_or_a_word_takes_its_class_from_the_configuration(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {**_CARMEN_ANALYSES, "vi": _entry("vis", "vi")})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_NUMERI_AUT_VERBA, tmp_path, _NUMERI_AUT_VERBA_WORK)
    process_work.validate_csv_files(_NUMERI_AUT_VERBA, tmp_path, _NUMERI_AUT_VERBA_WORK)

    assert _words_types_states_and_expansions(tmp_path)[1:] == [
        ("Milia", 1, "2", ""), ("vi", 3, "0", "sex"), ("et", 1, "0", ""), ("vi", 1, "0", ""), (",", 4, "", ""),
        ("C", 1, "1", ""), ("quoque", 1, "0", ""), ("et", 1, "0", ""), ("III", 3, "0", "tria"),
        ("S", 1, "2", ""), (",", 4, "", ""), ("dedit", 1, "0", ""), (".", 4, "", "")]


@pytest.mark.parametrize("classes, problems", [
    ({4: False},
     [" 1.1.1: 'vi' (idx 2) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word",
      " 1.1.1: 'C' (idx 6) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word",
      " 1.1.1: 'S' (idx 10) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word"]),
    ({1: False, 2: True, 4: False, 6: False, 9: True, 10: False},
     [": the configuration's is_a_numeral_by_idx_of_the_token_that_could_be_a_word has idx 1, which isn't a token "
      "that could be a numeral or a word",
      ": the configuration's is_a_numeral_by_idx_of_the_token_that_could_be_a_word has idx 9, which isn't a token "
      "that could be a numeral or a word"]),
    ({1: True, 2: True, 4: False, 6: False, 10: False},
     [": the configuration's is_a_numeral_by_idx_of_the_token_that_could_be_a_word has idx 1, which isn't a token "
      "that could be a numeral or a word"]),
    ({2: True, 4: None, 6: False, 10: False},
     [" 1.1.1: 'vi' (idx 4) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word, not None"]),
    ({2: True, 4: "False", 6: False, 10: False},
     [" 1.1.1: 'vi' (idx 4) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word, not 'False'"]),
    ({2: True, 4: 0, 6: False, 10: False},
     [" 1.1.1: 'vi' (idx 4) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word, not 0"]),
    ({2: 1, 4: False, 6: False},
     [" 1.1.1: 'vi' (idx 2) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word, not 1",
      " 1.1.1: 'S' (idx 10) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word"]),
], ids=["without the class of each token that could be either", "with a class for a word and one for a numeral",
        "with True for a definite word", "with None for a class", "with a string for a class",
        "with 0 for a class", "with 1 for a class and without another class"])
def test_the_configuration_needs_true_or_false_for_each_token_that_could_be_a_numeral_or_a_word_and_for_no_other(
        monkeypatch, tmp_path, classes, problems):
    _morpheus(monkeypatch, {**_CARMEN_ANALYSES, "vi": _entry("vis", "vi")})
    asked = _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(_NUMERI_AUT_VERBA, tmp_path, _COMMENTARIUS_WORK._replace(
            is_a_numeral_by_idx_of_the_token_that_could_be_a_word=classes))

    assert str(raised.value).splitlines()[1:] == [
        f"    urn:cts:latinLit:fict001.fict001.fict-lat1{problem}" for problem in problems]
    assert asked == []
    assert list(tmp_path.iterdir()) == []


_NUMERI_ANTE_PUNCTA = re.sub(
    r'<p>.*</p>', '<p>Legio xii. Pisoni et XII. Pisoni dat XIII legiones et XIV. Pisoni abit.</p>', _NUMERI)
_NUMERI_ANTE_PUNCTA_CLASSES = {2: False, 6: False, 13: True}
_NUMERI_ANTE_PUNCTA_WORK = _COMMENTARIUS_WORK._replace(
    period_ends_the_sentence_by_idx_of_the_numeral_before_it=_NUMERI_ANTE_PUNCTA_CLASSES,
    expansions={2: 'duodecima', 6: 'duodecim', 10: 'tredecim', 13: 'quattuordecim'})


def test_a_numeral_s_period_that_the_configuration_keeps_inside_its_sentence_leaves_the_context_of_the_numeral(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_NUMERI_ANTE_PUNCTA, tmp_path, _NUMERI_ANTE_PUNCTA_WORK)
    process_work.validate_csv_files(_NUMERI_ANTE_PUNCTA, tmp_path, _NUMERI_ANTE_PUNCTA_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["idx", "word", "tokenType", "properNounState", "sentenceIdx"]].values.tolist()[1:] == [
        [1, "Legio", 1, "2", 1], [2, "xii", 3, "0", 1], [3, ".", 4, "", 1], [4, "Pisoni", 1, "1", 1],
        [5, "et", 1, "0", 1], [6, "XII", 3, "0", 1], [7, ".", 4, "", 1], [8, "Pisoni", 1, "2", 1],
        [9, "dat", 1, "0", 1], [10, "XIII", 3, "0", 1], [11, "legiones", 1, "0", 1], [12, "et", 1, "0", 1],
        [13, "XIV", 3, "0", 1], [14, ".", 4, "", 1], [15, "Pisoni", 1, "2", 2], [16, "abit", 1, "0", 2],
        [17, ".", 4, "", 2]]


def _a_numeral_before_a_period(spelling: str, idx: int, not_a_class: str = "") -> str:
    return (f" 1.1.1: '{spelling}' (idx {idx}) is a numeral before a period, so "
            f"period_ends_the_sentence_by_idx_of_the_numeral_before_it needs True for a period at the sentence's end "
            f"or False for one inside the sentence{not_a_class}")


def _not_a_numeral_before_a_period(idx: int) -> str:
    return (f": the configuration's period_ends_the_sentence_by_idx_of_the_numeral_before_it has idx {idx}, which "
            f"isn't a numeral before a period")


@pytest.mark.parametrize("classes, problems", [
    ({},
     [_a_numeral_before_a_period("xii", 2), _a_numeral_before_a_period("XII", 6),
      _a_numeral_before_a_period("XIV", 13)]),
    ({**_NUMERI_ANTE_PUNCTA_CLASSES, 1: False, 10: True, 14: True},
     [_not_a_numeral_before_a_period(1), _not_a_numeral_before_a_period(10), _not_a_numeral_before_a_period(14)]),
    ({**_NUMERI_ANTE_PUNCTA_CLASSES, 6: None}, [_a_numeral_before_a_period("XII", 6, ", not None")]),
    ({**_NUMERI_ANTE_PUNCTA_CLASSES, 6: "False"}, [_a_numeral_before_a_period("XII", 6, ", not 'False'")]),
    ({**_NUMERI_ANTE_PUNCTA_CLASSES, 6: 0}, [_a_numeral_before_a_period("XII", 6, ", not 0")]),
    ({**_NUMERI_ANTE_PUNCTA_CLASSES, 6: 1}, [_a_numeral_before_a_period("XII", 6, ", not 1")]),
], ids=["without the class of each numeral before a period",
        "with a class for a word, a numeral before a word and a period", "with None for a class",
        "with a string for a class", "with 0 for a class", "with 1 for a class"])
def test_the_configuration_needs_true_or_false_for_each_numeral_before_a_period_and_for_no_other_token(
        monkeypatch, tmp_path, classes, problems):
    _morpheus(monkeypatch, {})
    asked = _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(_NUMERI_ANTE_PUNCTA, tmp_path, _NUMERI_ANTE_PUNCTA_WORK._replace(
            period_ends_the_sentence_by_idx_of_the_numeral_before_it=classes))

    assert str(raised.value).splitlines()[1:] == [
        f"    urn:cts:latinLit:fict001.fict001.fict-lat1{problem}" for problem in problems]
    assert asked == []
    assert list(tmp_path.iterdir()) == []


_NUMERI_ET_VERBA_EORUM = re.sub(
    r'<p>.*</p>', '<p>Milia vi et xii. XIII legio, de HS <num rend="overline">xx</num> et <num>x  v</num>.</p>',
    _NUMERI)
_NUMERI_ET_VERBA_EORUM_WORK = _COMMENTARIUS_WORK._replace(
    is_a_numeral_by_idx_of_the_token_that_could_be_a_word={2: True},
    period_ends_the_sentence_by_idx_of_the_numeral_before_it={4: True, 13: True},
    expansions={2: 'sex', 4: 'duodecim', 6: 'Tertia decima', 11: 'vīgintī mīlibus', 13: 'quīndecim'})


def test_a_numeral_takes_any_form_of_the_words_of_its_value_with_its_marks_for_an_expansion_capital_aside(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_NUMERI_ET_VERBA_EORUM, tmp_path, _NUMERI_ET_VERBA_EORUM_WORK)
    process_work.validate_csv_files(_NUMERI_ET_VERBA_EORUM, tmp_path, _NUMERI_ET_VERBA_EORUM_WORK)

    assert [(word, expansion) for word, token_type, _, expansion in _words_types_states_and_expansions(tmp_path)
            if token_type == 3] == [("vi", "sex"), ("xii", "duodecim"), ("XIII", "Tertia decima"),
                                    ("xx", "vīgintī mīlibus"), ("x v", "quīndecim")]


@pytest.mark.parametrize("expansions, problems", [
    ({2: 'septem', 4: 'ūndecim', 6: 'Tertia decuma', 11: 'vīgintī', 13: 'sēdecim'},
     [" 1.1.1: 'vi' (idx 2) has the expansion 'septem', which is no form of the words of 6, its value, by the rules "
      "of latin-numerals",
      " 1.1.1: 'xii' (idx 4) has the expansion 'ūndecim', which is no form of the words of 12, its value, by the "
      "rules of latin-numerals",
      " 1.1.1: 'XIII' (idx 6) has the expansion 'Tertia decuma', which is no form of the words of 13, its value, by "
      "the rules of latin-numerals",
      " 1.1.1: 'xx' (idx 11) has the expansion 'vīgintī', which is no form of the words of 20,000, its value, by the "
      "rules of latin-numerals",
      " 1.1.1: 'x v' (idx 13) has the expansion 'sēdecim', which is no form of the words of 15, its value, by the "
      "rules of latin-numerals"]),
    ({2: 'sex', 4: 'duodecim', 6: 'tertia decima', 11: 'viginti milibus', 13: 'quīndecim'},
     [" 1.1.1: 'xx' (idx 11) has the expansion 'viginti milibus', which is no form of the words of 20,000, its "
      "value, by the rules of latin-numerals"]),
    ({2: 'sex', 4: 'duodecim', 6: 'tertia decima', 11: 'vīgintī  mīlibus', 13: 'quīndecim'},
     [" 1.1.1: 'xx' (idx 11) has the expansion 'vīgintī  mīlibus', which is no form of the words of 20,000, its "
      "value, by the rules of latin-numerals"]),
], ids=["the words of another number", "words without their macrons", "two spaces between two words"])
def test_the_configuration_needs_a_form_of_the_words_of_its_value_for_the_expansion_of_each_numeral(
        monkeypatch, tmp_path, expansions, problems):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(_NUMERI_ET_VERBA_EORUM, tmp_path,
                                   _NUMERI_ET_VERBA_EORUM_WORK._replace(expansions=expansions))

    assert str(raised.value).splitlines()[1:] == [
        f"    urn:cts:latinLit:fict001.fict001.fict-lat1{problem}" for problem in problems]
    assert asked == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("paragraph, classes, numeral", [
    ("Dat III S, dedit.", {3: True}, "'S' (idx 3)"),
    ("Dat IIS, dedit.", {2: True}, "'IIS' (idx 2)"),
], ids=["an S after its numeral", "an S in its numeral's token"])
def test_a_numeral_with_a_semis_raises_with_an_expansion_or_without_one(monkeypatch, tmp_path, paragraph, classes,
                                                                        numeral):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', f'<p>{paragraph}</p>', _NUMERI)
    error = "^" + re.escape(
        f"{_COMMENTARIUS_WORK.edition_urn}: {numeral} at 1.1.1 is a numeral with the S of a semis, a half, which "
        f"latin-numerals gives no value, and the producer has no check of a semis's expansion yet.") + "$"

    for expansions in ({}, {idx: 'sēmis' for idx in classes}):
        with pytest.raises(ValueError, match=error):
            process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
                is_a_numeral_by_idx_of_the_token_that_could_be_a_word=classes, expansions=expansions))

    assert asked == []
    assert list(tmp_path.iterdir()) == []


def test_a_numeral_with_an_expansion_and_a_value_without_words_in_latin_numerals_raises(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Dat HS <num rend="overline">mccxxxiv</num>.</p>', _NUMERI)

    with pytest.raises(ValueError, match="^" + re.escape(
            f"{_COMMENTARIUS_WORK.edition_urn}: 'mccxxxiv' (idx 3) at 1.1.1 is 1,234,000, a number without words in "
            f"the rules of latin-numerals, so nothing checks its expansion 'deciēs centēna mīlia'.") + "$"):
        process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
            expansions={3: 'deciēs centēna mīlia'}))

    assert asked == []
    assert list(tmp_path.iterdir()) == []


def test_a_tagged_numeral_with_the_value_of_its_letters_stated_with_commas_or_a_first_zero_is_a_numeral(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>anno <num value="0120">CXX</num>, HS <num n="16,000">x̅v̅i̅</num> et '
                                  '<num n="206000" rend="overline">ccvi</num>.</p>', _NUMERI)

    process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={7: True}))

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"]))[1:] == [
        ("anno", 1), ("CXX", 3), (",", 4), ("HS", 1), ("xvi", 3), ("et", 1), ("ccvi", 3), (".", 4)]


@pytest.mark.parametrize("paragraph, stated, numeral, value", [
    ('HS <num n="260,000" rend="overline">ccvi</num> dedit.', "260,000", "'ccvi' (idx 2) at 1.1.1", "206,000"),
    ('HS <num n="unclear">ccc</num> dedit.', "unclear", "'ccc' (idx 2) at 1.1.1", "300"),
    ('anno <num value="121">CXX</num>.', "121", "'CXX' (idx 2) at 1.1.1", "120"),
    ('anno <num n="120" value="12">CXX</num>.', "12", "'CXX' (idx 2) at 1.1.1", "120"),
    ('Tum <num n="12">x</num>viri veniunt.', "12", "'x', the start of 'xviri' at 1.1.1", "10"),
], ids=["another value in its n", "a word in its n", "another value in its value",
        "its letters' value in its n and another in its value", "another value on the start of a word"])
def test_a_tagged_numeral_whose_edition_states_another_value_than_its_letters_with_their_marks_raises(
        monkeypatch, tmp_path, paragraph, stated, numeral, value):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError, match="^" + re.escape(
            f"{_COMMENTARIUS_WORK.edition_urn}: the edition states the value '{stated}' for the <num> {numeral}, "
            f"whose letters are worth {value} by the conventions of latin-numerals.") + "$"):
        process_work.process_verse(re.sub(r'<p>.*</p>', f'<p>{paragraph}</p>', _NUMERI), tmp_path, _COMMENTARIUS_WORK)

    assert asked == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("paragraph, error", [
    ("Verres vll medimna dedit.",
     ": 'vll' (idx 2) at 1.1.1 has a numeral's characters, but it spells neither a numeral nor a Latin word by the "
     "conventions and the word list of latin-numerals."),
    ("somnum <num>vix</num> tenebamus.",
     ": the edition marks 'vix' (idx 2) at 1.1.1 as a numeral, with a <num>, an overline or a box, but it spells none "
     "by the conventions of latin-numerals."),
    ('longam CC<hi rend="overline">XLVIII</hi> passuum.',
     ": the edition marks 'CCXLVIII' (idx 2) at 1.1.1 as a numeral, with a <num>, an overline or a box, but it spells "
     "none by the conventions of latin-numerals."),
    ('per <emph rend="box">IIII</emph>stadium.',
     ": the edition marks 'IIIIstadium' (idx 2) at 1.1.1 as a numeral, with a <num>, an overline or a box, but it "
     "spells none by the conventions of latin-numerals."),
], ids=["a numeral's letters that spell no numeral and no word", "a word that the edition tags as a numeral",
        "an overline on the last letters of plain hundreds", "a box on part of a word"])
def test_an_unrecognized_numeral_raises(monkeypatch, tmp_path, paragraph, error):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError, match="^" + re.escape(f"{_COMMENTARIUS_WORK.edition_urn}{error}") + "$"):
        process_work.process_verse(re.sub(r'<p>.*</p>', f'<p>{paragraph}</p>', _NUMERI), tmp_path, _COMMENTARIUS_WORK)


def test_a_numeral_keeps_its_printed_letters_whatever_macrons_the_macronizer_gives_them(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_answers(monkeypatch, [("Liber", "Liber", 0), ("Est", "Est", 0), ("III", "IĪĪ", 0b110), ("et", "et", 0),
                                      ("vii", "vīī", 0), (".", ".", 0)])
    numeri = re.sub(r'<p>.*</p>', '<p>Est <num>III</num> et <num>vii</num>.</p>', _NUMERI)

    process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={4: True}, expansions={2: 'trēs', 4: 'septem'}))

    assert _rows(tmp_path / "unambiguous_macronizations.csv") == [
        (".", "."), ("III", "III"), ("est", "est"), ("et", "et"), ("vii", "vii")]
    assert _rows(tmp_path / "work_macronizations.csv", "workId") == [(0, "Liber", 0)]


def test_an_abbreviation_keeps_its_printed_letters_whatever_macrons_the_macronizer_gives_them(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_answers(monkeypatch, [("Liber", "Liber", 0), ("Est", "Est", 0), ("A", "Ā", 0), (".", ".", 0),
                                      ("et", "et", 0), ("M", "M", 0), (".", ".", 0), ("est", "est", 0), (".", ".", 0)])
    nomina = re.sub(r'<p>.*</p>', '<p>Est A. et M. est.</p>', _NUMERI)

    process_work.process_verse(nomina, tmp_path, _COMMENTARIUS_WORK._replace(expansions={2: 'Aulus', 5: 'Mārcus'}))

    assert _rows(tmp_path / "unambiguous_macronizations.csv") == [
        (".", "."), ("A", "A"), ("M", "M"), ("est", "est"), ("et", "et")]
    assert _rows(tmp_path / "work_macronizations.csv", "workId") == [(0, "Liber", 0)]


@pytest.mark.parametrize("paragraph, token", [
    ("Dat HS<num>x</num> servo.", "HSx"),
    ("Tum de<num>c</num>viri veniunt.", "decviri"),
], ids=["the end of a word", "the middle of a word"])
def test_a_numeral_tag_that_holds_only_part_of_a_token_and_not_the_start_of_a_word_raises(
        monkeypatch, tmp_path, paragraph, token):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', f'<p>{paragraph}</p>', _NUMERI)

    with pytest.raises(ValueError, match=re.escape(
            f"{_COMMENTARIUS_WORK.edition_urn}: a <num> at 1.1.1 holds only part of '{token}', which isn't read "
            f"yet.")):
        process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK)


@pytest.mark.parametrize("c, token_type, period_classes, sentence_after_the_period", [
    ('C', TokenType.ABBREVIATION, {}, 1),
    ('<num>C</num>', TokenType.NUMERAL, {2: True}, 2),
    ('<hi rend="overline">C</hi>', TokenType.NUMERAL, {2: True}, 2),
    ('<emph rend="box">C</emph>', TokenType.NUMERAL, {2: True}, 2),
], ids=["no mark of a numeral", "a <num>", "an overline", "a box"])
def test_a_known_abbreviation_before_a_period_is_a_numeral_where_the_edition_marks_one_with_the_same_tokens(
        monkeypatch, tmp_path, c, token_type, period_classes, sentence_after_the_period):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', f'<p>Milia {c}. Deinde abit.</p>', _NUMERI)

    process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it=period_classes))

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str})
    assert contents[["idx", "word", "tokenType", "sentenceIdx"]].values.tolist()[1:5] == [
        [1, "Milia", 1, 1], [2, "C", token_type, 1], [3, ".", 4, 1], [4, "Deinde", 1, sentence_after_the_period]]


@pytest.mark.parametrize("spelling, expansion, token_type, period_classes, sentence_after_the_period", [
    ("C", "centum", TokenType.NUMERAL, {2: True}, 2), ("C", "Gāium", TokenType.ABBREVIATION, {}, 1),
    ("D", "quīngentōs", TokenType.NUMERAL, {2: True}, 2), ("D", "Decimum", TokenType.ABBREVIATION, {}, 1),
    ("L", "quīnquāgintā", TokenType.NUMERAL, {2: True}, 2), ("L", "Lūcium", TokenType.ABBREVIATION, {}, 1),
    ("M", "mīlle", TokenType.NUMERAL, {2: True}, 2), ("M", "Mārcum", TokenType.ABBREVIATION, {}, 1),
    ("V", "quīntum", TokenType.NUMERAL, {2: True}, 2), ("V", "Vībium", TokenType.ABBREVIATION, {}, 1),
    ("d", "quīngentōs", TokenType.NUMERAL, {2: True}, 2), ("d", "diem", TokenType.ABBREVIATION, {}, 1),
])
def test_a_known_abbreviation_that_spells_a_numeral_is_a_numeral_where_its_expansion_is_a_word_of_its_value(
        monkeypatch, tmp_path, spelling, expansion, token_type, period_classes, sentence_after_the_period):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', f'<p>Dat {spelling}. Deinde abit.</p>', _NUMERI)

    process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it=period_classes, expansions={2: expansion}))

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["idx", "word", "tokenType", "sentenceIdx", "expansion"]].values.tolist()[1:5] == [
        [1, "Dat", 1, 1, ""], [2, spelling, token_type, 1, expansion], [3, ".", 4, 1, ""],
        [4, "Deinde", 1, sentence_after_the_period, ""]]


def test_a_known_abbreviation_that_spells_a_numeral_stops_its_work_at_an_expansion_of_neither_kind(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Dat V. Deinde abit.</p>', _NUMERI)

    with pytest.raises(ValueError, match=re.escape(
            "1.1.1: 'V' (idx 2) has the expansion 'sextum', which starts with none of the stems of its words: "
            "Vipi, Vībi")):
        process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(expansions={2: 'sextum'}))


@pytest.mark.parametrize("spelling", sorted(process_work._KNOWN_ABBREVIATIONS_THAT_SPELL_A_NUMERAL))
def test_no_stem_of_a_known_abbreviation_that_spells_a_numeral_starts_a_word_of_its_value(spelling):
    value = value_of(Token(spelling))
    words_of_the_value = {word for kind in Kind for word in forms_of(value, kind)}

    assert sorted(word for word in words_of_the_value if starts_with_a_stem_of(spelling, word)) == []


def test_the_words_of_a_date_are_abbreviations_whose_periods_end_no_sentence(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Venit a. d. xii Kal. Apr. et ad Id. April. abit.</p>', _NUMERI)
    work = _COMMENTARIUS_WORK._replace(
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={13: True},
        expansions={2: 'ante', 4: 'diem', 6: 'duodecimum', 7: 'Kalendās', 9: 'Aprīlēs', 13: 'Īdūs',
                    15: 'Aprīlēs'})

    process_work.process_verse(numeri, tmp_path, work)
    process_work.validate_csv_files(numeri, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str})
    assert contents[["word", "tokenType", "sentenceIdx"]].values.tolist()[1:] == [
        ["Venit", 1, 1], ["a", 2, 1], [".", 4, 1], ["d", 2, 1], [".", 4, 1], ["xii", 3, 1], ["Kal", 2, 1],
        [".", 4, 1], ["Apr", 2, 1], [".", 4, 1], ["et", 1, 1], ["ad", 1, 1], ["Id", 2, 1], [".", 4, 1],
        ["April", 2, 1], [".", 4, 1], ["abit", 1, 1], [".", 4, 1]]


def test_the_period_after_v_for_quintum_keeps_the_date_in_one_sentence(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>is dies erat a. d. V. Kal. Apr. L. Pisone, A. Gabinio consulibus.</p>', _NUMERI)
    work = _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={8: False},
        expansions={4: 'ante', 6: 'diem', 8: 'quīntum', 10: 'Kalendās', 12: 'Aprīlēs', 14: 'Lūciō', 18: 'Aulō'})

    process_work.process_verse(numeri, tmp_path, work)
    process_work.validate_csv_files(numeri, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "tokenType", "sentenceIdx", "wordIdx"]].values.tolist()[4:15] == [
        ["a", 2, 1, "3"], [".", 4, 1, ""], ["d", 2, 1, "4"], [".", 4, 1, ""], ["V", 3, 1, "5"],
        [".", 4, 1, ""], ["Kal", 2, 1, "6"], [".", 4, 1, ""], ["Apr", 2, 1, "7"], [".", 4, 1, ""],
        ["L", 2, 1, "8"]]


def test_the_period_after_the_whole_word_mais_ends_the_sentence(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Venit K. Mais.</p><p>agnos adducit.</p>', _NUMERI)
    work = _COMMENTARIUS_WORK._replace(expansions={2: 'Kalendīs'})

    process_work.process_verse(numeri, tmp_path, work)
    process_work.validate_csv_files(numeri, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str})
    assert contents[["word", "tokenType", "sentenceIdx"]].values.tolist()[1:] == [
        ["Venit", 1, 1], ["K", 2, 1], [".", 4, 1], ["Mais", 1, 1], [".", 4, 1],
        ["agnos", 1, 2], ["adducit", 1, 2], [".", 4, 2]]


_IDUS_AUT_VERBA = re.sub(
    r'<p>.*</p>', '<p>Abit ad Id. Venitne? Non. Id. Rogat an non. Redit ad id.</p>', _NUMERI)
_IDUS_AUT_VERBA_CLASSES = {3: True, 7: False, 9: False, 13: False, 17: True}
_IDUS_AUT_VERBA_EXPANSIONS = {3: 'Īdūs', 17: 'Īdūs'}


def test_a_known_abbreviation_s_spelling_that_could_be_a_word_takes_its_class_from_the_configuration(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    work = _COMMENTARIUS_WORK._replace(
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word=_IDUS_AUT_VERBA_CLASSES,
        idx_of_the_month_by_idx_of_the_day_s_first_token={3: None, 17: None}, expansions=_IDUS_AUT_VERBA_EXPANSIONS)

    process_work.process_verse(_IDUS_AUT_VERBA, tmp_path, work)
    process_work.validate_csv_files(_IDUS_AUT_VERBA, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["idx", "word", "tokenType", "sentenceIdx", "expansion"]].values.tolist()[1:] == [
        [1, "Abit", 1, 1, ""], [2, "ad", 1, 1, ""], [3, "Id", 2, 1, "Īdūs"], [4, ".", 4, 1, ""],
        [5, "Venitne", 1, 1, ""], [6, "?", 4, 1, ""], [7, "Non", 1, 2, ""], [8, ".", 4, 2, ""], [9, "Id", 1, 3, ""],
        [10, ".", 4, 3, ""], [11, "Rogat", 1, 4, ""], [12, "an", 1, 4, ""], [13, "non", 1, 4, ""], [14, ".", 4, 4, ""],
        [15, "Redit", 1, 5, ""], [16, "ad", 1, 5, ""], [17, "id", 2, 5, "Īdūs"], [18, ".", 4, 5, ""]]


def _could_be_either(spelling: str, idx: int, not_a_class: str = "") -> str:
    return (f" 1.1.1: '{spelling}' (idx {idx}) could be an abbreviation or a word, so "
            f"is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word needs True for an abbreviation or False for "
            f"a word{not_a_class}")


def _not_one_that_could_be_either(idx: int) -> str:
    return (f": the configuration's is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word has idx {idx}, which "
            f"isn't a token that could be an abbreviation or a word")


@pytest.mark.parametrize("classes, expansions, problems", [
    ({}, {},
     [_could_be_either("Id", 3), _could_be_either("Non", 7), _could_be_either("Id", 9), _could_be_either("non", 13),
      _could_be_either("id", 17)]),
    ({**_IDUS_AUT_VERBA_CLASSES, 1: False, 4: True}, _IDUS_AUT_VERBA_EXPANSIONS,
     [_not_one_that_could_be_either(1), _not_one_that_could_be_either(4)]),
    ({**_IDUS_AUT_VERBA_CLASSES, 7: None}, _IDUS_AUT_VERBA_EXPANSIONS, [_could_be_either("Non", 7, ", not None")]),
    ({**_IDUS_AUT_VERBA_CLASSES, 7: "False"}, _IDUS_AUT_VERBA_EXPANSIONS,
     [_could_be_either("Non", 7, ", not 'False'")]),
    ({**_IDUS_AUT_VERBA_CLASSES, 7: 0}, _IDUS_AUT_VERBA_EXPANSIONS, [_could_be_either("Non", 7, ", not 0")]),
    ({**_IDUS_AUT_VERBA_CLASSES, 7: 1}, _IDUS_AUT_VERBA_EXPANSIONS, [_could_be_either("Non", 7, ", not 1")]),
    (_IDUS_AUT_VERBA_CLASSES, {**_IDUS_AUT_VERBA_EXPANSIONS, 7: 'nōn'},
     [" 1.1.1: Non (idx 7) has the expansion 'nōn', but only a word printed short takes one: the two words of a "
      "contraction (the locutu and the s of locutu's, locutus es), a word that starts with a tagged numeral (cvirali, "
      "centumvirali), and the start of a word divided between two verses (the ulti- of ultimosque)"]),
], ids=["without the class of each token that could be either", "with a class for a word and one for a period",
        "with None for a class", "with a string for a class", "with 0 for a class", "with 1 for a class",
        "with an expansion for a word"])
def test_the_configuration_needs_true_or_false_for_each_known_abbreviation_s_spelling_that_could_be_a_word(
        monkeypatch, tmp_path, classes, expansions, problems):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(_IDUS_AUT_VERBA, tmp_path, _COMMENTARIUS_WORK._replace(
            is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word=classes, expansions=expansions))

    assert str(raised.value).splitlines()[1:] == [
        f"    urn:cts:latinLit:fict001.fict001.fict-lat1{problem}" for problem in problems]
    assert asked == []
    assert list(tmp_path.iterdir()) == []


def test_a_known_abbreviation_s_spelling_that_the_configuration_makes_an_abbreviation_needs_its_expansion(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    work = _COMMENTARIUS_WORK._replace(
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word=_IDUS_AUT_VERBA_CLASSES,
        idx_of_the_month_by_idx_of_the_day_s_first_token={3: None}, expansions={3: 'Īdūs'})

    process_work.process_verse(_IDUS_AUT_VERBA, tmp_path, work)

    with pytest.raises(ValueError, match="^" + re.escape(
            "Validation errors found:\n    Found 1 abbreviation/numeral tokens missing an 'expansion'. Add them to the "
            "work configuration's expansions: 'id' at idx 17") + "$"):
        process_work.validate_csv_files(_IDUS_AUT_VERBA, tmp_path, work)


def test_an_s_before_a_period_after_a_numeral_is_an_abbreviation_and_no_half(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Dat XII S. Tito.</p>', _NUMERI)

    process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str})
    assert contents[["word", "tokenType"]].values.tolist()[1:6] == [
        ["Dat", 1], ["XII", 3], ["S", 2], [".", 4], ["Tito", 1]]


_NUMERI_PER_PARTES = re.sub(
    r'<p>.*</p>', '<p>HS <num rend="smallcaps">cciↄↄ cciↄↄ\n   cciↄↄ</num>, equites <num>∞ ⅰↄ ⅽⅽⅽ</num> et HS '
                  '<num n="100,000">ccciↄↄↄ</num> <num n="50,000">iↄↄↄ</num>.</p>',
    _NUMERI).replace('<head>Liber</head>', '<head>Liber <num>x  v</num></head>')
_NUMERI_PER_PARTES_WORK = _COMMENTARIUS_WORK._replace(
    period_ends_the_sentence_by_idx_of_the_numeral_before_it={10: True},
    expansions={1: 'quīntus decimus', 3: 'trīgintā mīlia', 6: 'mīlle octingentōs', 9: 'centum mīlia',
                10: 'quīnquāgintā mīlia'})


def test_a_tagged_numeral_is_one_token_across_its_printed_groups_and_signs_with_a_space_for_their_white_space(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)

    process_work.process_verse(_NUMERI_PER_PARTES, tmp_path, _NUMERI_PER_PARTES_WORK)
    process_work.validate_csv_files(_NUMERI_PER_PARTES, tmp_path, _NUMERI_PER_PARTES_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"])) == [
        ("Liber", 1), ("x v", 3), ("HS", 1), ("cciↄↄ cciↄↄ cciↄↄ", 3), (",", 4), ("equites", 1), ("∞ iↄ ccc", 3),
        ("et", 1), ("HS", 1), ("ccciↄↄↄ", 3), ("iↄↄↄ", 3), (".", 4)]
    assert asked == ["Liber x v\nHS cciↄↄ cciↄↄ cciↄↄ , equites ∞ iↄ ccc et HS ccciↄↄↄ iↄↄↄ ."]
    assert [row for row in _rows(tmp_path / "unambiguous_macronizations.csv") if " " in row[0]] == [
        ("cciↄↄ cciↄↄ cciↄↄ", "cciↄↄ cciↄↄ cciↄↄ"), ("x v", "x v"), ("∞ iↄ ccc", "∞ iↄ ccc")]


def test_a_word_whose_tagged_start_spells_no_numeral_raises(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Tum <num>ivx</num>viri veniunt.</p>', _NUMERI)

    with pytest.raises(ValueError, match="^" + re.escape(
            f"{_COMMENTARIUS_WORK.edition_urn}: a <num> at 1.1.1 holds 'ivx', the start of 'ivxviri', which spells no "
            f"numeral by the conventions of latin-numerals.") + "$"):
        process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK)


_NUMERI_IN_WORDS = re.sub(
    r'<p>.*</p>', '<p>iudicio <num>c</num>virali a <num rend="smallcaps">ii</num>viris.</p>', _NUMERI)
_NUMERI_IN_WORDS_WORK = _COMMENTARIUS_WORK._replace(expansions={2: 'centumvirālī', 4: 'duumvirīs'})
_NUMERUS_IN_A_SENTENCE_S_FIRST_WORD = re.sub(r'<p>.*</p>', '<p><num>X</num>viri veniunt.</p>', _NUMERI)


def test_a_word_that_starts_with_a_tagged_numeral_is_a_word_with_its_whole_word_and_the_macrons_of_its_end(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_NUMERI_IN_WORDS, tmp_path, _NUMERI_IN_WORDS_WORK)
    process_work.validate_csv_files(_NUMERI_IN_WORDS, tmp_path, _NUMERI_IN_WORDS_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "tokenType", "expansion"]].values.tolist()[1:] == [
        ["iudicio", 1, ""], ["cvirali", 1, "centumvirālī"], ["a", 1, ""], ["iiviris", 1, "duumvirīs"], [".", 4, ""]]
    assert _rows(tmp_path / "work_macronizations.csv", "workId") == [
        (0, "Liber", 0), (1, "iudicio", 0), (2, "cvirālī", 0), (3, "a", 0), (4, "iivirīs", 0)]


def test_a_word_that_starts_with_a_tagged_numeral_takes_a_cardinal_of_its_numeral_with_a_capital(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    work = _COMMENTARIUS_WORK._replace(expansions={1: 'Decemvirī'})

    process_work.process_verse(_NUMERUS_IN_A_SENTENCE_S_FIRST_WORD, tmp_path, work)
    process_work.validate_csv_files(_NUMERUS_IN_A_SENTENCE_S_FIRST_WORD, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "tokenType", "expansion"]].values.tolist()[1:] == [
        ["Xviri", 1, "Decemvirī"], ["veniunt", 1, ""], [".", 4, ""]]


@pytest.mark.parametrize("changes, problem", [
    ({"expansions": {4: 'duumvirīs'}},
     " 1.1.1: cvirali (idx 2) starts with a numeral that the edition tags, so it needs its whole word in the "
     "configuration's expansions: centumvirālī for cvirali"),
    ({"expansions": {2: 'centumvirī', 4: 'duumvirīs'}},
     " 1.1.1: cvirali (idx 2) has the expansion 'centumvirī', but it must end with the letters after its numeral, "
     "'virali'"),
    ({"expansions": {2: 'virālī', 4: 'duumvirīs'}},
     " 1.1.1: cvirali (idx 2) has the expansion 'virālī', but it must start with a cardinal of 100, the value of "
     "its numeral 'c', and '' is none by the rules of latin-numerals"),
    ({"expansions": {2: 'decemvirālī', 4: 'duumvirīs'}},
     " 1.1.1: cvirali (idx 2) has the expansion 'decemvirālī', but it must start with a cardinal of 100, the value "
     "of its numeral 'c', and 'decem' is none by the rules of latin-numerals"),
    ({"expansions": {2: 'centumvirālī', 4: 'secundumvirīs'}},
     " 1.1.1: iiviris (idx 4) has the expansion 'secundumvirīs', but it must start with a cardinal of 2, the value of "
     "its numeral 'ii', and 'secundum' is none by the rules of latin-numerals"),
    ({"macronizations_of_words_printed_short": {2: 'cvirālī'}},
     ": 'cvirali' (idx 2), printed short for 'centumvirālī', gets its macrons from its expansion, so "
     "macronizations_of_words_printed_short needs no 'cvirālī'"),
], ids=["without its expansion", "with an expansion that ends with other letters",
        "with only the letters after the numeral",
        "with an expansion that starts with another number's cardinal",
        "with an expansion that starts with its numeral's ordinal", "with a printed macronization"])
def test_a_word_that_starts_with_a_tagged_numeral_needs_an_expansion_of_its_cardinal_and_then_its_other_letters_alone(
        monkeypatch, tmp_path, changes, problem):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(_NUMERI_IN_WORDS, tmp_path, _NUMERI_IN_WORDS_WORK._replace(**changes))

    assert str(raised.value).splitlines()[1:] == [f"    urn:cts:latinLit:fict001.fict001.fict-lat1{problem}"]
    assert asked == []


_EMENDATA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Emendata</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1"><div type="textpart" subtype="poem" n="1">
    <l n="1">Levis <sic>et levis</sic> est.</l>
    <l n="2"><corr>Est</corr> levis.</l>
  </div></div></div></body></text>
</TEI>"""


def test_sic_and_a_correction_of_the_editors_get_an_edit_row_over_their_tokens(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_EMENDATA, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(_EMENDATA, tmp_path, _CARMEN_WORK)

    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("EDIT", 0, 1, 2, "sic"), ("EDIT", 1, 5, 5, "correction")]


_APPARATUS = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Apparatus</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1"><div type="textpart" subtype="poem" n="1">
    <l n="1">Levis et levis<note><app><lem>et levis</lem></app> om. A</note> est.</l>
    <l n="2">Est <gap reason="lost"/> Levis et levis, est<note><app><lem>Levis ... levis</lem></app> om. A</note>
      <gap reason="lost"/> iam.</l>
    <l n="3">Est levis<note><app><lem>iam</lem></app> om. B</note>.</l>
  </div></div></div></body></text>
</TEI>"""


def test_a_note_covers_the_words_of_its_lemma_and_one_whose_lemma_matches_no_words_warns(monkeypatch, tmp_path,
                                                                                         caplog):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    with caplog.at_level(logging.WARNING):
        process_work.process_verse(_APPARATUS, tmp_path, _CARMEN_WORK)

    supplementary = pd.read_csv(tmp_path / "work_content_supplementary.csv", keep_default_na=False)
    assert supplementary.drop(columns="workId").values.tolist() == [
        ["NOTE", 0, 1, 2, "et levis om. A"], ["GAP", 0, 6, 6, "lost"], ["GAP", 1, 12, 12, "lost"],
        ["NOTE", 1, 7, 9, "Levis ... levis om. A"], ["NOTE", 2, 15, 17, "iam om. B"]]
    assert [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING] == [
        "urn:cts:latinLit:fict001.fict001.fict-lat1 1.1.3: the note's lemma 'iam' matches no words before it, so the "
        "note covers its block"]


def test_a_note_without_its_lemma_inside_a_paragraph_covers_the_innermost_verse_or_line_group_that_holds_it(
        monkeypatch, tmp_path):
    xml = _carmina(_poem("1", '<p>Ait lex:<note>lex] rex</note> <quote><l>Si in ius vocat,<note>vocat] vocet</note> '
                              'ito.</l> <lg><l>Ni it,<note><app><lem>Ni it</lem></app> nisi it</note> antestamino.</l>'
                              '<note>versus om. A</note> <l>Igitur em<note>em] enim</note> capito.</l></lg></quote>'
                              '</p>'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(xml, tmp_path, _CARMEN_WORK)

    assert _subdivision_rows(tmp_path)[2:] == [
        ("PARA", 0, "POEM", 0, 18, None), ("VERS", 0, "PARA", 3, 9, None), ("LGRP", 0, "PARA", 10, 18, None),
        ("VERS", 0, "LGRP", 10, 14, None), ("VERS", 1, "LGRP", 15, 18, None)]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("NOTE", 0, 0, 18, "lex] rex"), ("NOTE", 1, 3, 9, "vocat] vocet"), ("NOTE", 2, 10, 11, "Ni it nisi it"),
        ("NOTE", 3, 10, 18, "versus om. A"), ("NOTE", 4, 15, 18, "em] enim")]


def test_a_note_without_its_lemma_inside_a_paragraph_of_a_quotation_inside_a_paragraph_covers_that_paragraph(
        monkeypatch, tmp_path):
    xml = _carmina(_poem("1", '<p>Exponenda est: <quote><p>Philippus Aristoteli salutem dicit.<note>dicit] om. A</note>'
                              '</p> <p>Filium mihi genitum<note><app><lem>genitum</lem></app> natum B</note> scito.</p>'
                              '</quote></p>'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(xml, tmp_path, _CARMEN_WORK)

    assert _subdivision_rows(tmp_path)[2:] == [
        ("PARA", 0, "POEM", 0, 12, None), ("PARA", 0, "PARA", 3, 7, None), ("PARA", 1, "PARA", 8, 12, None)]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("NOTE", 0, 3, 7, "dicit] om. A"), ("NOTE", 1, 10, 10, "genitum natum B")]


_CONTRACTA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Contracta</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1"><div type="textpart" subtype="poem" n="1">
    <l n="1"><choice><abbr>Levi's</abbr><expan>levi<ex>s e</ex>s</expan></choice> et iam's.</l>
    <l n="2">quia <abbr>vaniloquo's<expan> <ex>vaniloquus es</ex> </expan></abbr></l>
  </div></div></div></body></text>
</TEI>"""
# Levi's and vaniloquo's are expanded by the edition, iam's isn't, and vaniloquo is an old spelling of vaniloquu
_CONTRACTA_WORK = _CARMEN_WORK._replace(
    expansions={0: 'lēvis', 2: 'es', 4: 'jam', 6: 'es', 9: 'vāniloquus', 11: 'es'},
    macronizations_of_words_printed_short={9: 'vāniloquo'})
_CONTRACTA_ANALYSES = {**_CARMEN_ANALYSES, "quia": _entry("quia", "quia")}


def _process_contracta(monkeypatch, output_dir, work=_CONTRACTA_WORK):
    _morpheus(monkeypatch, _CONTRACTA_ANALYSES)
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_CONTRACTA, output_dir, work)


def test_each_word_of_a_contraction_is_a_word_with_its_whole_word_and_the_macrons_of_its_letters(
        monkeypatch, tmp_path):
    _process_contracta(monkeypatch, tmp_path)
    process_work.validate_csv_files(_CONTRACTA, tmp_path, _CONTRACTA_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "tokenType", "properNounState", "wordIdx", "enclitic", "expansion"]].values.tolist() == [
        ["Levi", 1, "2", "0", "", "lēvis"], ["'", 4, "", "", "", ""], ["s", 1, "0", "1", "", "es"],
        ["et", 1, "0", "2", "", ""], ["jam", 1, "0", "3", "", "jam"], ["'", 4, "", "", "", ""],
        ["s", 1, "0", "4", "", "es"], [".", 4, "", "", "", ""], ["quia", 1, "0", "0", "", ""],
        ["vaniloquo", 1, "0", "1", "", "vāniloquus"], ["'", 4, "", "", "", ""], ["s", 1, "0", "2", "", "es"]]
    assert _rows(tmp_path / "work_macronizations.csv", "workId") == [
        (0, "Lēvi", 0), (2, "s", 0), (4, "jam", 0), (6, "s", 0), (9, "vāniloquo", 0), (11, "s", 0)]
    assert _rows(tmp_path / "unambiguous_macronizations.csv") == [
        ("'", "'"), (".", "."), ("et", "et"), ("quia", "quia")]


@pytest.mark.parametrize("text, expected", [
    ("Sic locutu's ilico", [1]), ("locutu\u2019s", [0]), ("Laruatu's", [0]), ("qua's, dea's", [0, 4]),
    ("locutu' s", []), ("locutu 's", []), ("locutu,s", []), ("locutu'st", []), ("3's", []),
])
def test_a_contraction_is_a_word_an_apostrophe_and_an_s_with_nothing_between_them(text, expected):
    assert process_work._positions_of_contractions(process_work._segments_of(text), 0) == expected


def test_a_word_printed_short_has_no_enclitic_whatever_its_letters_end_with(monkeypatch, tmp_path):
    xml = _CONTRACTA.replace("""<l n="2">quia <abbr>vaniloquo's<expan> <ex>vaniloquus es</ex> </expan></abbr></l>""",
                             """<l n="2">iamque's.</l>""")
    work = _CARMEN_WORK._replace(expansions={0: 'lēvis', 2: 'es', 4: 'jam', 6: 'es', 8: 'jamque', 10: 'es'})
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "enclitic", "expansion"]].values.tolist()[8:] == [
        ["jamque", "", "jamque"], ["'", "", ""], ["s", "", "es"], [".", "", ""]]


@pytest.mark.parametrize("changes, error", [
    ({"expansions": {0: 'lēvis', 2: 'es', 9: 'vāniloquus', 11: 'es'}},
     r"1\.1\.1: iam's \(idx 4\) is two words run together, so each needs its whole word in the configuration's "
     r"expansions"),
    ({"expansions": {0: 'lēvior', 2: 'es', 4: 'jam', 6: 'es', 9: 'vāniloquus', 11: 'es'}},
     r"1\.1\.1: the edition expands 'Levi s' \(idx 0\) as 'levis es', but its words with the configuration's "
     r"expansions are 'lēvior es', with other letters"),
    ({"expansions": {0: 'lēvis', 2: 'es', 4: 'nam', 6: 'es', 9: 'vāniloquus', 11: 'es'}},
     r"1\.1\.1: iam's \(idx 4\) has the expansions 'nam' and 'es', but the first must start with the letters of 'iam', "
     r"and the second must be es"),
    ({"expansions": {0: 'lēvis', 2: 'es', 4: 'jam', 6: 'est', 9: 'vāniloquus', 11: 'es'}},
     r"iam's \(idx 4\) has the expansions 'jam' and 'est'"),
    ({"macronizations_of_words_printed_short": {}},
     r"'vaniloquo' \(idx 9\), printed short for 'vāniloquus', doesn't start or end its expansion's letters, so "
     r"macronizations_of_words_printed_short needs its macronization"),
    ({"macronizations_of_words_printed_short": {0: 'Lēvi', 9: 'vāniloquo'}},
     r"'Levi' \(idx 0\), printed short for 'lēvis', gets its macrons from its expansion, so "
     r"macronizations_of_words_printed_short needs no 'Lēvi'"),
    ({"macronizations_of_words_printed_short": {9: 'vāniloquu'}},
     r"'vaniloquo' \(idx 9\), printed short for 'vāniloquus', has the macronization 'vāniloquu' in "
     r"macronizations_of_words_printed_short, with other letters"),
    ({"macronizations_of_words_printed_short": {9: 'Vāniloquo'}},
     r"'vaniloquo' \(idx 9\), printed short for 'vāniloquus', has the macronization 'Vāniloquo' in "
     r"macronizations_of_words_printed_short, with other letters"),
    ({"macronizations_of_words_printed_short": {3: 'et', 9: 'vāniloquo'}},
     r"the configuration's macronizations_of_words_printed_short has idx 3, which isn't a word with an expansion"),
    ({"expansions": {0: 'lēvis', 2: 'es', 3: 'etiam', 4: 'jam', 6: 'es', 9: 'vāniloquus', 11: 'es'}},
     r"1\.1\.1: et \(idx 3\) has the expansion 'etiam', but only a word printed short takes one"),
])
def test_a_configuration_without_the_whole_words_of_a_contraction_or_their_macrons_raises_before_macronizing(
        monkeypatch, tmp_path, changes, error):
    _morpheus(monkeypatch, _CONTRACTA_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)
    with pytest.raises(ValueError, match=error):
        process_work.process_verse(_CONTRACTA, tmp_path, _CONTRACTA_WORK._replace(**changes))
    assert asked == []


def test_an_expansion_for_a_token_that_is_no_latin_word_abbreviation_or_numeral_is_a_problem_of_the_configuration(
        monkeypatch, tmp_path):
    idx_of_a_sign, idx_of_a_greek_word, idx_of_a_lost_passage, idx_after_the_last_token = 7, 8, 42, 47
    expansions = {idx_of_a_sign: 'virgula', idx_of_a_greek_word: 'nae', idx_of_a_lost_passage: 'et',
                  idx_after_the_last_token: 'et'}
    _morpheus(monkeypatch, {})
    asked = _macronizer_echoes(monkeypatch)
    with pytest.raises(ValueError) as raised:
        process_work.process_verse(_GRAECA, tmp_path, _GRAECA_WORK._replace(expansions=expansions))

    assert str(raised.value).splitlines()[1:] == [
        f"    {_GRAECA_WORK.edition_urn}: the configuration's expansions has idx {idx}, which isn't a Latin "
        f"word, an abbreviation or a numeral"
        for idx in (idx_of_a_sign, idx_of_a_greek_word, idx_of_a_lost_passage, idx_after_the_last_token)]
    assert asked == []


def test_a_contraction_without_its_expansions_is_one_problem_that_gives_the_edition_s_expansion(monkeypatch, tmp_path):
    with pytest.raises(ValueError) as raised:
        _process_contracta(monkeypatch, tmp_path,
                           _CONTRACTA_WORK._replace(expansions={4: 'jam', 6: 'es', 9: 'vāniloquus', 11: 'es'}))
    assert str(raised.value).splitlines()[1:] == [
        "    urn:cts:latinLit:fict001.fict001.fict-lat1 1.1.1: Levi's (idx 0) is two words run together, which the "
        "edition expands as 'levis es', so each needs its whole word in the configuration's expansions: locūtus and "
        "es for locutu's"]


@pytest.mark.parametrize("expansions, problem", [
    ({**_CONTRACTA_WORK.expansions, 3: 'atque'},
     "1.1.1: et (idx 3) has the expansion 'atque', but only a word printed short takes one: the two words of a "
     "contraction (the locutu and the s of locutu's, locutus es), a word that starts with a tagged numeral (cvirali, "
     "centumvirali), and the start of a word divided between two verses (the ulti- of ultimosque)"),
    ({**_CONTRACTA_WORK.expansions, 4: 'nam'},
     "1.1.1: iam's (idx 4) has the expansions 'nam' and 'es', but the first must start with the letters of 'iam', and "
     "the second must be es"),
], ids=["a word that isn't printed short", "a contraction that the edition doesn't expand, with other letters"])
def test_a_word_whose_expansion_is_a_problem_gets_no_line_about_its_printed_macronization(
        monkeypatch, tmp_path, expansions, problem):
    with pytest.raises(ValueError) as raised:
        _process_contracta(monkeypatch, tmp_path, _CONTRACTA_WORK._replace(expansions=expansions))
    assert str(raised.value).splitlines()[1:] == [f"    urn:cts:latinLit:fict001.fict001.fict-lat1 {problem}"]


def test_the_s_of_a_contraction_that_the_edition_doesnt_expand_can_be_es_in_either_case(monkeypatch, tmp_path):
    _process_contracta(monkeypatch, tmp_path,
                       _CONTRACTA_WORK._replace(expansions={**_CONTRACTA_WORK.expansions, 6: 'Es'}))

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents["expansion"].tolist()[4:7] == ["jam", "", "Es"]


_DIVISA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Divisa</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1"><div type="textpart" subtype="poem" n="1">
    <l n="1">et levis ulti-</l>
    <l n="2">mosque levis ad-</l>
    <l n="3">iacere.</l>
  </div></div></div></body></text>
</TEI>"""
_DIVISA_WORK = _CARMEN_WORK._replace(expansions={2: 'ultimōsque', 6: 'adjacēre'})
_DIVISA_ANALYSES = {**_CARMEN_ANALYSES, "mosque": _entry("mos", "mos")}


def _process_divisa(monkeypatch, output_dir, xml=_DIVISA, work=_DIVISA_WORK):
    _morpheus(monkeypatch, _DIVISA_ANALYSES)
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(xml, output_dir, work)


def test_a_word_divided_between_two_verses_counts_once_and_its_rest_keeps_its_verse_letters_and_macrons(
        monkeypatch, tmp_path):
    _process_divisa(monkeypatch, tmp_path)
    process_work.validate_csv_files(_DIVISA, tmp_path, _DIVISA_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "sourceReference", "tokenType", "properNounState", "wordIdx", "enclitic", "expansion"]
                    ].values.tolist() == [
        ["et", "1.1.1", 1, "0", "0", "", ""], ["levis", "1.1.1", 1, "0", "1", "", ""],
        ["ulti", "1.1.1", 1, "0", "2", "", "ultimōsque"], ["-", "1.1.1", 4, "", "", "", ""],
        ["mosque", "1.1.2", 6, "", "", "", ""], ["levis", "1.1.2", 1, "0", "3", "", ""],
        ["ad", "1.1.2", 1, "0", "4", "", "adjacēre"], ["-", "1.1.2", 4, "", "", "", ""],
        ["iacere", "1.1.3", 6, "", "", "", ""], [".", "1.1.3", 4, "", "", "", ""]]
    assert _rows(tmp_path / "work_macronizations.csv", "workId") == [
        (2, "ulti", 0), (4, "mōsque", 0), (6, "ad", 0), (8, "iacēre", 0)]


@pytest.mark.parametrize("expansions, problems", [
    ({6: 'adjacēre'},
     ["1.1.1: ulti- (idx 2) ends its verse, so it needs its whole word in the configuration's expansions, ultimōsque "
      "for ulti- and mosque, unless its hyphen stands for a dash, which can only be the edition's mistake"]),
    ({2: 'ultimōs', 6: 'adjacēre'},
     ["1.1.1: ulti- (idx 2) has the expansion 'ultimōs', but it must have the letters of 'ulti' and of 'mosque', the "
      "start of the next verse"]),
    ({2: 'ultimōsque', 6: 'adjacēre', 5: 'levisque'},
     ["1.1.2: levis (idx 5) has the expansion 'levisque', but only a word printed short takes one: the two words of a "
      "contraction (the locutu and the s of locutu's, locutus es), a word that starts with a tagged numeral (cvirali, "
      "centumvirali), and the start of a word divided between two verses (the ulti- of ultimosque)"]),
], ids=["without its expansion", "with an expansion of other letters", "with one for a word that isn't divided"])
def test_a_word_divided_between_two_verses_needs_an_expansion_of_its_two_parts_before_macronizing(
        monkeypatch, tmp_path, expansions, problems):
    _morpheus(monkeypatch, _DIVISA_ANALYSES)
    asked = _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(_DIVISA, tmp_path, _DIVISA_WORK._replace(expansions=expansions))

    assert str(raised.value).splitlines()[1:] == [
        f"    urn:cts:latinLit:fict001.fict001.fict-lat1 {problem}" for problem in problems]
    assert asked == []


@pytest.mark.parametrize("end_of_the_verse", ["ulti -", "ulti-,"], ids=["after a space", "before a sign"])
def test_a_hyphen_that_ends_a_verse_after_a_space_or_before_a_sign_divides_no_word(
        monkeypatch, tmp_path, end_of_the_verse):
    _process_divisa(monkeypatch, tmp_path, xml=_DIVISA.replace("ulti-", end_of_the_verse).replace("ad-", "ad"),
                    work=_CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents.loc[contents["word"] == "mosque", "tokenType"].tolist() == [1]


def test_validation_finds_the_rest_of_a_divided_word_without_its_macronization(monkeypatch, tmp_path):
    _process_divisa(monkeypatch, tmp_path)
    macronizations = pd.read_csv(tmp_path / "work_macronizations.csv")
    macronizations[macronizations["idx"] != 4].to_csv(tmp_path / "work_macronizations.csv", index=False)

    with pytest.raises(ValueError, match=re.escape(
            "Found 1 words missing a macronization entry entirely. Examples: 'mosque' (idx 4)")):
        process_work.validate_csv_files(_DIVISA, tmp_path, _DIVISA_WORK)


_NOMEN = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Nomen</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1"><div type="textpart" subtype="poem" n="1">
    <l n="1"><choice><abbr>L.</abbr><expan>L<ex>ucio</ex></expan></choice> Sulla</l>
  </div></div></div></body></text>
</TEI>"""


def test_an_abbreviation_that_the_edition_expands_needs_an_expansion_with_the_edition_s_letters(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    with pytest.raises(ValueError, match=r"1\.1\.1: the edition expands 'L' \(idx 0\) as 'Lucio', but its words "
                                         r"with the configuration's expansions are 'Lūcius', with other letters"):
        process_work.process_verse(_NOMEN, tmp_path, _CARMEN_WORK._replace(expansions={0: 'Lūcius'}))

    process_work.process_verse(_NOMEN, tmp_path, _CARMEN_WORK._replace(expansions={0: 'Lūciō'}))

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "tokenType", "expansion"]].values.tolist() == [
        ["L", 2, "Lūciō"], [".", 4, ""], ["Sulla", 1, ""]]


_NOMEN_SINE_EXPANSIONE = _NOMEN.replace('<choice><abbr>L.</abbr><expan>L<ex>ucio</ex></expan></choice>', 'L.')


def test_an_abbreviation_s_expansion_needs_a_stem_of_one_of_its_words_where_the_edition_gives_none(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    with pytest.raises(ValueError, match=re.escape(
            "1.1.1: 'L' (idx 0) has the expansion 'Mārcō', which starts with none of the stems of its words: "
            "Laeli, Luci, Lūci")):
        process_work.process_verse(_NOMEN_SINE_EXPANSIONE, tmp_path, _CARMEN_WORK._replace(expansions={0: 'Mārcō'}))


@pytest.mark.parametrize("abbreviation, expansion", [
    ("L", "Lūciō"), ("L", "LUCIO"), ("L", "lūcium"), ("DIC", "dīcit"), ("M", "Mummius"), ("M", "Mānīlius"),
    ("Mai", "Majās"), ("Mai", "Majīs"), ("Mai", "Maio")])
def test_an_abbreviation_s_expansion_takes_any_form_that_starts_with_a_stem_of_any_of_its_words_macrons_and_case_aside(
        monkeypatch, tmp_path, abbreviation, expansion):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _NOMEN_SINE_EXPANSIONE.replace('L. Sulla', f'{abbreviation}. Sulla')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK._replace(expansions={0: expansion}))

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "tokenType", "expansion"]].values.tolist()[0] == [abbreviation, 2, expansion]


def test_a_whole_word_among_the_words_that_the_edition_expands_counts_by_its_printed_letters(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _NOMEN.replace('<choice><abbr>L.</abbr><expan>L<ex>ucio</ex></expan></choice> Sulla',
                         '<choice><abbr>L. Sulla</abbr><expan>L<ex>ucio</ex> Sulla</expan></choice>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK._replace(expansions={0: 'Lūciō'}))

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "tokenType", "expansion"]].values.tolist() == [
        ["L", 2, "Lūciō"], [".", 4, ""], ["Sulla", 1, ""]]


_FABULA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Fabula</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition">
    <div type="textpart" subtype="act" n="prologue"><div type="textpart" subtype="scene" n="pr">
      <milestone unit="card" n="1"/>
      <sp>
        <speaker>Fictor</speaker>
        <l n="1">Levis et <gap reason="omitted"/> levis est.</l>
        <lb ed="actscene" n="5"/>
        <l n="2">iam est<lb/>levis.</l>
      </sp>
    </div></div>
    <div type="textpart" subtype="act" n="1"><div type="textpart" subtype="scene" n="1">
      <sp><speaker>Fictor</speaker><l n="3">et <del>iacere</del>.</l></sp>
    </div></div>
  </div></body></text>
</TEI>"""
_FABULA_WORK = _CARMEN_WORK._replace(cited_division_subtypes=(), types_by_n={'prologue': 'PROL'})


@pytest.mark.parametrize("heading, period_classes", [("VI", {}), ("VI.", {0: True})], ids=["alone", "with a period"])
def test_a_numeral_alone_in_a_heading_is_one_even_where_it_could_be_a_word(monkeypatch, tmp_path, heading,
                                                                            period_classes):
    _morpheus(monkeypatch, {**_CARMEN_ANALYSES, "vi": _entry("vis", "vi")})
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Est.</p>', _NUMERI).replace('<head>Liber</head>', f'<head>{heading}</head>')

    process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it=period_classes))

    assert _words_types_states_and_expansions(tmp_path)[0] == ("VI", 3, "0", "")


@pytest.mark.parametrize("xml, work, token", [
    (re.sub(r'<p>.*</p>', '<p>Est.</p>', _NUMERI).replace('<head>Liber</head>', '<head>Liber VI</head>'),
     _COMMENTARIUS_WORK, " 1: 'VI' (idx 1)"),
    (_FABULA.replace('<sp><speaker>Fictor</speaker>', '<sp><speaker>C</speaker>'), _FABULA_WORK, " 3: 'C' (idx 11)"),
], ids=["beside another word of its heading", "alone in a speaker's label"])
def test_a_numeral_that_could_be_a_word_needs_its_class_in_a_heading_with_another_word_and_in_a_speaker_s_label(
        monkeypatch, tmp_path, xml, work, token):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(xml, tmp_path, work)

    assert str(raised.value).splitlines()[1:] == [
        f"    urn:cts:latinLit:fict001.fict001.fict-lat1{token} could be a numeral or a word, so "
        f"is_a_numeral_by_idx_of_the_token_that_could_be_a_word needs True for a numeral or False for a word"]


def test_acts_of_scenes_of_speeches_cited_by_line_with_an_omitted_passage_and_a_deleted_word_pass_validation(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_FABULA, tmp_path, _FABULA_WORK)
    process_work.validate_csv_files(_FABULA, tmp_path, _FABULA_WORK)

    assert _subdivision_rows(tmp_path) == [
        ("PROL", 0, None, 0, 10, "prologue"), ("SCEN", 0, "PROL", 0, 10, "pr"), ("SPCH", 0, "SCEN", 0, 10, None),
        ("TITL", 0, "SPCH", 0, 0, None), ("VERS", 0, "SPCH", 1, 6, "1"), ("VERS", 1, "SPCH", 7, 10, "2"),
        ("ACT", 0, None, 11, 14, "1"), ("SCEN", 0, "ACT", 11, 14, "1"), ("SPCH", 0, "SCEN", 11, 14, None),
        ("TITL", 0, "SPCH", 11, 11, None), ("VERS", 0, "SPCH", 12, 14, "3")]
    assert _references(tmp_path) == [
        ("Fictor", "1"), ("Levis", "1"), ("et", "1"), ("", "1"), ("levis", "1"), ("est", "1"), (".", "1"),
        ("jam", "2"), ("est", "2"), ("levis", "2"), (".", "2"), ("Fictor", "3"), ("et", "3"), ("jacere", "3"),
        (".", "3")]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("EDIT", 0, 13, 13, "deletion"), ("GAP", 0, 3, 3, "omitted"), ("MLST", 0, 7, 7, "line 5")]


_COMOEDIA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Comoedia</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="act" n="1"><div type="textpart" subtype="scene" n="1">
    <sp><speaker>Mercvrivs</speaker><l n="1">Lévis ét iacére iam.</l></sp>
  </div></div></div></body></text>
</TEI>"""
_COMOEDIA_WORK = _CARMEN_WORK._replace(
    cited_division_subtypes=(), spellings_beyond_the_letter_convention_by_printed_word={'Mercvrivs': 'Mercurius'})
_COMOEDIA_ANALYSES = {**_CARMEN_ANALYSES, "Mercurius": _entry("Mercurius", "Mercurius")}


def _process_comoedia(monkeypatch, output_dir) -> list:
    """Processes Comoedia and returns what Morpheus was asked for"""
    asked = _morpheus(monkeypatch, _COMOEDIA_ANALYSES)
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_COMOEDIA, output_dir, _COMOEDIA_WORK)
    return asked


def test_a_word_with_a_configured_spelling_is_looked_up_and_written_in_that_spelling(monkeypatch, tmp_path):
    asked = _process_comoedia(monkeypatch, tmp_path)
    process_work.validate_csv_files(_COMOEDIA, tmp_path, _COMOEDIA_WORK)

    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv")
    assert (_references(tmp_path)[0], list(subdivisions.loc[subdivisions["typ"] == "TITL", "name"])) == (
        ("Mercurius", "1"), ["Mercurius"])
    assert "mercvrivs" not in asked and "Mercvrivs" not in asked


def test_a_word_loses_the_acutes_that_mark_its_ictus_and_its_ictus_bit_mask_keeps_where_they_were(monkeypatch,
                                                                                                  tmp_path):
    texts_macronized = []

    def macronize_text(text):
        texts_macronized.append(text)
        return [process_work.TokenResult(word=token, is_word=token.isalpha(), macronized=token, uncertainty_mask=0,
                                         candidates=[])
                for token in re.findall(r'\w+|[^\w\s]', text)]

    monkeypatch.setattr(process_work, "macronize_text", macronize_text)
    _morpheus(monkeypatch, _COMOEDIA_ANALYSES)

    process_work.process_verse(_COMOEDIA, tmp_path, _COMOEDIA_WORK)
    process_work.validate_csv_files(_COMOEDIA, tmp_path, _COMOEDIA_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv")
    assert list(zip(contents["word"], contents["ictusBitMask"])) == [
        ("Mercurius", 0), ("Levis", 0b10), ("et", 0b1), ("jacere", 0b1000), ("jam", 0), (".", 0)]
    assert texts_macronized == ["Mercurius\nLevis et iacere iam ."]
    assert list(subdivisions.loc[subdivisions["typ"] == "VERS", "name"]) == ["Lévis ét iacére iam."]


def test_validation_refuses_an_ictus_on_a_letter_that_morpheus_spells_as_a_consonant(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    xml = _COMOEDIA.replace("Lévis ét iacére iam.", "Levis íam est.")

    process_work.process_verse(xml, tmp_path, _COMOEDIA_WORK)

    with pytest.raises(ValueError, match=re.escape(
            "Found 1 words with an ictus on a letter that isn't one of their vowels: 'jam' at index 2, mask 1")):
        process_work.validate_csv_files(xml, tmp_path, _COMOEDIA_WORK)


@pytest.mark.parametrize("word, mask, errors", [
    ("Levis", 0b10, []),
    ("jacere", 0b101000, []),
    ("est", 0, []),
    ("est", 0b1000, ["Found 1 words with an ictus on a letter that isn't one of their vowels: 'est' at index 0, "
                     "mask 8"]),
    ("est", 0b10, ["Found 1 words with an ictus on a letter that isn't one of their vowels: 'est' at index 0, "
                   "mask 2"]),
    ("jussu", 0b1, ["Found 1 words with an ictus on a letter that isn't one of their vowels: 'jussu' at index 0, "
                    "mask 1"]),
], ids=["a vowel", "two vowels", "none", "past the word", "a consonant", "a consonantal j"])
def test_an_ictus_marks_only_a_vowel_of_its_word(word, mask, errors):
    found = []

    process_work.check_ictus_marks_on_vowels(found, pd.DataFrame({"idx": [0], "word": [word], "ictusBitMask": [mask]}))

    assert found == errors


_TYPOGRAPHIA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Typographia</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">
    <l n="1">ardentes dare visa faces: <q rend="italic">Hic quaerite Troiam;</q></l>
    <l n="2"><emph rend="italic">Cæsar</emph> ait <hi rend="bold">quia</hi>, <hi rend="ital">sic, <foreign
      xml:lang="grc">ναί</foreign></hi> est.</l>
  </div></div></body></text>
</TEI>"""


def _masks(output_dir) -> list:
    contents = pd.read_csv(output_dir / "work_contents.csv")
    return list(zip(contents["word"], contents["italicBitMask"], contents["boldBitMask"], contents["overlineBitMask"],
                    contents["boxBitMask"]))


def test_each_character_that_the_edition_prints_in_italics_or_in_bold_has_its_bit_in_the_mask_of_its_token(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_TYPOGRAPHIA, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(_TYPOGRAPHIA, tmp_path, _CARMEN_WORK)

    assert list(pd.read_csv(tmp_path / "work_contents.csv").columns)[-6:] == [
        "ictusBitMask", "italicBitMask", "boldBitMask", "overlineBitMask", "boxBitMask", "numeralValue"]
    assert _masks(tmp_path) == [
        ("ardentes", 0, 0, 0, 0), ("dare", 0, 0, 0, 0), ("visa", 0, 0, 0, 0), ("faces", 0, 0, 0, 0), (":", 0, 0, 0, 0),
        ("“", 1, 0, 0, 0), ("Hic", 0b111, 0, 0, 0), ("quaerite", 0b11111111, 0, 0, 0), ("Troiam", 0b111111, 0, 0, 0),
        (";", 1, 0, 0, 0), ("”", 1, 0, 0, 0),
        ("Caesar", 0b111111, 0, 0, 0), ("ait", 0, 0, 0, 0), ("quia", 0, 0b1111, 0, 0), (",", 0, 0, 0, 0),
        ("sic", 0b111, 0, 0, 0), (",", 1, 0, 0, 0), ("ναί", 0b111, 0, 0, 0), ("est", 0, 0, 0, 0), (".", 0, 0, 0, 0)]


_NUMERI_NOTATI = re.sub(
    r'<p>.*</p>', '<p>tradit <hi rend="overline">CCCCL</hi>, de HS <num rend="smallcaps; overline">dc</num>, eique '
                  '<emph rend="box"><num>cccc</num></emph>, domum <num n="35,000" rend="smallcaps">x̅x̅x̅v̅</num> et '
                  '<num n="13,400,000" rend="smallcaps">|ⅽ̅ⅹ̅ⅹ̅ⅹ̅ⅰ̅ⅰ̅ⅰ̅ⅰ̅|</num>, equites '
                  '<num rend="smallcaps">ⅽⅽⅽ</num> <hi rend="overline">vi</hi>.</p>', _NUMERI)
_NUMERI_NOTATI_WORK = _COMMENTARIUS_WORK._replace(
    period_ends_the_sentence_by_idx_of_the_numeral_before_it={18: True},
    expansions={2: 'quadringenta quīnquāgintā mīlia', 6: 'sescenta mīlia', 9: 'quadringentiēs',
                12: 'trīgintā quīnque mīlia', 14: 'centiēs trīciēs quater', 17: 'trecentōs', 18: 'sex mīlia'})


def test_each_letter_of_a_numeral_that_the_edition_overlines_or_puts_in_a_box_has_its_bit_in_the_mask_of_its_token(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {"vi": _entry("vis", "vi")})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_NUMERI_NOTATI, tmp_path, _NUMERI_NOTATI_WORK)
    process_work.validate_csv_files(_NUMERI_NOTATI, tmp_path, _NUMERI_NOTATI_WORK)

    assert _masks(tmp_path)[1:] == [
        ("tradit", 0, 0, 0, 0), ("CCCCL", 0, 0, 0b11111, 0), (",", 0, 0, 0, 0), ("de", 0, 0, 0, 0),
        ("HS", 0, 0, 0, 0), ("dc", 0, 0, 0b11, 0), (",", 0, 0, 0, 0), ("eique", 0, 0, 0, 0), ("cccc", 0, 0, 0, 0b1111),
        (",", 0, 0, 0, 0), ("domum", 0, 0, 0, 0), ("xxxv", 0, 0, 0b1111, 0), ("et", 0, 0, 0, 0),
        ("cxxxiiii", 0, 0, 0, 0b11111111), (",", 0, 0, 0, 0), ("equites", 0, 0, 0, 0), ("ccc", 0, 0, 0, 0),
        ("vi", 0, 0, 0b11, 0), (".", 0, 0, 0, 0)]


def _words_and_values(output_dir) -> list:
    contents = pd.read_csv(output_dir / "work_contents.csv", dtype=str, keep_default_na=False)
    return list(zip(contents["word"], contents["numeralValue"]))


def test_each_numeral_has_the_value_of_its_letters_with_their_overline_or_their_box_and_no_other_token_has_one(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {"vi": _entry("vis", "vi")})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_NUMERI_NOTATI, tmp_path, _NUMERI_NOTATI_WORK)

    assert _words_and_values(tmp_path)[1:] == [
        ("tradit", ""), ("CCCCL", "450000"), (",", ""), ("de", ""), ("HS", ""), ("dc", "600000"), (",", ""),
        ("eique", ""), ("cccc", "40000000"), (",", ""), ("domum", ""), ("xxxv", "35000"), ("et", ""),
        ("cxxxiiii", "13400000"), (",", ""), ("equites", ""), ("ccc", "300"), ("vi", "6000"), (".", "")]


@pytest.mark.parametrize("expansion, period_classes, value", [
    ("centum", {2: True}, "100"), ("Gāium", {}, ""),
], ids=["a numeral", "an abbreviation"])
def test_a_known_abbreviation_that_spells_a_numeral_has_a_value_only_where_its_expansion_makes_it_a_numeral(
        monkeypatch, tmp_path, expansion, period_classes, value):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    numeri = re.sub(r'<p>.*</p>', '<p>Dat C. Deinde abit.</p>', _NUMERI)

    process_work.process_verse(numeri, tmp_path, _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it=period_classes, expansions={2: expansion}))

    assert _words_and_values(tmp_path)[1:] == [
        ("Dat", ""), ("C", value), (".", ""), ("Deinde", ""), ("abit", ""), (".", "")]


@pytest.mark.parametrize("rendered, expansion", [
    ('<hi rend="overline">vi</hi>', 'sex mīlia'),
    ('<emph rend="box">vi</emph>', 'sescenta mīlia'),
], ids=["overlined", "in a box"])
def test_a_token_with_every_letter_overlined_or_in_a_box_is_a_numeral_even_one_that_morpheus_reads_as_a_word(
        monkeypatch, tmp_path, rendered, expansion):
    _morpheus(monkeypatch, {"vi": _entry("vis", "vi")})
    _macronizer_echoes(monkeypatch)
    numerus = re.sub(r'<p>.*</p>', f'<p>equites {rendered}.</p>', _NUMERI)
    work = _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={2: True}, expansions={2: expansion})

    process_work.process_verse(numerus, tmp_path, work)
    process_work.validate_csv_files(numerus, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"]))[1:] == [("equites", 1), ("vi", 3), (".", 4)]


@pytest.mark.parametrize("paragraph, masks", [
    ('ne<emph rend="italic">pos ei</emph>us', [("nepos", 0b11100, 0, 0, 0), ("eius", 0b11, 0, 0, 0)]),
    ('<emph rend="italic">im</emph>petu', [("impetu", 0b11, 0, 0, 0)]),
    ('HS <num rend="smallcaps"><hi rend="overline">xxxviii</hi>dccc</num>',
     [("HS", 0, 0, 0, 0), ("xxxviiidccc", 0, 0, 0b1111111, 0)]),
    ('HS <num>ccciↄↄↄ<hi rend="overline">xxx</hi></num>',
     [("HS", 0, 0, 0, 0), ("ccciↄↄↄxxx", 0, 0, 0b1110000000, 0)]),
    ('HS <num n="20,400" rend="smallcaps">ⅹ̅ⅹ̅cd</num>', [("HS", 0, 0, 0, 0), ("xxcd", 0, 0, 0b11, 0)]),
    ('HS <num>ccciↄↄↄ  <hi rend="overline">xxx</hi></num>',
     [("HS", 0, 0, 0, 0), ("ccciↄↄↄ xxx", 0, 0, 0b11100000000, 0)]),
    ('HS <num rend="overline">xx  v</num>', [("HS", 0, 0, 0, 0), ("xx v", 0, 0, 0b1111, 0)]),
], ids=["italics that start inside a token and end inside the next", "italics that end inside a token",
        "an overline on a numeral's first letters", "an overline on a numeral's last letters",
        "overlines typed after a numeral's first letters", "an overline on a numeral's last printed group",
        "an overline on a numeral's printed groups and on the space between them"])
def test_a_rendition_that_starts_or_ends_inside_a_token_gives_its_bit_to_the_characters_that_it_covers_alone(
        monkeypatch, tmp_path, paragraph, masks):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(re.sub(r'<p>.*</p>', f'<p>{paragraph}</p>', _NUMERI), tmp_path, _COMMENTARIUS_WORK)

    assert _masks(tmp_path)[1:] == masks


@pytest.mark.parametrize("rendered, rendition", [
    ('<hi rend="overline">vi</hi>', 'overline'),
    ('<emph rend="box">vi</emph>', 'box'),
])
def test_an_overline_or_a_box_on_a_word_in_another_language_raises(monkeypatch, tmp_path, rendered, rendition):
    _morpheus(monkeypatch, {"vi": _entry("vis", "vi")})
    _macronizer_echoes(monkeypatch)
    punica = re.sub(r'<p>.*</p>', f'<p>equites <foreign xml:lang="latpunic">{rendered}</foreign>.</p>', _NUMERI)

    with pytest.raises(ValueError, match="^" + re.escape(
            f"{_COMMENTARIUS_WORK.edition_urn}: the {rendition} rendition at 1.1.1 covers 'vi' (idx 2), a token "
            f"of type 6, but only a numeral takes an overline or a box.") + "$"):
        process_work.process_verse(punica, tmp_path, _COMMENTARIUS_WORK)


def test_a_known_abbreviation_s_letters_before_a_period_in_another_language_are_no_abbreviation(monkeypatch,
                                                                                                tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    punica = re.sub(r'<p>.*</p>', '<p>Dixit <foreign xml:lang="latpunic">ys L. chon</foreign> et.</p>', _NUMERI)

    process_work.process_verse(punica, tmp_path, _COMMENTARIUS_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str})
    assert contents[["word", "tokenType", "sentenceIdx"]].values.tolist()[1:7] == [
        ["Dixit", 1, 1], ["ys", 6, 1], ["L", 6, 1], [".", 4, 1], ["chon", 6, 2], ["et", 1, 2]]


def test_a_numeral_in_greek_keeps_an_overline_typed_after_its_letter_in_its_word_and_in_the_checks(monkeypatch,
                                                                                                   tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    graeca = _GRAECA.replace('ᾱ</num>', 'α\u0305</num>')

    process_work.process_verse(graeca, tmp_path, _GRAECA_WORK)
    process_work.validate_csv_files(graeca, tmp_path, _GRAECA_WORK)

    assert _masks(tmp_path)[28:30] == [("ἡ", 0, 0, 0, 0), ("α\u0305", 0, 0, 0, 0)]


_TITULI = re.sub(r'<p>.*</p>', '<p>qui in <title>Oratore</title> tuo, librum <title> <foreign xml:lang="grc">Νίκωνος '
                                'περὶ  Πολυφαγίας</foreign> </title> abstuli.</p>', _NUMERI)
_ORATOR = 'urn:cts:latinLit:phi0474.phi040.perseus-lat2'


def test_a_title_in_a_sentence_gets_a_work_row_with_the_urn_of_its_edition_or_its_words_where_the_corpus_lacks_it(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    work = _COMMENTARIUS_WORK._replace(cited_edition_urns_by_idx_of_the_title_s_first_token={3: _ORATOR, 7: None})

    process_work.process_verse(_TITULI, tmp_path, work)
    process_work.validate_csv_files(_TITULI, tmp_path, work)

    assert pd.read_csv(tmp_path / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["LANG", 0, 7, 9, "grc"], ["WORK", 0, 3, 3, _ORATOR], ["WORK", 1, 7, 9, "Νίκωνος περὶ Πολυφαγίας"]]


def test_a_title_in_a_sentence_without_its_configured_edition_urn_raises(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError, match="^" + re.escape(
            f"The work's configuration doesn't fit its edition:\n"
            f"    {_COMMENTARIUS_WORK.edition_urn} 1.1.1: 'Νίκωνος περὶ Πολυφαγίας' (idx 7) names a work, so "
            f"cited_edition_urns_by_idx_of_the_title_s_first_token needs the URN of its edition, or None where the "
            f"corpus lacks the work") + "$"):
        process_work.process_verse(_TITULI, tmp_path, _COMMENTARIUS_WORK._replace(
            cited_edition_urns_by_idx_of_the_title_s_first_token={3: _ORATOR}))


def test_a_cited_edition_urn_for_a_token_that_starts_no_title_is_a_problem_of_the_configuration(monkeypatch, tmp_path):
    tituli_with_an_addition = _TITULI.replace('abstuli', '<add>abstuli</add>')
    idx_after_a_title, idx_inside_a_title, idx_of_the_addition, idx_after_the_last_token = 4, 8, 10, 12
    cited_edition_urns = {3: _ORATOR, idx_after_a_title: _ORATOR, 7: None, idx_inside_a_title: None,
                          idx_of_the_addition: None, idx_after_the_last_token: None}
    _morpheus(monkeypatch, {})
    asked = _macronizer_echoes(monkeypatch)
    with pytest.raises(ValueError) as raised:
        process_work.process_verse(tituli_with_an_addition, tmp_path, _COMMENTARIUS_WORK._replace(
            cited_edition_urns_by_idx_of_the_title_s_first_token=cited_edition_urns))

    assert str(raised.value).splitlines()[1:] == [
        f"    {_COMMENTARIUS_WORK.edition_urn}: the configuration's "
        f"cited_edition_urns_by_idx_of_the_title_s_first_token has idx {idx}, which isn't the first token of a work's "
        f"title"
        for idx in (idx_after_a_title, idx_inside_a_title, idx_of_the_addition, idx_after_the_last_token)]
    assert asked == []


_DIES = re.sub(r'<p>.*</p>', '<p>Filiolo me auctum scito <date when="-0065">L. Iulio Caesare, C. Marcio Figulo '
                              'consulibus</date>, <date>pridie Kal. Febr.</date></p>', _NUMERI)
_DIES_WORK = _COMMENTARIUS_WORK._replace(
    chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={16: '01-29'},
    expansions={5: 'Lūciō', 10: 'Gāiō', 17: 'Kalendās', 19: 'Februāriās'})


def test_a_date_with_a_when_gets_a_date_row_over_its_words_with_the_when_as_the_edition_writes_it(monkeypatch,
                                                                                                   tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_DIES, tmp_path, _DIES_WORK)
    process_work.validate_csv_files(_DIES, tmp_path, _DIES_WORK)

    assert pd.read_csv(tmp_path / "work_content_supplementary.csv", dtype=str).drop(
        columns="workId").values.tolist() == [["DATE", "0", "5", "14", "-0065"]]


def _process_numeri_with(monkeypatch, output_dir, paragraphs: str, work, morpheus_answers=None):
    _morpheus(monkeypatch, morpheus_answers or {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(re.sub(r'<p>.*</p>', paragraphs, _NUMERI), output_dir, work)


def _roman_days(output_dir) -> list:
    return pd.read_csv(output_dir / "work_content_roman_days.csv", dtype=str, keep_default_na=False).drop(
        columns="workId").values.tolist()


def _day(first: int, last: int, position: int, reference: str, reference_month: int | None, offset: int,
         month: int | None, day_of_the_month: int | None, is_approximate: bool = False,
         is_an_alternative: bool = False) -> list:
    """Returns a row of work_content_roman_days.csv as pandas reads it in text, without its workId"""
    return ['' if value is None else str(value) for value in (
        first, last, position, reference, reference_month, offset, month, day_of_the_month, is_approximate,
        is_an_alternative)]


_CAESARIS_DIES = ('<p>is dies erat a. d. V. Kal. Apr. L. Pisone, A. Gabinio consulibus.</p>'
                  '<p>si quid vellent, ad Id. April. reverterentur.</p>'
                  '<p>ipse pridie Kal. Ianuarias proficiscitur.</p>')
_CAESARIS_DIES_WORK = _COMMENTARIUS_WORK._replace(
    period_ends_the_sentence_by_idx_of_the_numeral_before_it={8: False},
    is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={28: True},
    expansions={4: 'ante', 6: 'diem', 8: 'quīntum', 10: 'Kalendās', 12: 'Aprīlēs', 14: 'Lūciō', 18: 'Aulō',
                28: 'Īdūs', 30: 'Aprīlēs', 36: 'Kalendās'})
_ACTIUM = '<p>Leucadem venimus a. d. <date>viii Id. Nov.</date>, a. d. vii Actium.</p>'
_ACTIUM_WORK = _COMMENTARIUS_WORK._replace(
    is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={8: True},
    expansions={3: 'ante', 5: 'diem', 8: 'Īdūs', 10: 'Novembrēs', 13: 'ante', 15: 'diem'})
_EXERCITUS_LUSTRATUS = '<p>Venit a. d. VII Kalendas Septembris. A. d. III exercitum lustravit.</p>'
_EXERCITUS_LUSTRATUS_WORK = _COMMENTARIUS_WORK._replace(
    idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={10: 2},
    expansions={2: 'ante', 4: 'diem', 10: 'Ante', 12: 'diem'})
_NONAE_AUT_NONIS = '<p>cohortes nonae legionis et Nonis castris in regionem.</p>'
_DIES_INTERCALARIS = '<p>Venit a. d. VI Kal. Mart.</p>'
_DIES_INTERCALARIS_WORK = _COMMENTARIUS_WORK._replace(
    is_a_numeral_by_idx_of_the_token_that_could_be_a_word={6: True},
    expansions={2: 'ante', 4: 'diem', 7: 'Kalendās', 9: 'Mārtiās'})
_NONARUM_TUTELA = '<p>Nonarum tutela deo caret.</p>'
_QUINTILIS = '<p>Venit a. d. <date>x K. Quintilis</date> abit.</p>'
_QUINTILIS_WORK = _COMMENTARIUS_WORK._replace(expansions={2: 'ante', 4: 'diem', 7: 'Kalendās'})
_AS_SEPT = '<p>Venit pr. K. Sext. a. d. iii AS Sept. abit.</p>'
_AS_SEPT_WORK = _COMMENTARIUS_WORK._replace(
    expansions={2: 'prīdiē', 4: 'Kalendās', 6: 'Sextīlēs', 8: 'ante', 10: 'diem', 14: 'Septembrēs'})
_IDUSQUE_ET_NONISQUE = '<p>Venit Idusque Martias et nonisque abit.</p>'
_HOSTS_OF_IDUSQUE_AND_NONISQUE = {word: _entry(host, host) for word, host in (
    ("Idusque", "idus"), ("idusque", "idus"), ("nonisque", "nonis"), ("Nonisque", "nonis"))}


@pytest.mark.parametrize("paragraphs, work, days", [
    (_CAESARIS_DIES, _CAESARIS_DIES_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={35: '12-29'}),
     [_day(4, 13, 0, 'kalends', 4, -4, 3, 28), _day(28, 31, 0, 'ides', 4, 0, 4, 13),
      _day(35, 38, 0, 'kalends', 1, -1, 12, 29)]),
    (_CAESARIS_DIES, _CAESARIS_DIES_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={35: None}),
     [_day(4, 13, 0, 'kalends', 4, -4, 3, 28), _day(28, 31, 0, 'ides', 4, 0, 4, 13),
      _day(35, 38, 0, 'kalends', 1, -1, 12, None)]),
    ('<p>haec scripsi a. d. <date>xvi K. Februarias</date> ante lucem;</p>', _COMMENTARIUS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={3: '01-15'},
        expansions={3: 'ante', 5: 'diem', 8: 'Kalendās'}),
     [_day(3, 10, 0, 'kalends', 2, -15, 1, 15)]),
    ('<p>A. d. xviii K. Mai. venit.</p>', _COMMENTARIUS_WORK._replace(
        expansions={1: 'Ante', 3: 'diem', 6: 'Kalendās', 8: 'Majās'}),
     [_day(1, 9, 0, 'kalends', 5, -17, 4, 14)]),
    ('<p>Venit a. d. quintum Terminalia.</p>', _COMMENTARIUS_WORK._replace(expansions={2: 'ante', 4: 'diem'}),
     [_day(2, 7, 0, 'terminalia', 2, -4, 2, 19)]),
    ('<p>Capua profectus sum Formias a. d. <date>iii Kal.</date> eo die.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={5: None},
        expansions={5: 'ante', 7: 'diem', 10: 'Kalendās'}),
     [_day(5, 11, 0, 'kalends', None, -2, None, None)]),
    ('<p>in ante diem quartum et tertium et pridie idus Novembres supplicatio fuit.</p>', _COMMENTARIUS_WORK,
     [_day(2, 10, 0, 'ides', 11, -3, 11, 10), _day(2, 10, 1, 'ides', 11, -2, 11, 11),
      _day(2, 10, 2, 'ides', 11, -1, 11, 12)]),
    ('<p>in ante diem octavum et septimum kal.</p><p>Octobres comitiis dicta dies.</p>', _COMMENTARIUS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: '09-23 09-24'},
        expansions={7: 'kalendās'}),
     [_day(2, 9, 0, 'kalends', 10, -7, 9, 23), _day(2, 9, 1, 'kalends', 10, -6, 9, 24)]),
    ('<p>pertulere deam pr.</p><p>non. Apr., isque dies festus fuit.</p>', _COMMENTARIUS_WORK._replace(
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={5: True},
        expansions={3: 'prīdiē', 5: 'nōnās', 7: 'Aprīlēs'}),
     [_day(3, 8, 0, 'nones', 4, -1, 4, 4)]),
    ('<p>a. d. quintum decimum kal. Sextiles, ante diem quintum decimum kalendas Octobres.</p>',
     _COMMENTARIUS_WORK._replace(
         chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={11: '09-16'},
         expansions={1: 'ante', 3: 'diem', 7: 'kalendās'}),
     [_day(1, 9, 0, 'kalends', 8, -14, 7, 18), _day(11, 16, 0, 'kalends', 10, -14, 9, 16)]),
    ('<p>ante diem <num n="5">v</num> Kalend. intercalaris et pridie Kalend. intercalaris; mense intercalario pridie '
     'Kal. Martias.</p>', _COMMENTARIUS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={1: '02-20', 8: '02-23', 15: '13-27'},
        expansions={4: 'Kalendās', 9: 'Kalendās', 16: 'Kalendās'}),
     [_day(1, 6, 0, 'kalends', 13, -4, 2, 20), _day(8, 11, 0, 'kalends', 13, -1, 2, 23),
      _day(15, 18, 0, 'kalends', 3, -1, 13, 27)]),
    (_ACTIUM, _ACTIUM_WORK._replace(
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={13: 3}),
     [_day(3, 11, 0, 'ides', 11, -7, 11, 6), _day(13, 17, 0, 'ides', 11, -6, 11, 7)]),
    ('<p>Venit <date>iiiii Non. vesperi</date> et pridie Compitalia memento.</p>', _COMMENTARIUS_WORK._replace(
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={3: True},
        idx_of_the_month_by_idx_of_the_day_s_first_token={2: None}, expansions={3: 'Nōnās'}),
     [_day(2, 4, 0, 'nones', None, -4, None, 3), _day(7, 8, 0, 'compitalia', None, -1, None, None)]),
    ('<p>ne ante diem tertium ducatur.</p>', _COMMENTARIUS_WORK, []),
    ('<p>a. d. vi circiter Idus Maias venit, cum seminatur circa Idus Ianuarias.</p>', _COMMENTARIUS_WORK._replace(
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={5: True}, expansions={1: 'ante', 3: 'diem'}),
     [_day(1, 8, 0, 'ides', 5, -5, 5, 10, True), _day(14, 15, 0, 'ides', 1, 0, 1, 13, True)]),
    ('<p>sub Kal. Iul. venit.</p>', _COMMENTARIUS_WORK._replace(expansions={2: 'Kalendās', 4: 'Jūliās'}),
     [_day(2, 5, 0, 'kalends', 7, 0, 7, 1, is_approximate=True)]),
    ('<p>Sub Kalendarum diem venit.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={2: None}),
     [_day(2, 2, 0, 'kalends', None, 0, None, 1, is_approximate=True)]),
    ('<p>cohortes xii sub Kalendas Septembres.</p>', _COMMENTARIUS_WORK,
     [_day(4, 5, 0, 'kalends', 9, 0, 9, 1, is_approximate=True)]),
    ('<p>sub die XII Kalendarum Augustarum.</p>', _COMMENTARIUS_WORK,
     [_day(3, 5, 0, 'kalends', 8, -11, 7, 21)]),
    (_EXERCITUS_LUSTRATUS, _EXERCITUS_LUSTRATUS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: '08-24'}),
     [_day(2, 8, 0, 'kalends', 9, -6, 8, 24), _day(10, 14, 0, 'kalends', 9, -2, 8, 28)]),
    (_EXERCITUS_LUSTRATUS, _EXERCITUS_LUSTRATUS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: '08-26'}),
     [_day(2, 8, 0, 'kalends', 9, -6, 8, 26), _day(10, 14, 0, 'kalends', 9, -2, 8, 30)]),
    (_EXERCITUS_LUSTRATUS, _EXERCITUS_LUSTRATUS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: None}),
     [_day(2, 8, 0, 'kalends', 9, -6, 8, None), _day(10, 14, 0, 'kalends', 9, -2, 8, None)]),
    ('<p>ego enim iiii Kal. Axio dederam, tibi iii, Quinto quo die venissem, id est v Kal.</p>',
     _COMMENTARIUS_WORK._replace(
         is_a_numeral_by_idx_of_the_token_that_could_be_a_word={19: True},
         idx_of_the_month_by_idx_of_the_day_s_first_token={3: None, 19: None},
         idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={10: 3},
         expansions={4: 'Kalendās', 20: 'Kalendās'}),
     [_day(3, 5, 0, 'kalends', None, -3, None, None), _day(10, 10, 0, 'kalends', None, -2, None, None),
      _day(19, 21, 0, 'kalends', None, -4, None, None)]),
    ('<p>quod a. d. viii K. Aprilis venit, a. d. vii Capuae, a. d. vi Sinuessae.</p>', _COMMENTARIUS_WORK._replace(
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={23: True},
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={12: 2, 19: 2},
        expansions={2: 'ante', 4: 'diem', 7: 'Kalendās', 12: 'ante', 14: 'diem', 19: 'ante', 21: 'diem'}),
     [_day(2, 9, 0, 'kalends', 4, -7, 3, 25), _day(12, 16, 0, 'kalends', 4, -6, 3, 26),
      _day(19, 23, 0, 'kalends', 4, -5, 3, 27)]),
    ('<p>Venit <date>xiiii K. Dec.</date> et a. d. decimum et tertium Kal. Mart.</p>', _COMMENTARIUS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: None, 8: '02-17'},
        expansions={3: 'Kalendās', 5: 'Decembrēs', 8: 'ante', 10: 'diem', 15: 'Kalendās', 17: 'Mārtiās'}),
     [_day(2, 6, 0, 'kalends', 12, -13, 11, None), _day(8, 18, 0, 'kalends', 3, -12, 2, 17)]),
    (_NONAE_AUT_NONIS, _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={2: False, 5: False}), []),
    (_NONAE_AUT_NONIS, _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={2: True, 5: True},
        idx_of_the_month_by_idx_of_the_day_s_first_token={2: None, 5: None}),
     [_day(2, 2, 0, 'nones', None, 0, None, None), _day(5, 5, 0, 'nones', None, 0, None, None)]),
    ('<p>Venturis tertia Nonis et venturas praecedit sexta Kalendas, ubi tertius Idus et intra, puto, septimas '
     'Kalendas.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={2: None, 7: None, 12: None, 19: None},
        first_idxs_of_days_whose_count_is_checked_against_the_text=[2, 7]),
     [_day(2, 3, 0, 'nones', None, -2, None, None), _day(7, 8, 0, 'kalends', None, -5, None, None),
      _day(12, 12, 0, 'ides', None, 0, None, None), _day(19, 19, 0, 'kalends', None, 0, None, 1)]),
    ('<p>Venit Nonis Mais et Martias Kalendas et postridie idus Quinctiles.</p>', _COMMENTARIUS_WORK,
     [_day(2, 3, 0, 'nones', 5, 0, 5, 7), _day(5, 6, 0, 'kalends', 3, 0, 3, 1),
      _day(8, 10, 0, 'ides', 7, 1, 7, 16)]),
    ('<p>ita secundum Kalendas Ianuarias, ad te quinto Kal. Sextil. scribam.</p>', _COMMENTARIUS_WORK._replace(
        first_idxs_of_days_whose_count_is_checked_against_the_text=[8],
        expansions={9: 'Kalendās', 11: 'Sextīlēs'}),
     [_day(3, 4, 0, 'kalends', 1, 0, 1, 1), _day(8, 12, 0, 'kalends', 8, -4, 7, 28)]),
    ('<head>Abit pridie</head><p>Kalendas Martias venit.</p>', _COMMENTARIUS_WORK,
     [_day(3, 4, 0, 'kalends', 3, 0, 3, 1)]),
    ('<head>Abit circiter</head><p>Kalendas Martias venit.</p>', _COMMENTARIUS_WORK,
     [_day(3, 4, 0, 'kalends', 3, 0, 3, 1)]),
    ('<p>pridie Parilia et pridie Quinquatrus et postridie ludos Apollinaris venit.</p>', _COMMENTARIUS_WORK,
     [_day(1, 2, 0, 'parilia', 4, -1, 4, 20), _day(4, 5, 0, 'quinquatrus', 3, -1, 3, 18),
      _day(7, 9, 0, 'ludi apollinares', None, 1, None, None)]),
    *((_DIES_INTERCALARIS, _DIES_INTERCALARIS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: choice}),
       [_day(2, 10, 0, 'kalends', 3, -5, month, day_of_the_month)])
      for choice, month, day_of_the_month in (('02-24', 2, 24), ('02-25', 2, 25), ('13-23', 13, 23),
                                              (None, None, None))),
    ('<p>Venit Nonarum Aprilium die, <date>Nonarum Aprilium</date> abit, III nonarum Februariarum redit.</p>',
     _COMMENTARIUS_WORK,
     [_day(2, 3, 0, 'nones', 4, 0, 4, 5), _day(6, 7, 0, 'nones', 4, 0, 4, 5), _day(10, 12, 0, 'nones', 2, -2, 2, 3)]),
    (_NONARUM_TUTELA, _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={1: True},
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: None}),
     [_day(1, 1, 0, 'nones', None, 0, None, None)]),
    (_NONARUM_TUTELA, _COMMENTARIUS_WORK._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={1: False}),
     []),
    (_QUINTILIS, _QUINTILIS_WORK._replace(
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={6: True},
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: '06-21'}),
     [_day(2, 9, 0, 'kalends', 7, -9, 6, 21)]),
    ('<p>Haec diem octavum iduum Novembrium gesta sunt, et in diem tertium mansit.</p>', _COMMENTARIUS_WORK,
     [_day(2, 5, 0, 'ides', 11, -7, 11, 6)]),
    ('<p>Leucadem venimus a. d. viii Id. Nov., a. d. vii, Kalendis Decembribus abimus.</p>', _ACTIUM_WORK._replace(
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={13: 3}),
     [_day(3, 11, 0, 'ides', 11, -7, 11, 6), _day(13, 17, 0, 'ides', 11, -6, 11, 7),
      _day(19, 20, 0, 'kalends', 12, 0, 12, 1)]),
    ('<p>Idus quoque Martiae consolentur.</p>', _COMMENTARIUS_WORK, [_day(1, 3, 0, 'ides', 3, 0, 3, 15)]),
    ('<p>Venit Kalendis ipsis Novembribus et Nonarum illarum Decembrium memor.</p>', _COMMENTARIUS_WORK,
     [_day(2, 4, 0, 'kalends', 11, 0, 11, 1), _day(6, 8, 0, 'nones', 12, 0, 12, 5)]),
    ('<p>Seritur xv kal. vero April. et ante.</p>', _COMMENTARIUS_WORK._replace(
        expansions={3: 'kalendās', 6: 'Aprīlēs'}),
     [_day(2, 7, 0, 'kalends', 4, -14, 3, 18)]),
    ('<p>Proscindi debent post Idus mensis Aprilis, cum nonae redeunt Decembres.</p>', _COMMENTARIUS_WORK,
     [_day(4, 6, 0, 'ides', 4, 0, 4, 13), _day(9, 11, 0, 'nones', 12, 0, 12, 5)]),
    ('<p>Venit ad Idus, Martias abit.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={3: None}), [_day(3, 3, 0, 'ides', None, 0, None, None)]),
    ('<p>Venit in posterum diem Nonarum Novembrium.</p>', _COMMENTARIUS_WORK,
     [_day(3, 6, 0, 'nones', 11, 1, 11, 6)]),
    ('<p>pridie autem Kalendas Ianuarias honorem petenti dedit.</p>', _COMMENTARIUS_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={1: '12-31'}),
     [_day(1, 4, 0, 'kalends', 1, -1, 12, 31)]),
    ('<p>postridie vero circiter Idus Martias venit.</p>', _COMMENTARIUS_WORK,
     [_day(1, 5, 0, 'ides', 3, 1, 3, 16, True)]),
    ('<p>inscriptum III. et pridie kalendas Ianuarias foras cenat.</p>', _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={2: False},
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: '12-30 12-31'}),
     [_day(2, 7, 0, 'kalends', 1, -2, 12, 30), _day(2, 7, 1, 'kalends', 1, -1, 12, 31)]),
    ('<p>A. d. pridie nonas Martias, cum exortus a. d. pr. non. Ianuarias.</p>', _COMMENTARIUS_WORK._replace(
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={17: True},
        expansions={1: 'Ante', 3: 'diem', 11: 'ante', 13: 'diem', 15: 'prīdiē', 17: 'nōnās'}),
     [_day(1, 7, 0, 'nones', 3, -1, 3, 6), _day(11, 19, 0, 'nones', 1, -1, 1, 4)]),
    ('<p>consul tertium iam Kalendis Ianuariis, tertium consule idibus Iuniis.</p>', _COMMENTARIUS_WORK,
     [_day(4, 5, 0, 'kalends', 1, 0, 1, 1), _day(9, 10, 0, 'ides', 6, 0, 6, 13)]),
    ('<p>ut ad te pridie scripseram, Nonis Martiis constitueram, pridie Idus et Kalendis Iuniis.</p>',
     _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={11: None}),
     [_day(7, 8, 0, 'nones', 3, 0, 3, 7), _day(11, 12, 0, 'ides', None, -1, None, None),
      _day(14, 15, 0, 'kalends', 6, 0, 6, 1)]),
    ('<p>Venit postridie Idus Martias et pridie Nonas Apriles, abit pridie Idus Iunias. Kalendas Iulias manet.</p>',
     _COMMENTARIUS_WORK,
     [_day(2, 4, 0, 'ides', 3, 1, 3, 16), _day(6, 8, 0, 'nones', 4, -1, 4, 4), _day(11, 13, 0, 'ides', 6, -1, 6, 12),
      _day(15, 16, 0, 'kalends', 7, 0, 7, 1)]),
], ids=["Caesar's three days, with the Republican day of the one of two",
        "Caesar's three days, one of them undetermined",
        "ante diem inside its day and outside its date", "a day of the Julian calendar alone", "a fixed festival",
        "a day without its month", "three days of one reference", "two days of one reference across two paragraphs",
        "prīdiē across two paragraphs", "two words of one ordinal", "the intercalary month, before and in the day",
        "a count with the reference of the day before it", "a time of day in a date, and a movable festival",
        "ante diem and a count with no reference, in words", "circiter inside a day and circa before one",
        "sub before an abbreviated day", "sub before the Kalends without a month",
        "a count of cohorts before sub and a day", "sub die before an exact day",
        "a linked count in the Republican calendar", "a linked count in the Julian calendar",
        "a linked count after an undetermined day", "a numeral with the reference of a day without its month",
        "two counts with the reference of one day", "a date over the whole day, and an ordinal of three words",
        "the ordinal nonus by the configuration", "the Nones by the configuration",
        "the feminine and the other forms of an ordinal without ante diem",
        "a contracted month, a month before its day word, and postrīdiē",
        "secundum before a day word, and an ordinal in -ō", "prīdiē in the sentence before a day",
        "circiter in the sentence before a day", "two fixed festivals and a movable one of two words",
        "a leap year's first day by the configuration", "a leap year's second day by the configuration",
        "the intercalary month's day by the configuration", "a leap year's day undetermined",
        "the Nones in the genitive, under a date and after a count", "a lone Nonarum, the Nones by the configuration",
        "a lone Nonarum, the ordinal by the configuration", "a classed numeral inside its date",
        "diem without ante before a count and its reference, and in diem with no reference",
        "a linked count with a day word after its punctuation",
        "a particle between a day word and its month", "ipse and ille between a day word and its month",
        "a particle between a count's day word and its month", "mensis and redeunt between a day word and its month",
        "a punctuation mark between a day word and a month", "posterum diem before the Nones",
        "a particle between prīdiē and its day word", "a particle and circiter between postrīdiē and its day word",
        "a numeral and prīdiē with one reference", "ante diem before prīdiē",
        "an ordinal of another thing before a day", "prīdiē and a day in the ablative after it",
        "two counted days joined by et, and a day in the sentence after a counted one"])
def test_each_roman_day_gets_a_row_for_each_of_its_days_with_the_parts_that_its_results_share(
        monkeypatch, tmp_path, paragraphs, work, days):
    _process_numeri_with(monkeypatch, tmp_path, paragraphs, work)

    assert _roman_days(tmp_path) == days


def test_a_date_with_a_when_over_a_day_gets_its_date_row_and_the_day_s_row_over_the_same_words(monkeypatch,
                                                                                                tmp_path):
    work = _COMMENTARIUS_WORK._replace(is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={3: True},
                                       expansions={3: 'Īdibus', 5: 'Mārtiīs'})

    _process_numeri_with(monkeypatch, tmp_path, '<p>Occisus est <date when="-0044">Id. Mart.</date></p>', work)

    assert (pd.read_csv(tmp_path / "work_content_supplementary.csv", dtype=str).drop(columns="workId").values.tolist(),
            _roman_days(tmp_path)) == ([["DATE", "0", "3", "6", "-0044"]], [_day(3, 6, 0, 'ides', 3, 0, 3, 15)])


def test_a_day_word_with_an_enclitic_is_read_by_its_host_over_the_whole_token(monkeypatch, tmp_path):
    work = _COMMENTARIUS_WORK._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={5: True},
                                       idx_of_the_month_by_idx_of_the_day_s_first_token={5: None})

    _process_numeri_with(monkeypatch, tmp_path, _IDUSQUE_ET_NONISQUE, work, _HOSTS_OF_IDUSQUE_AND_NONISQUE)

    assert _roman_days(tmp_path) == [_day(2, 3, 0, 'ides', 3, 0, 3, 15), _day(5, 5, 0, 'nones', None, 0, None, None)]


_PROVINCIA = ('<p>Ianuario, Februario provinciam non habebit: Kalendis ei denique Martiis nascetur repente '
              'provincia.</p>')
_INTER_KALENDAS_ET_IDUS = '<p>inter Kalendas et Idus Septembris aratur.</p>'
_MARTI_NONIS = '<p>Una nota est Marti Nonis.</p>'
_PRIDIE_KALENDAS = '<p>pridie Kalendas ei denique Ianuarias.</p>'
_REPUBLICAN_DECEMBER_WORK = _COMMENTARIUS_WORK._replace(
    chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={1: '12-29'})
_NONIS_AND_A_COUNT = '<p>Nonis adfui, a. d. III discessi.</p>'
_COUNT_FROM_NONIS = _COMMENTARIUS_WORK._replace(
    idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={4: 1}, expansions={4: 'ante', 6: 'diem'})
_NONAE_HODIE = '<p>Nonae sunt hodie Sextiles.</p>'
_IDIBUS_AUGUSTI = '<p>Idibus Augusti mensis, ut ipsa vocat.</p>'
_IDIBUS_ET_MARTIIS = '<p>Idibus venit. Martiis abiit.</p>'
_KALENDAE_SEPTEMBRES = '<p>Venit a. d. VII Kalendas ei denique Septembris. A. d. III exercitum lustravit.</p>'
_KALENDAE_SEPTEMBRES_WORK = _COMMENTARIUS_WORK._replace(
    idx_of_the_month_by_idx_of_the_day_s_first_token={2: 10},
    idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={12: 2},
    expansions={2: 'ante', 4: 'diem', 12: 'Ante', 14: 'diem'})


@pytest.mark.parametrize("paragraphs, work, days", [
    (_PROVINCIA, _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={8: 11}),
     [_day(8, 8, 0, 'kalends', 3, 0, 3, 1)]),
    ('<p>Ab idibus tamen mensis Aprilis usque in idus Iunias viride pabulum recte secatur.</p>',
     _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={2: 5}),
     [_day(2, 2, 0, 'ides', 4, 0, 4, 13), _day(8, 9, 0, 'ides', 6, 0, 6, 13)]),
    (_NONAE_HODIE, _COMMENTARIUS_WORK._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={1: True},
                                              idx_of_the_month_by_idx_of_the_day_s_first_token={1: 4}),
     [_day(1, 1, 0, 'nones', 8, 0, 8, 5)]),
    ('<p>Martiis caelebs</p><p>quid agam kalendis, quid velint flores.</p>',
     _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={5: 1}),
     [_day(5, 5, 0, 'kalends', 3, 0, 3, 1)]),
    ('<p>Octobres olim genitus Maro dedicat idus.</p>',
     _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={6: 1}),
     [_day(6, 6, 0, 'ides', 10, 0, 10, 15)]),
    (_INTER_KALENDAS_ET_IDUS, _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={2: 5}),
     [_day(2, 2, 0, 'kalends', 9, 0, 9, 1), _day(4, 5, 0, 'ides', 9, 0, 9, 13)]),
    ('<p>inter nonas et idus Mart.</p>', _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={2: True},
        idx_of_the_month_by_idx_of_the_day_s_first_token={2: 5}, expansions={5: 'Mārtiās'}),
     [_day(2, 2, 0, 'nones', 3, 0, 3, 7), _day(4, 6, 0, 'ides', 3, 0, 3, 15)]),
    ('<p>intra kalendas et idus Ianuarii mensis.</p>',
     _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={2: 5, 4: 5}),
     [_day(2, 2, 0, 'kalends', 1, 0, 1, 1), _day(4, 4, 0, 'ides', 1, 0, 1, 13)]),
    (_IDIBUS_AUGUSTI, _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={1: 2}),
     [_day(1, 1, 0, 'ides', 8, 0, 8, 13)]),
    ('<p><date>Nonis</date> Decembri tantum.</p>',
     _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={1: 2}),
     [_day(1, 1, 0, 'nones', 12, 0, 12, 5)]),
    ('<p>Idibus Aug. mensis.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: 2}, expansions={2: 'Augustī'}),
     [_day(1, 1, 0, 'ides', 8, 0, 8, 13)]),
    (_KALENDAE_SEPTEMBRES, _KALENDAE_SEPTEMBRES_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: '08-24'}),
     [_day(2, 7, 0, 'kalends', 9, -6, 8, 24), _day(12, 16, 0, 'kalends', 9, -2, 8, 28)]),
    (_IDIBUS_ET_MARTIIS, _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={1: None}),
     [_day(1, 1, 0, 'ides', None, 0, None, None)]),
    ('<p>non ultra Martias Idus proferretur.</p><p>pridie autem easdem Idus auem persecutae.</p>',
     _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={7: 3}),
     [_day(3, 4, 0, 'ides', 3, 0, 3, 15), _day(7, 10, 0, 'ides', 3, -1, 3, 14)]),
    ('<p>Quintum iduum Augustarum accepit. tertium iduum earundem statuit.</p>',
     _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={6: 3},
                                 first_idxs_of_days_whose_count_is_checked_against_the_text=[1, 6]),
     [_day(1, 3, 0, 'ides', 8, -4, 8, 9), _day(6, 7, 0, 'ides', 8, -2, 8, 11)]),
    ('<p>Nonis castris venit, pridie Compitalia abiit, Kalendis Martiis rediit.</p>', _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={1: False}),
     [_day(5, 6, 0, 'compitalia', None, -1, None, None), _day(9, 10, 0, 'kalends', 3, 0, 3, 1)]),
    ('<p>Idibus Mai. adfuit.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: None}, expansions={2: 'Maio'}),
     [_day(1, 1, 0, 'ides', None, 0, None, None)]),
    ('<p>Venit Idibus nempe Martiis.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={2: 4}), [_day(2, 2, 0, 'ides', 3, 0, 3, 15)]),
    (_MARTI_NONIS, _COMMENTARIUS_WORK._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={5: True},
                                              idx_of_the_month_by_idx_of_the_day_s_first_token={5: 4}),
     [_day(5, 5, 0, 'nones', 3, 0, 3, 7)]),
    (_PRIDIE_KALENDAS, _REPUBLICAN_DECEMBER_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={1: 5}),
     [_day(1, 2, 0, 'kalends', 1, -1, 12, 29)]),
    (_NONIS_AND_A_COUNT, _COUNT_FROM_NONIS._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={1: True},
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: None}),
     [_day(1, 1, 0, 'nones', None, 0, None, None), _day(4, 8, 0, 'nones', None, -2, None, None)]),
    ('<p>Idibus Mai. mense.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: 2}, expansions={2: 'Maiō'}),
     [_day(1, 1, 0, 'ides', 5, 0, 5, 15)]),
    ('<p>Idibus Mai. mense.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: 2}, expansions={2: 'Mājō'}),
     [_day(1, 1, 0, 'ides', 5, 0, 5, 15)]),
    ('<p>Idibus Mai. venit.</p>', _COMMENTARIUS_WORK._replace(expansions={2: 'Maiīs'}),
     [_day(1, 3, 0, 'ides', 5, 0, 5, 15)]),
    ('<p>Ludos indixit in ante diem octavum et septimum Kalendas proximi mensis Octobris.</p>',
     _COMMENTARIUS_WORK._replace(
         idx_of_the_month_by_idx_of_the_day_s_first_token={4: 12},
         chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={4: '09-23 09-24'}),
     [_day(4, 9, 0, 'kalends', 10, -7, 9, 23), _day(4, 9, 1, 'kalends', 10, -6, 9, 24)]),
    *((f'<p>Idibus venit mense {singular}.</p>',
       _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={1: 4}),
       [_day(1, 1, 0, 'ides', month, 0, month, day_of_the_month)])
      for singular, month, day_of_the_month in (
          ('Martius', 3, 15), ('Iunii', 6, 13), ('Iuni', 6, 13), ('Maio', 5, 15), ('Ianuarium', 1, 13),
          ('Aprili', 4, 13), ('Sextilem', 8, 13), ('Septembre', 9, 13), ('December', 12, 13))),
], ids=["a month after two words among three months", "the month of the first of two Ides",
        "the Nones by hand before the month", "a month in the paragraph before", "four words after the month",
        "a month that another day takes", "the token of an abbreviated month that another day takes",
        "one genitive singular for two days", "the genitive of Augustus", "the Nones under a date and Decembri",
        "a singular by its expansion", "the linked month before the calendars and the linked count",
        "a day whose text names no month", "the month of the same Ides in the sentence before",
        "the month of the same Ides after a count", "the ordinal and a movable festival", "Mai for the name",
        "a month across nempe", "the month before a lone Nonis", "a calendar choice with a month by hand",
        "a count linked to the Nones by hand", "May with i", "May with j",
        "a plural expansion in vowel letters", "one month entry for two counts of the same phrase",
        "-us", "-ii", "-i", "-o", "-um", "-i of the third declension", "-em", "-e", "-er"])
def test_a_month_by_hand_belongs_to_the_day_without_extending_the_day_s_span(
        monkeypatch, tmp_path, paragraphs, work, days):
    _process_numeri_with(monkeypatch, tmp_path, paragraphs, work)

    assert _roman_days(tmp_path) == days


def test_the_three_ides_in_one_sentence_take_three_months_and_the_two_in_the_next_none(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="67">'
                   '<l n="1">Maiae Mercurium creastis Idus,</l>'
                   '<l n="2">Augustis redit Idibus Diana,</l>'
                   '<l n="3">Octobres Maro consecravit Idus.</l>'
                   '<l n="4">Idus saepe colas et has et illas,</l>'
                   '<l n="5">Qui magni celebras Maronis Idus.</l></div>')
    work = _CARMEN_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={
        3: 0, 7: 5, 13: 10, 15: None, 27: None})

    process_work.process_verse(xml, tmp_path, work)

    assert _roman_days(tmp_path) == [_day(3, 3, 0, 'ides', 5, 0, 5, 15), _day(7, 7, 0, 'ides', 8, 0, 8, 13),
                                     _day(13, 13, 0, 'ides', 10, 0, 10, 15),
                                     _day(15, 15, 0, 'ides', None, 0, None, None),
                                     _day(27, 27, 0, 'ides', None, 0, None, None)]


@pytest.mark.parametrize("paragraphs, work, days", [
    ('<p>QUO MENSE QUOTAE NONAE VEL IDUS SINT.</p>', _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={4: True},
        idx_of_the_month_by_idx_of_the_day_s_first_token={4: None, 6: None}),
     [_day(4, 4, 0, 'nones', None, 0, None, None), _day(6, 6, 0, 'ides', None, 0, None, None)]),
    ('<p>erat spatium dierum fere xxx ante Kalendas Decembris.</p>', _COMMENTARIUS_WORK,
     [_day(7, 8, 0, 'kalends', 12, 0, 12, 1)]),
    ('<p>die tertio. Ante Idus Martias.</p>', _COMMENTARIUS_WORK, [_day(5, 6, 0, 'ides', 3, 0, 3, 15)]),
    ('<p>dictis a Marte Kalendis.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={4: None}), [_day(4, 4, 0, 'kalends', None, 0, None, 1)]),
], ids=["two references without a count", "a duration before the Kalends", "an earlier sentence",
        "a month by periphrasis"])
def test_a_reference_without_a_count_keeps_its_own_day(monkeypatch, tmp_path, paragraphs, work, days):
    _process_numeri_with(monkeypatch, tmp_path, paragraphs, work)

    assert _roman_days(tmp_path) == days


def _several_results(words: str, idx: int, choices: str, not_a_choice: str = "") -> str:
    return (f" 1.1.1: the day {words!r} (idx {idx}) has several results in the calendars of its time, {choices}, so "
            f"chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results needs one of them, or None where "
            f"its context settles none{not_a_choice}")


def _no_reference_day(words: str, idx: int) -> str:
    return (f" 1.1.1: {words!r} (idx {idx}) is ante diem and a count with no reference day after it, so "
            f"idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token needs the idx of the first "
            f"token of the day before it, for that day's reference")


def _a_link_of(words: str, idx: int) -> str:
    return (f" 1.1.1: idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token links {words!r} "
            f"(idx {idx})")


def _nones_or_ordinal(word: str, idx: int, not_a_class: str = "") -> str:
    return (f" 1.1.1: '{word}' (idx {idx}) could be the Nones or the ordinal nonus, so "
            f"is_a_day_by_idx_of_the_token_that_could_be_an_ordinal needs True for the Nones or False for the ordinal"
            f"{not_a_class}")


def _month_by_hand(words: str, idx: int, months: str, invalid_link: str = "", reference: str = "1.1.1") -> str:
    return (f" {reference}: the day {words!r} (idx {idx}) has no month in its words, and its sentence has {months}, so "
            f"idx_of_the_month_by_idx_of_the_day_s_first_token needs the idx of its month, or None where the text "
            f"names none{invalid_link}")


def _stale_month_link(idx: int) -> str:
    return (f": the configuration's idx_of_the_month_by_idx_of_the_day_s_first_token has idx {idx!r}, which isn't "
            f"the first token of a day that needs a month by hand")


@pytest.mark.parametrize("paragraphs, work, problems", [
    (_MARTI_NONIS, _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={5: 4}),
     [_nones_or_ordinal('Nonis', 5)]),
    (_MARTI_NONIS, _COMMENTARIUS_WORK._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={5: 0},
                                              idx_of_the_month_by_idx_of_the_day_s_first_token={5: 4, 3: 4}),
     [_nones_or_ordinal('Nonis', 5, ", not 0"), _stale_month_link(3)]),
    (_MARTI_NONIS, _COMMENTARIUS_WORK._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={5: 1},
                                              idx_of_the_month_by_idx_of_the_day_s_first_token={5: 4}),
     [_nones_or_ordinal('Nonis', 5, ", not 1")]),
    (_MARTI_NONIS, _COMMENTARIUS_WORK._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={5: 'False'},
                                              idx_of_the_month_by_idx_of_the_day_s_first_token={5: 4}),
     [_nones_or_ordinal('Nonis', 5, ", not 'False'")]),
    (_PRIDIE_KALENDAS, _REPUBLICAN_DECEMBER_WORK, [_month_by_hand('pridie Kalendas', 1, "'Ianuarias' (idx 5)")]),
    (_PRIDIE_KALENDAS, _REPUBLICAN_DECEMBER_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={1: 3}),
     [_month_by_hand('pridie Kalendas', 1, "'Ianuarias' (idx 5)", ", not 3")]),
    (_PRIDIE_KALENDAS, _REPUBLICAN_DECEMBER_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={1: None}),
     [": the configuration's chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results has idx 1, which "
      "isn't the first token of a day with several results"]),
    (_NONIS_AND_A_COUNT, _COUNT_FROM_NONIS, [_nones_or_ordinal('Nonis', 1)]),
    ('<p>a. d. IV adfui, a. d. III discessi.</p>', _COMMENTARIUS_WORK._replace(
        expansions={1: 'ante', 3: 'diem', 8: 'ante', 10: 'diem'},
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={8: 1}),
     [_no_reference_day('a. d. IV', 1)]),
    ('<p>Nonis adfui, a. d. IV mansi, a. d. III discessi.</p>', _COMMENTARIUS_WORK._replace(
        expansions={4: 'ante', 6: 'diem', 11: 'ante', 13: 'diem'},
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={4: 1, 11: 4}),
     [_nones_or_ordinal('Nonis', 1)]),
    (_NONIS_AND_A_COUNT, _COUNT_FROM_NONIS._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={1: False}),
     [_a_link_of('a. d. III', 4) + " to idx 1, which isn't the first token of a day before it"]),
    (_KALENDAE_SEPTEMBRES, _KALENDAE_SEPTEMBRES_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={},
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: '08-24'}),
     [_month_by_hand('a. d. VII Kalendas', 2, "'Septembris' (idx 10)")]),
    ('<p>Venit Idibus nempe Martiis.</p>', _COMMENTARIUS_WORK, [_month_by_hand('Idibus', 2, "'Martiis' (idx 4)")]),
    ('<p>Idibus Mai. mense.</p>', _COMMENTARIUS_WORK._replace(expansions={2: 'Maiō'}),
     [_month_by_hand('Idibus', 1, "'Mai' (idx 2)")]),
    (_PROVINCIA, _COMMENTARIUS_WORK,
     [_month_by_hand('Kalendis', 8, "'Ianuario' (idx 1), 'Februario' (idx 3), 'Martiis' (idx 11)")]),
    (_INTER_KALENDAS_ET_IDUS, _COMMENTARIUS_WORK, [_month_by_hand('Kalendas', 2, "'Septembris' (idx 5)")]),
    (_IDIBUS_AUGUSTI, _COMMENTARIUS_WORK, [_month_by_hand('Idibus', 1, "'Augusti' (idx 2)")]),
    (_NONAE_HODIE, _COMMENTARIUS_WORK, [_nones_or_ordinal('Nonae', 1)]),
    (_NONAE_HODIE, _COMMENTARIUS_WORK._replace(is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={1: True}),
     [_month_by_hand('Nonae', 1, "'Sextiles' (idx 4)")]),
    ('<p>Nonis castris venit, Kalendis Martiis abiit.</p>', _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={1: False},
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: 6}), [_stale_month_link(1)]),
    ('<p>Martiis caelebs quid agam kalendis.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={5: True}),
     [_month_by_hand('kalendis', 5, "'Martiis' (idx 1)", ", not True")]),
    (_IDIBUS_AUGUSTI, _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={True: 2}),
     [_stale_month_link(True)]),
    (_IDIBUS_AUGUSTI, _COMMENTARIUS_WORK._replace(idx_of_the_month_by_idx_of_the_day_s_first_token={1: 3}),
     [_month_by_hand('Idibus', 1, "'Augusti' (idx 2)", ", not 3")]),
    ('<p>Idibus Aug. mensis.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: 3}, expansions={2: 'Augustī'}),
     [_month_by_hand('Idibus', 1, "'Aug' (idx 2)", ", not 3")]),
    ('<p>Idibus Maus senatus fuit.</p>', _COMMENTARIUS_WORK, [_month_by_hand('Idibus', 1, "none")]),
    ('<p>exercitu a. d. XII. Kal. April, postero die venit.</p>', _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={6: False},
        expansions={2: 'ante', 4: 'diem', 8: 'Kalendās'}), [_month_by_hand('a. d. XII. Kal.', 2, "none")]),
    ('<p>quartum iduum Octobrium appellatus sacerdos XIII kal. Invictas.</p>', _COMMENTARIUS_WORK._replace(
        first_idxs_of_days_whose_count_is_checked_against_the_text=[1],
        expansions={7: 'kalendās'}), [_month_by_hand('XIII kal.', 6, "'Octobrium' (idx 3)")]),
    ('<p>uota facta sunt nonis Piis.</p>', _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={4: True}), [_month_by_hand('nonis', 4, "none")]),
    ('<p>Idus quoque Martiae consolentur.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: 3}), [_stale_month_link(1)]),
    ('<p>pridie Compitalia abiit, Kalendis Martiis rediit.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={1: 6}), [_stale_month_link(1)]),
    (_ACTIUM, _ACTIUM_WORK._replace(idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={13: 3},
                                   idx_of_the_month_by_idx_of_the_day_s_first_token={13: 10}), [_stale_month_link(13)]),
    (_KALENDAE_SEPTEMBRES, _KALENDAE_SEPTEMBRES_WORK,
     [_several_results('a. d. VII Kalendas', 2, '08-24, 08-26')]),
    (_CAESARIS_DIES, _CAESARIS_DIES_WORK,
     [_several_results('pridie Kal. Ianuarias', 35, '12-29, 12-31')]),
    (_CAESARIS_DIES, _CAESARIS_DIES_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={35: '12-30'}),
     [_several_results('pridie Kal. Ianuarias', 35, '12-29, 12-31', ", not '12-30'")]),
    (_CAESARIS_DIES, _CAESARIS_DIES_WORK._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={4: '03-28', 35: '12-29'}),
     [": the configuration's chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results has idx 4, which "
      "isn't the first token of a day with several results"]),
    (_DIES_INTERCALARIS, _DIES_INTERCALARIS_WORK,
     [_several_results('a. d. VI Kal. Mart.', 2, '02-24, 02-25, 13-23')]),
    ('<p>Venit a. d. VII Kal. Mart.</p>', _DIES_INTERCALARIS_WORK._replace(
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={}),
     [_several_results('a. d. VII Kal. Mart.', 2, '02-23, 13-22')]),
    (_ACTIUM, _ACTIUM_WORK, [_no_reference_day('a. d. vii', 13)]),
    (_ACTIUM, _ACTIUM_WORK._replace(
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={13: 5}),
     [_a_link_of('a. d. vii', 13) + " to idx 5, which isn't the first token of a day before it"]),
    ('<p>Leucadem venimus a. d. vii Actium, a. d. viii Id. Nov.</p>', _COMMENTARIUS_WORK._replace(
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={15: True},
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={3: 10},
        expansions={3: 'ante', 5: 'diem', 10: 'ante', 12: 'diem', 15: 'Īdūs', 17: 'Novembrēs'}),
     [_a_link_of('a. d. vii', 3) + " to idx 10, which isn't the first token of a day before it"]),
    ('<p>Leucadem venimus a. d. viii Id. Nov., a. d. xxv Actium.</p>', _ACTIUM_WORK._replace(
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={13: 3}),
     [_a_link_of('a. d. xxv', 13) + " to the day 'a. d. viii Id. Nov.', whose reference gives the count no day"]),
    (_ACTIUM, _ACTIUM_WORK._replace(
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={13: 3, 18: 3}),
     [": the configuration's idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token has idx 18, "
      "which isn't the first token of a count with no reference day"]),
    ('<p>Leucadem venimus a. d. viii Id. Nov., tibi i.</p>', _COMMENTARIUS_WORK._replace(
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={14: True},
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={8: True},
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={14: True},
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={14: 3},
        expansions={3: 'ante', 5: 'diem', 8: 'Īdūs', 10: 'Novembrēs'}),
     [": the configuration's idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token has idx 14, "
      "which isn't the first token of a count with no reference day"]),
    (_NONAE_AUT_NONIS, _COMMENTARIUS_WORK,
     [_nones_or_ordinal('nonae', 2), _nones_or_ordinal('Nonis', 5)]),
    (_NONAE_AUT_NONIS, _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={2: None, 5: 0}),
     [_nones_or_ordinal('nonae', 2, ", not None"), _nones_or_ordinal('Nonis', 5, ", not 0")]),
    ('<p>cohortes <date>nonae</date> legionis et Nonis castris in regionem.</p>', _COMMENTARIUS_WORK._replace(
        is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={2: True, 5: False},
        idx_of_the_month_by_idx_of_the_day_s_first_token={2: None}),
     [": the configuration's is_a_day_by_idx_of_the_token_that_could_be_an_ordinal has idx 2, which isn't a token "
      "that could be the Nones or the ordinal nonus"]),
    (_NONARUM_TUTELA, _COMMENTARIUS_WORK, [_nones_or_ordinal('Nonarum', 1)]),
    ('<head>Venit a. d. iii</head><p>Kalendis Martiis abit.</p>', _COMMENTARIUS_WORK._replace(
        expansions={2: 'ante', 4: 'diem'}), [_no_reference_day('a. d. iii', 2)]),
    ('<p>Venit a. d. vii. Inde abiit.</p>', _COMMENTARIUS_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={6: True}, expansions={2: 'ante', 4: 'diem'}),
     [_no_reference_day('a. d. vii', 2)]),
    (_QUINTILIS, _QUINTILIS_WORK,
     [" 1.1.1: 'x' (idx 6) could be a numeral or a word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word "
      "needs True for a numeral or False for a word"]),
], ids=["a month before the class", "an invalid class and an unrelated stale month",
        "1 for a class of the Nones", "a string for a class of the Nones", "a calendar before the month",
        "a calendar with an invalid month", "a stale calendar after an explicit absence",
        "a link before the class of Nonis", "a missing link at the head of a chain", "two links before the class",
        "a stale link after the class of ordinal",
        "a calendar and a linked count before the month", "a month across nempe", "an expansion with i",
        "every month of the sentence", "a month that another day takes", "a singular alone",
        "the class before the month", "the month of the Nones by hand", "a month for the ordinal",
        "True in place of the month's idx", "True in place of the day's idx", "a link to mensis",
        "a link to the abbreviation's period", "an edition's slip in the month", "a month without its period",
        "a month of Commodus's and another day's month", "a month of Commodus's after the Nones by hand",
        "a link after the month joins the day's words",
        "a month for a movable festival", "a month for a linked count", "a calendar choice after a month by hand",
        "without the class of a day with several results", "with a class that isn't among its results",
        "with a class of a day with one result", "a leap year's two days and the intercalary month's",
        "a leap year's day before its doubled day", "a count with no reference day, without its link",
        "a link to no day", "a link to a later day", "a link whose reference gives no day",
        "a link of a count with its reference", "a link of a numeral of one",
        "the Nones or the ordinal without their classes", "the Nones or the ordinal with None and 0",
        "a class of the Nones under a date", "a lone Nonarum without its class",
        "a count with no reference day before a day word of the next sentence",
        "a count with no reference day before the period that ends its sentence",
        "a numeral without its class inside a date, before the date's checks"])
def test_the_configuration_needs_a_choice_for_each_day_with_several_results_a_link_and_a_class_and_no_other(
        monkeypatch, tmp_path, paragraphs, work, problems):
    with pytest.raises(ValueError) as raised:
        _process_numeri_with(monkeypatch, tmp_path, paragraphs, work)

    assert str(raised.value).splitlines()[1:] == [
        f"    urn:cts:latinLit:fict001.fict001.fict-lat1{problem}" for problem in problems]


@pytest.mark.parametrize("paragraphs, work, error", [
    ('<p>Venit x<date>iiii K. Dec.</date></p>',
     _COMMENTARIUS_WORK._replace(expansions={3: 'Kalendās', 5: 'Decembrēs'}),
     "a <date> at 1.1.1 starts or ends inside a token of 'xiiii K. Dec.', which can only be the edition's mistake."),
    ('<p>Venit a. d. <date>viii Kal. Eo</date> die.</p>', _COMMENTARIUS_WORK._replace(
        expansions={2: 'ante', 4: 'diem', 7: 'Kalendās'}),
     "a <date> at 1.1.1 holds 'Eo' (idx 9), a word outside the day 'a. d. viii Kal.' and no time of day, "
     "which can only be the edition's mistake."),
    ('<p>Venit a. d. I id. Mai.</p>', _COMMENTARIUS_WORK._replace(
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={6: True},
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={7: True},
        expansions={2: 'ante', 4: 'diem', 7: 'Īdūs', 9: 'Majās'}),
     "'I' (idx 6) at 1.1.1 stands right before the day 'id. Mai.', whose words leave it out, and no rule reads them "
     "together."),
    ('<p>Venit a. d. xix Id. Mai.</p>', _COMMENTARIUS_WORK._replace(
        is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={7: True},
        expansions={2: 'ante', 4: 'diem', 7: 'Īdūs', 9: 'Majās'}),
     "the day 'a. d. xix Id. Mai.' (idx 2) at 1.1.1 names no day of the Roman calendars of the Republic and of "
     "Julius."),
    ('<p>Venit pridie a. d. iii Kal. Mart.</p>', _COMMENTARIUS_WORK._replace(
        expansions={3: 'ante', 5: 'diem', 8: 'Kalendās', 10: 'Mārtiās'}),
     "'pridie' (idx 2) at 1.1.1 stands right before the day 'a. d. iii Kal. Mart.', whose words leave it out, and no "
     "rule reads them together."),
    ('<p>Venit Kal. Mart.</p>', _COMMENTARIUS_WORK._replace(expansions={2: 'Kalendam', 4: 'Mārtiās'}),
     "'Kal' (idx 2) at 1.1.1 has the expansion 'Kalendam', a word of a day in none of the forms that a day's words "
     "take there, such as Kalendās or Aprīlēs."),
    *((_AS_SEPT,
       _AS_SEPT_WORK._replace(idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token=links),
       "'a. d. iii AS Sept.' (idx 8) at 1.1.1 has a day's word after a count, and no rule reads them as a day.")
      for links in ({}, {8: 2})),
    ('<p>Venit a. d. iii Sept. abit.</p>', _COMMENTARIUS_WORK._replace(
        expansions={2: 'ante', 4: 'diem', 7: 'Septembrēs'}),
     "'a. d. iii Sept.' (idx 2) at 1.1.1 has a day's word after a count, and no rule reads them as a day."),
    ('<p>editos apparatu diem sextum: idus Octobres, qui terminabat.</p>', _COMMENTARIUS_WORK,
     "'diem sextum: idus' (idx 3) at 1.1.1 has a day's word after a count, and no rule reads them as a day."),
    ('<p>pridie quidem Kalendas Ianuarias dedit.</p>', _COMMENTARIUS_WORK,
     "'pridie quidem Kalendas' (idx 1) at 1.1.1 has a day's word after a count, and no rule reads them as a "
     "day."),
], ids=["a date that starts inside a token", "a date with a word outside its day", "a count of one",
        "a day that no calendar has",
        "prīdiē left out of a day", "a day's abbreviation in no form of its word",
        "a broken reference without a link", "a broken reference with a link", "a month right after the count",
        "a colon between a count and its day", "an unread word between prīdiē and its day"])
def test_a_day_s_words_that_no_rule_reads_and_a_date_that_contradicts_its_day_stop_the_work(
        monkeypatch, tmp_path, paragraphs, work, error):
    with pytest.raises(ValueError, match="^" + re.escape(f"urn:cts:latinLit:fict001.fict001.fict-lat1: {error}") + "$"):
        _process_numeri_with(monkeypatch, tmp_path, paragraphs, work)


def _count_checked_at(*first_idxs: int):
    return _COMMENTARIUS_WORK._replace(
        first_idxs_of_days_whose_count_is_checked_against_the_text=list(first_idxs))


@pytest.mark.parametrize("paragraphs, work, days", [
    ('<p>XIX ante Kalendas Februarias.</p>', _count_checked_at(1), [_day(1, 4, 0, 'kalends', 2, -18, 1, 14)]),
    ('<p>tertium ante Idus Octobris.</p>', _count_checked_at(1), [_day(1, 4, 0, 'ides', 10, -2, 10, 13)]),
    ('<p>qui dies XV ante Augustas kalendas est.</p>', _count_checked_at(3), [_day(3, 6, 0, 'kalends', 8, -14, 7, 18)]),
    ('<p>VI diebus ante Maias idus.</p>', _count_checked_at(1)._replace(
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={1: True}), [_day(1, 5, 0, 'ides', 5, -5, 5, 10)]),
    ('<p>is dies sextus Februarias ante idus.</p>', _count_checked_at(3), [_day(3, 6, 0, 'ides', 2, -5, 2, 8)]),
    ('<p>erat spatium dierum fere xxx ante Kalendas Decembris.</p>', _COMMENTARIUS_WORK,
     [_day(7, 8, 0, 'kalends', 12, 0, 12, 1)]),
], ids=["the longest count", "an ordinal", "a numeral", "a numeral before diebus", "a month before ante",
        "a duration"])
def test_a_count_before_ante_counts_from_the_day_after_it(monkeypatch, tmp_path, paragraphs, work, days):
    _process_numeri_with(monkeypatch, tmp_path, paragraphs, work)

    assert _roman_days(tmp_path) == days


@pytest.mark.parametrize("paragraphs, work, days", [
    ('<p>quod est nonum vel octavum Kalendas Iulias.</p>', _count_checked_at(3)._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={3: '06-23 06-24'}),
     [_day(3, 7, 0, 'kalends', 7, -8, 6, 23, is_an_alternative=True),
      _day(3, 7, 1, 'kalends', 7, -7, 6, 24, is_an_alternative=True)]),
    ('<p>circa sextum aut quintum Kalendas Martias.</p>', _count_checked_at(2)._replace(
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={2: '02-24 02-25'}),
     [_day(2, 6, 0, 'kalends', 3, -5, 2, 24, is_approximate=True, is_an_alternative=True),
      _day(2, 6, 1, 'kalends', 3, -4, 2, 25, is_approximate=True, is_an_alternative=True)]),
    ('<p>quintum vel quartum Nonas Maias, tibi iii venit.</p>', _count_checked_at(1)._replace(
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={8: 1}),
     [_day(1, 5, 0, 'nones', 5, -4, 5, 3, is_an_alternative=True),
      _day(1, 5, 1, 'nones', 5, -3, 5, 4, is_an_alternative=True), _day(8, 8, 0, 'nones', 5, -2, 5, 5)]),
], ids=["vel", "aut", "a count linked to alternatives"])
def test_counts_with_vel_or_aut_between_them_are_alternatives(monkeypatch, tmp_path, paragraphs, work, days):
    _process_numeri_with(monkeypatch, tmp_path, paragraphs, work)

    assert _roman_days(tmp_path) == days


@pytest.mark.parametrize("paragraphs, work, months_by_hand, days", [
    ('<p>ut postridie kalendas quoque ac nonas eadem religio esset.</p>', _count_checked_at(6), {2: None, 6: None},
     [_day(2, 3, 0, 'kalends', None, 1, None, 2), _day(6, 6, 0, 'nones', None, 1, None, None)]),
    ('<p>res diuina postridie Kalendas, Nonas, Idus facta esset.</p>', _count_checked_at(6, 8),
     {3: None, 6: None, 8: None},
     [_day(3, 4, 0, 'kalends', None, 1, None, 2), _day(6, 6, 0, 'nones', None, 1, None, None),
      _day(8, 8, 0, 'ides', None, 1, None, None)]),
    ('<p>Ante diem quoque quartum Kalendas vel Nonas vel Idus vitant.</p>', _count_checked_at(4, 7, 9),
     {4: None, 7: None, 9: None},
     [_day(4, 5, 0, 'kalends', None, -3, None, None), _day(7, 7, 0, 'nones', None, -3, None, None),
      _day(9, 9, 0, 'ides', None, -3, None, None)]),
    ('<p>diem quoque quartum ante Kalendas vel Nonas vel Idus.</p>', _count_checked_at(3, 7, 9),
     {3: None, 7: None, 9: None},
     [_day(3, 5, 0, 'kalends', None, -3, None, None), _day(7, 7, 0, 'nones', None, -3, None, None),
      _day(9, 9, 0, 'ides', None, -3, None, None)]),
    ('<p>tertium Nonas et Idus Maias.</p>', _count_checked_at(1, 4), {1: 5},
     [_day(1, 2, 0, 'nones', 5, -2, 5, 5), _day(4, 5, 0, 'ides', 5, -2, 5, 13)]),
], ids=["one postrīdiē for two references", "one postrīdiē for three references in a list",
        "one count for three references", "one count before ante for three references",
        "one count for two references with a month"])
def test_a_reference_after_a_counted_day_takes_its_count(monkeypatch, tmp_path, paragraphs, work, months_by_hand,
                                                         days):
    _process_numeri_with(monkeypatch, tmp_path, paragraphs, work._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token=months_by_hand))

    assert _roman_days(tmp_path) == days


def _count_to_check(day: str, idx: int) -> str:
    return (f" 1.1.1: the day {day!r} (idx {idx}) takes a count that could belong to other words, so "
            f"first_idxs_of_days_whose_count_is_checked_against_the_text must list {idx} once it's read in the text "
            f"as this day's count")


@pytest.mark.parametrize("paragraphs, work, problem", [
    ('<p>consul tertium Idibus Martiis obiit.</p>', _COMMENTARIUS_WORK, _count_to_check('tertium Idibus Martiis', 2)),
    ('<p>consul tertium ante Idus Martias obiit.</p>', _COMMENTARIUS_WORK,
     _count_to_check('tertium ante Idus Martias', 2)),
    ('<p>inter pridie Nonas et Idus Martias.</p>', _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={2: 6}), _count_to_check('Idus Martias', 5)),
    ('<p>Venit pridie Idus Octobris.</p>', _count_checked_at(2),
     ": the configuration's first_idxs_of_days_whose_count_is_checked_against_the_text lists idx 2, which isn't the "
     "first token of a day with a count to check"),
], ids=["the adverb tertium", "the adverb tertium before ante", "a day of its own after inter",
        "an entry for a count with one reading"])
def test_the_work_stops_at_a_count_that_could_belong_to_other_words_and_at_an_entry_for_any_other(
        monkeypatch, tmp_path, paragraphs, work, problem):
    with pytest.raises(ValueError, match="^" + re.escape(
            f"The work's configuration doesn't fit its edition:\n"
            f"    urn:cts:latinLit:fict001.fict001.fict-lat1{problem}") + "$"):
        _process_numeri_with(monkeypatch, tmp_path, paragraphs, work)


@pytest.mark.parametrize("paragraph, chosen_days, day", [
    ('<p>appellatus idibus Herculeis.</p>', {}, _day(2, 2, 0, 'ides', 10, 0, 10, 15)),
    ('<p>sacerdos XIII kalendas Invictas.</p>', {2: '01-20'}, _day(2, 3, 0, 'kalends', 2, -12, 1, 20)),
    ('<p>profectus XIIII kalendas Aelias.</p>', {}, _day(2, 3, 0, 'kalends', 6, -13, 5, 19)),
    ('<p>imperator ante diem quintum kalendas Exsuperatorias.</p>', {2: '11-27'},
     _day(2, 5, 0, 'kalends', 12, -4, 11, 27)),
    ('<p>profectus III nonas Commodias.</p>', {}, _day(2, 3, 0, 'nones', 8, -2, 8, 3)),
    ('<p>conservandus XI kalendas Romanas.</p>', {}, _day(2, 3, 0, 'kalends', 11, -10, 10, 22)),
    ('<p>facta <date>nonis</date> Piis.</p>', {}, _day(2, 2, 0, 'nones', 4, 0, 4, 5)),
], ids=["October", "February", "June", "December", "August", "November", "April"])
def test_a_link_gives_a_day_one_of_commodus_s_months(monkeypatch, tmp_path, paragraph, chosen_days, day):
    first, last = int(day[0]), int(day[1])
    _process_numeri_with(monkeypatch, tmp_path, paragraph, _COMMENTARIUS_WORK._replace(
        idx_of_the_month_by_idx_of_the_day_s_first_token={first: last + 1},
        chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results=chosen_days))

    assert _roman_days(tmp_path) == [day]


def test_the_error_for_a_missing_month_offers_none_of_commodus_s(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match=re.escape("has no month in its words, and its sentence has none, so")):
        _process_numeri_with(monkeypatch, tmp_path, '<p>Idibus legiones Romanas vidit.</p>', _COMMENTARIUS_WORK)


_FONTES = re.sub(r'<p>.*</p>', '<p>Ait <cit> <bibl>Lactant. Div. Inst. 5.18.4</bibl> <quote>Vult plane virtus '
                               'honorem<gap reason="lost"/> . Quam tamen</quote> </cit>, benedicti, '
                               '<bibl n="Eph. IV, 30."/> nolite contristare, <bibl n="Ies. V, 4."/>decursum thesaurum. '
                               '<bibl n="Matth. VI. 21."/></p><p><bibl n="Rom. VIII, 6."/> sapere carnis.</p>', _NUMERI)


def test_a_citation_gets_a_bibl_row_over_its_quotations_and_an_empty_bibl_over_the_token_after_it_or_else_before_it(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_FONTES, tmp_path, _COMMENTARIUS_WORK)
    process_work.validate_csv_files(_FONTES, tmp_path, _COMMENTARIUS_WORK)

    assert pd.read_csv(tmp_path / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["GAP", 0, 6, 6, "lost"], ["BIBL", 0, 2, 9, "Lactant. Div. Inst. 5.18.4"], ["BIBL", 1, 13, 13, "Eph. IV, 30."],
        ["BIBL", 2, 16, 16, "Ies. V, 4."], ["BIBL", 3, 18, 18, "Matth. VI. 21."], ["BIBL", 4, 19, 19, "Rom. VIII, 6."]]


_FRAGMENTA = re.sub(r'<p>.*</p>', '<p><cit> <bibl>Non. 526M</bibl> <quote>firma mansisset <gap reason="lost"/> '
                                  '</quote> </cit> et <cit> <bibl>Eulog. 401Or.</bibl> <quote> <gap reason="lost"/> '
                                  'qui revixisset</quote> </cit> et <cit> <bibl>Non. 290M</bibl> <quote>orbi '
                                  'terrarum</quote> </cit> <gap reason="lost"/></p>', _NUMERI)


def test_a_bibl_row_runs_from_its_quotation_s_first_word_to_its_last_with_a_lost_passage_at_either_end_outside_it(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_FRAGMENTA, tmp_path, _COMMENTARIUS_WORK)
    process_work.validate_csv_files(_FRAGMENTA, tmp_path, _COMMENTARIUS_WORK)

    assert pd.read_csv(tmp_path / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["GAP", 0, 3, 3, "lost"], ["GAP", 1, 5, 5, "lost"], ["GAP", 2, 11, 11, "lost"], ["BIBL", 0, 1, 2, "Non. 526M"],
        ["BIBL", 1, 6, 7, "Eulog. 401Or."], ["BIBL", 2, 9, 10, "Non. 290M"]]


_SERVIUS = re.sub(r'<p>.*</p>', '<p><cit> <quote rend="italic"> <w>volvitque vices</w> secundum Tullium, qui '
                                'ait:</quote> <quote>fatum est conexio rerum</quote> <bibl>Serv. ad Vergil. A. '
                                '3.376</bibl> </cit>.</p>', _NUMERI)


def test_a_citation_with_its_source_after_two_quotations_gets_one_bibl_row_over_both_and_the_first_keeps_its_italics(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_SERVIUS, tmp_path, _COMMENTARIUS_WORK)
    process_work.validate_csv_files(_SERVIUS, tmp_path, _COMMENTARIUS_WORK)

    assert _masks(tmp_path)[1:] == [
        ("volvitque", 0b111111111, 0, 0, 0), ("vices", 0b11111, 0, 0, 0), ("secundum", 0b11111111, 0, 0, 0),
        ("Tullium", 0b1111111, 0, 0, 0), (",", 1, 0, 0, 0), ("qui", 0b111, 0, 0, 0), ("ait", 0b111, 0, 0, 0),
        (":", 1, 0, 0, 0), ("fatum", 0, 0, 0, 0), ("est", 0, 0, 0, 0), ("conexio", 0, 0, 0, 0), ("rerum", 0, 0, 0, 0),
        (".", 0, 0, 0, 0)]
    assert pd.read_csv(tmp_path / "work_content_supplementary.csv").drop(columns="workId").values.tolist() == [
        ["BIBL", 0, 1, 12, "Serv. ad Vergil. A. 3.376"]]


def _carmina(book: str) -> str:
    """Returns a TEI file of Carmen with the book given"""
    return f"""<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Carmen</title><author>Fictor</author></titleStmt></fileDesc>
  </teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">{book}</div></div></body></text>
</TEI>"""


@pytest.mark.parametrize("n, typ", [("2", "POEM"), ("prologus", "PROL"), ("epilogus", "EPIL")],
                         ids=["a poem", "a prologue", "an epilogue"])
def test_the_first_verse_of_a_poem_prologue_or_epilogue_starts_a_sentence(monkeypatch, tmp_path, n, typ):
    _morpheus(monkeypatch, {})
    process_work.determine_proper_noun_state.cache_clear()
    _macronizer_echoes(monkeypatch)
    xml = _carmina(f'<div type="textpart" subtype="poem" n="1"><l n="1">Roma est</l></div>'
                   f'<div type="textpart" subtype="poem" n="{n}"><l n="1">levis est.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK._replace(types_by_n={"prologus": "PROL",
                                                                                 "epilogus": "EPIL"}))

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["sentenceIdx"])) == [
        ("Roma", 0), ("est", 0), ("levis", 1), ("est", 1), (".", 1)]
    assert list(pd.read_csv(tmp_path / "work_content_subdivisions.csv")["typ"]) == ["BOOK", "POEM", "VERS", typ,
                                                                                     "VERS"]


def test_a_common_word_that_a_verse_starts_with_a_capital_inside_a_sentence_is_common(monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    process_work.determine_proper_noun_state.cache_clear()
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">Roma est</l><l n="2">Levis et levis.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"properNounState": "Int64"})
    assert list(zip(contents["word"], contents["sentenceIdx"], contents["properNounState"])) == [
        ("Roma", 0, ProperNounState.EITHER), ("est", 0, ProperNounState.NO), ("Levis", 0, ProperNounState.NO),
        ("et", 0, ProperNounState.NO), ("levis", 0, ProperNounState.NO), (".", 0, pd.NA)]


def test_an_indented_quote_gets_a_rend_row_over_its_tokens_and_one_of_text_is_a_paragraph_inside_its_paragraph(
        monkeypatch, tmp_path):
    xml = _carmina(_poem("1", '<p>Ait lex: <quote rend="align(blockquote)"> <lb/>Si in ius vocat, <lb/>ito.</quote>'
                              '(Et) <q><quote rend="align(blockquote); single"><l>Roma est,</l> inquit, <l>levis '
                              '<gap reason="lost"/></l></quote></q>.</p><p>Ait: <quote rend="blockquote">Roma est: '
                              '<quote rend="blockquote">levis.</quote></quote></p>'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(xml, tmp_path, _CARMEN_WORK)

    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv")
    assert list(zip(_subdivision_rows(tmp_path), subdivisions["name"]))[2:] == [
        (("PARA", 0, "POEM", 0, 22, None), "Ait lex: Si in ius vocat, ito.(Et) “Roma est, inquit, levis [...]”."),
        (("PARA", 0, "PARA", 3, 9, None), "Si in ius vocat, ito."), (("VERS", 0, "PARA", 13, 16, None), "“Roma est,"),
        (("VERS", 1, "PARA", 19, 22, None), "levis [...]”."),
        (("PARA", 1, "POEM", 23, 29, None), "Ait: Roma est: levis."), (("PARA", 0, "PARA", 28, 29, None), "levis.")]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("GAP", 0, 20, 20, "lost"), ("REND", 0, 3, 9, "blockquote"), ("REND", 1, 13, 22, "blockquote"),
        ("REND", 2, 25, 29, "blockquote"), ("REND", 3, 28, 29, "blockquote")]


def test_a_verse_without_an_n_with_text_beside_its_lost_passage_is_a_verse_for_the_checks_too(monkeypatch, tmp_path):
    xml = _edition_of(_division("section", "1", '<p>Ennius quoque:</p> <l>cum saxum <gap reason="lost"/></l> '
                                                '<l><gap reason="lost"/> sciciderit.</l>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('section',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _subdivision_rows(tmp_path) == [
        ("SECT", 0, None, 0, 8, "1"), ("PARA", 0, "SECT", 0, 2, None), ("VERS", 0, "SECT", 3, 5, None),
        ("VERS", 1, "SECT", 6, 8, None)]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("GAP", 0, 5, 5, "lost"), ("GAP", 1, 6, 6, "lost")]


def test_the_quotations_straight_in_a_section_are_read_through_with_the_rows_of_their_indent_source_and_language(
        monkeypatch, tmp_path):
    xml = _edition_of(_division("section", "1", '<head>Ennius</head><p>Ennius quoque:</p> <quote rend="blockquote"> '
                                                '<l>cum saxum sciciderit.</l></quote> <gap reason="lost"/> <p>Valerius '
                                                'scripsit.</p>')
                      + _division("section", "2", '<p>Roma est.</p> <cit> <bibl>Non. 262M</bibl> <quote>duas sibi res '
                                                  'defuisse <gap reason="lost"/> </quote> </cit> <lg><l>Roma</l> '
                                                  '<l>est</l></lg>')
                      + _division("section", "3", '<p>Tragicum illud:</p> <quote>oderint, dum metuant. </quote> '
                                                  '<gap reason="lost"/> <quote xml:lang="grc"><l>μῆνιν ἄειδε θεά</l>'
                                                  '</quote>')
                      + _division("section", "4", '<cit><quote>nam memini.</quote> <bibl>Quint. VIII 3,31.</bibl>'
                                                  '</cit> <gap reason="lost"/>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('section',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _subdivision_rows(tmp_path) == [
        ("SECT", 0, None, 0, 11, "1"), ("TITL", 0, "SECT", 0, 0, None), ("PARA", 0, "SECT", 1, 3, None),
        ("VERS", 0, "SECT", 4, 8, None), ("PARA", 1, "SECT", 9, 11, None),
        ("SECT", 1, None, 12, 21, "2"), ("PARA", 0, "SECT", 12, 14, None), ("PARA", 1, "SECT", 15, 19, None),
        ("LGRP", 0, "SECT", 20, 21, None), ("VERS", 0, "LGRP", 20, 20, None), ("VERS", 1, "LGRP", 21, 21, None),
        ("SECT", 2, None, 22, 33, "3"), ("PARA", 0, "SECT", 22, 24, None), ("PARA", 1, "SECT", 25, 30, None),
        ("VERS", 0, "SECT", 31, 33, None), ("SECT", 3, None, 34, 37, "4"), ("PARA", 0, "SECT", 34, 37, None)]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("BIBL", 0, 15, 18, "Non. 262M"), ("BIBL", 1, 34, 36, "Quint. VIII 3,31."), ("GAP", 0, 8, 8, "lost"),
        ("GAP", 1, 19, 19, "lost"), ("GAP", 2, 30, 30, "lost"), ("GAP", 3, 37, 37, "lost"),
        ("LANG", 0, 31, 33, "grc"), ("REND", 0, 4, 8, "blockquote")]
    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(contents["tokenType"][31:34]) == [TokenType.OTHER] * 3


def test_a_foreign_that_the_edition_indents_gets_the_rows_of_an_indented_quote(monkeypatch, tmp_path):
    xml = _carmina(_poem("1", '<p>Doctores quoque: <foreign xml:lang="grc" rend="blockquote">Ἄνδρα μοι “ἔννεπε,” '
                              'Μοῦσα</foreign> et.</p>'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(xml, tmp_path, _CARMEN_WORK)

    assert _subdivision_rows(tmp_path)[2:] == [("PARA", 0, "POEM", 0, 11, None), ("PARA", 0, "PARA", 3, 9, None)]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("LANG", 0, 3, 9, "grc"), ("REND", 0, 3, 9, "blockquote")]


def test_a_verse_inside_a_paragraph_may_start_with_a_capital_and_goes_to_the_macronizer_in_its_paragraph_s_line(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    process_work.determine_proper_noun_state.cache_clear()
    asked = _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><p>Roma est <quote><l>Levis et Levis</l></quote> et '
                   '<q><lg><l>Levis</l></lg></q> est.</p><l n="1">Est levis.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"properNounState": "Int64"})
    assert list(zip(contents["word"], contents["properNounState"])) == [
        ("Roma", ProperNounState.EITHER), ("est", ProperNounState.NO), ("Levis", ProperNounState.NO),
        ("et", ProperNounState.NO), ("Levis", ProperNounState.EITHER), ("et", ProperNounState.NO), ("“", pd.NA),
        ("Levis", ProperNounState.NO), ("”", pd.NA), ("est", ProperNounState.NO), (".", pd.NA),
        ("Est", ProperNounState.NO), ("levis", ProperNounState.NO), (".", pd.NA)]
    assert asked == ["Roma est Levis et Levis et “ Levis ” est .\nEst levis ."]


@pytest.mark.parametrize("paragraph, words, rows", [
    ('<p>Ait: <quote><l>Roma est</l><l>levis iam</l></quote> et.</p>',
     ["Ait", ":", "Roma", "est", "levis", "iam", "et", "."],
     [(("PARA", 0, "POEM", 0, 7, None), "Ait: Roma est levis iam et."), (("VERS", 0, "PARA", 2, 3, None), "Roma est"),
      (("VERS", 1, "PARA", 4, 5, None), "levis iam")]),
    ('<p>Ait: <quote><l>Roma est</l> <l>levis iam</l></quote> et.</p>',
     ["Ait", ":", "Roma", "est", "levis", "iam", "et", "."],
     [(("PARA", 0, "POEM", 0, 7, None), "Ait: Roma est levis iam et."), (("VERS", 0, "PARA", 2, 3, None), "Roma est"),
      (("VERS", 1, "PARA", 4, 5, None), "levis iam")]),
    ('<p>Ait: <quote><l>Roma est</l>\n            <l>levis iam</l></quote> et.</p>',
     ["Ait", ":", "Roma", "est", "levis", "iam", "et", "."],
     [(("PARA", 0, "POEM", 0, 7, None), "Ait: Roma est levis iam et."), (("VERS", 0, "PARA", 2, 3, None), "Roma est"),
      (("VERS", 1, "PARA", 4, 5, None), "levis iam")]),
    ('<p>Ait: <quote><l>Roma est:</l><l>Levis iam</l></quote> et.</p>',
     ["Ait", ":", "Roma", "est", ":", "Levis", "iam", "et", "."],
     [(("PARA", 0, "POEM", 0, 8, None), "Ait: Roma est: Levis iam et."),
      (("VERS", 0, "PARA", 2, 4, None), "Roma est:"), (("VERS", 1, "PARA", 5, 6, None), "Levis iam")]),
    ('<p>Ait: <quote><l n="2">Roma est</l><l n="3">levis<note>levif</note> iam</l><l>et Roma</l></quote></p>',
     ["Ait", ":", "Roma", "est", "levis", "iam", "et", "Roma"],
     [(("PARA", 0, "POEM", 0, 7, None), "Ait: Roma est levis iam et Roma"),
      (("VERS", 0, "PARA", 2, 3, None), "Roma est"), (("VERS", 1, "PARA", 4, 5, None), "levis iam"),
      (("VERS", 2, "PARA", 6, 7, None), "et Roma")]),
    ('<p>Ait: <quote><lg><l>Roma est</l></lg><lg><l>levis iam</l></lg></quote> et.</p>',
     ["Ait", ":", "Roma", "est", "levis", "iam", "et", "."],
     [(("PARA", 0, "POEM", 0, 7, None), "Ait: Roma est levis iam et."), (("LGRP", 0, "PARA", 2, 3, None), ""),
      (("VERS", 0, "LGRP", 2, 3, None), "Roma est"), (("LGRP", 1, "PARA", 4, 5, None), ""),
      (("VERS", 0, "LGRP", 4, 5, None), "levis iam")]),
], ids=["two verses with nothing between them, Rolfe's Divus Iulius 30.5's shape", "the same with a space",
        "the same with a line break and spaces", "a verse that ends with a sign, Pliny's Naturalis historia 35.10's",
        "three verses with an n and a note", "two line groups"])
def test_two_blocks_inside_a_paragraph_that_touch_are_a_space_apart_whatever_the_white_space_between_them(
        monkeypatch, tmp_path, paragraph, words, rows):
    xml = _carmina(_poem("1", paragraph))
    _morpheus(monkeypatch, {})
    asked = _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(xml, tmp_path, _CARMEN_WORK)

    names = pd.read_csv(tmp_path / "work_content_subdivisions.csv", keep_default_na=False)["name"]
    assert list(pd.read_csv(tmp_path / "work_contents.csv")["word"]) == words
    assert list(zip(_subdivision_rows(tmp_path), names))[2:] == rows
    assert asked == [" ".join(words)]


@pytest.mark.parametrize("sign", ['.', '!', '?', ':', ',', ';', ')', ']'])
def test_a_closing_sign_right_after_a_block_inside_a_paragraph_is_the_block_s_through_the_validation(
        monkeypatch, tmp_path, sign):
    xml = _carmina(_poem("1", f'<p>Ait <l>Roma est</l>{sign} et.</p>'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    process_work.validate_csv_files(xml, tmp_path, _CARMEN_WORK)

    assert _subdivision_rows(tmp_path)[2:] == [("PARA", 0, "POEM", 0, 5, None), ("VERS", 0, "PARA", 1, 3, None)]


def test_known_abbreviations_of_any_length_have_periods_of_their_own_that_end_no_sentence(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">Sex. Roscius, M\'. Curius, C. Gracchus.</l>'
                   '</div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"], contents["sentenceIdx"])) == [
        ("Sex", TokenType.ABBREVIATION, 0), (".", TokenType.PUNCTUATION, 0), ("Roscius", TokenType.WORD, 0),
        (",", TokenType.PUNCTUATION, 0), ("M'", TokenType.ABBREVIATION, 0), (".", TokenType.PUNCTUATION, 0),
        ("Curius", TokenType.WORD, 0), (",", TokenType.PUNCTUATION, 0), ("C", TokenType.ABBREVIATION, 0),
        (".", TokenType.PUNCTUATION, 0), ("Gracchus", TokenType.WORD, 0), (".", TokenType.PUNCTUATION, 0)]


def test_manius_s_abbreviation_with_a_curly_apostrophe_has_a_straight_one_in_its_token_and_in_its_row_s_name(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1">'
                   '<l n="1">probavit omnibus, M’. Curium, qui heres institutus</l></div>')
    work = _CARMEN_WORK._replace(expansions={3: 'Mānium'})

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"])) == [
        ("probavit", TokenType.WORD), ("omnibus", TokenType.WORD), (",", TokenType.PUNCTUATION),
        ("M'", TokenType.ABBREVIATION), (".", TokenType.PUNCTUATION), ("Curium", TokenType.WORD),
        (",", TokenType.PUNCTUATION), ("qui", TokenType.WORD), ("heres", TokenType.WORD),
        ("institutus", TokenType.WORD)]
    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv")
    assert subdivisions[subdivisions["typ"] == "VERS"]["name"].tolist() == [
        "probavit omnibus, M'. Curium, qui heres institutus"]


def test_an_m_and_a_curly_apostrophe_without_a_period_arent_manius_s_abbreviation(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">M’ Curium probavit.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK._replace(
        unsettled_printed_marks={1: process_work.UnsettledMark.APOSTROPHE},
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={0: False}))

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"])) == [
        ("M", TokenType.WORD), ("'", TokenType.PUNCTUATION), ("Curium", TokenType.WORD),
        ("probavit", TokenType.WORD), (".", TokenType.PUNCTUATION)]


def test_tr_and_pl_are_abbreviations_of_common_nouns_with_periods_of_their_own_that_end_no_sentence(monkeypatch,
                                                                                                     tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1">'
                   '<l n="1">per illum <choice> <abbr>tr.</abbr> <expan>tribunum</expan> </choice> <choice> '
                   '<abbr>pl.</abbr> <expan>plebis</expan> </choice> senatui,</l>'
                   '<l n="2">cum is tribunus pl. facit.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK._replace(
        expansions={2: 'tribūnum', 4: 'plēbis', 11: 'plēbis'}))

    contents = pd.read_csv(tmp_path / "work_contents.csv", keep_default_na=False)
    assert list(zip(contents["word"], contents["tokenType"], contents["properNounState"], contents["sentenceIdx"],
                    contents["expansion"])) == [
        ("per", TokenType.WORD, "0", 0, ""), ("illum", TokenType.WORD, "0", 0, ""),
        ("tr", TokenType.ABBREVIATION, "0", 0, "tribūnum"), (".", TokenType.PUNCTUATION, "", 0, ""),
        ("pl", TokenType.ABBREVIATION, "0", 0, "plēbis"), (".", TokenType.PUNCTUATION, "", 0, ""),
        ("senatui", TokenType.WORD, "0", 0, ""), (",", TokenType.PUNCTUATION, "", 0, ""),
        ("cum", TokenType.WORD, "0", 0, ""), ("is", TokenType.WORD, "0", 0, ""),
        ("tribunus", TokenType.WORD, "0", 0, ""), ("pl", TokenType.ABBREVIATION, "0", 0, "plēbis"),
        (".", TokenType.PUNCTUATION, "", 0, ""), ("facit", TokenType.WORD, "0", 0, ""),
        (".", TokenType.PUNCTUATION, "", 0, "")]


def test_an_abbreviation_has_the_proper_noun_state_of_its_expansion_and_none_without_one(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">Cicero S. D. S. Tito, M. Tito.</l></div>')
    work = _CARMEN_WORK._replace(expansions={1: 'salūtem', 3: 'dīcit', 5: 'Spuriō'})

    process_work.process_verse(xml, tmp_path, work)

    contents = pd.read_csv(tmp_path / "work_contents.csv", keep_default_na=False)
    assert list(zip(contents["word"], contents["tokenType"], contents["properNounState"], contents["expansion"])) == [
        ("Cicero", TokenType.WORD, "2", ""), ("S", TokenType.ABBREVIATION, "0", "salūtem"),
        (".", TokenType.PUNCTUATION, "", ""), ("D", TokenType.ABBREVIATION, "0", "dīcit"),
        (".", TokenType.PUNCTUATION, "", ""), ("S", TokenType.ABBREVIATION, "1", "Spuriō"),
        (".", TokenType.PUNCTUATION, "", ""), ("Tito", TokenType.WORD, "2", ""), (",", TokenType.PUNCTUATION, "", ""),
        ("M", TokenType.ABBREVIATION, "", ""), (".", TokenType.PUNCTUATION, "", ""), ("Tito", TokenType.WORD, "2", ""),
        (".", TokenType.PUNCTUATION, "", "")]
    with pytest.raises(ValueError, match="^" + re.escape(
            "Validation errors found:\n    Found 1 abbreviation/numeral tokens missing an 'expansion'. Add them to the "
            "work configuration's expansions: 'M' at idx 9") + "$"):
        process_work.validate_csv_files(xml, tmp_path, work)


def test_a_capital_after_an_abbreviation_s_period_is_a_name_after_a_small_letter_and_either_after_a_capital(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">cum is tr. Pisone et L. Pisone.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", keep_default_na=False)
    assert list(zip(contents["word"], contents["properNounState"], contents["sentenceIdx"]))[2:10] == [
        ("tr", "", 0), (".", "", 0), ("Pisone", "1", 0), ("et", "0", 0), ("L", "", 0), (".", "", 0),
        ("Pisone", "2", 0), (".", "", 0)]


def test_morpheus_is_asked_about_the_words_and_neither_an_abbreviation_s_nor_a_numeral_s_letters(monkeypatch,
                                                                                                  tmp_path):
    asked = _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">Dat L. Pisoni XII.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK._replace(
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={4: True}))

    assert asked == [["dat", "Dat", "pisoni", "Pisoni"]]


def test_tr_and_pl_with_a_capital_first_letter_are_a_word_and_a_period(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">Pl. facit, Tr. est.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"], contents["sentenceIdx"])) == [
        ("Pl", TokenType.WORD, 0), (".", TokenType.PUNCTUATION, 0), ("facit", TokenType.WORD, 1),
        (",", TokenType.PUNCTUATION, 1), ("Tr", TokenType.WORD, 1), (".", TokenType.PUNCTUATION, 1),
        ("est", TokenType.WORD, 2), (".", TokenType.PUNCTUATION, 2)]


def _abbreviations_with_their_periods_in_sentence_0(*abbreviations: str) -> list:
    return [token for abbreviation in abbreviations
            for token in ((abbreviation, TokenType.ABBREVIATION, 0), (".", TokenType.PUNCTUATION, 0))]


def test_the_capitals_of_a_letter_s_greeting_are_abbreviations_with_periods_of_their_own_that_end_no_sentence(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">M. CICERO IMP. S. D. C. CVRIONI TR. PL.</l>'
                   '<l n="2">AP. CN. COS. COSS. CVR. DES. DESIG. DIC. IMP. ITER. LEG. MAX. PL. PLVR. PONT. PR. '
                   'PRAET. PROCOS. PROPR. PROQ. SER. TR. TRIB. VRB. est.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"], contents["sentenceIdx"])) == [
        *_abbreviations_with_their_periods_in_sentence_0("M"), ("CICERO", TokenType.WORD, 0),
        *_abbreviations_with_their_periods_in_sentence_0("IMP", "S", "D", "C"), ("CVRIONI", TokenType.WORD, 0),
        *_abbreviations_with_their_periods_in_sentence_0(
            "TR", "PL", "AP", "CN", "COS", "COSS", "CVR", "DES", "DESIG", "DIC", "IMP", "ITER", "LEG", "MAX", "PL",
            "PLVR", "PONT", "PR", "PRAET", "PROCOS", "PROPR", "PROQ", "SER", "TR", "TRIB", "VRB"),
        ("est", TokenType.WORD, 0), (".", TokenType.PUNCTUATION, 0)]


def test_the_capitals_of_the_dialogues_speakers_are_abbreviations_with_periods_of_their_own_that_end_no_sentence(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina('<div type="textpart" subtype="poem" n="1"><l n="1">ATT. CIC. LUC. PH. SC. VA. est.</l></div>')

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["tokenType"], contents["sentenceIdx"])) == [
        *_abbreviations_with_their_periods_in_sentence_0("ATT", "CIC", "LUC", "PH", "SC", "VA"),
        ("est", TokenType.WORD, 0), (".", TokenType.PUNCTUATION, 0)]


_EPISTULAE = _carmina('<div type="textpart" subtype="letter" n="1"><label rend="opener"> <seg rend="dateline">Scr. '
                      'Romae a. <date when="-0065">689 (65)</date>.</seg> <seg rend="salute">Cicero Attico '
                      'salutem</seg></label><div type="textpart" subtype="section" n="1"><p>Ita est</p></div></div>'
                      '<div type="textpart" subtype="letter" n="2"><div type="textpart" subtype="section" n="1">'
                      '<p>Roma est.</p></div></div>')
_EPISTULAE_WORK = _CARMEN_WORK._replace(cited_division_subtypes=('book', 'letter', 'section'))


_EPISTULAE_DIERUM = _carmina(
    '<div type="textpart" subtype="letter" n="1"><div type="textpart" subtype="section" n="1">'
    '<p>Idibus Novembribus veni.</p></div></div>'
    '<div type="textpart" subtype="letter" n="2"><div type="textpart" subtype="section" n="1">'
    '<p>Kalendis Novembribus veni. Postea a. d. vii Actium.</p></div></div>')
_EPISTULAE_DIERUM_WORK = _EPISTULAE_WORK._replace(expansions={9: 'ante', 11: 'diem'})


def test_a_count_takes_the_reference_of_a_day_before_it_in_its_letter_across_its_sentences(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_EPISTULAE_DIERUM, tmp_path, _EPISTULAE_DIERUM_WORK._replace(
        idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={9: 4}))

    assert _roman_days(tmp_path) == [_day(0, 1, 0, 'ides', 11, 0, 11, 13), _day(4, 5, 0, 'kalends', 11, 0, 11, 1),
                                     _day(9, 13, 0, 'kalends', 11, -6, 10, 26)]


def test_a_month_of_another_letter_is_a_problem_of_the_configuration(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    epistulae = _EPISTULAE_DIERUM.replace('Postea a. d. vii Actium.', 'Postea Idibus abii.')

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(epistulae, tmp_path, _EPISTULAE_WORK._replace(
            idx_of_the_month_by_idx_of_the_day_s_first_token={9: 1}))

    assert str(raised.value).splitlines()[1:] == [
        "    urn:cts:latinLit:fict001.fict001.fict-lat1" + _month_by_hand('Idibus', 9, "none", ", not 1", "1.2.1")]


def test_a_link_to_a_day_of_another_letter_is_a_problem_of_the_configuration(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError) as raised:
        process_work.process_verse(_EPISTULAE_DIERUM, tmp_path, _EPISTULAE_DIERUM_WORK._replace(
            idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={9: 0}))

    assert str(raised.value).splitlines()[1:] == [
        "    urn:cts:latinLit:fict001.fict001.fict-lat1 1.2.1: "
        "idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token links 'a. d. vii' (idx 9) to idx 0, "
        "which isn't the first token of a day before it in its letter"]


@pytest.mark.parametrize("epistulae", [_EPISTULAE, _EPISTULAE.replace('rend="', 'type="')],
                         ids=["by their rend", "by their type"])
def test_a_letter_s_greeting_is_its_title_its_dateline_a_note_with_a_date_over_it_and_the_letter_starts_a_sentence(
        monkeypatch, tmp_path, epistulae):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(epistulae, tmp_path, _EPISTULAE_WORK)
    process_work.validate_csv_files(epistulae, tmp_path, _EPISTULAE_WORK)

    assert _subdivision_rows(tmp_path) == [
        ("BOOK", 0, None, 0, 7, "1"), ("LETT", 0, "BOOK", 0, 4, "1"), ("TITL", 0, "LETT", 0, 2, None),
        ("SECT", 0, "LETT", 3, 4, "1"), ("PARA", 0, "SECT", 3, 4, None), ("LETT", 1, "BOOK", 5, 7, "2"),
        ("SECT", 0, "LETT", 5, 7, "1"), ("PARA", 0, "SECT", 5, 7, None)]
    assert pd.read_csv(tmp_path / "work_content_supplementary.csv", dtype=str).drop(
        columns="workId").values.tolist() == [["NOTE", "0", "0", "4", "Scr. Romae a. 689 (65)."],
                                              ["DATE", "0", "0", "4", "-0065"]]
    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["sentenceIdx"])) == [
        ("Cicero", 0), ("Attico", 0), ("salutem", 0), ("Ita", 1), ("est", 1), ("Roma", 2), ("est", 2), (".", 2)]


@pytest.mark.parametrize("attribute", ["rend", "type"])
def test_a_lost_passage_in_a_dateline_is_nothing_in_its_note_and_no_token(monkeypatch, tmp_path, attribute):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina(f'<div type="textpart" subtype="letter" n="9">\n<label {attribute}="opener">\n'
                   f'<seg {attribute}="dateline">Scr. Romae. in. Quint., <gap reason="lost" rend=" . . . "/> , ut '
                   f'videtur a. <date when="-0043">711 (43)</date>.</seg>\n<seg {attribute}="salute">Cicero Bruto '
                   'salutem</seg> </label>\n<div type="textpart" subtype="section" n="1">\n'
                   '<p rend="align(indent)"> fungerer eo officio.</p></div></div>')

    process_work.process_verse(xml, tmp_path, _EPISTULAE_WORK)
    process_work.validate_csv_files(xml, tmp_path, _EPISTULAE_WORK)

    assert pd.read_csv(tmp_path / "work_content_supplementary.csv", dtype=str).drop(
        columns="workId").values.tolist() == [
        ["NOTE", "0", "0", "6", "Scr. Romae. in. Quint.,  , ut videtur a. 711 (43)."], ["DATE", "0", "0", "6", "-0043"]]


@pytest.mark.parametrize("greeting, words", [
    ('CAESAR IMP. CICERONI IMP. salutem DIC.',
     [("Misit", 0), (":", 0), ("CAESAR", 0), ("IMP", 0), (".", 0), ("CICERONI", 0), ("IMP", 0), (".", 0),
      ("salutem", 0), ("DIC", 0), (".", 0), ("recte", 1), ("auguraris", 1), (".", 1)]),
    ('MATIVS ET TREBATIVS CICERONI IMP. salutem',
     [("Misit", 0), (":", 0), ("MATIVS", 0), ("ET", 0), ("TREBATIVS", 0), ("CICERONI", 0), ("IMP", 0), (".", 0),
      ("salutem", 0), ("recte", 1), ("auguraris", 1), (".", 1)]),
    ('CICERO DOLABELLAE COS. suo.',
     [("Misit", 0), (":", 0), ("CICERO", 0), ("DOLABELLAE", 0), ("COS", 0), (".", 0), ("suo", 0), (".", 0),
      ("recte", 1), ("auguraris", 1), (".", 1)]),
], ids=["a greeting that ends with an abbreviation", "a greeting that ends with salutem",
        "a greeting that ends with a period"])
def test_the_word_after_an_opener_inside_a_paragraph_starts_a_sentence_with_a_period_before_it_or_without(
        monkeypatch, tmp_path, greeting, words):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    xml = _carmina(_poem("1", f'<p>Misit: <quote><label rend="opener"><seg rend="salute">{greeting}</seg></label> '
                              f'recte auguraris.</quote></p>'))

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["sentenceIdx"])) == words


def test_the_word_after_an_opener_inside_a_paragraph_may_start_with_a_capital(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {"rurene": _entry("rus", ("ru_r", "e"))})
    _macronizer_echoes(monkeypatch)
    xml = _carmina(_poem("1", '<p>Misit: <quote><label rend="opener"><seg rend="salute">HIRTIVS CICERONI suo '
                              'salutem</seg></label> Rurene redierim.</quote></p>'))

    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"properNounState": "Int64"})
    assert list(zip(contents["word"], contents["properNounState"]))[6:] == [
        ("Rurene", ProperNounState.NO), ("redierim", ProperNounState.NO), (".", pd.NA)]


_ORATIONES = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Orationes</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><head>Orationes</head>
    <div type="textpart" subtype="speech" n="1"><head>Oratio prima</head>
      <div type="textpart" subtype="section" n="1"><p>Quo usque tandem</p></div>
    </div>
    <div type="textpart" subtype="speech" n="2">
      <div type="textpart" subtype="section" n="1"><p>Abiit.</p></div>
    </div>
  </div></body></text>
</TEI>"""
_ORATIONES_WORK = _CARMEN_WORK._replace(cited_division_subtypes=('speech', 'section'))


def test_a_speech_of_a_collection_is_an_oration_with_its_label_and_starts_a_sentence(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_ORATIONES, tmp_path, _ORATIONES_WORK)
    process_work.validate_csv_files(_ORATIONES, tmp_path, _ORATIONES_WORK)

    assert _subdivision_rows(tmp_path) == [
        ("ORAT", 0, None, 0, 4, "1"), ("TITL", 0, "ORAT", 0, 1, None), ("SECT", 0, "ORAT", 2, 4, "1"),
        ("PARA", 0, "SECT", 2, 4, None), ("ORAT", 1, None, 5, 6, "2"), ("SECT", 0, "ORAT", 5, 6, "1"),
        ("PARA", 0, "SECT", 5, 6, None)]
    contents = pd.read_csv(tmp_path / "work_contents.csv")
    assert list(zip(contents["word"], contents["sentenceIdx"])) == [
        ("Oratio", 0), ("prima", 0), ("Quo", 1), ("usque", 1), ("tandem", 1), ("Abiit", 2), (".", 2)]


def test_a_list_of_words_gets_the_macronizations_of_its_words_and_not_of_the_et_between_them(monkeypatch):
    _macronizer_answers(monkeypatch, [("et", "et", 0), (" ", " ", 0), ("Levis", "Lēvis", 0), (" ", " ", 0),
                                      ("et", "et", 0), (" ", " ", 0), ("Venere", "Venere", 2)])

    assert process_work._get_macronization_data_from_api({"Levis", "Venere"}) == {"Levis": ("Lēvis", 0),
                                                                                      "Venere": ("Venere", 2)}


@pytest.mark.parametrize("words, macronized, error", [
    ({"Levis", "Venere"}, [], "ran out before 'et'"),
    ({"Levis", "Venere"}, [("et", "et", 0), ("Levis", "Lēvis", 0), ("et", "et", 0)], "ran out before 'Venere'"),
    ({"Levis", "Venere"}, [("et", "et", 0), ("Levis", "Lēvis", 0), ("et", "et", 0), ("Venere", "Venere", 0),
                           ("et", "et", 0), ("Roma", "Rōma", 0)],
     "returned 2 more results than the text has tokens, from 'et'"),
    ({"Levis"}, [("Levis", "Lēvis", 0)], "Expected 'et', reconstructed 'Levis'"),
    ({"Levis"}, [("et", "et", 0), ("Levis", "Lēvis", 0), ("et", "et", 0)],
     "returned 1 more results than the text has tokens, from 'et'"),
    ({"Levis"}, [("et", "et", 0), ("Levis", "Lēvis", 0), (".", ".", 0)],
     "returned 1 more results than the text has tokens, from '.'"),
], ids=["no results", "fewer results", "more results", "without the first et", "one more et", "punctuation"])
def test_macronizer_results_for_a_list_of_words_that_dont_match_it_raise(monkeypatch, words, macronized, error):
    _macronizer_answers(monkeypatch, macronized)

    with pytest.raises(RuntimeError, match=error):
        process_work._get_macronization_data_from_api(words)


@pytest.mark.parametrize("word, parts, expected", [
    ("Venereque", [("Venere", "Venere", 0b10), ("que", "que", 0)], ("Venereque", 0b10)),
    ("respublica", [("res", "rēs", 0), ("publica", "pūblica", 0b1000000)], ("rēspūblica", 0b1000000000)),
], ids=["the host of an enclitic", "the second word of a compound"])
def test_each_part_of_a_word_that_the_macronizer_splits_keeps_its_uncertain_letters(monkeypatch, word, parts,
                                                                                     expected):
    _macronizer_answers(monkeypatch, [("et", "et", 0)] + parts)

    assert process_work._get_macronization_data_from_api({word}) == {word: expected}


# A capitalized i ("go!") mid-sentence, which the reader looks up as I before i, and the numeral I
_CARMEN_WITH_I = _CARMEN.replace('</l>\n  </div>', '</l>\n    <l n="4">et I et I.</l>\n  </div>')
_CARMEN_WITH_I_MACRONIZED = _CARMEN_MACRONIZED + [("et", "et", 0), ("I", "Ī", 0), ("et", "et", 0), ("I", "I", 0),
                                                  (".", ".", 0)]


def test_a_word_whose_own_macronization_comes_before_a_numeral_unambiguous_one_is_covered(monkeypatch, tmp_path):
    _process_carmen(monkeypatch, tmp_path, xml=_CARMEN_WITH_I, macronized=_CARMEN_WITH_I_MACRONIZED,
                    work=_CARMEN_WORK._replace(
                        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={16: False, 18: True},
                        period_ends_the_sentence_by_idx_of_the_numeral_before_it={18: True}, expansions={18: "ūnus"}))
    errors = []

    process_work.check_macronization_coverage(errors, pd.read_csv(tmp_path / "work_contents.csv"),
                                              pd.read_csv(tmp_path / "work_macronizations.csv"),
                                              pd.read_csv(tmp_path / "unambiguous_macronizations.csv"))

    assert (16, "Ī", 0) in _rows(tmp_path / "work_macronizations.csv", "workId")
    assert ("I", "I") in _rows(tmp_path / "unambiguous_macronizations.csv")
    assert errors == []


@pytest.mark.parametrize("word, token_type, proper_noun_state, keys, errors", [
    ("Roma", TokenType.WORD, ProperNounState.YES, ["roma"],
     ["Found 1 words missing a macronization entry entirely. Examples: 'Roma' (idx 0)"]),
    ("Levis", TokenType.WORD, ProperNounState.NO, ["Levis"],
     ["Found 1 words missing a macronization entry entirely. Examples: 'Levis' (idx 0)"]),
    ("Venere", TokenType.WORD, ProperNounState.EITHER, ["venere"], []),
    ("Fabula", TokenType.WORD, None, ["fabula"], []),
    ("XII", TokenType.NUMERAL, ProperNounState.NO, [], []),
], ids=["a name under the common word's key", "a common word under the name's key", "either under the common word's",
        "unknown under the common word's", "a numeral without any"])
def test_a_word_is_covered_by_the_unambiguous_macronization_that_the_reader_looks_it_up_by(
        word, token_type, proper_noun_state, keys, errors):
    contents = pd.DataFrame({"workId": ["w"], "idx": [0], "word": [word], "tokenType": [int(token_type)],
                             "properNounState": pd.array([proper_noun_state], dtype="Int64"), "expansion": [None]})
    found = []

    process_work.check_macronization_coverage(
        found, contents, pd.DataFrame(columns=["workId", "idx", "macronizedWord", "uncertaintyBitMask"]),
        pd.DataFrame({"word": keys, "macronizedWord": keys}, dtype=str))

    assert found == errors


@pytest.mark.parametrize("macronized, mask, errors", [
    ("Thrēissa", 128, []),
    ("Fictor", 63, []),
    ("Threissa", 256, ["Found 1 macronizations with an uncertain bit past their word's letters: "
                       "'Threissa' at index 0, mask 256"]),
], ids=["the last letter", "every letter of an unknown word", "a ninth letter of eight"])
def test_an_uncertainty_mask_marks_only_letters_of_its_word(macronized, mask, errors):
    found = []

    process_work.check_masks_within_their_words(
        found, pd.DataFrame({"workId": ["w"], "idx": [0], "macronizedWord": [macronized],
                             "uncertaintyBitMask": [mask]}))

    assert found == errors


def test_a_macronizer_answer_whose_mask_is_past_its_word_fails_validation(monkeypatch, tmp_path):
    iam_with_a_fourth_letter_uncertain = [("iam", "iam", 8) if word == "iam" else (word, macronized, mask)
                                          for word, macronized, mask in _CARMEN_MACRONIZED]
    _process_carmen(monkeypatch, tmp_path, macronized=iam_with_a_fourth_letter_uncertain)

    with pytest.raises(ValueError, match="1 macronizations with an uncertain bit past their word's letters: "
                                         "'jam' at index 13, mask 8"):
        process_work.validate_csv_files(_CARMEN, tmp_path, _CARMEN_WORK)


# The edition skips verse 3, and Morpheus has no analysis for Fictor
_CARMEN_WITH_A_GAP = _CARMEN.replace('<l n="3">iacere et iacere iam.</l>',
                                     '<l n="4">iacere et iacere iam.</l>\n    <l n="5">Fictor est.</l>')
_CARMEN_WITH_A_GAP_MACRONIZED = _CARMEN_MACRONIZED + [("Fictor", "Fictor", 0), ("est", "est", 0), (".", ".", 0)]


def test_verses_that_the_edition_numbers_with_a_gap_and_a_word_that_morpheus_doesnt_know_pass_validation(
        monkeypatch, tmp_path, caplog):
    _process_carmen(monkeypatch, tmp_path, xml=_CARMEN_WITH_A_GAP, macronized=_CARMEN_WITH_A_GAP_MACRONIZED)

    process_work.validate_csv_files(_CARMEN_WITH_A_GAP, tmp_path, _CARMEN_WORK)

    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv", dtype={"editionLabel": str})
    verses = subdivisions[subdivisions["typ"] == "VERS"]
    assert list(zip(verses["cnt"], verses["editionLabel"])) == [(0, "1"), (1, "2"), (2, "4"), (3, "5")]
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR] == []
    assert "'Fictor' is morphologically un-analyzable" in caplog.text
    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"properNounState": "Int64"})
    # Without an analysis, at the start of a verse, the capital may be the verse's
    assert list(contents.loc[contents["word"] == "Fictor", "properNounState"]) == [ProperNounState.EITHER]


def test_a_word_that_morpheus_cant_be_asked_about_raises_instead_of_getting_no_state(monkeypatch, tmp_path):
    def post(url, json, params, timeout):
        raise requests.exceptions.ConnectionError("No answer from Morpheus")

    monkeypatch.setattr(requests, "post", post)
    _macronizer_answers(monkeypatch, _CARMEN_MACRONIZED)

    with pytest.raises(requests.exceptions.ConnectionError):
        process_work.process_verse(_CARMEN, tmp_path, _CARMEN_WORK)
    assert list(tmp_path.iterdir()) == []


_TWO_LOST_VERSES = """<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div subtype="book" n="1">
  <div subtype="poem" n="1">
    <l n="1">Roma est.</l><l n="2"><gap reason="lost"/></l><l n="3">Roma est.</l><l n="4"><gap reason="lost"/></l>
  </div></div></body></text></TEI>"""
_TWO_LOST_VERSES_CONTENTS = [{"idx": idx, "word": word}
                             for idx, word in enumerate(["Roma", "est", ".", None, "Roma", "est", ".", None])]
_TWO_LOST_VERSES_SUBDIVISIONS = [{"typ": "VERS", "name": None, "fromIndex": idx, "toIndex": idx} for idx in (3, 7)]
_TWO_LOST_VERSES_GAPS = [{"typ": "GAP", "fromIndex": idx, "toIndex": idx} for idx in (3, 7)]


@pytest.mark.parametrize("contents, subdivisions, supplementary, errors", [
    (_TWO_LOST_VERSES_CONTENTS, _TWO_LOST_VERSES_SUBDIVISIONS, _TWO_LOST_VERSES_GAPS, []),
    (_TWO_LOST_VERSES_CONTENTS, _TWO_LOST_VERSES_SUBDIVISIONS, _TWO_LOST_VERSES_GAPS[:1],
     ["Expected exactly one supplementary entry for gap tag at idx 7, found 0"]),
    (_TWO_LOST_VERSES_CONTENTS, _TWO_LOST_VERSES_SUBDIVISIONS[:1], _TWO_LOST_VERSES_GAPS,
     ["Expected exactly one subdivision entry for gap tag at idx 7, found 0"]),
    (_TWO_LOST_VERSES_CONTENTS[:7], _TWO_LOST_VERSES_SUBDIVISIONS[:1], _TWO_LOST_VERSES_GAPS[:1],
     ["Mismatch between the number of <gap> tags and the number of empty content entries."]),
    (_TWO_LOST_VERSES_CONTENTS,
     [{"typ": "PARA", "name": None, "fromIndex": 0, "toIndex": 7}, {"typ": "VERS", "name": None, "fromIndex": 2,
                                                                    "toIndex": 3},
      {"typ": "VERS", "name": None, "fromIndex": 7, "toIndex": 7}], _TWO_LOST_VERSES_GAPS, []),
    (_TWO_LOST_VERSES_CONTENTS,
     [{"typ": "VERS", "name": None, "fromIndex": 2, "toIndex": 3}, {"typ": "PARA", "name": None, "fromIndex": 3,
                                                                    "toIndex": 7}], _TWO_LOST_VERSES_GAPS,
     ["The verses and paragraphs around the gap tag at idx 3 overlap without one holding the other."]),
], ids=["both gaps", "the second gap without its gap entry", "the second gap without its verse",
        "the second gap without its token", "both gaps in a verse inside a paragraph",
        "a gap in a verse and a paragraph that overlap"])
def test_every_gap_has_its_empty_token_its_verse_and_its_gap_entry(contents, subdivisions, supplementary, errors):
    found = []

    process_work.validate_gap_tags(found, _TWO_LOST_VERSES, subdivisions, contents, supplementary)

    assert found == errors


_ORATIO = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Oratio</title><author>Fictor</author></titleStmt>
  </fileDesc><encodingDesc><refsDecl><cRefPattern><p>This pattern extracts sections</p></cRefPattern></refsDecl>
  </encodingDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">
    <div type="textpart" subtype="chapter" n="1">
      <div type="textpart" subtype="section" n="1">
        <p>Levis <add>et</add> <sic>iace</sic><note><p>est</p> <gap reason="lost"/> A</note> est.</p>
      </div>
      <div type="textpart" subtype="section" n="2">
        <p><choice> <abbr>L.</abbr> <expan>L<ex>ucius</ex> </expan> </choice> <q rend="single">iam</q>
        <gap reason="lost"/> est.</p>
      </div>
    </div>
  </div></div></body></text>
</TEI>"""
_ORATIO_WORK = _COMMENTARIUS_WORK._replace(expansions={5: 'Lūcius'},
                                           notes_checked_against_the_page=[('1.1.1', 'est A')])


class _CheckedRows(NamedTuple):
    subdivisions: list
    contents: list
    supplementary: list


def _checked_rows(output_dir) -> _CheckedRows:
    return _CheckedRows(
        subdivisions=pd.read_csv(output_dir / "work_content_subdivisions.csv").to_dict('records'),
        contents=pd.read_csv(output_dir / "work_contents.csv").to_dict('records'),
        supplementary=pd.read_csv(output_dir / "work_content_supplementary.csv").to_dict('records'))


@pytest.fixture
def oratio(monkeypatch, tmp_path) -> _CheckedRows:
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_ORATIO, tmp_path, _ORATIO_WORK)
    return _checked_rows(tmp_path)


def _block_and_gap_errors(subdivisions, contents, supplementary) -> list:
    errors = []
    process_work.validate_gap_tags(errors, _ORATIO, subdivisions, contents, supplementary)
    process_work.validate_blocks(errors, _ORATIO, subdivisions, contents, _ORATIO_WORK)
    return errors


def test_validation_leaves_out_the_header_notes_and_expansions(oratio):
    assert [subdivision["name"] for subdivision in oratio.subdivisions if subdivision["typ"] == "PARA"] == [
        "Levis et iace est.", "L. ‘iam’ [...] est."]
    assert _block_and_gap_errors(*oratio) == []


@pytest.mark.parametrize("paragraph, text", [
    ('<p><choice> <abbr>L.</abbr> <expan>L<ex>ucio</ex> </expan> </choice> Sulla, quem honoris causa nomino</p>',
     'L. Sulla, quem honoris causa nomino'),
    ('<p><abbr>locutu\'s<expan> <ex>locutus es</ex> </expan></abbr> ilico</p>', "locutu's ilico"),
], ids=["a choice with spaces between its readings", "an expansion inside its abbreviation"])
def test_validation_reads_an_abbreviation_as_printed_without_its_expansion(paragraph, text):
    element = ET.fromstring(paragraph.replace('<p>', f'<p xmlns="{process_work.TEI_NAMESPACE}">', 1))

    assert process_work._expected_items(element, process_work._QuotationChains({}, set()), False) == list(text)


def test_validation_reads_an_apostrophe_before_a_capital_s_as_the_configuration_says_and_not_as_a_contraction():
    assert process_work._reading_of_printed_mark(list("et'S"), 2, process_work.UnsettledMark.OPENS, 2, []) == \
        process_work._ExpectedQuotationMark('single', True)


def _paragraph_renamed(name, to):
    return lambda subdivisions, contents: (
        [dict(subdivision, name=to) if subdivision["name"] == name else subdivision for subdivision in subdivisions],
        contents)


def _first_block_that_differs(in_the_edition: str, in_the_subdivisions: str) -> str:
    return ("The edition's verses, paragraphs, titles and speakers differ from the subdivisions'. The first that "
            f"differs: the edition has {in_the_edition}, and the subdivisions have {in_the_subdivisions}.")


_ORATIO_S_SECOND_PARAGRAPH = "the <p> 'L. ‘iam’ [...] est.'"


@pytest.mark.parametrize("damage, errors", [
    (lambda subdivisions, contents: ([subdivision for subdivision in subdivisions
                                      if subdivision["name"] != "L. ‘iam’ [...] est."], contents),
     ["Expected exactly one subdivision entry for gap tag at idx 10, found 0",
      _first_block_that_differs(_ORATIO_S_SECOND_PARAGRAPH, "no more")]),
    (lambda subdivisions, contents: ([dict(subdivision, typ="VERS") if subdivision["name"] == "L. ‘iam’ [...] est."
                                      else subdivision for subdivision in subdivisions], contents),
     [_first_block_that_differs(_ORATIO_S_SECOND_PARAGRAPH, "the VERS 'L. ‘iam’ [...] est.' at 1.1.2 (idx 5)")]),
    (_paragraph_renamed("Levis et iace est.", to="et iace est."),
     [_first_block_that_differs("the <p> 'Levis et iace est.'", "the PARA 'et iace est.' at 1.1.1 (idx 0)")]),
    (_paragraph_renamed("Levis et iace est.", to="Levis et iacere est."),
     [_first_block_that_differs("the <p> 'Levis et iace est.'", "the PARA 'Levis et iacere est.' at 1.1.1 (idx 0)")]),
    (_paragraph_renamed("Levis et iace est.", to="Levis iace est."),
     [_first_block_that_differs("the <p> 'Levis et iace est.'", "the PARA 'Levis iace est.' at 1.1.1 (idx 0)")]),
    (_paragraph_renamed("Levis et iace est.", to="Levis et est."),
     [_first_block_that_differs("the <p> 'Levis et iace est.'", "the PARA 'Levis et est.' at 1.1.1 (idx 0)")]),
    (_paragraph_renamed("L. ‘iam’ [...] est.", to="L. “” [...] est."),
     [_first_block_that_differs(_ORATIO_S_SECOND_PARAGRAPH, "the PARA 'L. “” [...] est.' at 1.1.2 (idx 5)")]),
    (lambda subdivisions, contents: (subdivisions, [token for token in contents if not pd.isnull(token["word"])]),
     ["Mismatch between the number of <gap> tags and the number of empty content entries."]),
    (lambda subdivisions, contents: (subdivisions, [*contents, {"idx": len(contents), "word": float("nan")}]),
     ["Mismatch between the number of <gap> tags and the number of empty content entries.",
      "Expected exactly one subdivision entry for gap tag at idx 13, found 0",
      "Expected exactly one supplementary entry for gap tag at idx 13, found 0"]),
], ids=["a paragraph left out", "a paragraph written as a verse", "a word left out", "a word changed",
        "the text of an <add> lost", "the text of a <sic> lost", "the text of a <q> lost", "a lost passage dropped",
        "a lost passage too many"])
def test_validation_refuses_paragraphs_or_lost_passages_that_the_walker_lost_or_changed(oratio, damage, errors):
    subdivisions, contents, supplementary = oratio
    damaged_subdivisions, damaged_contents = damage(subdivisions, contents)

    assert _block_and_gap_errors(damaged_subdivisions, damaged_contents, supplementary) == errors


_CITATA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Citata</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">
    <div type="textpart" subtype="chapter" n="1">
      <div type="textpart" subtype="section" n="1">
        <p>"Feliciter!" succlamans, dixit <q rend="single">ave</q> et.</p>
      </div>
      <div type="textpart" subtype="section" n="2"><p>“Suspiciones <q>te</q> ne dicat.” Locutu's, talin' iam.</p></div>
      <div type="textpart" subtype="section" n="3"><p>"Ait <q>iam</q> et."</p></div>
    </div>
    <div type="textpart" subtype="chapter" n="2">
      <head>Dicta <q>alia <q>vera</q></q></head>
      <div type="textpart" subtype="section" n="1">
        <p>
          Dixit <gap reason="lost"/> <q>vale</q> et<note>Cf. <q>salve</q>.</note> <q rend="merge">abiit.</q></p>
      </div>
    </div>
  </div></div></body></text>
</TEI>"""
# The edition opens three quotations with double marks, two of them straight, and one with single ones, by its rend.
# The characters around them don't say that talin' is an apostrophe, and code can't follow straight marks, so the
# configuration says that ave isn't inside them and the last iam is. The second chapter's title holds a quotation
# inside another, and its paragraph, which starts with whitespace, a quotation after a lost passage that goes on
# after a note with a quotation of its own
_CITATA_WORK = _COMMENTARIUS_WORK._replace(
    expansions={21: 'locūtus', 23: 'es'}, unsettled_printed_marks={26: process_work.UnsettledMark.APOSTROPHE},
    quotations_inside_printed_marks_by_idx_of_the_opening_mark={7: False, 31: True})


def _process_citata(monkeypatch, output_dir, work=_CITATA_WORK):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_CITATA, output_dir, work)


@pytest.fixture
def citata(monkeypatch, tmp_path) -> _CheckedRows:
    _process_citata(monkeypatch, tmp_path)
    return _checked_rows(tmp_path)


def test_a_tagged_quotation_gets_the_work_s_marks_and_printed_marks_become_typographic_and_apostrophes_straight(
        citata):
    subdivisions, contents, _ = citata

    assert [subdivision["name"] for subdivision in subdivisions if subdivision["typ"] == "PARA"] == [
        "“Feliciter!” succlamans, dixit “ave” et.", "“Suspiciones ‘te’ ne dicat.” Locutu's, talin' iam.",
        "“Ait ‘iam’ et.”", "Dixit [...] “vale et abiit.”"]
    assert [token["word"] for token in contents if token["tokenType"] == int(TokenType.PUNCTUATION)] == [
        "“", "!", "”", ",", "“", "”", ".", "“", "‘", "’", ".", "”", "'", ",", "'", ".", "“", "‘", "’", ".", "”",
        "“", "‘", "’", "”", "“", ".", "”"]
    assert _citata_block_and_gap_errors(*citata) == []


def test_a_title_s_marks_are_in_the_name_of_its_division_too_and_a_note_s_quotation_is_in_no_chain(citata):
    subdivisions, _, supplementary = citata

    assert [(subdivision["typ"], subdivision["name"]) for subdivision in subdivisions
            if subdivision["typ"] in ("CHAP", "TITL") and not pd.isnull(subdivision["name"])] == [
        ("CHAP", "Dicta “alia ‘vera’”"), ("TITL", "Dicta “alia ‘vera’”")]
    assert [entry["val"] for entry in supplementary if entry["typ"] == "NOTE"] == ["Cf. salve."]


def test_a_work_whose_configuration_doesnt_say_what_a_printed_mark_is_raises_and_writes_nothing(monkeypatch,
                                                                                                 tmp_path):
    with pytest.raises(ValueError, match=re.escape(
            f"{_CITATA_WORK.edition_urn} 1.1.2: unsettled_printed_marks must say whether the ' at idx 26, in "
            f"\"Locutu's, talin' iam.\", opens, closes or is an apostrophe")):
        _process_citata(monkeypatch, tmp_path, _CITATA_WORK._replace(unsettled_printed_marks={}))
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize("mark", ['«', '»', '„', '`'])
def test_a_mark_that_no_edition_prints_fails_the_work_and_writes_nothing(monkeypatch, tmp_path, mark):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError, match=re.escape(
            f"{_CITATA_WORK.edition_urn} 1.2.1: the {mark} at idx 46, in 'Dixit pristina{mark} fortunae', is a "
            f"mark that no edition prints")):
        process_work.process_verse(_CITATA.replace('Dixit <gap', f'Dixit pristina{mark} fortunae <gap'), tmp_path,
                                   _CITATA_WORK)
    assert not any(tmp_path.iterdir())


def _citata_block_and_gap_errors(subdivisions, contents, supplementary) -> list:
    errors = []
    process_work.validate_gap_tags(errors, _CITATA, subdivisions, contents, supplementary)
    process_work.validate_blocks(errors, _CITATA, subdivisions, contents, _CITATA_WORK)
    return errors


# A quotation that goes on in the next section, after a heading in another language with a quotation of its own
_CONTINUATA = """<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Continuata</title><author>Fictor</author></titleStmt>
  </fileDesc></teiHeader>
  <text><body><div type="edition"><div type="textpart" subtype="book" n="1">
    <div type="textpart" subtype="chapter" n="1">
      <div type="textpart" subtype="section" n="1"><p>Ait <q>ave</q> et.</p></div>
      <div type="textpart" subtype="section" n="2">
        <head xml:lang="eng">The <q>second</q></head>
        <p><q rend="merge">vale</q> inquit.</p>
      </div>
    </div>
  </div></div></body></text>
</TEI>"""


def test_a_quotation_in_a_heading_in_another_language_is_in_no_chain_of_the_checks_either(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_CONTINUATA, tmp_path, _COMMENTARIUS_WORK)
    subdivisions, contents, supplementary = _checked_rows(tmp_path)
    errors = []

    process_work.validate_gap_tags(errors, _CONTINUATA, subdivisions, contents, supplementary)
    process_work.validate_blocks(errors, _CONTINUATA, subdivisions, contents, _COMMENTARIUS_WORK)

    assert [subdivision["name"] for subdivision in subdivisions if subdivision["typ"] == "PARA"] == [
        "Ait “ave et.", "vale” inquit."]
    assert errors == []


def _first_paragraph_renamed(subdivisions, to):
    return [dict(subdivision, name=to) if subdivision["name"] == "“Feliciter!” succlamans, dixit “ave” et."
            else subdivision for subdivision in subdivisions]


_CITATA_S_FIRST_PARAGRAPH = "the <p> '“Feliciter!” succlamans, dixit “ave” et.'"


@pytest.mark.parametrize("damage, errors", [
    (lambda subdivisions, contents: (
        _first_paragraph_renamed(subdivisions, to="Feliciter!” succlamans, dixit “ave” et."), contents[1:]),
     ["The edition's text has 20 quotation marks and apostrophes, and the contents 19."]),
    (lambda subdivisions, contents: (
        _first_paragraph_renamed(subdivisions, to="““Feliciter!” succlamans, dixit “ave” et."), contents),
     [_first_block_that_differs(_CITATA_S_FIRST_PARAGRAPH,
                                "the PARA '““Feliciter!” succlamans, dixit “ave” et.' at 1.1.1 (idx 0)")]),
    (lambda subdivisions, contents: (
        _first_paragraph_renamed(subdivisions, to="“Feliciter!” succlamans, dixit “ave et”."), contents),
     [_first_block_that_differs(_CITATA_S_FIRST_PARAGRAPH,
                                "the PARA '“Feliciter!” succlamans, dixit “ave et”.' at 1.1.1 (idx 0)")]),
    (lambda subdivisions, contents: (
        _first_paragraph_renamed(subdivisions, to="‘Feliciter!” succlamans, dixit “ave” et."),
        [{**contents[0], "word": "‘"}, *contents[1:]]),
     [_first_block_that_differs(_CITATA_S_FIRST_PARAGRAPH,
                                "the PARA '‘Feliciter!” succlamans, dixit “ave” et.' at 1.1.1 (idx 0)")]),
    (lambda subdivisions, contents: (subdivisions, [{**contents[0], "idx": len(contents)}, *contents]),
     ["The edition's text has 20 quotation marks and apostrophes, and the contents 21."]),
], ids=["a mark lost", "a mark added", "a mark moved", "a mark of the wrong style", "a mark's token added"])
def test_validation_refuses_quotation_marks_that_the_walker_lost_added_moved_or_gave_the_wrong_style(
        citata, damage, errors):
    subdivisions, contents, supplementary = citata
    damaged_subdivisions, damaged_contents = damage(subdivisions, contents)

    assert _citata_block_and_gap_errors(damaged_subdivisions, damaged_contents, supplementary) == errors


@pytest.mark.parametrize("damage, error", [
    (lambda contents: [token for token in contents if token["word"] != "“"],
     "The edition's text has 2 quotation marks and apostrophes, and the contents 1."),
    (lambda contents: [*contents, {"idx": len(contents), "word": "“"}],
     "The edition's text has 2 quotation marks and apostrophes, and the contents 3."),
], ids=["a mark's token lost", "a mark's token added"])
def test_validation_counts_the_tokens_of_the_marks(structures, damage, error):
    subdivisions, contents, _ = _checked_rows(structures)
    errors = []

    process_work.validate_blocks(errors, _STRUCTURES, subdivisions, damage(contents), _CARMEN_WORK)

    assert errors == [error]


_PREFACE_IN_PROSE = '<div type="textpart" subtype="poem" n="pr"><p>Levis est.</p></div>'
_POEM_AFTER_THE_PREFACE = """<div type="textpart" subtype="poem" n="1">
      <head>Carmen iam</head>
      <l n="1">Roma est.</l>
      <l n="2">Levis <q>et</q> iam.</l>
      <l n="3">Roma est.</l>
      <sp><speaker>Fictor</speaker><l n="4">Est levis.</l></sp>
      <l n="5">Iam est.</l>
    </div>"""
_MIXTA = _carmina(_PREFACE_IN_PROSE + _POEM_AFTER_THE_PREFACE)


def _process_mixta(monkeypatch, output_dir, xml=_MIXTA):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(xml, output_dir, _CARMEN_WORK)


def test_validation_takes_a_title_s_text_from_the_division_that_it_heads_since_its_own_row_is_spelled_like_its_tokens(
        monkeypatch, tmp_path):
    _process_mixta(monkeypatch, tmp_path)

    process_work.validate_csv_files(_MIXTA, tmp_path, _CARMEN_WORK)

    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv")
    assert [(typ, name) for typ, name in zip(subdivisions["typ"], subdivisions["name"]) if not pd.isna(name)] == [
        ("PARA", "Levis est."), ("POEM", "Carmen iam"), ("TITL", "Carmen jam"), ("VERS", "Roma est."),
        ("VERS", "Levis “et” iam."), ("VERS", "Roma est."), ("SPCH", "Fictor"), ("TITL", "Fictor"),
        ("VERS", "Est levis."), ("VERS", "Iam est.")]


@pytest.mark.parametrize("written, in_the_edition, in_the_subdivisions", [
    (_MIXTA.replace('<q>et</q> iam.', '<q>et</q> est.'),
     "the <l> 'Levis “et” iam.'", "the VERS 'Levis “et” est.' at 1.1.2 (idx 8)"),
    (_MIXTA.replace('<q>et</q> iam.', '<q>et iam.</q>'),
     "the <l> 'Levis “et” iam.'", "the VERS 'Levis “et iam.”' at 1.1.2 (idx 8)"),
    (_MIXTA.replace('<q>et</q>', '<q rend="single">et</q>'),
     "the <l> 'Levis “et” iam.'", "the VERS 'Levis ‘et’ iam.' at 1.1.2 (idx 8)"),
    (_MIXTA.replace('<l n="1">Roma est.</l>', '<l n="1">Levis <q>et</q> iam.</l>').replace(
        '<l n="2">Levis <q>et</q> iam.</l>', '<l n="2">Roma est.</l>'),
     "the <l> 'Roma est.'", "the VERS 'Levis “et” iam.' at 1.1.1 (idx 5)"),
    (_MIXTA.replace('<l n="3">Roma est.</l>', ''),
     "the <l> 'Roma est.'", "the TITL of the division named 'Fictor' at 1.1.4 (idx 14)"),
    (_MIXTA.replace('<l n="5">Iam est.</l>', ''), "the <l> 'Iam est.'", "no more"),
    (_MIXTA.replace('<l n="5">Iam est.</l>', '<l n="5">Iam est.</l><l n="6">Est.</l>'),
     "no more", "the VERS 'Est.' at 1.1.6 (idx 24)"),
    (_carmina(_POEM_AFTER_THE_PREFACE + _PREFACE_IN_PROSE),
     "the <p> 'Levis est.'", "the TITL of the division named 'Carmen iam' at 1.1 (idx 0)"),
    (_MIXTA.replace('<head>Carmen iam</head>', '<head>Carmen</head>'),
     "the <head> 'Carmen iam'", "the TITL of the division named 'Carmen' at 1.1 (idx 3)"),
    (_MIXTA.replace('<speaker>Fictor</speaker>', '<speaker>Fictrix</speaker>'),
     "the <speaker> 'Fictor'", "the TITL of the division named 'Fictrix' at 1.1.4 (idx 17)"),
], ids=["a word of a verse changed", "a quotation mark moved", "a quotation mark of the other pair",
        "two verses swapped", "one of two verses with the same text left out", "the last verse left out",
        "a verse too many", "the preface after the poem", "a word of a title lost", "another speaker"])
def test_validation_names_the_first_verse_paragraph_title_or_speaker_that_differs_from_its_row(
        monkeypatch, tmp_path, written, in_the_edition, in_the_subdivisions):
    _process_mixta(monkeypatch, tmp_path, xml=written)

    with pytest.raises(ValueError, match="^" + re.escape(
            "Validation errors found:\n    The edition's verses, paragraphs, titles and speakers differ from the "
            f"subdivisions'. The first that differs: the edition has {in_the_edition}, and the subdivisions have "
            f"{in_the_subdivisions}.") + "$"):
        process_work.validate_csv_files(_MIXTA, tmp_path, _CARMEN_WORK)


def _poem(n: str, blocks: str) -> str:
    return f'<div type="textpart" subtype="poem" n="{n}">{blocks}</div>'


@pytest.mark.parametrize("xml, work, names", [
    (_carmina(_poem("1", '<p>Roma est.</p><p> <gap reason="lost"/>  </p>')), _CARMEN_WORK,
     [("PARA", "Roma est."), ("PARA", "[...]")]),
    (_carmina(_poem("1", '<l n="1">Roma est.</l><l n="2"><gap reason="lost"/></l>')), _CARMEN_WORK,
     [("VERS", "Roma est."), ("VERS", "[...]")]),
    (_carmina(_poem("1", '<l n="1">Roma <gap reason="omitted"/> est.</l>')), _CARMEN_WORK,
     [("VERS", "Roma [...] est.")]),
    (_carmina(_poem("1", '<l n="1"><gap reason="lost"/>est iam.</l>')), _CARMEN_WORK, [("VERS", "[...]est iam.")]),
    (_carmina(_poem("1", '<l n="1">Roma est <gap reason="omitted"/>?<gap reason="omitted"/> </l>')), _CARMEN_WORK,
     [("VERS", "Roma est [...]?[...]")]),
    (_carmina(_poem("1", '<head>Roma et levis\n      </head><l n="1">Roma est.</l>')), _CARMEN_WORK,
     [("POEM", "Roma et levis"), ("TITL", "Roma et levis"), ("VERS", "Roma est.")]),
    (_carmina(_poem("1", '<head>Roma\n      et  levis</head><l n="1">Roma est.</l>')), _CARMEN_WORK,
     [("POEM", "Roma et levis"), ("TITL", "Roma et levis"), ("VERS", "Roma est.")]),
    (_carmina(_poem("1", '<l n="1">Roma  est\tiam.</l><p>Levis est\n      iam.</p>')), _CARMEN_WORK,
     [("VERS", "Roma est iam."), ("PARA", "Levis est iam.")]),
    (_carmina(_poem("1", '<head>Roma  <q>et</q> levis</head><l n="1"> Ait  <q>iam</q>\n      et.</l>')), _CARMEN_WORK,
     [("POEM", "Roma “et” levis"), ("TITL", "Roma “et” levis"), ("VERS", "Ait “iam” et.")]),
    (_carmina(_poem("1", '<l n="1">Roma est.</l>')).replace('<div type="edition">',
                                                             '<div type="edition"><head>Carmina</head>'),
     _CARMEN_WORK, [("VERS", "Roma est.")]),
    (_carmina(_poem("1", '<l n="1">M\'. Curius est.</l>')), _CARMEN_WORK._replace(expansions={0: 'Mānius'}),
     [("VERS", "M'. Curius est.")]),
    (_carmina(_poem("1", '<l n="1">dixit ‘ave’sed abiit</l>')),
     _CARMEN_WORK._replace(unsettled_printed_marks={3: process_work.UnsettledMark.CLOSES}),
     [("VERS", "dixit ‘ave’sed abiit")]),
    (_carmina(_poem("1", '<l n="1">"Ave." "Vale."</l><l n="2">‘Roma.’ ‘Est.’ ‘Levis.’</l>')
              + _poem("2", '<l n="1">Ait <q>iam</q> et.</l>')), _CARMEN_WORK,
     [("VERS", "“Ave.” “Vale.”"), ("VERS", "‘Roma.’ ‘Est.’ ‘Levis.’"), ("VERS", "Ait ‘iam’ et.")]),
    (_carmina(_poem("1", '<l n="1">"Ave Roma’ dixit <q>iam</q> et.</l>')),
     _CARMEN_WORK._replace(unsettled_printed_marks={3: process_work.UnsettledMark.CLOSES},
                           quotations_inside_printed_marks_by_idx_of_the_opening_mark={5: True}),
     [("VERS", "“Ave Roma’ dixit ‘iam’ et.")]),
    (_carmina(_poem("1", '<l n="1">Roma est.</l><note resp="editor">vulg. <l n="2"><del>Levis est.</del></l></note>'
                         '<l n="2">Iam est.</l>')),
     _CARMEN_WORK._replace(notes_checked_against_the_page=[('1.1', 'vulg. Levis est.')]),
     [("VERS", "Roma est."), ("VERS", "Iam est.")]),
    (_carmina(_poem("1", '<p>Roma <label type="alt_section">(9)</label> est <q>iam <label place="margin">(10)</label>'
                         ' levis</q>.</p>')), _CARMEN_WORK,
     [("PARA", "Roma est “iam levis”.")]),
    (_carmina(_poem("1", '<l n="1">Roma est.</l> <gap reason="omitted"/> <l><gap reason="lost"/></l>'
                         '<l n="2">Levis est.</l>')
              + _poem("2", '<head>Carmen</head><gap reason="lost"/><l n="1">Iam est.</l>')
              + _poem("3", '<p>Roma est.</p> <gap reason="lost"/>')), _CARMEN_WORK,
     [("VERS", "Roma est.[...][...]"), ("VERS", "Levis est."), ("POEM", "Carmen"), ("TITL", "Carmen"),
      ("VERS", "[...]Iam est."), ("PARA", "Roma est.[...]")]),
    (_carmina(_poem("1", '<head>Carmen</head> <head xml:lang="eng">Youths</head> <head>Primum</head><pb n="2"/>'
                         '<head>Levis</head><l n="1">Roma est.</l>')), _CARMEN_WORK,
     [("POEM", "Carmen Primum Levis"), ("TITL", "Carmen Primum Levis"), ("VERS", "Roma est.")]),
    (_carmina(_poem("1", '<l n="1">Roma est.</l>')).replace(
        '<div type="edition">', '<div type="commentary"><div type="textpart" subtype="book" n="1"><list type="simple">'
                                '<item>Praefatur poeta. <bibl n="Fict. 1.1">1</bibl></item></list></div></div>'
                                '<div type="edition"><head>Carmina</head> <head>Quae Prima Dicuntur</head> '
                                '<docAuthor>Fictor</docAuthor>'),
     _CARMEN_WORK, [("VERS", "Roma est.")]),
    (_carmina(_poem("1", '<lg><l n="1">Roma est.</l><gap reason="lost"/></lg>'
                         '<sp><speaker>Fictor</speaker><gap reason="lost"/><l n="2">Levis est.</l> <gap reason="lost"/>'
                         '</sp>')),
     _CARMEN_WORK,
     [("VERS", "Roma est.[...]"), ("SPCH", "Fictor"), ("TITL", "Fictor"), ("VERS", "[...]Levis est.[...]")]),
    (_carmina(_poem("1", '<l n="1">‘Roma.’ ‘Est.’ ‘Levis.’</l>')
              + _poem("2", '<p>Ut ait: <q><quote> <l>Roma est,</l> <l>levis.</l> </quote> <pb n="2"/> </q> et.</p>')),
     _CARMEN_WORK,
     [("VERS", "‘Roma.’ ‘Est.’ ‘Levis.’"), ("PARA", "Ut ait: ‘ Roma est, levis. ’ et."), ("VERS", "‘ Roma est,"),
      ("VERS", "levis. ’")]),
    (_carmina(_poem("1", '<p>Ait <quote><l>Roma est,</l> inquit, <l>levis</l></quote>. Et <lg><l>iam est</l> '
                         '<l>levis</l></lg>(et).</p>')), _CARMEN_WORK,
     [("PARA", "Ait Roma est, inquit, levis. Et iam est levis(et)."), ("VERS", "Roma est,"), ("VERS", "levis."),
      ("VERS", "iam est"), ("VERS", "levis")]),
    (_carmina(_poem("1", '<p>Ut ait: <quote><l>nam is <gap reason="omitted"/> </l> <l> <gap reason="omitted"/> </l> '
                         '<l>est iam.</l></quote></p>')), _CARMEN_WORK,
     [("PARA", "Ut ait: nam is [...] [...] est iam."), ("VERS", "nam is [...]"), ("VERS", "[...]"),
      ("VERS", "est iam.")]),
    (_carmina(_poem("1", '<p>Ait <quote><l>Roma est</l> <l>, levis</l></quote> et <quote><l>Roma <q> </q></l> '
                         '<l><q rend="merge">est</q></l></quote>, <quote><l>Roma <q>est</q></l> '
                         '<l><q rend="merge"> </q>levis</l></quote>.</p>')), _CARMEN_WORK,
     [("PARA", "Ait Roma est , levis et Roma “ est”, Roma “est ”levis."), ("VERS", "Roma est"), ("VERS", ", levis"),
      ("VERS", "Roma “"), ("VERS", "est”,"), ("VERS", "Roma “est"), ("VERS", "”levis.")]),
    (_carmina(_poem("1", '<p>Exponenda est: <quote><p>Philippus Aristoteli salutem dicit.</p> <p>Filium mihi genitum '
                         'scito.</p></quote></p><p>Tum ego animo: <q>\n <p>Anne adhuc eget?</p>\n <p>Quid igitur '
                         'censes? exclamare:</p>\n </q>\n</p>')), _CARMEN_WORK,
     [("PARA", "Exponenda est: Philippus Aristoteli salutem dicit. Filium mihi genitum scito."),
      ("PARA", "Philippus Aristoteli salutem dicit."), ("PARA", "Filium mihi genitum scito."),
      ("PARA", "Tum ego animo: “ Anne adhuc eget? Quid igitur censes? exclamare: ”"), ("PARA", "“ Anne adhuc eget?"),
      ("PARA", "Quid igitur censes? exclamare: ”")]),
], ids=["a paragraph that is only a lost passage", "a verse that is only a lost passage",
        "a lost passage between two words", "a lost passage against the word after it",
        "two lost passages with a sign between them", "a title with whitespace after it", "a title over two lines",
        "runs of whitespace in a verse and in a paragraph", "quotation marks after runs of whitespace",
        "the edition's own heading",
        "an abbreviation with an apostrophe", "a closing mark before a word that starts with s",
        "two straight pairs against three single openings",
        "a quotation inside a straight mark, after a ’ that follows a letter",
        "a verse inside a note between verses", "labels of another numbering in a paragraph and in a quotation",
        "lost passages straight in a poem, after a verse or a paragraph and before the first verse",
        "Latin headings in a row, with one in English and a page break among them",
        "the edition's title page and a commentary beside it",
        "lost passages straight in a line group and in a speech, one of them after its speaker",
        "verses inside a paragraph with the marks of a quotation around them, in the work's pair, past white space "
        "and a page break",
        "a line group inside a paragraph, words between a quotation's verses, a sign right after them and a "
        "bracket that opens right after a verse",
        "verses inside a paragraph, one with a lost passage at its end and one that is only a lost passage",
        "verses inside a paragraph that start with a sign or with a mark added to a quotation, or end with one",
        "the paragraphs of a quotation inside a paragraph, Gellius's letter and the Consolatio's speech"])
def test_validation_passes_an_edition_with(monkeypatch, tmp_path, xml, work, names):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(xml, tmp_path, work)

    process_work.validate_csv_files(xml, tmp_path, work)

    subdivisions = pd.read_csv(tmp_path / "work_content_subdivisions.csv")
    assert [(typ, name) for typ, name in zip(subdivisions["typ"], subdivisions["name"]) if not pd.isna(name)] == names


def _edition_of(parts: str) -> str:
    """Returns a TEI file of Carmen with the parts given straight in its edition"""
    return f"""<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title xml:lang="lat">Carmen</title><author>Fictor</author></titleStmt></fileDesc>
  </teiHeader>
  <text><body><div type="edition">{parts}</div></body></text>
</TEI>"""


def _division(subtype: str, n: str, parts: str) -> str:
    return f'<div type="textpart" subtype="{subtype}" n="{n}">{parts}</div>'


@pytest.mark.parametrize("xml, work, subdivisions, references", [
    (_carmina('<head>Liber</head><l n="1">Roma est.</l><l n="2">Levis est.</l>'),
     _CARMEN_WORK._replace(cited_division_subtypes=('book',)),
     [("BOOK", 0, None, 0, 6, "1"), ("TITL", 0, "BOOK", 0, 0, None), ("VERS", 0, "BOOK", 1, 3, "1"),
      ("VERS", 1, "BOOK", 4, 6, "2")],
     [("Liber", "1"), ("Roma", "1.1"), ("est", "1.1"), (".", "1.1"), ("Levis", "1.2"), ("est", "1.2"), (".", "1.2")]),
    (_edition_of(_division("chapter", "1", "<p>Roma est.</p>")
                 + _division("chapter", "2", _division("section", "1", "<p>Levis est.</p>"))),
     _CARMEN_WORK._replace(cited_division_subtypes=('chapter', 'section')),
     [("CHAP", 0, None, 0, 2, "1"), ("PARA", 0, "CHAP", 0, 2, None), ("CHAP", 1, None, 3, 5, "2"),
      ("SECT", 0, "CHAP", 3, 5, "1"), ("PARA", 0, "SECT", 3, 5, None)],
     [("Roma", "1"), ("est", "1"), (".", "1"), ("Levis", "2.1"), ("est", "2.1"), (".", "2.1")]),
    (_edition_of(_division("section", "1", "<p>Roma est.</p>") + _division("section", "2", "<p>Levis est.</p>")),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',)),
     [("SECT", 0, None, 0, 2, "1"), ("PARA", 0, "SECT", 0, 2, None), ("SECT", 1, None, 3, 5, "2"),
      ("PARA", 0, "SECT", 3, 5, None)],
     [("Roma", "1"), ("est", "1"), (".", "1"), ("Levis", "2"), ("est", "2"), (".", "2")]),
    (_carmina(_division("section", "1", "<p>Roma est.</p>") + _division("section", "2", "<p>Levis est.</p>")),
     _CARMEN_WORK._replace(cited_division_subtypes=('book', 'section')),
     [("BOOK", 0, None, 0, 5, "1"), ("SECT", 0, "BOOK", 0, 2, "1"), ("PARA", 0, "SECT", 0, 2, None),
      ("SECT", 1, "BOOK", 3, 5, "2"), ("PARA", 0, "SECT", 3, 5, None)],
     [("Roma", "1.1"), ("est", "1.1"), (".", "1.1"), ("Levis", "1.2"), ("est", "1.2"), (".", "1.2")]),
    (_edition_of(_division("poem", "25", '<head>Carmen</head>'
                                         + _division("poem", "praef", '<l n="1">Roma est.</l>')
                                         + _division("poem", "1", '<l n="1">Levis est.</l>'))),
     _CARMEN_WORK._replace(cited_division_subtypes=('poem',), types_by_n={'praef': 'PROL'}),
     [("POEM", 0, None, 0, 6, "25"), ("TITL", 0, "POEM", 0, 0, None), ("PROL", 0, "POEM", 1, 3, "praef"),
      ("VERS", 0, "PROL", 1, 3, "1"), ("POEM", 0, "POEM", 4, 6, "1"), ("VERS", 0, "POEM", 4, 6, "1")],
     [("Carmen", "25"), ("Roma", "25.praef.1"), ("est", "25.praef.1"), (".", "25.praef.1"), ("Levis", "25.1.1"),
      ("est", "25.1.1"), (".", "25.1.1")]),
    (_edition_of('<pb n="1"/><l n="1">"Roma est." ait.</l><lb/><l n="2">Levis est.</l>'),
     _CARMEN_WORK._replace(cited_division_subtypes=()),
     [("VERS", 0, None, 0, 6, "1"), ("VERS", 1, None, 7, 9, "2")],
     [("“", "1"), ("Roma", "1"), ("est", "1"), (".", "1"), ("”", "1"), ("ait", "1"), (".", "1"), ("Levis", "2"),
      ("est", "2"), (".", "2")]),
    (_edition_of('<milestone unit="card" n="1"/><sp><speaker>Fictor</speaker><l n="1">Ait <q>iam</q> et.</l></sp>'
                 '<sp><speaker>Fictor</speaker><l n="2">Levis est.</l></sp>'),
     _CARMEN_WORK._replace(cited_division_subtypes=()),
     [("SPCH", 0, None, 0, 6, None), ("TITL", 0, "SPCH", 0, 0, None), ("VERS", 0, "SPCH", 1, 6, "1"),
      ("SPCH", 1, None, 7, 10, None), ("TITL", 0, "SPCH", 7, 7, None), ("VERS", 0, "SPCH", 8, 10, "2")],
     [("Fictor", "1"), ("Ait", "1"), ("“", "1"), ("iam", "1"), ("”", "1"), ("et", "1"), (".", "1"), ("Fictor", "2"),
      ("Levis", "2"), ("est", "2"), (".", "2")]),
    (_edition_of(_division("section", "pr1", "<head>Roma</head><p>Levis est.</p>")
                 + _division("section", "1", '<l n="1">Roma est.</l>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',), types_by_n={'pr1': 'PROL'},
                           division_types_by_subtype_used_for_another_kind={'section': 'POEM'}),
     [("PROL", 0, None, 0, 3, "pr1"), ("TITL", 0, "PROL", 0, 0, None), ("PARA", 0, "PROL", 1, 3, None),
      ("POEM", 0, None, 4, 6, "1"), ("VERS", 0, "POEM", 4, 6, "1")],
     [("Roma", "pr1"), ("Levis", "pr1"), ("est", "pr1"), (".", "pr1"), ("Roma", "1.1"), ("est", "1.1"), (".", "1.1")]),
    (_carmina('<head>Liber</head><l n="1">Roma est.</l>'), _CARMEN_WORK._replace(cited_division_subtypes=()),
     [("BOOK", 0, None, 0, 3, "1"), ("TITL", 0, "BOOK", 0, 0, None), ("VERS", 0, "BOOK", 1, 3, "1")],
     [("Liber", "1"), ("Roma", "1"), ("est", "1"), (".", "1")]),
    (_edition_of(_division("prologue", "pr", '<head>Prologus</head><l n="1">Roma est.</l>')
                 + _division("satire", "1", '<l n="1">Levis est.</l>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('prologue', 'satire')),
     [("PROL", 0, None, 0, 3, "pr"), ("TITL", 0, "PROL", 0, 0, None), ("VERS", 0, "PROL", 1, 3, "1"),
      ("POEM", 0, None, 4, 6, "1"), ("VERS", 0, "POEM", 4, 6, "1")],
     [("Prologus", "pr"), ("Roma", "pr.1"), ("est", "pr.1"), (".", "pr.1"), ("Levis", "1.1"), ("est", "1.1"),
      (".", "1.1")]),
    (_edition_of(_division("preface", "pr", '<l n="1">Roma est.</l>')
                 + _division("section", "1", '<l n="1">Levis est.</l>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('preface', 'section'),
                           division_types_by_subtype_used_for_another_kind={'section': 'POEM'}),
     [("PROL", 0, None, 0, 2, "pr"), ("VERS", 0, "PROL", 0, 2, "1"), ("POEM", 0, None, 3, 5, "1"),
      ("VERS", 0, "POEM", 3, 5, "1")],
     [("Roma", "pr.1"), ("est", "pr.1"), (".", "pr.1"), ("Levis", "1.1"), ("est", "1.1"), (".", "1.1")]),
    (_edition_of(_division("part", "1", _division("book", "1", '<head>Liber</head><pb n="1"/>'
                                                              + _division("chapter", "1", '<p>Roma est.</p>')))
                 + _division("part", "2", '<pb n="1"/>' + _division("book", "2", _division("chapter", "1",
                                                                                         '<p>Levis est.</p>')))),
     _CARMEN_WORK._replace(cited_division_subtypes=('book', 'chapter')),
     [("BOOK", 0, None, 0, 3, "1"), ("TITL", 0, "BOOK", 0, 0, None), ("CHAP", 0, "BOOK", 1, 3, "1"),
      ("PARA", 0, "CHAP", 1, 3, None), ("BOOK", 1, None, 4, 6, "2"), ("CHAP", 0, "BOOK", 4, 6, "1"),
      ("PARA", 0, "CHAP", 4, 6, None)],
     [("Liber", "1"), ("Roma", "1.1"), ("est", "1.1"), (".", "1.1"), ("Levis", "2.1"), ("est", "2.1"),
      (".", "2.1")]),
    (_edition_of(_division("book", "1s", '<head>Periocha</head><p>Roma est.</p>')
                 + _division("book", "1", _division("chapter", "1", '<p>Levis est.</p>'))),
     _CARMEN_WORK._replace(cited_division_subtypes=('book', 'chapter')),
     [("BOOK", 0, None, 0, 3, "1s"), ("TITL", 0, "BOOK", 0, 0, None), ("PARA", 0, "BOOK", 1, 3, None),
      ("BOOK", 1, None, 4, 6, "1"), ("CHAP", 0, "BOOK", 4, 6, "1"), ("PARA", 0, "CHAP", 4, 6, None)],
     [("Periocha", "1s"), ("Roma", "1s"), ("est", "1s"), (".", "1s"), ("Levis", "1.1"), ("est", "1.1"),
      (".", "1.1")]),
    (_edition_of(_division("act", "1", _division("scene", "1", '<head>Fictor</head><l n="1">Roma est.</l>')
                                       + _division("scene", "2", '<sp><speaker>Fictor</speaker>'
                                                                 '<l n="2">Levis est.</l></sp>'))),
     _CARMEN_WORK._replace(cited_division_subtypes=()),
     [("ACT", 0, None, 0, 7, "1"), ("SCEN", 0, "ACT", 0, 3, "1"), ("TITL", 0, "SCEN", 0, 0, None),
      ("VERS", 0, "SCEN", 1, 3, "1"), ("SCEN", 1, "ACT", 4, 7, "2"), ("SPCH", 0, "SCEN", 4, 7, None),
      ("TITL", 0, "SPCH", 4, 4, None), ("VERS", 0, "SPCH", 5, 7, "2")],
     [("Fictor", "1"), ("Roma", "1"), ("est", "1"), (".", "1"), ("Fictor", "2"), ("Levis", "2"), ("est", "2"),
      (".", "2")]),
    (_carmina('<head>Liber</head>' + _division("poem", "1", '<head>Carmen</head> <head>Primum</head>'
                                                            '<l n="1">Roma est.</l>')),
     _CARMEN_WORK,
     [("BOOK", 0, None, 0, 5, "1"), ("TITL", 0, "BOOK", 0, 0, None), ("POEM", 0, "BOOK", 1, 5, "1"),
      ("TITL", 0, "POEM", 1, 2, None), ("VERS", 0, "POEM", 3, 5, "1")],
     [("Liber", "1"), ("Carmen", "1.1"), ("Primum", "1.1"), ("Roma", "1.1.1"), ("est", "1.1.1"), (".", "1.1.1")]),
    (_edition_of(_division("act", "1", _division("scene", "1", '<l n="1">Roma est.</l><gap reason="lost"/>'))),
     _CARMEN_WORK._replace(cited_division_subtypes=()),
     [("ACT", 0, None, 0, 3, "1"), ("SCEN", 0, "ACT", 0, 3, "1"), ("VERS", 0, "SCEN", 0, 3, "1")],
     [("Roma", "1"), ("est", "1"), (".", "1"), ("", "1")]),
    (_edition_of(_division("chapter", "1", '<gap reason="lost"/> <pb n="2"/> <milestone unit="section" n="1"/> <lb/> '
                                          '<note>Roma.</note> <p>Levis est.</p><gap reason="lost"/>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('chapter',), notes_checked_against_the_page=[('1', 'Roma.')]),
     [("CHAP", 0, None, 0, 4, "1"), ("PARA", 0, "CHAP", 0, 4, None)],
     [("", "1"), ("Levis", "1"), ("est", "1"), (".", "1"), ("", "1")]),
    (_carmina(_poem("1", '<p>Non vacat mihi. <quote rend="align(blockquote)"><l>Adspice qui coeant,</l> '
                         '<l>Ferrum acuant portis.</l></quote> Magno animo est.</p>')
              + _poem("2", '<l n="1">Roma est.</l>')),
     _CARMEN_WORK,
     [("BOOK", 0, None, 0, 18, "1"), ("POEM", 0, "BOOK", 0, 15, "1"), ("PARA", 0, "POEM", 0, 15, None),
      ("VERS", 0, "PARA", 4, 7, None), ("VERS", 1, "PARA", 8, 11, None), ("POEM", 1, "BOOK", 16, 18, "2"),
      ("VERS", 0, "POEM", 16, 18, "1")],
     [("Non", "1.1"), ("vacat", "1.1"), ("mihi", "1.1"), (".", "1.1"), ("Adspice", "1.1"), ("qui", "1.1"),
      ("coeant", "1.1"), (",", "1.1"), ("Ferrum", "1.1"), ("acuant", "1.1"), ("portis", "1.1"), (".", "1.1"),
      ("Magno", "1.1"), ("animo", "1.1"), ("est", "1.1"), (".", "1.1"), ("Roma", "1.2.1"), ("est", "1.2.1"),
      (".", "1.2.1")]),
    (_edition_of(_division("section", "1", '<p>Ut ait: <quote><l>nam is <gap reason="omitted"/> </l> '
                                          '<l> <gap reason="omitted"/> </l> <lg><l>est <gap reason="lost"/></l></lg>'
                                          '</quote> et.</p>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',)),
     [("SECT", 0, None, 0, 10, "1"), ("PARA", 0, "SECT", 0, 10, None), ("VERS", 0, "PARA", 3, 5, None),
      ("VERS", 1, "PARA", 6, 6, None), ("LGRP", 0, "PARA", 7, 8, None), ("VERS", 0, "LGRP", 7, 8, None)],
     [("Ut", "1"), ("ait", "1"), (":", "1"), ("nam", "1"), ("is", "1"), ("", "1"), ("", "1"), ("est", "1"), ("", "1"),
      ("et", "1"), (".", "1")]),
    (_edition_of(_division("section", "1", '<p>Ait: <quote><p>Roma est: <quote><l>levis <gap reason="lost"/></l>'
                                          '</quote></p></quote> et.</p>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',)),
     [("SECT", 0, None, 0, 8, "1"), ("PARA", 0, "SECT", 0, 8, None), ("PARA", 0, "PARA", 2, 6, None),
      ("VERS", 0, "PARA", 5, 6, None)],
     [("Ait", "1"), (":", "1"), ("Roma", "1"), ("est", "1"), (":", "1"), ("levis", "1"), ("", "1"), ("et", "1"),
      (".", "1")]),
    (_edition_of(_division("section", "1", '<p>Ait:</p> <quote><l>Roma est</l> <l><gap reason="omitted"/></l> '
                                          '<l>levis iam</l></quote>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',)),
     [("SECT", 0, None, 0, 6, "1"), ("PARA", 0, "SECT", 0, 1, None), ("VERS", 0, "SECT", 2, 4, None),
      ("VERS", 1, "SECT", 5, 6, None)],
     [("Ait", "1"), (":", "1"), ("Roma", "1"), ("est", "1"), ("", "1"), ("levis", "1"), ("iam", "1")]),
    (_edition_of(_division("chapter", "1", '<p> <seg type="section" n="1">‘Roma est.</seg> '
                                          '<seg type="section" n="2">Ait <q>iam</q>.</seg> </p>')
                 + _division("chapter", "2", '<p><seg type="section" n="1">Levis est.</seg></p>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('chapter', 'section')),
     [("CHAP", 0, None, 0, 8, "1"), ("SECT", 0, "CHAP", 0, 3, "1"), ("PARA", 0, "SECT", 0, 3, None),
      ("SECT", 1, "CHAP", 4, 8, "2"), ("PARA", 0, "SECT", 4, 8, None), ("CHAP", 1, None, 9, 11, "2"),
      ("SECT", 0, "CHAP", 9, 11, "1"), ("PARA", 0, "SECT", 9, 11, None)],
     [("‘", "1.1"), ("Roma", "1.1"), ("est", "1.1"), (".", "1.1"), ("Ait", "1.2"), ("‘", "1.2"), ("iam", "1.2"),
      ("’", "1.2"), (".", "1.2"), ("Levis", "2.1"), ("est", "2.1"), (".", "2.1")]),
    (_edition_of(_division("book", "Lep", '<head>Oratio Lepidi</head> <p><seg type="section" n="1">Roma est.</seg>'
                                         '</p> <pb n="p.147"/> <p><seg type="section" n="2">Levis est.</seg></p>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('book', 'section')),
     [("BOOK", 0, None, 0, 7, "Lep"), ("TITL", 0, "BOOK", 0, 1, None), ("SECT", 0, "BOOK", 2, 4, "1"),
      ("PARA", 0, "SECT", 2, 4, None), ("SECT", 1, "BOOK", 5, 7, "2"), ("PARA", 0, "SECT", 5, 7, None)],
     [("Oratio", "Lep"), ("Lepidi", "Lep"), ("Roma", "Lep.1"), ("est", "Lep.1"), (".", "Lep.1"), ("Levis", "Lep.2"),
      ("est", "Lep.2"), (".", "Lep.2")]),
    (_edition_of(_division("act", "1", _division("scene", "1", '<milestone unit="card" n="1"/><stage>(SIMO. SOSIA.)'
                                                               '</stage><sp><speaker>SI.</speaker><l n="1">Roma est.'
                                                               '</l></sp>'))),
     _CARMEN_WORK._replace(cited_division_subtypes=()),
     [("ACT", 0, None, 0, 10, "1"), ("SCEN", 0, "ACT", 0, 10, "1"), ("TITL", 0, "SCEN", 0, 5, None),
      ("SPCH", 0, "SCEN", 6, 10, None), ("TITL", 0, "SPCH", 6, 7, None), ("VERS", 0, "SPCH", 8, 10, "1")],
     [("(", "1"), ("SIMO", "1"), (".", "1"), ("SOSIA", "1"), (".", "1"), (")", "1"), ("SI", "1"), (".", "1"),
      ("Roma", "1"), ("est", "1"), (".", "1")]),
    (_edition_of('<sp><speaker>AN.</speaker><l n="1">Roma est.</l></sp> <stage>Andromacha Senex</stage> '
                 '<sp><speaker>AN.</speaker><l n="2">Levis est.</l></sp>'),
     _CARMEN_WORK._replace(cited_division_subtypes=()),
     [("SPCH", 0, None, 0, 4, None), ("TITL", 0, "SPCH", 0, 1, None), ("VERS", 0, "SPCH", 2, 4, "1"),
      ("SPCH", 1, None, 5, 9, None), ("TITL", 0, "SPCH", 5, 6, None), ("VERS", 0, "SPCH", 7, 9, "2")],
     [("AN", "1"), (".", "1"), ("Roma", "1"), ("est", "1"), (".", "1"), ("AN", "2"), (".", "2"), ("Levis", "2"),
      ("est", "2"), (".", "2")]),
    (_edition_of(_division("section", "62", '<p>Et Scipio: Tum magis, Laeli. <label type="speaker">L.</label> '
                                           'Quaenam ista sunt? <label type="speaker">S.</label> Tum ille: Videsne?'
                                           '</p>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',), expansions={8: 'Laelius', 14: 'Scīpiō'}),
     [("SECT", 0, None, 0, 20, "62"), ("PARA", 0, "SECT", 0, 7, None), ("SPCH", 0, "SECT", 8, 13, None),
      ("TITL", 0, "SPCH", 8, 9, None), ("PARA", 0, "SPCH", 10, 13, None), ("SPCH", 1, "SECT", 14, 20, None),
      ("TITL", 0, "SPCH", 14, 15, None), ("PARA", 0, "SPCH", 16, 20, None)],
     [("Et", "62"), ("Scipio", "62"), (":", "62"), ("Tum", "62"), ("magis", "62"), (",", "62"), ("Laeli", "62"),
      (".", "62"), ("L", "62"), (".", "62"), ("Quaenam", "62"), ("ista", "62"), ("sunt", "62"), ("?", "62"),
      ("S", "62"), (".", "62"), ("Tum", "62"), ("ille", "62"), (":", "62"), ("Videsne", "62"), ("?", "62")]),
    (_edition_of(_division("section", "4", '<p> <milestone unit="chapter" n="2"/><said who="#Scipio Aemilianus">'
                                          '<label rend="smallcaps">SCIPIO.</label> Saepe <q>numero</q> soleo.</said>'
                                          '</p> <p><said who="#Marcus Porcius Cato"><label rend="smallcaps">CATO.'
                                          '</label> Rem haud sane.</said></p> <p><said who="#Marcus Porcius Cato" '
                                          'rend="merge">quocirca si soletis.</said></p>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',)),
     [("SECT", 0, None, 0, 17, "4"), ("SPCH", 0, "SECT", 0, 7, None), ("TITL", 0, "SPCH", 0, 1, None),
      ("PARA", 0, "SPCH", 2, 7, None), ("SPCH", 1, "SECT", 8, 13, None), ("TITL", 0, "SPCH", 8, 9, None),
      ("PARA", 0, "SPCH", 10, 13, None), ("PARA", 0, "SECT", 14, 17, None)],
     [("SCIPIO", "4"), (".", "4"), ("Saepe", "4"), ("“", "4"), ("numero", "4"), ("”", "4"), ("soleo", "4"),
      (".", "4"), ("CATO", "4"), (".", "4"), ("Rem", "4"), ("haud", "4"), ("sane", "4"), (".", "4"),
      ("quocirca", "4"), ("si", "4"), ("soletis", "4"), (".", "4")]),
    (_edition_of(_division("chapter", "3", '<p><seg type="section" n="4">faceret, <said>matrem</said> inquit. at '
                                          'ille <said>merito</said> inquit <said>facio: nam pater.</said></seg></p>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('chapter', 'section')),
     [("CHAP", 0, None, 0, 19, "3"), ("SECT", 0, "CHAP", 0, 19, "4"), ("PARA", 0, "SECT", 0, 19, None)],
     [("faceret", "3.4"), (",", "3.4"), ("“", "3.4"), ("matrem", "3.4"), ("”", "3.4"), ("inquit", "3.4"),
      (".", "3.4"), ("at", "3.4"), ("ille", "3.4"), ("“", "3.4"), ("merito", "3.4"), ("”", "3.4"),
      ("inquit", "3.4"), ("“", "3.4"), ("facio", "3.4"), (":", "3.4"), ("nam", "3.4"), ("pater", "3.4"), (".", "3.4"),
      ("”", "3.4")]),
    (_edition_of(_division("section", "48", '<p> <quote> <label type="speaker">M.</label> Quam relinquis? '
                                           '<label type="speaker">S.</label> Tum ille: Quid? <gap reason="lost"/> '
                                           '</quote> <pb n="p.352"/> <gap reason="lost"/> </p>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',), expansions={0: 'Mummius', 5: 'Scīpiō'}),
     [("SECT", 0, None, 0, 13, "48"), ("SPCH", 0, "SECT", 0, 4, None), ("TITL", 0, "SPCH", 0, 1, None),
      ("PARA", 0, "SPCH", 2, 4, None), ("SPCH", 1, "SECT", 5, 13, None), ("TITL", 0, "SPCH", 5, 6, None),
      ("PARA", 0, "SPCH", 7, 13, None)],
     [("M", "48"), (".", "48"), ("Quam", "48"), ("relinquis", "48"), ("?", "48"), ("S", "48"), (".", "48"),
      ("Tum", "48"), ("ille", "48"), (":", "48"), ("Quid", "48"), ("?", "48"), ("", "48"), ("", "48")]),
    (_edition_of(_division("section", "62", '<p>Ait. <label type="speaker">L.</label> Video, inquit. '
                                           '<gap reason="lost"/> </p> <gap reason="lost"/>')),
     _CARMEN_WORK._replace(cited_division_subtypes=('section',), expansions={2: 'Laelius'}),
     [("SECT", 0, None, 0, 9, "62"), ("PARA", 0, "SECT", 0, 1, None), ("SPCH", 0, "SECT", 2, 9, None),
      ("TITL", 0, "SPCH", 2, 3, None), ("PARA", 0, "SPCH", 4, 9, None)],
     [("Ait", "62"), (".", "62"), ("L", "62"), (".", "62"), ("Video", "62"), (",", "62"), ("inquit", "62"),
      (".", "62"), ("", "62"), ("", "62")]),
], ids=["verses straight in a book", "chapters straight in the edition, of paragraphs and of sections",
        "sections straight in the edition", "sections straight in a book", "a poem of a preface and a poem",
        "verses straight in the edition, with printed marks",
        "speeches straight in the edition, with a tagged quotation",
        "sections that the configuration types as poems",
        "a heading above which no division is cited", "a prologue and a satire, Persius's shape",
        "a preface and a section that the configuration types as a poem, Prudentius's shape",
        "books in printed volumes, Livy's shape", "a book of paragraphs beside a book of chapters, Livy's shape",
        "a scene of verses beside a scene of speeches", "a poem's headings under its book's",
        "a lost passage straight in a scene",
        "lost passages straight in a chapter, after a paragraph and before one past a page break, a milestone, a line "
        "break and a note",
        "verses without a label inside a paragraph beside a numbered verse, Seneca's letter 49.7's shape",
        "lost passages in the innermost block, at a verse's end, in a verse of their own and in a verse of a line "
        "group",
        "a lost passage in a verse inside two paragraphs",
        "a lost line among the verses of a quote straight in a section, the lost passage of the verse before it",
        "paragraphs of section segs, Nepos's shape, with a quotation after a printed mark of the section before",
        "a book's heading and its paragraphs of section segs, the Histories' shape",
        "a scene's stage direction for its title, Terence's shape",
        "a stage direction straight in the edition between two speeches, left out, Seneca's shape",
        "a paragraph's speakers' labels, each the title of a speech after its words before them, De re publica's shape",
        "saids that name their speakers, each label the title of a speech and the said with none a paragraph, "
        "De senectute's shape",
        "saids that name no speaker, quotations in marks in a section's seg, Nepos's shape",
        "speakers' labels in a quote without a rend that holds its paragraph's text, De re publica's book 3",
        "a lost passage after a paragraph that ends with a speech, the end of its words"])
def test_a_work_passes_validation_with(monkeypatch, tmp_path, xml, work, subdivisions, references):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(xml, tmp_path, work)

    process_work.validate_csv_files(xml, tmp_path, work)

    assert _subdivision_rows(tmp_path) == subdivisions
    assert _references(tmp_path) == references


_SERMO = _edition_of(_division("section", "1", '<p><label type="speaker" rend="smallcaps" n="Cicero">C.</label> '
                                              'Quid tu? <label type="speaker" rend="smallcaps" n="Pater">Pater.'
                                              '</label> Ita.</p>'))
_SERMO_WORK = _CARMEN_WORK._replace(cited_division_subtypes=('section',), expansions={0: 'Cicerō'})


def test_the_name_in_a_speaker_s_label_has_the_letters_of_its_abbreviation_s_expansion_or_of_its_word(monkeypatch,
                                                                                                       tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_SERMO, tmp_path, _SERMO_WORK)
    process_work.validate_csv_files(_SERMO, tmp_path, _SERMO_WORK)

    contents = pd.read_csv(tmp_path / "work_contents.csv", dtype={"word": str}, keep_default_na=False)
    assert contents[["word", "tokenType", "expansion"]].values.tolist()[:7] == [
        ["C", 2, "Cicerō"], [".", 4, ""], ["Quid", 1, ""], ["tu", 1, ""], ["?", 4, ""], ["Pater", 1, ""], [".", 4, ""]]


@pytest.mark.parametrize("xml, work, error", [
    (_SERMO, _SERMO_WORK._replace(expansions={0: 'Gāius'}),
     "The work's configuration doesn't fit its edition:\n    urn:cts:latinLit:fict001.fict001.fict-lat1 1: the "
     "edition's label 'C' (idx 0) names 'Cicero', but its words with the configuration's expansions are 'Gāius', "
     "with other letters"),
    (_SERMO.replace('>Pater.</label>', '>Patre.</label>'), _SERMO_WORK,
     "The work's configuration doesn't fit its edition:\n    urn:cts:latinLit:fict001.fict001.fict-lat1 1: the "
     "edition's label 'Patre' (idx 5) names 'Pater', but its words with the configuration's expansions are 'Patre', "
     "with other letters"),
    (_SERMO.replace('n="Cicero">C.', 'n="C">C.'), _SERMO_WORK._replace(expansions={}),
     "The work's configuration doesn't fit its edition:\n    urn:cts:latinLit:fict001.fict001.fict-lat1 1: the "
     "edition's label 'C' (idx 0) names 'C', but its words with the configuration's expansions are '?', with other "
     "letters"),
], ids=["an abbreviation expanded as another name", "a word printed with other letters than its name",
        "an abbreviation without its expansion, named with its own letters"])
def test_the_name_in_a_speaker_s_label_with_other_letters_than_its_expansion_or_its_word_raises(monkeypatch, tmp_path,
                                                                                               xml, work, error):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        process_work.process_verse(xml, tmp_path, work)


def test_a_regularized_word_outside_a_choice_gets_no_edit_row_and_an_ellipsis_is_an_omitted_passage(monkeypatch,
                                                                                                    tmp_path):
    xml = _edition_of(_division("section", "1", '<p><reg>Roma</reg> est, <gap reason="ellipsis"/></p>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('section',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [("Roma", "1"), ("est", "1"), (",", "1"), ("", "1")]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [("GAP", 0, 3, 3, "omitted")]


def test_a_choice_of_two_spellings_is_written_as_printed_with_an_edit_row_for_the_regularized_one(monkeypatch,
                                                                                                   tmp_path):
    xml = _edition_of(_division("book", "3", '<l n="234">nec calor est quisquam, cui non sit mixtus et <choice>'
                                             '<reg>aer</reg><orig>aër</orig></choice>;</l>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('book',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [(word, "3.234") for word in (
        "nec", "calor", "est", "quisquam", ",", "cui", "non", "sit", "mixtus", "et", "aër", ";")]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [("EDIT", 0, 10, 10, "regularization aer")]


def test_the_edit_rows_of_an_addition_and_of_a_regularized_spelling_after_a_lost_passage_are_over_their_own_tokens(
        monkeypatch, tmp_path):
    xml = _edition_of(_division("book", "3", '<l n="1">Roma levis <gap reason="lost"/> <add>est</add> <choice>'
                                             '<reg>aer</reg><orig>aër</orig></choice>.</l>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('book',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [(word, "3.1") for word in ("Roma", "levis", "", "est", "aër", ".")]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("EDIT", 0, 3, 3, "addition"), ("EDIT", 1, 4, 4, "regularization aer"), ("GAP", 0, 2, 2, "lost")]


def test_a_choice_of_a_misprint_and_its_correction_is_written_as_corrected_with_an_edit_row_for_the_misprint(
        monkeypatch, tmp_path):
    xml = _edition_of(_division("section", "3", '<p><choice><sic>Exempium</sic> <corr>exemplum</corr></choice>  '
                                                'Epicuri referam, <choice><corr>fuit</corr><sic>fruit</sic></choice>.'
                                                '</p>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('section',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [(word, "3") for word in ("exemplum", "Epicuri", "referam", ",", "fuit", ".")]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("EDIT", 0, 0, 0, "misprint Exempium"), ("EDIT", 1, 4, 4, "misprint fruit")]


def test_a_misprint_s_edit_row_is_over_each_token_of_its_correction_and_after_a_lost_passage_over_its_own(
        monkeypatch, tmp_path):
    xml = _edition_of(
        _division("section", "6", '<p>multa succurrunt, quae dicerentur, <gap reason="lost"/> nisi forte implacabiles '
                                  '<choice> <sic>tfueritis</sic> <corr>fueritis</corr> </choice> implicaverint animos '
                                  'vestros.</p>')
        + _division("section", "8", '<p>concors etiam regnum duobus regibus <choice> <sic>fruit.</sic> '
                                    '<corr>fuit.</corr> </choice></p>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('section',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [
        *((word, "6") for word in ("multa", "succurrunt", ",", "quae", "dicerentur", ",", "", "nisi", "forte",
                                   "implacabiles", "fueritis", "implicaverint", "animos", "vestros", ".")),
        *((word, "8") for word in ("concors", "etiam", "regnum", "duobus", "regibus", "fuit", "."))]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("EDIT", 0, 10, 10, "misprint tfueritis"), ("EDIT", 1, 20, 21, "misprint fruit."),
        ("GAP", 0, 6, 6, "lost")]


def test_a_deletion_in_a_misprint_s_correction_is_written_with_the_edit_rows_of_both(monkeypatch, tmp_path):
    xml = _edition_of(
        _division("section", "4", '<p>a Marcello ei traditae erant, <choice> <sic>habuit;</sic> '
                                  '<corr><del>habuit</del>:</corr> </choice> postea</p>')
        + _division("section", "5", '<p>tum separatim <choice> <sic>cos</sic> <corr><del>eos</del></corr> </choice> ab '
                                    'illis</p>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('section',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [
        *((word, "4") for word in ("a", "Marcello", "ei", "traditae", "erant", ",", "habuit", ":", "postea")),
        *((word, "5") for word in ("tum", "separatim", "eos", "ab", "illis"))]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("EDIT", 0, 6, 6, "deletion"), ("EDIT", 1, 6, 7, "misprint habuit;"),
        ("EDIT", 2, 11, 11, "deletion"), ("EDIT", 3, 11, 11, "misprint cos")]


_LIBER_SECTIONUM = _edition_of(_division(
    "book", "2", '<p>Contra gravis. <milestone unit="section" n="3"/><milestone unit="section" n="4"/>Mali etiam '
                 '<milestone unit="section" n="5"/><gap reason="lost"/> est. <milestone unit="card" n="2"/>'
                 '<milestone unit="chapter" n="2"/></p><p>Pessimum est.</p>'))


def test_a_milestone_gets_an_mlst_row_over_the_first_token_after_it_a_lost_passage_too_or_else_the_next_block_s_first(
        monkeypatch, tmp_path):
    work = _CARMEN_WORK._replace(cited_division_subtypes=('book',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_LIBER_SECTIONUM, tmp_path, work)
    process_work.validate_csv_files(_LIBER_SECTIONUM, tmp_path, work)

    assert [word for word, _ in _references(tmp_path)] == [
        "Contra", "gravis", ".", "Mali", "etiam", "", "est", ".", "Pessimum", "est", "."]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("GAP", 0, 5, 5, "lost"), ("MLST", 0, 3, 3, "section 3"), ("MLST", 1, 3, 3, "section 4"),
        ("MLST", 2, 5, 5, "section 5"), ("MLST", 3, 8, 8, "chapter 2")]


_FABULA_LINEARUM = _edition_of(_division("act", "1", _division(
    "scene", "1", '<sp><speaker>Mercvrivs</speaker><lb ed="actscene" n="275"/><l n="277">Perge, Nox, ut '
                  '<lb ed="actscene" n="276"/>occepisti.</l><lb ed="actscene" n="277"/></sp>'
                  '<sp><speaker>Sosia</speaker><l n="278">Optume.</l></sp>')))


def test_a_line_of_the_old_count_gets_an_mlst_row_over_the_first_word_after_it_and_after_a_speech_the_next_speaker_s(
        monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(_FABULA_LINEARUM, tmp_path, _FABULA_WORK)
    process_work.validate_csv_files(_FABULA_LINEARUM, tmp_path, _FABULA_WORK)

    assert [word for word, _ in _references(tmp_path)] == [
        "Mercvrivs", "Perge", ",", "Nox", ",", "ut", "occepisti", ".", "Sosia", "Optume", "."]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("MLST", 0, 1, 1, "line 275"), ("MLST", 1, 6, 6, "line 276"), ("MLST", 2, 8, 8, "line 277")]


def test_a_milestone_after_the_edition_s_last_token_gets_no_row(monkeypatch, tmp_path):
    xml = _edition_of(_division("book", "1", '<p>Roma est.<milestone unit="section" n="2"/></p>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('book',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == []


def test_a_section_s_milestone_inside_a_note_raises_and_names_the_note_even_in_a_division_of_its_unit(
        monkeypatch, tmp_path):
    xml = _edition_of(_division("section", "8", '<p>qui consularem<note><milestone unit="section" n="9"/>consularem '
                                                'codd.</note> imperium.</p>')
                      + _division("section", "9", '<p>Roma est.</p>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('section',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError, match="^" + re.escape(
            "the edition > section 8 > p holds a note with <milestone unit=\"section\" n=\"9\">, but a section can't "
            "start inside a note.") + "$"):
        process_work.process_verse(xml, tmp_path, work)


def test_names_unclear_letters_words_tagged_as_words_and_blank_spaces_are_written_and_checked_as_their_text(
        monkeypatch, tmp_path):
    xml = _edition_of(_division("poem", "1", '<l n="1">Roma<unclear>e</unclear> tuam <space/> haec abusast.</l>'
                                             '<p><name>Curius</name> <persName><forename>Romulus</forename> '
                                             '<surname>Siluius</surname></persName> <w>volvitque vices</w>.</p>'))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('poem',))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [
        *((word, "1.1") for word in ("Romae", "tuam", "haec", "abusast", ".")),
        *((word, "1") for word in ("Curius", "Romulus", "Siluius", "volvitque", "vices", "."))]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == []


def test_an_addition_that_holds_only_a_lost_passage_gets_no_edit_row(monkeypatch, tmp_path):
    xml = _edition_of(_division("chapter", "31", _division("section", "5", (
        '<p>ut ad illorum <add>\n <gap reason="omitted"/>\n </add> uelut</p>'))))
    work = _CARMEN_WORK._replace(cited_division_subtypes=('chapter', 'section'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [(word, "31.5") for word in ("ut", "ad", "illorum", "", "uelut")]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [("GAP", 0, 3, 3, "omitted")]


@pytest.mark.parametrize("poem, checked, problems", [
    ('<note resp="perseus">Desunt cetera 18-20.</note><l n="1">Aureli, pater.</l>', [], [
        "1.21: the note 'Desunt cetera 18-20.' stands outside any verse, title or paragraph, so "
        "notes_checked_against_the_page must list ('1.21', 'Desunt cetera 18-20.') once it's read against the printed "
        "page"]),
    ('<l n="135">et contusa genas <note n="Marg" place="unspecified" anchored="true">135</note></l>', [], [
        "1.21.135: the note '135' is marginal by its n, type or place, so notes_checked_against_the_page must list "
        "('1.21.135', '135') once it's read against the printed page"]),
    ('<l n="467">mene<note>supplendos censet: <l>temptat et\n ipse</l></note> vale</l>', [], [
        "1.21.467: the note 'supplendos censet: temptat et ipse' holds a verse or a paragraph, so "
        "notes_checked_against_the_page must list ('1.21.467', 'supplendos censet: temptat et ipse') once it's read "
        "against the printed page"]),
    ('<l n="1">Aureli,<note>Desunt cetera.</note> pater.</l>', [('1.21.1', 'Desunt cetera.')], [
        "1.21.1: notes_checked_against_the_page lists the note 'Desunt cetera.', but the edition has no such note to "
        "check there"]),
    ('<note>Desunt cetera.</note><l n="1">Aureli, pater.</l><note>Desunt cetera.</note>', [('1.21', 'Desunt cetera.')],
     ["1.21: the note 'Desunt cetera.' stands outside any verse, title or paragraph, so "
      "notes_checked_against_the_page must list ('1.21', 'Desunt cetera.') once it's read against the printed page"]),
    ('<l n="1">L. Quin<note>Quin ... T: suppl. Peyron</note><add>ctius</add> pater.</l>', [], [
        "1.21.1: the note 'Quin ... T: suppl. Peyron' stands between two letters, which are read as one word, so "
        "notes_checked_against_the_page must list ('1.21.1', 'Quin ... T: suppl. Peyron') once it's read against the "
        "printed page"]),
    ('<l n="1">sinum Corinthiacum<note type="margin" place="unspecified">6</note>LXXXV est.</l>', [], [
        "1.21.1: the note '6' is marginal by its n, type or place and stands between two letters, which are read as "
        "one word, so notes_checked_against_the_page must list ('1.21.1', '6') once it's read against the printed "
        "page"]),
], ids=["a note outside any block", "a marginal note", "a note that holds a verse",
        "a note that is listed and isn't one to check", "the same note twice, listed once",
        "a note between two letters", "a marginal note between two letters"])
def test_a_note_to_check_against_the_page_that_the_configuration_doesnt_list_or_one_listed_for_nothing_stops_the_work(
        monkeypatch, tmp_path, poem, checked, problems):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError, match="^" + re.escape(
            "The work's configuration doesn't fit its edition:\n"
            + "\n".join(f"    {_CARMEN_WORK.edition_urn} {problem}" for problem in problems)) + "$"):
        process_work.process_verse(_carmina(_poem("21", poem)), tmp_path,
                                   _CARMEN_WORK._replace(notes_checked_against_the_page=checked))
    assert not any(tmp_path.iterdir())


def test_notes_checked_against_the_page_are_listed_as_many_times_as_the_edition_has_them_in_any_order(monkeypatch,
                                                                                                    tmp_path):
    xml = _carmina(_poem("21", '<note>Desunt cetera.</note><l n="1">Aureli,<note type="margin">I</note> pater.</l>'
                               '<note>Desunt cetera.</note>'))
    work = _CARMEN_WORK._replace(notes_checked_against_the_page=[
        ('1.21', 'Desunt cetera.'), ('1.21.1', 'I'), ('1.21', 'Desunt cetera.')])
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("NOTE", 0, 0, 3, "I"), ("NOTE", 1, 0, 3, "Desunt cetera."), ("NOTE", 2, 0, 3, "Desunt cetera.")]


def test_a_note_inside_one_word_that_the_configuration_vouches_for_leaves_its_word_one_token(monkeypatch, tmp_path):
    xml = _carmina(_poem("21", '<l n="1">et summi<note><w type="lemma">summi</w> summique <hi rend="italic">Muell.'
                               '</hi></note><add>que</add> viri.</l>'))
    work = _CARMEN_WORK._replace(notes_checked_against_the_page=[('1.21.1', 'summi summique Muell.')])
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    process_work.process_verse(xml, tmp_path, work)
    process_work.validate_csv_files(xml, tmp_path, work)

    assert _references(tmp_path) == [(word, "1.21.1") for word in ("et", "summique", "viri", ".")]
    assert _rows(tmp_path / "work_content_supplementary.csv", "workId") == [
        ("EDIT", 0, 1, 1, "addition"), ("NOTE", 0, 1, 1, "summi summique Muell.")]


def test_a_printed_mark_that_code_cant_follow_in_a_verse_that_no_division_holds_counts_in_the_whole_edition(
        monkeypatch, tmp_path):
    xml = _edition_of('<l n="1">‘Roma est.</l><l n="2">Ait <q>iam</q> et.</l>')
    work = _CARMEN_WORK._replace(cited_division_subtypes=())
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)

    with pytest.raises(ValueError, match=re.escape(
            f"{work.edition_urn} 2: the quotation that opens at idx 5, in 'Ait “iam” et.', comes after a printed mark "
            f"that code can't follow")):
        process_work.process_verse(xml, tmp_path, work)
    assert not any(tmp_path.iterdir())


_QUOTATION_AFTER_A_STRAIGHT_MARK_IN_ANOTHER_POEM = _carmina(
    _poem("1", '<l n="1">"Ave Roma.</l>') + _poem("2", '<l n="1">Ait <q>iam</q> et.</l>'))


def test_validation_refuses_a_quotation_written_as_inside_a_printed_mark_of_another_poem(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_QUOTATION_AFTER_A_STRAIGHT_MARK_IN_ANOTHER_POEM, tmp_path, _CARMEN_WORK)
    subdivisions, contents, _ = _checked_rows(tmp_path)
    inner_marks = {"“": "‘", "”": "’"}
    errors = []

    process_work.validate_blocks(
        errors, _QUOTATION_AFTER_A_STRAIGHT_MARK_IN_ANOTHER_POEM,
        [dict(subdivision, name="Ait ‘iam’ et.") if subdivision["name"] == "Ait “iam” et." else subdivision
         for subdivision in subdivisions],
        [dict(token, word=inner_marks[token["word"]]) if token["idx"] in (5, 7) else token for token in contents],
        _CARMEN_WORK._replace(quotations_inside_printed_marks_by_idx_of_the_opening_mark={5: True}))

    assert errors == [
        "The edition's verses, paragraphs, titles and speakers differ from the subdivisions'. The first that differs: "
        "the edition has the <l> 'Ait “iam” et.', and the subdivisions have the VERS 'Ait ‘iam’ et.' at 1.2.1 (idx 4)."]


def test_validation_refuses_a_paragraph_named_with_whitespace_around_its_text(monkeypatch, tmp_path):
    _process_mixta(monkeypatch, tmp_path)
    subdivisions, contents, _ = _checked_rows(tmp_path)
    errors = []

    process_work.validate_blocks(
        errors, _MIXTA, [dict(subdivision, name=" Levis est.") if subdivision["name"] == "Levis est." else subdivision
                         for subdivision in subdivisions], contents, _CARMEN_WORK)

    assert errors == [
        "The edition's verses, paragraphs, titles and speakers differ from the subdivisions'. The first that differs: "
        "the edition has the <p> 'Levis est.', and the subdivisions have the PARA ' Levis est.' at 1.pr (idx 0)."]


@pytest.mark.parametrize("blocks, typ, name, renamed, in_the_edition, in_the_subdivisions", [
    ('<l n="1">Roma  est.</l>', "VERS", "Roma est.", "Roma  est.",
     "the <l> 'Roma est.'", "the VERS 'Roma  est.' at 1.1.1 (idx 0)"),
    ('<head>Roma et levis\n      </head><l n="1">Roma est.</l>', "POEM", "Roma et levis", "Roma et levis\n      ",
     "the <head> 'Roma et levis'", "the TITL of the division named 'Roma et levis\\n      ' at 1.1 (idx 0)"),
    ('<l n="1">Roma <gap reason="omitted"/> est.</l>', "VERS", "Roma [...] est.", "Roma est.",
     "the <l> 'Roma [...] est.'", "the VERS 'Roma est.' at 1.1.1 (idx 0)"),
], ids=["a verse's name that keeps a run of whitespace", "a division's name that keeps the whitespace after its head",
        "a name without its lost passage"])
def test_validation_refuses_a_name_written_otherwise_than_the_checks_read_its_block(
        monkeypatch, tmp_path, blocks, typ, name, renamed, in_the_edition, in_the_subdivisions):
    xml = _carmina(_poem("1", blocks))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    subdivisions, contents, _ = _checked_rows(tmp_path)
    errors = []

    process_work.validate_blocks(
        errors, xml, [dict(subdivision, name=renamed) if (subdivision["typ"], subdivision["name"]) == (typ, name)
                      else subdivision for subdivision in subdivisions], contents, _CARMEN_WORK)

    assert errors == [_first_block_that_differs(in_the_edition, in_the_subdivisions)]


def _rename_in_the_csv(output_dir, typ: str, name: str, renamed: str | None):
    path = output_dir / "work_content_subdivisions.csv"
    subdivisions = pd.read_csv(path, dtype={"editionLabel": str})
    subdivisions.loc[(subdivisions["typ"] == typ) & (subdivisions["name"] == name), "name"] = renamed
    subdivisions.to_csv(path, index=False)


def test_validation_refuses_a_verse_that_is_only_a_lost_passage_and_has_no_name(monkeypatch, tmp_path):
    xml = _carmina(_poem("1", '<l n="1">Roma est.</l><l n="2"><gap reason="lost"/></l>'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    _rename_in_the_csv(tmp_path, "VERS", "[...]", None)

    with pytest.raises(ValueError, match="^" + re.escape("Validation errors found:\n    " + _first_block_that_differs(
            "the <l> '[...]'", "the VERS nan at 1.1.2 (idx 3)")) + "$"):
        process_work.validate_csv_files(xml, tmp_path, _CARMEN_WORK)


def test_validation_refuses_a_lost_passage_written_at_the_other_end_of_its_verse(monkeypatch, tmp_path):
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(_carmina(_poem("1", '<l n="1"><gap reason="omitted"/> Roma est?</l>')), tmp_path,
                               _CARMEN_WORK)

    with pytest.raises(ValueError, match="^" + re.escape("Validation errors found:\n    " + _first_block_that_differs(
            "the <l> 'Roma est? [...]'", "the VERS '[...] Roma est?' at 1.1.1 (idx 0)")) + "$"):
        process_work.validate_csv_files(_carmina(_poem("1", '<l n="1">Roma est? <gap reason="omitted"/> </l>')),
                                        tmp_path, _CARMEN_WORK)


@pytest.mark.parametrize("name, renamed, error", [
    ("Carmen jam", "xyzzy", "The TITL at 1.1 (idx 3) is named 'xyzzy', and its tokens are 'Carmen', 'jam'."),
    ("Carmen jam", "Carmen iam", "The TITL at 1.1 (idx 3) is named 'Carmen iam', and its tokens are 'Carmen', 'jam'."),
    ("Carmen jam", "carmen jam", "The TITL at 1.1 (idx 3) is named 'carmen jam', and its tokens are 'Carmen', 'jam'."),
    ("Carmen jam", "jam Carmen", "The TITL at 1.1 (idx 3) is named 'jam Carmen', and its tokens are 'Carmen', 'jam'."),
    ("Fictor", "Fictrix", "The TITL at 1.1.4 (idx 17) is named 'Fictrix', and its tokens are 'Fictor'."),
], ids=["a title named with other words", "a title with the edition's spelling of a word that its token respells",
        "a title with other capitals", "a title with its words in another order", "a speaker named with another word"])
def test_validation_refuses_a_title_s_own_name_that_isn_t_its_tokens_in_order(
        monkeypatch, tmp_path, name, renamed, error):
    _process_mixta(monkeypatch, tmp_path)
    _rename_in_the_csv(tmp_path, "TITL", name, renamed)

    with pytest.raises(ValueError, match="^" + re.escape(f"Validation errors found:\n    {error}") + "$"):
        process_work.validate_csv_files(_MIXTA, tmp_path, _CARMEN_WORK)


def _set_in_the_csv(output_dir, from_index: int, column: str, value: int):
    path = output_dir / "work_content_subdivisions.csv"
    subdivisions = pd.read_csv(path, dtype={"editionLabel": str})
    is_the_block = subdivisions["typ"].isin(["VERS", "PARA"]) & (subdivisions["fromIndex"] == from_index)
    subdivisions.loc[is_the_block, column] = value
    subdivisions.to_csv(path, index=False)


@pytest.mark.parametrize("moved, errors", [
    ([(5, "toIndex", 6), (8, "fromIndex", 7)],
     ["The VERS at 1.1.1 (idx 5) has 2 tokens, and its name splits into 3: 'Roma est.'",
      "The VERS at 1.1.1 (idx 7) has 7 tokens, and its name splits into 6: 'Levis “et” iam.'"]),
    ([(0, "toIndex", 1)], ["The PARA at 1.pr (idx 0) has 2 tokens, and its name splits into 3: 'Levis est.'"]),
], ids=["a verse's last token in the next verse's row", "a paragraph's last token in no row"])
def test_validation_refuses_a_verse_or_a_paragraph_whose_row_has_another_number_of_tokens_than_its_name(
        monkeypatch, tmp_path, moved, errors):
    _process_mixta(monkeypatch, tmp_path)
    for from_index, column, value in moved:
        _set_in_the_csv(tmp_path, from_index, column, value)

    with pytest.raises(ValueError, match="^" + re.escape(
            "Validation errors found:\n" + "\n".join(f"    {error}" for error in errors)) + "$"):
        process_work.validate_csv_files(_MIXTA, tmp_path, _CARMEN_WORK)


@pytest.mark.parametrize("moved, error", [
    ([(4, "toIndex", 5), (4, "fromIndex", 5)],
     "The VERS at 1.1 (idx 5) has 'levis' at idx 5, where its name has '[...]': '[...]'"),
    ([(5, "toIndex", 5), (5, "fromIndex", 4)],
     "The VERS at 1.1 (idx 4) has '[...]' at idx 4, where its name has 'levis': 'levis iam'"),
], ids=["a lost line's verse on the word after it, Seneca's letter 115.5's shape",
        "a verse on the lost line before it"])
def test_validation_refuses_a_verse_or_a_paragraph_whose_name_has_a_lost_passage_where_its_row_has_none(
        monkeypatch, tmp_path, moved, error):
    xml = _carmina(_poem("1", '<p>Ait: <quote><l>Roma est</l> <l><gap reason="omitted"/></l> <l>levis iam</l></quote>'
                              '</p>'))
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(xml, tmp_path, _CARMEN_WORK)
    for from_index, column, value in moved:
        _set_in_the_csv(tmp_path, from_index, column, value)

    with pytest.raises(ValueError, match="^" + re.escape(f"Validation errors found:\n    {error}") + "$"):
        process_work.validate_csv_files(xml, tmp_path, _CARMEN_WORK)


def _subdivisions(*rows):
    """Returns the subdivisions of one work, each given as (node, typ, cnt, parent)"""
    return pd.DataFrame([("w", *row) for row in rows], columns=["workId", "node", "typ", "cnt", "parent"])


@pytest.mark.parametrize("subdivisions, errors", [
    (_subdivisions(("v1", "VERS", 0, "p"), ("v2", "VERS", 1, "p")), []),
    (_subdivisions(("v1", "VERS", 0, "p"), ("v3", "VERS", 2, "p")),
     ["For subs, column 'cnt' in group (workId=w, parent=p, typ=VERS) does not contain sequential integers starting "
      "from 0."]),
    (_subdivisions(("b1", "BOOK", 0, None), ("b3", "BOOK", 2, None)),
     ["For subs, column 'cnt' in group (workId=w, parent=nan, typ=BOOK) does not contain sequential integers starting "
      "from 0."]),
    (_subdivisions(("a1", "PARA", 0, "p"), ("a2", "PARA", 1, "p")), []),
    (_subdivisions(("v1", "VERS", 1, "p"), ("v2", "VERS", 1, "p")),
     ["For subs, column 'cnt' in group (workId=w, parent=p, typ=VERS) contains duplicate values."]),
    (_subdivisions(("v1", "VERS", -1, "p")),
     ["For subs, column 'cnt' in group (workId=w, parent=p, typ=VERS) does not contain sequential integers starting "
      "from 0."]),
    (_subdivisions(("v1", "VERS", 0.5, "p"), ("v2", "VERS", 1.5, "p")),
     ["For subs, column 'cnt' in group (workId=w, parent=p, typ=VERS) does not contain sequential integers starting "
      "from 0."]),
    (_subdivisions(("v1", "VERS", -0.5, "p")),
     ["For subs, column 'cnt' in group (workId=w, parent=p, typ=VERS) does not contain sequential integers starting "
      "from 0."]),
    (_subdivisions(("b1", "BOOK", 0, None), ("b2", "BOOK", 0, None)),
     ["For subs, column 'cnt' in group (workId=w, parent=nan, typ=BOOK) contains duplicate values."]),
    (_subdivisions(("p1", "POEM", 0, "b"), ("p3", "POEM", 2, "b")),
     ["For subs, column 'cnt' in group (workId=w, parent=b, typ=POEM) does not contain sequential integers starting "
      "from 0."]),
    (_subdivisions(("p1", "PROL", 0, "b"), ("p3", "PROL", 2, "b")),
     ["For subs, column 'cnt' in group (workId=w, parent=b, typ=PROL) does not contain sequential integers starting "
      "from 0."]),
    (_subdivisions(("e1", "EPIL", 0, "b"), ("e3", "EPIL", 2, "b")),
     ["For subs, column 'cnt' in group (workId=w, parent=b, typ=EPIL) does not contain sequential integers starting "
      "from 0."]),
    (_subdivisions(("t1", "TITL", 0, "p"), ("t2", "TITL", 0, "p")), ["Subdivision p has more than one title."]),
    (_subdivisions(("t1", "TITL", 0, "p"), ("t2", "TITL", 1, "p")),
     ["Title t2 isn't numbered 0.", "Subdivision p has more than one title."]),
    (_subdivisions(("t1", "TITL", 1, "p")), ["Title t1 isn't numbered 0."]),
    (_subdivisions(("t1", "TITL", 0, "p1"), ("t2", "TITL", 0, "p2")), []),
    (_subdivisions(("a1", "PARA", 1, "p")),
     ["For subs, column 'cnt' in group (workId=w, parent=p, typ=PARA) does not contain sequential integers starting "
      "from 0."]),
], ids=["verses counted from 0", "verses that skip a number", "books that skip a number", "two paragraphs of a poem",
        "a verse number twice", "a negative verse number", "verses numbered 0.5 and 1.5", "a verse numbered -0.5",
        "a book number twice", "poems that skip a number",
        "prologues that skip a number", "epilogues that skip a number", "two titles of a poem",
        "two titles of a poem numbered 0 and 1", "a title numbered 1", "a title of each poem",
        "a paragraph numbered 1"])
def test_subdivisions_are_counted_among_their_siblings_of_the_same_type(subdivisions, errors):
    found = []

    process_work.check_subdivision_numbers(found, subdivisions)

    assert found == errors


def _numbered(*rows):
    """Returns rows of one work, each given as (parent, cnt)"""
    return pd.DataFrame([("w", *row) for row in rows], columns=["workId", "parent", "cnt"])


@pytest.mark.parametrize("numbered, errors", [
    (_numbered(("p3", 0), ("p2", 2), ("p1", 1), ("p3", 1), (None, 3), ("p2", 0), ("p1", 1)),
     ["For rows, column 'cnt' in group (workId=w, parent=p1) contains duplicate values.",
      "For rows, column 'cnt' in group (workId=w, parent=p2) does not contain sequential integers starting from 0.",
      "For rows, column 'cnt' in group (workId=w, parent=nan) does not contain sequential integers starting from 0."]),
    (_numbered(("p1", 0), ("p1", None), ("p2", 1), ("p2", 0)),
     ["For rows, column 'cnt' in group (workId=w, parent=p1) contains duplicate values."]),
    (_numbered(("p1", 0), ("p1", 1), ("p1", None)).astype({"cnt": "Int64"}),
     ["For rows, column 'cnt' in group (workId=w, parent=p1) contains duplicate values."]),
    (_numbered(("p1", "0"), ("p1", "x"), ("p2", "1"), ("p2", "0")),
     ["For rows, column 'cnt' in group (workId=w, parent=p1) does not contain sequential integers starting from 0."]),
    (_numbered(), []),
], ids=["three groups out of sequence around a right one", "a missing number",
        "a missing number after the others, in a nullable column", "a letter for a number", "no rows"])
def test_each_group_out_of_sequence_has_its_error_in_the_groups_order(numbered, errors):
    found = []

    process_work.check_seq_unique_ints_from_0(found, numbered, "rows", "cnt", ["workId", "parent"])

    assert found == errors


def _tokens_of_sentences(*rows):
    """Returns the tokens of one work, each given as (sentenceIdx, wordIdx, tokenType)"""
    return pd.DataFrame([("w", *row) for row in rows], columns=["workId", "sentenceIdx", "wordIdx", "tokenType"])


@pytest.mark.parametrize("tokens, errors", [
    (_tokens_of_sentences((0, 0, 1), (0, 1, 1), (0, None, 4), (1, 0, 1), (1, 2, 1), (2, 1, 3)),
     ["For word indices, column 'wordIdx' in group (workId=w, sentenceIdx=1) does not contain sequential integers "
      "starting from 0.",
      "For word indices, column 'wordIdx' in group (workId=w, sentenceIdx=2) does not contain sequential integers "
      "starting from 0."]),
    (_tokens_of_sentences((0, 0, 1), (2, 0, 1)),
     ["For sentence indices, column 'sentenceIdx' in group (workId=w) does not contain sequential integers starting "
      "from 0."]),
], ids=["two sentences whose words skip a number", "sentences that skip a number"])
def test_words_are_counted_in_their_sentence_and_sentences_in_their_work(tokens, errors):
    found = []

    process_work.check_sentence_and_word_idx(found, tokens)

    assert found == errors


def _subdivisions_over_tokens(*rows):
    """Returns subdivisions, each given as (node, parent, fromIndex, toIndex)"""
    return pd.DataFrame(rows, columns=["node", "parent", "fromIndex", "toIndex"])


@pytest.mark.parametrize("subdivisions, errors", [
    (_subdivisions_over_tokens(("v1", "p", 0, 4), ("v2", "p", 5, 9), ("p", "b", 0, 9), ("b", None, 0, 9)), []),
    (_subdivisions_over_tokens(("v1", "p1", 0, 5), ("v2", "p2", 4, 9), ("p2", "b", 5, 10), ("p1", "b", 0, 4),
                               ("b", None, 0, 9), ("v3", "p1", 9, 9)),
     ["Child node v2 indices [4, 9] are out of range of parent node p2 indices [5, 10].",
      "Child node v1 indices [0, 5] are out of range of parent node p1 indices [0, 4].",
      "Child node v3 indices [9, 9] are out of range of parent node p1 indices [0, 4].",
      "Child node p2 indices [5, 10] are out of range of parent node b indices [0, 9]."]),
    (_subdivisions_over_tokens((None, "b", 3, 4), ("b", None, 0, 9)), []),
], ids=["each inside its parent", "a start before the parent's, and three ends after it",
        "a subdivision without a node, and one without a parent"])
def test_a_subdivision_outside_its_parent_has_its_error_in_the_parents_order(subdivisions, errors):
    found = []

    process_work.check_children_within_parent_range(found, subdivisions)

    assert found == errors


def test_validation_refuses_a_verse_that_ends_after_its_poem(carmen):
    path = carmen / "work_content_subdivisions.csv"
    subdivisions = pd.read_csv(path, dtype={"editionLabel": str})
    subdivisions.loc[subdivisions["typ"] == "POEM", "toIndex"] = 13
    subdivisions.to_csv(path, index=False)

    with pytest.raises(ValueError, match="^" + re.escape(
            "Validation errors found:\n    Child node 40c92b81-83b4-55d2-8a1d-89047373cbfd indices [10, 14] are out of "
            "range of parent node 89154572-d19f-5af8-81bb-948d2d7de0bb indices [0, 13].") + "$"):
        process_work.validate_csv_files(_CARMEN, carmen, _CARMEN_WORK)


def test_each_word_with_other_letters_than_morpheus_s_has_its_error_or_its_warning(monkeypatch, caplog):
    _morpheus(monkeypatch, {"iam": ["jam"], "iamque": ["jam"], "voluit": ["voluit", "volvit"],
                            "voluitque": ["voluit", "volvit"], "maior": ["maior", "major"]})
    words = [("iam", None), ("voluit", None), ("Fictor", None), ("iamque", "que"), ("maior", None), ("iam", None),
             ("iamque", None), ("voluitque", "que")]
    contents = pd.DataFrame([(idx, word, enclitic, int(TokenType.WORD))
                             for idx, (word, enclitic) in enumerate(words)] + [(8, "iam", None, int(TokenType.OTHER))],
                            columns=["idx", "word", "enclitic", "tokenType"])
    found = []

    process_work.check_letters_against_morpheus(found, contents, _CARMEN_LETTERS)

    assert found == ["Found 3 words that Morpheus spells with other letters where the edition prints one for two. "
                     "Examples: 'iam' (idx 0) as 'jam', 'iamque' (idx 3) as 'jamque', 'iam' (idx 5) as 'jam'"]
    assert [message for message in caplog.messages if message.startswith("Found")] == [
        "Found 2 words that Morpheus also spells with the other letter of a pair the edition tells apart, which is "
        "expected where the edition printed that letter: 'voluit' (idx 1), 'voluitque' (idx 7)",
        "Found 3 words that keep the edition's letters because no analysis spells them with their other letters, or "
        "analyses spell them in more than one way: 'Fictor' (idx 2), 'maior' (idx 4) as ['maior', 'major'], "
        "'iamque' (idx 6)"]


def _labelled_subdivisions(*rows):
    """Returns the subdivisions of one work, each given as (node, typ, editionLabel, parent)"""
    return pd.DataFrame([("w", *row) for row in rows], columns=["workId", "node", "typ", "editionLabel", "parent"])


_EVERY_TYPE_LABELLED_AS_THE_EDITION = [("b1", "BOOK", "appendix", None), ("p1", "POEM", "14a", "b1"),
                                       ("p2", "PROL", "prologus", "b1"), ("p3", "EPIL", "epilogus", "b1"),
                                       ("c1", "CHAP", "1", None), ("s1", "SECT", "1", "c1"), ("a2", "ACT", "1", None),
                                       ("s2", "SCEN", "pr", "a2"), ("l1", "LETT", "11A", "b1"),
                                       ("o1", "ORAT", "14", None), ("v1", "VERS", "3ff", "p1"),
                                       ("t1", "TITL", None, "p1"), ("a1", "PARA", None, "s1")]


@pytest.mark.parametrize("subdivisions, errors", [
    (_labelled_subdivisions(*_EVERY_TYPE_LABELLED_AS_THE_EDITION), []),
    (_labelled_subdivisions(("v1", "VERS", None, None)), ["VERS v1 has no editionLabel."]),
    (_labelled_subdivisions(("t1", "TITL", "1", None)),
     ["TITL t1 has an editionLabel, which only BOOK, POEM, PROL, EPIL, CHAP, SECT, ACT, SCEN, LETT, ORAT, VERS have."]),
    (_labelled_subdivisions(("a1", "PARA", None, None), ("v1", "VERS", None, "a1"), ("g1", "LGRP", None, "a1"),
                            ("v2", "VERS", None, "g1")), []),
    (_labelled_subdivisions(("p1", "POEM", "1", None), ("g1", "LGRP", None, "p1"), ("v1", "VERS", None, "g1")),
     ["VERS v1 has no editionLabel."]),
    (_labelled_subdivisions(("s1", "SECT", "1", None), ("v1", "VERS", None, "s1"), ("c1", "CHAP", "1", None),
                            ("g1", "LGRP", None, "c1"), ("v2", "VERS", None, "g1")), []),
    (_labelled_subdivisions(("s1", "SECT", "1", None), ("v1", "VERS", "1", "s1")),
     ["VERS v1 has an editionLabel, which only BOOK, POEM, PROL, EPIL, CHAP, SECT, ACT, SCEN, LETT, ORAT, VERS have."]),
], ids=["every type", "a verse without one", "a title with one", "verses inside a paragraph without one",
        "a verse in a line group of a poem without one",
        "verses straight in a section and in a line group of a chapter without one", "a verse in a section with one"])
def test_the_divisions_that_the_edition_numbers_and_verses_have_an_edition_label_and_other_subdivisions_none(
        subdivisions, errors):
    found = []

    process_work.check_edition_labels(found, subdivisions)

    assert found == errors


@pytest.mark.parametrize("subdivisions, errors", [
    (_subdivisions(("b1", "BOOK", 0, None), ("b2", "BOOK", 1, None), ("p1", "POEM", 0, "b1"), ("v1", "VERS", 0, "p1")),
     []),
    (_subdivisions(("p1", "PROL", 0, None), ("p2", "POEM", 0, None), ("p3", "POEM", 1, None), ("p4", "EPIL", 0, None)),
     []),
    (_subdivisions(("a1", "PROL", 0, None), ("a2", "ACT", 0, None), ("s1", "SCEN", 0, "a2")), []),
    (_subdivisions(("b1", "BOOK", 0, None), ("p1", "POEM", 0, None), ("v1", "VERS", 0, "p1")),
     ["The subdivisions without a parent are BOOK and POEM, but in a work they're all of one type, where a PROL or an "
      "EPIL counts as a POEM or an ACT."]),
    (_subdivisions(("p1", "POEM", 0, None), ("v1", "VERS", 0, "p1"), ("v2", "VERS", 0, None)),
     ["The subdivisions without a parent are POEM and VERS, but in a work they're all of one type, where a PROL or an "
      "EPIL counts as a POEM or an ACT."]),
    (_subdivisions(("b1", "BOOK", 0, None), ("p1", "PROL", 0, None), ("p2", "POEM", 0, "b1")),
     ["The subdivisions without a parent are BOOK and PROL, but in a work they're all of one type, where a PROL or an "
      "EPIL counts as a POEM or an ACT."]),
    (_subdivisions(("b1", "BOOK", 0, None), ("p1", "POEM", 0, "b1"), ("p2", "EPIL", 0, None)),
     ["The subdivisions without a parent are BOOK and EPIL, but in a work they're all of one type, where a PROL or an "
      "EPIL counts as a POEM or an ACT."]),
    (_subdivisions(("p1", "PROL", 0, None), ("p2", "POEM", 0, None), ("a1", "ACT", 0, None)),
     ["The subdivisions without a parent are ACT and POEM and PROL, but in a work they're all of one type, where a "
      "PROL or an EPIL counts as a POEM or an ACT."]),
], ids=["books", "poems with a prologue and an epilogue", "acts with a prologue", "a poem that lost its book",
        "a verse that lost its poem", "a prologue that lost its book", "an epilogue that lost its book",
        "a prologue beside a poem and an act"])
def test_a_work_s_subdivisions_without_a_parent_are_of_one_type_where_a_prologue_or_an_epilogue_is_a_poem_or_an_act(
        subdivisions, errors):
    found = []

    process_work.check_subdivisions_without_a_parent_are_of_one_type(found, subdivisions)

    assert found == errors


def test_validation_refuses_a_prologue_that_lost_its_book(monkeypatch, tmp_path):
    xml = _carmina(_poem("prologus", '<l n="1">Roma est.</l>'))
    work = _CARMEN_WORK._replace(types_by_n={"prologus": "PROL"})
    _morpheus(monkeypatch, {})
    _macronizer_echoes(monkeypatch)
    process_work.process_verse(xml, tmp_path, work)
    path = tmp_path / "work_content_subdivisions.csv"
    subdivisions = pd.read_csv(path, dtype={"editionLabel": str})
    subdivisions.loc[subdivisions["typ"] == "PROL", "parent"] = None
    subdivisions.to_csv(path, index=False)

    with pytest.raises(ValueError, match="^" + re.escape(
            "Validation errors found:\n    The subdivisions without a parent are BOOK and PROL, but in a work they're "
            "all of one type, where a PROL or an EPIL counts as a POEM or an ACT.") + "$"):
        process_work.validate_csv_files(xml, tmp_path, work)


@pytest.mark.parametrize("word, token_type, proper_noun_state, expansion, errors", [
    ("Fictor", TokenType.WORD, ProperNounState.EITHER, None, []),
    ("Fictor", TokenType.WORD, None, None, ["Found 1 words without a properNounState: 'Fictor' at index 0"]),
    ("S.", TokenType.ABBREVIATION, ProperNounState.YES, "Spurius", []),
    ("S.", TokenType.ABBREVIATION, None, "Spurius",
     ["Found 1 abbreviations without their expansion's properNounState: 'S.' at index 0 needs 1"]),
    ("S.", TokenType.ABBREVIATION, ProperNounState.NO, "Spurius",
     ["Found 1 abbreviations without their expansion's properNounState: 'S.' at index 0 needs 1"]),
    ("S.", TokenType.ABBREVIATION, ProperNounState.NO, "salūtem", []),
    ("S.", TokenType.ABBREVIATION, ProperNounState.YES, "salūtem",
     ["Found 1 abbreviations without their expansion's properNounState: 'S.' at index 0 needs 0"]),
    ("S.", TokenType.ABBREVIATION, None, None, []),
    ("XII", TokenType.NUMERAL, ProperNounState.NO, "duodecim", []),
    ("XII", TokenType.NUMERAL, ProperNounState.YES, "duodecim",
     ["Found 1 numerals whose properNounState isn't 0: 'XII' at index 0"]),
    (".", TokenType.PUNCTUATION, None, None, []),
    (".", TokenType.PUNCTUATION, ProperNounState.NO, None,
     ["Found 1 non-word tokens with a properNounState that should be NULL."]),
    ("†", TokenType.EDITORIAL, ProperNounState.YES, None,
     ["Found 1 non-word tokens with a properNounState that should be NULL."]),
    ("Sex.", TokenType.OTHER, ProperNounState.YES, None,
     ["Found 1 non-word tokens with a properNounState that should be NULL."]),
], ids=["a word without an analysis", "a word without a state", "an abbreviation of a name",
        "an abbreviation of a name without a state", "an abbreviation of a name as a common noun",
        "an abbreviation of a common noun", "an abbreviation of a common noun as a name",
        "an abbreviation without its expansion", "a numeral", "a numeral as a name", "punctuation",
        "punctuation with a state", "an editorial mark with a state", "another token with a state"])
def test_abbreviations_numerals_and_other_tokens_have_their_proper_noun_states(word, token_type, proper_noun_state,
                                                                                expansion, errors):
    contents = pd.DataFrame({"idx": [0], "word": [word], "tokenType": [int(token_type)],
                             "properNounState": pd.array([proper_noun_state], dtype="Int64"),
                             "expansion": [expansion]})
    found = []

    process_work.check_proper_noun_states(found, contents)

    assert found == errors


def _publish_carmen(monkeypatch, output_dir, xml=_CARMEN, macronized=_CARMEN_MACRONIZED, work=_CARMEN_WORK):
    _morpheus(monkeypatch, _CARMEN_ANALYSES)
    process_work.determine_proper_noun_state.cache_clear()
    _macronizer_answers(monkeypatch, macronized)
    process_work.publish_work(xml, output_dir, work)


_WORK_FILES = ["author_abbreviations.csv", "authors.csv", "authors_and_works.csv", "unambiguous_macronizations.csv",
               "work_abbreviations.csv", "work_content_roman_days.csv", "work_content_subdivisions.csv",
               "work_content_supplementary.csv", "work_contents.csv", "work_macronizations.csv", "works.csv"]


def test_a_work_that_passes_validation_is_published(monkeypatch, tmp_path):
    _publish_carmen(monkeypatch, tmp_path)

    assert sorted(path.name for path in tmp_path.iterdir()) == _WORK_FILES
    assert _rows(tmp_path / "work_macronizations.csv", "workId") == [
        (0, "Levis", 0), (2, "levis", 0), (6, "lēvis", 0), (8, "levis", 2), (10, "jacēre", 0), (12, "jacere", 0)]


def test_a_work_gets_the_name_letters_corrections_abbreviations_author_and_about_texts_of_its_configuration(
        monkeypatch, tmp_path):
    _process_carmen(monkeypatch, tmp_path,
                    work=_CARMEN_WORK._replace(proper_noun_overrides={0: ('Levis', ProperNounState.YES)}))

    assert _rows(tmp_path / "works.csv", "id") == [("Carmen Fictoris", "An invented work.", "uv", "UV", "i", "I")]
    assert _rows(tmp_path / "authors.csv", "id") == [("Fictor Novus", "An invented poet.", "Zml4dHVyZQ==")]
    assert _rows(tmp_path / "author_abbreviations.csv", "authorId") == [(0, "Fict.")]
    assert _rows(tmp_path / "work_abbreviations.csv", "workId") == [(0, "Carm."), (1, "C. F.")]
    assert pd.read_csv(tmp_path / "work_contents.csv")["properNounState"][0] == ProperNounState.YES


def test_an_override_has_its_word_in_the_edition_s_letters_and_not_in_those_of_its_row(monkeypatch, tmp_path):
    idx_of_iam = 13
    _process_carmen(monkeypatch, tmp_path,
                    work=_CARMEN_WORK._replace(proper_noun_overrides={idx_of_iam: ('iam', ProperNounState.YES)}))

    row = pd.read_csv(tmp_path / "work_contents.csv").iloc[idx_of_iam]
    assert (row["word"], row["properNounState"]) == ('jam', ProperNounState.YES)


def test_an_override_whose_word_is_not_the_edition_s_at_its_idx_is_a_problem_of_the_configuration(
        monkeypatch, tmp_path):
    idx_of_levis_capitalized, idx_of_et, idx_of_levis, idx_of_iam, idx_after_the_last_token = 0, 1, 2, 13, 15
    overrides = {idx_of_levis_capitalized: ('levis', ProperNounState.NO), idx_of_et: ('levis', ProperNounState.NO),
                 idx_of_levis: ('levis', ProperNounState.NO), idx_of_iam: ('jam', ProperNounState.NO),
                 idx_after_the_last_token: ('levis', ProperNounState.NO)}
    with pytest.raises(ValueError) as raised:
        _process_carmen(monkeypatch, tmp_path, work=_CARMEN_WORK._replace(proper_noun_overrides=overrides))

    assert str(raised.value).splitlines()[1:] == [
        f"    urn:cts:latinLit:fict001.fict001.fict-lat1: the configuration's proper_noun_overrides has idx {idx}, "
        f"which isn't the word '{word}' in the edition's letters"
        for idx, word in ((idx_of_levis_capitalized, 'levis'), (idx_of_et, 'levis'), (idx_of_iam, 'jam'),
                          (idx_after_the_last_token, 'levis'))]


# The ids of urn:cts:latinLit:fict001.fict001.fict-lat1 and of its textgroup, urn:cts:latinLit:fict001
_CARMEN_ID = "4851184b-35d9-5a99-b475-a9d4756e8150"
_FICTOR_ID = "62fa5d21-59f8-5bd2-b3b3-943812c2170b"


def test_a_work_its_author_and_its_subdivisions_get_the_ids_of_its_edition_urn(carmen):
    assert pd.read_csv(carmen / "works.csv")["id"].tolist() == [_CARMEN_ID]
    assert pd.read_csv(carmen / "authors.csv")["id"].tolist() == [_FICTOR_ID]
    assert pd.read_csv(carmen / "authors_and_works.csv").values.tolist() == [[_FICTOR_ID, _CARMEN_ID]]
    assert set(pd.read_csv(carmen / "work_abbreviations.csv")["workId"]) == {_CARMEN_ID}
    assert set(pd.read_csv(carmen / "work_contents.csv")["workId"]) == {_CARMEN_ID}
    subdivisions = pd.read_csv(carmen / "work_content_subdivisions.csv", keep_default_na=False)
    assert list(zip(subdivisions["workId"], subdivisions["node"], subdivisions["typ"], subdivisions["parent"])) == [
        (_CARMEN_ID, "91848cbb-a219-599f-9971-33038bc971dd", "BOOK", ""),
        (_CARMEN_ID, "89154572-d19f-5af8-81bb-948d2d7de0bb", "POEM", "91848cbb-a219-599f-9971-33038bc971dd"),
        (_CARMEN_ID, "21706108-ebcd-5193-8be2-78bf983d4249", "VERS", "89154572-d19f-5af8-81bb-948d2d7de0bb"),
        (_CARMEN_ID, "7ddd14b0-28f7-5c6e-9b57-6b4ff5889434", "VERS", "89154572-d19f-5af8-81bb-948d2d7de0bb"),
        (_CARMEN_ID, "40c92b81-83b4-55d2-8a1d-89047373cbfd", "VERS", "89154572-d19f-5af8-81bb-948d2d7de0bb"),
    ]


def test_two_runs_of_a_work_write_the_same_files(monkeypatch, tmp_path):
    _publish_carmen(monkeypatch, tmp_path / "first")
    _publish_carmen(monkeypatch, tmp_path / "second")

    assert {path.name: path.read_bytes() for path in (tmp_path / "first").iterdir()} == {
        path.name: path.read_bytes() for path in (tmp_path / "second").iterdir()}


def test_the_works_of_one_author_share_the_authors_id():
    assert [process_work.ids_of(urn) for urn in ("urn:cts:latinLit:phi0975.phi001.perseus-lat2",
                                                 "urn:cts:latinLit:phi0975.phi001.perseus-lat1",
                                                 "urn:cts:latinLit:phi0472.phi001.perseus-lat2")] == [
        ("e7276bd8-fcd0-5676-8e6d-ab421bbfd713", "4a682258-d132-5d4a-bd4b-16c022598baf"),
        ("1ca63498-c4dc-5b15-8030-e9a769a4e27e", "4a682258-d132-5d4a-bd4b-16c022598baf"),
        ("12dfa26f-8420-5a3f-b60a-791240c6d25c", "b2a008fd-7303-5122-91ee-4488ede21137"),
    ]


@pytest.mark.parametrize("urn", ["urn:cts:latinLit:phi0975.phi001", "urn:cts:latinLit:phi0975.phi001.perseus-lat2:1.1",
                                 "phi0975.phi001.perseus-lat2"], ids=["a work's", "a passage's", "no URN"])
def test_a_configuration_without_an_editions_urn_raises(monkeypatch, tmp_path, urn):
    with pytest.raises(ValueError, match="isn't an edition's CTS URN"):
        _process_carmen(monkeypatch, tmp_path, work=_CARMEN_WORK._replace(edition_urn=urn))


@pytest.mark.parametrize("n, error", [("urn:cts:latinLit:fict001.fict001.fict-lat1", None),
                                      ("urn:cts:latinLit:fict001.fict001.fict-lat2",
                                       "The edition is urn:cts:latinLit:fict001.fict001.fict-lat2, but its "
                                       "configuration says urn:cts:latinLit:fict001.fict001.fict-lat1.")],
                         ids=["the configuration's", "another"])
def test_an_edition_with_a_urn_must_have_its_configurations(monkeypatch, tmp_path, n, error):
    xml = _CARMEN.replace('<div type="edition">', f'<div type="edition" n="{n}">')

    if error is None:
        _process_carmen(monkeypatch, tmp_path, xml=xml)
        assert pd.read_csv(tmp_path / "works.csv")["id"].tolist() == [_CARMEN_ID]
    else:
        with pytest.raises(ValueError, match=re.escape(error)):
            _process_carmen(monkeypatch, tmp_path, xml=xml)


def test_a_work_that_fails_validation_raises_and_leaves_the_published_files_as_they_were(monkeypatch, tmp_path):
    _publish_carmen(monkeypatch, tmp_path)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    # The numeral has no expansion
    numeral_without_expansion = _CARMEN_WORK._replace(
        is_a_numeral_by_idx_of_the_token_that_could_be_a_word={16: False, 18: True},
        period_ends_the_sentence_by_idx_of_the_numeral_before_it={18: True})

    with pytest.raises(ValueError, match="1 abbreviation/numeral tokens missing an 'expansion'"):
        _publish_carmen(monkeypatch, tmp_path, xml=_CARMEN_WITH_I, macronized=_CARMEN_WITH_I_MACRONIZED,
                        work=numeral_without_expansion)
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before
