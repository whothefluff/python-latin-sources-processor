"""Reads the Roman days in a work's tokens, and gives each day the month and the day that the Roman calendars of the
Republic and of Julius give it"""
import itertools
from collections import defaultdict
from typing import Collection, Dict, FrozenSet, Iterator, List, NamedTuple, Sequence, Set, Tuple, cast

from latin_numerals import Kind, forms_of

from scripts.common.macrons import strip_macrons
from scripts.library.util.abbreviations import DATE_WORDS
from scripts.library.util.token_classification import TokenType

_KALENDS = 'kalends'
_NONES = 'nones'
_IDES = 'ides'
_INTERCALARY_MONTH = 13

MonthNumberByTokenIdx = Dict[int, int]
MonthAndDay = Tuple[int, int]
DaysOfAPhrase = Tuple[MonthAndDay, ...]
_FixedDayOrNoneForAMovableFestival = MonthAndDay | None


def folded(text: str) -> str:
    """Returns the text in small letters, without macrons, with i for j and u for v"""
    return strip_macrons(text).lower().replace('j', 'i').replace('v', 'u')


_FIRST_DECLENSION_S_PLURAL_ENDINGS = ('ae', 'arum', 'is', 'as')
_THIRD_DECLENSION_S_FEMININE_PLURAL_ENDINGS = ('es', 'ium', 'ibus', 'is')
_FOURTH_DECLENSION_S_PLURAL_ENDINGS = ('us', 'uum', 'ibus')

_REFERENCES_BY_FORM: Dict[str, str] = {
    folded(stem + ending): reference
    for stems, endings, reference in ((('kalend', 'calend'), _FIRST_DECLENSION_S_PLURAL_ENDINGS, _KALENDS),
                                      (('non',), _FIRST_DECLENSION_S_PLURAL_ENDINGS, _NONES),
                                      (('id',), _FOURTH_DECLENSION_S_PLURAL_ENDINGS, _IDES))
    for stem in stems for ending in endings}
_FORMS_OF_THE_NONES_THAT_COULD_BE_THE_ORDINAL: FrozenSet[str] = frozenset(
    form for form, reference in _REFERENCES_BY_FORM.items() if reference == _NONES)

_MONTHS_BY_STEM_OF_THE_FIRST_AND_SECOND_DECLENSIONS = {
    'ianuari': 1, 'februari': 2, 'marti': 3, 'mai': 5, 'iuni': 6, 'iuli': 7, 'august': 8,
    'intercalari': _INTERCALARY_MONTH}
_MONTHS_BY_STEM_OF_THE_THIRD_DECLENSION = {
    'april': 4, 'quinctil': 7, 'quintil': 7, 'sextil': 8, 'septembr': 9, 'octobr': 10, 'novembr': 11, 'decembr': 12,
    'intercalar': _INTERCALARY_MONTH}
_MONTHS_BY_FEMININE_PLURAL: Dict[str, int] = {
    # Kalendae, Nonae and Idus are all feminine plural
    **{folded(stem + ending): month for stem, month in _MONTHS_BY_STEM_OF_THE_FIRST_AND_SECOND_DECLENSIONS.items()
       for ending in _FIRST_DECLENSION_S_PLURAL_ENDINGS},
    # The -iīs of a month in -ius contracted, Cicero's Nonis Mais and Nonis Iunis
    **{folded(stem[:-1] + 'is'): month for stem, month in _MONTHS_BY_STEM_OF_THE_FIRST_AND_SECOND_DECLENSIONS.items()
       if stem.endswith('i')},
    **{folded(stem + ending): month for stem, month in _MONTHS_BY_STEM_OF_THE_THIRD_DECLENSION.items()
       for ending in _THIRD_DECLENSION_S_FEMININE_PLURAL_ENDINGS}}
_MONTHS_BY_FORM_FOR_LINKS: Dict[str, int] = {
    **_MONTHS_BY_FEMININE_PLURAL,
    # A singular agrees with mensis, there or implied (Idibus Augusti mensis, Nonis Decembri)
    **{folded(stem + ending): month for stem, month in _MONTHS_BY_STEM_OF_THE_FIRST_AND_SECOND_DECLENSIONS.items()
       for ending in ('us', 'i', 'o', 'um')},
    **{folded(stem): month for stem, month in _MONTHS_BY_STEM_OF_THE_FIRST_AND_SECOND_DECLENSIONS.items()
       if stem.endswith('i')},
    **{folded(stem + ending): month for stem, month in _MONTHS_BY_STEM_OF_THE_THIRD_DECLENSION.items()
       for ending in ('i', 'em', 'e')},
    **{folded(stem[:-1] + 'er'): month for stem, month in _MONTHS_BY_STEM_OF_THE_THIRD_DECLENSION.items()
       if stem.endswith('br')}}
