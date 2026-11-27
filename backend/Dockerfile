# Production Dockerfile for ATS Resume Builder Backend
FROM python:3.12-slim

# Install system dependencies & TexLive slim for deterministic pdflatex compilation
RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-latex-base \
    texlive-fonts-recommended \
    texlive-latex-extra \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Tectonic is the renderer's primary engine (the template is written for it;
# the auto-download in latex_renderer.py only covers Windows). Without it the
# container silently fell back to pdflatex. Static musl build, x86_64.
ARG TECTONIC_VERSION=0.15.0
RUN curl -fsSL "https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40${TECTONIC_VERSION}/tectonic-${TECTONIC_VERSION}-x86_64-unknown-linux-musl.tar.gz" \
    | tar -xz -C /usr/local/bin tectonic \
    && chmod +x /usr/local/bin/tectonic

WORKDIR /app

# Install python dependencies
COPY backend/requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY backend/ /app/backend/
COPY docs/ /app/docs/

# Create runtime directories
RUN mkdir -p /app/storage/uploads /app/storage/outputs /app/storage/temp

EXPOSE 8000

ENV PYTHONPATH=/app

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]

