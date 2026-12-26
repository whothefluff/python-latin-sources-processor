import os
from typing import Dict

from scripts.library.process_work import WordInTheEditionsLettersAndProperNounState, WorkConfiguration, publish_work
from scripts.library.util.proper_noun import ProperNounState
from scripts.library.util.spelling import LetterConvention

LETTER_CONVENTION = LetterConvention(uv_lowercase="uv", uv_capitals="V", ij_lowercase="i", ij_capitals="I")

# The edition prints these speakers with v for u, unlike the same names in its verses
SPELLINGS_BEYOND_THE_LETTER_CONVENTION_BY_PRINTED_WORD: Dict[str, str] = {
    'Mercvrivs': 'Mercurius',
    'Amphitrvo': 'Amphitruo',
    'Ivppiter': 'Iuppiter',
    'Alcvmena': 'Alcumena',
}

IS_A_NUMERAL_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD: Dict[int, bool] = {
    77: False, # 12: 'mi' for mihi: 'concessum et datum mi esse'
    481: False, # 61: 'di', the gods: 'reges quo veniant et di'
    968: False, # 124: 'mi' for mihi: 'servi sumpsi Sosiae mi imaginem'
    1410: False, # 180: 'mi' for mihi: 'num numero mi in mentem fuit'
    1514: False, # 191: 'vi', the ablative of vis: 'id vi et virtute'
    1657: False, # 206: 'vi', the ablative of vis: 'si sine vi et sine bello'
    1700: False, # 210: 'vi', the ablative of vis: 'summa vi virisque'
    1893: False, # 234: 'vi', the ablative of vis: 'cadunt volnerum vi viri'
    1913: False, # 237: 'vi', the ablative of vis: 'vicimus vi feroces'
    2464: False, # 293b: 'Mi' for mihi: 'Mi in mentem venit'
    2821: False, # 325: 'mi' for mihi: 'Vox mi ad aures advolavit'
    3483: False, # 380: 'di', the gods: 'Ita di faciant'
    3807: False, # 406: 'mi' for mihi: 'non mi est lanterna in manu'
    3900: False, # 414: 'vi', the ablative of vis: 'legiones Teloboarum vi pugnando cepimus'
    4381: False, # 455: 'di', the gods: 'di immortales'
    4763: False, # 502: 'mi', the vocative of meus: 'mi vir'
    4876: False, # 512: 'mi' for mihi: 'quam mi memorarier'
    4984: False, # 522: 'mi' for mihi: 'non te mi irasci decet'
    5127: False, # 534: 'mi' for mihi: 'quae dono mi illi ob virtutem data est'
    5334: False, # 551: 'i', the imperative of eo: 'Age i tu secundum'
    5458: False, # 563: 'di', the gods: 'quod tibi di dabunt'
    5767: False, # 591: 'vi', the ablative of vis: 'id vi verum vincitur'
    5843: False, # 597: 'di', the gods: 'ita me di ament'
    6232: False, # 628: 'mi' for mihi: 'nam mi istuc primum exquisito est opus'
    6272: False, # 632: 'di', the gods: 'Vtinam di faxint'
    6440: False, # 647: 'mi' for mihi: 'si mercedis datur mi'
    6450: False, # 648: 'mi' for mihi: 'satis mi esse ducam'
    7142: False, # 710: 'mi', the vocative of meus: 'mi vir'
    7192: False, # 716: 'mi', the vocative of meus: 'mi vir'
    7540: False, # 744: 'mi' for mihi: 'nisi vos narravit mi'
    7981: False, # 778b: 'mi' for mihi: 'Cedo mi'
    8133: False, # 791: 'mi' for mihi: 'Opus mi est'
    8414: False, # 812: 'mi', the vocative of meus: 'mi vir'
    8535: False, # 822: 'di', the gods: 'Pro di immortales'
    8649: False, # 833: 'mi' for mihi: 'ut mi extra unum te mortalis nemo'
    9197: False, # 889: 'mi' for mihi: 'aut satis faciat mi ille'
    9215: False, # 891: 'mi' for mihi: 'Faciundum est mi illud'
    9549: False, # 929: 'mi' for mihi: 'iuben mi ire comites'
    9702: False, # 945: 'mi' for mihi: 'si isdem purgas mi'
    9973: False, # 971: 'I', the imperative of eo: 'I sane'
    10218: False, # 994: 'mi' for mihi: 'voluptas ea mi multo maxumast'
    10266: False, # 999: 'mi' for mihi: 'capiam coronam mi in caput'
    10942: False, # 1037: 'mi' for mihi: 'ut advocatus mi adsis'
    11093: False, # 1051: 'di', the gods: 'neque di omnes'
    11561: False, # 1089c: 'Di', the gods: 'Di me servant'
    11972: False, # 1130: 'di', the gods: 'di, obsecro vostram fidem'
    12085: False, # 1143: 'vi', the ablative of vis: 'mea vi subactast facere'
}

