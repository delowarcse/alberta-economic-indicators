# Serves the dashboard on the bundled Alberta demo on port 8501:
#   docker build -t econ .
#   docker run --rm -p 8501:8501 econ
# To run on your own catalogue, mount a folder and pass a command:
#   docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/work" -w /work econ \
#     econ run --config my-config.yaml
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
# The wheel packages the demo sample and config, so they are copied before
# the install.
COPY pyproject.toml README.md LICENSE CHANGELOG.md ./
COPY src ./src
COPY configs ./configs
COPY data/sample ./data/sample
RUN pip install ".[app]"

RUN useradd --create-home --uid 1000 econ
USER econ
# Outputs go to the working folder, so it must be one the user can write to.
WORKDIR /home/econ

EXPOSE 8501
# Build the demo results once at start, then serve them. Inside a container
# the app must listen beyond localhost for -p to reach it.
CMD ["sh", "-c", "econ demo > /dev/null && econ app --outputs outputs/demo --address 0.0.0.0 --headless"]
