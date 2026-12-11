# Architecture: vocabulary-srv

Status: as-is architecture, approved by the user on 2026-11-30 (Step 5).

## Context

The server is the REST API of the vocabulary app. It offers the shared word
lists, lets a logged-in user clone a shared list into their own word lists,
and serves quiz rounds and records answers.

- Used by: **vocabulary-frontend**, through `/api/vocabulary/…` (the front
  end's dev proxy and nginx strip that prefix; the server's own paths start
  at `/`).
- Uses: **vocabulary-lib** (a copy of its `vocabulary` package is part of
  the server's Docker image, Q11): `wordlistquiz`, `dataaccess`, `WordList`.
  **Postgres** (SQLite in tests) for user word lists. **AWS
  Cognito**: the user pool's public keys, to check login tokens.
- Configured by: a `config.py` in the working directory, and the shared word
  lists (metadata YAML + CSV files) next to it; in production both come from
  vocabulary-config.
- HTTP details (paths, parameters, payloads, status codes): the endpoint
  table and JSON shapes under "Interfaces to other repos". They are the only
  HTTP contract (Q16 revised).

## Components

| Component | Module(s) | Responsibility |
|---|---|---|
| app | `vocabulary_srv/__init__.py` | Create the app from configuration, check it, create the database tables that don't exist yet, register the other components, turn errors into HTTP responses, `/info` |
| auth | `vocabulary_srv/user.py` | Identify the user of a request; protect endpoints; `/auth/*` endpoints |
| catalog | `vocabulary_srv/wordcollections.py` | Read the shared word lists from the metadata YAML |
| api | `vocabulary_srv/routesforquiz.py` | Word-list and quiz endpoints |
| dto | `vocabulary_srv/models.py` | Response data classes (camelCase JSON) |
| persistence | `vocabulary_srv/dbrepository.py`, `dbmodels.py` | Store and load user word lists and their progress |

Dependency rules (allow-list: a component may use only what its row lists;
anything not listed is forbidden; tests are not covered):

| Component | Allowed internal | Allowed external |
|---|---|---|
| app | auth, api, persistence | FastAPI |
| auth | — | FastAPI, PyJWT (with `cryptography`) |
| catalog | dto | PyYAML |
| api | auth, catalog, persistence (`dbrepository` only, not the tables in `dbmodels`), dto | FastAPI, vocabulary-lib `wordlistquiz` |
| dto | — | dataclasses-json, vocabulary-lib `WordList` |
| persistence | dto | SQLAlchemy, vocabulary-lib `WordList`, `wordlistquiz`, `dataaccess` |
| all components | — | Python standard library |

"FastAPI" includes the Starlette and Pydantic packages it is built on (Q186).

The lib's legacy modules (`vocabulary.vocabulary`, `vocabulary.stateless`)
are listed nowhere, so no component may use them.

## Interfaces to other repos

**Endpoints** (front-end-facing; "auth" = needs an identified user):

| Method | Path | Auth | Request | Responses | Purpose |
|---|---|---|---|---|---|
| GET | `/shared-lists` | no | — | 200: array of shared lists, in metadata-file order | all shared word lists |
| GET | `/user-lists` | yes | — | 200: array of user lists (empty if none); 401 | the user's own word lists with progress |
| POST | `/user-lists` | yes | JSON body `{"sharedListId": int}` (required) | 201: the new user list; 200: the user list the user already had for this shared list; 401; 404; 422 | create a user list from a shared list (clone); a second call for the same shared list creates nothing |
| GET | `/user-lists/{id}/quiz` | yes | — | 200: quiz round; 401; 404; 422 | next quiz round of user list `{id}` |
| POST | `/user-lists/{id}/answers` | yes | JSON body `{"answers": {"<rowKey>": true/false}}` (required) | 200: answer result; 401; 404; 422 | record the answers of a round of user list `{id}` |
| GET | `/info` | no | — | 200: `{}` | shows that the server is running (health check of the local stack) |
| GET | `/auth/profile` | yes | — | 200: `{"username": str}`; 401 | the user's name |
| POST | `/auth/register-guest` | no | — | 200: `{"token": str}` | create a guest user; the token is valid for 3 hours |

`{id}` is a user list's `userWordListId`. 422 = the request's form is
invalid: a non-numeric `{id}` (both `/user-lists/{id}/…` endpoints); for
both POST endpoints: no body, a body that isn't JSON or isn't sent as
`application/json`, or a missing or wrongly typed field (`sharedListId`
must be a JSON integer: `"1"`, `1.0` and `true` give 422); for answers
also a row key the list doesn't have (Q187, Q199, Q200);
401 = no identified user; 404 = unknown shared list, unknown user list, or
one that belongs to another user; 503 = the Cognito
keys can't be loaded (only requests carrying a Cognito token, on endpoints
marked "auth"). Error bodies are FastAPI's defaults (such as
`{"detail": …}`) and aren't part of the contract (Q201, Q204).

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
- Errors: FastAPI's default bodies; not part of the contract (Q201).

