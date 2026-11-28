"""log_unanswered_question(), and how the dashboard snapshot and digest report the questions."""

import json

import psycopg
import pytest


def log(cur, text):
    cur.execute("SELECT id, question, times_asked FROM log_unanswered_question(%s)", (text,))
    return cur.fetchone()


def snapshot(cur):
    cur.execute("SELECT dashboard_snapshot()")
    d = cur.fetchone()[0]
    return d if isinstance(d, dict) else json.loads(d)


def test_a_new_question_is_stored_once(cur):
    qid, question, times = log(cur, "Do you offer teeth whitening?")
    assert times == 1 and question == "Do you offer teeth whitening?"


def test_the_same_question_is_counted_not_duplicated(cur):
    first, _, _ = log(cur, "Is there a pharmacy in the clinic?")
    second, _, times = log(cur, "is there a pharmacy in the clinic")        # case and punctuation differ
    third, _, times3 = log(cur, "  Is  there a   pharmacy in the clinic?!  ")  # spacing differs
    assert first == second == third
    assert times == 2 and times3 == 3
    cur.execute("SELECT count(*) FROM unanswered_questions WHERE id = %s", (first,))
    assert cur.fetchone()[0] == 1


def test_different_questions_are_separate_rows(cur):
    a, _, _ = log(cur, "Do you do X-rays?")
    b, _, _ = log(cur, "Do you do vaccinations?")
    assert a != b


def test_phone_numbers_in_a_question_are_masked(cur):
    _, question, _ = log(cur, "Call me on 98765 43210 about whitening, or +91 98765-43210")
    assert "9876" not in question and "43210" not in question
    assert question.count("[number]") == 2


@pytest.mark.parametrize("text", ["", "  ", "ab", None])
def test_empty_or_tiny_questions_are_rejected(cur, text):
    with pytest.raises(psycopg.errors.RaiseException, match="invalid_question"):
        cur.execute("SELECT log_unanswered_question(%s)", (text,))


def test_very_long_questions_are_cut_to_the_limit(cur):
    _, question, _ = log(cur, "why " * 200)
    assert len(question) <= 300


def test_a_resolved_question_starts_a_new_open_row_when_asked_again(cur):
    first, _, _ = log(cur, "Do you accept Ayushman Bharat?")
    cur.execute("UPDATE unanswered_questions SET status = 'answered', answer = 'No.', resolved_at = now() WHERE id = %s", (first,))
    again, _, times = log(cur, "Do you accept Ayushman Bharat?")
    assert again != first and times == 1


def test_the_snapshot_lists_open_questions_most_asked_first(cur):
    log(cur, "Rare question about parking validation")
    for _ in range(3):
        popular, _, _ = log(cur, "Popular question about evening hours")
    s = snapshot(cur)
    questions = [q["question"] for q in s["unanswered"]]
    assert questions.index("Popular question about evening hours") < questions.index("Rare question about parking validation")
    assert s["stats"]["open_unanswered"] >= 2


def test_answered_questions_leave_the_snapshot(cur):
    qid, _, _ = log(cur, "Question that gets answered")
    cur.execute("UPDATE unanswered_questions SET status = 'answered', resolved_at = now() WHERE id = %s", (qid,))
    assert "Question that gets answered" not in [q["question"] for q in snapshot(cur)["unanswered"]]


def test_the_digest_mentions_waiting_questions(cur):
    log(cur, "Digest should mention this question")
    cur.execute("SELECT owner_digest()")
    assert "Questions the assistant could not answer:" in cur.fetchone()[0]
