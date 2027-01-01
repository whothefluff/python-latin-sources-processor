# "Ambiguous"/"ambiguity" is and should always be reserved exclusively for doubtful macronizations,
# both in comments and code. Any other kind of uncertainty should be described with different words

import base64
import itertools
import json
import logging
import os
import re
import tempfile
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from enum import Enum, auto
from functools import cache
from pathlib import Path
from typing import Collection, Dict, FrozenSet, Iterable, Iterator, List, NamedTuple, Sequence, Set, Tuple, TypedDict, \
    Union, cast

import pandas as pd
from latin_numerals import Kind, Recognition, Token, forms_of, is_a_form_of, recognize, value_of

import requests
from scripts.common.macrons import strip_macrons
from scripts.common.publishing import publish
from scripts.common.services import MACRONIZER_URL, morpheus_analyses_by_spelling
from scripts.library.util.abbreviations import KNOWN_ABBREVIATIONS, KNOWN_ABBREVIATIONS_THAT_SPELL_A_WORD, \
    STEMS_BY_ABBREVIATION, starts_with_a_stem_of
from scripts.library.util.beta_code import in_greek_script
from scripts.library.util.csv_reading import read_csv_with_only_empty_fields_as_missing
from scripts.library.util.proper_noun import (
    is_proper_noun_lemma, compute_inherent_state, compute_context_aware_state, ProperNounState,
)
from scripts.library.util.quotation_marks import (
    MARK_CHARACTERS, AddedMark, Mark, PrintedMark, UnsettledMark, characters,
)
from scripts.library.util.roman_days import (
    EVERY_CALENDAR, Day, DayToken, DaysOfAPhrase, MonthNumberByTokenIdx, ReadDays, ResultsByCalendar, Span,
    as_configured, commodus_s_months_by_token_idx, folded, is_a_festival_without_a_fixed_day,
    month_and_day_that_all_share, months_by_token_idx, read_days, results_by_calendar,
)
from scripts.library.util.spelling import (
    LetterConvention, differs_in_told_apart_letters, has_the_letters_of, projected_macronization, respell,
    respell_macronized, spellings_of, token_spellings_of,
)
from scripts.library.util.tei_edition import (
    TEI_NAMESPACE, CodeSwitch, Date, Division, LostPassage, NestedBlock, NoteToCheckAgainstThePage, Numeral,
    QuotedParts, Rendition, TextBlock, read_edition,
)
from scripts.library.util.text_normalization import ictus_bit_mask, normalize_digraphs, without_ictus_marks
from scripts.library.util.token_classification import (
    TokenType, type_of_a_token_that_is_neither_a_numeral_nor_an_abbreviation,
)
from scripts.library.util.unambiguous_macronizations import (
    CertainToken, WorkMacronization, agreed_macronizations, lookup_key, work_macronizations_where_lookup_differs,
)

# Enclitics split off into the `enclitic` column; deliberately a subset of Morpheus' LatinSuff
SPLIT_ENCLITICS: list[str] = ["que", "ne", "ve", "ue", "dum"]

# A text splits into words and single punctuation marks
_SEGMENT_PATTERN = r'\w+|[^\w\s]'
# Python's re has no class for combining marks, so these are their Unicode blocks
_COMBINING_MARKS = '\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f'
# Latin's pattern would cut a word in another language at a combining mark, at Greek's elision sign or at a hyphen
_SEGMENT_IN_ANOTHER_LANGUAGE_PATTERN = rf'(?:[^\W\d_]|[{_COMBINING_MARKS}]|᾽|(?<=[^\W\d_])-(?=[^\W\d_]))+|\S'
_START_OF_A_DIVIDED_WORD_AND_ITS_HYPHEN_AT_THE_END = re.compile(r'[^\W\d_]-\s*$')

_ABBREVIATIONS_WITH_AN_APOSTROPHE_BY_THEIR_PRINTED_SEGMENTS: Dict[Tuple[str, ...], str] = {
    tuple(re.findall(_SEGMENT_PATTERN, printed)): abbreviation
    for abbreviation in KNOWN_ABBREVIATIONS if "'" in abbreviation
    for printed in (abbreviation, abbreviation.replace("'", "’"))}

_KNOWN_ABBREVIATIONS_THAT_SPELL_A_NUMERAL: FrozenSet[str] = frozenset(
    abbreviation for abbreviation in KNOWN_ABBREVIATIONS
    if recognize([Token(abbreviation, is_tagged_as_a_numeral=True)]) == [Recognition.NUMERAL])

CAPITALIZATION_RESET_PUNCTUATION = ".!?:—"

# Punctuation that ends a grammatical sentence for sentenceIdx/wordIdx purposes.
# Deliberately narrower than the CAPITALIZATION_RESET_PUNCTUATION set: a colon
# introduces a clause, it doesn't end a sentence.
SENTENCE_TERMINATORS = ".!?"
_SENTENCE_IDX_BEFORE_THE_FIRST_SENTENCE = -1

_WHAT_MAKES_A_NOTE_ONE_TO_CHECK_BY_ITS_SHAPE = {
    'outside any block': 'stands outside any verse, title or paragraph',
    'marginal': 'is marginal by its n, type or place',
    'holding a verse or a paragraph': 'holds a verse or a paragraph',
    'between two letters': 'stands between two letters, which are read as one word'}


NoteReferenceAndText = Tuple[str, str]
TokenIdx = int
EditionUrnOrNoneOutsideTheCorpus = str | None
MonthTokenIdxOrNoneWhereTheTextNamesNone = TokenIdx | None
ChosenDaysOrNoneWhereTheContextSettlesNone = str | None
WordInTheEditionsLettersAndProperNounState = Tuple[str, ProperNounState | None]


class WorkConfiguration(NamedTuple):
    """The settings of a work's processing that depend on its edition: its URN, how it cites its text, the letters that
    it prints, its tokens' corrections, the work's and author's abbreviations and about texts, and the author's image"""
    edition_urn: str
    work_name: str
    author_name: str
    cited_division_subtypes: Tuple[str, ...]
    types_by_n: Dict[str, str]
    division_types_by_subtype_used_for_another_kind: Dict[str, str]
    letter_convention: LetterConvention
    spellings_beyond_the_letter_convention_by_printed_word: Dict[str, str]
    is_a_numeral_by_idx_of_the_token_that_could_be_a_word: Dict[TokenIdx, bool]
    is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word: Dict[TokenIdx, bool]
    period_ends_the_sentence_by_idx_of_the_numeral_before_it: Dict[TokenIdx, bool]
    is_a_day_by_idx_of_the_token_that_could_be_an_ordinal: Dict[TokenIdx, bool]
    idx_of_the_month_by_idx_of_the_day_s_first_token: Dict[TokenIdx, MonthTokenIdxOrNoneWhereTheTextNamesNone]
    chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results: Dict[
        TokenIdx, ChosenDaysOrNoneWhereTheContextSettlesNone]
    idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token: Dict[TokenIdx, TokenIdx]
    first_idxs_of_days_whose_count_is_checked_against_the_text: List[TokenIdx]
    expansions: Dict[TokenIdx, str]
    macronizations_of_words_printed_short: Dict[TokenIdx, str]
    cited_edition_urns_by_idx_of_the_title_s_first_token: Dict[TokenIdx, EditionUrnOrNoneOutsideTheCorpus]
    unsettled_printed_marks: Dict[TokenIdx, UnsettledMark]
    quotations_inside_printed_marks_by_idx_of_the_opening_mark: Dict[TokenIdx, bool]
    notes_checked_against_the_page: List[NoteReferenceAndText]
    proper_noun_overrides: Dict[TokenIdx, WordInTheEditionsLettersAndProperNounState]
    author_abbreviations: Tuple[str, ...]
    work_abbreviations: Tuple[str, ...]
    work_about_file: str
    author_about_file: str
    author_image_file: str


logging.basicConfig(level=logging.INFO)


def _as_a_list(one_or_several: Dict | List[Dict]) -> List[Dict]:
    return one_or_several if isinstance(one_or_several, list) else [one_or_several]


def _entries_of(analysis: Dict) -> List[Dict]:
    # Morpheus's answer to an unknown word has no Body
    return [body["rest"]["entry"] for body in _as_a_list(analysis["RDF"]["Annotation"].get("Body", []))]


def _is_an_imperative_interjection_or_adverb(inflection: Dict) -> bool:
    return (inflection.get("mood", {}).get("$") == "imperative"
            or inflection.get("pofs", {}).get("$") in ("exclamation", "adverb"))


def _lowercase_surface_form_without_morpheus_marks(inflection: Dict) -> str:
    """Returns the inflection's stem and suffix as one spelling. Morpheus's marks are _ and ^ for vowel length, :
    after a compound's prefix (ob:jurg) and * for an empty suffix (vir)"""
    term = inflection["term"]
    return re.sub(r'[_^:*\-]', '', term["stem"]["$"] + term.get("suff", {}).get("$", "")).lower()


class MorpheusAnswer(NamedTuple):
    """Morpheus's answer to one query"""
    lemmas: FrozenSet[str]
    #: Without the enclitic that Morpheus splits off
    lowercase_surfaces_without_marks: FrozenSet[str]
    dum_can_follow: bool


_NO_ANSWER = MorpheusAnswer(frozenset(), frozenset(), False)


def _any_surface_spells(word: str, surfaces: FrozenSet[str], convention: LetterConvention) -> bool:
    return bool(spellings_of(word, surfaces, convention))


def _answer_in(analysis: Dict) -> MorpheusAnswer:
    entries = _entries_of(analysis)
    inflections = [inflection for entry in entries for inflection in _as_a_list(entry["infl"])]
    return MorpheusAnswer(frozenset(entry["dict"]["hdwd"]["$"] for entry in entries),
                          frozenset(map(_lowercase_surface_form_without_morpheus_marks, inflections)),
                          any(map(_is_an_imperative_interjection_or_adverb, inflections)))


# Morpheus has 10 seconds for a request, and answers this many in 1 to 2
_SPELLINGS_PER_REQUEST = 1000

_answers_by_spelling: Dict[str, MorpheusAnswer] = {}


def _ask_morpheus_for_each_without_an_answer(spellings: Iterable[str]):
    """Asks with strictCase: a capitalized word gets no analysis when all its forms are lowercase, and the other way
    round."""
    unanswered = [spelling for spelling in dict.fromkeys(spellings) if spelling not in _answers_by_spelling]
    for start in range(0, len(unanswered), _SPELLINGS_PER_REQUEST):
        analyses = morpheus_analyses_by_spelling(unanswered[start:start + _SPELLINGS_PER_REQUEST], strictCase="1")
        _answers_by_spelling.update((spelling, _answer_in(analysis)) for spelling, analysis in analyses.items())


def _lookup(word: str) -> MorpheusAnswer:
    if not word or not word.isalpha():
        return _NO_ANSWER
    _ask_morpheus_for_each_without_an_answer([word])
    return _answers_by_spelling[word]


class _Analysis(Enum):
    WHOLE = auto()
    SPLIT = auto()
    NONE = auto()


def _analysis_of(word: str, answer: MorpheusAnswer, convention: LetterConvention) -> Tuple[_Analysis, str | None]:
    """Says whether the answer analyzes the whole word, or the word without an ending of SPLIT_ENCLITICS that Morpheus
    split off, and which one, or neither. A dum split counts only when dum can follow the host. An answer that no
    spelling lines up with, such as one for an assimilated prefix (affert), is the whole word."""
    if not answer.lemmas:
        return _Analysis.NONE, None
    lower = word.lower()
    surfaces = answer.lowercase_surfaces_without_marks
    if surfaces and not _any_surface_spells(lower, surfaces, convention):
        for ending in SPLIT_ENCLITICS:
            if lower.endswith(ending) and _any_surface_spells(lower[:-len(ending)], surfaces, convention):
                if ending == "dum" and not answer.dum_can_follow:
                    return _Analysis.NONE, None
                return _Analysis.SPLIT, ending
    return _Analysis.WHOLE, None


def _host_answer(word: str, enclitic: str) -> MorpheusAnswer:
    """Returns Morpheus's answer for the word without the enclitic, in the word's case.
    For Morpheus builds that don't strip enclitics themselves, e.g. with a4d8f61 applied"""
    host = word[:-len(enclitic)]
    logging.warning("Analysis for '%s' was empty. Retrying with stem '%s'.", word, host)
    answer = _lookup(host)
    if not answer.lemmas or (enclitic == "dum" and not answer.dum_can_follow):
        return _NO_ANSWER
    logging.warning("'%s'-'%s' found", host, enclitic)
    return answer


class MorpheusReading(NamedTuple):
    """Morpheus's answers for a word, whatever its place in the text"""
    enclitic: str | None
    answer_for_lowercase_word_or_host: MorpheusAnswer
    answer_for_capitalized_word_or_host: MorpheusAnswer


_NO_READING = MorpheusReading(None, _NO_ANSWER, _NO_ANSWER)


@cache
def _morpheus_reading(lower: str, convention: LetterConvention) -> MorpheusReading:
    """Asks Morpheus for the lowercase word and the word capitalized. Then:
    1. When either answer is the whole word, there's no enclitic, and a split in the other is dropped: Iove is
       Juppiter, not io and ve.
    2. Otherwise, when either is a split, that's the enclitic, the lowercase one first. A case without an analysis gets
       its host's, since a capitalized host can be a name that the lowercase split doesn't show.
    3. Otherwise, the word without its ending of SPLIT_ENCLITICS is asked for in both cases, and the ending is the
       enclitic when either answers."""
    if not lower.isalpha():
        return _NO_READING
    words = (lower, lower.capitalize())
    answers = tuple(_lookup(word) for word in words)
    analyses = tuple(_analysis_of(word, answer, convention) for word, answer in zip(words, answers))

    if any(analysis is _Analysis.WHOLE for analysis, _ in analyses):
        return MorpheusReading(None, *(answer if analysis is _Analysis.WHOLE else _NO_ANSWER
                                       for answer, (analysis, _) in zip(answers, analyses)))

    splits = [ending for analysis, ending in analyses if analysis is _Analysis.SPLIT]
    enclitic = splits[0] if splits else next((ending for ending in SPLIT_ENCLITICS if lower.endswith(ending)), None)
    if enclitic is None or enclitic == lower:
        return _NO_READING
    answers = tuple(answer if analysis is _Analysis.SPLIT else _host_answer(word, cast(str, enclitic))
                    for word, answer, (analysis, _) in zip(words, answers, analyses))
    if not any(answer.lemmas for answer in answers):
        return _NO_READING
    return MorpheusReading(enclitic, *answers)


def _ask_morpheus_at_once_for_the_readings_of(words: Iterable[str]):
    """Asks for each word, and each host without an ending of SPLIT_ENCLITICS, in lowercase and capitalized."""
    lowercase_words = [word.lower() for word in words]
    words_and_hosts = [form for word in lowercase_words
                       for form in (word, *(word[:-len(ending)] for ending in SPLIT_ENCLITICS
                                            if word.endswith(ending) and word != ending))]
    _ask_morpheus_for_each_without_an_answer(
        spelling for form in words_and_hosts for spelling in (form, form.capitalize()))


def find_enclitic(word_to_analyze: str, convention: LetterConvention) -> str | None:
    """Returns the enclitic that Morpheus splits off the word in either case, from the lowercase answer first"""
    return _morpheus_reading(word_to_analyze.lower(), convention).enclitic


def morpheus_surfaces(word: str, convention: LetterConvention) -> FrozenSet[str]:
    """Returns Morpheus's spellings of the word (stem and suffix, lowercase, without macrons)"""
    reading = _morpheus_reading(word.lower(), convention)
    return (reading.answer_for_lowercase_word_or_host.lowercase_surfaces_without_marks
            | reading.answer_for_capitalized_word_or_host.lowercase_surfaces_without_marks)


def spelled_with_morpheus_letters(word: str, convention: LetterConvention) -> str:
    return respell(word, find_enclitic(word, convention), morpheus_surfaces(word, convention), convention)


def _title_spelled_like_its_tokens(title: str, tokens: List[list], convention: LetterConvention,
                                   spellings_beyond_the_letter_convention_by_printed_word: Dict[str, str]) -> str:
    spellings: Dict[str, str] = {token[2]: spelled_with_morpheus_letters(token[2], convention)
                                 for token in tokens if token[5] == TokenType.WORD}

    def word_spelled_like_its_token(word: re.Match[str]) -> str:
        spelling = spellings_beyond_the_letter_convention_by_printed_word.get(word[0], word[0])
        return spellings.get(spelling, spelling)

    return re.sub(r'\w+', word_spelled_like_its_token, title)


def project_display_casing(original: str, macronized: str) -> str:
    """

    :param original:
    :param macronized:
    :return:
    """
    if not original:
        return macronized
    # ALL CAPS
    if original == original.upper() and len(original) > 1:
        return macronized.upper()
    # Title Case
    if original[0].isupper() and original[0] != original[0].lower():
        return macronized[0].upper() + macronized[1:].lower()
    # lowercase
    if original == original.lower():
        return macronized.lower()
    # passthrough
    return macronized


def apply_norm_casing(text: str, proper_noun_state) -> str:
    """

    :param text:
    :param proper_noun_state:
    :return:
    """
    if not text:
        return text
    if proper_noun_state in (1, 2):
        return text[0].upper() + text[1:].lower()
    return text.lower()


@cache
def determine_proper_noun_state(word_in_text: str, is_sentence_start: bool, prev_word_was_capitalized: bool,
                                convention: LetterConvention) -> Tuple[ProperNounState | None, ProperNounState | None]:
    """
    Determines both the inherent (based only on dictionary lookups) and context-aware
    (using sentence start and capitalization sequences) proper noun states for a word.

    It handles consecutive capitalized words as a sequence, aligning with *macronizer* logic.

    Returns: A tuple of (inherent_state, context_aware_state), both None for non-alphabetic
    tokens. The inherent state is None for a word that cannot be analyzed at all; a word's
    context-aware state is never None
    """
    if not word_in_text or not word_in_text.isalpha():
        return None, None

    word_is_capitalized = word_in_text[0].isupper()

    # Perform dictionary lookups. This part is PURE and based only on
    # word forms, completely independent of context.
    reading = _morpheus_reading(word_in_text.lower(), convention)
    analyses_lower = reading.answer_for_lowercase_word_or_host.lemmas
    analyses_upper = reading.answer_for_capitalized_word_or_host.lemmas

    # A word has a common form if its lowercase analysis returns anything,
    # OR if its capitalized analysis contains a lowercase lemma.
    # Check analysis for 'hercle' which has lemma Hercules
    has_common_word_analysis = bool(analyses_lower) or any(not is_proper_noun_lemma(lemma) for lemma in analyses_upper)

    # A word has a proper form if its capitalized analysis contains a capitalized lemma.
    has_proper_noun_analysis = any(is_proper_noun_lemma(lemma) for lemma in analyses_upper)

    inherent_state = compute_inherent_state(has_common_word_analysis, has_proper_noun_analysis)

    # Capitalization is "forgivable" if it's at the start of a sentence OR part of a capitalized sequence.
    is_forgivable_context = is_sentence_start or prev_word_was_capitalized
    context_aware_state = compute_context_aware_state(inherent_state, word_is_capitalized, is_forgivable_context)

    return inherent_state, context_aware_state


class TokenResult(TypedDict):
    word: str
    is_word: bool
    macronized: str
    uncertainty_mask: int
    candidates: list[str]


def macronize_text(text: str) -> List[TokenResult]:
    """
    Calls the local macronization API to get macronization data for a given text.
    Raises when the request fails.
    """
    payload = {"text": text, "clean": False}
    headers = {"Content-Type": "application/json"}
    try:
        # Set a generous timeout as macronizing a large text can take time
        response = requests.post(MACRONIZER_URL, data=json.dumps(payload), headers=headers, timeout=300)
        response.raise_for_status()
        results = response.json().get('results', [])
        for res in results:
            if 'macronized' in res and res['macronized']:
                res['macronized'] = normalize_digraphs(res['macronized'])

        return results

    except requests.exceptions.RequestException:
        logging.error("Error calling macronization API")
        raise


class _CharacterMasks(NamedTuple):
    """The edition's marks on the characters of a token, a mask for each kind: bit N for its Nth character"""
    ictus: int
    italic: int
    bold: int
    overline: int
    box: int


class _WordInContext(NamedTuple):
    idx: TokenIdx
    is_capitalization_forgivable: bool
    follows_a_capitalized_word: bool


def _process_text_segments(
        segments: List[str],
        masks_of_the_tokens: List[_CharacterMasks],
        work_id: str,
        fragment_index: int,
        sentence_idx: int,
        word_idx: int,
        source_ref: str,
        is_capitalization_forgivable: bool,
        starts_new_sentence: bool,
        work_contents_data: List,
        words_in_context: List[_WordInContext],
        work: WorkConfiguration,
        idxs_of_the_numerals: Set[int],
        idxs_of_the_abbreviations: Set[int],
        idxs_of_the_numerals_whose_period_ends_no_sentence: Set[int],
        idxs_in_another_language: Set[int],
        idxs_of_the_rests_of_divided_words: Set[int],
        idxs_that_start_a_nested_block: Set[int],
        idxs_that_follow_an_opener: Set[int],
) -> Tuple[int, int, int, bool, bool]:
    """
    Two independent context flags are threaded through, on purpose:

    - is_capitalization_forgivable: poetic convention capitalizes a line's first
      word regardless of grammar. Reset by the caller at the start of every
      line/head, and here at the first token of a block inside a paragraph and
      at the token after an opener. Only feeds the proper-noun heuristic.
    - starts_new_sentence: real sentence boundary, driven only by actual
      terminal punctuation and the end of an opener (plus a forced reset at
      book/poem starts). NOT reset per verse line — Latin verse sentences
      routinely run over several lines.
    """
    prev_word_was_capitalized = False

    for segment, masks in zip(segments, masks_of_the_tokens):

        if fragment_index in idxs_that_start_a_nested_block:
            is_capitalization_forgivable = True

        if fragment_index in idxs_that_follow_an_opener:
            is_capitalization_forgivable = True
            starts_new_sentence = True

        if starts_new_sentence:
            sentence_idx += 1
            word_idx = 0
            starts_new_sentence = False

        # A word in another language is no Latin word, whatever its letters
        t_type = _token_type_in_a_code_switch(segment) if fragment_index in idxs_in_another_language \
            else TokenType.OTHER if fragment_index in idxs_of_the_rests_of_divided_words \
            else TokenType.NUMERAL if fragment_index in idxs_of_the_numerals \
            else TokenType.ABBREVIATION if fragment_index in idxs_of_the_abbreviations \
            else type_of_a_token_that_is_neither_a_numeral_nor_an_abbreviation(segment)
        if (masks.overline or masks.box) and t_type != TokenType.NUMERAL:
            rendition = 'overline' if masks.overline else 'box'
            raise ValueError(f"{work.edition_urn}: the {rendition} rendition at {source_ref} covers '{segment}' (idx "
                             f"{fragment_index}), a token of type {int(t_type)}, but only a numeral takes an overline "
                             f"or a box.")
        expansion = work.expansions.get(fragment_index) if t_type <= 3 else None

        state_without_morpheus = None
        # An abbreviation's state is its expansion's, and a numeral's is 0, whatever Morpheus answers for the letters
        if t_type == TokenType.ABBREVIATION and expansion is not None:
            state_without_morpheus = _proper_noun_state_by_the_expansion_s_first_letter(expansion)
        elif t_type == TokenType.NUMERAL:
            state_without_morpheus = ProperNounState.NO

        current_word_idx = None
        if t_type <= 3:
            current_word_idx = word_idx
            word_idx += 1

        work_contents_data.append([
            work_id, fragment_index, segment, source_ref, state_without_morpheus,
            int(t_type), sentence_idx, current_word_idx, None, expansion, *masks,
        ])

        if t_type == TokenType.WORD:
            words_in_context.append(
                _WordInContext(fragment_index, is_capitalization_forgivable, prev_word_was_capitalized))
        is_a_period_that_ends_no_sentence = fragment_index - 1 in idxs_of_the_abbreviations \
            or fragment_index - 1 in idxs_of_the_numerals_whose_period_ends_no_sentence
        if t_type <= 3:
            prev_word_was_capitalized = segment[0].isupper()
            is_capitalization_forgivable = False
        elif not is_a_period_that_ends_no_sentence:
            prev_word_was_capitalized = False

        if t_type == TokenType.PUNCTUATION and not is_a_period_that_ends_no_sentence:
            if segment in CAPITALIZATION_RESET_PUNCTUATION:
                is_capitalization_forgivable = True
            if segment in SENTENCE_TERMINATORS:
                starts_new_sentence = True

        fragment_index += 1

    return fragment_index, sentence_idx, word_idx, is_capitalization_forgivable, starts_new_sentence


