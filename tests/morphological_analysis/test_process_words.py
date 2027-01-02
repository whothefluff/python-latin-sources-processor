import os
import re
from pathlib import Path

import pandas as pd
import pytest
import requests

from scripts.common import publishing
from scripts.common.publishing import UNFINISHED_PUBLICATION, publish
from scripts.morphological_analysis import process_morpheus_perseids_api
from scripts.morphological_analysis.process_morpheus_perseids_api import (
    MorphologicalAnalyzer, Reading, RuledOutReadings, ValidationFailed, WordsWithoutAnalysis,
)
from scripts.morphological_analysis.process_morpheus_perseids_api_aux.overrides import ReadingRule


def _verb(stem, suffix, person="3rd"):
    return {"term": {"stem": {"$": stem}, "suff": {"$": suffix}}, "pofs": {"$": "verb"}, "mood": {"$": "indicative"},
            "tense": {"$": "present"}, "voice": {"$": "active"}, "num": {"$": "singular"}, "pers": {"$": person},
            "stemtype": {"$": "conj3"}}


def _body(headword, *inflections):
    return {"rest": {"entry": {"dict": {"hdwd": {"$": headword}, "pofs": {"$": "verb"}}, "infl": list(inflections)}}}


def _answer(*bodies):
    return {"RDF": {"Annotation": {"Body": list(bodies)}} if bodies else {"Annotation": {}}}


class _Response:
    def __init__(self, status_code, analysis):
        self.status_code = status_code
        self.analysis = analysis

    def json(self):
        return self.analysis


# est is analyzed, ferunt's analysis has no person, sunt and voluit get no analysis written, and Morpheus knows no
# other word
_MORPHEUS = {
    "est": _answer(_body("sum1", _verb("es", "t"))),
    "sunt": _answer(_body("sum1", _verb("s", "unt")), {"about": "urn:uuid:idm0"}),
    "voluit": _answer(_body("volvo", _verb("volv", "it"))),
    "ferunt": _answer(_body("fero", _verb("fer", "unt", person=""))),
}


@pytest.fixture
def morpheus(monkeypatch):
    """Returns the spellings of each request to Morpheus, in order. A request with et gets a 500."""
    requested = []

    def post(url, params, json, timeout):
        requested.append(json)
        return _Response(500, None) if "et" in json else _Response(201, [_MORPHEUS.get(word, _answer())
                                                                         for word in json])

    monkeypatch.setattr(requests, "post", post)
    return requested


def _library(project_root, words, **other_columns):
    work_contents = project_root / "output" / "library" / "work_contents.csv"
    work_contents.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"word": words, **other_columns}).to_csv(work_contents, index=False)


@pytest.fixture
def analyzer(morpheus, tmp_path):
    _library(tmp_path, ["est", "fictum", "sunt", "voluit"])
    return MorphologicalAnalyzer(str(tmp_path))


def test_the_words_without_an_analysis_written_fail_the_run_after_the_last_word(analyzer):
    with pytest.raises(WordsWithoutAnalysis) as raised:
        analyzer.process_words()

    assert raised.value.reasons_by_word == {
        "sunt": "Analysis 1 of 'sunt' has no 'rest'",
        "voluit": "every analysis was dropped",
    }
    assert sorted(map(tuple, pd.read_csv(analyzer.details_file, dtype=str, keep_default_na=False).values)) == [
        ("est", "0", "sum1", "", "False"), ("fictum", "0", "", "", "False")]


def test_a_word_that_a_rule_is_for_and_that_gets_no_reading_fails_the_run(monkeypatch, morpheus, tmp_path):
    monkeypatch.setattr(process_morpheus_perseids_api, "FORMS", (ReadingRule(
        headword="fingo", match={"stemtype": "pp4"}, changes={"gender": "neuter"}, words=frozenset({"fictum"})),))
    _library(tmp_path, ["est", "fictum"])
    analyzer = MorphologicalAnalyzer(str(tmp_path))

    with pytest.raises(WordsWithoutAnalysis) as raised:
        analyzer.process_words()

    assert raised.value.reasons_by_word == {
        "fictum": "Rules in FORMS change nothing for 'fictum': fingo {'stemtype': 'pp4'}: none of the word's readings "
                  "has its values"}
    assert sorted(map(tuple, pd.read_csv(analyzer.details_file, dtype=str, keep_default_na=False).values)) == [
        ("est", "0", "sum1", "", "False")]


