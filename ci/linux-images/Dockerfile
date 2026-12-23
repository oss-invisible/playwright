# syntax=docker/dockerfile:1
# One user's image: a distribution, its Python, (optionally) the libraries a desktop-less machine needs, the package of the checkout, its engine, and
# next to it the official Firefox and geckodriver as the reference. A failing pip install or fetch is a result of the census, not a build error.
ARG BASE
FROM ${BASE}
ARG SETUP
ARG DEPS
ARG PY
ARG ROOT
RUN eval "$SETUP"
RUN eval "$DEPS"
ENV INVISIBLE_PLAYWRIGHT_CACHE_DIR="${ROOT}/cache" PROBE_ROOT="${ROOT}"
RUN mkdir -p "$ROOT/cache" && "$PY" -m venv "$ROOT/venv"
COPY ["package/", "${ROOT}/package/"]
RUN "$ROOT/venv/bin/python" -m pip install --no-cache-dir "$ROOT/package" > "$ROOT/pip.log" 2>&1; echo $? > "$ROOT/pip.rc"
# A core and an engine under test, in place of the installed core and of the fetched engine (both folders are empty otherwise).
COPY ["core/", "${ROOT}/core/"]
RUN if [ -d "$ROOT/core/invisible_core" ]; then cp -a "$ROOT/core/invisible_core/." "$("$ROOT/venv/bin/python" -c 'import invisible_core, os; print(os.path.dirname(invisible_core.__file__))')/"; fi
COPY ["engine/", "${ROOT}/engine/"]
RUN --mount=type=secret,id=gh if [ -e "$ROOT/engine/firefox" ]; then : > "$ROOT/fetch.log"; echo 0 > "$ROOT/fetch.rc"; else GITHUB_TOKEN="$(cat /run/secrets/gh)" "$ROOT/venv/bin/python" -m invisible_playwright fetch > "$ROOT/fetch.log" 2>&1; echo $? > "$ROOT/fetch.rc"; fi
COPY ["ref/", "${ROOT}/ref/"]
COPY ["probe.py", "${ROOT}/probe.py"]
RUN chmod -R a+rwX "$ROOT"