def _proper_noun_state_by_the_expansion_s_first_letter(expansion: str) -> ProperNounState:
    return ProperNounState.YES if expansion[:1].isupper() else ProperNounState.NO


def _token_type_in_a_code_switch(segment: str) -> TokenType:
    """Returns OTHER for a word, since it's no Latin word, and the usual type for a sign"""
    return TokenType.OTHER if any(character.isalpha() for character in segment) \
        else type_of_a_token_that_is_neither_a_numeral_nor_an_abbreviation(segment)


def _consume_clitic_tokens(word: str, api_tokens: List[TokenResult], cursor: int) -> Tuple[str, int, int]:
    """
    Greedily concatenates api_tokens starting at cursor until their combined
    surface form matches word. Undoes the macronizer's own clitic-splitting
    (e.g. "nullamque" comes back as two tokens, "nullam" + "que").
    Returns (macronized_word, uncertainty_mask, new_cursor).
    Raises if the tokens can't be made to match word — a desync here means
    everything after it is unreliable, so there's no safe way to continue.
    """
    if cursor == len(api_tokens):
        raise RuntimeError(f"The macronizer's results ran out before '{word}'.")
    reconstructed, macronized, mask = "", "", 0
    while cursor < len(api_tokens) and len(reconstructed) < len(word):
        token = api_tokens[cursor]
        mask |= token['uncertainty_mask'] << len(reconstructed)
        reconstructed += token['word']
        macronized += token['macronized']
        cursor += 1
    if reconstructed != word:
        raise RuntimeError(
            f"Clitic reassembly failed. Expected '{word}', reconstructed '{reconstructed}'."
        )
    return macronized, mask, cursor


def _without_the_spaces_between_printed_groups(numeral_or_another_token: str) -> str:
    return numeral_or_another_token.replace(' ', '')


def _raise_for_results_left_over(api_tokens: List[TokenResult], cursor: int):
    """Raises when api_tokens has results after cursor, where matching them with the text's tokens ended."""
    if cursor < len(api_tokens):
        raise RuntimeError(f"The macronizer returned {len(api_tokens) - cursor} more results than the text has tokens, "
                           f"from '{api_tokens[cursor]['word']}'.")


def _reassemble_clitic_tokens(target_words: List[str], api_tokens: List[TokenResult]) -> Dict[str, Tuple[str, int]]:
    """
    Maps each word in target_words to its (macronized_word, uncertainty_mask),
    reconstructing across clitic splits via _consume_clitic_tokens.
    """
    result: Dict[str, Tuple[str, int]] = {}
    cursor = 0
    for word in target_words:
        macronized, mask, cursor = _consume_clitic_tokens(word, api_tokens, cursor)
        result[word] = (macronized, mask)
    _raise_for_results_left_over(api_tokens, cursor)
    return result


def _get_macronization_data_from_api(words: Set[str]) -> Dict[str, Tuple[str, int]]:
    """
    Takes a set of words, calls the macronizer API, and returns a dictionary mapping
    each original word to a tuple of (macronized_word, uncertainty_mask).
    """
    if not words:
        return {}

    sorted_words = sorted(words)
    # The leading "et" provides context to avoid sentence-start capitalization logic for the first word.
    # It also never has status 2
    text_for_api = "et " + " et ".join(sorted_words)
    api_tokens = [res for res in macronize_text(text_for_api) if not res['word'].isspace()]
    macronizations = _reassemble_clitic_tokens(text_for_api.split(), api_tokens)
    return {word: macronizations[word] for word in sorted_words}


def _full_uncertainty_mask(word: str) -> int:
    """Calculates the full uncertainty mask for a word of given length."""
    if len(word) > 0:
        return (1 << len(word)) - 1
    return 0


def _different_macronizations_depending_on_status(words_state_2: Set[str]) -> Tuple[Set[str], Set[str]]:
    """
    Identifies words that have _specific_ different macronizations when capitalized vs. lowercase,
    ensuring that BOTH forms are actually known by the macronizer.
    Returns:
    - uncertain: set of lowercase words where both forms are known but macronize differently
    - cap_unknown: set of lowercase words where the capitalized form is unknown to the macronizer
    """
    if not words_state_2:
        return set(), set()

    # Create sets of capitalized and lowercase versions for the API calls
    cap_words = {word.capitalize() for word in words_state_2}
    lower_words = {word.lower() for word in words_state_2}

    logging.info("Batch analyzing %s macrons of potential proper nouns...", len(words_state_2))
    cap_macrons_data = _get_macronization_data_from_api(cap_words)
    lower_macrons_data = _get_macronization_data_from_api(lower_words)

    uncertain = set()
    cap_unknown = set()
    for word in words_state_2:
        cap_form = word.capitalize()
        lower_form = word.lower()

        # Get the macronization results for both forms
        macronized_cap, mask_cap = cap_macrons_data.get(cap_form, ("", 0))
        macronized_lower, mask_lower = lower_macrons_data.get(lower_form, ("", 0))

        # Calculate what a "completely unknown" mask would look like for each form
        full_mask_cap = _full_uncertainty_mask(cap_form)
        full_mask_lower = _full_uncertainty_mask(lower_form)

        # A word is "known" if its uncertainty mask is not the full mask
        cap_is_known = mask_cap != full_mask_cap
        lower_is_known = mask_lower != full_mask_lower

        if cap_is_known and lower_is_known:
            # Now that we know both are valid results, we can compare them.
            if macronized_cap.lower() != macronized_lower.lower():
                uncertain.add(lower_form)
        elif not cap_is_known and lower_is_known:
            # The macronizer doesn't know the capitalized form at all.
            # We can't safely fabricate a capitalized entry from the lowercase one.
            cap_unknown.add(lower_form)
        # If the lowercase form is unknown, we ignore it entirely — it's a case
        # of missing dictionary data, not proper-noun-based ambiguity.

    logging.info("Found %s words with uncertain macronization due to them maybe being proper nouns.", len(uncertain))
    logging.info("Found %s words where the capitalized form is unknown to the macronizer.", len(cap_unknown))
    return uncertain, cap_unknown


_EDITION_URN = re.compile(r'(?P<textgroup_urn>urn:cts:[^:]+:[^.:]+)\.[^.:]+\.[^.:]+')


class WorkIds(NamedTuple):
    work_id: str
    author_id: str


def ids_of(edition_urn: str) -> WorkIds:
    """Returns the ids of a work and its author, the same on every run: the work's from its edition's URN, and the
    author's from the URN's textgroup, which the author's other works share, such as urn:cts:latinLit:phi0975 for
    urn:cts:latinLit:phi0975.phi001.perseus-lat2. Raises when it isn't an edition's URN."""
    urn = _EDITION_URN.fullmatch(edition_urn)
    if urn is None:
        raise ValueError(f"'{edition_urn}' isn't an edition's CTS URN, such as "
                         f"urn:cts:latinLit:phi0975.phi001.perseus-lat2.")
    return WorkIds(str(uuid.uuid5(uuid.NAMESPACE_URL, edition_urn)),
                   str(uuid.uuid5(uuid.NAMESPACE_URL, urn['textgroup_urn'])))


class _Segment(NamedTuple):
    """A word or punctuation mark of a text, and where it starts and ends in the text"""
    text: str
    start: int
    end: int
    is_in_another_language: bool = False
    is_tagged_as_a_numeral: bool = False
    values_stated_by_the_edition_for_a_tagged_numeral: Tuple[str, ...] = ()


def _segments_of(text: str) -> List[_Segment]:
    """Splits the text into words and punctuation marks, with each known abbreviation before a period as one segment"""
    matches = list(re.finditer(_SEGMENT_PATTERN, text, re.UNICODE))
    raw_segments = [match.group() for match in matches]

    segments = []
    i = 0
    # An abbreviation's apostrophe is one of its letters, so Manius's is one segment: ["M", "'", "."] -> ["M'", "."]
    while i < len(raw_segments):
        printed = next((pieces for pieces in _ABBREVIATIONS_WITH_AN_APOSTROPHE_BY_THEIR_PRINTED_SEGMENTS
                        if raw_segments[i:i + len(pieces) + 1] == [*pieces, "."]), None)
        if printed is not None:
            end = matches[i + len(printed) - 1].end()
            segments.append(_Segment(_ABBREVIATIONS_WITH_AN_APOSTROPHE_BY_THEIR_PRINTED_SEGMENTS[printed],
                                     matches[i].start(), end))
            i += len(printed)
        else:
            segments.append(_Segment(raw_segments[i], matches[i].start(), matches[i].end()))
            i += 1
    return segments


def _segments_in_another_language(text: str) -> List[_Segment]:
    return [_Segment(match.group(), match.start(), match.end(), True)
            for match in re.finditer(_SEGMENT_IN_ANOTHER_LANGUAGE_PATTERN, text)]


def _segments_of_a_piece(piece: str, code_switch_ranges: List[Tuple[int, int]]) -> List[_Segment]:
    """Splits a piece of a block's text into segments, by a code-switch's rules inside the ranges, which come in order,
    and by Latin's rules outside them"""
    edges = [0, *itertools.chain.from_iterable(code_switch_ranges), len(piece)]
    return [segment._replace(start=start + segment.start, end=start + segment.end)
            for (start, end), split in zip(itertools.pairwise(edges),
                                           itertools.cycle((_segments_of, _segments_in_another_language)))
            for segment in split(piece[start:end])]


def _starts_a_word(numeral: Numeral, segments: List[_Segment], piece: str) -> bool:
    return any(segment.start == numeral.start and piece[numeral.end:segment.end].isalpha() for segment in segments)


def _numeral_around(segment: _Segment, numerals: Sequence[Numeral]) -> Numeral | None:
    return next((numeral for numeral in numerals if numeral.start <= segment.start < numeral.end), None)


def _with_each_tagged_numeral_as_one_segment(segments: List[_Segment], numerals: Sequence[Numeral],
                                             piece: str) -> List[_Segment]:
    """Joins the segments inside each numeral into one, with a space for the white space between its printed groups"""
    return [segment
            for numeral, inside in itertools.groupby(segments, key=lambda each: _numeral_around(each, numerals))
            for segment in ([_joined_into_a_tagged_numeral(list(inside), piece, numeral)] if numeral is not None
                            else inside)]


def _joined_into_a_tagged_numeral(segments: List[_Segment], piece: str, numeral: Numeral) -> _Segment:
    start, end = segments[0].start, segments[-1].end
    return _Segment(' '.join(piece[start:end].split()), start, end, is_tagged_as_a_numeral=True,
                    values_stated_by_the_edition_for_a_tagged_numeral=numeral.values_stated_by_the_edition)


def _states(stated_value: str, value: int) -> bool:
    # Editions group a value's digits with commas (660,000), and one starts a value with a zero (0120)
    return stated_value.replace(',', '').lstrip('0') == str(value)


def _code_switch_ranges_in_a_piece(index: int, piece: str,
                                   code_switches: Tuple[CodeSwitch, ...]) -> List[Tuple[int, int]]:
    return [(code_switch.start if index == code_switch.first_piece else 0,
             code_switch.end if index == code_switch.last_piece else len(piece))
            for code_switch in code_switches if code_switch.first_piece <= index <= code_switch.last_piece]


_RENDITIONS_IN_THE_ORDER_OF_THE_MASKS = ('italic', 'bold', 'overline', 'box')


def _text_and_masks(segment: _Segment, piece: str, renditions: Sequence[Rendition],
                    spellings_beyond_the_letter_convention_by_printed_word: Dict[str, str]
                    ) -> Tuple[str, _CharacterMasks]:
    printed = cast(str, normalize_digraphs(segment.text))
    places = _places_of_the_characters_of_the_token(segment, piece)
    rendered = [_mask_of_a_rendition(kind, places, renditions) for kind in _RENDITIONS_IN_THE_ORDER_OF_THE_MASKS]
    return (segment.text, _CharacterMasks(0, *rendered)) if segment.is_in_another_language \
        else (spellings_beyond_the_letter_convention_by_printed_word.get(printed) or without_ictus_marks(printed),
              _CharacterMasks(ictus_bit_mask(printed), *rendered))


def _places_of_the_characters_of_the_token(segment: _Segment, piece: str) -> List[int]:
    """Returns the place in the piece of each character of the segment's token, where a ligature's two letters share
    one in Latin, and so does each run of white space"""
    places = [place for place in range(segment.start, segment.end)
              if not piece[place].isspace() or not piece[place - 1].isspace()]
    return places if segment.is_in_another_language \
        else [place for place in places for _ in cast(str, normalize_digraphs(piece[place]))]


def _mask_of_a_rendition(kind: str, places: List[int], renditions: Sequence[Rendition]) -> int:
    return sum(1 << position for position, place in enumerate(places)
               if any(rendition.kind == kind and rendition.start <= place < rendition.end for rendition in renditions))


def _positions_from_to(places_of_segments: List[Tuple[int, int] | None], start: Tuple[int, int],
                       end: Tuple[int, int]) -> List[int]:
    """Returns the positions of the tokens that start between the two places of a block's pieces, lost passages aside"""
    return [position for position, place in enumerate(places_of_segments) if place is not None and start <= place < end]


def _position_of_the_token_after(places_of_segments: List[Tuple[int, int] | None], place: Tuple[int, int]) -> int:
    """Returns the position of the first token at the place of a block's pieces or after it, or of the block's last
    token where none is after it, lost passages aside"""
    tokens = [(position, each) for position, each in enumerate(places_of_segments) if each is not None]
    return next((position for position, each in tokens if each >= place), tokens[-1][0])


def _with_a_straight_apostrophe_in_each_abbreviation(name: str) -> str:
    in_abbreviations = {place for segment in _segments_of(name) if len(segment.text) > 1
                        for place in range(segment.start, segment.end)}
    return "".join("'" if character == "’" and place in in_abbreviations else character
                   for place, character in enumerate(name))


def _positions_of_the_known_abbreviations_spellings_before_a_period(
        segments: List[str | None], masks_of_the_tokens: List[_CharacterMasks],
        positions_of_the_tagged_numerals: Collection[int], positions_in_another_language: Set[int]) -> Set[int]:
    """Returns the positions of the known abbreviations' spellings before a period, where no <num>, overline or box
    marks a numeral"""
    return {position for position, (segment, segment_after, masks)
            in enumerate(zip(segments, segments[1:], masks_of_the_tokens))
            if segment in KNOWN_ABBREVIATIONS and segment_after == "."
            and position not in positions_of_the_tagged_numerals and not masks.overline and not masks.box
            and positions_in_another_language.isdisjoint((position, position + 1))}


def _positions_of_segments_overlapping(segments: List[_Segment], start: int, end: int,
                                       first_position: int) -> List[int]:
    return [first_position + position for position, segment in enumerate(segments)
            if segment.start < end and start < segment.end]


def _cuts_a_token(segments: List[_Segment], start: int, end: int) -> bool:
    return any(segment.start < place < segment.end for segment in segments for place in (start, end))


_CONTRACTION_APOSTROPHES = ("'", "’")


def _positions_of_contractions(segments: List[_Segment], first_position: int) -> List[int]:
    """A contraction is a word, an apostrophe and an s with nothing between them: locutu's"""
    return [first_position + position
            for position, (word, apostrophe, s) in enumerate(zip(segments, segments[1:], segments[2:]))
            if word.text.isalpha() and apostrophe.text in _CONTRACTION_APOSTROPHES and s.text == 's'
            and word.end == apostrophe.start and apostrophe.end == s.start
            and not any(segment.is_in_another_language for segment in (word, apostrophe, s))]


def _ends_inside_a_word(block: TextBlock) -> bool:
    last_piece = block.pieces[-1]
    return isinstance(last_piece, str) \
        and _START_OF_A_DIVIDED_WORD_AND_ITS_HYPHEN_AT_THE_END.search(last_piece) is not None


def _words_around(text: str, start: int, end: int) -> str:
    """Returns text[start:end] with the rest of the word that holds it, and the word before and the word after"""
    before = cast(re.Match[str], re.search(r'(\S+\s+)?\S*$', text[:start])).group()
    after = cast(re.Match[str], re.match(r'\S*(\s+\S+)?', text[end:])).group()
    return ' '.join((before + text[start:end] + after).split())


class _TokenRange(NamedTuple):
    first: int
    last: int


class _DateOverTokens(NamedTuple):
    """The tokens that a <date> covers, and whether it starts or ends inside one of them"""
    tokens: Span
    cuts_a_token: bool
    citation: str


class _DayWithEligibleCalendars(NamedTuple):
    """A day and the calendars consistent with the chosen result, or all five without a choice"""
    day: Day
    calendars: Tuple[int, ...]


# Cicero's <date>iiiii Non. vesperi</date>
_TIMES_OF_DAY_THAT_A_DATE_CAN_HOLD = (folded('vesperi'),)


def _overlap(span: Span, other: Span) -> bool:
    return span.first_idx <= other.last_idx and other.first_idx <= span.last_idx


