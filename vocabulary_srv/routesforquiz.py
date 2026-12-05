import os
from typing import List

from flask import Blueprint, jsonify, request, current_app, Response, abort
from vocabulary import wordlistquiz
from vocabulary.wordlistquiz import create_quiz_round, submit_answers
from wtforms import Form, StringField, BooleanField, validators

from .models import WordListMeta, PickQuestionsResponse, WordListEntry
from .wordcollections import show_shared_collections

from .user import login_required, load_user, get_user
from .dbrepository import WLRepository, FeedbackRepository

bp = Blueprint('vocabulary', __name__, url_prefix='/')
bp.before_app_request(load_user)


@bp.route('/shared-lists', methods=('GET',))
def get_shared_lists():

    word_list_elements: List[WordListMeta] = show_shared_collections(os.path.join(
        current_app.instance_path, current_app.config["SHARED_WORKBOOKS_METADATA"]))

    return jsonify([word_list_element.to_dict() for word_list_element
                    in word_list_elements])


@bp.route('/user-lists', methods=('GET',))
@login_required
def get_user_lists():
    word_list_entries = WLRepository.get_word_list_entries(user_id=get_user().id)
    return jsonify([entry.meta.to_dict() for entry in word_list_entries])
    # TODO the output is not properly tested!


def get_int_arg(name: str) -> int:
    """Required integer query parameter; 400 if missing or not an integer."""
    try:
        return int(request.args[name])
    except (KeyError, ValueError):
        abort(400)


def get_available_list_meta_from_id(word_list_id: int) -> WordListMeta:
    word_list_elements = show_shared_collections(os.path.join(current_app.instance_path,
                                                              current_app.config["SHARED_WORKBOOKS_METADATA"]))
    for meta in word_list_elements:
        if meta.available_word_list_id == word_list_id:
            return meta
    abort(404)


def get_own_word_list(user_word_list_id: int):
    """The user's word list; 404 if it doesn't exist or belongs to another user."""
    entries = WLRepository.get_word_list_entries(
        user_word_list_id=user_word_list_id, user_id=get_user().id)
    if not entries:
        abort(404)
    return entries[0].word_list


def get_shared_list_id_from_body() -> int:
    """`sharedListId` of a JSON body sent as `application/json`; 400 otherwise.

    Only a JSON integer counts: `"1"`, `1.0` and `true` don't (bool is an int
    in Python, hence the exact type check)."""
    if request.mimetype != 'application/json':
        abort(400)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or type(body.get('sharedListId')) is not int:
        abort(400)
    return body['sharedListId']


def clone_shared_list(av_wl_id: int):
    """The user's list of the shared list `av_wl_id` and whether it was created
    now; an existing one is returned without creating another. 404 if the
    shared list doesn't exist."""
    user_id = get_user().id

    existing_wls: List[WordListEntry] = WLRepository \
        .get_word_list_entries(user_id=user_id,
                               available_word_list_id=av_wl_id)

    if len(existing_wls) > 1:
        raise ValueError(f'Illegal state: av. word list {av_wl_id} has been'
                         f'added to user ID {user_id} more than once!')

    if existing_wls:
        return existing_wls[0].meta, False

    av_list_meta = get_available_list_meta_from_id(av_wl_id)
    wl_csv_path = os.path.join(current_app.instance_path,
                               current_app.config["SHARED_WORKBOOKS_PATH"],
                               av_list_meta.csv_filename)
    if not os.path.exists(wl_csv_path):
        abort(404)

    with open(wl_csv_path) as f:
        flashcards_csv_str = f.read()

    return WLRepository.create_item(av_list_meta, flashcards_csv_str, user_id, False), True


@bp.route('/user-lists', methods=('POST',))
@login_required
def create_user_list():
    user_list_meta, created = clone_shared_list(get_shared_list_id_from_body())
    return jsonify(user_list_meta.to_dict()), 201 if created else 200


@bp.route("/clone-word-list", methods=('POST',))
@login_required
def clone_shared():
    """Deprecated form of `POST /user-lists` (removed in Step 16); always 200."""
    user_list_meta, _ = clone_shared_list(get_int_arg('availableWordListId'))
    return jsonify(user_list_meta.to_dict())


def quiz_round(user_word_list_id: int, pick_strategy: str = ""):
    """Next quiz round of the user's list as a response; 404 for an unknown
    or foreign list."""
    word_list = get_own_word_list(user_word_list_id)

    def generate_alternatives(word_list):
        alternatives = []
        for _, flashcard in word_list.flashcards.items():
            alternatives.append(flashcard.lang1)
        return alternatives

    quiz_entries = create_quiz_round(word_list, pick_strategy, generate_alternatives(word_list))
    learning_progress = wordlistquiz.get_learning_progress(word_list)

    return jsonify(PickQuestionsResponse(quiz_list=quiz_entries,
                                         learning_progress=learning_progress).to_dict())


@bp.route('/user-lists/<int:id>/quiz', methods=('GET',))
@login_required
def get_quiz_round(id: int):
    return quiz_round(id)


@bp.route('/pick-question', methods=('POST', 'GET'))
@login_required
def pick_question():
    """Deprecated form of `GET /user-lists/{id}/quiz` (removed in Step 16)."""
    user_word_list_id = get_int_arg("userWordListId")
    # Optional and ignored (Q39); the lib still expects a value.
    return quiz_round(user_word_list_id, request.args.get("wordPickStrategy", ""))


def record_answers(user_word_list_id: int):
    """Record the answers of the JSON body for the user's list; 400 for a
    missing or invalid body or an unknown row key, 404 for an unknown or
    foreign list. Nothing is recorded unless all answers are valid."""
    try:
        answers = {int(k): v for k, v in request.get_json(silent=True)["answers"].items()}
    except (KeyError, TypeError, ValueError, AttributeError):
        abort(400)

    word_list = get_own_word_list(user_word_list_id)

    # Reject the whole request before anything is recorded.
    if not all(row_key in word_list.flashcards for row_key in answers):
        abort(400)

    word_list_updated = submit_answers(word_list, answers)
    learning_progress = wordlistquiz.get_learning_progress(word_list_updated)

    WLRepository.update_learning_progress(
        user_word_list_id, get_user().id, word_list_updated)

    return jsonify({"learningProgress": learning_progress})


@bp.route('/user-lists/<int:id>/answers', methods=('POST',))
@login_required
def post_answers(id: int):
    return record_answers(id)


@bp.route('/answer-question', methods=('POST',))
@login_required
def answer_question():
    """Deprecated form of `POST /user-lists/{id}/answers` (removed in Step 16)."""
    return record_answers(get_int_arg("userWordListId"))


@bp.route("/feedback-or-subscribe", methods=('POST',))
def feedback_subscribe():
    form = FeedbackForm(request.form)
    if not form.validate():
        return Response(status=400)
    else:
        FeedbackRepository.insert(name=form.name.data,
                                  email=form.email.data,
                                  is_subscribe=form.is_subscribe.data,
                                  subject=form.subject.data,
                                  message=form.message.data)
        return Response(status=200)


class FeedbackForm(Form):
    name = StringField('name', [validators.Length(min=1, max=120)])
    email = StringField('email', [validators.email()])
    is_subscribe = BooleanField('is_subscribe')
    subject = StringField('subject', [validators.Length(min=0, max=1200)])
    message = StringField('message', [validators.Length(min=0, max=1200)])


@bp.route('/test/raise', methods=('GET',))
def throw_error():
    raise RuntimeError("This is an intentionally raised test exception.")