_COMMODUS_S_MONTHS_BY_FEMININE_PLURAL: Dict[str, int] = {
    # Cassius Dio's order (73.15), by the Historia Augusta's own Octobrium, quas Herculeas postea nominavit (Commodus
    # 11.13), against its list at 11.8. No date of the text has any of the other five names.
    folded(stem + ending): month for stem, month in (
        ('invict', 2), ('pi', 4), ('aeli', 6), ('commodi', 8), ('hercule', 10), ('roman', 11), ('exsuperatori', 12))
    for ending in _FIRST_DECLENSION_S_PLURAL_ENDINGS}


class _Festival(NamedTuple):
    reference: str
    day: _FixedDayOrNoneForAMovableFestival


_TERMINALIA = _Festival('terminalia', (2, 23))
_QUINQUATRUS = _Festival('quinquatrus', (3, 19))
_PARILIA = _Festival('parilia', (4, 21))
_COMPITALIA = _Festival('compitalia', None)
_LUDI_APOLLINARES = _Festival('ludi apollinares', None)
_FESTIVALS_BY_ACCUSATIVE: Dict[Tuple[str, ...], _Festival] = {
    ('terminalia',): _TERMINALIA, ('quinquatrus',): _QUINQUATRUS, ('quinquatria',): _QUINQUATRUS,
    ('parilia',): _PARILIA, ('compitalia',): _COMPITALIA,
    ('ludos', 'apollinares'): _LUDI_APOLLINARES, ('ludos', 'apollinaris'): _LUDI_APOLLINARES}
_FESTIVALS_BY_REFERENCE: Dict[str, _Festival] = {festival.reference: festival
                                                for festival in _FESTIVALS_BY_ACCUSATIVE.values()}

# 14 January is a. d. XIX Kal. Febr. in a Julian year
_LONGEST_COUNT_OF_A_ROMAN_DAY = 19
_PRIDIE_AS_A_COUNT = 2
_ORDINALS_BY_WORDS: Dict[Tuple[str, ...], int] = {
    tuple(folded(form).split()): value for value in range(2, _LONGEST_COUNT_OF_A_ROMAN_DAY + 1)
    for form in forms_of(value, Kind.ORDINAL)}
_CONJUNCTIONS_OF_A_COMPOUND_ORDINAL = ('et', 'atque', 'ac')
# Ovid's tertia Nonis counts days. His tertius Idus means the third dawn after the Ides.
# Martial's septimas Kalendas counts seven months.
_ENDINGS_OF_A_COUNT_WITHOUT_ANTE_DIEM = ('um', 'o', 'a')
_ENDINGS_OF_THE_GENITIVE_PLURAL = ('arum', 'orum')
_ORDINALS_BY_WORDS_OF_A_COUNT_WITHOUT_ANTE_DIEM: Dict[Tuple[str, ...], int] = {
    words: value for words, value in _ORDINALS_BY_WORDS.items()
    # Secundum is a preposition here. The day before a reference is prīdiē.
    if value >= 3 and all(word in _CONJUNCTIONS_OF_A_COMPOUND_ORDINAL
                          # Accusative, ablative or feminine with a day understood, except genitives such as Nonarum
                          or word.endswith(_ENDINGS_OF_A_COUNT_WITHOUT_ANTE_DIEM)
                          and not word.endswith(_ENDINGS_OF_THE_GENITIVE_PLURAL) for word in words)}
_MOST_WORDS_OF_AN_ORDINAL_OR_A_FESTIVAL = max(len(words)
                                              for words in list(_ORDINALS_BY_WORDS) + list(_FESTIVALS_BY_ACCUSATIVE))

_FORMS_OF_THE_DAY_WORDS_AND_THE_MONTHS_AFTER_A_COUNT: FrozenSet[str] = frozenset(
    # The accusative and the genitive, Livy's idus Novembres and Ammianus's iduum Novembrium
    form for form in (*_REFERENCES_BY_FORM, *_MONTHS_BY_FEMININE_PLURAL) if form.endswith(('as', 'es', 'us', 'um')))
_FORMS_OF_THE_WORDS_OF_A_DAY: FrozenSet[str] = frozenset(('ante', 'diem', 'pridie', 'postridie')) \
    | frozenset(_REFERENCES_BY_FORM) | frozenset(_MONTHS_BY_FORM_FOR_LINKS)
_ITEMS_TO_CHECK_FOR_A_BROKEN_REFERENCE_AFTER_A_COUNT = 2
_WORDS_THAT_MAKE_A_COUNT_ONE_OF_DAYS = ('diem', 'pridie', 'postridie')
_WORDS_OF_AN_APPROXIMATE_DAY = ('circiter', 'circa')
_WORDS_INSIDE_A_DAY = tuple(folded(word) for word in (
    'vero', 'autem', 'quoque', 'tum', 'iam', 'usque', 'mensis', 'redeunt',
    'illae', 'illarum', 'illis', 'illas', 'ipsae', 'ipsarum', 'ipsis', 'ipsas',
    'eaedem', 'earundem', 'eisdem', 'iisdem', 'isdem', 'easdem'))
