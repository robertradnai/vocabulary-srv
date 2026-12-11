import os
import shutil

import uvicorn

from vocabulary_srv import create_app

scripts_dir = os.path.dirname(__file__)

shutil.rmtree(os.path.join(scripts_dir, "..", "instance"), ignore_errors=True)
shutil.copytree(os.path.join(scripts_dir, "..", "tests", "testdata"),
                os.path.join(scripts_dir, "..", "instance"))
shutil.copy(os.path.join(scripts_dir, "testconfig.py"),
            os.path.join(scripts_dir, "..", "instance", "config.py"))

os.chdir(os.path.join(scripts_dir, "..", "instance"))
app = create_app()

# Running the app (no reloader: the app object is created here, not imported by uvicorn)
uvicorn.run(app, host="127.0.0.1", port=5000)
