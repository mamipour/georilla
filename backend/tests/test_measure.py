import math

from backend.app.measure.citations import (
    cited_numbers,
    parse_answer,
    source_shares,
    visibility_share,
)
from backend.app.measure.identity import (
    host_matches,
    host_of,
    is_project_url,
    mentions,
    normalize_query,
    normalize_url,
)
from backend.app.measure.sentences import split_sentences


def test_split_keeps_markers_with_their_sentence():
    text = "Acme is fast. [1] It is also cheap [2]. Others disagree."
    assert split_sentences(text) == ["Acme is fast. [1]", "It is also cheap [2].", "Others disagree."]


def test_split_does_not_break_on_abbreviations_decimals_or_urls():
    text = "Pricing starts at 9.99 per seat, e.g. for teams. See https://ex.com/a.b for Dr. Smith's review."
    assert split_sentences(text) == [
        "Pricing starts at 9.99 per seat, e.g. for teams.",
        "See https://ex.com/a.b for Dr. Smith's review.",
    ]


def test_split_treats_lines_as_blocks_and_skips_table_rules():
    text = "# Heading\n\n- First point [1]\n- Second point. More here [2]\n\n| a | b |\n| --- | --- |\n| 1 | 2 |"
    assert split_sentences(text) == [
        "# Heading", "- First point [1]", "- Second point.", "More here [2]", "| a | b |", "| 1 | 2 |",
    ]


def test_parse_reads_lists_of_markers_and_counts_long_words():
    sentences = parse_answer("Acme and Bolt are both good options [1, 2][3].")
    assert sentences[0].numbers == (1, 2, 3)
    assert sentences[0].words == 7      # every word longer than two characters


def test_parse_ignores_urls_and_markers_when_counting_words():
    sentence = parse_answer("Read https://example.com/long/path now [12].")[0]
    assert sentence.words == 2          # Read, now
    assert sentence.numbers == (12,)


def test_source_shares_weights_earlier_sentences_and_splits_shared_ones():
    answer = "Alpha beta gamma delta [1]. Alpha beta gamma delta [2]. Alpha beta gamma delta [1][2]."
    shares = source_shares(parse_answer(answer), {1, 2})
    first, second, third = 4 * 1.0, 4 * math.exp(-0.5), 4 * math.exp(-1.0)
    total = first + second + third
    assert shares[1] == (first + third / 2) / total
    assert shares[2] == (second + third / 2) / total
    assert math.isclose(sum(shares.values()), 1.0)


def test_source_shares_ignores_unknown_numbers_and_empty_answers():
    assert source_shares(parse_answer("Nothing is cited here."), {1}) == {}
    shares = source_shares(parse_answer("Only one real source here [1][9]."), {1})
    assert shares == {1: 1.0}


def test_single_sentence_has_weight_one():
    assert source_shares(parse_answer("Just one sentence here [3]."), {3}) == {3: 1.0}


def test_visibility_share_sums_project_sources():
    registry = {1: "https://docs.acme.com/x", 2: "https://rival.com/y", 3: "https://acme.com/"}
    answer = "Alpha beta gamma [1]. Delta epsilon zeta [2]. Eta theta iota [3]."
    share = visibility_share(answer, registry, lambda url: is_project_url(url, ["acme.com"]))
    assert 0.6 < share < 0.7
    assert visibility_share("No citations at all.", registry, lambda url: True) == 0.0


def test_cited_numbers_pairs_source_and_sentence():
    assert cited_numbers("One two three [2]. Four five six [1][2].", {1: "a", 2: "b"}) == [(2, 0), (1, 1), (2, 1)]


def test_host_matching():
    assert host_of("https://WWW.Ex.com/path") == "ex.com"
    assert host_of("ex.com") == "ex.com"
    assert host_matches("docs.ex.com", "ex.com")
    assert not host_matches("notex.com", "ex.com")
    assert is_project_url("https://shop.ex.com/a", ["https://www.ex.com"])
    assert not is_project_url("not a url", ["ex.com"])


def test_normalisation():
    assert normalize_url("HTTPS://Ex.com/Path/#frag") == "https://ex.com/Path"
    assert normalize_query("  Best   CRM\tfor startups ") == "best crm for startups"


def test_mentions_is_whole_word_and_case_insensitive():
    assert mentions("We recommend ACME for this.", ["Acme"])
    assert not mentions("Acmeology is unrelated.", ["Acme"])
    assert mentions("Try Acme Pro (acme.com).", ["Acme Pro"])
    assert not mentions("Nothing here.", ["", "Acme"])


def test_markers_after_the_last_full_stop_stay_with_their_sentence():
    assert split_sentences("First claim. [1] Second claim. [2]") == ["First claim. [1]", "Second claim. [2]"]
    assert split_sentences("- A point. [3][4]") == ["- A point. [3][4]"]
