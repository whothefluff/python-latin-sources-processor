import os
from typing import Dict

from scripts.library.process_work import WordInTheEditionsLettersAndProperNounState, WorkConfiguration, publish_work
from scripts.library.util.proper_noun import ProperNounState
from scripts.library.util.quotation_marks import UnsettledMark
from scripts.library.util.spelling import LetterConvention

LETTER_CONVENTION = LetterConvention(uv_lowercase="uv", uv_capitals="V", ij_lowercase="i", ij_capitals="I")

IS_A_NUMERAL_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD: Dict[int, bool] = {
    919: False, # 1.6.3: 'vi', the ablative of vis: 'vel vi coacturos'
    2033: False, # 1.13.4: 'ii', the pronoun: 'cum ii qui flumen transissent'
    4372: True, # 1.27.4: 'hominum milia VI eius'
    4683: True, # 1.29.3: 'numerus milium C et X'
    4685: True, # 1.29.3: 'numerus milium C et X'
    4971: True, # 1.31.5: 'ad C et XX milium numerum'
    6528: False, # 1.39.5: 'ii', the pronoun: 'ii qui magnum in castris usum habebant'
    7079: True, # 1.41.2: 'princepsque X. legio'
    7348: True, # 1.42.6: 'milites legionis X.'
    7380: True, # 1.42.7: 'ex militibus X. legionis'
    7398: True, # 1.42.7: 'praetoriae loco X. legionem'
    8495: True, # 1.48.1: 'milibus passuum VI a'
    8539: True, # 1.48.3: 'dies continuos V Caesar'
    8590: True, # 1.48.5: 'milia erant VI'
    9163: False, # 1.52.7: 'ii', the pronoun: 'quam ii qui inter aciem versabantur'
    9200: True, # 1.53.1: 'milia passuum ex eo loco circiter L'
    10018: True, # 2.4.7: 'milia armata L'
    10037: True, # 2.4.9: 'Ambianos X milia'
    10049: True, # 2.4.9: 'Caletos X milia'
    10647: True, # 2.8.5: 'reliquas VI legiones'
    11311: True, # 2.13.2: 'milia passuum V abesset'
    11635: True, # 2.16.1: 'milibus passuum X abesse'
    12003: True, # 2.19.2: 'VI legiones expeditas'
    12080: True, # 2.19.5: 'interim legiones VI quae'
    12508: True, # 2.23.1: 'Legionis VIIII. et X. milites'
    12830: True, # 2.25.1: 'ab X. legionis cohortatione'
    13115: True, # 2.26.4: 'gererentur conspicatus X. legionem'
    13349: True, # 2.28.2: 'vix ad D, qui arma ferre possent'
    13512: True, # 2.29.4: 'ac praesidio VI milia'
    16080: False, # 3.13.7: 'vi', the ablative of vis: 'pro vi tempestatum'
    16412: False, # 3.15.1: 'vi', the ablative of vis: 'summa vi transcendere'
    17603: False, # 3.23.5: 'ii', the pronoun: 'Duces vero ii deliguntur'
    18029: True, # 3.26.6: 'ex milium L numero'
    18741: True, # 4.3.2: 'milia passuum C agri'
    18764: False, # 4.3.3: 'ii', the pronoun: 'ii paulo … sunt ceteris humaniores'
    18902: False, # 4.4.4: 'vi', the ablative of vis: 'neque vi contendere'
    19307: False, # 4.7.5: 'di', the gods: 'ne di quidem immortales'
    19762: True, # 4.12.1: 'quorum erat V milium'
    19775: False, # 4.12.1: 'ii', the pronoun: 'quod ii qui frumentandi causa erant'
    20273: False, # 4.15.2: 'vi', the ablative of vis: 'vi fluminis oppressi'
    20811: True, # 4.18.1: 'Diebus X'
    21384: True, # 4.21.9: 'V die'
    21973: True, # 4.25.3: 'X legionis aquilam'
    22810: False, # 4.32.1: 'ii', the pronoun: 'ii qui pro portis castrorum in statione erant'
    23409: True, # 4.37.2: 'circiter milia VI convenerunt'
    25304: True, # 5.11.6: 'circiter dies X consumit'
    27001: True, # 5.24.4: 'cohortes V'
    34425: False, # 6.14.6: 'vi', the ablative of vis: 'de deorum immortalium vi ac potestate'
    41524: True, # 7.21.2: 'X milia hominum'
    48532: False, # 7.70.1: 'vi', the ablative of vis: 'Summa vi ab utrisque contenditur'
    48995: False, # 7.73.1: 'vi', the ablative of vis: 'summa vi facere conabantur'
    49346: True, # 7.75.3: 'Bellovacis X'
    52388: True, # 8.4.3: 'legiones XIIII et VI'
    56397: True, # 8.35.1: 'ab oppido X milibus'
}