def test_a_rule_for_a_word_whose_readings_are_its_hosts_without_the_enclitic_finds_them_there(monkeypatch, tmp_path):
    monkeypatch.setattr(process_morpheus_perseids_api, "FORMS", (ReadingRule(
        headword="volo1", match={"tense": "present"}, changes={"person": "1st"}, words=frozenset({"voluitque"})),))
    volvo = {"dict": {"hdwd": {"$": "volvo"}, "pofs": {"$": "verb"}}, "infl": _verb("volv", "it")}
    volo = {"dict": {"hdwd": {"$": "volo1"}, "pofs": {"$": "verb"}}, "infl": _verb("volu", "it")}

    assert _written(monkeypatch, tmp_path, "voluitque", {"voluitque": [volvo], "voluit": [volo]}) == (
        [("voluitque", "0", "volo1", "")], [("voluitque", "0", "verb")])


def test_the_words_are_divided_among_requests(monkeypatch, morpheus, tmp_path):
    monkeypatch.setattr(MorphologicalAnalyzer, "WORDS_PER_REQUEST", 2)
    _library(tmp_path, ["arma", "est", "fictum"])

    analyzer = MorphologicalAnalyzer(str(tmp_path))
    analyzer.process_words()

    assert morpheus == [["arma", "Arma", "est", "Est"], ["fictum", "Fictum"]]
    assert analyzer.processed_forms == {"arma", "est", "fictum"}


def _outputs(project_root):
    return {path.name: path.read_bytes() for path in (project_root / "output" / "morphological_analysis").iterdir()}


def test_a_run_adds_the_new_words_analyses_to_the_outputs(morpheus, tmp_path):
    _library(tmp_path, ["est"])
    process_morpheus_perseids_api.analyze(str(tmp_path))
    _library(tmp_path, ["est", "fictum"])
    morpheus.clear()

    process_morpheus_perseids_api.analyze(str(tmp_path))

    assert morpheus == [["fictum", "Fictum"]]
    assert sorted(_outputs(tmp_path)) == ["morphological_detail_inflections.csv", "morphological_details.csv"]
    assert sorted(map(tuple, pd.read_csv(tmp_path / "output" / "morphological_analysis" / "morphological_details.csv",
                                         dtype=str, keep_default_na=False).values)) == [
        ("est", "0", "sum1", "", "False"), ("fictum", "0", "", "", "False")]


def test_a_run_with_no_new_form_but_an_enclitic_analyzed_by_hand_makes_no_request(morpheus, tmp_path):
    _library(tmp_path, ["estque"])
    process_morpheus_perseids_api.analyze(str(tmp_path))
    _library(tmp_path, ["estque"], enclitic=["que"])
    morpheus.clear()

    process_morpheus_perseids_api.analyze(str(tmp_path))

    assert morpheus == []
    assert ("-que", "0", "que", "") in _items_written(
        tmp_path / "output" / "morphological_analysis" / "morphological_details.csv")


@pytest.mark.parametrize("word, error, message", [
    ("et", RuntimeError, "Morpheus answered the words from 'et' to 'Fictum' with status 500"),
    ("voluit", WordsWithoutAnalysis, "1 words have no analysis written"),
    ("ferunt", ValueError, "Found 1 issues"),
], ids=["a request that fails", "a word without an analysis", "an analysis that fails validation"])
def test_a_run_that_fails_leaves_the_outputs_as_they_were(morpheus, tmp_path, word, error, message):
    _library(tmp_path, ["est"])
    process_morpheus_perseids_api.analyze(str(tmp_path))
    before = _outputs(tmp_path)
    _library(tmp_path, ["est", "fictum", word])

    with pytest.raises(error, match=message):
        process_morpheus_perseids_api.analyze(str(tmp_path))
    assert _outputs(tmp_path) == before


def test_outputs_with_other_columns_are_refused_before_any_request(morpheus, tmp_path):
    _library(tmp_path, ["est"])
    process_morpheus_perseids_api.analyze(str(tmp_path))
    details_file = tmp_path / "output" / "morphological_analysis" / "morphological_details.csv"
    pd.read_csv(details_file, dtype=str, keep_default_na=False).drop(columns="isNumberWord").to_csv(details_file,
                                                                                                    index=False)
    before = _outputs(tmp_path)
    _library(tmp_path, ["est", "fictum"])
    morpheus.clear()

    with pytest.raises(ValueError, match="isNumberWord"):
        process_morpheus_perseids_api.analyze(str(tmp_path))

    assert morpheus == []
    assert _outputs(tmp_path) == before


