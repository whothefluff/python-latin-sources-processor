import os
from typing import Dict

from scripts.library.process_work import WordInTheEditionsLettersAndProperNounState, WorkConfiguration, publish_work
from scripts.library.util.proper_noun import ProperNounState
from scripts.library.util.quotation_marks import UnsettledMark
from scripts.library.util.spelling import LetterConvention

LETTER_CONVENTION = LetterConvention(uv_lowercase="uv", uv_capitals="UV", ij_lowercase="i", ij_capitals="I")

IS_A_NUMERAL_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD: Dict[int, bool] = {
    919: False, # 1.6.3: 'vi', the ablative of vis: 'vel vi coacturos'
    2032: False, # 1.13.4: 'ii', the pronoun: 'cum ii qui flumen transissent'
    4370: True, # 1.27.4: 'hominum milia VI eius'
    4681: True, # 1.29.3: 'numerus milium C et X'
    4683: True, # 1.29.3: 'numerus milium C et X'
    4969: True, # 1.31.5: 'ad C et XX milium numerum'
    6524: False, # 1.39.5: 'ii', the pronoun: 'ii qui magnum in castris usum habebant'
    7073: True, # 1.41.2: 'princepsque X. legio'
    7342: True, # 1.42.6: 'milites legionis X.'
    7374: True, # 1.42.7: 'ex militibus X. legionis'
    7392: True, # 1.42.7: 'praetoriae loco X. legionem'
    8489: True, # 1.48.1: 'milibus passuum VI a'
    8533: True, # 1.48.3: 'dies continuos V Caesar'
    8584: True, # 1.48.5: 'milia erant VI'
    9157: False, # 1.52.7: 'ii', the pronoun: 'quam ii qui inter aciem versabantur'
    9194: True, # 1.53.1: 'milia passuum ex eo loco circiter L'
    10012: True, # 2.4.7: 'milia armata L'
    10031: True, # 2.4.9: 'Ambianos X milia'
    10043: True, # 2.4.9: 'Caletos X milia'
    10641: True, # 2.8.5: 'reliquas VI legiones'
    11304: True, # 2.13.2: 'milia passuum V abesset'
    11628: True, # 2.16.1: 'milibus passuum X abesse'
    11996: True, # 2.19.2: 'VI legiones expeditas'
    12073: True, # 2.19.5: 'interim legiones VI quae'
    12501: True, # 2.23.1: 'Legionis VIIII. et X. milites'
    12823: True, # 2.25.1: 'ab X. legionis cohortatione'
    13108: True, # 2.26.4: 'gererentur conspicatus X. legionem'
    13342: True, # 2.28.2: 'vix ad D, qui arma ferre possent'
    13504: True, # 2.29.4: 'ac praesidio VI milia'
    16073: False, # 3.13.7: 'vi', the ablative of vis: 'pro vi tempestatum'
    16405: False, # 3.15.1: 'vi', the ablative of vis: 'summa vi transcendere'
    17596: False, # 3.23.5: 'ii', the pronoun: 'Duces vero ii deliguntur'
    18022: True, # 3.26.6: 'ex milium L numero'
    18734: True, # 4.3.2: 'milia passuum C agri'
    18757: False, # 4.3.3: 'ii', the pronoun: 'ii paulo … sunt ceteris humaniores'
    18895: False, # 4.4.4: 'vi', the ablative of vis: 'neque vi contendere'
    19300: False, # 4.7.5: 'di', the gods: 'ne di quidem immortales'
    19755: True, # 4.12.1: 'quorum erat V milium'
    19768: False, # 4.12.1: 'ii', the pronoun: 'quod ii qui frumentandi causa erant'
    20266: False, # 4.15.2: 'vi', the ablative of vis: 'vi fluminis oppressi'
    20804: True, # 4.18.1: 'Diebus X'
    21969: True, # 4.25.3: 'X. legionis aquilam'
    22807: False, # 4.32.1: 'ii', the pronoun: 'ii qui pro portis castrorum in statione erant'
    23406: True, # 4.37.2: 'circiter milia VI convenerunt'
    25301: True, # 5.11.6: 'circiter dies X consumit'
    26998: True, # 5.24.4: 'cohortes V'
    34422: False, # 6.14.6: 'vi', the ablative of vis: 'de deorum immortalium vi ac potestate'
    41521: True, # 7.21.2: 'X milia hominum'
    48529: False, # 7.70.1: 'vi', the ablative of vis: 'Summa vi ab utrisque contenditur'
    48992: False, # 7.73.1: 'vi', the ablative of vis: 'summa vi facere conabantur'
    49343: True, # 7.75.3: 'Bellovacis X'
    52385: True, # 8.4.3: 'legiones XIIII et VI'
    56394: True, # 8.35.1: 'ab oppido X milibus'
}