@dataclass
class _Numbering:
    """The rows of a work's tokens, subdivisions and supplementary entries, numbered in reading order"""
    work_id: str
    work: WorkConfiguration
    contents: List[list] = field(default_factory=list)
    subdivisions: List[list] = field(default_factory=list)
    supplementary: List[list] = field(default_factory=list)
    token_ranges_of_blocks: List[_TokenRange] = field(default_factory=list)
    marks: List[Mark] = field(default_factory=list)
    places_in_names_by_mark: Dict[int, List[Tuple[list, int]]] = field(default_factory=dict)
    rows_named_by_title: Dict[int, list] = field(default_factory=dict)
    lengths_of_numerals_by_idx_of_the_word_that_each_starts: Dict[int, int] = field(default_factory=dict)
    enclosing_textpart_ids: List[str] = field(default_factory=list)
    words_in_context: List[_WordInContext] = field(default_factory=list)
    inherent_states: Dict[str, ProperNounState | None] = field(default_factory=dict)
    next_index: int = 0
    sentence_idx: int = _SENTENCE_IDX_BEFORE_THE_FIRST_SENTENCE
    word_idx: int = 0
    starts_new_sentence: bool = True
    next_block_starts_sentence: bool = False
    configuration_problems: List[str] = field(default_factory=list)
    supplementary_counts: Dict[str, int] = field(
        default_factory=lambda: {"NOTE": 0, "GAP": 0, "ABBR": 0, "LANG": 0, "WORK": 0, "DATE": 0, "BIBL": 0,
                                 "REND": 0, "EDIT": 0, "MLST": 0})
    idxs_in_another_language: Set[int] = field(default_factory=set)
    idxs_of_the_rests_of_divided_words: Set[int] = field(default_factory=set)
    idxs_of_the_tokens_that_could_be_numerals_or_words: Set[int] = field(default_factory=set)
    idxs_of_the_tokens_that_could_be_abbreviations_or_words: Set[int] = field(default_factory=set)
    idxs_of_the_numerals_before_a_period: Set[int] = field(default_factory=set)
    vals_of_the_milestones_waiting_for_a_token: List[str] = field(default_factory=list)
    values_of_the_numerals_by_idx: Dict[int, int] = field(default_factory=dict)
    dates_over_tokens: List[_DateOverTokens] = field(default_factory=list)
    roman_days: List[list] = field(default_factory=list)
    idxs_of_the_tokens_that_could_be_the_nones_or_the_ordinal: Set[int] = field(default_factory=set)
    idxs_of_the_first_tokens_of_days_with_several_results: Set[int] = field(default_factory=set)
    idxs_of_the_counts_without_a_reference_day: Set[int] = field(default_factory=set)
    first_idxs_of_days_awaiting_an_answer: Set[int] = field(default_factory=set)

    def __post_init__(self):
        self.enclosing_textpart_ids.append(self.work_id)  # the edition, which holds the text that no division does

    def node_of(self, path: str | None) -> str | None:
        """Returns the id of the subdivision at the path, the type and count of each subdivision down to it, such as
        BOOK 0/POEM 3/VERS 12: the same on every run, and in no other work"""
        return None if path is None else str(uuid.uuid5(uuid.UUID(self.work_id), path))

    def add_parts(self, parts: Sequence[Division | TextBlock], parent: Division | None, parent_path: str | None,
                  in_a_code_switch: bool) -> List[_TokenRange]:
        """Adds the rows of the parts of a division, or of the edition, each counted among its siblings of the same
        type, and returns the tokens of each part"""
        counts: Dict[str, int] = defaultdict(int)
        parts_in_a_code_switch = {position for quoted in (parent.quoted_parts if parent is not None else ())
                                  if quoted.language is not None
                                  for position in range(quoted.first_part, quoted.last_part + 1)}
        token_ranges: List[_TokenRange] = []
        for position, part in enumerate(parts):
            cnt = counts[part.typ]
            counts[part.typ] += 1
            path = f'{parent_path}/{part.typ} {cnt}' if parent_path else f'{part.typ} {cnt}'
            first = self.next_index
            if isinstance(part, Division):
                self.add_division(part, cnt, path, parent_path, in_a_code_switch or position in parts_in_a_code_switch)
            else:
                self.add_block(part, cnt, path, parent_path, in_a_code_switch or position in parts_in_a_code_switch,
                               is_a_heading=_is_a_heading(part, parent))
            token_ranges.append(_TokenRange(first, self.next_index - 1))
            if part.typ == 'TITL':
                self.next_block_starts_sentence = True  # no sentence runs on from a title, with a period or without
        return token_ranges

    def add_division(self, division: Division, cnt: int, path: str, parent_path: str | None, in_a_code_switch: bool):
        title = division.title
        code_switch_language = division.code_switch_language
        from_index = self.next_index
        row = [self.work_id, self.node_of(path), division.typ, cnt, title.name if title else None,
               self.node_of(parent_path), from_index, None, division.edition_label]
        self.subdivisions.append(row)
        if title is not None:
            self.rows_named_by_title[id(title)] = row
        if division.typ in ('POEM', 'PROL', 'EPIL', 'LETT', 'ORAT'):
            self.next_block_starts_sentence = True
        is_textpart = division.typ not in ('LGRP', 'SPCH')
        if is_textpart:
            self.enclosing_textpart_ids.append(cast(str, self.node_of(path)))
        token_ranges = self.add_parts(division.parts, division, path,
                                      in_a_code_switch or code_switch_language is not None)
        if is_textpart:
            self.enclosing_textpart_ids.pop()
        to_index = self.next_index - 1  # its last token
        row[7] = to_index
        if code_switch_language is not None:
            self.add_supplementary("LANG", from_index, to_index, code_switch_language)
        for note in division.notes:
            self.add_supplementary("NOTE", from_index, to_index, note)
        for when in division.whens_of_the_letter_s_dateline:
            self.add_supplementary("DATE", from_index, to_index, when)
        for quoted in division.quoted_parts:
            self.add_rows_of_quoted_parts(quoted, token_ranges[quoted.first_part].first,
                                          token_ranges[quoted.last_part].last)
        print(f'Subdivision: {row}')

    def add_rows_of_quoted_parts(self, quoted: QuotedParts, first: int, last: int):
        """Adds the indent, the language and the source of a quotation that its division reads through, over its tokens,
        and the source over its words alone, like a citation's inside a paragraph"""
        language = quoted.language
        source = quoted.source
        if quoted.is_indented:
            self.add_supplementary("REND", first, last, 'blockquote')
        if language is not None:
            self.add_supplementary("LANG", first, last, language)
        if source is not None:
            words = [idx for idx in range(first, last + 1) if self.contents[idx][2] is not None]
            self.add_supplementary("BIBL", words[0], words[-1], source)

    def add_block(self, block: TextBlock, cnt: int, path: str, parent_path: str | None, in_a_code_switch: bool,
                  is_a_heading: bool):
        segments: list = []
        places_of_tokens: List[Tuple[int, int]] = []
        positions_in_another_language: Set[int] = set()
        masks_of_the_tokens: List[_CharacterMasks] = []
        edits_with_their_first_and_last_segments: List[Tuple[str, int, int]] = []
        values_stated_by_position_of_the_tagged_numeral: Dict[int, Tuple[str, ...]] = {}
        lengths_of_numerals_by_position_of_the_word_that_each_starts: Dict[int, int] = {}
        covered_by_note_index: Dict[int, List[int]] = {}
        work_titles: List[Tuple[str, List[int]]] = []
        dates_with_their_positions: List[Tuple[Date, List[int], bool]] = []
        edition_expansions_and_positions: List[Tuple[str, List[int]]] = []
        speakers_names_and_positions: List[Tuple[str, List[int]]] = []
        contraction_positions: List[int] = []
        places_in_the_pieces_by_mark: Dict[int, Tuple[int, int]] = {}
        for index, piece in enumerate(block.pieces):
            if isinstance(piece, LostPassage):
                segments.append(None)
                places_of_tokens.append((index, 0))
                masks_of_the_tokens.append(_CharacterMasks(0, 0, 0, 0, 0))
                continue
            segments_as_split = _segments_of_a_piece(piece, [(0, len(piece))] if in_a_code_switch else
                                                     _code_switch_ranges_in_a_piece(index, piece, block.code_switches))
            numerals_of_the_piece = [numeral for numeral in block.numerals if numeral.piece == index]
            numerals_that_start_a_word = [numeral for numeral in numerals_of_the_piece
                                          if _starts_a_word(numeral, segments_as_split, piece)]
            numerals_of_whole_tokens = [numeral for numeral in numerals_of_the_piece
                                        if numeral not in numerals_that_start_a_word]
            for numeral in numerals_of_whole_tokens:
                cut = next((segment.text for segment in segments_as_split
                            if segment.start < numeral.start < segment.end
                            or segment.start < numeral.end < segment.end), None)
                if cut is not None:
                    raise ValueError(f"{self.work.edition_urn}: a <num> at {block.reference} holds only part of "
                                     f"'{cut}', which isn't read yet.")
            piece_segments = _with_each_tagged_numeral_as_one_segment(segments_as_split, numerals_of_whole_tokens,
                                                                      piece)
            for numeral in numerals_that_start_a_word:
                position_of_the_word = next(position for position, segment in enumerate(piece_segments)
                                            if segment.start == numeral.start)
                tagged_start, word = piece[numeral.start:numeral.end], piece_segments[position_of_the_word].text
                self.raise_for_a_tagged_start_of_a_word_that_spells_no_numeral(tagged_start, word, block.reference)
                self.raise_for_a_tagged_numeral_whose_edition_states_another_value(
                    Token(tagged_start, is_tagged_as_a_numeral=True), numeral.values_stated_by_the_edition,
                    f"{tagged_start!r}, the start of '{word}' at {block.reference}")
                lengths_of_numerals_by_position_of_the_word_that_each_starts[
                    len(segments) + position_of_the_word] = numeral.end - numeral.start
            values_stated_by_position_of_the_tagged_numeral.update(
                (len(segments) + position, segment.values_stated_by_the_edition_for_a_tagged_numeral)
                for position, segment in enumerate(piece_segments) if segment.is_tagged_as_a_numeral)
            places_of_tokens.extend((index, segment.start) for segment in piece_segments)
            renditions_of_the_piece = [rendition for rendition in block.renditions if rendition.piece == index]
            positions_in_another_language.update(len(segments) + position for position, segment
                                                 in enumerate(piece_segments) if segment.is_in_another_language)
            edits_over_characters_of_the_piece = [
                *((mark.kind, mark.start, mark.end) for mark in block.marks if mark.piece == index),
                *((f"regularization {spelling.text}", spelling.start, spelling.end)
                  for spelling in block.regularized_spellings if spelling.piece == index),
                *((f"misprint {misprint.text}", misprint.start, misprint.end)
                  for misprint in block.misprints if misprint.piece == index)]
            for edit, start, end in edits_over_characters_of_the_piece:
                covered = _positions_of_segments_overlapping(piece_segments, start, end, first_position=len(segments))
                if covered:
                    edits_with_their_first_and_last_segments.append((edit, covered[0], covered[-1]))
            for note_index, match in enumerate(note.lemma_match for note in block.notes):
                if match is not None and match.piece == index:
                    covered_by_note_index[note_index] = _positions_of_segments_overlapping(
                        piece_segments, match.start, match.end, first_position=len(segments))
            for title in (title for title in block.work_titles if title.piece == index):
                work_titles.append((' '.join(piece[title.start:title.end].split()), _positions_of_segments_overlapping(
                    piece_segments, title.start, title.end, first_position=len(segments))))
            for date in (date for date in block.dates if date.piece == index):
                dates_with_their_positions.append((date, _positions_of_segments_overlapping(
                    piece_segments, date.start, date.end, first_position=len(segments)),
                                                   _cuts_a_token(piece_segments, date.start, date.end)))
            for expansion in (expansion for expansion in block.expansions if expansion.piece == index):
                edition_expansions_and_positions.append((expansion.text, _positions_of_segments_overlapping(
                    piece_segments, expansion.start, expansion.end, first_position=len(segments))))
            for name in (name for name in block.speakers_names if name.piece == index):
                speakers_names_and_positions.append((name.text, _positions_of_segments_overlapping(
                    piece_segments, name.start, name.end, first_position=len(segments))))
            contraction_positions.extend(_positions_of_contractions(piece_segments, first_position=len(segments)))
            added_by_position = {_positions_of_segments_overlapping(piece_segments, mark.start, mark.end,
                                                                    first_position=0)[0]: mark
                                 for mark in block.added_quotation_marks if mark.piece == index}
            for position, segment in enumerate(piece_segments):
                added = added_by_position.get(position)
                if added is not None or segment.text in MARK_CHARACTERS:
                    idx = self.next_index + len(segments) + position
                    textpart_id, reference = self.enclosing_textpart_ids[-1], block.reference
                    words_around = _words_around(piece, segment.start, segment.end)
                    self.marks.append(
                        AddedMark(
                            idx=idx, opens=added.opens, pair_by_rend=added.pair_by_rend, textpart_id=textpart_id,
                            reference=reference, words_around=words_around) if added is not None
                        else PrintedMark(
                            idx=idx, character=segment.text,
                            character_before=piece[segment.start - 1:segment.start],
                            character_after=piece[segment.end:segment.end + 1],
                            is_contraction_apostrophe=len(segments) + position - 1 in contraction_positions,
                            is_in_another_language=segment.is_in_another_language,
                            textpart_id=textpart_id, reference=reference, words_around=words_around))
                    places_in_the_pieces_by_mark[idx] = (index, segment.start)
            texts_and_masks = [_text_and_masks(segment, piece, renditions_of_the_piece,
                                               self.work.spellings_beyond_the_letter_convention_by_printed_word)
                               for segment in piece_segments]
            segments.extend(text for text, _ in texts_and_masks)
            masks_of_the_tokens.extend(masks for _, masks in texts_and_masks)
        first, last = self.next_index, self.next_index + len(segments) - 1
        places_of_segments = [None if segment is None else place for segment, place in zip(segments, places_of_tokens)]
        if block.marked_for_deletion:
            self.add_supplementary("EDIT", first, last, 'deletion')
        lost_passages = iter(piece for piece in block.pieces if isinstance(piece, LostPassage))
        for position, segment in enumerate(segments):
            if segment is None:
                self.add_supplementary("GAP", first + position, first + position, next(lost_passages).reason)
        for edit, from_position, to_position in edits_with_their_first_and_last_segments:
            self.add_supplementary("EDIT", first + from_position, first + to_position, edit)
        for code_switch in block.code_switches:
            covered = _positions_from_to(places_of_segments, (code_switch.first_piece, code_switch.start),
                                         (code_switch.last_piece, code_switch.end))
            if covered:
                self.add_supplementary("LANG", first + covered[0], first + covered[-1], code_switch.language)
        for words, covered in work_titles:
            idx = first + covered[0]
            cited_edition_urns = self.work.cited_edition_urns_by_idx_of_the_title_s_first_token
            if idx in cited_edition_urns:
                self.add_supplementary("WORK", idx, first + covered[-1], cited_edition_urns[idx] or words)
            else:
                self.configuration_problems.append(
                    f"{self.work.edition_urn} {block.reference}: '{words}' (idx {idx}) names a work, so "
                    f"cited_edition_urns_by_idx_of_the_title_s_first_token needs the URN of its edition, or None "
                    f"where the corpus lacks the work")
        for date, covered, cuts_a_token in dates_with_their_positions:
            when = date.when
            if when is not None:
                self.add_supplementary("DATE", first + covered[0], first + covered[-1], when)
            self.dates_over_tokens.append(
                _DateOverTokens(Span(first + covered[0], first + covered[-1]), cuts_a_token, block.reference))
        for citation in block.citations:
            covered = _positions_from_to(places_of_segments, (citation.first_piece, citation.start),
                                         (citation.last_piece, citation.end))
            self.add_supplementary("BIBL", first + covered[0], first + covered[-1], citation.source)
        for source in block.sources_of_the_words_after:
            position = _position_of_the_token_after(places_of_segments, (source.piece, source.place))
            self.add_supplementary("BIBL", first + position, first + position, source.source)
        self.add_a_row_over_the_first_token_after_each_milestone(block, places_of_tokens, first)
        for indent in block.indents:
            held = [position for position, place in enumerate(places_of_tokens) if indent.holds(*place)]
            self.add_supplementary("REND", first + held[0], first + held[-1], 'blockquote')
        self.idxs_in_another_language.update(first + position for position in positions_in_another_language)
        positions_of_the_starts_of_divided_words = [len(segments) - 2] if _ends_inside_a_word(block) else []
        self.idxs_of_the_rests_of_divided_words.update(
            first + position + 2 for position in positions_of_the_starts_of_divided_words)
        row = [self.work_id, self.node_of(path), block.typ, cnt,
               _with_a_straight_apostrophe_in_each_abbreviation(block.name), self.node_of(parent_path),
               first, last, block.edition_label]
        self.subdivisions.append(row)
        nested_rows = self.add_nested_blocks(block, block.nested_blocks, path, places_of_tokens, first)
        nested_rows_with_a_name = [(nested, nested_row) for nested, nested_row in nested_rows
                                   if nested_row[4] is not None]
        self.token_ranges_of_blocks.append(_TokenRange(first, last))
        for idx, (piece, place_in_piece) in places_in_the_pieces_by_mark.items():
            place = block.place_in_name_of_the_mark_at(piece, place_in_piece)
            self.places_in_names_by_mark[idx] = [(row, place)] + [
                (nested_row, nested.place_in_name_of_the_mark_at(block.pieces, piece, place_in_piece))
                for nested, nested_row in nested_rows_with_a_name if nested.holds(piece, place_in_piece)] + (
                [(self.rows_named_by_title[id(block)], place)] if id(block) in self.rows_named_by_title else [])
        positions_of_the_known_spellings = _positions_of_the_known_abbreviations_spellings_before_a_period(
            segments, masks_of_the_tokens, values_stated_by_position_of_the_tagged_numeral.keys(),
            positions_in_another_language)
        positions_of_the_known_spellings_that_are_no_words = positions_of_the_known_spellings - \
            self.positions_of_the_words_by_the_configuration(block.reference, first, segments,
                                                             positions_of_the_known_spellings)
        positions_of_the_numerals_by_their_expansion = {
            position for position in positions_of_the_known_spellings_that_are_no_words
            if self.is_a_numeral_by_its_expansion(cast(str, segments[position]), first + position, block.reference)}
        positions_of_the_abbreviations = \
            positions_of_the_known_spellings_that_are_no_words - positions_of_the_numerals_by_their_expansion
        spellings_with_none_for_a_lost_passage_another_language_or_a_known_abbreviation_s_spelling = [
            segment if segment is not None and position not in positions_in_another_language
            and position not in positions_of_the_known_spellings_that_are_no_words else ''
            for position, segment in enumerate(segments)]
        lost_passages_and_tokens_with_a_letter_or_a_digit = [
            segment for segment in segments if segment is None or any(map(str.isalnum, segment))]
        is_alone_in_a_heading = is_a_heading and len(lost_passages_and_tokens_with_a_letter_or_a_digit) == 1
        tokens_with_the_edition_s_marks_of_a_numeral = [
            Token(spelling, overline_bit_mask=masks.overline, box_bit_mask=masks.box,
                  is_tagged_as_a_numeral=position in values_stated_by_position_of_the_tagged_numeral,
                  is_alone_in_a_heading=is_alone_in_a_heading)
            for position, (spelling, masks) in enumerate(zip(
                spellings_with_none_for_a_lost_passage_another_language_or_a_known_abbreviation_s_spelling,
                masks_of_the_tokens))]
        positions_of_the_numerals_by_latin_numerals = self.positions_of_the_numerals_by_latin_numerals(
            block.reference, first, tokens_with_the_edition_s_marks_of_a_numeral)
        positions_of_the_numerals = \
            positions_of_the_numerals_by_latin_numerals | positions_of_the_numerals_by_their_expansion
        positions_of_the_numerals_whose_period_ends_no_sentence = \
            self.positions_of_the_numerals_whose_period_ends_no_sentence(block.reference, first, segments,
                                                                         positions_of_the_numerals)
        for position, values_stated in values_stated_by_position_of_the_tagged_numeral.items():
            numeral = tokens_with_the_edition_s_marks_of_a_numeral[position]
            self.raise_for_a_tagged_numeral_whose_edition_states_another_value(
                numeral, values_stated, f"'{numeral.spelling}' (idx {first + position}) at {block.reference}")
        starts_new_sentence = self.starts_new_sentence or self.next_block_starts_sentence or block.typ == 'TITL'
        self.next_block_starts_sentence = False
        self.next_index, self.sentence_idx, self.word_idx, _, self.starts_new_sentence = _process_text_segments(
            segments,
            masks_of_the_tokens,
            self.work_id,
            first,
            self.sentence_idx,
            self.word_idx,
            block.reference,
            True,  # capitalization is forgivable at the start of a block
            starts_new_sentence,
            self.contents,
            self.words_in_context,
            self.work,
            {first + position for position in positions_of_the_numerals},
            {first + position for position in positions_of_the_abbreviations},
            {first + position for position in positions_of_the_numerals_whose_period_ends_no_sentence},
            self.idxs_in_another_language,
            self.idxs_of_the_rests_of_divided_words,
            {nested_row[6] for _, nested_row in nested_rows},
            {first + _position_of_the_token_after(places_of_segments, (end.piece, end.place))
             for end in block.ends_of_openers},
        )
        self.lengths_of_numerals_by_idx_of_the_word_that_each_starts.update(
            (first + position, length)
            for position, length in lengths_of_numerals_by_position_of_the_word_that_each_starts.items())
        self.check_expansions(first, edition_expansions_and_positions, contraction_positions,
                              lengths_of_numerals_by_position_of_the_word_that_each_starts,
                              positions_of_the_starts_of_divided_words)
        if first in self.idxs_of_the_rests_of_divided_words:
            self.check_letters_of_a_divided_word(start=self.contents[first - 2], rest=self.contents[first])
        self.check_expansions_of_numerals(first, {position: tokens_with_the_edition_s_marks_of_a_numeral[position]
                                                  for position in sorted(positions_of_the_numerals_by_latin_numerals)})
        self.check_expansions_of_abbreviations(first)
        self.values_of_the_numerals_by_idx.update(
            (first + position, value_of(tokens_with_the_edition_s_marks_of_a_numeral[position]
                                        if position in positions_of_the_numerals_by_latin_numerals
                                        else Token(segments[position])))
            for position in positions_of_the_numerals)
        self.check_speakers_names(first, speakers_names_and_positions)
        # The rows come parent first, so a note's innermost block is the last one to hold it
        tokens_of_the_innermost_block_by_note = {note_index: (nested_row[6], nested_row[7])
                                                 for nested, nested_row in nested_rows
                                                 for note_index in nested.indexes_of_the_notes_inside}
        for note_index, note in enumerate(block.notes):
            if note.lemma is not None and note.lemma_match is None:
                logging.warning("%s %s: the note's lemma %r matches no words before it, so the note covers its block",
                                self.work.edition_urn, block.reference, note.lemma)
            covered = covered_by_note_index.get(note_index)
            from_index, to_index = (first + covered[0], first + covered[-1]) if covered \
                else tokens_of_the_innermost_block_by_note.get(note_index) or (first, last)
            self.add_supplementary("NOTE", from_index, to_index, note.text)

    def add_a_row_over_the_first_token_after_each_milestone(self, block: TextBlock,
                                                            places_of_tokens: List[Tuple[int, int]], first: int):
        """Adds the rows of the block's milestones and of those that wait from a block before it, with a lost passage
        for a token"""
        waiting = self.vals_of_the_milestones_waiting_for_a_token
        self.vals_of_the_milestones_waiting_for_a_token = []
        for val in waiting:
            self.add_supplementary("MLST", first, first, val)
        for milestone in block.milestones:
            val = f"{milestone.unit} {milestone.n}"
            position = next((position for position, place in enumerate(places_of_tokens)
                             if place >= (milestone.piece, milestone.place)), None)
            if position is None:
                self.vals_of_the_milestones_waiting_for_a_token.append(val)
            else:
                self.add_supplementary("MLST", first + position, first + position, val)

    def add_nested_blocks(self, block: TextBlock, nested_blocks: Tuple[NestedBlock, ...], parent_path: str,
                          places_of_tokens: List[Tuple[int, int]], first: int) -> List[Tuple[NestedBlock, list]]:
        """Adds the rows of the blocks inside a paragraph, or inside one of them, each counted among its siblings of the
        same type, and returns each block with its row"""
        counts: Dict[str, int] = defaultdict(int)
        rows: List[Tuple[NestedBlock, list]] = []
        for nested in nested_blocks:
            cnt = counts[nested.typ]
            counts[nested.typ] += 1
            path = f'{parent_path}/{nested.typ} {cnt}'
            held = [position for position, place in enumerate(places_of_tokens) if nested.holds(*place)]
            name = _with_a_straight_apostrophe_in_each_abbreviation(nested.name_in(block.pieces)) \
                if nested.typ != 'LGRP' else None
            row = [self.work_id, self.node_of(path), nested.typ, cnt, name, self.node_of(parent_path), first + held[0],
                   first + held[-1], None]
            self.subdivisions.append(row)
            rows.append((nested, row))
            rows.extend(self.add_nested_blocks(block, nested.nested_blocks, path, places_of_tokens, first))
        return rows

    def positions_of_the_numerals_by_latin_numerals(self, reference: str, first: int, tokens: List[Token]) -> Set[int]:
        """Returns the positions of a block's numerals by latin-numerals: those by their spelling and the edition's
        marks, and those by the configuration among the tokens that could be words. Raises on an unrecognized numeral"""
        by_hand = self.work.is_a_numeral_by_idx_of_the_token_that_could_be_a_word
        positions: Set[int] = set()
        for position, (token, recognition) in enumerate(zip(tokens, recognize(tokens))):
            idx = first + position
            if recognition is Recognition.UNRECOGNIZED_NUMERAL:
                raise _unrecognized_numeral(token, idx, reference, self.work.edition_urn)
            if recognition is Recognition.NUMERAL_OR_WORD:
                self.idxs_of_the_tokens_that_could_be_numerals_or_words.add(idx)
                # A dict's annotation checks no value at run time, and a None or a 0 would pass for a word
                if not isinstance(by_hand.get(idx), bool):
                    self.configuration_problems.append(
                        f"{self.work.edition_urn} {reference}: '{token.spelling}' (idx {idx}) could be a numeral or a "
                        f"word, so is_a_numeral_by_idx_of_the_token_that_could_be_a_word needs True for a numeral or "
                        f"False for a word" + (f", not {by_hand[idx]!r}" if idx in by_hand else ""))
            if recognition is Recognition.NUMERAL or (
                    recognition is Recognition.NUMERAL_OR_WORD and by_hand.get(idx) is True):
                positions.add(position)
        return positions

    def positions_of_the_words_by_the_configuration(self, reference: str, first: int, segments: List[str | None],
                                                    positions_of_the_known_spellings: Set[int]) -> Set[int]:
        """Returns the positions of the known abbreviations' spellings that the configuration makes words, among those
        that could be words too"""
        by_hand = self.work.is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word
        positions: Set[int] = set()
        for position in sorted(positions_of_the_known_spellings):
            spelling = segments[position]
            if spelling in KNOWN_ABBREVIATIONS_THAT_SPELL_A_WORD:
                idx = first + position
                self.idxs_of_the_tokens_that_could_be_abbreviations_or_words.add(idx)
                # A dict's annotation checks no value at run time, and a None or a 0 would pass for a word
                if not isinstance(by_hand.get(idx), bool):
                    self.configuration_problems.append(
                        f"{self.work.edition_urn} {reference}: '{spelling}' (idx {idx}) could be an abbreviation or "
                        f"a word, so is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word needs True for an "
                        f"abbreviation or False for a word" + (f", not {by_hand[idx]!r}" if idx in by_hand else ""))
                if not by_hand.get(idx):
                    positions.add(position)
        return positions

    def positions_of_the_numerals_whose_period_ends_no_sentence(self, reference: str, first: int,
                                                               segments: List[str | None],
                                                               positions_of_the_numerals: Set[int]) -> Set[int]:
        """Returns the positions of the numerals before a period that the configuration keeps inside their sentence"""
        by_hand = self.work.period_ends_the_sentence_by_idx_of_the_numeral_before_it
        positions: Set[int] = set()
        for position in sorted(positions_of_the_numerals):
            if segments[position + 1:position + 2] == ["."]:
                idx = first + position
                self.idxs_of_the_numerals_before_a_period.add(idx)
                # A dict's annotation checks no value at run time, and any value but False would pass for True
                if not isinstance(by_hand.get(idx), bool):
                    self.configuration_problems.append(
                        f"{self.work.edition_urn} {reference}: '{segments[position]}' (idx {idx}) is a numeral before "
                        f"a period, so period_ends_the_sentence_by_idx_of_the_numeral_before_it needs True for a "
                        f"period at the sentence's end or False for one inside the sentence"
                        + (f", not {by_hand[idx]!r}" if idx in by_hand else ""))
                if by_hand.get(idx) is False:
                    positions.add(position)
        return positions

    def raise_for_a_tagged_start_of_a_word_that_spells_no_numeral(self, tagged_start: str, word: str, reference: str):
        if recognize([Token(tagged_start, is_tagged_as_a_numeral=True)]) != [Recognition.NUMERAL]:
            raise ValueError(f"{self.work.edition_urn}: a <num> at {reference} holds {tagged_start!r}, the start of "
                             f"'{word}', which spells no numeral by the conventions of latin-numerals.")

    def raise_for_a_tagged_numeral_whose_edition_states_another_value(self, numeral: Token,
                                                                      values_stated: Tuple[str, ...],
                                                                      numeral_and_place: str):
        value = value_of(numeral)
        stated_otherwise = next((stated for stated in values_stated if not _states(stated, value)), None)
        if stated_otherwise is not None:
            raise ValueError(f"{self.work.edition_urn}: the edition states the value {stated_otherwise!r} for the "
                             f"<num> {numeral_and_place}, whose letters are worth {value:,} by the conventions of "
                             f"latin-numerals.")

    def check_expansions(self, first: int, edition_expansions_and_positions: List[Tuple[str, List[int]]],
                         contraction_positions: List[int],
                         lengths_of_numerals_by_position_of_the_word_that_each_starts: Dict[int, int],
                         positions_of_the_starts_of_divided_words: List[int]):
        """Adds a configuration problem for each word printed short whose expansion is missing or has other letters than
        its whole word, and for each other word with an expansion"""
        convention = self.work.letter_convention
        tokens = self.contents[first:]
        edition_expansion_at = {position: text for text, covered in edition_expansions_and_positions
                                for position in covered}
        unexpanded: Set[int] = set()
        for position in contraction_positions:
            word, apostrophe, s = tokens[position:position + 3]
            word_expansion, s_expansion = word[9], s[9]
            edition_expansion = edition_expansion_at.get(position)
            place = f"{self.work.edition_urn} {word[3]}: {word[2]}{apostrophe[2]}{s[2]} (idx {word[1]})"
            if word_expansion is None or s_expansion is None:
                unexpanded.add(position)
                expanded_as = (f", which the edition expands as {edition_expansion!r}" if edition_expansion is not None
                               else "")
                self.configuration_problems.append(
                    f"{place} is two words run together{expanded_as}, so each needs its whole word in the "
                    f"configuration's expansions: locūtus and es for locutu's")
            elif edition_expansion is None and not (
                    has_the_letters_of(word[2], word_expansion[:len(word[2])], convention)
                    and strip_macrons(s_expansion).lower() == 'es'):
                self.configuration_problems.append(
                    f"{place} has the expansions {word_expansion!r} and {s_expansion!r}, but the first must start with "
                    f"the letters of {word[2]!r}, and the second must be es")
        for edition_expansion, covered in edition_expansions_and_positions:
            words = [tokens[position] for position in covered if tokens[position][5] <= int(TokenType.NUMERAL)]
            printed = ' '.join(word[2] for word in words)
            configured = _with_the_configuration_s_expansions(words)
            if words and unexpanded.isdisjoint(covered) and not has_the_letters_of(
                    edition_expansion, configured, convention):
                self.configuration_problems.append(
                    f"{self.work.edition_urn} {words[0][3]}: the edition expands {printed!r} (idx {words[0][1]}) as "
                    f"{edition_expansion!r}, but its words with the configuration's expansions are {configured!r}, "
                    f"with other letters")
        for position, length_of_numeral in lengths_of_numerals_by_position_of_the_word_that_each_starts.items():
            word = tokens[position]
            letters_after_the_numeral, expansion = word[2][length_of_numeral:], word[9]
            place = f"{self.work.edition_urn} {word[3]}: {word[2]} (idx {word[1]})"
            if expansion is None:
                self.configuration_problems.append(
                    f"{place} starts with a numeral that the edition tags, so it needs its whole word in the "
                    f"configuration's expansions: centumvirālī for cvirali")
            elif not has_the_letters_of(
                    letters_after_the_numeral, expansion[len(expansion) - len(letters_after_the_numeral):], convention):
                self.configuration_problems.append(
                    f"{place} has the expansion {expansion!r}, but it must end with the letters after its numeral, "
                    f"{letters_after_the_numeral!r}")
            else:
                numeral = word[2][:length_of_numeral]
                value = value_of(Token(numeral, is_tagged_as_a_numeral=True))
                expanded_numeral = expansion[:len(expansion) - len(letters_after_the_numeral)]
                if expanded_numeral.lower() not in forms_of(value, Kind.CARDINAL):
                    self.configuration_problems.append(
                        f"{place} has the expansion {expansion!r}, but it must start with a cardinal of {value:,}, the "
                        f"value of its numeral {numeral!r}, and {expanded_numeral!r} is none by the rules of "
                        f"latin-numerals")
        for position in positions_of_the_starts_of_divided_words:
            start = tokens[position]
            if start[9] is None:
                self.configuration_problems.append(
                    f"{self.work.edition_urn} {start[3]}: {start[2]}- (idx {start[1]}) ends its verse, so it needs its "
                    f"whole word in the configuration's expansions, ultimōsque for ulti- and mosque, unless its hyphen "
                    f"stands for a dash, which can only be the edition's mistake")
        words_printed_short = {*contraction_positions, *(position + 2 for position in contraction_positions),
                               *lengths_of_numerals_by_position_of_the_word_that_each_starts,
                               *positions_of_the_starts_of_divided_words}
        for position, token in enumerate(tokens):
            if token[5] == TokenType.WORD and token[9] is not None and position not in words_printed_short:
                self.configuration_problems.append(
                    f"{self.work.edition_urn} {token[3]}: {token[2]} (idx {token[1]}) has the expansion {token[9]!r}, "
                    f"but only a word printed short takes one: the two words of a contraction (the locutu and the s of "
                    f"locutu's, locutus es), a word that starts with a tagged numeral (cvirali, centumvirali), and the "
                    f"start of a word divided between two verses (the ulti- of ultimosque)")

    def check_letters_of_a_divided_word(self, start: list, rest: list):
        """Adds a configuration problem where the expansion of a word divided between two verses has other letters than
        its two parts"""
        expansion = start[9]
        if expansion is not None and not has_the_letters_of(
                f"{start[2]}{rest[2]}", expansion, self.work.letter_convention):
            self.configuration_problems.append(
                f"{self.work.edition_urn} {start[3]}: {start[2]}- (idx {start[1]}) has the expansion {expansion!r}, "
                f"but it must have the letters of {start[2]!r} and of {rest[2]!r}, the start of the next verse")

    def check_expansions_of_numerals(self, first: int, numerals_by_position: Dict[int, Token]):
        """Adds a configuration problem for each numeral whose expansion is no form of the words of its value. Raises on
        a numeral without a value, and on one with an expansion and a value without words"""
        for position, numeral in numerals_by_position.items():
            row = self.contents[first + position]
            idx, reference, expansion = row[1], row[3], row[9]
            numeral_and_place = f"'{numeral.spelling}' (idx {idx}) at {reference}"
            value = self.value_of_a_numeral(numeral, numeral_and_place)
            if expansion is not None and not self.is_a_form_of_the_words_of(value, expansion, numeral_and_place):
                self.configuration_problems.append(
                    f"{self.work.edition_urn} {reference}: '{numeral.spelling}' (idx {idx}) has the expansion "
                    f"{expansion!r}, which is no form of the words of {value:,}, its value, by the rules of "
                    f"latin-numerals")

    def check_expansions_of_abbreviations(self, first: int):
        """Adds a configuration problem for each abbreviation whose expansion starts with no stem of its words"""
        abbreviations_with_an_expansion = [row for row in self.contents[first:]
                                           if row[5] == TokenType.ABBREVIATION and row[9] is not None]
        for row in abbreviations_with_an_expansion:
            abbreviation, expansion = row[2], row[9]
            if not starts_with_a_stem_of(abbreviation, expansion):
                self.configuration_problems.append(
                    f"{self.work.edition_urn} {row[3]}: {abbreviation!r} (idx {row[1]}) has the expansion "
                    f"{expansion!r}, which starts with none of the stems of its words: "
                    f"{', '.join(sorted(STEMS_BY_ABBREVIATION[abbreviation]))}")

    def is_a_numeral_by_its_expansion(self, spelling: str, idx: TokenIdx, reference: str) -> bool:
        """Returns whether a known abbreviation's spelling is a numeral there, by an expansion of its value's words"""
        return spelling in _KNOWN_ABBREVIATIONS_THAT_SPELL_A_NUMERAL and idx in self.work.expansions \
            and self.is_a_form_of_the_words_of(value_of(Token(spelling)), self.work.expansions[idx],
                                               f"'{spelling}' (idx {idx}) at {reference}")

    def value_of_a_numeral(self, numeral: Token, numeral_and_place: str) -> int:
        # Of the tokens that are numerals here, latin-numerals gives no value to those with a semis alone: S, and IIS
        try:
            return value_of(numeral)
        except ValueError as no_value:
            raise ValueError(
                f"{self.work.edition_urn}: {numeral_and_place} is a numeral with the S of a semis, a half, which "
                f"latin-numerals gives no value, and the producer has no check of a semis's expansion "
                f"yet.") from no_value

    def is_a_form_of_the_words_of(self, value: int, expansion: str, numeral_and_place: str) -> bool:
        try:
            return is_a_form_of(expansion.lower(), value)
        except ValueError as no_words:
            raise ValueError(
                f"{self.work.edition_urn}: {numeral_and_place} is {value:,}, a number without words in the rules of "
                f"latin-numerals, so nothing checks its expansion {expansion!r}.") from no_words

    def check_speakers_names(self, first: int, speakers_names_and_positions: List[Tuple[str, List[int]]]):
        """Adds a configuration problem for each speaker's label whose words with the configuration's expansions have
        other letters than the name in its n"""
        tokens = self.contents[first:]
        for name, covered in speakers_names_and_positions:
            words = [tokens[position] for position in covered if tokens[position][5] <= int(TokenType.NUMERAL)]
            printed = ' '.join(word[2] for word in words)
            configured = _with_the_configuration_s_expansions(words)
            if words and not has_the_letters_of(name, configured, self.work.letter_convention):
                self.configuration_problems.append(
                    f"{self.work.edition_urn} {words[0][3]}: the edition's label {printed!r} (idx {words[0][1]}) names "
                    f"{name!r}, but its words with the configuration's expansions are {configured!r}, with other "
                    f"letters")

    def give_marks_their_characters(self):
        """In their tokens and in the names that hold them, adding the configuration's problems with them"""
        found, problems = characters(self.marks, self.work.unsettled_printed_marks,
                                     self.work.quotations_inside_printed_marks_by_idx_of_the_opening_mark,
                                     self.work.edition_urn)
        self.configuration_problems.extend(problems)
        for idx, character in found.items():
            self.contents[idx][2] = character
            for row, position in self.places_in_names_by_mark[idx]:
                row[4] = row[4][:position] + character + row[4][position + 1:]

    def add_proper_noun_states_and_enclitics(self):
        """Adds each word's state and enclitic by Morpheus's answers, with the configuration's states on top"""
        convention = self.work.letter_convention
        _ask_morpheus_at_once_for_the_readings_of(self.contents[word.idx][2] for word in self.words_in_context)
        for idx, is_capitalization_forgivable, follows_a_capitalized_word in self.words_in_context:
            row = self.contents[idx]
            spelling, expansion = row[2], row[9]
            self.inherent_states[spelling.lower()], row[4] = determine_proper_noun_state(
                spelling, is_capitalization_forgivable, follows_a_capitalized_word, convention)
            # A word printed short has its whole word as its expansion, and so no enclitic of its own
            if expansion is None:
                row[8] = find_enclitic(spelling, convention)
        for idx, (_, state) in self.work.proper_noun_overrides.items():
            self.contents[idx][4] = state
        for row in self.contents:
            logging.info("Segment: %s, %s, ProperNounState: %s", row[1], row[2], row[4])

    def add_roman_days(self):
        """Adds the rows of the Roman days in the work's tokens, and the configuration's problems with them. Raises on a
        day's words that no rule reads, and on a <date> that contradicts its day"""
        tokens = [DayToken(row[1], row[2], row[5], row[9], self.values_of_the_numerals_by_idx.get(row[1]), row[6],
                           row[8]) for row in self.contents]
        read = read_days(tokens)
        self.raise_for_an_invalid_day_form_in_an_expansion(read)
        self.raise_for_words_left_out_of_a_day(read)
        self.raise_for_a_count_before_a_broken_reference(read)
        days = self.classify_lone_forms_of_the_nones(read.days)
        self.raise_for_a_date_tag_that_contradicts_a_day(days)
        self.configuration_problems.extend(self.problems_of_counts_checked_against_the_text(days))
        months = months_by_token_idx(tokens)
        commodus_s_months = commodus_s_months_by_token_idx(tokens)
        first_idxs_of_days_without_a_month = {
            day.span.first_idx for day in days
            if day.reference_month is None and not is_a_festival_without_a_fixed_day(day.reference)}
        self.configuration_problems.extend(
            f"{self.work.edition_urn}: the configuration's idx_of_the_month_by_idx_of_the_day_s_first_token has "
            f"idx {idx!r}, which isn't the first token of a day that needs a month by hand"
            for idx in self.work.idx_of_the_month_by_idx_of_the_day_s_first_token
            if type(idx) is not int
            or idx not in first_idxs_of_days_without_a_month | self.first_idxs_of_days_awaiting_an_answer)
        days_by_first_idx: Dict[int, _DayWithEligibleCalendars] = {}
        for reading in days:
            idx = reading.span.first_idx
            day = self.day_with_the_month_by_hand(reading, months, commodus_s_months) \
                if idx in first_idxs_of_days_without_a_month else reading
            if day is None:
                self.first_idxs_of_days_awaiting_an_answer.add(idx)
                continue
            results = self.results_of_a_day_or_none_without_a_fixed_day(day)
            calendars = EVERY_CALENDAR if results is None else self.calendars_of_the_chosen_days(day, results)
            days_by_first_idx[idx] = _DayWithEligibleCalendars(day, calendars)
            self.add_rows_of_a_day(day, None if results is None else self.chosen_results(day, results, calendars))
        self.add_counts_with_an_earlier_reference(read, days, days_by_first_idx)
        self.roman_days.sort(key=lambda row: (row[1], row[3]))

    def raise_for_an_invalid_day_form_in_an_expansion(self, read: ReadDays):
        token = next(iter(read.abbreviations_with_invalid_day_forms), None)
        if token is not None:
            raise ValueError(f"{self.work.edition_urn}: '{token.word}' (idx {token.idx}) at "
                             f"{self.contents[token.idx][3]} has the expansion {token.expansion!r}, a word of a day in "
                             f"none of the forms that a day's words take there, such as Kalendās or Aprīlēs.")

    def raise_for_words_left_out_of_a_day(self, read: ReadDays):
        left_out = next(iter(read.words_left_out_of_a_day), None)
        if left_out is not None:
            raise ValueError(
                f"{self.work.edition_urn}: {self.words_and_place_of(left_out.words)} stands right before the day "
                f"{self.words_of(left_out.day)!r}, whose words leave it out, and no rule reads them together.")

    def raise_for_a_count_before_a_broken_reference(self, read: ReadDays):
        span = next(iter(read.counts_before_a_broken_reference), None)
        if span is not None:
            raise ValueError(f"{self.work.edition_urn}: {self.words_and_place_of(span)} has a day's word after a "
                             f"count, and no rule reads them as a day.")

    def classify_lone_forms_of_the_nones(self, readings: Sequence[Day]) -> List[Day]:
        """Returns the readings without the lone forms that the configuration classes as the ordinal, and adds a problem
        for each missing or invalid class. A <date> over a form makes it the Nones"""
        days: List[Day] = []
        by_hand = self.work.is_a_day_by_idx_of_the_token_that_could_be_an_ordinal
        for day in readings:
            if not day.could_be_the_ordinal_nonus or self.dates_over(day.span):
                days.append(day)
                continue
            idx = day.span.first_idx
            self.idxs_of_the_tokens_that_could_be_the_nones_or_the_ordinal.add(idx)
            answer = by_hand.get(idx)
            # A dict's annotation checks no value at run time, and a 1 or a 'False' would pass for the Nones
            if not isinstance(answer, bool):
                self.first_idxs_of_days_awaiting_an_answer.add(idx)
                self.configuration_problems.append(
                    f"{self.work.edition_urn} {self.contents[idx][3]}: '{self.contents[idx][2]}' (idx {idx}) could be "
                    f"the Nones or the ordinal nonus, so is_a_day_by_idx_of_the_token_that_could_be_an_ordinal needs "
                    f"True for the Nones or False for the ordinal" + (f", not {answer!r}" if idx in by_hand else ""))
            elif answer:
                days.append(day)
        return days

    def problems_of_counts_checked_against_the_text(self, days: Sequence[Day]) -> List[str]:
        """Returns a problem for each day with a count that could belong to other words and no entry in the
        configuration, and for each entry over any other token"""
        listed = self.work.first_idxs_of_days_whose_count_is_checked_against_the_text
        to_check = {day.span.first_idx: day for day in days if day.count_could_belong_to_other_words}
        return [f"{self.work.edition_urn} {self.contents[idx][3]}: the day {self.words_of(day.span)!r} (idx {idx}) "
                f"takes a count that could belong to other words, so "
                f"first_idxs_of_days_whose_count_is_checked_against_the_text must list {idx} once it's read in the "
                f"text as this day's count" for idx, day in to_check.items() if idx not in listed] + \
               [f"{self.work.edition_urn}: the configuration's "
                f"first_idxs_of_days_whose_count_is_checked_against_the_text lists idx {idx}, which isn't the first "
                f"token of a day with a count to check" for idx in listed if idx not in to_check]

    def day_with_the_month_by_hand(self, day: Day, months: MonthNumberByTokenIdx,
                                   commodus_s_months: MonthNumberByTokenIdx) -> Day | None:
        """Returns the day with the month that the configuration gives it, or without one for a None there. Returns None
        for a missing or invalid entry, and adds a problem"""
        idx = day.span.first_idx
        by_hand = self.work.idx_of_the_month_by_idx_of_the_day_s_first_token
        month_idx = by_hand.get(idx)
        months_and_commodus_s = {**months, **commodus_s_months}
        # True and False would otherwise link to tokens 1 and 0
        is_a_month_of_its_letter = type(month_idx) is int and month_idx in months_and_commodus_s \
            and self.letter_around(month_idx) == self.letter_around(idx)
        if idx not in by_hand or month_idx is not None and not is_a_month_of_its_letter:
            months_of_the_sentence = ', '.join(f"'{self.contents[each][2]}' (idx {each})" for each in months
                                               if self.contents[each][6] == self.contents[idx][6])
            self.configuration_problems.append(
                f"{self.work.edition_urn} {self.contents[idx][3]}: the day {self.words_of(day.span)!r} (idx {idx}) "
                f"has no month in its words, and its sentence has {months_of_the_sentence or 'none'}, so "
                f"idx_of_the_month_by_idx_of_the_day_s_first_token needs the idx of its month, or None where the text "
                f"names none" + (f", not {month_idx!r}" if idx in by_hand else ""))
            return None
        return day if month_idx is None else day._replace(reference_month=months_and_commodus_s[month_idx])

    def dates_over(self, span: Span) -> List[_DateOverTokens]:
        return [date for date in self.dates_over_tokens if _overlap(date.tokens, span)]

    def raise_for_a_date_tag_that_contradicts_a_day(self, days: List[Day]):
        """Raises on a <date> over a day that starts or ends inside a token, or that holds a word outside its days, but
        a time of day"""
        for date in self.dates_over_tokens:
            its_days = [day.span for day in days if _overlap(day.span, date.tokens)]
            words_outside_its_days = [
                idx for idx in range(date.tokens.first_idx, date.tokens.last_idx + 1)
                if self.contents[idx][5] <= TokenType.NUMERAL
                and not any(day.first_idx <= idx <= day.last_idx for day in its_days)
                and folded(self.contents[idx][2]) not in _TIMES_OF_DAY_THAT_A_DATE_CAN_HOLD]
            if its_days and date.cuts_a_token:
                raise ValueError(f"{self.work.edition_urn}: a <date> at {date.citation} starts or ends inside a "
                                 f"token of {self.words_of(date.tokens)!r}, which can only be the edition's mistake.")
            if its_days and words_outside_its_days:
                raise ValueError(
                    f"{self.work.edition_urn}: a <date> at {date.citation} holds "
                    f"'{self.contents[words_outside_its_days[0]][2]}' (idx {words_outside_its_days[0]}), a word "
                    f"outside the day {self.words_of(its_days[0])!r} and no time of day, which can only be the "
                    f"edition's mistake.")

    def results_of_a_day_or_none_without_a_fixed_day(self, day: Day) -> ResultsByCalendar | None:
        """Returns the results of each calendar for a day, or None for a festival without a fixed day. Raises on a day
        of no calendar"""
        results = None if is_a_festival_without_a_fixed_day(day.reference) \
            else results_by_calendar(day.reference, day.reference_month, day.offsets)
        if results is not None and not any(results):
            raise ValueError(f"{self.work.edition_urn}: the day {self.words_and_place_of(day.span)} names no day of "
                             f"the Roman calendars of the Republic and of Julius.")
        return results

    def calendars_of_the_chosen_days(self, day: Day, results: ResultsByCalendar) -> Tuple[int, ...]:
        """Returns the calendars that give the day the configuration's choice, where the day has its month and several
        results; and otherwise every calendar"""
        idx = day.span.first_idx
        by_hand = self.work.chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results
        choices = sorted({as_configured(days) for of_the_calendar in results for days in of_the_calendar})
        has_several_results = day.reference_month is not None and len(choices) > 1
        chosen = by_hand.get(idx)
        if has_several_results:
            self.idxs_of_the_first_tokens_of_days_with_several_results.add(idx)
        if has_several_results and (idx not in by_hand or chosen is not None and chosen not in choices):
            self.first_idxs_of_days_awaiting_an_answer.add(idx)
            self.configuration_problems.append(
                f"{self.work.edition_urn} {self.contents[idx][3]}: the day {self.words_of(day.span)!r} (idx {idx}) has "
                f"several results in the calendars of its time, {', '.join(choices)}, so "
                f"chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results needs one of them, or None "
                f"where its context settles none" + (f", not {chosen!r}" if idx in by_hand else ""))
        return tuple(calendar for calendar, of_the_calendar in enumerate(results)
                     if chosen in {as_configured(days) for days in of_the_calendar}) \
            if has_several_results and chosen in choices else EVERY_CALENDAR

    def chosen_results(self, day: Day, results: ResultsByCalendar,
                       calendars: Tuple[int, ...]) -> FrozenSet[DaysOfAPhrase]:
        """Returns the configuration's choice among the day's results, or those of its calendars without one: a leap
        year's calendar gives a. d. VI Kal. Mart. both the 24th and the 25th of February"""
        chosen = self.work.chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results.get(
            day.span.first_idx)
        shared = _results_in_calendars(results, calendars)
        return frozenset(days for days in shared if as_configured(days) == chosen) or shared

    def add_counts_with_an_earlier_reference(
            self, read: ReadDays, days: Sequence[Day], days_by_first_idx: Dict[int, _DayWithEligibleCalendars]):
        """Adds the rows of each count that the configuration links to an earlier day for its reference: an abbreviated
        ante diem and its counts with no reference day, which needs a link, or a numeral outside any day"""
        links = self.work.idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token
        counts_by_first_idx = {count.span.first_idx: count for count in read.counts_without_a_reference_day}
        spans_of_the_days_and_the_counts = [day.span for day in days] + \
                                           [count.span for count in counts_by_first_idx.values()]
        offsets_of_the_numerals_outside_them = {
            row[1]: (1 - self.values_of_the_numerals_by_idx[row[1]],) for row in self.contents
            if row[5] == TokenType.NUMERAL and self.values_of_the_numerals_by_idx[row[1]] >= 2
            and not any(_overlap(Span(row[1], row[1]), span) for span in spans_of_the_days_and_the_counts)}
        self.idxs_of_the_counts_without_a_reference_day.update(counts_by_first_idx,
                                                              offsets_of_the_numerals_outside_them)
        self.configuration_problems.extend(
            f"{self.work.edition_urn} {self.contents[idx][3]}: {self.words_of(count.span)!r} (idx {idx}) is ante diem "
            f"and a count with no reference day after it, so "
            f"idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token needs the idx of the first "
            f"token of the day before it, for that day's reference"
            for idx, count in sorted(counts_by_first_idx.items()) if idx not in links)
        self.first_idxs_of_days_awaiting_an_answer.update(counts_by_first_idx.keys() - links.keys())
        for idx, idx_of_the_day in sorted(links.items()):
            count = counts_by_first_idx.get(idx)
            span_and_offsets = (count.span, count.offsets) if count is not None \
                else (Span(idx, idx), offsets_of_the_numerals_outside_them[idx]) \
                if idx in offsets_of_the_numerals_outside_them else None
            if span_and_offsets is not None:
                self.add_rows_of_a_linked_count(*span_and_offsets, idx_of_the_day, days_by_first_idx)

    def add_rows_of_a_linked_count(self, span: Span, offsets: Tuple[int, ...], idx_of_the_day: int,
                                   days_by_first_idx: Dict[int, _DayWithEligibleCalendars]):
        """Adds the rows of a count with the reference of the day that the configuration links it to, in the calendars
        of the day's chosen results, or the configuration's problem with the link"""
        letter = self.letter_around(span.first_idx)
        is_in_its_letter = letter is None or letter.first_idx <= idx_of_the_day
        earlier_in_the_same_letter = idx_of_the_day < span.first_idx and is_in_its_letter
        if earlier_in_the_same_letter and idx_of_the_day in self.first_idxs_of_days_awaiting_an_answer:
            self.first_idxs_of_days_awaiting_an_answer.add(span.first_idx)
            return
        day_before = days_by_first_idx.get(idx_of_the_day) if earlier_in_the_same_letter else None
        described_link = f"{self.work.edition_urn} {self.contents[span.first_idx][3]}: " \
                         f"idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token links " \
                         f"{self.words_of(span)!r} (idx {span.first_idx})"
        if day_before is None:
            self.first_idxs_of_days_awaiting_an_answer.add(span.first_idx)
            self.configuration_problems.append(
                f"{described_link} to idx {idx_of_the_day}, which isn't the first token of a day before it"
                + ("" if letter is None else " in its letter"))
        else:
            self.add_rows_with_the_earlier_day_s_reference(span, offsets, day_before, described_link,
                                                           days_by_first_idx)

    def letter_around(self, idx: int) -> Span | None:
        """Returns the tokens of the letter that holds the token, or None outside letters; the corpus nests no letter
        in another"""
        return next((Span(row[6], row[7]) for row in self.subdivisions
                     if row[2] == 'LETT' and row[6] <= idx <= row[7]), None)

    def add_rows_with_the_earlier_day_s_reference(
            self, span: Span, offsets: Tuple[int, ...], day_before: _DayWithEligibleCalendars, described_link: str,
            days_by_first_idx: Dict[int, _DayWithEligibleCalendars]):
        linked = _DayWithEligibleCalendars(day_before.day._replace(
            span=span, offsets=offsets, offsets_are_alternatives=False, is_approximate=False,
            could_be_the_ordinal_nonus=False), day_before.calendars)
        results = None if is_a_festival_without_a_fixed_day(linked.day.reference) \
            else results_by_calendar(linked.day.reference, linked.day.reference_month, offsets, linked.calendars)
        if results is not None and not any(results):
            self.first_idxs_of_days_awaiting_an_answer.add(span.first_idx)
            self.configuration_problems.append(
                f"{described_link} to the day {self.words_of(day_before.day.span)!r}, whose reference gives the count "
                f"no day")
        else:
            days_by_first_idx[span.first_idx] = linked
            answers = None if results is None else _results_in_calendars(results, linked.calendars)
            self.add_rows_of_a_day(linked.day, answers)

    def add_rows_of_a_day(self, day: Day, results: FrozenSet[DaysOfAPhrase] | None):
        """Adds a row for each of the day's days, with the month and the day of the month shared by all its results"""
        for position, offset in enumerate(day.offsets):
            month, day_of_the_month = (None, None) if results is None \
                else month_and_day_that_all_share(results, position)
            self.roman_days.append([self.work_id, day.span.first_idx, day.span.last_idx, position, day.reference,
                                    day.reference_month, offset, month, day_of_the_month, day.is_approximate,
                                    day.offsets_are_alternatives])

    def words_of(self, span: Span) -> str:
        """Returns the words of the tokens, with no space before a sign"""
        return re.sub(r' (?=[^\w\s])', '', ' '.join(row[2] for row in
                                                    self.contents[span.first_idx:span.last_idx + 1] if row[2]))

    def words_and_place_of(self, span: Span) -> str:
        return f"{self.words_of(span)!r} (idx {span.first_idx}) at {self.contents[span.first_idx][3]}"

    def lines_for_macronizer(self) -> List[str]:
        """Returns the Latin text of each block for the macronizer"""
        return [' '.join(row[2] for row in self.contents[token_range.first:token_range.last + 1]
                         if row[2] and row[1] not in self.idxs_in_another_language)
                for token_range in self.token_ranges_of_blocks]

    def add_supplementary(self, typ: str, from_index: int, to_index: int, val: str):
        self.supplementary.append([self.work_id, typ, self.supplementary_counts[typ], from_index, to_index, val])
        self.supplementary_counts[typ] += 1


