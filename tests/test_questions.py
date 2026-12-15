import pytest

from bridge.claude_host import (
    MAX_OPTIONS,
    MAX_QUESTIONS,
    normalize_multi_questions,
)


def test_normalize_mixed_questions():
    questions = [
        {"question": "q1", "options": ["A", "B"], "multi_select": False},
        {"question": "q2", "options": ["X", "Y"], "multi_select": True},
        {
            "question": "q3",
            "options": ["P", "Q"],
            "multi_select": False,
            "allow_free_text": True,
        },
        {
            "question": "q4",
            "options": ["M", "N"],
            "multi_select": True,
            "allow_free_text": True,
        },
    ]

    normalized = normalize_multi_questions(questions)

    assert [item["multi_select"] for item in normalized] == [False, True, False, True]
    assert [item["allow_free_text"] for item in normalized] == [False, False, True, True]
    assert [item["selected"] for item in normalized] == [None, [], None, []]


def test_normalize_rejects_too_many_questions():
    questions = [
        {"question": f"q{i}", "options": ["A"]} for i in range(MAX_QUESTIONS + 1)
    ]
    with pytest.raises(ValueError, match="最多支持"):
        normalize_multi_questions(questions)


def test_normalize_rejects_too_many_options():
    questions = [
        {"question": "q", "options": [str(i) for i in range(MAX_OPTIONS + 1)]}
    ]
    with pytest.raises(ValueError, match="最多支持"):
        normalize_multi_questions(questions)


def test_normalize_rejects_missing_question_or_options():
    with pytest.raises(ValueError, match="question 和 options"):
        normalize_multi_questions([{"question": "q", "options": []}])
    with pytest.raises(ValueError, match="question 和 options"):
        normalize_multi_questions([{"question": "", "options": ["A"]}])
