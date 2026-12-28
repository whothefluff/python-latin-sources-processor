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