def _results_in_calendars(results: ResultsByCalendar, calendars: Tuple[int, ...]) -> FrozenSet[DaysOfAPhrase]:
    return frozenset(days for calendar in calendars for days in results[calendar])


def _is_a_heading(part: TextBlock, parent: Division | None) -> bool:
    # A speech's title names its speaker, where a letter alone is an initial
    return part.typ == 'TITL' and parent is not None and parent.typ != 'SPCH'


def _unrecognized_numeral(token: Token, idx: int, reference: str, edition_urn: str) -> ValueError:
    is_marked_as_a_numeral = token.is_tagged_as_a_numeral or token.overline_bit_mask != 0 or token.box_bit_mask != 0
    token_and_place = f"'{token.spelling}' (idx {idx}) at {reference}"
    return ValueError(
        f"{edition_urn}: the edition marks {token_and_place} as a numeral, with a <num>, an overline or a box, but it "
        f"spells none by the conventions of latin-numerals." if is_marked_as_a_numeral
        else f"{edition_urn}: {token_and_place} has a numeral's characters, but it spells neither a numeral nor a "
             f"Latin word by the conventions and the word list of latin-numerals.")


def _with_the_configuration_s_expansions(words: List[list]) -> str:
    return ' '.join(word[9] if word[9] is not None else word[2] if word[5] == TokenType.WORD else '?' for word in words)


