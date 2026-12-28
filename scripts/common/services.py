import logging
import os
from typing import Any, Callable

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
