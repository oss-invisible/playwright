# syntax=docker/dockerfile:1
# One user's image: a distribution, its Python, (optionally) the libraries a desktop-less machine needs, the package of the checkout, its engine, and
# next to it the official Firefox and geckodriver as the reference. A failing pip install or fetch is a result of the census, not a build error.
ARG BASE
FROM ${BASE}
ARG SETUP
ARG DEPS
ARG PY
ARG ROOT
# dnf's own way past a slow mirror: a transfer under `minrate` bytes a second for `timeout` seconds is left and the next mirror is taken. As shipped the
# floor is 1000 bytes a second, so a mirror at some tens of KB a second was never left and a part of the e2e ran out of its time in this build. Only the
# settings of the image: the packages a user installs are the ones of images.json.
RUN if [ -f /etc/dnf/dnf.conf ]; then printf 'minrate=300000\ntimeout=10\n' >> /etc/dnf/dnf.conf; fi
# apt's own way past a connection the mirror drops: the file is asked again. The apt of Debian 11 asks once, so one reset connection among some hundred
# packages ended the build of the image (run 52086118731, libbrotli1 of Debian 11). A setting of the image too, not a package.
RUN if [ -d /etc/apt/apt.conf.d ]; then printf 'Acquire::Retries "5";\nAcquire::http::Timeout "30";\nAcquire::https::Timeout "30";\n' > /etc/apt/apt.conf.d/80-mirrors; fi
RUN eval "$SETUP"
RUN eval "$DEPS"
ENV INVISIBLE_PLAYWRIGHT_CACHE_DIR="${ROOT}/cache" PROBE_ROOT="${ROOT}"
RUN mkdir -p "$ROOT/cache" && "$PY" -m venv "$ROOT/venv"
COPY ["package/", "${ROOT}/package/"]
# A core and an engine under test, in place of the pinned core and of the fetched engine (both folders are empty otherwise). The core under test may be a
# version that is on no index, so with it the package goes in without dependencies and every dependency but the core is installed by name.
COPY ["core/", "${ROOT}/core/"]
# The data the product would download on its first launch, as the repository fixes it (lab.py lab_data): the verdict of a cell is reused, so nothing it
# reads may change from one day to the next.
COPY ["data/", "${ROOT}/data/"]
ENV STEALTHFOX_GEOIP_MMDB="${ROOT}/data/geoip-aio-all.mmdb" STEALTHFOX_SECURITY_STATE="${ROOT}/data/security-state"
RUN if ls "$ROOT"/core/*.whl >/dev/null 2>&1; then \
      { "$ROOT/venv/bin/python" -m pip install --no-cache-dir "$ROOT"/core/*.whl \
        && "$ROOT/venv/bin/python" -m pip install --no-cache-dir --no-deps "$ROOT/package" \
        && "$ROOT/venv/bin/python" -c 'import importlib.metadata as m, re; print("\n".join(r for r in m.requires("invisible_playwright") if "extra ==" not in r and not re.match("invisible[-_]core", r)))' > "$ROOT/deps.txt" \
        && "$ROOT/venv/bin/python" -m pip install --no-cache-dir -r "$ROOT/deps.txt"; } > "$ROOT/pip.log" 2>&1; echo $? > "$ROOT/pip.rc"; \
    else "$ROOT/venv/bin/python" -m pip install --no-cache-dir "$ROOT/package" > "$ROOT/pip.log" 2>&1; echo $? > "$ROOT/pip.rc"; fi; \
    chmod -R a+rwX "$ROOT"
# A file is written and opened to every user in the same step: a later chmod would copy it whole into one more layer, and the engine and the
# retail Firefox twice over fill the runner's disk. So the two big folders come in through a mount of the context, not through COPY.
RUN --mount=type=secret,id=gh --mount=type=bind,source=engine,target=/context/engine \
    mkdir -p "$ROOT/engine" && cp -a /context/engine/. "$ROOT/engine/" \
    && { if [ -e "$ROOT/engine/firefox" ]; then : > "$ROOT/fetch.log"; echo 0 > "$ROOT/fetch.rc"; else GITHUB_TOKEN="$(cat /run/secrets/gh)" "$ROOT/venv/bin/python" -m invisible_playwright fetch > "$ROOT/fetch.log" 2>&1; echo $? > "$ROOT/fetch.rc"; fi; } \
    && chmod -R a+rwX "$ROOT/engine" "$ROOT/cache" "$ROOT/fetch.log" "$ROOT/fetch.rc"
RUN --mount=type=bind,source=ref,target=/context/ref mkdir -p "$ROOT/ref" && cp -a /context/ref/. "$ROOT/ref/" && chmod -R a+rwX "$ROOT/ref"
COPY ["probe.py", "${ROOT}/probe.py"]
COPY ["v.mp4", "${ROOT}/v.mp4"]
RUN chmod a+rwX "$ROOT" "$ROOT/probe.py" "$ROOT/v.mp4"
