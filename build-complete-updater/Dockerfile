##### TOOLS #####
## uv, to install the locked dependencies, as for the app's image
## (`Dockerfile`), with the same pin; mounted into the step that uses it only,
## so that the image doesn't contain it. If Dependabot updates only one of the
## two pins, set the other by hand (`tests/test_image.py` checks that they
## match)
FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

##### BASE IMAGE #####
## Pinned by digest, so that rebuilds use the same base image; the Python
## version of the app's image. The slim variant, not the FOCA image of the
## app, as the updater needs none of FOCA's dependencies. Dependabot updates
## the tag and digest together
FROM python:3.13.18-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

##### METADATA #####
## OCI annotations, as for the app's image. For published images, CI's
## `docker/metadata-action` adds the version, revision and creation date, and
## replaces the title, description, URLs and license with the repository's
LABEL org.opencontainers.image.title="Pubgrade updater"
LABEL org.opencontainers.image.description="Reports finished image builds to Pubgrade"
LABEL org.opencontainers.image.url="https://github.com/elixir-cloud-aai/Pubgrade"
LABEL org.opencontainers.image.source="https://github.com/elixir-cloud-aai/Pubgrade"
LABEL org.opencontainers.image.documentation="https://pubgrade.readthedocs.io/"
LABEL org.opencontainers.image.licenses="Apache-2.0"
LABEL org.opencontainers.image.authors="ELIXIR On-Cloud <cloud-service@elixir-europe.org>"
LABEL org.opencontainers.image.vendor="ELIXIR On-Cloud"

##### SYSTEM USER #####
RUN groupadd --system --gid 1000 pubgrade \
  && useradd --system --uid 1000 --gid pubgrade --create-home pubgrade

##### INSTALL DEPENDENCIES #####
## Only the updater's own (the group `updater` of `pyproject.toml`), at the
## exact versions of `uv.lock`, checked against its hashes, as wheels only and
## compiled (see the app's `Dockerfile` for the options). Then pip, which
## comes with the base image, is removed, with the link that the base image
## adds to it: nothing needs it at run time
COPY pyproject.toml uv.lock /tmp/src/
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
  export UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never \
  && uv export --frozen --only-group updater --no-emit-project \
    --project /tmp/src --output-file /tmp/src/requirements.txt \
  && uv pip install --system --require-hashes --only-binary :all: --no-deps \
    --compile-bytecode -r /tmp/src/requirements.txt \
  && uv pip uninstall --system pip \
  && rm /usr/local/bin/pip \
  && uv pip check --system \
  && rm -rf /tmp/src /tmp/uv-*.lock

##### COPY SOURCE CODE #####
## Owned by root and read-only for the updater's user (any user ID, e.g., on
## OpenShift)
COPY build-complete-updater/updater.py /app/build-complete-updater/
RUN chmod -R a+rX,go-w /app

WORKDIR /app

##### SWITCH TO NON-ROOT USER #####
USER 1000

##### ENTRYPOINT #####
CMD [ "python", "/app/build-complete-updater/updater.py" ]
