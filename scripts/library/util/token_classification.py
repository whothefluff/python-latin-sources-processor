from enum import IntEnum


class TokenType(IntEnum):
    WORD = 1
    ABBREVIATION = 2
    NUMERAL = 3
    PUNCTUATION = 4
    EDITORIAL = 5
    OTHER = 6


EDITORIAL_MARKS = {
    "†",
    "‡",
    "*",
    "※",
}


def type_of_a_token_that_is_neither_a_numeral_nor_an_abbreviation(raw_token: str) -> TokenType:
    """Returns 1 (word), 4 (punctuation mark), 5 (editorial mark) or 6 (other), the Pipeline Contract's types but a
    numeral's and an abbreviation's"""
    if not raw_token:
        return TokenType.OTHER
    if not any(c.isalnum() for c in raw_token):
        if any(c in EDITORIAL_MARKS for c in raw_token):
            return TokenType.EDITORIAL
        else:
            return TokenType.PUNCTUATION
    if raw_token.isalpha():
        return TokenType.WORD
    return TokenType.OTHER  # (e.g., alphanumeric mix)
