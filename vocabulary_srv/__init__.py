import os
from logging.config import dictConfig as loggingDictConfig
import vocabulary_srv.buildinfo as buildinfo  # Without 'as buildinfo', flake8 says undefined name

from flask import Flask, jsonify, g, request, Response, current_app
from flask.cli import with_appcontext
import click

from .dbrepository import configure_db, init_db, close_session

loggingDictConfig({
    'version': 1,
    'formatters': {'default': {
        'format': '[%(asctime)s] %(levelname)s in %(module)s: %(message)s',
    }},
    'handlers': {'wsgi': {
        'class': 'logging.StreamHandler',
        'stream': 'ext://flask.logging.wsgi_errors_stream',
        'formatter': 'default'
    }},
    'root': {
        'level': "INFO",
        'handlers': ['wsgi']
    }
})


def create_app(test_config=None):
    """Create and configure an instance of the Flask application."""

    app = Flask(__name__, instance_relative_config=True, instance_path=os.getcwd())

    if app.config.get("DEBUG"):
        app.logger.setLevel("DEBUG")

    app.config.from_mapping(
        SHARED_WORKBOOKS_PATH="shared_collections",
        SHARED_WORKBOOKS_METADATA="shared_collections_metadata.yml",
        SQLALCHEMY_TRACK_MODIFICATIONS=False
    )

    if test_config is None:
        app.config.from_pyfile(os.path.join(app.instance_path, "config.py"))
    else:
        app.config.from_mapping(test_config)
        app.logger.debug("Loaded test configuration.")

    # Check if the necessary files are present
    list_metadata_path = os.path.join(app.instance_path, app.config.get("SHARED_WORKBOOKS_METADATA"))
    if not os.path.isfile(list_metadata_path):
        raise FileNotFoundError(f"Word list metadata wasn't found at {list_metadata_path}")

    list_folder_path = os.path.join(app.instance_path, app.config.get("SHARED_WORKBOOKS_PATH"))
    if not os.path.isdir(list_folder_path):
        raise FileNotFoundError(f"Word lists folder wasn't found at {list_folder_path}")

    # Check if connection string is defined
    if app.config.get("SQLALCHEMY_DATABASE_URI") is None:
        exc_msg = "SQLALCHEMY_DATABASE_URI is not set, terminating app..."
        app.logger.debug(exc_msg)  # Gunicorn doesn't print exception message, so I print it here additionally
        raise ValueError(exc_msg)

    # An empty key counts as missing: guest tokens signed with it could be forged.
    secret_key_missing = not app.config.get("SECRET_KEY")
    if secret_key_missing and (app.debug or app.testing):
        app.config["SECRET_KEY"] = os.urandom(24)
        app.logger.debug("Debug or test mode detected, generating secret key...")

    if secret_key_missing and not (app.debug or app.testing):
        exc_msg = "Secret key isn't found in the provided configuration for production app!"
        app.logger.debug(exc_msg)
        raise ValueError(exc_msg)

    # Ensure that the instance folder exists
    try:
        os.makedirs(app.instance_path)
    except OSError:
        pass

    # Routes for the application
    from . import routesforquiz
    app.register_blueprint(routesforquiz.bp)

    from . import user
    app.register_blueprint(user.bp)

    # Version information for testing the deployment system
    @app.route("/info")
    def hello():
        return jsonify({"version": buildinfo.VERSION, 'build_date':buildinfo.BUILD_DATE})

    @app.errorhandler(Exception)
    def handle_exception(e: Exception):
        # HTTP errors (werkzeug HTTPException, recognised by duck typing because
        # app may not import Werkzeug): status code only, no body.
        if hasattr(e, "get_response"):
            response = Response(status=e.code)
            # Keep headers such as Allow (required on 405), but no body.
            for key, value in e.get_headers():
                if key.lower() not in ("content-type", "content-length"):
                    response.headers[key] = value
            return response

        app.logger.exception(f"Error while handling request {request.url}")

        # Handle non-HTTP errors
        return Response(status=500)

    configure_db(app.config['SQLALCHEMY_DATABASE_URI'])
    app.teardown_appcontext(close_session)

    @click.command("init-db")
    @with_appcontext
    def init_db_command():
        """Clear existing data and create new tables."""
        init_db()
        click.echo("Initialized the database.")
    app.cli.add_command(init_db_command)

    return app
