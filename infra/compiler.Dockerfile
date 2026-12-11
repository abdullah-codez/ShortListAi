# syntax=docker/dockerfile:1.7
# The compile worker's image (docs/SECURITY.md → Compile sandbox, ROADMAP M5-T1, D-84).
# Build from the repository root:
#   docker build -f infra/compiler.Dockerfile -t shortlist-compiler .
# Run it only with the confinement in infra/docker-compose.yml (`compiler` service): a read-only
# root, a small tmpfs at /tmp, no capabilities, no-new-privileges, CPU/memory/pid limits.
#
# Tectonic's bundle is baked in and the worker compiles with --only-cached, so a compile never
# needs the network. Versions match .github/workflows/ci.yml (TESTING.md → CI).

ARG UV_VERSION=0.13.9
ARG PYTHON_IMAGE=python:3.12-slim-bookworm

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

FROM ${PYTHON_IMAGE} AS build
ARG TECTONIC_VERSION=0.16.9
# sha256 of tectonic-${TECTONIC_VERSION}-x86_64-unknown-linux-musl.tar.gz (the release's digest)
ARG TECTONIC_SHA256=60b13a0826ae7ad9ce34b4a2df06bff2cfcfa6dda8a915477c0cbb84e1a4a902
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    TECTONIC_CACHE_DIR=/opt/tectonic-cache

# Tectonic: a static musl build, checked against its pinned digest.
RUN python - <<'EOF'
import hashlib, io, os, tarfile, urllib.request
version, digest = os.environ["TECTONIC_VERSION"], os.environ["TECTONIC_SHA256"]
asset = f"tectonic-{version}-x86_64-unknown-linux-musl.tar.gz"
url = f"https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40{version}/{asset}"
data = urllib.request.urlopen(url, timeout=120).read()
if hashlib.sha256(data).hexdigest() != digest:
    raise SystemExit(f"{asset}: sha256 mismatch")
with tarfile.open(fileobj=io.BytesIO(data)) as tar:
    member = tar.getmember("tectonic")
    tar.extract(member, "/usr/local/bin", filter="data")
os.chmod("/usr/local/bin/tectonic", 0o755)
EOF

WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md /app/README.md
COPY backend/src ./src
COPY backend/fonts ./fonts
RUN uv sync --locked --no-dev

# Fill the bundle cache from synthetic documents (shortlist/bake.py), then prove it is complete
# with the network off.
COPY corpus/replica/synthetic/ /opt/bake/
RUN .venv/bin/python -m shortlist.bake --documents /opt/bake
RUN --network=none TECTONIC_ONLY_CACHED=1 .venv/bin/python -m shortlist.bake --documents /opt/bake \
    && chmod -R a+rX,go-w /opt/tectonic-cache

FROM ${PYTHON_IMAGE}
RUN groupadd --system --gid 10001 compiler \
    && useradd --system --uid 10001 --gid compiler --no-create-home --home-dir /nonexistent \
       --shell /usr/sbin/nologin compiler
COPY --from=build /usr/local/bin/tectonic /usr/local/bin/tectonic
COPY --from=build /opt/tectonic-cache /opt/tectonic-cache
COPY --from=build /app /app
# Nothing secret is baked in: DATABASE_URL and the storage key come from the runtime environment.
ENV PATH=/app/backend/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HOME=/tmp TMPDIR=/tmp \
    TECTONIC_CACHE_DIR=/opt/tectonic-cache TECTONIC_ONLY_CACHED=1 TECTONIC_UNTRUSTED_MODE=1 \
    COMPILE_MAX_CONCURRENCY=1 STORAGE_LOCAL_DIR=/data/storage
WORKDIR /app/backend
USER 10001:10001
CMD ["python", "-m", "shortlist.compile.worker"]
