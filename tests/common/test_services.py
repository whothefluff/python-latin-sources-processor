import pytest
import requests

from scripts.common import services


def _morpheus_failing_with(monkeypatch, failures):
    """Makes Morpheus fail with each failure in turn, and then answer. Returns the words asked for, in order."""
    asked = []
    failures_left = iter(failures)

    def get(url, params, timeout):
        asked.append(params["word"])
        failure = next(failures_left, None)
        if failure is not None:
            raise failure
        return "the answer"

    monkeypatch.setattr(services.requests, "get", get)
    return asked


def test_morpheus_is_asked_again_after_each_of_two_timeouts(monkeypatch):
    asked = _morpheus_failing_with(monkeypatch, [requests.ReadTimeout(), requests.ConnectTimeout()])

    assert services.ask_morpheus_up_to_three_times(params={"word": "dividi"}) == "the answer"
    assert asked == ["dividi"] * 3


@pytest.mark.parametrize("failure, attempts", [(requests.ReadTimeout, 3), (requests.ConnectionError, 1)],
                         ids=["three timeouts", "no Morpheus at all"])
def test_a_request_that_keeps_failing_raises(monkeypatch, failure, attempts):
    asked = _morpheus_failing_with(monkeypatch, [failure()] * 3)

    with pytest.raises(failure):
        services.ask_morpheus_up_to_three_times(params={"word": "dividi"})
    assert asked == ["dividi"] * attempts
