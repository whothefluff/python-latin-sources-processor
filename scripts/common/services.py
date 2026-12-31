import logging
import os
from typing import Any, Callable, Dict, List

import requests

#: Where Morpheus and the macronizer listen: localhost, unless SERVICES_HOST names another host
SERVICES_HOST = os.environ.get('SERVICES_HOST', 'localhost')
MORPHEUS_WORD_URL = f'http://{SERVICES_HOST}:1500/analysis/word'
MORPHEUS_WORDS_URL = f'http://{SERVICES_HOST}:1500/analysis/words'
MACRONIZER_URL = f'http://{SERVICES_HOST}:8001/macronize-text'


def ask_morpheus_up_to_three_times(ask: Callable[..., requests.Response], url: str, attempts_left: int = 3,
                                   **request: Any) -> requests.Response:
    """Returns Morpheus's response to the request, and asks again when none comes within 10 seconds."""
    try:
        return ask(url, timeout=10, **request)
    except requests.Timeout as timeout:
        if attempts_left == 1:
            raise
        logging.warning(f"Asking Morpheus again: {timeout}")
        return ask_morpheus_up_to_three_times(ask, url, attempts_left - 1, **request)


def morpheus_analyses_by_spelling(spellings: List[str], **options: str) -> Dict[str, Dict]:
    """Returns Morpheus's analyses of each spelling, by a single request."""
    if not spellings:
        return {}

    response = ask_morpheus_up_to_three_times(requests.post, MORPHEUS_WORDS_URL, json=spellings,
                                              params={"lang": "lat", "engine": "morpheuslat", **options})
    if response.status_code != 201:
        raise RuntimeError(f"Morpheus answered the words from '{spellings[0]}' to '{spellings[-1]}' with status "
                           f"{response.status_code}")
    return dict(zip(spellings, response.json(), strict=True))