WORK_SPECIFIC_EXPANSIONS: Dict[int, str] = {
    2808: "exercitūrus", # 324: "Si in me exercituru's"
    2810: "es", # 324: "Si in me exercituru's"
    3467: "vāniloquus", # 379: "quia vaniloquo's"
    3469: "es", # 379: "quia vaniloquo's"
    3869: "ēmentītus", # 411: "quae dixisti modo omnia ementitu's"
    3871: "es", # 411: "quae dixisti modo omnia ementitu's"
    8007: "dōnātus", # 780: "qua donatu's illi"
    8009: "es", # 780: "qua donatu's illi"
    10738: "lāruātus", # 1034_frg6: "Laruatu's"
    10740: "es", # 1034_frg6: "Laruatu's"
    12041: "profectus", # 1138: "cum in exercitum profectu's"
    12043: "es", # 1138: "cum in exercitum profectu's"
}

MACRONIZATIONS_OF_WORDS_PRINTED_SHORT: Dict[int, str] = {
    3467: "vāniloquo", # 379: "vaniloquo's", from the old spelling vaniloquos
}

# An override is for a word whose printed case looks it up wrong
WORK_SPECIFIC_PROPER_NOUN_OVERRIDES: Dict[int, WordInTheEditionsLettersAndProperNounState] = {
    2258: ('Luna', ProperNounState.NO), # 274: the moon, under luna in L&S, where Luna is a city of Etruria
}


def asset_path(asset_name):
    file_path = os.path.join(project_root( ), "data", "library", "item", "plautus", asset_name)
    return file_path


def project_root( ):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname( os.path.dirname( os.path.dirname( script_dir ) ) )
    return root


# noinspection SpellCheckingInspection
AMPHITRUO = WorkConfiguration(
    edition_urn='urn:cts:latinLit:phi0119.phi001.perseus-lat2',
    work_name='Amphitruo',
    author_name='Plautus',
    cited_division_subtypes=(),
    types_by_n={'prologue': 'PROL'},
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
    macronizations_of_words_printed_short=MACRONIZATIONS_OF_WORDS_PRINTED_SHORT,
    cited_edition_urns_by_idx_of_the_title_s_first_token={},
    unsettled_printed_marks={},
    quotations_inside_printed_marks_by_idx_of_the_opening_mark={},
    notes_checked_against_the_page=[],
    proper_noun_overrides=WORK_SPECIFIC_PROPER_NOUN_OVERRIDES,
    author_abbreviations=('Plaut.', 'Pl.'),
    work_abbreviations=('Am.', 'Amph.'),
    work_about_file=asset_path('about_phi0119_phi001.txt'),
    author_about_file=asset_path('about.txt'),
    author_image_file=asset_path('expanded.webp'),
)


if __name__ == "__main__":
    xml_file = asset_path("phi0119.phi001.perseus-lat2_original.xml")
    output_dir_outer = project_root( ) + '/output/library/item/amphitruo/'
    with open(xml_file, 'r', encoding='utf-8') as file:
        xml_string_outer = file.read()  # Parse the XML file as a string
    publish_work(xml_string_outer, output_dir_outer, AMPHITRUO)
    print(f"Data has been successfully exported to CSV files in {output_dir_outer}.")
