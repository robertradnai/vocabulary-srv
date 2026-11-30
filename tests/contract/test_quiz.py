"""Contract tests for the api component: quiz rounds and answers (SRV-QUIZ-*)."""
import csv
from pathlib import Path

import pytest

LIST1_CSV = Path(__file__).resolve().parents[1] / "testdata" / "shared_collections" / "testdict_shorttest.csv"


def _list1_rows():
    with open(LIST1_CSV, newline="", encoding="utf-8") as f:
        return [row for row in csv.reader(f) if row]


@pytest.fixture
def alice_list(client, auth):
    """userWordListId of alice's clone of list 1."""
    response = client.post("/clone-word-list?availableWordListId=1", headers=auth("alice"))
    assert response.status_code == 200
    return response.json["userWordListId"]


def _assert_first_round(round_json):
    rows = _list1_rows()
    quiz_list = round_json["quizList"]
    assert len(quiz_list) == 10
    flashcards, questions = quiz_list[:5], quiz_list[5:]
    for row_key, entry in enumerate(flashcards):
        assert entry["question"] is None
        card = entry["flashcard"]
        assert card["lang1"] == rows[row_key][0]
        assert card["lang2"] == rows[row_key][1]
        assert card["lang1Header"] == "Finnish"
        assert card["lang2Header"] == "English"
        assert card["remarksHeader"] == "Remarks"
    for entry in questions:
        assert entry["flashcard"] is None
        assert entry["question"] is not None
    assert sorted(entry["question"]["rowKey"] for entry in questions) == [0, 1, 2, 3, 4]
    assert round_json["learningProgress"] == 0.0


def test_srv_quiz_1(client, auth, alice_list):
    """200, `quizList` with 10 entries (5 flashcards, then 5 questions, as in the lib's LIB-QUIZ-1), `learningProgress` 0.0"""
    response = client.get(f"/pick-question?userWordListId={alice_list}&wordPickStrategy=dummy",
                          headers=auth("alice"))
    assert response.status_code == 200
    _assert_first_round(response.json)


def test_srv_quiz_2(client, auth, alice_list):
    """200, same structure"""
    response = client.post(f"/pick-question?userWordListId={alice_list}&wordPickStrategy=dummy",
                           headers=auth("alice"))
    assert response.status_code == 200
    _assert_first_round(response.json)


def test_srv_quiz_3(client, auth, alice_list):
    """every option is a `lang1` expression of list 1"""
    lang1_expressions = {row[0] for row in _list1_rows()}
    response = client.get(f"/pick-question?userWordListId={alice_list}&wordPickStrategy=dummy",
                          headers=auth("alice"))
    assert response.status_code == 200
    questions = [entry["question"] for entry in response.json["quizList"] if entry["question"]]
    assert questions
    for question in questions:
        assert question["options"]
        for option in question["options"]:
            assert option in lang1_expressions


def test_srv_quiz_4(client, auth, alice_list):
    """200, `learningProgress` = 2 × 0.5 / 15 ≈ 0.0667; `GET /user-lists` shows the same `progress`; the next `GET /pick-question` reports the same `learningProgress`"""
    expected = 2 * 0.5 / 15
    response = client.post(f"/answer-question?userWordListId={alice_list}",
                           headers=auth("alice"), json={"answers": {"0": True, "1": True}})
    assert response.status_code == 200
    assert response.json["learningProgress"] == pytest.approx(expected)

    lists = client.get("/user-lists", headers=auth("alice")).json
    entry = next(e for e in lists if e["userWordListId"] == alice_list)
    assert entry["progress"] == pytest.approx(expected)

    next_round = client.get(f"/pick-question?userWordListId={alice_list}&wordPickStrategy=dummy",
                            headers=auth("alice"))
    assert next_round.status_code == 200
    assert next_round.json["learningProgress"] == pytest.approx(expected)


@pytest.mark.xfail(strict=True, reason="SRV-DEV-5: another user's list id returns 500")
def test_srv_quiz_5(client, auth, alice_list):
    """404"""
    pick = client.get(f"/pick-question?userWordListId={alice_list}&wordPickStrategy=dummy",
                      headers=auth("bob"))
    assert pick.status_code == 404
    answer = client.post(f"/answer-question?userWordListId={alice_list}",
                         headers=auth("bob"), json={"answers": {"0": True}})
    assert answer.status_code == 404


@pytest.mark.xfail(strict=True, reason="SRV-DEV-6: missing wordPickStrategy returns 500")
def test_srv_quiz_6(client, auth, alice_list):
    """200 (the parameter is optional and ignored)"""
    response = client.get(f"/pick-question?userWordListId={alice_list}", headers=auth("alice"))
    assert response.status_code == 200


@pytest.mark.xfail(strict=True, reason="SRV-DEV-7: unknown row key returns 500")
def test_srv_quiz_7(client, auth, alice_list):
    """400; progress unchanged"""
    def progress():
        lists = client.get("/user-lists", headers=auth("alice")).json
        return next(e for e in lists if e["userWordListId"] == alice_list)["progress"]

    before = progress()
    response = client.post(f"/answer-question?userWordListId={alice_list}",
                           headers=auth("alice"), json={"answers": {"999": True}})
    assert response.status_code == 400
    assert progress() == before