**Identifying the user** (auth):
- `Authorization: Bearer <JWT>` header: the server checks the token itself
  and never calls Cognito per request. It reads the token's `iss` first and
  checks the token only with that issuer's key and algorithm; the algorithm
  is never taken from the token. Trusted issuers:

  | Issuer (`iss`) | Key | Algorithm | Claims checked | User id |
  |---|---|---|---|---|
  | `AWS_COGNITO_ISSUER` | the user pool's public keys from `AWS_COGNITO_JWKS_URL` | RS256 | `exp` (no leeway), `token_use` = `access`, `client_id` = `AWS_COGNITO_USER_POOL_CLIENT_ID` | the `username` claim |
  | `vocabulary-srv` (guest tokens from `/auth/register-guest`) | `SECRET_KEY` | HS256 | `exp` (no leeway), `sub` starts with `guest:` | `sub` (`guest:<random id>`) |

  Unknown issuer, wrong signature or algorithm, expired token or a failed
  claim: the request is anonymous. Without `AWS_COGNITO_ISSUER`, Cognito
  tokens are anonymous too.
- Cognito keys: downloaded from `AWS_COGNITO_JWKS_URL` on first use and kept
  in memory. A token naming an unknown key id causes a new download, at
  most one per 5 minutes counted from the previous download, so a key
  rotation is picked up with one download. If a needed download fails (on
  first use, or for an unknown key id), a request carrying a Cognito token
  to an "auth" endpoint gets 503.
- A valid token can't be revoked before it expires; signing out only drops
  it in the browser.
- Guest users: anyone may create one (the endpoint is public, also in
  production). A guest is a user like any other, with their own word lists;
  guest data is never cleaned up and creating guests isn't rate-limited
  (technical debt, Q50, Q51).
