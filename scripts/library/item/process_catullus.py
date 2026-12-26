import os
from typing import Dict, List

from scripts.library.process_work import (NoteReferenceAndText, WordInTheEditionsLettersAndProperNounState,
                                          WorkConfiguration, publish_work)
from scripts.library.util.proper_noun import ProperNounState
from scripts.library.util.spelling import LetterConvention

LETTER_CONVENTION = LetterConvention(uv_lowercase="uv", uv_capitals="UV", ij_lowercase="i", ij_capitals="I")

# Morpheus reads iuerint as iverint, and only its spelling with j as the syncopated juverint of 66.18
SPELLINGS_BEYOND_THE_LETTER_CONVENTION_BY_PRINTED_WORD: Dict[str, str] = {
    'iuerint': 'juerint',
}

IS_A_NUMERAL_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD: Dict[int, bool] = {
    450: False, # 5.7: 'mi' for mihi: 'da mi basia mille'
    1022: False, # 10.21: 'mi' for mihi: 'at mi nullus erat'
    1056: False, # 10.25: 'mi', the vocative of meus: 'mi Catulle'
    1366: False, # 13.1: 'mi', the vocative of meus: 'mi Fabulle'
    1375: False, # 13.2: 'di', the gods: 'si tibi di favent'
    1492: False, # 14.6: 'di', the gods: 'isti di mala multa dent clienti'
    1521: False, # 14.10: 'mi' for mihi: 'non est mi male'
    1535: False, # 14.12: 'di', the gods: 'di magni'
    2699: False, # 27.2: 'mi' for mihi: 'inger mi calices amariores'
    2748: False, # 28.3: 'mi', the vocative of meus: 'tuque mi Fabulle'
    2822: False, # 28.14: 'di', the gods: 'di deaeque dent'
    3058: False, # 30.8: 'mi' for mihi: 'quasi tuta omnia mi forent'
    3084: False, # 30.11: 'di', the gods: 'at di meminerunt'
    3125: False, # 31.5: 'mi' for mihi: 'vix mi ipse credens'
    3668: False, # 37.11: 'mi' for mihi: 'puella nam mi'
    4377: False, # 44.20: 'mi' for mihi: 'non mi, sed ipsi Sestio'
    4849: False, # 51.1: 'mi' for mihi: 'Ille mi par esse deo videtur'
    4892: False, # 51.7: 'mi' for mihi: 'nihil est super mi'
    4989: False, # 53.5: 'di', the gods: 'di magni'
    7172: False, # 63.23: 'vi', the ablative of vis: 'capita maenades vi iaciunt'
    7634: False, # 63.78: 'i', the imperative of eo: 'age ferox i'
    11162: False, # 66.59: 'dii', the gods, in a passage beyond repair: 'hi dii ven ibi'
    11771: False, # 67.43: 'mi' for mihi: 'quae mi speraret'
    13145: False, # 72.6: 'mi' for mihi: 'multo mi tamen es vilior'
    13435: False, # 76.17: 'di', the gods: 'o di, si vestrum est misereri'
    13516: False, # 76.26: 'di', the gods: 'o di, reddite mi hoc'
    13519: False, # 76.26: 'mi' for mihi: 'o di, reddite mi hoc'
    13545: False, # 77.3: 'mi' for mihi: 'sicine subrepsti mi'
    13824: False, # 83.1: 'mi' for mihi: 'Lesbia mi praesente viro mala plurima dicit'
    14312: False, # 92.1: 'mi' for mihi: 'Lesbia mi dicit semper male'
    14489: False, # 97.1: 'di', the gods: 'ita me di ament'
    14711: False, # 99.13: 'mi' for mihi: 'ut mi ex ambrosia mutatum'
    15026: False, # 107.4: 'mi' for mihi: 'mi cupido'
    15117: False, # 109.3: 'di', the gods: 'di magni'
}

WORK_SPECIFIC_EXPANSIONS: Dict[int, str] = {
    1189: "ultimōsque", # 11.11: 'ulti-', with '-mosque' in 11.12
    2494: "beātus", # 23.27: "nam satis beatu's"
    2496: "es", # 23.27: "nam satis beatu's"
    5799: "Aurunculēia", # 61.86: 'Au-', with '-runculeia' in 61.87
}