IS_AN_ABBREVIATION_BY_IDX_OF_THE_TOKEN_THAT_COULD_BE_A_WORD: Dict[int, bool] = {
    1150: True, # 1.7.5: 'Id.', the Ides: 'ad Id. April.'
}

PERIOD_ENDS_THE_SENTENCE_BY_IDX_OF_THE_NUMERAL_BEFORE_IT: Dict[int, bool] = {
    952: False, # 1.6.3: 'a. d. V. Kal. Apr.'
    4666: True, # 1.29.3: 'ad milia CCCLXVIII. Eorum'
    4685: True, # 1.29.3: 'C et X. Bello'
    7079: False, # 1.41.2: 'princepsque X. legio'
    7348: False, # 1.42.6: 'legionis X., cui'
    7380: False, # 1.42.7: 'ex militibus X. legionis'
    7398: False, # 1.42.7: 'praetoriae loco X. legionem'
    10284: True, # 2.6.1: 'milia passuum VIII. Id'
    12505: False, # 2.23.1: 'Legionis VIIII. et X. milites'
    12508: False, # 2.23.1: 'Legionis VIIII. et X. milites'
    12580: False, # 2.23.3: 'XI. et'
    12583: False, # 2.23.3: 'XI. et VIII., profligatis'
    12619: False, # 2.23.4: 'cornu legio XII. et'
    12627: False, # 2.23.4: 'ea intervallo VII. constitisset'
    12830: False, # 2.25.1: 'Caesar ab X. legionis'
    12847: False, # 2.25.1: 'locum conlatis XII. legionis'
    13022: False, # 2.26.1: 'cum VII. legionem'
    13115: False, # 2.26.4: 'gererentur conspicatus X. legionem'
    14067: True, # 2.33.7: 'est milium LIII. Eodem'
    14231: False, # 3.1.1: 'cum legione XII. et'
    15087: False, # 3.7.2: 'cum legione VII. proximus'
    21594: False, # 4.23.1: 'navigandum tempestatem III. fere'
    21624: False, # 4.23.2: 'diei circiter IIII. cum'
    22785: False, # 4.32.1: 'quae appellabatur VII., neque'
    25375: True, # 5.11.8: 'milia passuum LXXX. Huic'
    30567: True, # 5.49.1: 'circiter milia LX. Cicero'
    38784: True, # 7.3.3: 'circiter centum LX. Simili'
    40579: True, # 7.16.1: 'milia passuum XVI. Ibi'
    56529: True, # 8.36.1: 'non amplius XII. Qua'
}

