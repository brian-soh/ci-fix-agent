from textstats import summary, top_words, word_count


def test_word_count():
    assert word_count("The cat and the hat.") == 5


def test_top_words_orders_by_count_then_alpha():
    assert top_words("b a b c a b", 2) == [("b", 3), ("a", 2)]


def test_apostrophes_stay_inside_words():
    assert word_count("don't stop 'til") == 3


def test_summary():
    assert summary("one two two") == "3 words, 2 unique"
