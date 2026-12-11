from contextlib import contextmanager
from typing import Iterator, List

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from vocabulary import WordList, wordlistquiz
from vocabulary.dataaccess import build_word_list_csv, save_word_list_learning_progress_json

from .models import WordListMeta, UserWordListMeta, WordListEntry
from .dbmodels import Base, WordListsTable


def create_db_engine(conn_str: str) -> Engine:
    url = make_url(conn_str)
    if url.get_backend_name() == "sqlite" and url.database in (None, "", ":memory:"):
        # An in-memory SQLite database exists per connection; requests run on
        # several threads, so they all share one connection (tests only).
        return create_engine(url, poolclass=StaticPool,
                             connect_args={"check_same_thread": False})
    return create_engine(url)


@contextmanager
def open_repository(engine: Engine) -> Iterator["WLRepository"]:
    """A repository with its own database session, closed at the end (one per
    request, Q195: a request always sees what earlier requests committed)."""
    with Session(engine) as session:
        yield WLRepository(session)


# Any fixed number; it only has to be the same in every worker.
_CREATE_TABLES_LOCK_ID = 727274


def create_missing_tables(engine: Engine):
    """Create the tables that don't exist yet; existing tables and rows stay as they are (Q189).

    create_all checks before it creates but isn't atomic, so server workers starting
    at once on an empty Postgres could both try to create a table (Q203). A transaction
    level advisory lock lets them run one after the other; SQLite has no such lock and
    isn't used with several processes.
    """
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"),
                               {"lock_id": _CREATE_TABLES_LOCK_ID})
        Base.metadata.create_all(connection)


def _build_word_list_entry(entry):

    word_list = build_word_list_csv(lang1=entry.lang1,
                                    lang2=entry.lang2,
                                    flashcards_csv_str=entry.flashcards_csv,
                                    learning_progress_json_str=entry.learning_progress_json)

    meta = UserWordListMeta(
        available_word_list_id=entry.available_word_list_id,
        word_list_display_name=entry.word_list_display_name,
        description=entry.description,
        lang1=entry.lang1,
        lang2=entry.lang2,
        is_added_to_user_word_lists=True,
        user_word_list_id=entry.id,
        csv_filename=None,
        progress=wordlistquiz.get_learning_progress(word_list),
        created_at=entry.created_at,
        last_opened_at=entry.last_modified_at)

    return WordListEntry(word_list=word_list, meta=meta)


class WLRepository:
    def __init__(self, session: Session):
        self._session = session

    def create_item(self, word_list_meta: WordListMeta, csv_str: str, user_id: str, is_addable: bool)\
            -> UserWordListMeta:

        entry = WordListsTable(
            is_addable=is_addable,
            available_word_list_id=word_list_meta.available_word_list_id,
            word_list_display_name=word_list_meta.word_list_display_name,
            description=word_list_meta.description,
            lang1=word_list_meta.lang1,
            lang2=word_list_meta.lang2,
            user_id=user_id,
            flashcards_csv=csv_str,
            learning_progress_json=None
        )

        self._session.add(entry)
        self._session.commit()
        return _build_word_list_entry(entry).meta

    def get_word_list_entries(self, user_id, user_word_list_id=None, available_word_list_id=None)\
            -> List[WordListEntry]:

        filters = {"user_id": user_id}
        if user_word_list_id is not None:
            filters["id"] = user_word_list_id
        if available_word_list_id is not None:
            filters["available_word_list_id"] = available_word_list_id

        entries = self._session.query(WordListsTable).filter_by(**filters)
        return [_build_word_list_entry(entry) for entry in entries]

    def update_learning_progress(self, user_word_list_id, user_id, word_list: WordList):

        entry = self._session \
            .query(WordListsTable).filter_by(id=user_word_list_id, user_id=user_id).first()

        if entry is None:
            raise LookupError("Word list doesn't exist with the given user id and word list id")

        entry.learning_progress_json = \
            save_word_list_learning_progress_json(word_list.learning_progress_codes)

        self._session.commit()
