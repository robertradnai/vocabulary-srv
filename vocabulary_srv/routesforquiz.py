import os
from typing import Dict, Iterator, List

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt
from vocabulary import wordlistquiz
from vocabulary.wordlistquiz import create_quiz_round, submit_answers

from .models import WordListMeta, PickQuestionsResponse, WordListEntry
from .wordcollections import show_shared_collections

from .user import User, require_user
from .dbrepository import WLRepository, open_repository

router = APIRouter()


class CloneRequest(BaseModel):
    # Only a JSON integer counts: "1", 1.0 and true don't (Q199).
    shared_list_id: StrictInt = Field(alias="sharedListId")


class AnswersRequest(BaseModel):
    answers: Dict[int, bool]


def get_repository(request: Request) -> Iterator[WLRepository]:
    """Dependency: a repository with its own database session per request (Q195)."""
    with open_repository(request.app.state.engine) as repository:
        yield repository


@router.get('/shared-lists')
def get_shared_lists(request: Request):

    word_list_elements: List[WordListMeta] = show_shared_collections(
        request.app.state.list_metadata_path)

    return [word_list_element.to_dict() for word_list_element in word_list_elements]


@router.get('/user-lists')
def get_user_lists(user: User = Depends(require_user),
                   repository: WLRepository = Depends(get_repository)):
    word_list_entries = repository.get_word_list_entries(user_id=user.id)
    return [entry.meta.to_dict() for entry in word_list_entries]


def get_available_list_meta_from_id(request: Request, word_list_id: int) -> WordListMeta:
    for meta in show_shared_collections(request.app.state.list_metadata_path):
        if meta.available_word_list_id == word_list_id:
            return meta
    raise HTTPException(status_code=404)


def get_own_word_list(repository: WLRepository, user: User, user_word_list_id: int):
    """The user's word list; 404 if it doesn't exist or belongs to another user."""
    entries = repository.get_word_list_entries(
        user_word_list_id=user_word_list_id, user_id=user.id)
    if not entries:
        raise HTTPException(status_code=404)
    return entries[0].word_list


def clone_shared_list(request: Request, repository: WLRepository, user: User, av_wl_id: int):
    """The user's list of the shared list `av_wl_id` and whether it was created
    now; an existing one is returned without creating another. 404 if the
    shared list doesn't exist."""
    user_id = user.id

    existing_wls: List[WordListEntry] = repository \
        .get_word_list_entries(user_id=user_id,
                               available_word_list_id=av_wl_id)

    if len(existing_wls) > 1:
        raise ValueError(f'Illegal state: av. word list {av_wl_id} has been'
                         f'added to user ID {user_id} more than once!')

    if existing_wls:
        return existing_wls[0].meta, False

    av_list_meta = get_available_list_meta_from_id(request, av_wl_id)
    wl_csv_path = os.path.join(request.app.state.list_folder_path, av_list_meta.csv_filename)
    if not os.path.exists(wl_csv_path):
        raise HTTPException(status_code=404)

    with open(wl_csv_path) as f:
        flashcards_csv_str = f.read()

    return repository.create_item(av_list_meta, flashcards_csv_str, user_id, False), True


@router.post('/user-lists')
def create_user_list(request: Request, body: CloneRequest = Body(),
                     user: User = Depends(require_user),
                     repository: WLRepository = Depends(get_repository)):
    user_list_meta, created = clone_shared_list(request, repository, user, body.shared_list_id)
    return JSONResponse(user_list_meta.to_dict(), status_code=201 if created else 200)


@router.get('/user-lists/{id}/quiz')
def get_quiz_round(id: int, user: User = Depends(require_user),
                   repository: WLRepository = Depends(get_repository)):
    """Next quiz round of the user's list; 404 for an unknown or foreign list."""
    word_list = get_own_word_list(repository, user, id)

    def generate_alternatives(word_list):
        alternatives = []
        for _, flashcard in word_list.flashcards.items():
            alternatives.append(flashcard.lang1)
        return alternatives

    quiz_entries = create_quiz_round(word_list, "", generate_alternatives(word_list))
    learning_progress = wordlistquiz.get_learning_progress(word_list)

    return PickQuestionsResponse(quiz_list=quiz_entries,
                                 learning_progress=learning_progress).to_dict()


@router.post('/user-lists/{id}/answers')
def post_answers(id: int, body: AnswersRequest = Body(),
                 user: User = Depends(require_user),
                 repository: WLRepository = Depends(get_repository)):
    """Record the answers for the user's list; 422 for an unknown row key, 404
    for an unknown or foreign list. Nothing is recorded unless all answers are
    valid."""
    word_list = get_own_word_list(repository, user, id)

    # Reject the whole request before anything is recorded (Q200).
    if not all(row_key in word_list.flashcards for row_key in body.answers):
        raise HTTPException(status_code=422)

    word_list_updated = submit_answers(word_list, body.answers)
    learning_progress = wordlistquiz.get_learning_progress(word_list_updated)

    repository.update_learning_progress(id, user.id, word_list_updated)

    return {"learningProgress": learning_progress}
