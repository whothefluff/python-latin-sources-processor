import csv
from typing import Iterable

import pytest

from scripts.morphological_analysis import process_morpheus_perseids_api
from scripts.morphological_analysis.process_morpheus_perseids_api import MorphologicalDataValidator, ValidationFailed


@pytest.mark.parametrize("existing", ["morphological_details.csv", "morphological_detail_inflections.csv"],
                         ids=["without inflections", "without details"])
def test_validation_fails_without_both_files(tmp_path, existing):
    (tmp_path / existing).write_text("form,item\n", encoding="utf-8")

    with pytest.raises(FileNotFoundError):
        MorphologicalDataValidator(str(tmp_path / "morphological_detail_inflections.csv"),
                                   str(tmp_path / "morphological_details.csv"), words_of_numerals=set(),
                                   places_of_the_library=set(),
                                   places_by_macronization_without_a_reading={}).validate()


_FIELDS = ["form", "item", "cnt", "partOfSpeech", "stem", "suffix", "segmentsInfo", "gender", "number", "declension",
           "case", "verbForm", "tense", "voice", "person"]
_NOMINATIVE = {"gender": "masculine", "number": "singular", "declension": "2nd", "case": "nominative"}
_NOMINATIVE_PLURAL = {"gender": "feminine", "number": "plural", "declension": "1st", "case": "nominative"}


def _validator(tmp_path, *items, places_of_the_library: Iterable[str] = (),
               places_by_macronization_without_a_reading=None):
    """Returns a validator of output files that hold one item for each form, headword, sublemma, part of speech and
    its other fields."""
    details_path = tmp_path / "morphological_details.csv"
    inflections_path = tmp_path / "morphological_detail_inflections.csv"
    with open(details_path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["form", "item", "dictionaryRef", "sublemma"],
                                 *([form, 0, ref, sublemma] for form, ref, sublemma, _, _ in items)])
    with open(inflections_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, _FIELDS)
        writer.writeheader()
        writer.writerows({"form": form, "item": 0, "cnt": 0, "partOfSpeech": pos, "stem": form} | fields
                         for form, _, _, pos, fields in items)
    return MorphologicalDataValidator(str(inflections_path), str(details_path), words_of_numerals=set(),
                                      places_of_the_library=set(places_of_the_library),
                                      places_by_macronization_without_a_reading=(
                                              places_by_macronization_without_a_reading or {}))


def test_forms_cased_as_their_items_pass(tmp_path):
    _validator(tmp_path, ("Atticus", "Atticus", "", "adjective", _NOMINATIVE),
               ("hercle", "Hercules", "", "interjection", {}), ("Aesopus", "Aesopus", "", "noun", _NOMINATIVE),
               ("fabula", "fabula", "", "noun", _NOMINATIVE),
               ("Horae", "hora1", "Horae", "noun", _NOMINATIVE_PLURAL)).validate()


@pytest.mark.parametrize("item", [("atticus", "Atticus", "", "adjective", _NOMINATIVE),
                                  ("Hercle", "Hercules", "", "interjection", {}),
                                  ("horae", "hora1", "Horae", "noun", _NOMINATIVE_PLURAL)],
                         ids=["a proper adjective in lowercase", "a capitalized interjection",
                              "a capitalized sublemma in lowercase"])
def test_a_form_cased_against_its_item_fails_validation(tmp_path, caplog, item):
    with pytest.raises(ValueError, match="Found 1 issues"):
        _validator(tmp_path, item).validate()
    assert f"CASING '{item[0]}'" in caplog.text


_FABULA = ("fabula", "fabula", "", "noun", _NOMINATIVE)


@pytest.fixture
def one_accepted_place(monkeypatch):
    monkeypatch.setattr(process_morpheus_perseids_api, "PLACES_BY_MACRONIZATION_WITHOUT_A_READING",
                        {"fabūla": frozenset({"Carmen 1.1"})})


def _warnings(caplog):
    return [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]


@pytest.mark.parametrize("macronization, places, message", [
    ("fābula", ["Carmen 1.1", "Carmen 1.1", "Carmen 1.2"],
     "L0 | MACRONIZATION 'fābula': its certain vowels rule out every reading: 3, such as Carmen 1.1, Carmen 1.2."),
    ("fabūla", ["Carmen 1.1", "Carmen 1.2"],
     "L0 | MACRONIZATION 'fabūla': its certain vowels rule out every reading: 1, such as Carmen 1.2."),
], ids=["a macronization without accepted places", "a place beside the accepted one"])
def test_a_macronization_without_a_reading_fails_validation(tmp_path, caplog, one_accepted_place, macronization,
                                                            places, message):
    with pytest.raises(ValidationFailed):
        _validator(tmp_path, _FABULA, places_by_macronization_without_a_reading={
            "fabūla": ["Carmen 1.1"], macronization: places}).validate()
    assert _warnings(caplog) == [message]


def test_a_macronization_without_a_reading_passes_at_its_accepted_place(tmp_path, one_accepted_place):
    _validator(tmp_path, _FABULA, places_by_macronization_without_a_reading={"fabūla": ["Carmen 1.1"]}).validate()


def test_a_place_accepted_without_need_fails_validation(tmp_path, caplog, one_accepted_place):
    with pytest.raises(ValidationFailed):
        _validator(tmp_path, _FABULA, places_of_the_library={"Carmen 1.1", "Carmen 1.2"}).validate()
    assert _warnings(caplog) == ["L0 | MACRONIZATION 'fabūla': it's accepted without need: Carmen 1.1."]


def test_an_accepted_place_outside_the_library_passes_validation(tmp_path, one_accepted_place):
    _validator(tmp_path, _FABULA, places_of_the_library={"Liber 1.1", "Carmen 1.2"}).validate()