def test_a_library_whose_publication_couldnt_be_undone_isnt_analyzed(monkeypatch, morpheus, tmp_path):
    _library(tmp_path, ["est"])
    process_morpheus_perseids_api.analyze(str(tmp_path))
    before = _outputs(tmp_path)
    # The library has works.csv but not work_contents.csv. A publication of both fails to move works.csv in, and then
    # to remove the work_contents.csv it added: the library is left with the old works.csv and the new contents
    library = tmp_path / "output" / "library"
    (library / "work_contents.csv").unlink()
    (library / "works.csv").write_text("id,name\n", encoding="utf-8")
    _library(tmp_path / "next", ["est", "fictum"])
    (tmp_path / "next" / "output" / "library" / "works.csv").write_text("id,name\nw,Carmen\n", encoding="utf-8")
    rename = os.replace
    unlink = Path.unlink

    def replace(source, target):
        if Path(source).name == ".works.csv.new":
            raise PermissionError(f"{target} is open in another program")
        rename(source, target)

    def unlink_all_but_the_contents(path, missing_ok=False):
        if path == library / "work_contents.csv":
            raise PermissionError(f"{path} is open in another program")
        unlink(path, missing_ok=missing_ok)

    with monkeypatch.context() as failing:
        failing.setattr(publishing.os, "replace", replace)
        failing.setattr(Path, "unlink", unlink_all_but_the_contents)
        with pytest.raises(OSError, match="couldn't be undone"):
            publish(tmp_path / "next" / "output" / "library", library)
    assert sorted(path.name for path in library.iterdir()) == [UNFINISHED_PUBLICATION, "work_contents.csv", "works.csv"]
    morpheus.clear()

    with pytest.raises(FileExistsError, match=re.escape(f"{library / UNFINISHED_PUBLICATION}:\nA publication into "
                                                        f"{library} didn't finish")):
        process_morpheus_perseids_api.analyze(str(tmp_path))
    assert morpheus == []
    assert _outputs(tmp_path) == before


_EXCLAMATION_HERCULES = {"dict": {"hdwd": {"$": "Hercules"}, "pofs": {"$": "exclamation"}},
                         "infl": {"term": {"stem": {"$": "hercu^le_s"}}, "pofs": {"$": "exclamation"},
                                  "stemtype": {"$": "exclam"}, "morph": {"$": "indeclform"}}}
_NOUN_HERCULES = {"dict": {"hdwd": {"$": "Hercules"}, "pofs": {"$": "noun"}, "decl": {"$": "3rd"},
                           "gend": {"$": "masculine"}},
                  "infl": {"term": {"stem": {"$": "Hercul"}, "suff": {"$": "e_s"}}, "pofs": {"$": "noun"},
                           "decl": {"$": "3rd"}, "case": {"$": "nominative"}, "gend": {"$": "masculine"},
                           "num": {"$": "singular"}, "stemtype": {"$": "es_is"}}}


def _morpheus_answering(monkeypatch, entries_by_spelling):
    """Makes Morpheus answer each spelling with its entries, each body with an id of its own."""
    def answer_to(spelling):
        return _answer(*({"about": f"urn:uuid:{spelling}{i}", "rest": {"entry": entry}}
                         for i, entry in enumerate(entries_by_spelling.get(spelling, []))))

    monkeypatch.setattr(requests, "post",
                        lambda url, params, json, timeout: _Response(201, [answer_to(spelling) for spelling in json]))


def _items_written(details_file):
    """Returns the form, item, headword and sublemma of each item in the details file."""
    details = pd.read_csv(details_file, dtype=str, keep_default_na=False)
    return sorted(zip(details["form"], details["item"], details["dictionaryRef"], details["sublemma"]))


def _written(monkeypatch, tmp_path, word, entries_by_spelling):
    """Returns the items written for word, and each reading's form, item and part of speech, when Morpheus answers
    each spelling with its entries."""
    _morpheus_answering(monkeypatch, entries_by_spelling)
    _library(tmp_path, [word])
    analyzer = MorphologicalAnalyzer(str(tmp_path))
    analyzer.process_words()
    inflections = pd.read_csv(analyzer.inflections_file, dtype=str, keep_default_na=False)
    return (_items_written(analyzer.details_file),
            sorted(zip(inflections["form"], inflections["item"], inflections["partOfSpeech"])))


def _items_of(monkeypatch, tmp_path, word, entries_by_spelling):
    """Returns the items written for word when Morpheus answers each spelling with its entries."""
    return _written(monkeypatch, tmp_path, word, entries_by_spelling)[0]


def test_entries_of_the_two_spellings_that_only_share_a_headword_are_both_kept(monkeypatch, tmp_path):
    assert _items_of(monkeypatch, tmp_path, "hercules", {"hercules": [_EXCLAMATION_HERCULES],
                                                         "Hercules": [_NOUN_HERCULES]}) == [
        ("Hercules", "1", "Hercules", ""), ("hercules", "0", "Hercules", "")]