CHOSEN_DAYS_BY_IDX_OF_THE_FIRST_TOKEN_OF_A_PHRASE_WITH_SEVERAL_RESULTS: Dict[int, str | None] = {
    52078: '12-29', # 8.2.1: 'pridie Kal. Ianuarias' of 52 BC, when December still had 29 days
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
    1847: "Lūcium", # 1.12.5: 'L. Cassium'
    1899: "Lūciī", # 1.12.7: 'L. Pisonis'
    1904: "Lūcium", # 1.12.7: 'L. Pisonem'
    1947: "vīgintī", # 1.13.2: 'ipsi diebus XX aegerrime'
    2424: "quīndecim", # 1.15.3: 'dies circiter XV iter'
    3147: "Gāium", # 1.19.3: 'C. Valerium'
    3465: "Titum", # 1.21.2: 'T. Labienum'
    3512: "Pūblius", # 1.21.4: 'P. Considius'
    3524: "Lūciī", # 1.21.4: 'L. Sullae'
    3530: "Mārcī", # 1.21.4: 'M. Crassi'
    3733: "duodēvīgintī", # 1.23.1: 'milibus passuum XVIII aberat'
    3755: "Lūciī", # 1.23.2: 'L. Aemilii'
    4041: "quīndecim", # 1.25.6: 'milibus circiter XV agmen'
    4222: "centum trīgintā", # 1.26.5: 'hominum milia CXXX superfuerunt'
    4372: "sex", # 1.27.4: 'hominum milia VI eius'
    4635: "ducentōrum sexāgintā trium", # 1.29.2: 'Helvetiorum milium CCLXIII'
    4639: "trīgintā sex", # 1.29.2: 'Tulingorum milium XXXVI'
    4642: "quattuordecim", # 1.29.2: 'Latobrigorum XIIII'
    4645: "vīgintī trium", # 1.29.2: 'Rauracorum XXIII'
    4648: "trīgintā duōrum", # 1.29.2: 'Boiorum XXXII'
    4666: "trecenta sexāgintā octō", # 1.29.3: 'ad milia CCCLXVIII'
    4683: "centum", # 1.29.3: 'numerus milium C et X'
    4685: "decem", # 1.29.3: 'numerus milium C et X'
    4945: "quīndecim", # 1.31.5: 'circiter milia XV Rhenum'
    4971: "centum", # 1.31.5: 'ad C et XX milium numerum'
    4973: "vīgintī", # 1.31.5: 'ad C et XX milium numerum'
    5151: "vīgintī quattuor", # 1.31.10: 'milia hominum XXIIII'
    5916: "Mārcō", # 1.35.4: 'M. Messala'
    5920: "Mārcō", # 1.35.4: 'M. Pisone'
    6115: "quattuordecim", # 1.36.7: 'inter annos XIIII tectum'
    6321: "mīlle sescentōrum", # 1.38.3: 'non amplius pedum MDC'
    6717: "Gāiō", # 1.40.5: 'C. Mario'
    7079: "decima", # 1.41.2: 'princepsque X. legio'
    7192: "quattuor", # 1.41.5: 'milia passuum IIII et XX'
    7194: "vīgintī", # 1.41.5: 'milia passuum IIII et XX'
    7348: "decimae", # 1.42.6: 'milites legionis X.'
    7380: "decimae", # 1.42.7: 'ex militibus X. legionis'
    7398: "decimam", # 1.42.7: 'praetoriae loco X. legionem'
    7447: "ducentīs", # 1.43.2: 'passibus CC ab'
    8117: "Quīntō", # 1.45.2: 'Q. Fabio'
    8375: "Gāium", # 1.47.4: 'C. Valerium'
    8380: "Gāī", # 1.47.4: 'C. Valerii'
    8395: "Gāiō", # 1.47.4: 'C. Valerio'
    8436: "Mārcum", # 1.47.4: 'M. Metium'
    8495: "sex", # 1.48.1: 'milibus passuum VI a'
    8539: "quīnque", # 1.48.3: 'dies continuos V Caesar'
    8590: "sex", # 1.48.5: 'milia erant VI'
    8687: "sescentōs", # 1.49.1: 'circiter passus DC ab'
    8723: "sescentōs", # 1.49.3: 'circiter passus DC'
    8735: "sēdecim", # 1.49.3: 'circiter hominum XVI milia'
    9150: "Pūblius", # 1.52.7: 'P. Crassus'
    9200: "quīnquāgintā", # 1.53.1: 'milia passuum ex eo loco circiter L'
    9284: "Gāius", # 1.53.5: 'C. Valerius'
    9376: "Mārcus", # 1.53.8: 'M. Metius'
    9613: "Quīntum", # 2.2.1: 'Q. Pedium'
    9685: "quīndecim", # 2.2.4: 'diebusque circiter XV ad'
    9949: "sexāgintā", # 2.4.5: 'electa milia LX totiusque'
    10013: "duodecim", # 2.4.7: 'habere numero XII'
    10018: "quīnquāgintā", # 2.4.7: 'milia armata L'
    10032: "quīndecim", # 2.4.9: 'XV milia'
    10037: "decem", # 2.4.9: 'Ambianos X milia'
    10041: "vīgintī quīnque", # 2.4.9: 'Morinos XXV milia'
    10045: "septem", # 2.4.9: 'Menapios VII milia'
    10049: "decem", # 2.4.9: 'Caletos X milia'
    10058: "ūndēvīgintī", # 2.4.9: 'Atuatucos XVIIII milia'
    10077: "quadrāgintā", # 2.4.10: 'arbitrari ad XL milia'
    10252: "Quīntum", # 2.5.6: 'Q. Titurium'
    10266: "duodecim", # 2.5.6: 'altitudinem pedum XII vallo'
    10284: "octō", # 2.6.1: 'milia passuum VIII'
    10492: "octō", # 2.7.4: 'milibus passuum VIII latitudinem'
    10593: "quadringentōrum", # 2.8.3: 'fossam obduxit circiter passuum CCCC'
    10647: "sex", # 2.8.5: 'reliquas VI legiones'
    10761: "Quīntus", # 2.9.4: 'Q. Titurius'
    11035: "Quīntum", # 2.11.3: 'Q. Pedium'
    11039: "Lūcium", # 2.11.3: 'L. Aurunculeium'
    11046: "Titum", # 2.11.3: 'T. Labienum'
    11311: "quīnque", # 2.13.2: 'milia passuum V abesset'
    11511: "sescentōs", # 2.15.1: 'DC obsides'
    11635: "decem", # 2.16.1: 'milibus passuum X abesse'
    11933: "ducentōs", # 2.18.2: 'passus circiter CC infimus'
    12003: "sex", # 2.19.2: 'VI legiones expeditas'
    12080: "sex", # 2.19.5: 'interim legiones VI quae'
    12505: "nōnae", # 2.23.1: 'Legionis VIIII. et X. milites'
    12508: "decimae", # 2.23.1: 'Legionis VIIII. et X. milites'
    12580: "ūndecima", # 2.23.3: 'duae legiones, XI. et VIII.'
    12583: "octāva", # 2.23.3: 'duae legiones, XI. et VIII.'
    12619: "duodecima", # 2.23.4: 'cornu legio XII. et'
    12627: "septima", # 2.23.4: 'non magno ab ea intervallo VII. constitisset'
    12830: "decimae", # 2.25.1: 'ab X. legionis cohortatione'
    12847: "duodecimae", # 2.25.1: 'XII. legionis'
    12884: "Pūbliō", # 2.25.1: 'P. Sextio'
    13022: "septimam", # 2.26.1: 'cum VII. legionem'
    13098: "Titus", # 2.26.4: 'T. Labienus'
    13115: "decimam", # 2.26.4: 'gererentur conspicatus X. legionem'
    13338: "sescentīs", # 2.28.2: 'ex DC ad tres senatores'
    13346: "sexāgintā", # 2.28.2: 'hominum milibus LX vix'
    13349: "quīngentōs", # 2.28.2: 'vix ad D, qui arma ferre possent'
    13452: "ducentōrum", # 2.29.3: 'amplius pedum CC relinquebatur'
    13512: "sex", # 2.29.4: 'ac praesidio VI milia'
    13567: "duodecim", # 2.30.2: 'vallo pedum XII'
    13570: "quīndecim", # 2.30.2: 'in circuitu XV milium'
    14026: "quattuor", # 2.33.5: 'hominum milibus IIII reliqui'
    14067: "quīnquāgintā trium", # 2.33.7: 'ad eum relatus est milium LIII'
    14072: "Pūbliō", # 2.34.1: 'P. Crasso'
    14206: "quīndecim", # 2.35.4: 'Caesaris dierum XV supplicatio'
    14226: "Servium", # 3.1.1: 'Ser. Galbam'
    14231: "duodecimā", # 3.1.1: 'cum legione XII. et'
    14793: "Pūblius", # 3.5.2: 'P. Sextius'
    14812: "Gāius", # 3.5.2: 'C. Volusenus'
    14921: "trīgintā", # 3.6.2: 'milibus amplius XXX'
    15081: "Pūblius", # 3.7.2: 'P. Crassus'
    15087: "septimā", # 3.7.2: 'cum legione VII. proximus'
    15121: "Titus", # 3.7.4: 'T. Terrasidius'
    15128: "Mārcus", # 3.7.4: 'M. Trebius'
    15135: "Quīntus", # 3.7.4: 'Q. Velanius'
    15139: "Titō", # 3.7.4: 'T. Silio'
    15297: "Pūblium", # 3.8.5: 'P. Crassum'
    15668: "Titum", # 3.11.1: 'T. Labienum'
    15715: "Pūblium", # 3.11.3: 'P. Crassum'
    15721: "duodecim", # 3.11.3: 'cohortibus legionariis XII et'
    15744: "Quīntum", # 3.11.4: 'Q. Titurium'
    15765: "Decimum", # 3.11.5: 'D. Brutum'
    15833: "duodecim", # 3.12.1: 'semper horarum XII spatio'
    16198: "ducentae vīgintī", # 3.14.2: 'circiter CCXX naves'
    16498: "quārtā", # 3.15.5: 'ab hora fere IIII'
    16599: "Quīntus", # 3.17.1: 'Q. Titurius'
    17115: "Pūblius", # 3.20.1: 'P. Crassus'
    17162: "Lūcius", # 3.20.1: 'L. Valerius'
    17173: "Lūcius", # 3.20.1: 'L. Manlius'
    17418: "sescentīs", # 3.22.1: 'cum DC devotis'
    17608: "Quīntō", # 3.23.5: 'Q. Sertorio'
    18029: "quīnquāgintā", # 3.26.6: 'ex milium L numero'
    18361: "Gnaeō", # 4.1.1: 'Cn. Pompeio'
    18365: "Mārcō", # 4.1.1: 'M. Crasso'
    18741: "centum", # 4.3.2: 'milia passuum C agri'
    19512: "octōgintā", # 4.10.2: 'milibus passuum LXXX in'
    19594: "duodecim", # 4.11.1: 'amplius passuum XII milibus'
    19699: "quattuor", # 4.11.4: 'milibus passuum IIII aquationis'
    19762: "quīnque", # 4.12.1: 'quorum erat V milium'
    19770: "octingentōs", # 4.12.1: 'non amplius DCCC equites'
    19853: "quattuor", # 4.12.3: 'interficiuntur IIII et LXX'
    19855: "septuāgintā", # 4.12.3: 'interficiuntur IIII et LXX'
    20110: "octō", # 4.14.1: 'VIII milium itinere'
    20296: "quadringentōrum trīgintā", # 4.15.3: 'numerus capitum CCCCXXX milium'
    20811: "decem", # 4.18.1: 'Diebus X'
    21031: "duodēvīgintī", # 4.19.4: 'diebus omnino XVIII trans'
    21210: "Gāium", # 4.21.1: 'C. Volusenum'
    21384: "quīntō", # 4.21.9: 'V die'
    21487: "octōgintā", # 4.22.3: 'Navibus circiter LXXX onerariis'
    21514: "duodēvīgintī", # 4.22.4: 'Huc accedebant XVIII onerariae'
    21525: "octō", # 4.22.4: 'milibus passuum VIII vento'
    21542: "Quīntō", # 4.22.5: 'Q. Titurio'
    21547: "Lūciō", # 4.22.5: 'L. Aurunculeio'
    21569: "Pūblium", # 4.22.6: 'P. Sulpicium'
    21594: "tertiā", # 4.23.1: 'III. fere vigilia'
    21624: "quārtā", # 4.23.2: 'hora diei circiter IIII.'
    21752: "septem", # 4.23.6: 'milia passuum VII ab'
    21973: "decimae", # 4.25.3: 'X legionis aquilam'
    22361: "duodēvīgintī", # 4.28.1: 'ventum naves XVIII'
    22760: "duodecim", # 4.31.3: 'XII navibus'
    22785: "septima", # 4.32.1: 'quae appellabatur VII.'
    23214: "trīgintā", # 4.35.1: 'equites circiter XXX'
    23359: "trecentī", # 4.37.1: 'milites circiter CCC atque'
    23409: "sex", # 4.37.2: 'circiter milia VI convenerunt'
    23434: "quattuor", # 4.37.3: 'amplius horis IIII fortissime'
    23469: "Titum", # 4.38.1: 'T. Labienum'
    23513: "Quīntus", # 4.38.3: 'Q. Titurius'
    23517: "Lūcius", # 4.38.3: 'L. Cotta'
    23581: "vīgintī", # 4.38.5: 'Caesaris dierum XX supplicatio'
    23590: "Lūciō", # 5.1.1: 'L. Domitio'
    23593: "Appiō", # 5.1.1: 'Ap. Claudio'
    23846: "duodētrīgintā", # 5.2.2: 'et longas XXVIII invenit'
    23893: "trīgintā", # 5.2.3: 'milium passuum XXX transmissum'
    23912: "quattuor", # 5.2.4: 'legionibus expeditis IIII et'
    23915: "octingentīs", # 5.2.4: 'et equitibus DCCC in'
    24179: "ducentīs", # 5.4.1: 'se cum CC obsidibus'
    24291: "sexāgintā", # 5.5.2: 'Ibi cognoscit LX naves'
    24599: "vīgintī quīnque", # 5.7.2: 'dies circiter XXV in'
    24993: "Quīntum", # 5.9.2: 'Q. Atrium'
    25004: "duodecim", # 5.9.2: 'passuum circiter XII hostium'
    25235: "quadrāgintā", # 5.11.2: 'amissis circiter XL navibus'
    25304: "decem", # 5.11.6: 'circiter dies X consumit'
    25375: "octōgintā", # 5.11.8: 'milia passuum LXXX'
    26849: "sexāgintā", # 5.23.4: 'numero LX'
    27001: "quīnque", # 5.24.4: 'cohortes V'
    27215: "quīndecim", # 5.26.1: 'Diebus circiter XV'
    29227: "centum vīgintī", # 5.40.2: 'turres admodum CXX excitantur'
    29500: "novem", # 5.42.1: 'vallo pedum IX et'
    29504: "quīndecim", # 5.42.1: 'fossa pedum XV hiberna'
    29564: "quīndecim", # 5.42.4: 'milium pedum XV in'
    30154: "ūndecimā", # 5.46.1: 'hora circiter XI diei'
    30161: "Mārcum", # 5.46.1: 'M. Crassum'
    30174: "vīgintī quīnque", # 5.46.1: 'milia passuum XXV'
    30263: "vīgintī", # 5.47.1: 'milia passuum XX procedit'
    30567: "sexāgintā", # 5.49.1: 'circiter milia LX'
    31124: "sexāgintā", # 5.53.1: 'abesset circiter LX'
    32862: "quīndecim", # 6.7.3: 'milibus passuum XV auxilia'
    35697: "sexāgintā", # 6.25.4: 'dierum iter LX processerit'
    37367: "trecentī", # 6.36.3: 'convaluerant, circiter CCC'
    38784: "sexāgintā", # 7.3.3: 'milium passuum circiter centum LX'
    39194: "Gnaeī", # 7.6.1: 'Cn. Pompei'
    39820: "Gāium", # 7.11.3: 'C. Trebonium'
    40138: "quadringentōs", # 7.13.1: 'equites circiter CCCC summittit'
    40439: "vīgintī", # 7.15.1: 'amplius XX urbes'
    40579: "sēdecim", # 7.16.1: 'milia passuum XVI'
    41524: "decem", # 7.21.2: 'X milia hominum'
    41860: "vīgintī quīnque", # 7.24.1: 'et diebus XXV aggerem'
    41864: "trecentōs trīgintā", # 7.24.1: 'latum pedes CCCXXX'
    41868: "octōgintā", # 7.24.1: 'altum pedes LXXX exstruxerunt'
    42474: "quadrāgintā", # 7.28.5: 'circiter milium XL'
    42477: "octingentī", # 7.28.5: 'vix DCCC, qui'
    43918: "trīgintā", # 7.38.1: 'passuum circiter XXX ab'
    44356: "vīgintī quīnque", # 7.40.4: 'milia passuum XXV agmen'
    45161: "mīlle ducentōs", # 7.46.1: 'MCC passus'
    45431: "octāvae", # 7.47.7: 'centurio legionis VIII'
    45864: "quadrāgintā sex", # 7.51.1: 'XLVI centurionibus'
    45889: "tertiae decimae", # 7.51.2: 'XIII legionis cohortes'
    48472: "ūndecim", # 7.69.6: 'instituebatur circuitus XI milia'
    48955: "octōgintā", # 7.72.4: 'quae pedes LXXX inter se distarent'
    49310: "trīgintā quīnque", # 7.75.2: 'milia XXXV'
    49346: "decem", # 7.75.3: 'Bellovacis X'
    49384: "quattuor", # 7.75.3: 'IIII milibus'
    49402: "trīgintā", # 7.75.4: 'XXX milia'
    49544: "octō", # 7.76.3: 'equitum VIII milibus'
    49549: "ducentīs quīnquāgintā", # 7.76.3: 'equitum VIII milibus et peditum circiter CCL'
    49822: "octōgintā", # 7.77.8: 'hominum milibus LXXX uno'
    50807: "sexāgintā", # 7.83.4: 'LX milia'
    51269: "quadrāgintā", # 7.87.3: 'coactis una XL cohortibus'
    52079: "Kalendās", # 8.2.1: 'Kal. Ianuarias'
    52088: "tertiam decimam", # 8.2.1: 'ad legionem XIII'
    52104: "ūndecimam", # 8.2.1: 'adiungit legionem XI'
    52345: "quadrāgēsimō", # 8.4.1: 'die XXXX'
    52386: "quārtam decimam", # 8.4.3: 'legiones XIIII et VI'
    52388: "sextam", # 8.4.3: 'legiones XIIII et VI'
    52997: "septimam", # 8.8.2: 'legiones VII, VIII, VIIII'
    52999: "octāvam", # 8.8.2: 'legiones VII, VIII, VIIII'
    53001: "nōnam", # 8.8.2: 'legiones VII, VIII, VIIII'
    53008: "ūndecimam", # 8.8.2: 'delectaeque iuventutis XI'
    53186: "duodecim", # 8.9.3: 'vallo pedum XII muniri'
    53468: "tertiam decimam", # 8.11.1: 'posset legionem XIII'
    53472: "Titō", # 8.11.1: 'T. Sextio'
    54009: "vīgintī", # 8.15.2: 'cognita Caesar XX cohortibus'
    55171: "Mārcum", # 8.24.2: 'M. Antonium'
    55181: "Gāium", # 8.24.2: 'C. Fabium'
    55187: "vīgintī quīnque", # 8.24.2: 'cum cohortibus XXV mittit'
    55203: "Gāium", # 8.24.2: 'C. Caninium'
    55230: "quīntam decimam", # 8.24.3: 'legionem autem XV'
    55496: "Gāius", # 8.27.1: 'C. Fabius'
    55885: "duodecim", # 8.29.4: 'amplius milibus XII aut'
    56397: "decem", # 8.35.1: 'ab oppido X milibus'
    56529: "duodecim", # 8.36.1: 'non amplius XII'
    56742: "Mārcum", # 8.38.1: 'M. Antonium'
    56748: "quīndecim", # 8.38.1: 'cum cohortibus XV in'
    56956: "Quīntum", # 8.39.4: 'Q. Calenum'
    57133: "trecentōrum", # 8.41.1: 'fere pedum CCC intervallo'
    57809: "Mārcō", # 8.46.4: 'M. Antonio'
    57813: "Gāiō", # 8.46.4: 'C. Trebonio'
    57817: "Pūbliō", # 8.46.4: 'P. Vatinio'
    58011: "Gāius", # 8.48.1: 'C. Volusenus'
    58285: "Lūciō", # 8.48.10: 'L. Paulo'
    58288: "Gāiō", # 8.48.10: 'C. Marcello'
    58425: "Mārcī", # 8.50.1: 'M. Antoni quaestoris'
    58461: "Mārcī", # 8.50.2: 'M. Antoni repulsa'
    58523: "Lūcium", # 8.50.4: 'L. Lentulum'
    58527: "Gāium", # 8.50.4: 'C. Marcellum'
    58541: "Serviō", # 8.50.4: 'ereptum Ser. Galbae consulatum'
    58671: "Titum", # 8.52.2: 'T. Labienum'
    58754: "Gāius", # 8.52.4: 'C. Curio'
    58928: "Gnaeō", # 8.54.1: 'Cn. Pompeio'
    58934: "Gāiō", # 8.54.1: 'C. Caesare'
    58947: "Gnaeus", # 8.54.2: 'Cn. Pompeius'
    59029: "Gāium", # 8.54.4: 'C. Trebonium'
    59039: "Gāium", # 8.54.4: 'C. Fabium'
    59084: "Gāium", # 8.55.1: 'C. Marcellum'
    59104: "Gnaeō", # 8.55.1: 'Cn. Pompeio'
}

