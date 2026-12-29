# Lab Assignment 7 - one image for all the services; compose.yaml chooses what each container runs
FROM python:3.12-slim
WORKDIR /app

# a normal user (not root); /data is where the consumers write their files
RUN useradd --create-home app && mkdir /data && chown app /app /data

# the libraries first: this layer is reused when only the code changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# then only the code
COPY --chown=app *.py ./

USER app
CMD ["python", "-c", "print('choose a command in compose.yaml')"]