def test_an_entry_under_a_headword_that_only_the_capitalized_answer_has_is_kept_whole(monkeypatch, tmp_path):
    # Venere is the ablative of Venus, venere a perfect of venio and a present of venor
    venio = {"dict": {"hdwd": {"$": "venio"}, "pofs": {"$": "verb"}},
             "infl": {"term": {"stem": {"$": "ve_n"}, "suff": {"$": "e_re"}}, "pofs": {"$": "verb"},
                      "mood": {"$": "indicative"}, "num": {"$": "plural"}, "pers": {"$": "3rd"},
                      "tense": {"$": "perfect"}, "voice": {"$": "active"}, "stemtype": {"$": "perfstem"},
                      "morph": {"$": "poetic"}}}
    venor = {"dict": {"hdwd": {"$": "venor"}, "pofs": {"$": "verb"}},
             "infl": {"term": {"stem": {"$": "ve_n"}, "suff": {"$": "e_re"}}, "pofs": {"$": "verb"},
                      "mood": {"$": "subjunctive"}, "num": {"$": "singular"}, "pers": {"$": "2nd"},
                      "tense": {"$": "present"}, "voice": {"$": "passive"}, "stemtype": {"$": "conj1"},
                      "derivtype": {"$": "are_vb"}}}
    venus = {"dict": {"hdwd": {"$": "Venus"}, "pofs": {"$": "noun"}, "decl": {"$": "3rd"}, "gend": {"$": "feminine"}},
             "infl": {"term": {"stem": {"$": "Ve^n"}, "suff": {"$": "ere"}}, "pofs": {"$": "noun"},
                      "decl": {"$": "3rd"}, "case": {"$": "ablative"}, "gend": {"$": "feminine"},
                      "num": {"$": "singular"}, "stemtype": {"$": "us_eris"}}}

    assert _written(monkeypatch, tmp_path, "venere", {"venere": [venio, venor], "Venere": [venus]}) == (
        [("Venere", "2", "Venus", ""), ("venere", "0", "venio", ""), ("venere", "1", "venor", "")],
        [("Venere", "2", "noun"), ("venere", "0", "verb"), ("venere", "1", "verb")])


def test_an_entry_that_both_spellings_give_is_kept_once(monkeypatch, tmp_path):
    assert _items_of(monkeypatch, tmp_path, "hercules", {"hercules": [_NOUN_HERCULES],
                                                         "Hercules": [_NOUN_HERCULES]}) == [
        ("Hercules", "0", "Hercules", "")]


def test_a_capitalized_headword_gains_only_the_readings_that_the_lowercase_answer_lacks(monkeypatch, tmp_path):
    # Morpheus answers Hercules with one entry that holds the noun and the exclamation that hercules gives
    noun_and_exclamation = dict(_NOUN_HERCULES, infl=[_NOUN_HERCULES["infl"], _EXCLAMATION_HERCULES["infl"]])

    assert _written(monkeypatch, tmp_path, "hercules", {"hercules": [_EXCLAMATION_HERCULES],
                                                        "Hercules": [noun_and_exclamation]}) == (
        [("Hercules", "1", "Hercules", ""), ("hercules", "0", "Hercules", "")],
        [("Hercules", "1", "noun"), ("hercules", "0", "interjection")])


def test_a_stem_that_differs_only_in_case_gives_no_second_reading(monkeypatch, tmp_path):
    # Hymenaeus has a stem for the god and one for the song and the wedding
    def noun(stem):
        return {"term": {"stem": {"$": stem}, "suff": {"$": "us"}}, "pofs": {"$": "noun"}, "decl": {"$": "2nd"},
                "case": {"$": "nominative"}, "gend": {"$": "masculine"}, "num": {"$": "singular"},
                "stemtype": {"$": "us_i"}}

    hymenaeus = {"hdwd": {"$": "Hymenaeus"}, "pofs": {"$": "noun"}, "decl": {"$": "2nd"}, "gend": {"$": "masculine"}}

    assert _written(monkeypatch, tmp_path, "Hymenaeus", {
        "hymenaeus": [{"dict": hymenaeus, "infl": noun("hyme^nae")}],
        "Hymenaeus": [{"dict": hymenaeus, "infl": [noun("Hyme^nae"), noun("hyme^nae")]}]}) == (
        [("Hymenaeus", "0", "Hymenaeus", "")],
        [("Hymenaeus", "0", "noun")])