_CONJUNCTIONS_OF_ALTERNATIVE_COUNTS = tuple(folded(word) for word in ('vel', 'aut'))
_WORDS_BETWEEN_REFERENCES = tuple(folded(word) for word in ('et', 'ac', 'atque', 'vel', 'aut'))


class DayToken(NamedTuple):
    """A token of a work, with what the reading of a day takes from it"""
    idx: int
    word: str | None
    token_type: int
    expansion: str | None
    numeral_value: int | None
    sentence_idx: int
    enclitic: str | None


class Span(NamedTuple):
    first_idx: int
    last_idx: int


class Day(NamedTuple):
    """The words of one or more days that share their reference, the Kalends, the Nones, the Ides or a festival: each
    day's offset from it, 0 for the day itself, -1 for prīdiē, +1 for postrīdiē and 1 - n for a count of n"""
    span: Span
    offsets: Tuple[int, ...]
    offsets_are_alternatives: bool
    count_could_belong_to_other_words: bool
    reference: str
    reference_month: int | None
    is_approximate: bool
    could_be_the_ordinal_nonus: bool


class CountWithoutAReferenceDay(NamedTuple):
    """An abbreviated ante diem and its counts, with no reference day after them: a. d. vii Actium"""
    span: Span
    offsets: Tuple[int, ...]


class WordsLeftOutOfADay(NamedTuple):
    """Words right before a day that read as a part of it, outside the day's own words"""
    words: Span
    day: Span


class ReadDays(NamedTuple):
    days: Tuple[Day, ...]
    counts_without_a_reference_day: Tuple[CountWithoutAReferenceDay, ...]
    words_left_out_of_a_day: Tuple[WordsLeftOutOfADay, ...]
    abbreviations_with_invalid_day_forms: Tuple[DayToken, ...]
    counts_before_a_broken_reference: Tuple[Span, ...]


class _Item(NamedTuple):
    """A word, an abbreviation or a numeral with the period that belongs to it, or anything else, part of no day"""
    span: Span
    sentence_idx: int
    is_punctuation: bool
    word: str | None
    expansion: str | None
    numeral_value: int | None


def read_days(tokens: Sequence[DayToken]) -> ReadDays:
    """Returns the days in the tokens, and what stops their reading"""
    items = _items_of(tokens)
    days: List[Day] = []
    counts_without_a_reference_day: List[CountWithoutAReferenceDay] = []
    words_left_out: List[WordsLeftOutOfADay] = []
    counts_before_a_broken_reference: List[Span] = []
    last_read_day: _ReadDay | None = None
    position = 0
    while position < len(items):
        reading = _reading_at(items, position)
        if isinstance(reading, _ReadDay):
            words_left_out.extend(_words_left_out_before(items, position, reading.day))
            day = _with_the_count_of(last_read_day.day, reading.day) \
                if last_read_day is not None and _shares_the_count_of(last_read_day, items, position) else reading.day
            days.append(day)
            last_read_day = reading._replace(day=day)
            position = reading.end
        elif isinstance(reading, _ReadCountWithoutAReferenceDay):
            counts_without_a_reference_day.append(reading.count_without_a_reference_day)
            position = reading.end
        elif isinstance(reading, _ReadCountBeforeABrokenReference):
            counts_before_a_broken_reference.append(reading.span)
            position = reading.end
        else:
            position += 1
    return ReadDays(tuple(days), tuple(counts_without_a_reference_day), tuple(words_left_out),
                    tuple(token for token in tokens if _has_an_invalid_day_form_in_the_expansion(token)),
                    tuple(counts_before_a_broken_reference))


def _items_of(tokens: Sequence[DayToken]) -> List[_Item]:
    items: List[_Item] = []
    position = 0
    while position < len(tokens):
        token = tokens[position]
        with_its_period = _includes_the_following_period(tokens, position)
        last = tokens[position + 1] if with_its_period else token
        items.append(_Item(
            Span(token.idx, last.idx), token.sentence_idx, token.token_type == TokenType.PUNCTUATION,
            _folded_word(token), _folded_expansion_of_an_abbreviation(token), token.numeral_value))
        position += 2 if with_its_period else 1
    return items


def months_by_token_idx(tokens: Sequence[DayToken]) -> MonthNumberByTokenIdx:
    """Returns the month of each token that names one, a name in a month's form among them (Augustus)"""
    forms_by_idx = {token.idx: _folded_word(token) or _folded_expansion_of_an_abbreviation(token) or ''
                    for token in tokens}
    return {idx: _MONTHS_BY_FORM_FOR_LINKS[form] for idx, form in forms_by_idx.items()
            if form in _MONTHS_BY_FORM_FOR_LINKS}