IS_AN_ABBREVIATION_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD: Dict[int, bool] = {
    1150: True, # 1.7.5: 'Id.', the Ides: 'ad Id. April.'
}

PERIOD_ENDS_THE_SENTENCE_BY_IDX_OF_THE_NUMERAL_BEFORE_IT: Dict[int, bool] = {
    952: False, # 1.6.3: 'a. d. V. Kal. Apr.'
    4664: True, # 1.29.3: 'ad milia CCCLXVIII. Eorum'
    4683: True, # 1.29.3: 'C et X. Bello'
    7073: False, # 1.41.2: 'princepsque X. legio'
    7342: False, # 1.42.6: 'legionis X., cui'
    7374: False, # 1.42.7: 'ex militibus X. legionis'
    7392: False, # 1.42.7: 'praetoriae loco X. legionem'
    10278: True, # 2.6.1: 'milia passuum VIII. Id'
    12498: False, # 2.23.1: 'Legionis VIIII. et X. milites'
    12501: False, # 2.23.1: 'Legionis VIIII. et X. milites'
    12573: False, # 2.23.3: 'XI. et'
    12576: False, # 2.23.3: 'XI. et VIII., profligatis'
    12612: False, # 2.23.4: 'cornu legio XII. et'
    12620: False, # 2.23.4: 'ea intervallo VII. constitisset'
    12823: False, # 2.25.1: 'Caesar ab X. legionis'
    12840: False, # 2.25.1: 'locum conlatis XII. legionis'
    13015: False, # 2.26.1: 'cum VII. legionem'
    13108: False, # 2.26.4: 'gererentur conspicatus X. legionem'
    14059: True, # 2.33.7: 'est milium LIII. Eodem'
    14223: False, # 3.1.1: 'cum legione XII. et'
    15080: False, # 3.7.2: 'cum legione VII. proximus'
    16490: False, # 3.15.5: 'ab hora fere IIII. usque'
    21378: False, # 4.21.9: 'V. die'
    21589: False, # 4.23.1: 'navigandum tempestatem III. fere'
    21619: False, # 4.23.2: 'diei circiter IIII. cum'
    21969: False, # 4.25.3: 'X. legionis aquilam'
    22782: False, # 4.32.1: 'quae appellabatur VII., neque'
    25372: True, # 5.11.8: 'milia passuum LXXX. Huic'
    30564: True, # 5.49.1: 'circiter milia LX. Cicero'
    38781: True, # 7.3.3: 'circiter centum LX. Simili'
    40576: True, # 7.16.1: 'milia passuum XVI. Ibi'
    56526: True, # 8.36.1: 'non amplius XII. Qua'
}

CHOSEN_DAYS_BY_IDX_OF_THE_FIRST_TOKEN_OF_A_PHRASE_WITH_SEVERAL_RESULTS: Dict[int, str | None] = {
    52075: '12-29', # 8.2.1: 'pridie Kal. Ianuarias' of 52 BC, when December still had 29 days
}