def test_a_reading_that_another_headword_has_is_still_new_under_its_own(monkeypatch, tmp_path):
    # A constructed answer: a common noun of the 4th declension, and a name spelled like it whose genitive the
    # lowercase answer has too, so that only the case of their stems tells their nominatives apart
    def noun(stem, suffix, case):
        return {"term": {"stem": {"$": stem}, "suff": {"$": suffix}}, "pofs": {"$": "noun"}, "decl": {"$": "4th"},
                "case": {"$": case}, "gend": {"$": "masculine"}, "num": {"$": "singular"},
                "stemtype": {"$": "us_us"}}

    def entry(headword, *inflections):
        return {"dict": {"hdwd": {"$": headword}, "pofs": {"$": "noun"}, "decl": {"$": "4th"},
                         "gend": {"$": "masculine"}},
                "infl": list(inflections)}

    assert _items_of(monkeypatch, tmp_path, "fluctus", {
        "fluctus": [entry("fluctus", noun("fluct", "us", "nominative")),
                    entry("Fluctus2", noun("fluct", "u_s", "genitive"))],
        "Fluctus": [entry("Fluctus2", noun("Fluct", "us", "nominative"))]}) == [
        ("Fluctus", "1", "Fluctus2", ""), ("Fluctus", "2", "Fluctus2", ""), ("fluctus", "0", "fluctus", "")]


def test_a_lowercase_headword_has_only_the_readings_of_the_lowercase_answer(monkeypatch, tmp_path):
    adjective = {"term": {"stem": {"$": "nov"}, "suff": {"$": "ae"}}, "pofs": {"$": "adjective"},
                 "decl": {"$": "1st & 2nd"}, "case": {"$": "nominative"}, "gend": {"$": "feminine"},
                 "num": {"$": "plural"}, "stemtype": {"$": "us_a_um"}}
    shops = {"term": {"stem": {"$": "Nov"}, "suff": {"$": "ae"}}, "pofs": {"$": "noun"}, "decl": {"$": "1st"},
             "case": {"$": "nominative"}, "gend": {"$": "feminine"}, "num": {"$": "plural"},
             "stemtype": {"$": "a_ae"}}
    novus = {"dict": {"hdwd": {"$": "novus"}, "pofs": {"$": "adjective"}}, "infl": adjective}

    assert _items_of(monkeypatch, tmp_path, "novae", {
        "novae": [novus],
        "Novae": [{"dict": {"hdwd": {"$": "novus"}, "pofs": {"$": "noun"}}, "infl": [adjective, shops]}]}) == [
        ("novae", "0", "novus", "")]


def test_a_detached_enclitic_is_no_number_word(morpheus, tmp_path):
    _library(tmp_path, ["estque"], enclitic=["que"])

    process_morpheus_perseids_api.analyze(str(tmp_path))

    details = pd.read_csv(tmp_path / "output" / "morphological_analysis" / "morphological_details.csv", dtype=str,
                          keep_default_na=False)
    assert dict(zip(details["form"], details["isNumberWord"])) == {"-que": "False", "estque": "False"}


_FEMININE_NOMINATIVE = {"case": {"$": "nominative"}, "gend": {"$": "feminine"}, "num": {"$": "singular"}}
_DUCENTI = {"dict": {"hdwd": {"$": "ducenti"}, "pofs": {"$": "adjective"}},
            "infl": {"term": {"stem": {"$": "du^cent"}, "suff": {"$": "a"}}, "pofs": {"$": "adjective"},
                     "decl": {"$": "1st & 2nd"}, "stemtype": {"$": "us_a_um"}, **_FEMININE_NOMINATIVE}}
_QUADRAGINTA = {"dict": {"hdwd": {"$": "quadraginta"}, "pofs": {"$": "numeral"}},
                "infl": {"term": {"stem": {"$": "quadra_ginta_"}}, "pofs": {"$": "numeral"},
                         "stemtype": {"$": "indecl"}}}
_ET = {"dict": {"hdwd": {"$": "et"}, "pofs": {"$": "conjunction"}},
       "infl": {"term": {"stem": {"$": "et"}}, "pofs": {"$": "conjunction"}, "stemtype": {"$": "conj"}}}
_DECIMA = {"dict": {"hdwd": {"$": "decima"}, "pofs": {"$": "noun"}},
           "infl": {"term": {"stem": {"$": "de^cim"}, "suff": {"$": "a"}}, "pofs": {"$": "noun"},
                    "decl": {"$": "1st"}, "stemtype": {"$": "a_ae"}, **_FEMININE_NOMINATIVE}}


def _library_with_a_numeral(project_root, words, expansion):
    """Writes a library with the words, and with the numeral I under an expansion of any value."""
    _library(project_root, [*words, "I"], tokenType=[1] * len(words) + [3], expansion=[""] * len(words) + [expansion])