def commodus_s_months_by_token_idx(tokens: Sequence[DayToken]) -> MonthNumberByTokenIdx:
    """Returns the month of each token in the form of a month of Commodus's, an ordinary word in most texts (Romanas)"""
    words_by_idx = {token.idx: _folded_word(token) or '' for token in tokens}
    return {idx: _COMMODUS_S_MONTHS_BY_FEMININE_PLURAL[word] for idx, word in words_by_idx.items()
            if word in _COMMODUS_S_MONTHS_BY_FEMININE_PLURAL}


def _folded_word(token: DayToken) -> str | None:
    return folded(_host_of(token)) if token.token_type == TokenType.WORD and token.word else None


def _folded_expansion_of_an_abbreviation(token: DayToken) -> str | None:
    expansion = token.expansion
    return folded(expansion) if token.token_type == TokenType.ABBREVIATION and expansion else None


def _host_of(token: DayToken) -> str:
    """Returns the word without the enclitic that Morpheus splits off it: Idus of Suetonius's Idusque"""
    word = cast(str, token.word)
    enclitic = token.enclitic
    return word[:len(word) - len(enclitic)] if enclitic else word


def _includes_the_following_period(tokens: Sequence[DayToken], position: int) -> bool:
    """Returns whether the token after a token is its period: an abbreviation's always, and a numeral's where its
    sentence goes on after it"""
    period = tokens[position + 1] if position + 1 < len(tokens) else None
    after_the_period = tokens[position + 2] if position + 2 < len(tokens) else None
    return period is not None and period.word == '.' and (
        tokens[position].token_type == TokenType.ABBREVIATION
        or tokens[position].token_type == TokenType.NUMERAL and after_the_period is not None
        and after_the_period.sentence_idx == period.sentence_idx)


class _ReadDay(NamedTuple):
    day: Day
    end: int


class _ReadCountWithoutAReferenceDay(NamedTuple):
    count_without_a_reference_day: CountWithoutAReferenceDay
    end: int


class _ReadCountBeforeABrokenReference(NamedTuple):
    span: Span
    end: int


class _MonthAfter(NamedTuple):
    month: int
    end: int


class _Counts(NamedTuple):
    offsets: Tuple[int, ...]
    end: int
    are_alternatives: bool = False
    could_belong_to_other_words: bool = False
    month_before_ante: int | None = None


def _reading_at(items: Sequence[_Item], start: int) -> _ReadDay | _ReadCountWithoutAReferenceDay \
        | _ReadCountBeforeABrokenReference | None:
    """Returns the longest reading that starts at the item: a day, a count before a day's word that no rule reads with
    it, or an abbreviated ante diem and its counts without a reference day; or None"""
    sentence_idx = items[start].sentence_idx
    counts = _counts_at(items, start, sentence_idx)
    end_of_the_counts = start if counts is None else counts.end
    are_counts_of_days = any(
        _word_or_expansion_at(items, position, sentence_idx) in _WORDS_THAT_MAKE_A_COUNT_ONE_OF_DAYS
        for position in range(start, end_of_the_counts))
    # Without diem, prīdiē or postrīdiē the count can be of something else: consul tertium iam Kalendis Ianuariis
    words_before_the_reference = () if counts is None else \
        _WORDS_OF_AN_APPROXIMATE_DAY + (_WORDS_INSIDE_A_DAY if are_counts_of_days else ())
    after_the_counts = _position_after_any_of(words_before_the_reference, items, end_of_the_counts, sentence_idx)
    month_right_before = _month_at(items, after_the_counts, sentence_idx)
    reference = _reference_at(items, after_the_counts + (0 if month_right_before is None else 1), sentence_idx,
                              counts is not None)
    month_before = counts.month_before_ante if counts is not None and month_right_before is None else month_right_before
    if reference is not None:
        return _reading_of_a_day(items, start, counts, reference, month_before)
    if counts is None or not are_counts_of_days:
        return None
    end_of_a_broken_reference = _end_of_a_broken_reference_at(items, after_the_counts, sentence_idx)
    if end_of_a_broken_reference is not None:
        return _ReadCountBeforeABrokenReference(
            Span(items[start].span.first_idx, items[end_of_a_broken_reference - 1].span.last_idx),
            end_of_a_broken_reference)
    return _ReadCountWithoutAReferenceDay(CountWithoutAReferenceDay(
        Span(items[start].span.first_idx, items[counts.end - 1].span.last_idx), counts.offsets), counts.end) \
        if items[start].expansion == 'ante' else None


def _position_after_any_of(words: Collection[str], items: Sequence[_Item], start: int, sentence_idx: int) -> int:
    return next(position for position in itertools.count(start)
                if _word_or_expansion_at(items, position, sentence_idx) not in words)