- No header: anonymous. An anonymous request to an "auth" endpoint gets 401;
  a request whose form is invalid (e.g. a body that isn't JSON) may get
  422 first, in FastAPI's order (Q204).

**Configuration keys** (`config.py`): `SQLALCHEMY_DATABASE_URI` (required),
`SECRET_KEY` (signs guest tokens; required unless `TESTING` or `DEBUG`, in
which case a random key is generated at start, so guest tokens become
invalid after a restart; with several server processes, set it from
outside so all share it), `AWS_COGNITO_ISSUER`
(optional; `https://cognito-idp.<region>.amazonaws.com/<user pool id>`),
`AWS_COGNITO_USER_POOL_CLIENT_ID` (compared with the token's `client_id`),
`AWS_COGNITO_JWKS_URL` (optional; default
`<AWS_COGNITO_ISSUER>/.well-known/jwks.json`; tests use a `file://` URL of
a local file with test keys), `SHARED_WORKBOOKS_METADATA` (default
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
- The server creates the tables that don't exist yet when it starts;
  existing tables and their data are never changed by that (Q189). There
  is no command that empties the database.
- The `feedback` table was removed (Q94). An existing database drops it by
  hand once: `DROP TABLE feedback;` (the user, when deploying Step 16,
  Q101).

## app

Responsibility: build a working app from configuration or refuse to start,
and turn errors into HTTP responses.

| ID | Given | When | Then |
|---|---|---|---|
| SRV-APP-1 | a running app | `GET /info` | 200, JSON `{}` (Q167) |
| SRV-APP-2 | a running app | `GET /does-not-exist` | 404 |
| SRV-APP-3 | a running app | `DELETE /shared-lists` | 405 |
| SRV-APP-4 | an app to which the test adds a route that raises an exception | that route is called | 500, the exception is logged (Q95) |
| SRV-APP-5 | a configuration without `SQLALCHEMY_DATABASE_URI` | the app is created | `ValueError` |
| SRV-APP-6 | a configuration without `SECRET_KEY`, `TESTING` and `DEBUG` false | the app is created | `ValueError` |
| SRV-APP-7 | a configuration whose metadata file doesn't exist | the app is created | `FileNotFoundError` |
| SRV-APP-8 | a database without tables | the app is created with it | all tables exist and are empty (Q189) |
| SRV-APP-9 | the app | its routes and methods are compared with the endpoint table | every route (except FastAPI's documentation pages `/docs`, `/docs/oauth2-redirect`, `/redoc` and `/openapi.json`, which are not checked, Q188) is a row with its method, and every row's method and path exists in the app |
| SRV-APP-10 | a configuration without `SECRET_KEY`, `DEBUG` true | the app is created and `POST /auth/register-guest` is called | the app starts; 200 with a token |
| SRV-APP-11 | a database in which alice has cloned list 1 and answered once | the app is created again with it | alice's user list and its progress are unchanged (Q189) |

## auth

Responsibility: tell who sends a request, and keep anonymous requests out of
protected endpoints.

| ID | Given | When | Then |
|---|---|---|---|
| SRV-AUTH-1 | no auth header | `GET /user-lists`, `POST /user-lists`, `GET /user-lists/1/quiz`, `POST /user-lists/1/answers` | 401 each |
| SRV-AUTH-2 | an access token for `alice`: `iss` = `AWS_COGNITO_ISSUER`, `token_use` `access`, the configured `client_id`, valid `exp`, signed RS256 with the key served at `AWS_COGNITO_JWKS_URL` (in tests: a test key pair in a local file) | `GET /auth/profile` with `Authorization: Bearer <token>` | 200, `{"username": "alice"}` |
| SRV-AUTH-3 | the token of SRV-AUTH-2 changed in one way each: expired; signed with another key; `token_use` = `id`; another `client_id`; another `iss` | `GET /user-lists` with it | 401 each |
| SRV-AUTH-4 | no auth header | `GET /auth/profile` | 401 |
| SRV-AUTH-5 | a token from `POST /auth/register-guest` | `GET /auth/profile` and `GET /user-lists` with `Authorization: Bearer <token>` | 200, a `username` starting with `guest:`; 200, `[]` |
| SRV-AUTH-6 | a token from `POST /auth/register-guest` | `GET /user-lists` with it as `Guest-Authentication-Token` and no `Authorization` header | 401 (the old header is no longer read) |
| SRV-AUTH-7 | a token with the claims of SRV-AUTH-2, but HS256 with the user pool's public key as the secret | `GET /user-lists` with it | 401 |
| SRV-AUTH-8 | `Authorization: Bearer other` (not a JWT) | `GET /user-lists` | 401 |
| SRV-AUTH-9 | `AWS_COGNITO_JWKS_URL` can't be read, the token of SRV-AUTH-2 | `GET /user-lists` with it | 503 |
| SRV-AUTH-10 | keys already loaded | two requests within 5 minutes, each with a token naming a key id that isn't in the key file | `AWS_COGNITO_JWKS_URL` is read at most once more; both 401 |
| SRV-AUTH-11 | no `AWS_COGNITO_ISSUER` configured, the token of SRV-AUTH-2 | `GET /user-lists` with it | 401 |
| SRV-AUTH-12 | a running app | `GET /auth/sign_in` and `GET /auth/aws_cognito_redirect` | 404 each |
| SRV-AUTH-13 | keys already loaded; then a new key is added to the key file (key rotation) | `GET /user-lists` with a token for `alice` signed with the new key | `AWS_COGNITO_JWKS_URL` is read once more; 200 |
| SRV-AUTH-14 | a token with the claims of SRV-AUTH-2 and `alg` = `none`, without signature | `GET /user-lists` with it | 401 |
| SRV-AUTH-15 | a guest token | `POST /user-lists` with `{"sharedListId": 1}`, then `GET /user-lists/<id>/quiz` for the returned list | 201; then 200 with a quiz round as in SRV-QUIZ-1 |
| SRV-AUTH-16 | two guest tokens; only the first guest has cloned list 1, and `alice` has cloned list 2 | the second guest and `alice` call `GET /user-lists` | the second guest: `[]`; `alice`: only her list 2 |
| SRV-AUTH-17 | a guest token changed in one way each: expired; signed with another key; signed RS256 with the test Cognito key but `iss` = `vocabulary-srv`; signed with `SECRET_KEY` but `sub` = `alice` (no `guest:` prefix); signed HS256 with `SECRET_KEY` but `iss` = `AWS_COGNITO_ISSUER` | `GET /user-lists` with it | 401 each |
| SRV-AUTH-18 | — | `POST /auth/register-guest` | the returned token's `exp` is 3 hours after its `iat` |

## catalog

Responsibility: offer the shared word lists defined in the metadata YAML.

| ID | Given | When | Then |
|---|---|---|---|
| SRV-CAT-1 | metadata with list 1 "Short list for testing" (Finnish, English, `testdict_shorttest.csv`) and list 2 | `GET /shared-lists` without auth | 200, 2 entries in file order; entry 1 has `availableWordListId` 1, `wordListDisplayName` "Short list for testing", `lang1` Finnish, `lang2` English, `csvFilename` `testdict_shorttest.csv`, `isAddedToUserWordLists` false, `userWordListId` null |

## api

Responsibility: the user's word lists, quiz rounds and answers.
The pool of wrong answer options for a list is all `lang1` expressions of the
same list.

| ID | Given | When | Then |
|---|---|---|---|
| SRV-API-1 | user alice without lists | `GET /user-lists` | 200, `[]` |
| SRV-API-2 | user alice | `POST /user-lists` with `{"sharedListId": 1}` | 201, a user list with an integer `userWordListId`, `availableWordListId` 1, `isAddedToUserWordLists` true, `progress` 0.0, `csvFilename` null |
| SRV-API-3 | alice has cloned list 1 | `POST /user-lists` with `{"sharedListId": 1}` again | 200, the same `userWordListId`; `GET /user-lists` still has 1 entry |
| SRV-API-4 | alice has cloned lists 1 and 2 | `GET /user-lists` | 200, 2 entries |
| SRV-API-5 | alice has cloned list 1 | bob calls `GET /user-lists`, then `POST /user-lists` with `{"sharedListId": 1}` | bob's lists are `[]`; his clone gets 201 and a different `userWordListId` |
| SRV-API-6 | alice | `POST /user-lists` with `{"sharedListId": 99}` (no such list) | 404 (Q39) |
| SRV-API-7 | alice | `POST /user-lists` with no body; with `{}`; with `{"sharedListId": "1"}`; with `{"sharedListId": true}`; with `{"sharedListId": 1.0}`; with `{"sharedListId": 1}` sent as `text/plain` | 422 each, and no user list is created (Q39, Q99, Q102, Q103, Q187, Q199) |
| SRV-API-11 | a running app and a logged-in user | `POST /clone-word-list?availableWordListId=1`, `GET /pick-question?userWordListId=1`, `POST /pick-question?userWordListId=1`, `POST /answer-question?userWordListId=1`, `POST /feedback-or-subscribe`, `GET /test/raise` | 404 each |

## api: quiz

| ID | Given | When | Then |
|---|---|---|---|
| SRV-QUIZ-1 | alice's clone of the 15-word list 1, nothing answered | `GET /user-lists/<id>/quiz` | 200, `quizList` with 10 entries (5 flashcards, then 5 questions, as in the lib's LIB-QUIZ-1), `learningProgress` 0.0 |
| SRV-QUIZ-3 | as SRV-QUIZ-1 | the questions' options are inspected | every option is a `lang1` expression of list 1 |
| SRV-QUIZ-4 | as SRV-QUIZ-1 | `POST /user-lists/<id>/answers` with `{"answers": {"0": true, "1": true}}` | 200, `learningProgress` = 2 × 0.5 / 15 ≈ 0.0667; `GET /user-lists` shows the same `progress`; the next `GET /user-lists/<id>/quiz` reports the same `learningProgress` |
| SRV-QUIZ-5 | alice's list id | bob calls `GET /user-lists/<id>/quiz` or `POST /user-lists/<id>/answers` with `{"answers": {"0": true}}` for it | 404 each; alice's progress unchanged (Q39) |
| SRV-QUIZ-7 | alice's list of 15 words | `POST /user-lists/<id>/answers` with answers for row key 999 | 422; progress unchanged (Q39, Q200) |
| SRV-QUIZ-8 | alice | `GET /user-lists/abc/quiz`; `GET /user-lists/99999/quiz` (no such list) | 422; 404 (Q98, Q187) |

## dto and persistence

No acceptance rows of their own: their behaviour is visible through the api
rows. The database schema above is part of the contract; a change to it is a
contract change (and needs a migration of existing data).

## Legacy

- `dto` repeats the lib's quiz classes (`Flashcard`, `MultipleChoiceQuiz`,
  `QuizEntry`); the lib's are the ones actually serialized.

## Decisions

- The server contains a copy of the lib (Q11); this contract covers the
  server with the lib version in `../vocabulary-lib` on `feature/restructuring`.
- Error bodies are FastAPI's defaults and not part of the contract; the
  front end reacts to the status code only (Q187, Q201).
- Client errors (Q39, Q187): 404 for unknown or foreign list ids, 422 for
  missing or invalid bodies, answer keys and path parameters.
- The endpoint table in this document is the only HTTP contract;
  `openapi.yaml` was removed (Q16 revised, 2026-11-30). SRV-APP-9 checks
  the table against the app's routes (Q57).
- persistence may use the lib's `WordList`, which it builds and returns
  (Q43, 2026-11-30).
- Dependency rules are allow-lists ("Allowed internal", "Allowed external"):
  anything not listed is forbidden (Q45, approved 2026-11-30).
- The server checks Cognito access tokens itself (signature and claims),
  without calling Cognito per request; signed-out tokens stay valid until
  they expire (Q5 extended, Q49, Q65, approved 2026-11-30).
- The server-side Cognito login was removed (Q40).
- Guest login is kept and rebuilt: the server issues guest tokens and checks
  them with the same issuer check as Cognito tokens; the endpoint is public,
  also in production (it can't forge tokens or reach other users' data; the
  remaining risk is database growth, Q50, Q51) (Q6 revised, Q54, Q60,
  approved 2026-11-30).
- Resource-style paths (Q88–Q90, Q98–Q100, approved 2026-12-05): plural
  collections `/shared-lists`, `/user-lists`; a user list's quiz round and
  answers are `/user-lists/{id}/quiz` and `/user-lists/{id}/answers`;
  cloning is `POST /user-lists` with `{"sharedListId": …}` (201 when
  created, 200 when the user already had it). JSON field names are
  unchanged (Q92). The old paths were removed in Step 16, together with
  the legacy feedback endpoint, its table and `/test/raise` (Q91, Q94).
- FastAPI instead of Flask (Q186, Steps 27–28). The API follows FastAPI's
  conventions (Q187): 422 instead of 400 (also for unknown answer row
  keys, Q200), FastAPI's error bodies and handling of trailing slashes;
  `sharedListId` stays a strict JSON integer (Q199). Where a detail
  doesn't change what the app does, FastAPI's default is used and the
  contract doesn't fix it (Q204). The front end reads only status codes and 401
  didn't change, so it is unchanged. FastAPI's documentation pages are
  turned off but not checked (Q188). The server creates missing tables
  at start instead of `flask init-db` (Q189) and runs with uvicorn
  (Q190). `config.py` and its keys are unchanged; `DEBUG` never turns on
  the framework's debug mode (Q191). Each request has its own database
  session (Q195).
