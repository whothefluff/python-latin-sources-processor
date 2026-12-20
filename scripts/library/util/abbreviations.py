from typing import Dict, FrozenSet

from scripts.common.macrons import strip_macrons

StemByWord = Dict[str, str]

# noinspection SpellCheckingInspection
NOMINA: Dict[str, StemByWord] = {
    "A": {"Aulus": "Aul", "Aula": "Aul", "Aule": "Aul"},
    "Agr": {"Agrippa": "Agripp"},
    "Ap": {"Appius": "Appi", "Appia": "Appi"},
    "AP": {"Appius": "Appi", "Appia": "Appi"},
    "Ar": {"Arruns": "Arrun"},
    "C": {"Gāius": "Gāi", "Gāia": "Gāi", "Cae": "Cae"},
    "Cn": {"Gnaeus": "Gnae", "Gnaea": "Gnae", "Cneve": "Cnev"},
    "CN": {"Gnaeus": "Gnae", "Gnaea": "Gnae", "Cneve": "Cnev"},
    "D": {"Decimus": "Decim", "Decima": "Decim"},
    "F": {"Faustus": "Faust", "Fausta": "Faust", "Fasti": "Fast"},
    "H": {"Hosta": "Host", "Hasti": "Hast"},
    "K": {"Caesō": "Caes"},
    "L": {"Lūcius": "Lūci", "Lūcia": "Lūci", "Lucie": "Luci"},
    "La": {"Lars": "Lar"},
    "Lr": {"Laris": "Lari"},
    "Lth": {"Lars": "Lar"},
    "M": {"Mārcus": "Mārc", "Mārcia": "Mārc", "Marce": "Marc"},
    "ꟿ": {"Mānius": "Māni", "Mānia": "Māni"},
    "M'": {"Mānius": "Māni", "Mānia": "Māni"},
    "Mai": {"Maio": "Mai"},
    "Mam": {"Māmercus": "Māmerc", "Māmerca": "Māmerc", "Mamarce": "Mamarc"},
    "Min": {"Mino": "Min"},
    "N": {"Numerius": "Numeri", "Numeria": "Numeri"},
    "O": {"Octāvius": "Octāvi", "Octāvia": "Octāvi"},
    "Oct": {"Octāvius": "Octāvi", "Octāvia": "Octāvi"},
    "Opet": {"Opiter": "Opiter"},
    "P": {"Pūblius": "Pūbli", "Pūblia": "Pūbli", "Puplie": "Pupli"},
    "Post": {"Postumus": "Postum", "Postuma": "Postum"},
    "Pro": {"Proculus": "Procul", "Procula": "Procul"},
    "Q": {"Quīntus": "Quīnt", "Quīnta": "Quīnt"},
    "Qu": {"Quīntus": "Quīnt", "Quīnta": "Quīnt"},
    "R": {"Ramtha": "Ramth"},
    "S": {"Spurius": "Spuri", "Spurie": "Spuri"},
    "Se": {"Sethre": "Sethr"},
    "Sec": {"Secunda": "Secund"},
    "Sept": {"Septimus": "Septim"},
    "Seq": {"Secunda": "Secund"},
    "Ser": {"Servius": "Servi", "Servia": "Servi"},
    "SER": {"Servius": "Servi", "Servia": "Servi"},
    "Sert": {"Sertor": "Sertor"},
    "Sex": {"Sextus": "Sext", "Sexta": "Sext"},
    "Sp": {"Spurius": "Spuri", "Spuria": "Spuri"},
    "St": {"Stātius": "Stāti", "Stātia": "Stāti"},
    "T": {"Titus": "Tit", "Titia": "Titi", "Tite": "Tit"},
    "Th": {"Thana": "Than"},
    "Thx": {"Tanaquil": "Tanaquil"},
    "Ti": {"Tiberius": "Tiberi", "Tiberia": "Tiberi"},
    "V": {"Vībius": "Vībi", "Vībia": "Vībi", "Vipie": "Vipi"},
    "Vl": {"Vel": "Vel"},
    "Vol": {"Volesus": "Voles", "Volusa": "Volus"},
    "Vop": {"Vopiscus": "Vopisc", "Vopisca": "Vopisc"},
    "Vth": {"Velthur": "Velthur"},
}