def _end_of_a_broken_reference_at(items: Sequence[_Item], start: int, sentence_idx: int) -> int | None:
    """Returns the position after a day word or a month in a case that a count takes, among the first items from the
    position on: AS Sept. after a. d. iii"""
    return next((position + 1 for position in range(start, start + _ITEMS_TO_CHECK_FOR_A_BROKEN_REFERENCE_AFTER_A_COUNT)
                 if _word_or_expansion_at(items, position, sentence_idx)
                 in _FORMS_OF_THE_DAY_WORDS_AND_THE_MONTHS_AFTER_A_COUNT), None)


def _reading_of_a_day(items: Sequence[_Item], start: int, counts: _Counts | None, reference: '_ReferenceRead',
                      month_before: int | None) -> _ReadDay:
    sentence_idx = items[start].sentence_idx
    festival = reference.festival
    fixed_day_of_the_festival = None if festival is None else festival.day
    month_after = _month_after(items, reference.end, sentence_idx) \
        if month_before is None and festival is None else None
    end = reference.end if month_after is None else month_after.end
    reference_month = fixed_day_of_the_festival[0] if fixed_day_of_the_festival is not None \
        else month_before if month_before is not None else None if month_after is None else month_after.month
    return _ReadDay(Day(
        Span(items[start].span.first_idx, items[end - 1].span.last_idx),
        (0,) if counts is None else counts.offsets,
        counts is not None and counts.are_alternatives,
        counts is not None and counts.could_belong_to_other_words,
        reference.reference,
        reference_month,
        # Unlike circiter, sub cannot join a count to a day: cohortes xii sub Kalendas.
        _word_at(items, start - 1, sentence_idx) == 'sub'
        or any(_word_at(items, position, sentence_idx) in _WORDS_OF_AN_APPROXIMATE_DAY
               for position in range(start - 1, reference.end)),
        counts is None and reference_month is None and reference.is_a_form_of_the_nones_that_could_be_the_ordinal),
        end)


def _month_after(items: Sequence[_Item], start: int, sentence_idx: int) -> _MonthAfter | None:
    """Returns the month after a day word, right after it or after words inside the day: Cicero's Idus quoque Martiae
    and Nonarum illarum Decembrium, Columella's Idus mensis Aprilis, Horace's nonae redeunt Decembres"""
    position = _position_after_any_of(_WORDS_INSIDE_A_DAY, items, start, sentence_idx)
    month = _month_at(items, position, sentence_idx)
    return _MonthAfter(month, position + 1) if month is not None else None


def _counts_at(items: Sequence[_Item], start: int, sentence_idx: int) -> _Counts | None:
    """Returns the offsets that postrīdiē or posterum diem gives, or the counts after ante diem, after diem alone
    (Ammianus's diem octavum iduum Novembrium), before ante or beside neither"""
    first_word, second_word = (_word_or_expansion_at(items, start + each, sentence_idx) for each in (0, 1))
    counts_before_ante = _counts_before_ante_at(items, start, sentence_idx)
    return _Counts((1,), start + 1) if first_word == 'postridie' \
        else _Counts((1,), start + 2) if (first_word, second_word) == ('posterum', 'diem') \
        else _joined_counts_at(items, start + 2, sentence_idx, _ORDINALS_BY_WORDS) \
        if (first_word, second_word) == ('ante', 'diem') \
        else _joined_counts_at(items, start + 1, sentence_idx, _ORDINALS_BY_WORDS) if first_word == 'diem' \
        else counts_before_ante if counts_before_ante is not None \
        else _counts_without_ante_at(items, start, sentence_idx)


def _counts_before_ante_at(items: Sequence[_Item], start: int, sentence_idx: int) -> _Counts | None:
    """Returns the counts before ante, with a month, diebus or nothing between them: Pliny's sextus Februarias ante idus
    and VI diebus ante Maias idus, Tacitus's tertium ante Idus Octobris"""
    counts = _joined_counts_at(items, start, sentence_idx, _ORDINALS_BY_WORDS)
    # A longer count is a duration: Cicero's spatium dierum fere xxx ante Kalendas Decembris
    if counts is None or min(counts.offsets) < 1 - _LONGEST_COUNT_OF_A_ROMAN_DAY:
        return None
    month = _month_at(items, counts.end, sentence_idx)
    ante = counts.end + (1 if month is not None or _word_at(items, counts.end, sentence_idx) == 'diebus' else 0)
    # The adverb of consul tertium ante Idus Martias has the ordinal's form
    return counts._replace(end=ante + 1, could_belong_to_other_words=True, month_before_ante=month) \
        if _word_or_expansion_at(items, ante, sentence_idx) == 'ante' else None