def _macronization_of_word_printed_short(idx: int, spelling: str, expansion: str,
                                         length_of_the_numeral_that_starts_the_word: int, work: WorkConfiguration,
                                         problems: List[str]) -> str | None:
    """Returns the word with its expansion's macrons after its numeral, or else with the configured macronization, and
    None with a problem where that one is missing, needless or of other letters"""
    numeral = spelling[:length_of_the_numeral_that_starts_the_word]
    rest_from_expansion = projected_macronization(
        spelling[length_of_the_numeral_that_starts_the_word:], expansion, work.letter_convention)
    from_expansion = None if rest_from_expansion is None else numeral + rest_from_expansion
    configured = work.macronizations_of_words_printed_short.get(idx)
    place = f"{work.edition_urn}: '{spelling}' (idx {idx}), printed short for {expansion!r},"
    if from_expansion is not None and configured is not None:
        problems.append(f"{place} gets its macrons from its expansion, so macronizations_of_words_printed_short "
                        f"needs no {configured!r}")
    elif from_expansion is None and configured is None:
        problems.append(f"{place} doesn't start or end its expansion's letters, so "
                        f"macronizations_of_words_printed_short needs its macronization")
    elif configured is not None and strip_macrons(configured) != spelling:
        problems.append(f"{place} has the macronization {configured!r} in macronizations_of_words_printed_short, "
                        f"with other letters")
    else:
        return from_expansion if from_expansion is not None else configured
    return None


def _macronization_of_a_token_that_is_no_word(printed: str, token_type: int, answered_by_the_macronizer: str) -> str:
    # The macronizer takes the letters of an abbreviation, or of a numeral that could be a word, for a word's, and
    # guesses their macrons (Ā for A)
    return printed if token_type in (TokenType.NUMERAL, TokenType.ABBREVIATION) else answered_by_the_macronizer


def _notes_to_check_against_the_page(parts: Sequence[Division | TextBlock]) -> Iterator[NoteToCheckAgainstThePage]:
    for part in parts:
        yield from part.notes_to_check_against_the_page
        if isinstance(part, Division):
            yield from _notes_to_check_against_the_page(part.parts)


def _problems_of_notes_checked_against_the_page(parts: Sequence[Division | TextBlock],
                                                work: WorkConfiguration) -> List[str]:
    problems = []
    listed = Counter(work.notes_checked_against_the_page)
    for note in _notes_to_check_against_the_page(parts):
        reference_and_text = (note.reference, note.text)
        if listed[reference_and_text]:
            listed[reference_and_text] -= 1
        else:
            problems.append(
                f"{work.edition_urn} {note.reference}: the note {note.text!r} "
                f"{_what_makes_the_note_one_to_check(note)}, so "
                f"notes_checked_against_the_page must list {reference_and_text!r} once it's read against the printed "
                f"page")
    problems.extend(f"{work.edition_urn} {reference}: notes_checked_against_the_page lists the note {text!r}, but "
                    f"the edition has no such note to check there" for reference, text in listed.elements())
    return problems


def _what_makes_the_note_one_to_check(note: NoteToCheckAgainstThePage) -> str:
    reasons = [_WHAT_MAKES_A_NOTE_ONE_TO_CHECK_BY_ITS_SHAPE[shape] for shape in note.shapes]
    return f"{', '.join(reasons[:-1])} and {reasons[-1]}" if len(reasons) > 1 else reasons[0]


def _raise_for_problems(problems: List[str]):
    """Raises when the work's configuration lacks something or gets it wrong for its edition, naming each problem"""
    if problems:
        raise ValueError("The work's configuration doesn't fit its edition:\n"
                         + "\n".join(f"    {problem}" for problem in problems))


def process_verse(xml_string, output_dir, work: WorkConfiguration):
    root = ET.fromstring(xml_string)
    namespaces = {'tei': TEI_NAMESPACE}

    works_data = []
    authors_data = []
    author_abbreviations_data = []
    work_abbreviations_data = []
    authors_and_works_data = []

    # Perseus gives some editions their URN as n
    edition = root.find('tei:text/tei:body/tei:div[@type="edition"]', namespaces)
    edition_n = edition.get('n') if edition is not None else None
    if edition_n is not None and edition_n != work.edition_urn:
        raise ValueError(f"The edition is {edition_n}, but its configuration says {work.edition_urn}.")
    work_id, author_id = ids_of(work.edition_urn)
    work_data = get_work_data(work_id, work)
    works_data.append(work_data)
    print(f'Work: {work_id}, {work.work_name}')

    author_data = get_author_data(author_id, work)
    authors_data.append(author_data)
    print(f'Author: {author_id}, {work.author_name}')

    # Adding standard abbreviations for the author
    author_abbreviations_data.extend([author_id, i, abbreviation]
                                     for i, abbreviation in enumerate(work.author_abbreviations))
    work_abbreviations_data.extend([work_id, i, abbreviation]
                                   for i, abbreviation in enumerate(work.work_abbreviations))

    # Linking author to work
    authors_and_works_data.append([author_id, work_id])

    parts = read_edition(root, work.cited_division_subtypes, work.types_by_n,
                         work.division_types_by_subtype_used_for_another_kind)
    numbering = _Numbering(work_id, work)
    numbering.add_parts(parts, None, None, False)
    numbering.give_marks_their_characters()
    problems = numbering.configuration_problems
    problems.extend(
        f"{work.edition_urn}: the configuration's is_a_numeral_by_idx_of_the_token_that_could_be_a_word has idx {idx}, "
        f"which isn't a token that could be a numeral or a word"
        for idx in sorted(set(work.is_a_numeral_by_idx_of_the_token_that_could_be_a_word)
                          - numbering.idxs_of_the_tokens_that_could_be_numerals_or_words))
    problems.extend(
        f"{work.edition_urn}: the configuration's is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word has idx "
        f"{idx}, which isn't a token that could be an abbreviation or a word"
        for idx in sorted(set(work.is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word)
                          - numbering.idxs_of_the_tokens_that_could_be_abbreviations_or_words))
    problems.extend(
        f"{work.edition_urn}: the configuration's period_ends_the_sentence_by_idx_of_the_numeral_before_it has idx "
        f"{idx}, which isn't a numeral before a period"
        for idx in sorted(set(work.period_ends_the_sentence_by_idx_of_the_numeral_before_it)
                          - numbering.idxs_of_the_numerals_before_a_period))
    problems.extend(
        f"{work.edition_urn}: the configuration's proper_noun_overrides has idx {idx}, which isn't the word {word!r} "
        f"in the edition's letters"
        for idx, word in sorted({(idx, word) for idx, (word, _) in work.proper_noun_overrides.items()}
                                - {(token[1], token[2]) for token in numbering.contents}))
    problems.extend(
        f"{work.edition_urn}: the configuration's expansions has idx {idx}, which isn't a Latin word, an abbreviation "
        f"or a numeral"
        for idx in sorted(set(work.expansions) - {token[1] for token in numbering.contents if token[9] is not None}))
    problems.extend(
        f"{work.edition_urn}: the configuration's cited_edition_urns_by_idx_of_the_title_s_first_token has idx {idx}, "
        f"which isn't the first token of a work's title"
        for idx in sorted(set(work.cited_edition_urns_by_idx_of_the_title_s_first_token)
                          - {row[3] for row in numbering.supplementary if row[1] == 'WORK'}))
    problems.extend(_problems_of_notes_checked_against_the_page(parts, work))
    # An unsettled token class can make a correct <date> look like an error in the edition
    _raise_for_problems(problems)
    numbering.add_proper_noun_states_and_enclitics()
    numbering.add_roman_days()
    problems.extend(
        f"{work.edition_urn}: the configuration's is_a_day_by_idx_of_the_token_that_could_be_an_ordinal has idx {idx}, "
        f"which isn't a token that could be the Nones or the ordinal nonus"
        for idx in sorted(set(work.is_a_day_by_idx_of_the_token_that_could_be_an_ordinal)
                          - numbering.idxs_of_the_tokens_that_could_be_the_nones_or_the_ordinal))
    problems.extend(
        f"{work.edition_urn}: the configuration's "
        f"chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results has idx {idx}, which isn't the first "
        f"token of a day with several results"
        for idx in sorted(set(work.chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results)
                          - numbering.idxs_of_the_first_tokens_of_days_with_several_results
                          - numbering.first_idxs_of_days_awaiting_an_answer))
    problems.extend(
        f"{work.edition_urn}: the configuration's "
        f"idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token has idx {idx}, which isn't the "
        f"first token of a count with no reference day"
        for idx in sorted(set(work.idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token)
                          - numbering.idxs_of_the_counts_without_a_reference_day))
    _raise_for_problems(problems)
    macronizations_of_words_printed_short = {
        token[1]: _macronization_of_word_printed_short(
            token[1], spelled_with_morpheus_letters(token[2], work.letter_convention), token[9],
            numbering.lengths_of_numerals_by_idx_of_the_word_that_each_starts.get(token[1], 0), work, problems)
        for token in numbering.contents if token[5] == TokenType.WORD and token[9] is not None}
    # A rest is of type 6, whose word keeps the edition's letters
    macronizations_of_words_printed_short.update({
        idx: _macronization_of_word_printed_short(
            idx, numbering.contents[idx][2], numbering.contents[idx - 2][9], 0, work, problems)
        for idx in sorted(numbering.idxs_of_the_rests_of_divided_words)})
    problems.extend(
        f"{work.edition_urn}: the configuration's macronizations_of_words_printed_short has idx {idx}, which isn't a "
        f"word with an expansion"
        for idx in sorted(set(work.macronizations_of_words_printed_short) - set(macronizations_of_words_printed_short)))
    _raise_for_problems(problems)
    work_contents_data = numbering.contents
    work_content_subdivisions_data = numbering.subdivisions
    work_content_supplementary_data = numbering.supplementary
    lines_for_macronizer = numbering.lines_for_macronizer()
    inherent_states = numbering.inherent_states

    # Titles repeat their tokens' text
    tokens_by_idx = {token[1]: token for token in work_contents_data}
    for subdivision in work_content_subdivisions_data:
        if subdivision[2] == 'TITL':
            title_tokens = [tokens_by_idx[idx] for idx in range(subdivision[6], subdivision[7] + 1) if idx in tokens_by_idx]
            subdivision[4] = _title_spelled_like_its_tokens(
                subdivision[4], title_tokens, work.letter_convention,
                work.spellings_beyond_the_letter_convention_by_printed_word)

    works_df = pd.DataFrame(works_data, columns=['id', 'name', 'about', 'uvLowercase', 'uvCapitals', 'ijLowercase',
                                                 'ijCapitals'])
    work_contents_df = pd.DataFrame(
        [[*token, numbering.values_of_the_numerals_by_idx.get(token[1])] for token in work_contents_data],
        columns=['workId', 'idx', 'word', 'sourceReference', 'properNounState', 'tokenType', 'sentenceIdx', 'wordIdx',
                 'enclitic', 'expansion', 'ictusBitMask', 'italicBitMask', 'boldBitMask', 'overlineBitMask',
                 'boxBitMask', 'numeralValue']).astype(
        {'properNounState': 'Int64', 'wordIdx': 'Int64', 'numeralValue': 'Int64'})
    work_content_subdivisions_df = pd.DataFrame(work_content_subdivisions_data,
                                                columns=['workId', 'node', 'typ', 'cnt', 'name', 'parent', 'fromIndex',
                                                         'toIndex', 'editionLabel'])
    authors_df = pd.DataFrame(authors_data, columns=['id', 'name', 'about', 'image'])
    author_abbreviations_df = pd.DataFrame(author_abbreviations_data, columns=['authorId', 'id', 'val'])
    work_abbreviations_df = pd.DataFrame(work_abbreviations_data, columns=['workId', 'id', 'val'])
    authors_and_works_df = pd.DataFrame(authors_and_works_data, columns=['authorId', 'workId'])
    work_content_supplementary_df = pd.DataFrame(work_content_supplementary_data,
                                                 columns=['workId', 'typ', 'cnt', 'fromIndex', 'toIndex', 'val'])
    work_content_roman_days_df = pd.DataFrame(
        numbering.roman_days, columns=['workId', 'fromIndex', 'toIndex', 'position', 'reference', 'referenceMonth',
                                       'offsetDays', 'month', 'dayOfMonth', 'isApproximate', 'isAnAlternative']).astype(
        {'referenceMonth': 'Int64', 'month': 'Int64', 'dayOfMonth': 'Int64'})

    work_macronizations_data: List[WorkMacronization] = []
    certain_macronizations_by_key: Dict[str, Set[str]] = defaultdict(set)
    certain_tokens: List[CertainToken] = []

    if not work_contents_df.empty:

        # 1. Identify which word types have an INHERENT state of 2.
        words_with_inherent_state_2 = {word for word, state in inherent_states.items() if state == 2}

        # 2. Of those candidates, find which ones ACTUALLY have different macrons.
        uncertain_depending_on_proper_noun_state, cap_form_unknown = _different_macronizations_depending_on_status(words_with_inherent_state_2)

        # 3. Get contextual macronization for the entire work.
        full_text = '\n'.join(lines_for_macronizer)
        logging.info("Calling macronization API for the entire work to get contextual results...")
        api_tokens = [res for res in macronize_text(full_text) if not res['word'].isspace()]
        df_cursor = 0
        api_cursor = 0

        logging.info("Mapping macronization results and sorting into ambiguous/unambiguous tables...")
        while df_cursor < len(work_contents_df):
            original_row = work_contents_df.iloc[df_cursor]
            raw_word = original_row['word']
            if not isinstance(raw_word, str):
                df_cursor += 1
                continue
            original_word = raw_word
            content_idx = original_row['idx']
            token_type = int(original_row['tokenType'])
            proper_noun_state = (None if pd.isna(original_row['properNounState'])
                                 else int(original_row['properNounState']))

            # Skip processing for None
            if not original_word:
                df_cursor += 1
                continue

            # Reassemble clitics by greedily consuming API tokens. The macronizer never sees a code-switch,
            # so a token there keeps its printed text
            combined_macronized, combined_mask, api_cursor = (original_word, 0, api_cursor) \
                if int(content_idx) in numbering.idxs_in_another_language \
                else _consume_clitic_tokens(_without_the_spaces_between_printed_groups(original_word), api_tokens,
                                            api_cursor)

            # 4a. Non-word tokens should be stored exactly as they appear (this includes punctuation, abbreviations, etc.)
            # A token of type 6 is no Latin word of its own, so its letters give it no row in either table
            if TokenType.WORD < token_type < TokenType.OTHER:
                macronization = _macronization_of_a_token_that_is_no_word(original_word, token_type,
                                                                          combined_macronized)
                certain_macronizations_by_key[original_word].add(macronization)
                certain_tokens.append(CertainToken(work_id, content_idx, original_word, token_type,
                                                   proper_noun_state, macronization))
            elif int(content_idx) in macronizations_of_words_printed_short:
                work_macronizations_data.append(WorkMacronization(
                    work_id, content_idx, cast(str, macronizations_of_words_printed_short[int(content_idx)]), 0))
            elif token_type == TokenType.WORD:
                # 4b. Decision logic: store in work-specific or global table
                lower_word = original_word.lower()

                respelled_word = spelled_with_morpheus_letters(original_word, work.letter_convention)
                respelled_macronized = respell_macronized(original_word, respelled_word, combined_macronized)
                #context_state = original_row['properNounState']
                is_macron_uncertain_by_pn_state = (
                        lower_word in uncertain_depending_on_proper_noun_state
                        and original_word[0].isupper()
                )
                is_macron_uncertain_always = combined_mask != 0

                if is_macron_uncertain_always:
                    work_macronizations_data.append(
                        WorkMacronization(work_id, content_idx, respelled_macronized, combined_mask))
                elif is_macron_uncertain_by_pn_state:
                    logging.warning("'%s' at '%s' has different macrons depending on whether it's a proper noun or not", original_word, content_idx)
                    work_macronizations_data.append(
                        WorkMacronization(work_id, content_idx, respelled_macronized, combined_mask))
                else:
                    # The macrons are stable. It's safe for the global unambiguous table.
                    # Get the inherent state to decide HOW to save it
                    inherent_state = inherent_states.get(lower_word) # default to None

                    if inherent_state == 0: # Common noun -> lowercase
                        certain_macronizations_by_key[respelled_word.lower()].add(respelled_macronized.lower())
                    elif inherent_state == 1: # Proper noun -> capitalized
                        certain_macronizations_by_key[respelled_word.capitalize()].add(
                            respelled_macronized.capitalize())
                    elif inherent_state == 2:
                        if lower_word in uncertain_depending_on_proper_noun_state or lower_word in cap_form_unknown:
                            # Only lowercase is globally safe — capitalized instances
                            # are always routed to WorkMacronizations above.
                            certain_macronizations_by_key[respelled_word.lower()].add(respelled_macronized.lower())
                        else:
                            # Both known, same macrons → store both
                            certain_macronizations_by_key[respelled_word.lower()].add(respelled_macronized.lower())
                            certain_macronizations_by_key[respelled_word.capitalize()].add(
                                respelled_macronized.capitalize())
                    else: # None: don't store as unambiguous as it is technically an unknown word
                        logging.warning("'%s' is morphologically un-analyzable but has a certain macronization. Storing as-is.", original_word)
                        work_macronizations_data.append(
                            WorkMacronization(work_id, content_idx, respelled_macronized, combined_mask))
                    if inherent_state is not None:
                        certain_tokens.append(CertainToken(work_id, content_idx, respelled_word, token_type,
                                                           proper_noun_state, respelled_macronized))

            df_cursor += 1
        _raise_for_results_left_over(api_tokens, api_cursor)

    unambiguous_macronizations_dict = agreed_macronizations(certain_macronizations_by_key)
    work_macronizations_data.extend(
        work_macronizations_where_lookup_differs(certain_macronizations_by_key, certain_tokens))

    # Respelled only now, because the loop above matches each word with a macronizer token
    # spelled as the source prints it
    is_word = work_contents_df['tokenType'] == int(TokenType.WORD)
    work_contents_df.loc[is_word, 'word'] = work_contents_df.loc[is_word, 'word'].map(
        lambda word: spelled_with_morpheus_letters(word, work.letter_convention))

    # Convert dictionary to list for DataFrame creation
    unambiguous_macronizations_data = list(unambiguous_macronizations_dict.items())
    work_macronizations_df = pd.DataFrame(
        work_macronizations_data,
        columns=['workId', 'idx', 'macronizedWord', 'uncertaintyBitMask']
    )
    unambiguous_macronizations_df = pd.DataFrame(
        unambiguous_macronizations_data,
        columns=['word', 'macronizedWord']
    )
    os.makedirs(output_dir, exist_ok=True)

    works_df.to_csv(os.path.join(output_dir, 'works.csv'), index=False)
    work_contents_df.to_csv(os.path.join(output_dir, 'work_contents.csv'), index=False)
    work_content_subdivisions_df.to_csv(os.path.join(output_dir, 'work_content_subdivisions.csv'), index=False)
    authors_df.to_csv(os.path.join(output_dir, 'authors.csv'), index=False)
    author_abbreviations_df.to_csv(os.path.join(output_dir, 'author_abbreviations.csv'), index=False)
    work_abbreviations_df.to_csv(os.path.join(output_dir, 'work_abbreviations.csv'), index=False)
    authors_and_works_df.to_csv(os.path.join(output_dir, 'authors_and_works.csv'), index=False)
    work_content_supplementary_df.to_csv(os.path.join(output_dir, 'work_content_supplementary.csv'), index=False)
    work_content_roman_days_df.to_csv(os.path.join(output_dir, 'work_content_roman_days.csv'), index=False)
    work_macronizations_df.to_csv(os.path.join(output_dir, 'work_macronizations.csv'), index=False)
    unambiguous_macronizations_df.to_csv(os.path.join(output_dir, 'unambiguous_macronizations.csv'), index=False)