# The genitives follow the edition's own print of whole names: Lūciī by 'Aemilii', and Gāī by 'Gai Canini Rebili'
WORK_SPECIFIC_EXPANSIONS: Dict[int, str] = {
    224: "Mārcō", # 1.2.1: 'M. Messala'
    230: "Pūbliō", # 1.2.1: '[et P.] M. Pisone'
    233: "Mārcō", # 1.2.1: 'M. Pisone'
    372: "ducenta quadrāgintā", # 1.2.6: 'milia passuum CCXL'
    376: "centum octōgintā", # 1.2.6: 'in latitudinem CLXXX patebant'
    948: "ante", # 1.6.3: 'a. d. V. Kal. Apr.'
    950: "diem", # 1.6.3: 'a. d. V. Kal. Apr.'
    952: "quīntum", # 1.6.3: 'a. d. V. Kal. Apr.'
    954: "Kalendās", # 1.6.3: 'a. d. V. Kal. Apr.'
    956: "Aprīlēs", # 1.6.3: 'a. d. V. Kal. Apr.'
    958: "Lūciō", # 1.6.3: 'L. Pisone'
    962: "Aulō", # 1.6.3: 'A. Gabinio'
    1087: "Lūcium", # 1.7.3: 'L. Cassium'
    1150: "Īdūs", # 1.7.5: 'ad Id. April.'
    1152: "Aprīlēs", # 1.7.5: 'ad Id. April.'
    1192: "ūndēvīgintī", # 1.8.1: 'milia passuum XVIIII murum'
    1480: "Titum", # 1.10.3: 'T. Labienum'
    1846: "Lūcium", # 1.12.5: 'L. Cassium'
    1898: "Lūciī", # 1.12.7: 'L. Pisonis'
    1903: "Lūcium", # 1.12.7: 'L. Pisonem'
    1946: "vīgintī", # 1.13.2: 'ipsi diebus XX aegerrime'
    2423: "quīndecim", # 1.15.3: 'dies circiter XV iter'
    3146: "Gāium", # 1.19.3: 'C. Valerium'
    3464: "Titum", # 1.21.2: 'T. Labienum'
    3511: "Pūblius", # 1.21.4: 'P. Considius'
    3523: "Lūciī", # 1.21.4: 'L. Sullae'
    3529: "Mārcī", # 1.21.4: 'M. Crassi'
    3731: "duodēvīgintī", # 1.23.1: 'milibus passuum XVIII aberat'
    3753: "Lūciī", # 1.23.2: 'L. Aemilii'
    4039: "quīndecim", # 1.25.6: 'milibus circiter XV agmen'
    4220: "centum trīgintā", # 1.26.5: 'hominum milia CXXX superfuerunt'
    4370: "sex", # 1.27.4: 'hominum milia VI eius'
    4633: "ducentōrum sexāgintā trium", # 1.29.2: 'Helvetiorum milium CCLXIII'
    4637: "trīgintā sex", # 1.29.2: 'Tulingorum milium XXXVI'
    4640: "quattuordecim", # 1.29.2: 'Latobrigorum XIIII'
    4643: "vīgintī trium", # 1.29.2: 'Rauracorum XXIII'
    4646: "trīgintā duōrum", # 1.29.2: 'Boiorum XXXII'
    4664: "trecenta sexāgintā octō", # 1.29.3: 'ad milia CCCLXVIII'
    4681: "centum", # 1.29.3: 'numerus milium C et X'
    4683: "decem", # 1.29.3: 'numerus milium C et X'
    4943: "quīndecim", # 1.31.5: 'circiter milia XV Rhenum'
    4969: "centum", # 1.31.5: 'ad C et XX milium numerum'
    4971: "vīgintī", # 1.31.5: 'ad C et XX milium numerum'
    5149: "vīgintī quattuor", # 1.31.10: 'milia hominum XXIIII'
    5912: "Mārcō", # 1.35.4: 'M. Messala'
    5916: "Mārcō", # 1.35.4: 'M. Pisone'
    6111: "quattuordecim", # 1.36.7: 'inter annos XIIII tectum'
    6317: "mīlle sescentōrum", # 1.38.3: 'non amplius pedum MDC'
    6713: "Gāiō", # 1.40.5: 'C. Mario'
    7073: "decima", # 1.41.2: 'princepsque X. legio'
    7186: "quattuor", # 1.41.5: 'milia passuum IIII et XX'
    7188: "vīgintī", # 1.41.5: 'milia passuum IIII et XX'
    7342: "decimae", # 1.42.6: 'milites legionis X.'
    7374: "decimae", # 1.42.7: 'ex militibus X. legionis'
    7392: "decimam", # 1.42.7: 'praetoriae loco X. legionem'
    7441: "ducentīs", # 1.43.2: 'passibus CC ab'
    8111: "Quīntō", # 1.45.2: 'Q. Fabio'
    8369: "Gāium", # 1.47.4: 'C. Valerium'
    8374: "Gāī", # 1.47.4: 'C. Valerii'
    8389: "Gāiō", # 1.47.4: 'C. Valerio'
    8430: "Mārcum", # 1.47.4: 'M. Metium'
    8489: "sex", # 1.48.1: 'milibus passuum VI a'
    8533: "quīnque", # 1.48.3: 'dies continuos V Caesar'
    8584: "sex", # 1.48.5: 'milia erant VI'
    8681: "sescentōs", # 1.49.1: 'circiter passus DC ab'
    8717: "sescentōs", # 1.49.3: 'circiter passus DC'
    8729: "sēdecim", # 1.49.3: 'circiter hominum XVI milia'
    9144: "Pūblius", # 1.52.7: 'P. Crassus'
    9194: "quīnquāgintā", # 1.53.1: 'milia passuum ex eo loco circiter L'
    9278: "Gāius", # 1.53.5: 'C. Valerius'
    9370: "Mārcus", # 1.53.8: 'M. Metius'
    9607: "Quīntum", # 2.2.1: 'Q. Pedium'
    9679: "quīndecim", # 2.2.4: 'diebusque circiter XV ad'
    9943: "sexāgintā", # 2.4.5: 'electa milia LX totiusque'
    10007: "duodecim", # 2.4.7: 'habere numero XII'
    10012: "quīnquāgintā", # 2.4.7: 'milia armata L'
    10026: "quīndecim", # 2.4.9: 'XV milia'
    10031: "decem", # 2.4.9: 'Ambianos X milia'
    10035: "vīgintī quīnque", # 2.4.9: 'Morinos XXV milia'
    10039: "septem", # 2.4.9: 'Menapios VII milia'
    10043: "decem", # 2.4.9: 'Caletos X milia'
    10052: "ūndēvīgintī", # 2.4.9: 'Atuatucos XVIIII milia'
    10071: "quadrāgintā", # 2.4.10: 'arbitrari ad XL milia'
    10246: "Quīntum", # 2.5.6: 'Q. Titurium'
    10260: "duodecim", # 2.5.6: 'altitudinem pedum XII vallo'
    10278: "octō", # 2.6.1: 'milia passuum VIII'
    10486: "octō", # 2.7.4: 'milibus passuum VIII latitudinem'
    10587: "quadringentōrum", # 2.8.3: 'fossam obduxit circiter passuum CCCC'
    10641: "sex", # 2.8.5: 'reliquas VI legiones'
    10755: "Quīntus", # 2.9.4: 'Q. Titurius'
    11028: "Quīntum", # 2.11.3: 'Q. Pedium'
    11032: "Lūcium", # 2.11.3: 'L. Aurunculeium'
    11039: "Titum", # 2.11.3: 'T. Labienum'
    11304: "quīnque", # 2.13.2: 'milia passuum V abesset'
    11504: "sescentōs", # 2.15.1: 'DC obsides'
    11628: "decem", # 2.16.1: 'milibus passuum X abesse'
    11926: "ducentōs", # 2.18.2: 'passus circiter CC infimus'
    11996: "sex", # 2.19.2: 'VI legiones expeditas'
    12073: "sex", # 2.19.5: 'interim legiones VI quae'
    12498: "nōnae", # 2.23.1: 'Legionis VIIII. et X. milites'
    12501: "decimae", # 2.23.1: 'Legionis VIIII. et X. milites'
    12573: "ūndecima", # 2.23.3: 'duae legiones, XI. et VIII.'
    12576: "octāva", # 2.23.3: 'duae legiones, XI. et VIII.'
    12612: "duodecima", # 2.23.4: 'cornu legio XII. et'
    12620: "septima", # 2.23.4: 'non magno ab ea intervallo VII. constitisset'
    12823: "decimae", # 2.25.1: 'ab X. legionis cohortatione'
    12840: "duodecimae", # 2.25.1: 'XII. legionis'
    12877: "Pūbliō", # 2.25.1: 'P. Sextio'
    13015: "septimam", # 2.26.1: 'cum VII. legionem'
    13091: "Titus", # 2.26.4: 'T. Labienus'
    13108: "decimam", # 2.26.4: 'gererentur conspicatus X. legionem'
    13331: "sescentīs", # 2.28.2: 'ex DC ad tres senatores'
    13339: "sexāgintā", # 2.28.2: 'hominum milibus LX vix'
    13342: "quīngentōs", # 2.28.2: 'vix ad D, qui arma ferre possent'
    13445: "ducentōrum", # 2.29.3: 'amplius pedum CC relinquebatur'
    13504: "sex", # 2.29.4: 'ac praesidio VI milia'
    13559: "duodecim", # 2.30.2: 'vallo pedum XII'
    13562: "quīndecim", # 2.30.2: 'in circuitu XV milium'
    14018: "quattuor", # 2.33.5: 'hominum milibus IIII reliqui'
    14059: "quīnquāgintā trium", # 2.33.7: 'ad eum relatus est milium LIII'
    14064: "Pūbliō", # 2.34.1: 'P. Crasso'
    14198: "quīndecim", # 2.35.4: 'Caesaris dierum XV supplicatio'
    14218: "Servium", # 3.1.1: 'Ser. Galbam'
    14223: "duodecimā", # 3.1.1: 'cum legione XII. et'
    14786: "Pūblius", # 3.5.2: 'P. Sextius'
    14805: "Gāius", # 3.5.2: 'C. Volusenus'
    14914: "trīgintā", # 3.6.2: 'milibus amplius XXX'
    15074: "Pūblius", # 3.7.2: 'P. Crassus'
    15080: "septimā", # 3.7.2: 'cum legione VII. proximus'
    15114: "Titus", # 3.7.4: 'T. Terrasidius'
    15121: "Mārcus", # 3.7.4: 'M. Trebius'
    15128: "Quīntus", # 3.7.4: 'Q. Velanius'
    15132: "Titō", # 3.7.4: 'T. Silio'
    15290: "Pūblium", # 3.8.5: 'P. Crassum'
    15661: "Titum", # 3.11.1: 'T. Labienum'
    15708: "Pūblium", # 3.11.3: 'P. Crassum'
    15714: "duodecim", # 3.11.3: 'cohortibus legionariis XII et'
    15737: "Quīntum", # 3.11.4: 'Q. Titurium'
    15758: "Decimum", # 3.11.5: 'D. Brutum'
    15826: "duodecim", # 3.12.1: 'semper horarum XII spatio'
    16191: "ducentae vīgintī", # 3.14.2: 'circiter CCXX naves'
    16490: "quārtā", # 3.15.5: 'ab hora fere IIII. usque'
    16592: "Quīntus", # 3.17.1: 'Q. Titurius'
    17108: "Pūblius", # 3.20.1: 'P. Crassus'
    17155: "Lūcius", # 3.20.1: 'L. Valerius'
    17166: "Lūcius", # 3.20.1: 'L. Manlius'
    17411: "sescentīs", # 3.22.1: 'cum DC devotis'
    17601: "Quīntō", # 3.23.5: 'Q. Sertorio'
    18022: "quīnquāgintā", # 3.26.6: 'ex milium L numero'
    18354: "Gnaeō", # 4.1.1: 'Cn. Pompeio'
    18358: "Mārcō", # 4.1.1: 'M. Crasso'
    18734: "centum", # 4.3.2: 'milia passuum C agri'
    19505: "octōgintā", # 4.10.2: 'milibus passuum LXXX in'
    19587: "duodecim", # 4.11.1: 'amplius passuum XII milibus'
    19692: "quattuor", # 4.11.4: 'milibus passuum IIII aquationis'
    19755: "quīnque", # 4.12.1: 'quorum erat V milium'
    19763: "octingentōs", # 4.12.1: 'non amplius DCCC equites'
    19846: "quattuor", # 4.12.3: 'interficiuntur IIII et LXX'
    19848: "septuāgintā", # 4.12.3: 'interficiuntur IIII et LXX'
    20103: "octō", # 4.14.1: 'VIII milium itinere'
    20289: "quadringentōrum trīgintā", # 4.15.3: 'numerus capitum CCCCXXX milium'
    20804: "decem", # 4.18.1: 'Diebus X'
    21024: "duodēvīgintī", # 4.19.4: 'diebus omnino XVIII trans'
    21204: "Gāium", # 4.21.1: 'C. Volusenum'
    21378: "quīntō", # 4.21.9: 'V. die'
    21482: "octōgintā", # 4.22.3: 'Navibus circiter LXXX onerariis'
    21509: "duodēvīgintī", # 4.22.4: 'Huc accedebant XVIII onerariae'
    21520: "octō", # 4.22.4: 'milibus passuum VIII vento'
    21537: "Quīntō", # 4.22.5: 'Q. Titurio'
    21542: "Lūciō", # 4.22.5: 'L. Aurunculeio'
    21564: "Pūblium", # 4.22.6: 'P. Sulpicium'
    21589: "tertiā", # 4.23.1: 'III. fere vigilia'
    21619: "quārtā", # 4.23.2: 'hora diei circiter IIII.'
    21748: "septem", # 4.23.6: 'milia passuum VII ab'
    21969: "decimae", # 4.25.3: 'X. legionis aquilam'
    22358: "duodēvīgintī", # 4.28.1: 'ventum naves XVIII'
    22757: "duodecim", # 4.31.3: 'XII navibus'
    22782: "septima", # 4.32.1: 'quae appellabatur VII.'
    23211: "trīgintā", # 4.35.1: 'equites circiter XXX'
    23356: "trecentī", # 4.37.1: 'milites circiter CCC atque'
    23406: "sex", # 4.37.2: 'circiter milia VI convenerunt'
    23431: "quattuor", # 4.37.3: 'amplius horis IIII fortissime'
    23466: "Titum", # 4.38.1: 'T. Labienum'
    23510: "Quīntus", # 4.38.3: 'Q. Titurius'
    23514: "Lūcius", # 4.38.3: 'L. Cotta'
    23578: "vīgintī", # 4.38.5: 'Caesaris dierum XX supplicatio'
    23587: "Lūciō", # 5.1.1: 'L. Domitio'
    23590: "Appiō", # 5.1.1: 'Ap. Claudio'
    23843: "duodētrīgintā", # 5.2.2: 'et longas XXVIII invenit'
    23890: "trīgintā", # 5.2.3: 'milium passuum XXX transmissum'
    23909: "quattuor", # 5.2.4: 'legionibus expeditis IIII et'
    23912: "octingentīs", # 5.2.4: 'et equitibus DCCC in'
    24176: "ducentīs", # 5.4.1: 'se cum CC obsidibus'
    24288: "sexāgintā", # 5.5.2: 'Ibi cognoscit LX naves'
    24596: "vīgintī quīnque", # 5.7.2: 'dies circiter XXV in'
    24990: "Quīntum", # 5.9.2: 'Q. Atrium'
    25001: "duodecim", # 5.9.2: 'passuum circiter XII hostium'
    25232: "quadrāgintā", # 5.11.2: 'amissis circiter XL navibus'
    25301: "decem", # 5.11.6: 'circiter dies X consumit'
    25372: "octōgintā", # 5.11.8: 'milia passuum LXXX'
    26846: "sexāgintā", # 5.23.4: 'numero LX'
    26998: "quīnque", # 5.24.4: 'cohortes V'
    27212: "quīndecim", # 5.26.1: 'Diebus circiter XV'
    29224: "centum vīgintī", # 5.40.2: 'turres admodum CXX excitantur'
    29497: "novem", # 5.42.1: 'vallo pedum IX et'
    29501: "quīndecim", # 5.42.1: 'fossa pedum XV hiberna'
    29561: "quīndecim", # 5.42.4: 'milium pedum XV in'
    30151: "ūndecimā", # 5.46.1: 'hora circiter XI diei'
    30158: "Mārcum", # 5.46.1: 'M. Crassum'
    30171: "vīgintī quīnque", # 5.46.1: 'milia passuum XXV'
    30260: "vīgintī", # 5.47.1: 'milia passuum XX procedit'
    30564: "sexāgintā", # 5.49.1: 'circiter milia LX'
    31121: "sexāgintā", # 5.53.1: 'abesset circiter LX'
    32859: "quīndecim", # 6.7.3: 'milibus passuum XV auxilia'
    35694: "sexāgintā", # 6.25.4: 'dierum iter LX processerit'
    37364: "trecentī", # 6.36.3: 'convaluerant, circiter CCC'
    38781: "sexāgintā", # 7.3.3: 'milium passuum circiter centum LX'
    39191: "Gnaeī", # 7.6.1: 'Cn. Pompei'
    39817: "Gāium", # 7.11.3: 'C. Trebonium'
    40135: "quadringentōs", # 7.13.1: 'equites circiter CCCC summittit'
    40436: "vīgintī", # 7.15.1: 'amplius XX urbes'
    40576: "sēdecim", # 7.16.1: 'milia passuum XVI'
    41521: "decem", # 7.21.2: 'X milia hominum'
    41857: "vīgintī quīnque", # 7.24.1: 'et diebus XXV aggerem'
    41861: "trecentōs trīgintā", # 7.24.1: 'latum pedes CCCXXX'
    41865: "octōgintā", # 7.24.1: 'altum pedes LXXX exstruxerunt'
    42471: "quadrāgintā", # 7.28.5: 'circiter milium XL'
    42474: "octingentī", # 7.28.5: 'vix DCCC, qui'
    43915: "trīgintā", # 7.38.1: 'passuum circiter XXX ab'
    44353: "vīgintī quīnque", # 7.40.4: 'milia passuum XXV agmen'
    45158: "mīlle ducentōs", # 7.46.1: 'MCC passus'
    45428: "octāvae", # 7.47.7: 'centurio legionis VIII'
    45861: "quadrāgintā sex", # 7.51.1: 'XLVI centurionibus'
    45886: "tertiae decimae", # 7.51.2: 'XIII legionis cohortes'
    48469: "ūndecim", # 7.69.6: 'instituebatur circuitus XI milia'
    48952: "octōgintā", # 7.72.4: 'quae pedes LXXX inter se distarent'
    49307: "trīgintā quīnque", # 7.75.2: 'milia XXXV'
    49343: "decem", # 7.75.3: 'Bellovacis X'
    49381: "quattuor", # 7.75.3: 'IIII milibus'
    49399: "trīgintā", # 7.75.4: 'XXX milia'
    49541: "octō", # 7.76.3: 'equitum VIII milibus'
    49546: "ducentīs quīnquāgintā", # 7.76.3: 'equitum VIII milibus et peditum circiter CCL'
    49819: "octōgintā", # 7.77.8: 'hominum milibus LXXX uno'
    50804: "sexāgintā", # 7.83.4: 'LX milia'
    51266: "quadrāgintā", # 7.87.3: 'coactis una XL cohortibus'
    52076: "Kalendās", # 8.2.1: 'Kal. Ianuarias'
    52085: "tertiam decimam", # 8.2.1: 'ad legionem XIII'
    52101: "ūndecimam", # 8.2.1: 'adiungit legionem XI'
    52342: "quadrāgēsimō", # 8.4.1: 'die XXXX'
    52383: "quārtam decimam", # 8.4.3: 'legiones XIIII et VI'
    52385: "sextam", # 8.4.3: 'legiones XIIII et VI'
    52994: "septimam", # 8.8.2: 'legiones VII, VIII, VIIII'
    52996: "octāvam", # 8.8.2: 'legiones VII, VIII, VIIII'
    52998: "nōnam", # 8.8.2: 'legiones VII, VIII, VIIII'
    53005: "ūndecimam", # 8.8.2: 'delectaeque iuventutis XI'
    53183: "duodecim", # 8.9.3: 'vallo pedum XII muniri'
    53465: "tertiam decimam", # 8.11.1: 'posset legionem XIII'
    53469: "Titō", # 8.11.1: 'T. Sextio'
    54006: "vīgintī", # 8.15.2: 'cognita Caesar XX cohortibus'
    55168: "Mārcum", # 8.24.2: 'M. Antonium'
    55178: "Gāium", # 8.24.2: 'C. Fabium'
    55184: "vīgintī quīnque", # 8.24.2: 'cum cohortibus XXV mittit'
    55200: "Gāium", # 8.24.2: 'C. Caninium'
    55227: "quīntam decimam", # 8.24.3: 'legionem autem XV'
    55493: "Gāius", # 8.27.1: 'C. Fabius'
    55882: "duodecim", # 8.29.4: 'amplius milibus XII aut'
    56394: "decem", # 8.35.1: 'ab oppido X milibus'
    56526: "duodecim", # 8.36.1: 'non amplius XII'
    56739: "Mārcum", # 8.38.1: 'M. Antonium'
    56745: "quīndecim", # 8.38.1: 'cum cohortibus XV in'
    56953: "Quīntum", # 8.39.4: 'Q. Calenum'
    57130: "trecentōrum", # 8.41.1: 'fere pedum CCC intervallo'
    57806: "Mārcō", # 8.46.4: 'M. Antonio'
    57810: "Gāiō", # 8.46.4: 'C. Trebonio'
    57814: "Pūbliō", # 8.46.4: 'P. Vatinio'
    58008: "Gāius", # 8.48.1: 'C. Volusenus'
    58282: "Lūciō", # 8.48.10: 'L. Paulo'
    58285: "Gāiō", # 8.48.10: 'C. Marcello'
    58422: "Mārcī", # 8.50.1: 'M. Antoni quaestoris'
    58458: "Mārcī", # 8.50.2: 'M. Antoni repulsa'
    58520: "Lūcium", # 8.50.4: 'L. Lentulum'
    58524: "Gāium", # 8.50.4: 'C. Marcellum'
    58538: "Serviō", # 8.50.4: 'ereptum Ser. Galbae consulatum'
    58668: "Titum", # 8.52.2: 'T. Labienum'
    58751: "Gāius", # 8.52.4: 'C. Curio'
    58925: "Gnaeō", # 8.54.1: 'Cn. Pompeio'
    58931: "Gāiō", # 8.54.1: 'C. Caesare'
    58944: "Gnaeus", # 8.54.2: 'Cn. Pompeius'
    59026: "Gāium", # 8.54.4: 'C. Trebonium'
    59036: "Gāium", # 8.54.4: 'C. Fabium'
    59081: "Gāium", # 8.55.1: 'C. Marcellum'
    59101: "Gnaeō", # 8.55.1: 'Cn. Pompeio'
}