def _counts_without_ante_at(items: Sequence[_Item], start: int, sentence_idx: int) -> _Counts | None:
    """Returns the counts right before a day, with no diem and no ante: Caesar's pridie Kal. Ianuarias, Pliny's
    v id. Sept., Ammianus's quintum Iduum Augustarum"""
    counts = _joined_counts_at(items, start, sentence_idx, _ORDINALS_BY_WORDS_OF_A_COUNT_WITHOUT_ANTE_DIEM)
    starts_with_an_ordinal = _longest_of_the_words_at(
        items, start, sentence_idx, _ORDINALS_BY_WORDS_OF_A_COUNT_WITHOUT_ANTE_DIEM) is not None
    # The adverb of consul tertium Idibus Martiis has the ordinal's form
    return None if counts is None else counts._replace(could_belong_to_other_words=starts_with_an_ordinal)


def _joined_counts_at(items: Sequence[_Item], start: int, sentence_idx: int,
                      ordinals_by_words: Dict[Tuple[str, ...], int]) -> _Counts | None:
    """Returns the offsets of the counts from the position on: Livy's quartum et tertium et pridie, Petronius's
    III. et pridie, Columella's alternatives nonum vel octavum"""
    offsets: List[int] = []
    are_alternatives = False
    end = start
    count = _count_of_a_day_at(items, start, sentence_idx, ordinals_by_words)
    while count is not None:
        offsets.append(1 - count[0])
        end = count[1]
        conjunction = _word_at(items, end, sentence_idx)
        count = _count_of_a_day_at(items, end + 1, sentence_idx, ordinals_by_words) \
            if conjunction == 'et' or conjunction in _CONJUNCTIONS_OF_ALTERNATIVE_COUNTS else None
        are_alternatives = are_alternatives or count is not None and conjunction != 'et'
    return _Counts(tuple(offsets), end, are_alternatives) if offsets else None


def _count_of_a_day_at(items: Sequence[_Item], start: int, sentence_idx: int,
                       ordinals_by_words: Dict[Tuple[str, ...], int]) -> Tuple[int, int] | None:
    count = _count_at(items, start, sentence_idx, ordinals_by_words)
    # Ante diem I names no day: the day before a reference is prīdiē's, and the reference names itself
    return count if count is not None and count[0] >= 2 else None


def _count_at(items: Sequence[_Item], start: int, sentence_idx: int,
              ordinals_by_words: Dict[Tuple[str, ...], int]) -> Tuple[int, int] | None:
    """Returns the value of prīdiē, a numeral or an ordinal, its longest form first, and the position after it"""
    value_of_a_numeral = items[start].numeral_value \
        if 0 <= start < len(items) and items[start].sentence_idx == sentence_idx else None
    ordinal = _longest_of_the_words_at(items, start, sentence_idx, ordinals_by_words)
    return (_PRIDIE_AS_A_COUNT, start + 1) if _word_or_expansion_at(items, start, sentence_idx) == 'pridie' \
        else (value_of_a_numeral, start + 1) if value_of_a_numeral is not None \
        else (ordinals_by_words[ordinal], start + len(ordinal)) if ordinal is not None \
        else None


def _longest_of_the_words_at(items: Sequence[_Item], start: int, sentence_idx: int,
                             words_known: Collection[Tuple[str, ...]]) -> Tuple[str, ...] | None:
    return next((words for words in (_words_at(items, start, length, sentence_idx)
                                     for length in range(_MOST_WORDS_OF_AN_ORDINAL_OR_A_FESTIVAL, 0, -1))
                 if words in words_known), None)


class _ReferenceRead(NamedTuple):
    reference: str
    festival: _Festival | None
    end: int
    is_a_form_of_the_nones_that_could_be_the_ordinal: bool


def _reference_at(items: Sequence[_Item], start: int, sentence_idx: int, after_counts: bool) -> _ReferenceRead | None:
    """Returns the Kalends, the Nones or the Ides, or a festival in the accusative after a count or postrīdiē"""
    word = _word_at(items, start, sentence_idx)
    form = _word_or_expansion_at(items, start, sentence_idx) or ''
    words_of_a_festival = _longest_of_the_words_at(items, start, sentence_idx, _FESTIVALS_BY_ACCUSATIVE)
    festival = None if words_of_a_festival is None else _FESTIVALS_BY_ACCUSATIVE[words_of_a_festival]
    return _ReferenceRead(_REFERENCES_BY_FORM[form], None, start + 1,
                          word in _FORMS_OF_THE_NONES_THAT_COULD_BE_THE_ORDINAL) if form in _REFERENCES_BY_FORM \
        else _ReferenceRead(festival.reference, festival, start + len(words_of_a_festival), False) \
        if after_counts and festival is not None and words_of_a_festival is not None \
        else None


def _month_at(items: Sequence[_Item], start: int, sentence_idx: int) -> int | None:
    form = _word_or_expansion_at(items, start, sentence_idx)
    return _MONTHS_BY_FEMININE_PLURAL.get(form) if form is not None else None