def get_work_data(work_id, work: WorkConfiguration):
    with open(work.work_about_file, 'r', encoding='utf-8') as about:
        about_text = about.read()
    work_data = [work_id, work.work_name, about_text, *work.letter_convention]
    return work_data


def get_author_data(author_id, work: WorkConfiguration):
    with open(work.author_about_file, 'r', encoding='utf-8') as about:
        about_text = about.read()
    with open(work.author_image_file, 'rb') as expanded:
        image_data = expanded.read()
        image_data = base64.b64encode(image_data).decode()  # Convert binary data to base64 string
    author_data = [author_id, work.author_name, about_text, image_data]
    return author_data


def publish_work(xml_string, output_dir, work: WorkConfiguration):
    """Writes the work's files to output_dir when they pass validation. Otherwise raises, and output_dir stays as it
    was."""
    with tempfile.TemporaryDirectory() as working_dir:
        process_verse(xml_string, working_dir, work)
        validate_csv_files(xml_string, working_dir, work)
        publish(Path(working_dir), Path(output_dir))


def validate_csv_files(xml_string, output_dir, work: WorkConfiguration):
    errors = []

    # Load the relevant CSV files
    work_contents_df = read_csv_with_only_empty_fields_as_missing(os.path.join(output_dir, 'work_contents.csv'))
    work_content_subdivisions_df = read_csv_with_only_empty_fields_as_missing(
        os.path.join(output_dir, 'work_content_subdivisions.csv'), dtype={'editionLabel': str})
    work_content_supplementary_df = read_csv_with_only_empty_fields_as_missing(
        os.path.join(output_dir, 'work_content_supplementary.csv'), dtype={'val': str})
    author_abbreviations_df = read_csv_with_only_empty_fields_as_missing(
        os.path.join(output_dir, 'author_abbreviations.csv'))
    work_macronizations_df = read_csv_with_only_empty_fields_as_missing(
        os.path.join(output_dir, 'work_macronizations.csv'))
    unambiguous_macronizations_df = read_csv_with_only_empty_fields_as_missing(
        os.path.join(output_dir, 'unambiguous_macronizations.csv'))

    _raise_for_a_supplementary_index_that_is_no_integer(work_content_supplementary_df)
    check_seq_unique_ints_from_0(errors, author_abbreviations_df, 'author abbreviations', 'id', ['authorId'])
    check_subdivision_numbers(errors, work_content_subdivisions_df)
    check_subdivisions_without_a_parent_are_of_one_type(errors, work_content_subdivisions_df)
    check_edition_labels(errors, work_content_subdivisions_df)
    check_seq_unique_ints_from_0(errors, work_contents_df, 'contents', 'idx', ['workId'])
    check_seq_unique_ints_from_0(errors, work_content_supplementary_df, 'supplementary', 'cnt', ['workId', 'typ'])
    check_children_within_parent_range(errors, work_content_subdivisions_df)
    check_to_index_always_gt_from_index_in_sub(errors, work_content_subdivisions_df)
    check_to_index_always_gt_from_index_in_supp(errors, work_content_supplementary_df)
    check_no_two_language_rows_overlap(errors, work_content_supplementary_df)
    check_contents_not_empty_when_supp_not_empty(errors, work_contents_df, work_content_supplementary_df)
    check_subdivisions_not_empty_when_contents_not_empty(errors, work_content_subdivisions_df, work_contents_df)
    subdivisions = work_content_subdivisions_df.to_dict('records')
    contents = work_contents_df.to_dict('records')
    validate_gap_tags(errors, xml_string, subdivisions, contents, work_content_supplementary_df.to_dict('records'))
    validate_blocks(errors, xml_string, subdivisions, contents, work)
    check_title_names_against_their_tokens(errors, work_content_subdivisions_df, work_contents_df,
                                           work_content_supplementary_df)
    check_verse_and_paragraph_names_against_the_number_and_the_lost_passages_of_their_tokens(
        errors, work_content_subdivisions_df, work_contents_df, work_content_supplementary_df)
    check_proper_noun_states(errors, work_contents_df)
    check_macronization_coverage(errors, work_contents_df, work_macronizations_df, unambiguous_macronizations_df)
    check_masks_within_their_words(errors, work_macronizations_df)
    check_ictus_marks_on_vowels(errors, work_contents_df)
    check_expansion_completeness(errors, work_contents_df)
    check_sentence_and_word_idx(errors, work_contents_df)
    check_letters_against_morpheus(errors, work_contents_df, work.letter_convention)

    if errors:
        raise ValueError("Validation errors found:\n" + "\n".join(f"    {error}" for error in errors))
    else:
        logging.info("All validations passed successfully.")


def _raise_for_a_supplementary_index_that_is_no_integer(work_content_supplementary_df):
    for column in ('fromIndex', 'toIndex'):
        if not all(isinstance(index, int) for index in work_content_supplementary_df[column]):
            raise ValueError(f'work_content_supplementary.csv has a {column} that is missing or no integer.')


def check_seq_unique_ints_from_0(errors, df, f_name, column_name, group_columns=None):
    def check_sequence_and_uniqueness(series):
        expected_values = pd.Series(range(0, len(series)))
        # Ensure matching dtype before comparison
        try:
            fractional_parts = series.astype('float64').mod(1)
            series = series.astype('int64')
        except (ValueError, TypeError):
            return False  # contains NaN or non-integer → fail
        if fractional_parts.ne(0).any():
            return False  # a fraction, which astype cut to an integer
        is_sequential = series.equals(expected_values)
        is_unique = series.nunique() == len(series)
        return is_sequential and is_unique

    if group_columns:
        grouped = _rows_of_the_groups_that_look_out_of_sequence(df, column_name, group_columns).groupby(
            group_columns, dropna=False)
        for name, group in grouped:
            sorted_values = group[column_name].sort_values().reset_index(drop=True)
            if not check_sequence_and_uniqueness(sorted_values):
                group_name = ', '.join([f"{col}={val}" for col, val in zip(group_columns, name)])
                if sorted_values.nunique() != len(sorted_values):
                    errors.append(f"For {f_name}, column '{column_name}' in group ({group_name}) contains duplicate values.")
                else:
                    errors.append(f"For {f_name}, column '{column_name}' in group ({group_name}) does not contain sequential integers starting from 0.")
    else:
        sorted_values = df[column_name].sort_values().reset_index(drop=True)
        if not check_sequence_and_uniqueness(sorted_values):
            if sorted_values.nunique() != len(sorted_values):
                errors.append(f"Column '{column_name}' contains duplicate values.")
            else:
                errors.append(f"Column '{column_name}' does not contain sequential integers starting from 0.")


def _rows_of_the_groups_that_look_out_of_sequence(df, column_name, group_columns):
    """A group with its rows in another order looks out of sequence too, and so does every group of a text column"""
    groups = df.groupby(group_columns, dropna=False)
    group_numbers = groups.ngroup()
    is_missing_or_out_of_sequence = (df[column_name] != groups.cumcount()).fillna(True)
    return df[group_numbers.isin(group_numbers[is_missing_or_out_of_sequence])]


SUBDIVISION_TYPES_WITH_EDITION_LABELS = ('BOOK', 'POEM', 'PROL', 'EPIL', 'CHAP', 'SECT', 'ACT', 'SCEN', 'LETT',
                                         'ORAT', 'VERS')


def check_subdivision_numbers(errors, work_content_subdivisions_df):
    """Checks that each subdivision's cnt counts its siblings of the same type from 0 up, whatever the edition numbers
    them, and that a subdivision has one title at most, numbered 0, for the reader's unique index."""
    subdivisions = work_content_subdivisions_df
    titles = subdivisions[subdivisions['typ'] == 'TITL']
    for node in titles[titles['cnt'] != 0]['node']:
        errors.append(f"Title {node} isn't numbered 0.")
    for parent in sorted(set(titles[titles.duplicated(['workId', 'parent'])]['parent'])):
        errors.append(f"Subdivision {parent} has more than one title.")
    check_seq_unique_ints_from_0(errors, subdivisions[subdivisions['typ'] != 'TITL'], 'subs', 'cnt',
                                 ['workId', 'parent', 'typ'])


def check_subdivisions_without_a_parent_are_of_one_type(errors, work_content_subdivisions_df):
    """The reader takes a subdivision without a parent whatever the others are, so one that lost its parent would reach
    it as wrong structure. A prologue or an epilogue is a poem or an act with a type of its own"""
    subdivisions = work_content_subdivisions_df
    types = set(subdivisions[subdivisions['parent'].isnull()]['typ'])
    types_given_by_n = types & {'PROL', 'EPIL'}
    others = types - types_given_by_n
    if len(others) > 1 or (types_given_by_n and not others <= {'POEM', 'ACT'}):
        errors.append(f"The subdivisions without a parent are {' and '.join(sorted(types))}, but in a work they're "
                      f"all of one type, where a PROL or an EPIL counts as a POEM or an ACT.")


def check_edition_labels(errors, work_content_subdivisions_df):
    """Checks that a subdivision has an editionLabel where its type takes one, but for a verse that prose quotes, and
    none elsewhere"""
    subdivisions = work_content_subdivisions_df
    labelled = subdivisions['typ'].isin(SUBDIVISION_TYPES_WITH_EDITION_LABELS) & ~subdivisions['node'].isin(
        _quoted_verses(subdivisions))
    has_label = subdivisions['editionLabel'].notnull()
    for typ, node in zip(subdivisions[labelled & ~has_label]['typ'], subdivisions[labelled & ~has_label]['node']):
        errors.append(f"{typ} {node} has no editionLabel.")
    for typ, node in zip(subdivisions[~labelled & has_label]['typ'], subdivisions[~labelled & has_label]['node']):
        errors.append(f"{typ} {node} has an editionLabel, which only "
                      f"{', '.join(SUBDIVISION_TYPES_WITH_EDITION_LABELS)} have.")


def _quoted_verses(work_content_subdivisions_df) -> Set[str]:
    """Returns the verses inside a paragraph, a section or a chapter, line groups aside, whose n would count lines of
    the work's"""
    parents = dict(zip(work_content_subdivisions_df['node'], work_content_subdivisions_df['parent']))
    types = dict(zip(work_content_subdivisions_df['node'], work_content_subdivisions_df['typ']))

    def type_of_the_holder_aside_from_line_groups(node: str) -> str | None:
        holder_type = types.get(parents[node])
        return type_of_the_holder_aside_from_line_groups(parents[node]) if holder_type == 'LGRP' else holder_type

    return {node for node, typ in types.items()
            if typ == 'VERS' and type_of_the_holder_aside_from_line_groups(node) in ('PARA', 'SECT', 'CHAP')}


def check_title_names_against_their_tokens(errors, work_content_subdivisions_df, work_contents_df,
                                           work_content_supplementary_df):
    """The reader's index shows a title's own name, which no other check reads"""
    words_by_idx = dict(zip(work_contents_df['idx'], work_contents_df['word']))
    references_by_idx = dict(zip(work_contents_df['idx'], work_contents_df['sourceReference']))
    idxs_in_another_language = _idxs_in_another_language(work_content_supplementary_df)
    idxs_of_the_abbreviations = _idxs_of_the_abbreviations(work_contents_df)
    titles = work_content_subdivisions_df[work_content_subdivisions_df['typ'] == 'TITL']
    for name, first, last in zip(titles['name'], titles['fromIndex'], titles['toIndex']):
        tokens = [words_by_idx[idx] for idx in range(first, last + 1)]
        if _name_split_like_its_tokens(name, _tokens_of_a_row(first, last, words_by_idx, idxs_in_another_language,
                                                              idxs_of_the_abbreviations)) != tokens:
            errors.append(f"The TITL at {references_by_idx[first]} (idx {first}) is named {name!r}, and its tokens "
                          f"are {', '.join(map(repr, tokens))}.")


def check_verse_and_paragraph_names_against_the_number_and_the_lost_passages_of_their_tokens(
        errors, work_content_subdivisions_df, work_contents_df, work_content_supplementary_df):
    """The reader draws a verse or a paragraph from its row's tokens, which no other check ties to the row"""
    words_by_idx = dict(zip(work_contents_df['idx'], work_contents_df['word']))
    references_by_idx = dict(zip(work_contents_df['idx'], work_contents_df['sourceReference']))
    idxs_in_another_language = _idxs_in_another_language(work_content_supplementary_df)
    idxs_of_the_abbreviations = _idxs_of_the_abbreviations(work_contents_df)
    named_blocks = work_content_subdivisions_df[work_content_subdivisions_df['typ'].isin(('VERS', 'PARA'))
                                                & work_content_subdivisions_df['name'].notna()]
    for typ, name, first, last in zip(named_blocks['typ'], named_blocks['name'], named_blocks['fromIndex'],
                                      named_blocks['toIndex']):
        tokens_of_the_row = _tokens_of_a_row(first, last, words_by_idx, idxs_in_another_language,
                                             idxs_of_the_abbreviations)
        pieces_of_the_name = _name_split_like_its_tokens(name, tokens_of_the_row)
        first_lost_passage_out_of_place = next(
            (position for position, (piece, token) in enumerate(zip(pieces_of_the_name, tokens_of_the_row))
             if (piece == _EXPECTED_LOST_PASSAGE_IN_A_NAME) != token.is_a_lost_passage), None)
        if len(pieces_of_the_name) != len(tokens_of_the_row):
            errors.append(f"The {typ} at {references_by_idx[first]} (idx {first}) has {len(tokens_of_the_row)} tokens, "
                          f"and its name splits into {len(pieces_of_the_name)}: {name!r}")
        elif first_lost_passage_out_of_place is not None:
            idx = first + first_lost_passage_out_of_place
            token = _EXPECTED_LOST_PASSAGE_IN_A_NAME if tokens_of_the_row[first_lost_passage_out_of_place] \
                .is_a_lost_passage else words_by_idx[idx]
            errors.append(f"The {typ} at {references_by_idx[first]} (idx {first}) has {token!r} at idx {idx}, where "
                          f"its name has {pieces_of_the_name[first_lost_passage_out_of_place]!r}: {name!r}")


def _idxs_in_another_language(work_content_supplementary_df) -> Set[int]:
    languages = work_content_supplementary_df[work_content_supplementary_df['typ'] == 'LANG']
    return {idx for first, last in zip(languages['fromIndex'], languages['toIndex']) for idx in range(first, last + 1)}


class _TokenOfARow(NamedTuple):
    is_a_lost_passage: bool
    is_in_another_language: bool
    number_of_segments: int


def _idxs_of_the_abbreviations(work_contents_df) -> Set[int]:
    return set(work_contents_df.loc[work_contents_df['tokenType'] == int(TokenType.ABBREVIATION), 'idx'])


def _tokens_of_a_row(first: int, last: int, words_by_idx: Dict[int, str], idxs_in_another_language: Set[int],
                     idxs_of_the_abbreviations: Set[int]) -> List[_TokenOfARow]:
    return [_token_of_a_row(words_by_idx[idx], idx in idxs_in_another_language, idx in idxs_of_the_abbreviations)
            for idx in range(first, last + 1)]


def _token_of_a_row(word: str | float, is_in_another_language: bool, is_an_abbreviation: bool) -> _TokenOfARow:
    # Only a tagged numeral has more than one segment: its printed groups, and a sign among its letters. Manius's
    # abbreviation is one before its period, where its letters alone split at the apostrophe
    return _TokenOfARow(False, is_in_another_language,
                        1 if is_an_abbreviation else len(_segments_in(word, is_in_another_language))) \
        if isinstance(word, str) else _TokenOfARow(True, is_in_another_language, 1)


def _name_split_like_its_tokens(name: str, tokens: Sequence[_TokenOfARow]) -> List[str]:
    """Splits a block's name the way that its text splits into tokens, where each [...] is one token and the tokens tell
    which words are in another language"""
    texts = name.split(_EXPECTED_LOST_PASSAGE_IN_A_NAME)
    edges = [-1, *(position for position, token in enumerate(tokens) if token.is_a_lost_passage), len(tokens)]
    tokens_between_lost_passages = [tokens[start + 1:end] for start, end in itertools.pairwise(edges)]
    pieces = _text_split_by_language_runs(texts[0], tokens_between_lost_passages[0])
    for text, tokens_of_the_text in zip(texts[1:], tokens_between_lost_passages[1:] + [[]] * len(texts)):
        pieces += [_EXPECTED_LOST_PASSAGE_IN_A_NAME] + _text_split_by_language_runs(text, tokens_of_the_text)
    return pieces


def _text_split_by_language_runs(text: str, tokens: Sequence[_TokenOfARow]) -> List[str]:
    """Splits a text by the runs of its tokens in one language, each by that language's rules: a run takes the segments
    of each of its tokens, and the last run takes all the rest"""
    runs = [(is_in_another_language, [token.number_of_segments for token in run])
            for is_in_another_language, run in itertools.groupby(tokens, key=lambda each: each.is_in_another_language)]
    *runs_before_the_last, (is_the_last_in_another_language, numbers_of_segments_in_the_last) = runs or [(False, [])]
    pieces: List[str] = []
    rest = text
    for is_in_another_language, numbers_of_segments in runs_before_the_last:
        taken = _segments_in(rest, is_in_another_language)[:sum(numbers_of_segments)]
        pieces.extend(_segments_joined_by_token(rest, taken, numbers_of_segments))
        rest = rest[taken[-1].end:] if taken else rest
    return pieces + _segments_joined_by_token(rest, _segments_in(rest, is_the_last_in_another_language),
                                              numbers_of_segments_in_the_last)


def _segments_joined_by_token(text: str, segments: List[_Segment], numbers_of_segments: List[int]) -> List[str]:
    """Returns the text of each token, which joins its segments with a space for the white space between them, and
    then each segment past the last token"""
    ends = list(itertools.accumulate(numbers_of_segments))
    of_each_token = [segments[start:end] for start, end in zip([0] + ends, ends) if segments[start:end]]
    return [held[0].text if len(held) == 1 else ' '.join(text[held[0].start:held[-1].end].split())
            for held in of_each_token] + [segment.text for segment in segments[sum(numbers_of_segments):]]


def _segments_in(text: str, is_in_another_language: bool) -> List[_Segment]:
    return _segments_in_another_language(text) if is_in_another_language else _segments_of(text)


def check_no_two_language_rows_overlap(errors, work_content_supplementary_df):
    """The reader gives each token the language of the LANG row over it, so no two LANG rows may cover the same token"""
    languages = work_content_supplementary_df[work_content_supplementary_df['typ'] == 'LANG'].sort_values(
        ['fromIndex', 'toIndex'])
    overlapping = languages[languages['fromIndex'] <= languages['toIndex'].cummax().shift(fill_value=-1)]
    errors.extend(f"The LANG row over idx {first} to {last} overlaps one before it."
                  for first, last in zip(overlapping['fromIndex'], overlapping['toIndex']))


def check_to_index_always_gt_from_index_in_sub(errors, work_content_subdivisions_df):
    for _, row in work_content_subdivisions_df.iterrows():
        node = row['node']
        from_index = row['fromIndex']
        to_index = row['toIndex']
        if to_index < from_index:
            errors.append(f'Node {node} has toIndex {to_index} which is less than fromIndex {from_index}.')


def check_to_index_always_gt_from_index_in_supp(errors, work_content_supplementary_df):
    for _, row in work_content_supplementary_df.iterrows():
        from_index = row['fromIndex']
        to_index = row['toIndex']
        if to_index < from_index:
            errors.append(f'Supplementary entry {row["typ"]} {row["cnt"]} has toIndex {to_index} '
                          f'which is less than fromIndex {from_index}.')


class _SubdivisionOverTokens(NamedTuple):
    node: str
    from_index: int
    to_index: int


def _subdivisions_over_tokens(work_content_subdivisions_df) -> List[_SubdivisionOverTokens]:
    return [_SubdivisionOverTokens(node, from_index, to_index) for node, from_index, to_index in zip(
        work_content_subdivisions_df['node'], work_content_subdivisions_df['fromIndex'],
        work_content_subdivisions_df['toIndex'])]


def check_children_within_parent_range(errors, work_content_subdivisions_df):
    with_a_parent = work_content_subdivisions_df[work_content_subdivisions_df['parent'].notna()]
    children_by_parent_node: Dict[str, List[_SubdivisionOverTokens]] = defaultdict(list)
    for parent_node, child in zip(with_a_parent['parent'], _subdivisions_over_tokens(with_a_parent)):
        children_by_parent_node[parent_node].append(child)

    for parent in _subdivisions_over_tokens(work_content_subdivisions_df):
        for child in children_by_parent_node[parent.node]:
            if not (parent.from_index <= child.from_index <= parent.to_index
                    and parent.from_index <= child.to_index <= parent.to_index):
                errors.append(f'Child node {child.node} indices [{child.from_index}, {child.to_index}] are out of '
                              f'range of parent node {parent.node} indices [{parent.from_index}, {parent.to_index}].')


def check_consecutive_integers_by_typ_in_sub(errors, work_content_subdivisions_df):
    work_content_subdivisions_df['cnt'] = pd.to_numeric(work_content_subdivisions_df['cnt'], errors='coerce')
    grouped = work_content_subdivisions_df.groupby(['parent', 'typ'])
    for (parent, typ), group in grouped:
        sorted_group = group.sort_values(by='cnt').reset_index(drop=True)
        expected_seq = pd.Series(range(1, len(group) + 1))
        if not pd.Series((sorted_group['cnt'].reset_index(drop=True) == expected_seq)).all():
            errors.append(
                f'Nodes under parent {parent} with type {typ} do not have consecutive integers starting from 1.')


def check_consecutive_integers_by_typ_in_supp(errors, work_content_supplementary_df):
    grouped = work_content_supplementary_df.groupby(['workId', 'typ'])
    for (work_id, typ), group in grouped:
        sorted_group = group.sort_values(by='cnt').reset_index(drop=True)
        expected_cnt = pd.Series(range(1, len(group) + 1))
        if not pd.Series((sorted_group['cnt'].reset_index(drop=True) == expected_cnt)).all():
            errors.append(
                f'Supplementary entries for workId {work_id} with type {typ} do '
                f'not have consecutive integers starting from 1.')


def check_subdivisions_not_empty_when_contents_not_empty(errors, work_content_subdivisions_df, work_contents_df):
    for _, row in work_content_subdivisions_df.iterrows():
        from_index = row['fromIndex']
        to_index = row['toIndex']
        if (not work_contents_df[(work_contents_df['idx'] >= from_index) & (work_contents_df['idx'] <= to_index)].empty
                and not row['name']):
            errors.append(f'Subdivision at node {row["node"]} is empty but it contains content.')


