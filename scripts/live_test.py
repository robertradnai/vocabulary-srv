from vocabulary_srv import create_app
import os
import shutil

scripts_dir = os.path.dirname(__file__)

shutil.rmtree(os.path.join(scripts_dir, "..", "instance"), ignore_errors=True)
shutil.copytree(os.path.join(scripts_dir, "..", "tests", "testdata"),
                os.path.join(scripts_dir, "..", "instance"))
shutil.copy(os.path.join(scripts_dir, "testconfig.py"),
            os.path.join(scripts_dir, "..", "instance", "config.py"))

os.chdir(os.path.join(scripts_dir, "..", "instance"))
os.environ["FLASK_DEBUG"] = "1"  # Flask 2.3+ ignores FLASK_ENV
app = create_app()

# Running the app
app.run(use_reloader=False) 
# TODO Find a better fix: app doesn't start with reloader
# when called with make
