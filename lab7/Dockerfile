# Lab 7 - one image for all our Python services; compose.yaml chooses what each container runs.
# Challenge: the libraries are installed before the code is copied, so changing a .py file
# does not install them again; only .py files are copied; the container does not run as root.
FROM python:3.12-slim
WORKDIR /app

# a normal user that owns /app, so the notifier can write outbox.log there
RUN useradd --create-home app && chown app /app

# Install the libraries first: this layer is reused while requirements.txt does not change
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Then copy only our code
COPY --chown=app *.py ./

USER app

# Default command; compose.yaml replaces it for each service
CMD ["python", "-c", "print('choose a command in compose.yaml')"]