def _words_left_out_before(items: Sequence[_Item], start: int, day: Day) -> Iterator[WordsLeftOutOfADay]:
    """Yields the count right before a day whose words leave it out"""
    position = _start_of_a_count_that_ends_at(items, start, items[start].sentence_idx,
                                              _ORDINALS_BY_WORDS_OF_A_COUNT_WITHOUT_ANTE_DIEM)
    if position is not None:
        yield WordsLeftOutOfADay(Span(items[position].span.first_idx, items[start - 1].span.last_idx), day.span)


def _with_the_count_of(counted_day: Day, day: Day) -> Day:
    # Inter pridie Nonas et Idus Martias has the case of a shared count too
    return counted_day._replace(span=day.span, count_could_belong_to_other_words=True, reference=day.reference,
                                reference_month=day.reference_month)


def _shares_the_count_of(day_before: _ReadDay, items: Sequence[_Item], start: int) -> bool:
    """Returns whether a day word in the case that a count takes follows a counted day, with a conjunction or a
    punctuation mark between them: Livy's postridie kalendas quoque ac nonas"""
    sentence_idx = items[start].sentence_idx
    between = _position_after_any_of(_WORDS_INSIDE_A_DAY, items, day_before.end, sentence_idx)
    return day_before.day.offsets != (0,) and between == start - 1 \
        and items[day_before.end - 1].sentence_idx == sentence_idx \
        and (items[between].is_punctuation or items[between].word in _WORDS_BETWEEN_REFERENCES) \
        and _word_or_expansion_at(items, start, sentence_idx) in _FORMS_OF_THE_DAY_WORDS_AND_THE_MONTHS_AFTER_A_COUNT


def _start_of_a_count_that_ends_at(items: Sequence[_Item], end: int, sentence_idx: int,
                                   ordinals_by_words: Dict[Tuple[str, ...], int]) -> int | None:
    return next((start for start in range(max(end - _MOST_WORDS_OF_AN_ORDINAL_OR_A_FESTIVAL, 0), end)
                 if _position_after_a_count_at(items, start, sentence_idx, ordinals_by_words) == end), None)


def _position_after_a_count_at(items: Sequence[_Item], start: int, sentence_idx: int,
                               ordinals_by_words: Dict[Tuple[str, ...], int]) -> int | None:
    count = _count_at(items, start, sentence_idx, ordinals_by_words)
    return None if count is None else count[1]


def _word_at(items: Sequence[_Item], position: int, sentence_idx: int) -> str | None:
    """Returns the folded word at the position, where it's in the sentence"""
    return items[position].word if 0 <= position < len(items) and items[position].sentence_idx == sentence_idx \
        else None


def _word_or_expansion_at(items: Sequence[_Item], position: int, sentence_idx: int) -> str | None:
    """Returns the folded word at the position or the abbreviation's expansion, where it's in the sentence"""
    item = items[position] if 0 <= position < len(items) and items[position].sentence_idx == sentence_idx else None
    return None if item is None else item.word if item.word is not None else item.expansion


def _words_at(items: Sequence[_Item], start: int, length: int, sentence_idx: int) -> Tuple[str, ...]:
    """Returns the folded words from the position on, with '' in the place of anything but a word of the sentence"""
    return tuple(_word_at(items, position, sentence_idx) or '' for position in range(start, start + length))


def _has_an_invalid_day_form_in_the_expansion(token: DayToken) -> bool:
    """Returns whether an abbreviation's expansion starts with a stem of its words of a day, but is no form that a day
    takes: Kalendam for Kal."""
    abbreviation = token.word or ''
    expansion = token.expansion
    return token.token_type == TokenType.ABBREVIATION and abbreviation in DATE_WORDS and expansion is not None \
        and any(strip_macrons(expansion).lower().startswith(strip_macrons(stem).lower())
                for stem in DATE_WORDS[abbreviation].values()) \
        and folded(expansion) not in _FORMS_OF_THE_WORDS_OF_A_DAY


class _Designation(NamedTuple):
    offset: int
    reference: str
    reference_month: int


class _Calendar(NamedTuple):
    days: Tuple[MonthAndDay, ...]
    days_by_designation: Dict[_Designation, FrozenSet[MonthAndDay]]


_LONG_MONTHS = (3, 5, 7, 10)
_LENGTHS_OF_THE_MONTHS_OF_THE_REPUBLIC = ((1, 29), (2, 28), (3, 31), (4, 29), (5, 31), (6, 29), (7, 31), (8, 29),
                                          (9, 29), (10, 31), (11, 29), (12, 29))
_LENGTHS_OF_THE_JULIAN_MONTHS = ((1, 31), (2, 28), (3, 31), (4, 30), (5, 31), (6, 30), (7, 31), (8, 31), (9, 30),
                                 (10, 31), (11, 30), (12, 31))
_LENGTH_OF_THE_INTERCALARY_MONTH = 27


