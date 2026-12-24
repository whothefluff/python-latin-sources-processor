import os
from typing import Dict

from scripts.library.process_work import WordInTheEditionsLettersAndProperNounState, WorkConfiguration, publish_work
from scripts.library.util.proper_noun import ProperNounState
from scripts.library.util.spelling import LetterConvention
from scripts.library.util.token_classification import TokenType

LETTER_CONVENTION = LetterConvention(uv_lowercase="uv", uv_capitals="UV", ij_lowercase="i", ij_capitals="I")

WORK_SPECIFIC_TOKEN_OVERRIDES: Dict[int, TokenType] = {
    # e.g. "I" used as the numeral 1, not "ire"
    # 107: TokenType.NUMERAL,
}

IS_A_NUMERAL_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD: Dict[int, bool] = {
    242: False, # 'vi', the ablative of vis: 'mores vi compesceret'
    6344: False, # 'mi' for mihi: 'Quo mi, inquit, mutam speciem'
    10676: False, # 'Di', the gods: 'Di sunt locuti'
    12025: False, # 'mi' for mihi: 'Licet horreum mi pateat'
}

WORK_SPECIFIC_EXPANSIONS: Dict[int, str] = {
    # 42: "Gāiō", # "C." used in a dative context at fragment 42
    # 107: "ūnum", # "I" used as an accusative numeral at fragment 107
}

# An override is for a word whose printed case looks it up wrong: tartareo, the adjective Tartareus printed lowercase,
# which L&S and Morpheus have only capitalized.
# A personification (Sol, Religio, Dolus) needs none: a capital inside a sentence on a common word makes it either,
# which finds the common word and keeps the capital
WORK_SPECIFIC_PROPER_NOUN_OVERRIDES: Dict[int, WordInTheEditionsLettersAndProperNounState] = {
    7626: ('tartareo', ProperNounState.YES), # 'tartareo' for 'Tartareo': the adjective Tartareus, which this edition prints lowercase for some reason
    13903: ('Terraneola', ProperNounState.NO), # Terraneola is not found in L&S, but it's just from terra + -olus
    13916: ('terraneolam', ProperNounState.NO), # terraneolam is not found in L&S, but it's just from terra + -olus
}


def asset_path(asset_name):
    file_path = os.path.join(project_root( ), "data", "library", "item", "phaedrus", asset_name)
    return file_path


def project_root( ):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname( os.path.dirname( os.path.dirname( script_dir ) ) )
    return root


# noinspection SpellCheckingInspection
PHAEDRUS = WorkConfiguration(
    edition_urn='urn:cts:latinLit:phi0975.phi001.perseus-lat2',
    work_name='Fabulae Aesopiae',
    author_name='Phaedrus',
    cited_division_subtypes=('book', 'poem'),
    types_by_n={'prologus': 'PROL', 'epilogus': 'EPIL'},
    division_types_by_subtype_used_for_another_kind={},
    letter_convention=LETTER_CONVENTION,
    spellings_beyond_the_letter_convention_by_printed_word={},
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
    notes_checked_against_the_page=[],
    proper_noun_overrides=WORK_SPECIFIC_PROPER_NOUN_OVERRIDES,
    author_abbreviations=('Phaedr.', 'Phaed.'),
    work_abbreviations=(),
    work_about_file=asset_path('about_phi0975_phi001.txt'),
    author_about_file=asset_path('about.txt'),
    author_image_file=asset_path('expanded.webp'),
)


if __name__ == "__main__":
    # noinspection HttpUrlsUsage
    xml_file = asset_path("phi0975.phi001.perseus-lat2_original.xml")
    output_dir_outer = project_root( ) + '/output/library/item/phaedrus/'
    with open(xml_file, 'r', encoding='utf-8') as file:
        xml_string_outer = file.read()  # Parse the XML file as a string
    publish_work(xml_string_outer, output_dir_outer, PHAEDRUS)
    print(f"Data has been successfully exported to CSV files in {output_dir_outer}.")