def check_contents_not_empty_when_supp_not_empty(errors, work_contents_df, work_content_supplementary_df):
    supp_ranges = []
    for _, row in work_content_supplementary_df.iterrows():
        supp_ranges.append(range(row['fromIndex'], row['toIndex'] + 1))
    supp_ranges = set().union(*supp_ranges)

    for _, row in work_contents_df.iterrows():
        if row['idx'] in supp_ranges and not row['word']:
            errors.append(f'Content at index {row["idx"]} is empty but it is part of a supplementary entry.')


_TEI = '{' + TEI_NAMESPACE + '}'
_XML_LANG = '{http://www.w3.org/XML/1998/namespace}lang'
_TAGS_LEFT_OUT_OF_THE_TEXT = (f'{_TEI}note', f'{_TEI}expan', f'{_TEI}bibl')


def _elements_outside_notes_and_datelines(element: ET.Element) -> Iterator[ET.Element]:
    """A letter's dateline is a note of its letter's"""
    yield element
    for child in element:
        if child.tag != f'{_TEI}note' and not _is_a_dateline(child):
            yield from _elements_outside_notes_and_datelines(child)


def _is_a_greeting(element: ET.Element) -> bool:
    return element.tag == f'{_TEI}seg' and 'salute' in (element.get('rend'), element.get('type'))


def _is_a_dateline(element: ET.Element) -> bool:
    return element.tag == f'{_TEI}seg' and 'dateline' in (element.get('rend'), element.get('type'))


def _is_a_section_segment(element: ET.Element) -> bool:
    return element.tag == f'{_TEI}seg' and element.get('type') == 'section'


def _is_a_paragraph_of_sections(element: ET.Element) -> bool:
    return element.tag == f'{_TEI}p' and any(_is_a_section_segment(child) for child in element)


def _is_a_speaker_s_label(element: ET.Element, holder: ET.Element) -> bool:
    """A label of type speaker, or one that starts a <said> that names its speaker"""
    return element.tag == f'{_TEI}label' and (
            element.get('type') == 'speaker'
            or _is_a_said_that_names_the_speaker(holder) and element is holder[0] and not (holder.text or '').strip())


def _is_a_said_that_names_the_speaker(element: ET.Element) -> bool:
    return element.tag == f'{_TEI}said' and bool(element.get('who'))


def _is_a_quotation_in_marks(element: ET.Element) -> bool:
    """A <q>, or a <said> that doesn't name its speaker: a speaker's words have no marks"""
    return element.tag in (f'{_TEI}q', f'{_TEI}said') and not _is_a_said_that_names_the_speaker(element)


def _body_of(root: ET.Element) -> ET.Element:
    """The walker has read the edition, so it has a body"""
    return cast(ET.Element, root.find(f'{_TEI}text/{_TEI}body'))


def _gaps_outside_notes_and_datelines(root: ET.Element) -> List[ET.Element]:
    """Leaves out the header, which isn't the edition's text, and notes and datelines, whose gaps are part of a note's
    text"""
    return [element for element in _elements_outside_notes_and_datelines(_body_of(root)) if element.tag == f'{_TEI}gap']


class _ExpectedAddedMark(NamedTuple):
    """A mark that the checks add before or after a chain of quotations in marks, like the producer's"""
    opens: bool
    pair_by_rend: str | None


@dataclass(frozen=True)
class _ExpectedLostPassage:
    pass


class _ExpectedApostropheInAnotherLanguage(NamedTuple):
    character: str


class _QuotationChains(NamedTuple):
    """By id: the quotations in marks that open a chain, with the pair that its rend gives, and those that close one"""
    opening: Dict[int, str | None]
    closing: Set[int]


class _ExpectedEdge(NamedTuple):
    """Where a verse, a line group or a paragraph inside a paragraph starts or ends among the paragraph's items"""
    element: ET.Element
    starts: bool


class _ExpectedSpeakersLabel(NamedTuple):
    """A speaker's label among a paragraph's items, with its own, until the paragraph is split into its speeches"""
    element: ET.Element
    items: List['_ExpectedItemOrEdge']


_ExpectedItem = Union[str, _ExpectedAddedMark, _ExpectedLostPassage, _ExpectedApostropheInAnotherLanguage]
_ExpectedItemOrEdge = Union[_ExpectedItem, _ExpectedEdge, _ExpectedSpeakersLabel]
# Repeated from the walker, since the checks read the edition with code of their own
_GREEK_XML_LANGS = ('grc', 'greek')
_XML_LANGS_OF_CODE_SWITCHES = (*_GREEK_XML_LANGS, 'latpunic')
_BLOCKS_INSIDE_A_PARAGRAPH = (f'{_TEI}l', f'{_TEI}lg', f'{_TEI}p')
_INDENT_REND_WORDS = ('blockquote', 'align(blockquote)')
#: A <foreign> that the edition indents is a quote in another language
_INDENTED_TAGS = (f'{_TEI}quote', f'{_TEI}foreign')
_CLOSING_SIGNS_SPACED_AFTER_AND_NOT_BEFORE = '.!?:,;)]'


def _expected_items(element: ET.Element, chains: _QuotationChains,
                    in_a_code_switch: bool) -> List[_ExpectedItemOrEdge]:
    """Reads the element a character at a time by the checks' own rules, not by the walker's code, so that they don't
    share its mistakes, but for Greek typed in beta code, which goes through the walker's own function"""
    if element.tag in _TAGS_LEFT_OUT_OF_THE_TEXT or _is_a_label_of_another_numbering(element):
        return []
    if element.tag == f'{_TEI}gap':
        return [_ExpectedLostPassage()]
    if element.tag == f'{_TEI}lb':
        return [' ']
    starts_a_greek_code_switch = not in_a_code_switch and element.get(_XML_LANG) in _GREEK_XML_LANGS
    in_a_code_switch = in_a_code_switch or element.get(_XML_LANG) in _XML_LANGS_OF_CODE_SWITCHES
    # A <choice> holds only its readings, so the whitespace between them isn't text
    if element.tag == f'{_TEI}choice':
        return [item for reading in element if reading.tag not in (f'{_TEI}reg', f'{_TEI}sic')
                for item in _expected_items(reading, chains, in_a_code_switch)]
    items: List[_ExpectedItemOrEdge] = _expected_characters(element.text or '', in_a_code_switch)
    for child in element:
        child_s_items = _expected_items(child, chains, in_a_code_switch)
        if _is_a_speaker_s_label(child, element):
            items.append(_ExpectedSpeakersLabel(child, child_s_items))
        else:
            items.extend(_with_the_edges_of_a_block(child, child_s_items))
        items.extend(_expected_characters(child.tail or '', in_a_code_switch))
    if element.tag == f'{_TEI}num' and not in_a_code_switch:
        items = _expected_numeral_items(items)
    if _is_a_quotation_in_marks(element):
        opening = [_ExpectedAddedMark(True, chains.opening[id(element)])] if id(element) in chains.opening else []
        closing = [_ExpectedAddedMark(False, None)] if id(element) in chains.closing else []
        items = [*opening, *items, *closing]
    return _in_greek_script(items, element) if starts_a_greek_code_switch else items


def _with_the_edges_of_a_block(element: ET.Element, items: List[_ExpectedItemOrEdge]) -> List[_ExpectedItemOrEdge]:
    return [_ExpectedEdge(element, True), *items, _ExpectedEdge(element, False)] \
        if element.tag in _BLOCKS_INSIDE_A_PARAGRAPH or _is_a_paragraph_of_an_indented_quote(element) else items


def _is_a_paragraph_of_an_indented_quote(element: ET.Element) -> bool:
    """An indented quote that holds no block"""
    return _is_an_indented_quote(element) and not any(
        each.tag in _BLOCKS_INSIDE_A_PARAGRAPH or _is_an_indented_quote(each)
        for each in itertools.islice(_elements_outside_notes_and_datelines(element), 1, None))


def _is_an_indented_quote(element: ET.Element) -> bool:
    return element.tag in _INDENTED_TAGS and any(
        word in _INDENT_REND_WORDS for word in (element.get('rend') or '').replace(';', ' ').split())


def _in_greek_script(items: List[_ExpectedItemOrEdge], element: ET.Element) -> List[_ExpectedItemOrEdge]:
    """Returns a Greek code-switch's items with their text in Greek script, converted all at once"""
    # The tests of the function pin every element of the corpus in beta code to its Greek script,
    # so a second converter in the checks would catch nothing more
    texts = in_greek_script([_character_at(items, position) for position in range(len(items))],
                            f"the <{element.tag.removeprefix(_TEI)}>")
    return [read for item, text in zip(items, texts) for read in (list(text) if isinstance(item, str) else [item])]


def _is_in_a_language_read(element: ET.Element) -> bool:
    return element.get(_XML_LANG, 'lat') in ('lat', *_XML_LANGS_OF_CODE_SWITCHES)


def _expected_characters(text: str, in_a_code_switch: bool) -> List[_ExpectedItemOrEdge]:
    return [_expected_character(character, in_a_code_switch) for character in text]


def _expected_character(character: str, in_a_code_switch: bool) -> _ExpectedItemOrEdge:
    return _ExpectedApostropheInAnotherLanguage(character) if in_a_code_switch and character in ("'", '’') \
        else character


_COMBINING_OVERLINE = '\u0305'
_FRAME_BAR = '|'


def _expected_numeral_items(items: List[_ExpectedItemOrEdge]) -> List[_ExpectedItemOrEdge]:
    """Reads a numeral's characters in Unicode's compatibility form, which gives its Roman numeral characters their
    letters, without the overlines that the edition types after its letters, or the two bars of a frame around them"""
    read = [character for item in items
            for character in (unicodedata.normalize('NFKC', item) if isinstance(item, str) else [item])
            if character != _COMBINING_OVERLINE]
    is_framed = len(read) > 2 and read[0] == read[-1] == _FRAME_BAR
    return read[1:-1] if is_framed else read


def _is_a_label_of_another_numbering(element: ET.Element) -> bool:
    return element.tag == f'{_TEI}label' and (
            (element.get('type') or '').startswith('alt_') or element.get('place') == 'margin')


def _quotation_chains(body: ET.Element) -> _QuotationChains:
    """Returns the body's chains of quotations in marks outside notes: one whose rend has merge goes on with the last in
    the chain that holds it"""
    opening: Dict[int, str | None] = {}
    last_chains: Dict[int | None, int] = {}
    last_elements: Dict[int, int] = {}

    def visit(element: ET.Element, holder: int | None):
        for child in element:
            rend = child.get('rend') or ''
            if _is_a_quotation_in_marks(child):
                chain = last_chains.get(holder, id(child)) if re.search(r'\bmerge\b', rend) else id(child)
                if chain == id(child):
                    opening[chain] = 'single' if re.search(r'\bsingle\b', rend) else \
                        'double' if re.search(r'\bdouble\b', rend) else None
                last_chains[holder] = chain
                last_elements[chain] = id(child)
                visit(child, chain)
            elif child.tag not in _TAGS_LEFT_OUT_OF_THE_TEXT \
                    and not (child.tag == f'{_TEI}head' and not _is_in_a_language_read(child)):
                visit(child, holder)

    visit(body, None)
    return _QuotationChains(opening, set(last_elements.values()))


class _ExpectedNestedBlock(NamedTuple):
    """A verse, a line group or a paragraph inside a paragraph, and its range of the paragraph's items"""
    element: ET.Element
    start: int
    end: int


class _ExpectedBlock(NamedTuple):
    """A verse, paragraph, title or speaker in the checks' own reading"""
    element: ET.Element
    div_id: int | None
    items: List[_ExpectedItem]
    nested_blocks: Tuple[_ExpectedNestedBlock, ...]


def _blocks_outside_notes(body: ET.Element) -> Iterator[Tuple[ET.Element, int | None, ET.Element, bool]]:
    """Yields each verse, paragraph, title and speaker with the id of its <div>, the element that it stands in, and
    whether that element is in a code-switch. A heading in a language not read is no title, and a greeting is one"""
    def walk(element: ET.Element, div_id: int | None,
             in_a_code_switch: bool) -> Iterator[Tuple[ET.Element, int | None, ET.Element, bool]]:
        for child in element:
            is_heading = child.tag == f'{_TEI}head'
            # A heading or a stage direction straight in the edition is no division's title
            is_block = child.tag in (f'{_TEI}l', f'{_TEI}p', f'{_TEI}speaker') and not _is_a_lost_line(child) \
                or is_heading and _is_in_a_language_read(child) and element.get('type') != 'edition' \
                or child.tag == f'{_TEI}stage' and element.get('type') != 'edition' \
                or _is_a_quote_of_text(child) or _is_a_greeting(child)
            if _is_a_paragraph_of_sections(child):
                yield from ((section, id(section), child, in_a_code_switch) for section in child)
            elif is_block:
                yield child, div_id, element, in_a_code_switch
            elif child.tag != f'{_TEI}note' and not is_heading:
                yield from walk(child, id(child) if child.tag == f'{_TEI}div' else div_id,
                                in_a_code_switch or child.get(_XML_LANG) in _XML_LANGS_OF_CODE_SWITCHES)
    return walk(body, None, False)


_MARK_CHARACTERS = '“”‘’"\''
_MARK_PAIRS = {'double': '“”', 'single': '‘’'}
_INNER_MARK_PAIRS = {'double': 'single', 'single': 'double'}


class _MarkPlace(NamedTuple):
    block: int
    position: int


class _ExpectedQuotationMark(NamedTuple):
    pair: str
    opens: bool


@dataclass(frozen=True)
class _ExpectedApostrophe:
    pass


_ExpectedReading = Union[_ExpectedQuotationMark, _ExpectedApostrophe]


class _ExpectedBlockText(NamedTuple):
    element: ET.Element
    text: str


def _is_a_quote_of_text(element: ET.Element) -> bool:
    """A quote with no part that a division would read through it, which is a paragraph straight in a division"""
    return element.tag == f'{_TEI}quote' and not any(child.tag in _PARTS_READ_AS_A_DIVISION_S_OWN_TEXT
                                                     for child in element)


def _is_a_lost_line(element: ET.Element) -> bool:
    """A verse without an n that is only a lost passage, the lost passage of the verse beside it"""
    children = list(element)
    return (element.tag == f'{_TEI}l' and not element.get('n') and len(children) == 1
            and children[0].tag == f'{_TEI}gap' and not (element.text or '').strip()
            and not (children[0].tail or '').strip())


class _LostPassagesBesideBlocks(NamedTuple):
    """By the id of a verse or a paragraph, the number of lost passages straight in its division at its start and at
    its end"""
    at_the_start: Dict[int, int]
    at_the_end: Dict[int, int]


_HOLDERS_OF_BLOCKS = (f'{_TEI}div', f'{_TEI}lg', f'{_TEI}sp')
_PARTS_THAT_A_LOST_PASSAGE_PASSES = (f'{_TEI}head', f'{_TEI}speaker', f'{_TEI}note', f'{_TEI}milestone', f'{_TEI}pb',
                                     f'{_TEI}lb', f'{_TEI}bibl')
_PARTS_READ_AS_A_DIVISION_S_OWN_TEXT = (f'{_TEI}l', f'{_TEI}lg', f'{_TEI}sp', f'{_TEI}p', f'{_TEI}quote', f'{_TEI}cit')


def _lost_passages_beside_blocks(body: ET.Element) -> _LostPassagesBesideBlocks:
    """A lost passage straight in a division belongs to the verse or the paragraph right before it, or, where no part of
    its division stands before it, to the first part after it if that's a verse or a paragraph"""
    beside = _LostPassagesBesideBlocks({}, {})
    for holder in _elements_outside_notes_and_datelines(body):
        if holder.tag not in _HOLDERS_OF_BLOCKS:
            continue
        part_before: ET.Element | None = None
        before_any_part = 0
        for child in _parts_read_through(holder):
            if child.tag == f'{_TEI}gap' or _is_a_lost_line(child):
                if part_before is not None and _is_a_block_beside_lost_passages(part_before):
                    beside.at_the_end[id(part_before)] = beside.at_the_end.get(id(part_before), 0) + 1
                elif part_before is None:
                    before_any_part += 1
            elif child.tag not in _PARTS_THAT_A_LOST_PASSAGE_PASSES:
                if part_before is None and _is_a_block_beside_lost_passages(child):
                    beside.at_the_start[id(child)] = before_any_part
                part_before = child
    return beside


def _parts_read_through(holder: ET.Element) -> Iterator[ET.Element]:
    """Yields the holder's parts, with the parts of each quote or citation in it that a division reads through in its
    place"""
    for child in holder:
        if child.tag == f'{_TEI}cit' or child.tag == f'{_TEI}quote' and not _is_a_quote_of_text(child):
            yield from _parts_read_through(child)
        else:
            yield child


def _is_a_block_beside_lost_passages(element: ET.Element) -> bool:
    return element.tag in (f'{_TEI}l', f'{_TEI}p') or _is_a_quote_of_text(element)


def _expected_blocks(root: ET.Element) -> List[_ExpectedBlock]:
    """Returns the blocks of the body outside notes, where a division's headings in a row are one title, with a space
    between each two"""
    body = _body_of(root)
    chains = _quotation_chains(body)
    beside = _lost_passages_beside_blocks(body)
    blocks: List[_ExpectedBlock] = []
    holder_of_the_last_block: ET.Element | None = None
    for element, div_id, holder, in_a_code_switch in _blocks_outside_notes(body):
        items_and_edges = _expected_with_a_space_between_the_blocks_that_touch([
            *[_ExpectedLostPassage()] * beside.at_the_start.get(id(element), 0),
            *_expected_items(element, chains, in_a_code_switch),
            *[_ExpectedLostPassage()] * beside.at_the_end.get(id(element), 0)])
        follows_a_heading = holder is holder_of_the_last_block and blocks[-1].element.tag == f'{_TEI}head'
        if element.tag == f'{_TEI}head' and follows_a_heading:
            blocks[-1] = blocks[-1]._replace(items=[*blocks[-1].items, ' ', *_without_edges(items_and_edges)])
        else:
            for part, part_s_items_and_edges in _block_or_its_speeches(element, items_and_edges):
                items = _without_edges(part_s_items_and_edges)
                blocks.append(_ExpectedBlock(part, div_id, items,
                                             _expected_nested_blocks(part_s_items_and_edges, items)))
        holder_of_the_last_block = holder
    return blocks


def _block_or_its_speeches(element: ET.Element, items_and_edges: List[_ExpectedItemOrEdge]
                           ) -> List[Tuple[ET.Element, List[_ExpectedItemOrEdge]]]:
    """Returns the block, or else the items of a paragraph before its first speaker's label, where it has any but white
    space, and each label with its own items and the paragraph of the items after it, up to the next label"""
    parts: List[Tuple[ET.Element, List[_ExpectedItemOrEdge]]] = [(element, [])]
    for item in items_and_edges:
        if isinstance(item, _ExpectedSpeakersLabel):
            parts += [(item.element, item.items), (element, [])]
        else:
            parts[-1][1].append(item)
    holds_items_before_its_first_label = not all(_is_white_space(item) for item in parts[0][1])
    return parts if len(parts) == 1 or holds_items_before_its_first_label else parts[1:]


def _without_edges(items: List[_ExpectedItemOrEdge]) -> List[_ExpectedItem]:
    kept: List[_ExpectedItem] = []
    # In a comprehension, PyCharm 2025.1+ drops the `not` and narrows item to _ExpectedEdge
    for item in items:
        if not isinstance(item, (_ExpectedEdge, _ExpectedSpeakersLabel)):
            kept.append(item)
    return kept


def _expected_with_a_space_between_the_blocks_that_touch(
        items: List[_ExpectedItemOrEdge]) -> List[_ExpectedItemOrEdge]:
    spaced: List[_ExpectedItemOrEdge] = []
    for item in items:
        before = spaced[-1] if spaced else None
        if isinstance(item, _ExpectedEdge) and item.starts and isinstance(before, _ExpectedEdge) and not before.starts:
            spaced.append(' ')
        spaced.append(item)
    return spaced


def _expected_nested_blocks(items_and_edges: List[_ExpectedItemOrEdge],
                            items: List[_ExpectedItem]) -> Tuple[_ExpectedNestedBlock, ...]:
    """Returns the blocks inside a paragraph in reading order, each with the marks added to a quotation and the closing
    signs that touch it"""
    edges_and_their_positions = [(item, position - sum(isinstance(each, _ExpectedEdge)
                                                       for each in items_and_edges[:position]))
                                 for position, item in enumerate(items_and_edges) if isinstance(item, _ExpectedEdge)]
    starts = {id(edge.element): position for edge, position in edges_and_their_positions if edge.starts}
    ends = {id(edge.element): position for edge, position in edges_and_their_positions if not edge.starts}
    return tuple(_ExpectedNestedBlock(
        edge.element,
        _expected_start_before_the_marks_that_touch_the_block(items, starts[id(edge.element)], set(ends.values())),
        _expected_end_after_the_marks_and_signs_that_touch_the_block(
            items, ends[id(edge.element)], set(starts.values())))
        for edge, _ in edges_and_their_positions if edge.starts)


def _expected_start_before_the_marks_that_touch_the_block(items: List[_ExpectedItem], start: int,
                                                          ends: Set[int]) -> int:
    """Returns the position of the first opening mark added before the block with nothing but white space between, or
    the block's start where there's none, without crossing another block's end"""
    position, first = start, start
    while position > 0 and position not in ends and (_is_white_space(items[position - 1])
                                                     or _is_an_added_mark(items[position - 1], opens=True)):
        position -= 1
        first = position if _is_an_added_mark(items[position], opens=True) else first
    return first


def _expected_end_after_the_marks_and_signs_that_touch_the_block(items: List[_ExpectedItem], end: int,
                                                                 starts: Set[int]) -> int:
    """Returns the position after the last closing mark added after the block and the closing signs right after them,
    with only white space between, or the block's end where there's none, without crossing another block's start"""
    position, last = end, end
    while position < len(items) and position not in starts and (_is_white_space(items[position])
                                                                or _is_an_added_mark(items[position], opens=False)):
        last = position + 1 if _is_an_added_mark(items[position], opens=False) else last
        position += 1
    while position < len(items) and position not in starts and _is_a_closing_sign(items[position]):
        position += 1
        last = position
    return last


def _is_white_space(item: _ExpectedItemOrEdge) -> bool:
    return isinstance(item, str) and item.isspace()


def _is_a_closing_sign(item: _ExpectedItem) -> bool:
    return isinstance(item, str) and item in _CLOSING_SIGNS_SPACED_AFTER_AND_NOT_BEFORE


def _is_an_added_mark(item: _ExpectedItem, opens: bool) -> bool:
    return isinstance(item, _ExpectedAddedMark) and item.opens == opens


def _mark_places(blocks: List[_ExpectedBlock]) -> List[_MarkPlace]:
    return [_MarkPlace(block, position) for block, expected_block in enumerate(blocks)
            for position in _mark_positions(expected_block.items)]


def _mark_token_idxs(contents: List[dict]) -> List[int]:
    """The edition's marks are matched with these tokens, in order, because the configuration's answers use their
    indexes"""
    return [int(token['idx']) for token in contents if isinstance(token['word'], str)
            and len(token['word']) == 1 and token['word'] in _MARK_CHARACTERS]


# The walker's own, written again here because the checks read the edition by their own code
_EXPECTED_LOST_PASSAGE_IN_A_NAME = '[...]'


def _expected_block_texts(blocks: List[_ExpectedBlock],
                          mark_characters: Dict[_MarkPlace, str]) -> List[_ExpectedBlockText]:
    """Returns each block's text, and after it each verse or paragraph inside it, in reading order"""
    return [_ExpectedBlockText(element, _with_single_spaces_inside_and_none_around(''.join(
                _expected_item_text(item, _MarkPlace(block, position), mark_characters)
                for position, item in enumerate(expected_block.items[start:end], start=start))))
            for block, expected_block in enumerate(blocks)
            for element, start, end in ((expected_block.element, 0, len(expected_block.items)),
                                        *expected_block.nested_blocks)
            if element.tag != f'{_TEI}lg']


