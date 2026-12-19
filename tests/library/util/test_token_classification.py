import pytest
from scripts.library.util.token_classification import TokenType, type_of_a_token_that_is_no_numeral


class TestTypeOfATokenThatIsNoNumeral:

    @pytest.mark.parametrize(
        "input_punctuation", [",", ".", "?", "!", ";", "—", "-", "_", "(", ")", ":"]
    )
    def test_token_type_is_4_for_punctuation(self, input_punctuation):
        assert type_of_a_token_that_is_no_numeral(input_punctuation) == TokenType.PUNCTUATION

    @pytest.mark.parametrize("input_editorial", ["†", "‡", "*", "※", "*†"])
    def test_token_type_is_5_for_editorial_marks(self, input_editorial):
        assert type_of_a_token_that_is_no_numeral(input_editorial) == TokenType.EDITORIAL

    @pytest.mark.parametrize("input_abbrev", ["M.", "C.", "Ti.", "Sex.", "Post.", "M'."])
    def test_token_type_is_2_for_abbreviations(self, input_abbrev):
        assert type_of_a_token_that_is_no_numeral(input_abbrev) == TokenType.ABBREVIATION

    @pytest.mark.parametrize("input_word", ["puella", "Roma", "est", "VI"])
    def test_token_type_is_1_for_alphabetic_words(self, input_word):
        assert type_of_a_token_that_is_no_numeral(input_word) == TokenType.WORD

    @pytest.mark.parametrize("input_other", [None, "", "123", "word1"])
    def test_token_type_is_6_for_unrecognized_tokens(self, input_other):
        assert type_of_a_token_that_is_no_numeral(input_other) == TokenType.OTHER