@pytest.fixture
def outputs_of_a_first_run(monkeypatch, tmp_path):
    """Returns the output files of a run over a text with the words ducenta, et and decima, and with no numeral."""
    _morpheus_answering(monkeypatch, {"ducenta": [_DUCENTI], "ducenta quadraginta": [_DUCENTI],
                                      "quadraginta": [_QUADRAGINTA], "et": [_ET], "decima": [_DECIMA]})
    _library(tmp_path, ["ducenta", "et", "decima"])
    process_morpheus_perseids_api.analyze(str(tmp_path))
    return _outputs(tmp_path)


def test_a_word_of_the_text_can_be_in_a_later_numeral_as_a_number_word(outputs_of_a_first_run, tmp_path):
    _library_with_a_numeral(tmp_path, ["ducenta", "et", "decima"], "ducenta quadrāgintā")

    process_morpheus_perseids_api.analyze(str(tmp_path))

    details = pd.read_csv(tmp_path / "output" / "morphological_analysis" / "morphological_details.csv", dtype=str,
                          keep_default_na=False)
    assert dict(zip(details["form"], details["isNumberWord"])) == {
        "ducenta": "True", "et": "False", "decima": "False", "i": "False", "ducenta quadraginta": "True",
        "quadraginta": "True"}


@pytest.mark.parametrize("expansion, word", [("ducenta et quadrāgintā", "et"), ("decima", "decima")],
                         ids=["in a numeral of several words", "in a numeral of one word"])
def test_a_word_of_the_text_that_is_no_number_word_stops_the_run_of_a_later_numeral(outputs_of_a_first_run, tmp_path,
                                                                                    caplog, expansion, word):
    _library_with_a_numeral(tmp_path, ["ducenta", "et", "decima"], expansion)

    with pytest.raises(ValidationFailed, match="Found 1 issues"):
        process_morpheus_perseids_api.analyze(str(tmp_path))

    assert f"WORD-OF-A-NUMERAL '{word}'" in caplog.text
    assert _outputs(tmp_path) == outputs_of_a_first_run


def test_a_word_of_a_numeral_that_morpheus_doesnt_know_is_written_as_unknown(outputs_of_a_first_run, tmp_path):
    _library_with_a_numeral(tmp_path, ["ducenta", "et", "decima"], "ducenta octo")

    process_morpheus_perseids_api.analyze(str(tmp_path))

    assert ("octo", "0", "", "") in _items_written(
        tmp_path / "output" / "morphological_analysis" / "morphological_details.csv")


#: The case and number of each reading in ae of a feminine of the 1st declension
_READINGS_IN_AE = [("genitive", "singular"), ("dative", "singular"), ("nominative", "plural"), ("vocative", "plural")]


def _first_declension_entry(headword, stem, readings, sublemma=""):
    """Returns one of Morpheus's entries of a feminine noun of the 1st declension, with a reading in ae for each case
    and number, and its sublemma when L&S gives it inside the headword's entry."""
    return {"dict": {"hdwd": {"$": headword}, **({"sublemma": {"$": sublemma}} if sublemma else {}),
                     "pofs": {"$": "noun"}, "decl": {"$": "1st"}, "gend": {"$": "feminine"}},
            "infl": [{"term": {"stem": {"$": stem}, "suff": {"$": "ae"}}, "pofs": {"$": "noun"}, "decl": {"$": "1st"},
                      "case": {"$": case}, "gend": {"$": "feminine"}, "num": {"$": number}, "stemtype": {"$": "a_ae"}}
                     for case, number in readings]}


def _inflections_written(project_root):
    """Returns each reading's form, item, stem, case and number in the output files, in their order."""
    inflections = pd.read_csv(project_root / "output" / "morphological_analysis" /
                              "morphological_detail_inflections.csv", dtype=str, keep_default_na=False)
    return list(zip(inflections["form"], inflections["item"], inflections["stem"], inflections["case"],
                    inflections["number"]))


def test_a_capitalized_sublemma_that_only_the_capitalized_answer_has_is_kept_whole(monkeypatch, tmp_path):
    # Morpheus's answers: the form horae is hora1's, the hour, and Horae is also a form of Hora2 and Ora2, two
    # entries of Hersilia as a goddess, and of the Hours, a sublemma in hora1's entry. A lowercase horae in a text is
    # the hour alone
    hora = _first_declension_entry("hora1", "ho_r", _READINGS_IN_AE)
    _morpheus_answering(monkeypatch, {
        "horae": [hora],
        "Horae": [_first_declension_entry("Hora2", "Ho_^r", _READINGS_IN_AE),
                  _first_declension_entry("Ora2", "Ho^r", _READINGS_IN_AE), hora,
                  _first_declension_entry("hora1", "Ho_r", _READINGS_IN_AE[2:], sublemma="Horae")]})
    _library(tmp_path, ["horae"])

    process_morpheus_perseids_api.analyze(str(tmp_path))

    assert _items_written(tmp_path / "output" / "morphological_analysis" / "morphological_details.csv") == [
        ("Horae", "1", "Hora2", ""), ("Horae", "2", "Ora2", ""), ("Horae", "3", "hora1", "Horae"),
        ("horae", "0", "hora1", "")]
    assert [reading for reading in _inflections_written(tmp_path) if reading[1] in ("0", "3")] == [
        ("horae", "0", "hōr", "genitive", "singular"), ("horae", "0", "hōr", "dative", "singular"),
        ("horae", "0", "hōr", "nominative", "plural"), ("horae", "0", "hōr", "vocative", "plural"),
        ("Horae", "3", "Hōr", "nominative", "plural"), ("Horae", "3", "Hōr", "vocative", "plural")]