def _expected_item_text(item: _ExpectedItem, place: _MarkPlace, mark_characters: Dict[_MarkPlace, str]) -> str:
    if isinstance(item, _ExpectedLostPassage):
        return _EXPECTED_LOST_PASSAGE_IN_A_NAME
    if isinstance(item, (_ExpectedAddedMark, _ExpectedApostropheInAnotherLanguage)):
        return mark_characters[place]
    return mark_characters.get(place, item)


def _with_single_spaces_inside_and_none_around(text: str) -> str:
    return ' '.join(text.split())


def _positions_of_apostrophes_in_abbreviations(items: List[_ExpectedItem]) -> Set[int]:
    text = ''.join(item if isinstance(item, str) else ' ' for item in items)
    return {match.start() + offset for abbreviation in KNOWN_ABBREVIATIONS if "'" in abbreviation
            for match in re.finditer(rf"(?<!\w){re.escape(abbreviation)}\.".replace("'", "['’]"), text)
            for offset, character in enumerate(abbreviation) if character == "'"}


def _straight_apostrophes_of_abbreviations(blocks: List[_ExpectedBlock]) -> Dict[_MarkPlace, str]:
    return {_MarkPlace(block, position): "'" for block, expected_block in enumerate(blocks)
            for position in _positions_of_apostrophes_in_abbreviations(expected_block.items)}


def _mark_positions(items: List[_ExpectedItem]) -> List[int]:
    """Leaves out the apostrophe of an abbreviation such as M', which is in its token"""
    in_abbreviations = _positions_of_apostrophes_in_abbreviations(items)
    return [position for position, item in enumerate(items)
            if isinstance(item, (_ExpectedAddedMark, _ExpectedApostropheInAnotherLanguage))
            or isinstance(item, str) and item in _MARK_CHARACTERS and position not in in_abbreviations]


def _expected_mark_characters(blocks: List[_ExpectedBlock], mark_places: List[_MarkPlace],
                              mark_token_idxs: List[int], work: WorkConfiguration,
                              errors: List[str]) -> Dict[_MarkPlace, str]:
    """Returns each mark's character by its place: a printed one as it reads, and an added one in the work's pair, or
    the other pair inside a quotation"""
    readings = {place: _reading_of_printed_mark(blocks[place.block].items, place.position,
                                                work.unsettled_printed_marks.get(idx), idx, errors)
                for place, idx in zip(mark_places, mark_token_idxs)
                if isinstance(blocks[place.block].items[place.position], str)}
    openings: Dict[str, float] = defaultdict(float)
    for place in mark_places:
        item, reading = blocks[place.block].items[place.position], readings.get(place)
        if isinstance(item, _ExpectedAddedMark):
            pair_by_rend = item.pair_by_rend
            if item.opens and pair_by_rend is not None:
                openings[pair_by_rend] += 1
        elif isinstance(reading, _ExpectedQuotationMark) and item in ('"', "'"):
            openings[reading.pair] += 0.5
        elif isinstance(reading, _ExpectedQuotationMark) and item in ('“', '‘'):
            openings[reading.pair] += 1
    work_pair = max(openings, key=lambda pair: openings[pair]) if openings else 'double'
    found: Dict[_MarkPlace, str] = {}
    printed_double_marks_open = 0
    open_chain_pairs: List[str] = []
    unfollowed_pair_by_div_id: Dict[int | None, str] = {}
    for place, idx in zip(mark_places, mark_token_idxs):
        div_id, items = blocks[place.block].div_id, blocks[place.block].items
        item, reading = items[place.position], readings.get(place)
        if isinstance(item, _ExpectedAddedMark) and item.opens:
            inside = not open_chain_pairs and div_id in unfollowed_pair_by_div_id \
                and work.quotations_inside_printed_marks_by_idx_of_the_opening_mark.get(idx)
            holder = open_chain_pairs[-1] if open_chain_pairs \
                else unfollowed_pair_by_div_id[div_id] if inside \
                else 'double' if printed_double_marks_open else None
            open_chain_pairs.append(_INNER_MARK_PAIRS[holder] if holder is not None else work_pair)
            found[place] = _MARK_PAIRS[open_chain_pairs[-1]][0]
        elif isinstance(item, _ExpectedAddedMark):
            found[place] = _MARK_PAIRS[open_chain_pairs.pop()][1]
        else:
            found[place] = _MARK_PAIRS[reading.pair][0 if reading.opens else 1] \
                if isinstance(reading, _ExpectedQuotationMark) else "'"
        if item == '“':
            printed_double_marks_open += 1
        elif item == '”':
            printed_double_marks_open -= 1
        elif isinstance(reading, _ExpectedQuotationMark) and item in ('‘', '"', "'", '’') and \
                (item != '’' or not _character_at(items, place.position - 1).isalpha()):
            unfollowed_pair_by_div_id[div_id] = reading.pair
    return found


def _reading_of_printed_mark(items: List[_ExpectedItem], position: int, answer: UnsettledMark | None, idx: int,
                             errors: List[str]) -> _ExpectedReading:
    item = items[position]
    before, after = _character_at(items, position - 1), _character_at(items, position + 1)
    letters_before = ''.join(cast(str, character) for character in
                             itertools.takewhile(lambda character: isinstance(character, str) and
                                                 re.fullmatch(r'\w', character) is not None,
                                                 reversed(items[:position])))
    is_contraction_apostrophe = item in ("'", '’') and letters_before != '' and letters_before.isalpha() and \
        after == 's' and not _character_at(items, position + 2).isalnum()
    spaced_before = before == '' or before.isspace()
    opens = spaced_before and after.isalpha()
    closes = not spaced_before and (after == '' or not after.isalnum()) and (item == '"' or not before.isalpha())
    pair = 'double' if item == '"' else 'single'
    reading: _ExpectedReading
    if item in ('“', '”', '‘'):
        reading = {'“': _ExpectedQuotationMark('double', True), '”': _ExpectedQuotationMark('double', False),
                   '‘': _ExpectedQuotationMark('single', True)}[cast(str, item)]
    elif is_contraction_apostrophe:
        reading = _ExpectedApostrophe()
    elif opens or closes:
        reading = _ExpectedQuotationMark(pair, opens)
    elif answer is None:
        errors.append(f"The {item} at idx {idx} has no answer in unsettled_printed_marks.")
        reading = _ExpectedApostrophe()
    elif answer == UnsettledMark.APOSTROPHE:
        reading = _ExpectedApostrophe()
    else:
        reading = _ExpectedQuotationMark(pair, answer == UnsettledMark.OPENS)
    return reading


def _character_at(items: Sequence[_ExpectedItemOrEdge], position: int) -> str:
    """Returns '“' for an added mark, which is punctuation, and '' for a lost passage or past an edge"""
    item = items[position] if 0 <= position < len(items) else None
    return item if isinstance(item, str) else item.character if isinstance(item, _ExpectedApostropheInAnotherLanguage) \
        else '“' if isinstance(item, _ExpectedAddedMark) else ''


def validate_gap_tags(errors, xml_string, subdivisions, contents, supp_entries):
    gap_tags = _gaps_outside_notes_and_datelines(ET.fromstring(xml_string))
    gap_indices = [content['idx'] for content in contents if pd.isnull(content['word'])]

    if len(gap_tags) != len(gap_indices):
        errors.append("Mismatch between the number of <gap> tags and the number of empty content entries.")

    for idx in gap_indices:
        ranges_holding_the_gap = sorted(
            ((sub['fromIndex'], sub['toIndex']) for sub in subdivisions
             if sub['typ'] in ('VERS', 'PARA') and sub['fromIndex'] <= idx <= sub['toIndex']),
            key=lambda each: each[1] - each[0])
        if not ranges_holding_the_gap:
            errors.append(f"Expected exactly one subdivision entry for gap tag at idx {idx}, found 0")
        elif any(not (outer[0] <= inner[0] and inner[1] <= outer[1])
                 for inner, outer in itertools.pairwise(ranges_holding_the_gap)):
            errors.append(f"The verses and paragraphs around the gap tag at idx {idx} overlap without one holding the "
                          f"other.")

    for idx in gap_indices:
        matching_supp_entries = [entry for entry in supp_entries if entry['fromIndex'] == idx and
                                 entry['toIndex'] == idx and
                                 entry['typ'] == 'GAP']
        if len(matching_supp_entries) != 1:
            errors.append(
                f"Expected exactly one supplementary entry for gap tag at idx {idx}, "
                f"found {len(matching_supp_entries)}")


_BLOCK_TYPES_BY_TAG = {f'{_TEI}l': 'VERS', f'{_TEI}p': 'PARA', f'{_TEI}head': 'TITL', f'{_TEI}speaker': 'TITL',
                       f'{_TEI}seg': 'TITL', f'{_TEI}stage': 'TITL', f'{_TEI}label': 'TITL'}


def validate_blocks(errors, xml_string, subdivisions, contents, work: WorkConfiguration):
    blocks = _expected_blocks(ET.fromstring(xml_string))
    mark_places = _mark_places(blocks)
    mark_token_idxs = _mark_token_idxs(contents)
    if len(mark_places) != len(mark_token_idxs):
        errors.append(f"The edition's text has {len(mark_places)} quotation marks and apostrophes, and the "
                      f"contents {len(mark_token_idxs)}.")
        return  # A block's text needs each of its marks matched with its token
    block_texts = _expected_block_texts(blocks, {
        **_expected_mark_characters(blocks, mark_places, mark_token_idxs, work, errors),
        **_straight_apostrophes_of_abbreviations(blocks)})
    rows = [subdivision for subdivision in subdivisions if subdivision['typ'] in _BLOCK_TYPES_BY_TAG.values()]
    subdivisions_by_node = {subdivision['node']: subdivision for subdivision in subdivisions}
    in_the_edition = [(_expected_type(block_text.element), block_text.text) for block_text in block_texts]
    in_the_subdivisions = [(row['typ'], _edition_text_as_the_subdivisions_keep_it(row, subdivisions_by_node))
                           for row in rows]
    first_that_differs = next(
        (position for position, (type_and_text_in_the_edition, type_and_text_in_the_subdivisions) in
         enumerate(itertools.zip_longest(in_the_edition, in_the_subdivisions))
         if type_and_text_in_the_edition != type_and_text_in_the_subdivisions), None)
    if first_that_differs is not None:
        described_block = _described_block(block_texts[first_that_differs]) \
            if first_that_differs < len(block_texts) else "no more"
        described_row = _described_row(rows[first_that_differs], subdivisions_by_node, contents) \
            if first_that_differs < len(rows) else "no more"
        errors.append("The edition's verses, paragraphs, titles and speakers differ from the subdivisions'. The first "
                      f"that differs: the edition has {described_block}, and the subdivisions have {described_row}.")


def _expected_type(element: ET.Element) -> str:
    """A quote that is a block is a paragraph: one of text straight in a division, or an indented one in a paragraph.
    A section's <seg> holds its section's paragraph, and a greeting's is a title"""
    return 'PARA' if element.tag in _INDENTED_TAGS or _is_a_section_segment(element) \
        else _BLOCK_TYPES_BY_TAG[element.tag]


def _edition_text_as_the_subdivisions_keep_it(row: dict, subdivisions_by_node: Dict[str, dict]) -> str:
    """A title's own name is spelled like its tokens, so the edition's spelling is in the name of the division that it
    heads"""
    return subdivisions_by_node[row['parent']]['name'] if row['typ'] == 'TITL' else row['name']


def _described_block(block_text: _ExpectedBlockText) -> str:
    return f"the <{block_text.element.tag.removeprefix(_TEI)}> {block_text.text!r}"


def _described_row(row: dict, subdivisions_by_node: Dict[str, dict], contents: List[dict]) -> str:
    kept_text = _edition_text_as_the_subdivisions_keep_it(row, subdivisions_by_node)
    type_and_text = f"TITL of the division named {kept_text!r}" if row['typ'] == 'TITL' \
        else f"{row['typ']} {kept_text!r}"
    return f"the {type_and_text} at {contents[row['fromIndex']]['sourceReference']} (idx {row['fromIndex']})"


def check_proper_noun_states(errors, work_contents_df):
    """Every word must have a properNounState, which its case and position give it even without an analysis, every
    abbreviation its expansion's, every numeral 0, and punctuation, editorial marks and other tokens none."""
    words = work_contents_df[work_contents_df['tokenType'] == int(TokenType.WORD)]
    unknown = words[words['properNounState'].isnull()]
    if not unknown.empty:
        errors.append(f"Found {len(unknown)} words without a properNounState: "
                      + ', '.join(f"'{word}' at index {idx}" for word, idx in zip(unknown['word'], unknown['idx'])))

    abbreviations_with_an_expansion = work_contents_df[
        (work_contents_df['tokenType'] == int(TokenType.ABBREVIATION)) & work_contents_df['expansion'].notna()]
    states_of_the_expansions = abbreviations_with_an_expansion['expansion'].map(
        lambda expansion: int(_proper_noun_state_by_the_expansion_s_first_letter(expansion)))
    wrong = abbreviations_with_an_expansion[abbreviations_with_an_expansion['properNounState'].ne(
        states_of_the_expansions).fillna(True).astype(bool)]
    if not wrong.empty:
        errors.append(f"Found {len(wrong)} abbreviations without their expansion's properNounState: "
                      + ', '.join(f"'{word}' at index {idx} needs {state}" for word, idx, state in zip(
                          wrong['word'], wrong['idx'], states_of_the_expansions[wrong.index])))

    numerals = work_contents_df[work_contents_df['tokenType'] == int(TokenType.NUMERAL)]
    wrong = numerals[numerals['properNounState'].ne(int(ProperNounState.NO)).fillna(True).astype(bool)]
    if not wrong.empty:
        errors.append(f"Found {len(wrong)} numerals whose properNounState isn't {int(ProperNounState.NO)}: "
                      + ', '.join(f"'{word}' at index {idx}" for word, idx in zip(wrong['word'], wrong['idx'])))

    non_words = work_contents_df[work_contents_df['tokenType'] > 3]
    bad = non_words[non_words['properNounState'].notnull()]
    if not bad.empty:
        errors.append(
            f"Found {len(bad)} non-word tokens with a properNounState that should be NULL."
        )


def check_macronization_coverage(errors, work_contents_df, work_macronizations_df, unambiguous_macronizations_df):
    """
    Checks that every word has a valid macronization source.
    - A word in both tables isn't an error: like in the reader, an occurrence's own macronization comes before the
      stable one, such as a capitalized I's before a numeral I's.
    - Cross-case overlaps (e.g. 'aliis' stable vs 'Aliis' work-specific) are
      expected for state-2 words and logged as warnings, not errors.
    - Every word token must have its own macronization, or a stable one under the key that the reader looks it up by,
      which depends on its properNounState. The reader shows other tokens as printed when they have neither.
    - The rest of a word divided between two verses has no such key, so it must have its own.
    """
    # 1. Check for word types appearing in both tables.
    stable_word_forms = set(unambiguous_macronizations_df['word'])

    if not work_macronizations_df.empty:
        work_specific_merged = pd.merge(work_macronizations_df, work_contents_df, on='idx') # no workId is safe, each script is for 1 work only
        work_specific_forms = set(work_specific_merged['word'])

        # Cross-case overlaps are expected (e.g. lowercase in stable, capitalized in work-specific).
        stable_types_lower = {w.lower() for w in stable_word_forms}
        work_specific_types_lower = {w.lower() for w in work_specific_forms}
        cross_case_overlaps = stable_types_lower.intersection(work_specific_types_lower)

        if cross_case_overlaps:
            stable_macron_by_lower = {
                w.lower(): m for w, m in
                zip(unambiguous_macronizations_df['word'], unambiguous_macronizations_df['macronizedWord'])
            }
            work_macron_by_lower: Dict[str, Set[str]] = {}
            for w, m in zip(work_specific_merged['word'], work_specific_merged['macronizedWord']):
                work_macron_by_lower.setdefault(w.lower(), set()).add(m)

            genuinely_ambiguous, case_only = set(), set()
            for w in cross_case_overlaps:
                stable_norm = strip_macrons(stable_macron_by_lower.get(w, '')).lower()
                work_norms = {strip_macrons(m).lower() for m in work_macron_by_lower.get(w, set())}
                if work_norms and work_norms == {stable_norm}:
                    case_only.add(w)
                else:
                    genuinely_ambiguous.add(w)

            if genuinely_ambiguous:
                logging.warning(
                    "Found %s word types with different macrons depending on case "
                    "(expected for proper-noun ambiguity). Examples: %s",
                    len(genuinely_ambiguous), ', '.join(sorted(genuinely_ambiguous)[:50])
                )
            if case_only:
                logging.warning(
                    "Found %s word types stored under both cases with IDENTICAL macrons"
                    "because of potential stylisic capitalization. Examples: %s",
                    len(case_only), ', '.join(sorted(case_only)[:50])
                )

    # 2. Check that every individual word INSTANCE is covered.
    work_specific_indices = set(work_macronizations_df['idx'])
    missing_instances = []

    is_word = work_contents_df['tokenType'] == int(TokenType.WORD)
    is_the_rest_of_a_divided_word = (work_contents_df['tokenType'] == int(TokenType.OTHER)) \
        & (work_contents_df['word'].shift(1) == '-') & is_word.shift(2, fill_value=False) \
        & work_contents_df['expansion'].shift(2).notna()

    words = work_contents_df[is_word | is_the_rest_of_a_divided_word]
    for idx, word, token_type, state in zip(words['idx'], words['word'], words['tokenType'],
                                            words['properNounState']):
        proper_noun_state = None if pd.isna(state) else int(state)

        is_in_stable_table = lookup_key(word, token_type, proper_noun_state, stable_word_forms) is not None
        is_in_work_specific_table = idx in work_specific_indices

        if not is_in_stable_table and not is_in_work_specific_table:
            missing_instances.append(f"'{word}' (idx {idx})")

    if missing_instances:
        error_msg = (
            f"Found {len(missing_instances)} words missing a macronization entry entirely. "
            f"Examples: {', '.join(missing_instances[:50])}"
        )
        errors.append(error_msg)



def check_masks_within_their_words(errors, work_macronizations_df):
    """Every bit of an uncertainty mask must be a letter of its word: bit N is the Nth letter, so a bit past the last
    one marks none, and the letter that is uncertain looks certain."""
    past = [(word, idx, mask) for idx, word, mask in zip(work_macronizations_df['idx'],
                                                         work_macronizations_df['macronizedWord'],
                                                         work_macronizations_df['uncertaintyBitMask'])
            if int(mask) >> len(word) != 0]
    if past:
        errors.append(f"Found {len(past)} macronizations with an uncertain bit past their word's letters: "
                      + ', '.join(f"'{word}' at index {idx}, mask {mask}" for word, idx, mask in past))


_LETTERS_THAT_CAN_CARRY_THE_ICTUS = 'aeiouyAEIOUY'


def check_ictus_marks_on_vowels(errors, work_contents_df):
    """Every bit of an ictusBitMask must be a vowel of its word: bit N is the Nth letter, so a bit past the last one
    marks none, and the ictus falls on a vowel, never on a consonant, j and v included."""
    marked = work_contents_df[work_contents_df['ictusBitMask'] != 0]
    wrong = [(word, idx, mask) for idx, word, mask in zip(marked['idx'], marked['word'], marked['ictusBitMask'])
             if int(mask) >> len(word) != 0
             or any(int(mask) >> position & 1 and letter not in _LETTERS_THAT_CAN_CARRY_THE_ICTUS
                    for position, letter in enumerate(word))]
    if wrong:
        errors.append(f"Found {len(wrong)} words with an ictus on a letter that isn't one of their vowels: "
                      + ', '.join(f"'{word}' at index {idx}, mask {mask}" for word, idx, mask in wrong))


def check_expansion_completeness(errors, work_contents_df):
    """Every abbreviation/numeral token must have a supplied expansion."""
    needs_expansion = work_contents_df[
        work_contents_df['tokenType'].isin([int(TokenType.ABBREVIATION), int(TokenType.NUMERAL)])
    ]
    missing = needs_expansion[needs_expansion['expansion'].isnull() | (needs_expansion['expansion'] == '')]
    if not missing.empty:
        examples = missing.head(50).apply(lambda row: f"'{row['word']}' at idx {row['idx']}", axis=1).tolist()
        errors.append(
            f"Found {len(missing)} abbreviation/numeral tokens missing an 'expansion'. "
            f"Add them to the work configuration's expansions: {', '.join(examples)}"
        )


class _SpellingsByMorpheus(NamedTuple):
    spellings: Set[str]
    has_the_other_letter_of_a_pair_told_apart: bool


def _spellings_by_morpheus(word: str, enclitic: str | None, convention: LetterConvention) -> _SpellingsByMorpheus:
    surfaces = morpheus_surfaces(word, convention)
    hosts = [word] if enclitic is None else [word, word[:-len(enclitic)]]
    return _SpellingsByMorpheus(
        token_spellings_of(word, enclitic, surfaces, convention),
        any(differs_in_told_apart_letters(host, surface, convention) for host in hosts for surface in surfaces))


def check_letters_against_morpheus(errors, work_contents_df, convention: LetterConvention):
    """Checks that every word has Morpheus's letter where the edition prints one letter for two.
    Logs for review the words that Morpheus also spells with the other letter of a pair that the edition tells apart,
    and the words that no analysis spells with the same letters.
    A word with a letter that the source didn't print, such as jam, is a new query to Morpheus."""
    words = work_contents_df[work_contents_df['tokenType'] == int(TokenType.WORD)]
    _ask_morpheus_at_once_for_the_readings_of(words['word'])
    words_and_enclitics: List[Tuple[str, str | None]] = [
        (word, enclitic if isinstance(enclitic, str) else None)
        for word, enclitic in zip(words['word'], words['enclitic'])]
    spellings_by_word_and_enclitic = {
        (word, enclitic): _spellings_by_morpheus(word, enclitic, convention)
        for word, enclitic in dict.fromkeys(words_and_enclitics)}
    not_respelled, told_apart, unresolved = [], [], []
    for idx, (word, enclitic) in zip(words['idx'], words_and_enclitics):
        by_morpheus = spellings_by_word_and_enclitic[word, enclitic]
        spellings = by_morpheus.spellings
        if len(spellings) == 1 and word not in spellings:
            not_respelled.append(f"'{word}' (idx {idx}) as '{next(iter(spellings))}'")
        elif len(spellings) != 1:
            unresolved.append(f"'{word}' (idx {idx})" + (f" as {sorted(spellings)}" if spellings else ""))
        if by_morpheus.has_the_other_letter_of_a_pair_told_apart:
            told_apart.append(f"'{word}' (idx {idx})")

    if not_respelled:
        errors.append(f"Found {len(not_respelled)} words that Morpheus spells with other letters where the edition "
                      f"prints one for two. Examples: {', '.join(not_respelled[:50])}")
    if told_apart:
        logging.warning("Found %s words that Morpheus also spells with the other letter of a pair the edition tells "
                        "apart, which is expected where the edition printed that letter: %s", len(told_apart),
                        ', '.join(told_apart))
    if unresolved:
        logging.warning("Found %s words that keep the edition's letters because no analysis spells them with their "
                        "other letters, or analyses spell them in more than one way: %s",
                        len(unresolved), ', '.join(unresolved))


def check_sentence_and_word_idx(errors, work_contents_df):
    """sentenceIdx: sequential unique ints from 0 per workId.
    wordIdx: sequential unique ints from 0 per (workId, sentenceIdx), tokenType<=3 only;
    must be null everywhere else."""
    check_seq_unique_ints_from_0(
        errors, work_contents_df.drop_duplicates(['workId', 'sentenceIdx']),
        'sentence indices', 'sentenceIdx', ['workId']
    )
    word_rows = work_contents_df[work_contents_df['tokenType'] <= 3]
    check_seq_unique_ints_from_0(errors, word_rows, 'word indices', 'wordIdx', ['workId', 'sentenceIdx'])
    non_word_rows = work_contents_df[work_contents_df['tokenType'] > 3]
    bad = non_word_rows[non_word_rows['wordIdx'].notnull()]
    if not bad.empty:
        errors.append(f"Found {len(bad)} punctuation/editorial tokens with a non-null wordIdx.")