def _with_an_intercalary_month_after_february_day(last_day: int) -> Tuple[Tuple[int, int], ...]:
    # In the usual reconstruction the 27 intercalary days include the last days of February
    return (_LENGTHS_OF_THE_MONTHS_OF_THE_REPUBLIC[0], (2, last_day),
            (_INTERCALARY_MONTH, _LENGTH_OF_THE_INTERCALARY_MONTH), *_LENGTHS_OF_THE_MONTHS_OF_THE_REPUBLIC[2:])


def _calendar_of(lengths_of_the_months: Tuple[Tuple[int, int], ...]) -> _Calendar:
    days_by_designation: Dict[_Designation, Set[MonthAndDay]] = defaultdict(set)
    for (month, length), (next_month, _) in zip(lengths_of_the_months,
                                                lengths_of_the_months[1:] + lengths_of_the_months[:1]):
        for day in range(1, length + 1):
            days_by_designation[_designation_of(day, month, length, next_month)].add((month, day))
    return _Calendar(tuple((month, day) for month, length in lengths_of_the_months for day in range(1, length + 1)),
                     {designation: frozenset(days) for designation, days in days_by_designation.items()})


def _designation_of(day: int, month: int, length: int, next_month: int) -> _Designation:
    nones, ides = (7, 15) if month in _LONG_MONTHS else (5, 13)
    return _Designation(0, _KALENDS, month) if day == 1 \
        else _Designation(day - nones, _NONES, month) if day <= nones \
        else _Designation(day - ides, _IDES, month) if day <= ides \
        else _Designation(_offset_from_the_kalends_of_march_in_a_leap_year(day), _KALENDS, next_month) \
        if (month, length) == (2, 29) \
        else _Designation(day - length - 1, _KALENDS, next_month)


def _offset_from_the_kalends_of_march_in_a_leap_year(day: int) -> int:
    # The 24th of February is a second a. d. VI Kal. Mart., so the days before it count as in a common year
    return day - 29 if day < 24 else -5 if day <= 25 else day - 30


_CALENDARS = (
    _calendar_of(_LENGTHS_OF_THE_MONTHS_OF_THE_REPUBLIC),
    _calendar_of(_with_an_intercalary_month_after_february_day(23)),
    _calendar_of(_with_an_intercalary_month_after_february_day(24)),
    _calendar_of(_LENGTHS_OF_THE_JULIAN_MONTHS),
    _calendar_of(_LENGTHS_OF_THE_JULIAN_MONTHS[:1] + ((2, 29),) + _LENGTHS_OF_THE_JULIAN_MONTHS[2:]))
EVERY_CALENDAR: Tuple[int, ...] = tuple(range(len(_CALENDARS)))
ResultsByCalendar = Tuple[FrozenSet[DaysOfAPhrase], ...]


def results_by_calendar(reference: str, reference_month: int | None, offsets: Sequence[int],
                        calendars: Collection[int] = EVERY_CALENDAR) -> ResultsByCalendar:
    """Returns the days that each calendar gives the offsets from the reference, in each month where the reference has
    none"""
    return tuple(frozenset(
        days for month in ([reference_month] if reference_month is not None else _months_of(_CALENDARS[calendar]))
        for days in itertools.product(*(_days_of(_CALENDARS[calendar], reference, month, offset)
                                        for offset in offsets))) if calendar in calendars else frozenset()
                 for calendar in range(len(_CALENDARS)))


def _months_of(calendar: _Calendar) -> List[int]:
    return sorted({month for month, _ in calendar.days})


def _days_of(calendar: _Calendar, reference: str, reference_month: int, offset: int) -> FrozenSet[MonthAndDay]:
    festival = _FESTIVALS_BY_REFERENCE.get(reference)
    fixed_day_of_the_festival = None if festival is None else festival.day
    reference_days = frozenset({fixed_day_of_the_festival}) if fixed_day_of_the_festival is not None \
        else calendar.days_by_designation.get(_Designation(0, reference, reference_month)) or frozenset()
    return frozenset(calendar.days[(calendar.days.index(day) + offset) % len(calendar.days)]
                     for day in reference_days) if offset > 0 or festival is not None \
        else calendar.days_by_designation.get(_Designation(offset, reference, reference_month)) or frozenset()


def is_a_festival_without_a_fixed_day(reference: str) -> bool:
    festival = _FESTIVALS_BY_REFERENCE.get(reference)
    return festival is not None and festival.day is None


def as_configured(days: DaysOfAPhrase) -> str:
    """Returns the days as the work's configuration chooses them: 12-29, or 09-23 09-24 for two"""
    return ' '.join(f'{month:02d}-{day:02d}' for month, day in days)


def month_and_day_that_all_share(results: Collection[DaysOfAPhrase], position: int) -> Tuple[int | None, int | None]:
    """Returns the month and the day of the month of the phrase's day at the position, each where all the results
    share it"""
    months = {days[position][0] for days in results}
    days_of_the_month = {days[position][1] for days in results}
    return (next(iter(months)) if len(months) == 1 else None,
            next(iter(days_of_the_month)) if len(days_of_the_month) == 1 else None)