NOTES_CHECKED_AGAINST_THE_PAGE: List[NoteReferenceAndText] = [
    ('14a', 'Labeled 14b in the print.'), # p. 34
    ('21', 'Desunt cetera 18-20.'), # p. 40
    ('68', '68a in print edition. Renamed 68 here.'), # p. 178
    ('68a', '68b in print edition. Renamed 68a here.'), # p. 182
]

# An override is for a word whose printed case looks it up wrong
WORK_SPECIFIC_PROPER_NOUN_OVERRIDES: Dict[int, WordInTheEditionsLettersAndProperNounState] = {
    2668: ('Austri', ProperNounState.NO), # 26.1: the south wind, only in small letters in L&S
    3156: ('larem', ProperNounState.YES), # 31.9: only capitalized in L&S and Morpheus
    3366: ('Luna', ProperNounState.NO), # 34.16: the moon, under luna in L&S, where Luna is a city of Etruria
    3418: ('Novi', ProperNounState.NO), # 35.3: the adjective of Novum Comum, and no form of the name Novius
    5532: ('hamadryades', ProperNounState.YES), # 61.23: only capitalized in L&S and Morpheus
    5799: ('Au', ProperNounState.YES), # 61.86: the first half of Aurunculeia, and not the interjection au
    7171: ('maenades', ProperNounState.YES), # 63.23: only capitalized in L&S and Morpheus
    7550: ('maenas', ProperNounState.YES), # 63.69: a maenad, under Maenas in L&S, where maena is a fish
    9542: ('silenis', ProperNounState.YES), # 64.252: only capitalized in L&S and Morpheus
    11208: ('Leonis', ProperNounState.NO), # 66.65: the constellation, under leo in L&S, where Leo is Mithras's priest
    11850: ('musae', ProperNounState.YES), # 68.7: only capitalized in L&S and Morpheus
    12739: ('Cupido', ProperNounState.NO), # 68a.93: the god, only in small letters in L&S
}


def asset_path(asset_name):
    file_path = os.path.join(project_root( ), "data", "library", "item", "catullus", asset_name)
    return file_path


def project_root( ):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname( os.path.dirname( os.path.dirname( script_dir ) ) )
    return root


# noinspection SpellCheckingInspection
CARMINA = WorkConfiguration(
    edition_urn='urn:cts:latinLit:phi0472.phi001.perseus-lat2',
    work_name='Carmina',
    author_name='Catullus',
    cited_division_subtypes=('poem',),
    types_by_n={},
    division_types_by_subtype_used_for_another_kind={},
    letter_convention=LETTER_CONVENTION,
    spellings_beyond_the_letter_convention_by_printed_word=SPELLINGS_BEYOND_THE_LETTER_CONVENTION_BY_PRINTED_WORD,
    is_a_numeral_by_idx_of_the_token_that_could_be_a_word=IS_A_NUMERAL_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD,
    is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word={},
    period_ends_the_sentence_by_idx_of_the_numeral_before_it={},
    is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={},
    idx_of_the_month_by_idx_of_the_day_s_first_token={},
    chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results={},
    idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={},
    first_idxs_of_days_whose_count_is_checked_against_the_text=[],
    expansions=WORK_SPECIFIC_EXPANSIONS,
    macronizations_of_words_printed_short={},
    cited_edition_urns_by_idx_of_the_title_s_first_token={},
    unsettled_printed_marks={},
    quotations_inside_printed_marks_by_idx_of_the_opening_mark={},
    notes_checked_against_the_page=NOTES_CHECKED_AGAINST_THE_PAGE,
    proper_noun_overrides=WORK_SPECIFIC_PROPER_NOUN_OVERRIDES,
    author_abbreviations=('Cat.', 'Catull.', 'Catul.'),
    work_abbreviations=(),
    work_about_file=asset_path('about_phi0472_phi001.txt'),
    author_about_file=asset_path('about.txt'),
    author_image_file=asset_path('expanded.webp'),
)


if __name__ == "__main__":
    xml_file = asset_path("phi0472.phi001.perseus-lat2_original.xml")
    output_dir_outer = project_root( ) + '/output/library/item/catullus/'
    with open(xml_file, 'r', encoding='utf-8') as file:
        xml_string_outer = file.read()  # Parse the XML file as a string
    publish_work(xml_string_outer, output_dir_outer, CARMINA)
    print(f"Data has been successfully exported to CSV files in {output_dir_outer}.")