UNSETTLED_PRINTED_MARKS: Dict[int, UnsettledMark] = {
    21985: UnsettledMark.OPENS, # 4.25.3: "eveniret, ' desilite"
    21987: UnsettledMark.CLOSES, # 4.25.3: "desilite', inquit"
    21991: UnsettledMark.OPENS, # 4.25.3: "inquit, ' milites"
}

# An override is for a word whose printed case looks it up wrong
WORK_SPECIFIC_PROPER_NOUN_OVERRIDES: Dict[int, WordInTheEditionsLettersAndProperNounState] = {
    2567: ('vergobretum', ProperNounState.YES), # 1.16.5: only capitalized in L&S and Morpheus
    34024: ('druidum', ProperNounState.YES), # 6.13.3: only capitalized in L&S and Morpheus
    34157: ('druidibus', ProperNounState.YES), # 6.13.8: only capitalized in L&S and Morpheus
    34187: ('druidum', ProperNounState.YES), # 6.13.9: only capitalized in L&S and Morpheus
    34529: ('druidibus', ProperNounState.YES), # 6.16.2: only capitalized in L&S and Morpheus
    34761: ('druidibus', ProperNounState.YES), # 6.18.1: only capitalized in L&S and Morpheus
    35067: ('druides', ProperNounState.YES), # 6.21.1: only capitalized in L&S and Morpheus
    35097: ('Lunam', ProperNounState.NO), # 6.21.2: the goddess, under luna in L&S, where Luna is a city of Etruria
}


