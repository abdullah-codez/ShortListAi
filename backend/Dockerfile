# Production Dockerfile for ATS Resume Builder Backend
FROM python:3.12-slim

# Install system dependencies & TexLive slim for deterministic pdflatex compilation
RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-latex-base \
    texlive-fonts-recommended \
    texlive-latex-extra \
    curl \
    && rm -rf /var/lib/apt/lists/*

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

