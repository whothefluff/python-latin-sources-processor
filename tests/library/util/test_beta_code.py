import re
from pathlib import Path

import pytest

from scripts.library.util.beta_code import in_greek_script

# Every Greek element of canonical-latinLit typed in beta code, in notes too, with the Greek script that two
# independent decoders give for it
_PAIRS = [line.split('\t') for line in (Path(__file__).parent.parent / 'fixtures' / 'beta_code' / 'pairs.tsv')
          .read_text(encoding='utf-8').splitlines()]


@pytest.mark.parametrize("beta_code, greek_script", [(beta_code, greek) for _, beta_code, greek in _PAIRS],
                         ids=[place for place, _, _ in _PAIRS])
def test_every_greek_element_of_the_corpus_in_beta_code_gets_its_greek_script(beta_code, greek_script):
    assert in_greek_script([beta_code], '1.1') == [greek_script]


@pytest.mark.parametrize("pieces", [["σύν τε δύ’ ἐρχομένω"], ["μουισ3ασ3αισ3τ στρατηγῶν"], ["ἡ ", "ᾱ"], ["; ", "·"]],
                         ids=["Greek letters", "a digit among Greek letters", "two pieces", "no letter"])
def test_a_text_without_a_latin_letter_stays_the_same(pieces):
    assert in_greek_script(pieces, '1.1') == pieces


@pytest.mark.parametrize("pieces, greek_script", [
    (["sa/rkes", "e)k", " th=s"], ["σάρκεσ", "ἐκ", " τῆς"]),
    (["kai\\ ", "TIS", " tw=n"], ["καὶ ", "ΤΙΣ", " τῶν"]),
    (["e", ")k"], ["ἐ", "κ"]),
    (["“", "a)ll'", "”"], ["“", "ἀλλ'", "”"]),
    (["ei)s*)aqh/nas"], ["εἰσἈθήνας"]),
], ids=["a sigma before another piece", "Latin capitals", "a letter that starts in one piece and ends in another",
        "a quotation's marks", "a sigma before an asterisk"])
def test_the_pieces_are_converted_together_each_with_the_letters_that_start_in_it(pieces, greek_script):
    assert in_greek_script(pieces, '1.1') == greek_script


@pytest.mark.parametrize("text, error", [
    ("τὰ περὶ τοῦ καθήκοντος q", "1.1 has Greek both in Greek script and in beta code, in 'καθήκοντος q', which can "
                                "only be the edition's mistake."),
    ("ΠΥΘΑΓOPIKH AΠΟΦΑΣΙΣ", "1.1 has Greek both in Greek script and in beta code, in 'ΠΥΘΑΓOPIKH AΠΟΦΑΣΙΣ', which can "
                           "only be the edition's mistake."),
    ("NAI KAI OY ΠYΘAΓOPIKON",
     "1.1 has Greek both in Greek script and in beta code, in 'NAI KAI', which can only be the edition's mistake."),
    ("ς ὅπως ἄν σοι φíλον ᾖ",
     "1.1 has Greek both in Greek script and in beta code, in 'σοι φíλον ᾖ', which can only be the edition's mistake."),
    ("e)pi\\ th=s a)swti/as tou=to diapefwnh/kamen: su\\ me\\n dapana=|s h(do/menos, e)gw\\ de\\ a)niw/menos. DAMAS "
     "SCOMBRVS: CTHTH MENNN a)swti/an a)swteu/h|",
     "1.1 has 'V' in beta code, in 'DAMAS SCOMBRVS: CTHTH', which no rule of beta code reads, so it can only be the "
     "edition's mistake."),
    ("i)de/a kritou= e(no\\s ou)k a)rkei= *K*A*T*A *M*K*N*E*P*P*N*A*U *T*I AV| *K*N*M*E nau=n e)steqei\\s eu(ri/skei "
     "to\\ mhde\\n a)dikei=n tu/xh|",
     "1.1 has 'V' in beta code, in '*T*I AV| *K*N*M*E', which no rule of beta code reads, so it can only be the "
     "edition's mistake."),
    (")/Agrippan;",
     "1.1 has ')' in beta code, in ')/Agrippan;', which no rule of beta code reads, so it can only be the edition's "
     "mistake."),
    ("ou(s3", "1.1 has '3' in beta code, in 'ou(s3', which no rule of beta code reads, so it can only be the edition's "
              "mistake."),
], ids=["a Latin letter after Greek ones", "Latin capitals among Greek ones", "Greek capitals among Latin ones",
        "an accented Latin letter among Greek ones", "a V", "a V before an iota subscript",
        "a breathing before a small letter", "a digit after an s but a 2"])
def test_greek_in_both_scripts_or_beta_code_that_no_rule_of_its_table_reads_raises(text, error):
    with pytest.raises(ValueError, match="^" + re.escape(error) + "$"):
        in_greek_script([text], '1.1')