def test_a_capitalized_sublemma_gains_only_the_readings_that_the_lowercase_answer_lacks(monkeypatch, tmp_path):
    # A constructed answer: Horae with hora1's lowercase stem, so that both answers have it. Only the capitalized one
    # gives it the vocative, which the lowercase one gives hora1's own lemma
    hora = _first_declension_entry("hora1", "ho_r", _READINGS_IN_AE)

    assert _items_of(monkeypatch, tmp_path, "horae", {
        "horae": [hora, _first_declension_entry("hora1", "ho_r", _READINGS_IN_AE[2:3], sublemma="Horae")],
        "Horae": [hora, _first_declension_entry("hora1", "ho_r", _READINGS_IN_AE[2:], sublemma="Horae")]}) == [
        ("Horae", "1", "hora1", "Horae"), ("Horae", "2", "hora1", "Horae"), ("horae", "0", "hora1", "")]
    assert [reading for reading in _inflections_written(tmp_path) if reading[0] == "Horae"] == [
        ("Horae", "1", "hōr", "nominative", "plural"), ("Horae", "2", "hōr", "vocative", "plural")]


def test_both_spellings_of_a_common_vowel_are_written(monkeypatch, tmp_path):
    # Morpheus's answer for tibi, whose i is common: tibi and tibī
    tibi = {"dict": {"hdwd": {"$": "tu"}, "pofs": {"$": "pronoun"}},
            "infl": [{"term": {"stem": {"$": "tibi_^"}}, "pofs": {"$": "pronoun"}, "case": {"$": "dative"},
                      "gend": {"$": gender}, "num": {"$": "singular"}, "stemtype": {"$": "pron2"},
                      "morph": {"$": "indeclform"}} for gender in ("masculine", "feminine")]}

    _written(monkeypatch, tmp_path, "tibi", {"tibi": [tibi]})

    rows = pd.read_csv(tmp_path / "output" / "morphological_analysis" / "morphological_detail_inflections.csv",
                       dtype=str, keep_default_na=False)
    assert list(zip(rows["item"], rows["cnt"], rows["stem"], rows["gender"])) == [
        ("0", "0", "tibi", "masculine"), ("0", "1", "tibī", "masculine"),
        ("0", "2", "tibi", "feminine"), ("0", "3", "tibī", "feminine")]


def _library_of_one_certain_token(project_root, word, proper_noun_state, macronized):
    """Writes a library of one token, word, in the work Carmen at 1.1, whose macronization is certain."""
    library = project_root / "output" / "library"
    library.mkdir(parents=True)
    pd.DataFrame({"workId": ["w"], "idx": [0], "word": [word], "sourceReference": ["1.1"],
                  "properNounState": [proper_noun_state], "tokenType": [1], "enclitic": [""],
                  "expansion": [""]}).to_csv(library / "work_contents.csv", index=False)
    (library / "works.csv").write_text("id,name\nw,Carmen\n", encoding="utf-8")
    (library / "unambiguous_macronizations.csv").write_text(f"word,macronizedWord\n{word},{macronized}\n",
                                                            encoding="utf-8")
    (library / "work_macronizations.csv").write_text("workId,idx,macronizedWord,uncertaintyBitMask\n",
                                                     encoding="utf-8")


def test_a_word_whose_certain_vowels_rule_out_every_reading_fails_the_run(morpheus, tmp_path, caplog):
    _library_of_one_certain_token(tmp_path, "est", 0, "ēst")

    with pytest.raises(ValidationFailed):
        process_morpheus_perseids_api.analyze(str(tmp_path))

    assert [record.getMessage() for record in caplog.records if record.levelname == "WARNING"] == [
        "L0 | MACRONIZATION 'ēst': its certain vowels rule out every reading: 1, such as Carmen 1.1."]
    assert not (tmp_path / "output" / "morphological_analysis" / "morphological_details.csv").exists()


