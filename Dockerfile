ARG PYTHON_VERSION
FROM python:${PYTHON_VERSION}

WORKDIR /app

COPY requirements.txt requirements.txt
RUN pip install -r requirements.txt

COPY vocabulary_srv ./vocabulary_srv
COPY tmp/vocabulary ./vocabulary

# exec: uvicorn replaces the shell and gets the container's stop signal.
CMD ["sh", "-c", "exec uvicorn --factory vocabulary_srv:create_app --workers 4 --host 0.0.0.0 --port \"$PORT\""]