def asset_path(asset_name):
    file_path = os.path.join(project_root( ), "data", "library", "item", "caesar", asset_name)
    return file_path


def project_root( ):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname( os.path.dirname( os.path.dirname( script_dir ) ) )
    return root


# noinspection SpellCheckingInspection
DE_BELLO_GALLICO = WorkConfiguration(
    edition_urn='urn:cts:latinLit:phi0448.phi001.perseus-lat2',
    work_name='De bello Gallico',
    author_name='Julius Caesar',
    cited_division_subtypes=('book', 'chapter', 'section'),
    types_by_n={},
    division_types_by_subtype_used_for_another_kind={},
    letter_convention=LETTER_CONVENTION,
    spellings_beyond_the_letter_convention_by_printed_word={},
    is_a_numeral_by_idx_of_the_token_that_could_be_a_word=IS_A_NUMERAL_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD,
    is_an_abbreviation_by_idx_of_the_token_that_could_be_a_word=
        IS_AN_ABBREVIATION_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD,
    period_ends_the_sentence_by_idx_of_the_numeral_before_it=PERIOD_ENDS_THE_SENTENCE_BY_IDX_OF_THE_NUMERAL_BEFORE_IT,
    is_a_day_by_idx_of_the_token_that_could_be_an_ordinal={},
    idx_of_the_month_by_idx_of_the_day_s_first_token={},
    chosen_days_by_idx_of_the_first_token_of_a_phrase_with_several_results=
        CHOSEN_DAYS_BY_IDX_OF_THE_FIRST_TOKEN_OF_A_PHRASE_WITH_SEVERAL_RESULTS,
    idx_of_the_day_whose_reference_it_takes_by_idx_of_the_count_s_first_token={},
    first_idxs_of_days_whose_count_is_checked_against_the_text=[],
    expansions=WORK_SPECIFIC_EXPANSIONS,
    macronizations_of_words_printed_short={},
    cited_edition_urns_by_idx_of_the_title_s_first_token={},
    unsettled_printed_marks=UNSETTLED_PRINTED_MARKS,
    quotations_inside_printed_marks_by_idx_of_the_opening_mark={},
    notes_checked_against_the_page=[],
    proper_noun_overrides=WORK_SPECIFIC_PROPER_NOUN_OVERRIDES,
    author_abbreviations=('Caes.',),
    work_abbreviations=('B. G.', 'Gall.'),
    work_about_file=asset_path('about_phi0448_phi001.txt'),
    author_about_file=asset_path('about.txt'),
    author_image_file=asset_path('expanded.webp'),
)


if __name__ == "__main__":
    # noinspection
    xml_file = asset_path("phi0448.phi001.perseus-lat2_original.xml")
    output_dir_outer = project_root( ) + '/output/library/item/de_bello_gallico/'
    with open(xml_file, 'r', encoding='utf-8') as file:
        xml_string_outer = file.read()  # Parse the XML file as a string
    publish_work(xml_string_outer, output_dir_outer, DE_BELLO_GALLICO)
    print(f"Data has been successfully exported to CSV files in {output_dir_outer}.")