UNSETTLED_PRINTED_MARKS: Dict[int, UnsettledMark] = {
    21988: UnsettledMark.OPENS, # 4.25.3: "eveniret, ' desilite"
    21990: UnsettledMark.CLOSES, # 4.25.3: "desilite', inquit"
    21994: UnsettledMark.OPENS, # 4.25.3: "inquit, ' milites"
}

# An override is for a word whose printed case looks it up wrong
WORK_SPECIFIC_PROPER_NOUN_OVERRIDES: Dict[int, WordInTheEditionsLettersAndProperNounState] = {
    2568: ('vergobretum', ProperNounState.YES), # 1.16.5: only capitalized in L&S and Morpheus
    34027: ('druidum', ProperNounState.YES), # 6.13.3: only capitalized in L&S and Morpheus
    34160: ('druidibus', ProperNounState.YES), # 6.13.8: only capitalized in L&S and Morpheus
    34190: ('druidum', ProperNounState.YES), # 6.13.9: only capitalized in L&S and Morpheus
    34532: ('druidibus', ProperNounState.YES), # 6.16.2: only capitalized in L&S and Morpheus
    34764: ('druidibus', ProperNounState.YES), # 6.18.1: only capitalized in L&S and Morpheus
    35070: ('druides', ProperNounState.YES), # 6.21.1: only capitalized in L&S and Morpheus
    35100: ('Lunam', ProperNounState.NO), # 6.21.2: the goddess, under luna in L&S, where Luna is a city of Etruria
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
