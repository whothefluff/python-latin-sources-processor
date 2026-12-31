import pytest
import requests

from scripts.common import services

_ANSWER = requests.Response()


def _failing_with(failures):
    """Returns a request that fails with each failure in turn and then answers, and its arguments at each attempt."""
    attempts = []
    failures_left = iter(failures)

    def ask(url, params, timeout):
        attempts.append((url, params, timeout))
        failure = next(failures_left, None)
        if failure is not None:
            raise failure
        return _ANSWER

    return ask, attempts


def test_morpheus_is_asked_again_after_each_of_two_timeouts():
    ask, attempts = _failing_with([requests.ReadTimeout(), requests.ConnectTimeout()])

    assert services.ask_morpheus_up_to_three_times(ask, "url", params={"word": "dividi"}) is _ANSWER
    assert attempts == [("url", {"word": "dividi"}, 10)] * 3


@pytest.mark.parametrize("failure, expected_attempts", [(requests.ReadTimeout, 3), (requests.ConnectionError, 1)],
                         ids=["three timeouts", "no Morpheus at all"])
def test_a_request_that_keeps_failing_raises(failure, expected_attempts):
    ask, attempts = _failing_with([failure()] * 3)

    with pytest.raises(failure):
        services.ask_morpheus_up_to_three_times(ask, "url", params={"word": "dividi"})
    assert len(attempts) == expected_attempts


class _AnswerToManyWords:
    def __init__(self, status_code, analyses):
        self.status_code = status_code
        self.analyses = analyses

    def json(self):
        return self.analyses


def test_each_spelling_gets_the_analysis_at_the_same_place_in_the_answer(monkeypatch):
    requested = []

    def post(url, json, params, timeout):
        requested.append((url, json, params))
        return _AnswerToManyWords(201, [{"about": spelling} for spelling in json])

    monkeypatch.setattr(requests, "post", post)

    assert services.morpheus_analyses_by_spelling(["arma", "Arma"], strictCase="1") == {
        "arma": {"about": "arma"}, "Arma": {"about": "Arma"}}
    assert requested == [(services.MORPHEUS_WORDS_URL, ["arma", "Arma"],
                          {"lang": "lat", "engine": "morpheuslat", "strictCase": "1"})]


@pytest.mark.parametrize("answer, error, message", [
    (_AnswerToManyWords(404, None), RuntimeError,
     "Morpheus answered the words from 'arma' to 'Arma' with status 404"),
    (_AnswerToManyWords(201, [{}]), ValueError, "shorter"),
], ids=["another status", "fewer analyses than spellings"])
def test_an_answer_without_an_analysis_for_each_spelling_raises(monkeypatch, answer, error, message):
    monkeypatch.setattr(requests, "post", lambda url, json, params, timeout: answer)

    with pytest.raises(error, match=message):
        services.morpheus_analyses_by_spelling(["arma", "Arma"])
