import logging
import os
import re
from logging.config import dictConfig as loggingDictConfig

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse

from .dbrepository import create_db_engine, create_missing_tables

loggingDictConfig({
    'version': 1,
    # uvicorn configures its loggers before it imports the app; keep them.
    'disable_existing_loggers': False,
    'formatters': {'default': {
        'format': '[%(asctime)s] %(levelname)s in %(module)s: %(message)s',
    }},
    'handlers': {'stderr': {
        'class': 'logging.StreamHandler',
        'stream': 'ext://sys.stderr',
        'formatter': 'default'
    }},
    'root': {
        'level': "INFO",
        'handlers': ['stderr']
    }
})

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = {
    "SHARED_WORKBOOKS_PATH": "shared_collections",
    "SHARED_WORKBOOKS_METADATA": "shared_collections_metadata.yml",
    "TESTING": False,
    "DEBUG": False,
}


class MergeSlashes:
    """ASGI middleware: a path with repeated slashes is routed as if it had
    single ones. The front end's nginx sends `/api/vocabulary/auth/x` as
    `//auth/x` (it strips `/api/vocabulary` but keeps the slash after it);
    the server before Step 28 merged the slashes, Starlette doesn't."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and "//" in scope["path"]:
            scope = dict(scope)
            scope["path"] = re.sub(r"/{2,}", "/", scope["path"])
            if "raw_path" in scope:
                scope["raw_path"] = re.sub(rb"/{2,}", b"/", scope["raw_path"])
        await self.app(scope, receive, send)


def load_config_file(path: str) -> dict:
    """The upper-case names of a Python configuration file (the keys as before
    the move to FastAPI). A missing file raises FileNotFoundError."""
    namespace = {"__file__": path}
    with open(path, "rb") as f:
        exec(compile(f.read(), path, "exec"), namespace)
    return {key: value for key, value in namespace.items() if key.isupper()}


def create_app(test_config=None) -> FastAPI:
    """Create and configure the application.

    Without `test_config`, the configuration is `config.py` in the working
    directory. Paths in it are relative to the working directory."""

    base_path = os.getcwd()
    config = dict(DEFAULT_CONFIG)
    config.update(load_config_file(os.path.join(base_path, "config.py"))
                  if test_config is None else test_config)

    # Only the app's own log level; the framework's debug mode stays off (Q191).
    if config.get("DEBUG"):
        logger.setLevel("DEBUG")

    # Check if the necessary files are present
    list_metadata_path = os.path.join(base_path, config["SHARED_WORKBOOKS_METADATA"])
    if not os.path.isfile(list_metadata_path):
        raise FileNotFoundError(f"Word list metadata wasn't found at {list_metadata_path}")

    list_folder_path = os.path.join(base_path, config["SHARED_WORKBOOKS_PATH"])
    if not os.path.isdir(list_folder_path):
        raise FileNotFoundError(f"Word lists folder wasn't found at {list_folder_path}")

    if config.get("SQLALCHEMY_DATABASE_URI") is None:
        exc_msg = "SQLALCHEMY_DATABASE_URI is not set, terminating app..."
        logger.debug(exc_msg)
        raise ValueError(exc_msg)

    # An empty key counts as missing: guest tokens signed with it could be forged.
    secret_key_missing = not config.get("SECRET_KEY")
    debug_or_testing = config.get("DEBUG") or config.get("TESTING")
    if secret_key_missing and debug_or_testing:
        config["SECRET_KEY"] = os.urandom(24)
        logger.debug("Debug or test mode detected, generating secret key...")

    if secret_key_missing and not debug_or_testing:
        exc_msg = "Secret key isn't found in the provided configuration for production app!"
        logger.debug(exc_msg)
        raise ValueError(exc_msg)

    # Documentation pages off (Q188); never debug=True, also not with DEBUG (Q191).
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(MergeSlashes)
    app.state.config = config
    app.state.list_metadata_path = list_metadata_path
    app.state.list_folder_path = list_folder_path

    from . import user
    user.init_app(app)
    app.include_router(user.router)

    from . import routesforquiz
    app.include_router(routesforquiz.router)

    # Health check of the local stack; deliberately reports nothing (Q167).
    @app.get("/info")
    def info():
        return {}

    @app.exception_handler(Exception)
    def handle_exception(request: Request, exc: Exception):
        logger.error(f"Error while handling request {request.url}", exc_info=exc)
        return PlainTextResponse("Internal Server Error", status_code=500)

    app.state.engine = create_db_engine(config["SQLALCHEMY_DATABASE_URI"])
    create_missing_tables(app.state.engine)

    return app