# noinspection SpellCheckingInspection
OFFICES_AND_GREETING_WORDS: Dict[str, StemByWord] = {
    "COS": {"cōnsul": "cōnsul"},
    "COSS": {"cōnsul": "cōnsul"},
    "CVR": {"curūlis": "curūl"},
    "D": {"dīcō": "dīc"},
    "DES": {"dēsignātus": "dēsignāt"},
    "DESIG": {"dēsignātus": "dēsignāt"},
    "DIC": {"dictātor": "dictātor", "dīcō": "dīc"},
    "F": {"fīlius": "fīli"},
    "IMP": {"imperātor": "imperātor"},
    "ITER": {"iterum": "iterum"},
    "LEG": {"lēgātus": "lēgāt"},
    "MAX": {"maximus": "maxim"},
    "P": {"plūrimus": "plūrim"},
    "pl": {"plēbs": "plēb"},
    "PL": {"plēbs": "plēb"},
    "PLVR": {"plūrimus": "plūrim"},
    "PONT": {"pontifex": "pontif"},
    "PR": {"praetor": "praetor"},
    "PRAET": {"praetor": "praetor"},
    "PROCOS": {"prōcōnsul": "prōcōnsul"},
    "PROPR": {"prōpraetor": "prōpraetor"},
    "PROQ": {"prōquaestor": "prōquaestor"},
    "S": {"salūs": "salūt"},
    "tr": {"tribūnus": "tribūn"},
    "TR": {"tribūnus": "tribūn"},
    "TRIB": {"tribūnus": "tribūn", "tribūnicius": "tribūn"},
    "VRB": {"urbānus": "urbān"},
}

DIALOGUE_SPEAKERS: Dict[str, StemByWord] = {
    "ATT": {"Atticus": "Attic"},
    "C": {"Cicerō": "Cicer"},
    "CIC": {"Cicerō": "Cicer"},
    "L": {"Laelius": "Laeli"},
    "LUC": {"Lūcullus": "Lūcull"},
    "M": {"Mānīlius": "Mānīli", "Mummius": "Mummi"},
    "P": {"Pater": "Pat"},
    "PH": {"Philus": "Phil"},
    "S": {"Scīpiō": "Scīpi"},
    "SC": {"Scīpiō": "Scīpi"},
    "VA": {"Varrō": "Varr"},
}

# noinspection SpellCheckingInspection
DATE_WORDS: Dict[str, StemByWord] = {
    "Id": {"Īdūs": "Īd"},
    "id": {"Īdūs": "Īd"},
    "Non": {"Nōnae": "Nōn"},
    "non": {"Nōnae": "Nōn"},
}

# Each is also a whole word before a period somewhere in the corpus: the pronoun id, the adverb nōn
KNOWN_ABBREVIATIONS_THAT_SPELL_A_WORD: FrozenSet[str] = frozenset({"Id", "id", "Non", "non"})

KNOWN_ABBREVIATIONS = {*NOMINA, *OFFICES_AND_GREETING_WORDS, *DIALOGUE_SPEAKERS, *DATE_WORDS}

STEMS_BY_ABBREVIATION: Dict[str, FrozenSet[str]] = {
    abbreviation: frozenset(stem for words in (NOMINA, OFFICES_AND_GREETING_WORDS, DIALOGUE_SPEAKERS, DATE_WORDS)
                            if abbreviation in words for stem in words[abbreviation].values())
    for abbreviation in KNOWN_ABBREVIATIONS}


def starts_with_a_stem_of(abbreviation: str, expansion: str) -> bool:
    """Returns whether the expansion starts with a stem of one of the abbreviation's words, macrons and case aside"""
    return any(strip_macrons(expansion).lower().startswith(strip_macrons(stem).lower())
               for stem in STEMS_BY_ABBREVIATION[abbreviation])
