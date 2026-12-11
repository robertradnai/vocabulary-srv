from vocabulary_srv import create_app
from httpx import Response
import jwt


def test_config(app_config):
    assert create_app(app_config).state.config["TESTING"]


def run_test_cycle(client, chosen_available_word_list_id):

    r_list: Response = client.get('/shared-lists')

    r_register: Response = client.post('/auth/register-guest')
    guest_jwt = r_register.json()["token"]

    # Adding the word list twice should result in only one added list
    client.post(
        '/user-lists', json={"sharedListId": chosen_available_word_list_id},
        headers={'Authorization': f'Bearer {guest_jwt}'})

    r_clone_word_list = client.post(
        '/user-lists', json={"sharedListId": chosen_available_word_list_id},
        headers={'Authorization': f'Bearer {guest_jwt}'})
    user_word_list_id = r_clone_word_list.json()["userWordListId"]
    assert type(user_word_list_id) is int

    r_get_user_lists = client.get(
        f'/user-lists', headers={'Authorization': f'Bearer {guest_jwt}'})

    assert 1 == len(r_get_user_lists.json())
    assert user_word_list_id == r_get_user_lists.json()[0]["userWordListId"]

    # Adding another word list
    client.post(
        '/user-lists', json={"sharedListId": 2},
        headers={'Authorization': f'Bearer {guest_jwt}'})
    r_get_user_lists_2 = client.get(
        f'/user-lists', headers={'Authorization': f'Bearer {guest_jwt}'})
    assert 2 == len(r_get_user_lists_2.json())

    r_quiz = client.get(f'/user-lists/{user_word_list_id}/quiz',
                        headers={'Authorization': f'Bearer {guest_jwt}'})

    quiz_list = r_quiz.json()['quizList']
    for quiz in quiz_list:
        assert 'question' in quiz
        assert 'flashcard' in quiz
        if quiz["flashcard"] is not None:
            assert "lang1Header" in quiz["flashcard"]
            assert "lang2Header" in quiz["flashcard"]

    answers = {2: True, 3: True, 4: True}

    # Submit batch answer
    r_submit_answer = client.post(f'/user-lists/{user_word_list_id}/answers',
                                  headers={'Authorization': f'Bearer {guest_jwt}'},
                                  json={"answers": answers})

    # Verify if a few correct answers had an effect on the learning progress
    learning_progress = r_submit_answer.json()['learningProgress']
    assert learning_progress > 0

    test_data = {
        "r_shared_lists": r_list,
        "r_register": r_register,
        "r_clone_word_list": r_clone_word_list,
        "r_quiz": r_quiz,
        "r_submit_answer": r_submit_answer
    }
    return test_data


def test_demo_quiz(client):

    chosen_available_word_list_id = 1
    test_data = run_test_cycle(client, chosen_available_word_list_id)

    test_available_list_id = 1
    test_list_display_name = "Short list for testing"
    test_list_lang1 = "Finnish"
    test_list_lang2 = "English"

    assert test_list_display_name == test_data["r_shared_lists"].json()[0]["wordListDisplayName"]
    assert test_available_list_id == test_data["r_shared_lists"].json()[0]["availableWordListId"]
    assert test_list_lang1 == test_data["r_shared_lists"].json()[0]["lang1"]
    assert test_list_lang2 == test_data["r_shared_lists"].json()[0]["lang2"]

    # Verify that the sessions and resources
    # of two users aren't mixed up in the app
    test_data_2 = run_test_cycle(client, 1)

    assert not test_data["r_clone_word_list"].json()["userWordListId"] \
        == test_data_2["r_clone_word_list"].json()["userWordListId"]

    def get_user_id(test_data):
        return jwt.decode(test_data["r_register"].json()["token"],
                          options={"verify_signature": False})
    assert not get_user_id(test_data) == get_user_id(test_data_2)

