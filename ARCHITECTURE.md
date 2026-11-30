# Architecture: vocabulary-srv

Status: as-is architecture, approved by the user on 2026-11-30 (Step 5).

## Context

The server is the REST API of the vocabulary app. It offers the shared word
lists, lets a logged-in user clone a shared list into their own word lists,
serves quiz rounds and records answers, and stores feedback.

- Used by: **vocabulary-frontend**, through `/api/vocabulary/…` (the front
  end's dev proxy and nginx strip that prefix; the server's own paths start
  at `/`).
- Uses: **vocabulary-lib** (a copy of its `vocabulary` package is part of
  the server's Docker image, Q11): `wordlistquiz`, `dataaccess`, `WordList`.
  **Postgres** (SQLite in tests) for user word lists and feedback. **AWS
  Cognito** to identify logged-in users.
- Configured by: a `config.py` in the working directory, and the shared word
  lists (metadata YAML + CSV files) next to it; in production both come from
  vocabulary-config.
- HTTP details (paths, parameters, payloads, status codes): the endpoint
  table and JSON shapes under "Interfaces to other repos". They are the only
  HTTP contract (Q16 revised).

## Components

| Component | Module(s) | Responsibility |
|---|---|---|
| app | `vocabulary_srv/__init__.py` | Create the app from configuration, check it, register the other components, turn errors into HTTP responses, `/info`, `flask init-db` |
| auth | `vocabulary_srv/user.py` | Identify the user of a request; protect endpoints; `/auth/*` endpoints |
| catalog | `vocabulary_srv/wordcollections.py` | Read the shared word lists from the metadata YAML |
| api | `vocabulary_srv/routesforquiz.py` | Word-list, quiz and feedback endpoints |
| dto | `vocabulary_srv/models.py` | Response data classes (camelCase JSON) |
| persistence | `vocabulary_srv/dbrepository.py`, `dbmodels.py` | Store and load user word lists, their progress, and feedback |

Dependency rules (allow-list: a component may use only what its row lists;
anything not listed is forbidden; tests are not covered):

| Component | Allowed internal | Allowed external |
|---|---|---|
| app | auth, api, persistence | Flask, click |
| auth | — | Flask, Werkzeug, PyJWT, requests, requests-oauthlib |
| catalog | dto | PyYAML |
| api | auth, catalog, persistence (`dbrepository` only, not the tables in `dbmodels`), dto | Flask, WTForms, vocabulary-lib `wordlistquiz` |
| dto | — | dataclasses-json, vocabulary-lib `WordList` |
| persistence | dto | SQLAlchemy, vocabulary-lib `WordList`, `wordlistquiz`, `dataaccess` |
| all components | — | Python standard library |

The lib's legacy modules (`vocabulary.vocabulary`, `vocabulary.stateless`)
are listed nowhere, so no component may use them. `buildinfo.py` (generated)
belongs to app.

## Interfaces to other repos

**Endpoints** (front-end-facing; "auth" = needs an identified user):

| Method | Path | Auth | Request | Responses | Purpose |
|---|---|---|---|---|---|
| GET | `/shared-lists` | no | — | 200: array of shared lists, in metadata-file order | all shared word lists |
| GET | `/user-lists` | yes | — | 200: array of user lists (empty if none); 401 | the user's own word lists with progress |
| POST | `/clone-word-list` | yes | query `availableWordListId` (int, required) | 200: the user list; 400; 401; 404 | add a shared list to the user's lists; returns the existing one if already added |
| GET | `/pick-question` | yes | query `userWordListId` (int, required), `wordPickStrategy` (string, optional, ignored) | 200: quiz round; 400; 401; 404 | next quiz round of a user list |
| POST | `/pick-question` | yes | as GET | as GET | as GET |
| POST | `/answer-question` | yes | query `userWordListId` (int, required); JSON body `{"answers": {"<rowKey>": true/false}}` (required) | 200: answer result; 400; 401; 404 | record the answers of a round |
| POST | `/feedback-or-subscribe` | no | form: `name` (1–120 chars, required), `email` (valid email, required), `is_subscribe` (bool), `subject` (≤ 1200 chars), `message` (≤ 1200 chars) | 200, no body; 400 | store feedback |
| GET | `/info` | no | — | 200: `{"version": str, "build_date": str}` | version and build date |
| GET | `/auth/profile` | yes | — | 200: `{"username": str}`; 401 | the user's name |
| POST | `/auth/register-guest` | no | — | 200: `{"guestJwt": str, "guestJwtBody": {"guestUserId": str, "expires": str}}` | create a guest user (rebuilt in Step 8) |
| GET | `/auth/sign_in` | no | — | 302 to the Cognito login page | legacy, no contract; removed in Step 8 (Q40) |
| GET | `/auth/aws_cognito_redirect` | no | — | 200: HTML page that stores the token and redirects | legacy, no contract; removed in Step 8 (Q40) |
| GET | `/test/raise` | no | — | 500, exception logged | raises an error on purpose |

400 = missing or invalid parameter or body; 401 = no identified user; 404 =
unknown word list, or one that belongs to another user. Errors carry no body.

**JSON shapes** (camelCase):
- Shared list: `availableWordListId` (int), `wordListDisplayName` (string),
  `description` (string or `null`), `lang1` (language being learned),
  `lang2` (learner's language), `isAddedToUserWordLists` (always `false`),
  `userWordListId` (always `null`), `csvFilename` (string or `null`).
- User list: the shared-list fields with `isAddedToUserWordLists: true`, its
  own `userWordListId` (int), `csvFilename: null`, plus `progress` (number
  0–1), `createdAt` and `lastOpenedAt` (string or `null`; currently always
  `null`).
- Quiz round: `{"quizList": [quiz entries], "learningProgress": <number
  0–1>}`; quiz entries are the lib's quiz-entry JSON, unchanged (exactly one
  of `question` and `flashcard` is non-null).
- Answer result: `{"learningProgress": <number 0–1>}`.
- Errors: status code only, no body.

**Identifying the user** (auth):
- `Authorization: <token>` header: the server asks Cognito
  (`{AWS_COGNITO_DOMAIN}/oauth2/userInfo`) with that header; on HTTP 200 the
  user is the returned `username`, otherwise the request is anonymous.
- `Guest-Authentication-Token: <jwt>` header (guest login, removed in Step 8):
  the user is the JWT's `guestUserId`; the value `null` means anonymous.
- No header: anonymous. An anonymous request to an "auth" endpoint gets 401.

**Configuration keys** (`config.py`): `SQLALCHEMY_DATABASE_URI` (required),
`SECRET_KEY` (required unless `TESTING` or `DEBUG`), `AWS_COGNITO_DOMAIN`,
`AWS_COGNITO_USER_POOL_CLIENT_ID`, `AWS_COGNITO_USER_POOL_CLIENT_SECRET`,
`AWS_COGNITO_REDIRECT_URL`, `SHARED_WORKBOOKS_METADATA` (default
`shared_collections_metadata.yml`), `SHARED_WORKBOOKS_PATH` (default
`shared_collections`), `TESTING`, `DEBUG`. Paths are relative to the working
directory.

**Shared-list metadata YAML**: a list of entries with
`available_word_list_id` (int, unique), `word_list_display_name`,
`description`, `lang1`, `lang2`, `csv_filename` (a word-list CSV in the lib's
format, in `SHARED_WORKBOOKS_PATH`).

**Database schema** (existing production data depends on it):
- `word_lists_table`: `id` (int, primary key = `userWordListId`), `user_id`
  (string, required), `available_word_list_id` (int), `is_addable`,
  `created_at`, `last_modified_at`, `word_list_display_name`, `description`,
  `lang1`, `lang2`, `flashcards_csv` (the CSV text, copied at clone time),
  `learning_progress_json` (the lib's progress JSON, `null` until the first
  answer).
- `feedback`: `id`, `submitted_at`, `name`, `email`, `is_subscribe`,
  `subject`, `message`.

## app

Responsibility: build a working app from configuration or refuse to start,
and turn errors into HTTP responses.

| ID | Given | When | Then |
|---|---|---|---|
| SRV-APP-1 | a running app | `GET /info` | 200, JSON with `version` and `build_date` |
| SRV-APP-2 | a running app | `GET /does-not-exist` | 404 |
| SRV-APP-3 | a running app | `DELETE /shared-lists` | 405 |
| SRV-APP-4 | a running app | `GET /test/raise` | 500, empty body, the exception is logged |
| SRV-APP-5 | a configuration without `SQLALCHEMY_DATABASE_URI` | the app is created | `ValueError` |
| SRV-APP-6 | a configuration without `SECRET_KEY`, `TESTING` and `DEBUG` false | the app is created | `ValueError` |
| SRV-APP-7 | a configuration whose metadata file doesn't exist | the app is created | `FileNotFoundError` |
| SRV-APP-8 | a database with data | `flask init-db` | all tables exist and are empty (existing data is deleted) |
| SRV-APP-9 | the app | its routes and methods are compared with the endpoint table | every route (except Flask's built-in `/static/…`) is a row with its method, and every row's method and path exists in the app |

## auth

Responsibility: tell who sends a request, and keep anonymous requests out of
protected endpoints.

| ID | Given | When | Then |
|---|---|---|---|
| SRV-AUTH-1 | no auth header | `GET /user-lists`, `POST /clone-word-list`, `GET /pick-question`, `POST /answer-question` | 401 each |
| SRV-AUTH-2 | Cognito userinfo (stubbed at the HTTP boundary) answers 200 with username `alice` | `GET /auth/profile` with an `Authorization` header | 200, `{"username": "alice"}` |
| SRV-AUTH-3 | Cognito userinfo answers 401 | `GET /user-lists` with an `Authorization` header | 401 |
| SRV-AUTH-4 | no auth header | `GET /auth/profile` | 401 |
| SRV-AUTH-5 | a guest token from `POST /auth/register-guest` | `GET /user-lists` with it as `Guest-Authentication-Token` | 200, `[]` |
| SRV-AUTH-6 | `Guest-Authentication-Token: null` | `GET /user-lists` | 401 |

## catalog

Responsibility: offer the shared word lists defined in the metadata YAML.

| ID | Given | When | Then |
|---|---|---|---|
| SRV-CAT-1 | metadata with list 1 "Short list for testing" (Finnish, English, `testdict_shorttest.csv`) and list 2 | `GET /shared-lists` without auth | 200, 2 entries in file order; entry 1 has `availableWordListId` 1, `wordListDisplayName` "Short list for testing", `lang1` Finnish, `lang2` English, `csvFilename` `testdict_shorttest.csv`, `isAddedToUserWordLists` false, `userWordListId` null |

## api

Responsibility: the user's word lists, quiz rounds and answers, and feedback.
The pool of wrong answer options for a list is all `lang1` expressions of the
same list.

| ID | Given | When | Then |
|---|---|---|---|
| SRV-API-1 | user alice without lists | `GET /user-lists` | 200, `[]` |
| SRV-API-2 | user alice | `POST /clone-word-list?availableWordListId=1` | 200, a user list with an integer `userWordListId`, `availableWordListId` 1, `isAddedToUserWordLists` true, `progress` 0.0, `csvFilename` null |
| SRV-API-3 | alice has cloned list 1 | she clones list 1 again | 200, the same `userWordListId`; `GET /user-lists` still has 1 entry |
| SRV-API-4 | alice has cloned lists 1 and 2 | `GET /user-lists` | 200, 2 entries |
| SRV-API-5 | alice has cloned list 1 | bob calls `GET /user-lists`, then clones list 1 | bob's lists are `[]`; his clone gets a different `userWordListId` |
| SRV-API-6 | alice | `POST /clone-word-list?availableWordListId=99` (no such list) | 404 (Q39) |
| SRV-API-7 | alice | `POST /clone-word-list` without parameter | 400 (Q39) |
| SRV-API-8 | valid form data | `POST /feedback-or-subscribe` | 200; one more feedback entry is stored |
| SRV-API-9 | form data with an invalid email, or an empty name | `POST /feedback-or-subscribe` | 400; nothing is stored |

## api: quiz

| ID | Given | When | Then |
|---|---|---|---|
| SRV-QUIZ-1 | alice's clone of the 15-word list 1, nothing answered | `GET /pick-question?userWordListId=<id>&wordPickStrategy=dummy` | 200, `quizList` with 10 entries (5 flashcards, then 5 questions, as in the lib's LIB-QUIZ-1), `learningProgress` 0.0 |
| SRV-QUIZ-2 | as SRV-QUIZ-1 | the same request with `POST` | 200, same structure |
| SRV-QUIZ-3 | as SRV-QUIZ-1 | the questions' options are inspected | every option is a `lang1` expression of list 1 |
| SRV-QUIZ-4 | as SRV-QUIZ-1 | `POST /answer-question?userWordListId=<id>` with `{"answers": {"0": true, "1": true}}` | 200, `learningProgress` = 2 × 0.5 / 15 ≈ 0.0667; `GET /user-lists` shows the same `progress`; the next `GET /pick-question` reports the same `learningProgress` |
| SRV-QUIZ-5 | alice's list id | bob requests `GET /pick-question` or `POST /answer-question` for it | 404 (Q39) |
| SRV-QUIZ-6 | alice's list id | `GET /pick-question?userWordListId=<id>` without `wordPickStrategy` | 200 (the parameter is optional and ignored, Q39) |
| SRV-QUIZ-7 | alice's list of 15 words | answers for row key 999 | 400; progress unchanged (Q39) |

## dto and persistence

No acceptance rows of their own: their behaviour is visible through the api
rows. The database schema above is part of the contract; a change to it is a
contract change (and needs a migration of existing data).

## Legacy

- `GET /auth/sign_in` and `GET /auth/aws_cognito_redirect` (server-side
  Cognito login): not used by the front end, no contract, removed in Step 8
  (Q40).
- Guest login (`/auth/register-guest`, `Guest-Authentication-Token`): has a
  contract until Step 8 removes it (Q6). Guest tokens' `expires` field is not
  checked.
- `dto` repeats the lib's quiz classes (`Flashcard`, `MultipleChoiceQuiz`,
  `QuizEntry`); the lib's are the ones actually serialized.

## Decisions

- The server contains a copy of the lib (Q11); this contract covers the
  server with the lib version in `../vocabulary-lib` on `feature/restructuring`.
- Errors carry no body; the front end reacts to the status code only.
- Client errors (Q39): 404 for unknown or foreign list ids, 400 for missing
  or invalid parameters and answer keys; `wordPickStrategy` is optional and
  ignored.
- The endpoint table in this document is the only HTTP contract;
  `openapi.yaml` was removed (Q16 revised, 2026-11-30). SRV-APP-9 checks
  the table against the app's routes (Q57).
- persistence may use the lib's `WordList`, which it builds and returns
  (Q43, 2026-11-30).
- Dependency rules are allow-lists ("Allowed internal", "Allowed external"):
  anything not listed is forbidden (Q45, approved 2026-11-30).
