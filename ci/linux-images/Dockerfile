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
# A core and an engine under test, in place of the pinned core and of the fetched engine (both folders are empty otherwise). The core under test may be a
# version that is on no index, so with it the package goes in without dependencies and every dependency but the core is installed by name.
COPY ["core/", "${ROOT}/core/"]
RUN if ls "$ROOT"/core/*.whl >/dev/null 2>&1; then \
      { "$ROOT/venv/bin/python" -m pip install --no-cache-dir "$ROOT"/core/*.whl \
        && "$ROOT/venv/bin/python" -m pip install --no-cache-dir --no-deps "$ROOT/package" \
        && "$ROOT/venv/bin/python" -c 'import importlib.metadata as m, re; print("\n".join(r for r in m.requires("invisible_playwright") if "extra ==" not in r and not re.match("invisible[-_]core", r)))' > "$ROOT/deps.txt" \
        && "$ROOT/venv/bin/python" -m pip install --no-cache-dir -r "$ROOT/deps.txt"; } > "$ROOT/pip.log" 2>&1; echo $? > "$ROOT/pip.rc"; \
    else "$ROOT/venv/bin/python" -m pip install --no-cache-dir "$ROOT/package" > "$ROOT/pip.log" 2>&1; echo $? > "$ROOT/pip.rc"; fi
COPY ["engine/", "${ROOT}/engine/"]
RUN --mount=type=secret,id=gh if [ -e "$ROOT/engine/firefox" ]; then : > "$ROOT/fetch.log"; echo 0 > "$ROOT/fetch.rc"; else GITHUB_TOKEN="$(cat /run/secrets/gh)" "$ROOT/venv/bin/python" -m invisible_playwright fetch > "$ROOT/fetch.log" 2>&1; echo $? > "$ROOT/fetch.rc"; fi
COPY ["ref/", "${ROOT}/ref/"]
COPY ["probe.py", "${ROOT}/probe.py"]
COPY ["v.mp4", "${ROOT}/v.mp4"]
RUN chmod -R a+rwX "$ROOT"
