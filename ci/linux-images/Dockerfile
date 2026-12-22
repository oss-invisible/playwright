# syntax=docker/dockerfile:1
# One user's image: a distribution, its Python, (optionally) the libraries a desktop-less machine needs, the published package, its engine, and
# next to it the official Firefox and geckodriver as the reference. A failing pip install or fetch is a result of the census, not a build error.
ARG BASE
FROM ${BASE}
ARG SETUP
ARG DEPS
ARG PY
ARG ROOT
ARG PACKAGE
ARG CORE
RUN eval "$SETUP"
RUN eval "$DEPS"
ENV INVISIBLE_PLAYWRIGHT_CACHE_DIR="${ROOT}/cache" PROBE_ROOT="${ROOT}"
RUN mkdir -p "$ROOT/cache" && "$PY" -m venv "$ROOT/venv"
RUN "$ROOT/venv/bin/python" -m pip install --no-cache-dir "$PACKAGE" > "$ROOT/pip.log" 2>&1; echo $? > "$ROOT/pip.rc"
# A core that is not published yet, over the published package: the cells that prove a fix.
RUN if [ -n "$CORE" ]; then "$ROOT/venv/bin/python" -m pip install --no-cache-dir --no-deps --force-reinstall "$CORE" >> "$ROOT/pip.log" 2>&1 || echo 1 > "$ROOT/pip.rc"; fi
RUN --mount=type=secret,id=gh GITHUB_TOKEN="$(cat /run/secrets/gh)" "$ROOT/venv/bin/python" -m invisible_playwright fetch > "$ROOT/fetch.log" 2>&1; echo $? > "$ROOT/fetch.rc"
COPY ["ref/", "${ROOT}/ref/"]
COPY ["probe.py", "${ROOT}/probe.py"]
RUN chmod -R a+rwX "$ROOT"