def test_the_log_lists_the_readings_with_the_most_tokens_first_with_three_places_each(monkeypatch, morpheus, tmp_path,
                                                                                      caplog):
    _library_of_one_certain_token(tmp_path, "est", 0, "est")
    monkeypatch.setattr(process_morpheus_perseids_api, "readings_ruled_out_by_certain_vowels",
                        lambda *_: RuledOutReadings({}, {
                            Reading("mihī", "ego", ""): ["Carmen 1.1"],
                            Reading("egō", "ego", ""): ["Carmen 1.2"],
                            Reading("tibī", "tu", ""): ["Carmen 1.1", "Carmen 1.1", "Carmen 1.2", "Carmen 1.3",
                                                        "Carmen 1.4"]}, {"Carmen 1.1"}))

    with caplog.at_level("INFO"):
        process_morpheus_perseids_api.analyze(str(tmp_path))

    assert [record.getMessage() for record in caplog.records][-4:] == [
        "3 readings are ruled out by the certain vowels of some tokens, by their spelling and lemma",
        "  tibī (tu): 5, such as Carmen 1.1, Carmen 1.2, Carmen 1.3",
        "  egō (ego): 1, such as Carmen 1.2",
        "  mihī (ego): 1, such as Carmen 1.1",
    ]


def test_the_log_keeps_apart_the_lemmas_of_one_entry_that_share_a_form(monkeypatch, tmp_path, caplog):
    # Morpheus's answer to Dardaniae, a form of Dardania under Dardani, and of Dardania and Dardanius under Dardanus1.
    # A constructed macronization, Dardāniae, is certain of a long a that the three lemmas' readings have short
    _morpheus_answering(monkeypatch, {"Dardaniae": [
        _first_declension_entry("Dardani", "Darda^ni", _READINGS_IN_AE[:2], sublemma="Dardania"),
        _first_declension_entry("Dardanus1", "Darda^ni", _READINGS_IN_AE[:2], sublemma="Dardania"),
        {"dict": {"hdwd": {"$": "Dardanus1"}, "sublemma": {"$": "Dardanius"}, "pofs": {"$": "adjective"},
                  "decl": {"$": "1st & 2nd"}},
         "infl": [{"term": {"stem": {"$": "Darda^n"}, "suff": {"$": "iae"}}, "pofs": {"$": "adjective"},
                   "decl": {"$": "1st & 2nd"}, "case": {"$": case}, "gend": {"$": "feminine"}, "num": {"$": number},
                   "stemtype": {"$": "ius_ia_ium"}} for case, number in _READINGS_IN_AE]}]})
    monkeypatch.setattr(process_morpheus_perseids_api, "PLACES_BY_MACRONIZATION_WITHOUT_A_READING",
                        {"dardāniae": frozenset({"Carmen 1.1"})})
    _library_of_one_certain_token(tmp_path, "Dardaniae", 1, "Dardāniae")

    with caplog.at_level("INFO"):
        process_morpheus_perseids_api.analyze(str(tmp_path))

    assert [record.getMessage() for record in caplog.records][-4:] == [
        "3 readings are ruled out by the certain vowels of some tokens, by their spelling and lemma",
        "  Dardaniae (Dardania under Dardani): 1, such as Carmen 1.1",
        "  Dardaniae (Dardania under Dardanus1): 1, such as Carmen 1.1",
        "  Dardaniae (Dardanius under Dardanus1): 1, such as Carmen 1.1",
    ]


@pytest.mark.parametrize("failure, message", [
    (ValidationFailed(1), "Nothing was saved: validation found 1 issues, listed above. Their line numbers are of the "
                          "files that weren't kept. The output files are as they were."),
    (WordsWithoutAnalysis({"et": "Morpheus answered 'et' with status 500"}),
     "Nothing was saved: 1 words have no analysis written: 'et' (Morpheus answered 'et' with status 500). The output "
     "files are as they were."),
], ids=["analyses that fail validation", "a word without an analysis"])
def test_a_run_that_fails_on_the_data_says_why_without_a_traceback(monkeypatch, caplog, failure, message):
    def analyze(_project_root):
        raise failure

    monkeypatch.setattr(process_morpheus_perseids_api, "analyze", analyze)

    with pytest.raises(SystemExit) as exited:
        process_morpheus_perseids_api.main()

    assert exited.value.code == 1
    assert [(record.levelname, record.getMessage(), record.exc_info) for record in caplog.records] == [
        ("ERROR", message, None)]


def test_a_run_that_fails_on_the_code_shows_its_traceback(monkeypatch):
    def analyze(_project_root):
        raise KeyError("rest")

    monkeypatch.setattr(process_morpheus_perseids_api, "analyze", analyze)

    with pytest.raises(KeyError, match="rest"):
        process_morpheus_perseids_api.main()
