# Inclusify Backend Dockerfile
# Multi-stage build for FastAPI application

# ============================================
# Stage 1: Builder - Install dependencies
# ============================================
FROM python:3.12-slim AS builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY backend/requirements.txt .

# Install everything in ONE resolution with the PyTorch CPU index as primary
# and PyPI as fallback. Inference runs remotely over HTTP (VLLM_URL), so the
# GPU/CUDA builds of torch + torchvision (which drag in ~3.5GB of nvidia/triton)
# are dead weight here. With the CPU index primary, both torch and torchvision
# resolve to their +cpu wheels (the +cpu local version outranks the PyPI CUDA
# build), and everything else falls back to PyPI. A single pip install avoids
# the --prefix "already satisfied" blind spot that previously let a CUDA
# torchvision sneak back in on a second install.
RUN pip install --no-cache-dir --prefix=/install \
    --index-url https://download.pytorch.org/whl/cpu \
    --extra-index-url https://pypi.org/simple \
    -r requirements.txt

# Strip ~630MB of inference-irrelevant weight before the final stages copy
# /install. Nothing compiles C++ extensions at runtime (torch headers/test
# binaries are dead weight), bundled test suites are never imported, and
# bytecode is regenerated once per container into PYTHONPYCACHEPREFIX (set in
# the final stages). torch_shm_manager stays — torch execs it for shared-memory
# tensors. The rapidocr chmod moves here from the final stages: chmod-ing a
# COPY'd layer duplicates it (~33MB per stage); doing it pre-copy is free.
RUN SP=/install/lib/python3.12/site-packages \
    && find /install -type d -name __pycache__ -prune -exec rm -rf {} + \
    && rm -rf $SP/torch/test $SP/torch/include \
    && find $SP/numpy $SP/scipy $SP/pandas $SP/sympy $SP/transformers \
       -type d \( -name tests -o -name test \) -prune -exec rm -rf {} + \
    && find $SP/torch/bin -type f ! -name torch_shm_manager -delete \
    && chmod -R 777 $SP/rapidocr*/models 2>/dev/null || true

# ============================================
# Stage 2: Development - Hot-reload enabled
# ============================================
FROM python:3.12-slim AS development

# Build args for version info
ARG BUILD_TIME
ARG GIT_COMMIT

# Environment variables. Bytecode caches were stripped from site-packages in
# the builder; PYTHONPYCACHEPREFIX regenerates them once per container into a
# writable dir (keeps dev hot-reload fast and .pyc out of the bind mount —
# replaces PYTHONDONTWRITEBYTECODE, which would force a reparse on every reload).
ENV PYTHONUNBUFFERED=1 \
    PYTHONPYCACHEPREFIX=/tmp/pycache \
    BUILD_TIME=${BUILD_TIME} \
    GIT_COMMIT=${GIT_COMMIT} \
    # Cache directories for Docling/RapidOCR (writable by appuser)
    HF_HOME=/home/appuser/.cache/huggingface \
    TORCH_HOME=/home/appuser/.cache/torch \
    XDG_CACHE_HOME=/home/appuser/.cache

WORKDIR /app

# Install runtime dependencies (including Docling PDF processing libs)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    libxcb1 \
    libx11-6 \
    libxext6 \
    libxrender1 \
    libgl1 \
    libglib2.0-0 \
    tesseract-ocr \
    tesseract-ocr-heb \
    tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder (rapidocr model-dir perms already fixed there)
COPY --from=builder /install /usr/local

# Create non-root user with home directory (needed for Docling cache)
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --shell /bin/bash --create-home appuser \
    && chown -R appuser:appuser /app

# Install dev/test dependencies (base deps already present from builder; pip
# only adds the extra test tooling). Kept out of the runtime stage.
COPY backend/requirements-dev.txt backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

# Bake Docling's layout + table weights (~500MB) into the image. Fetching them
# from the Hugging Face Hub on the first convert() cost 58s (66.6s cold vs 8.1s
# with the cache warm) out of a job's timeout budget, and made every cold
# container depend on the Hub being up and not rate-limiting us. The VM's worker
# mounts no cache volume, so it paid that on every restart.
# Deliberately BEFORE the app COPY: this layer must survive a code change, or
# every build re-downloads 500MB.
USER appuser
COPY --chown=appuser:appuser infra/docker/prefetch_docling_models.py /tmp/prefetch.py
RUN python /tmp/prefetch.py && rm /tmp/prefetch.py

# Copy application code
COPY --chown=appuser:appuser backend/app ./app

EXPOSE 8000

# Development entrypoint with hot-reload
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# ============================================
# Stage 3: Runtime - Production optimized
# ============================================
FROM python:3.12-slim AS runtime

# Build args for version info
ARG BUILD_TIME
ARG GIT_COMMIT

# Environment variables (PYTHONPYCACHEPREFIX: see development stage note)
ENV PYTHONUNBUFFERED=1 \
    PYTHONPYCACHEPREFIX=/tmp/pycache \
    BUILD_TIME=${BUILD_TIME} \
    GIT_COMMIT=${GIT_COMMIT} \
    # Same cache dirs as the development stage. These were previously unset
    # here and only resolved by accident, off HOME=/home/appuser — which is
    # also where the prefetch below writes, so state it.
    HF_HOME=/home/appuser/.cache/huggingface \
    TORCH_HOME=/home/appuser/.cache/torch \
    XDG_CACHE_HOME=/home/appuser/.cache

WORKDIR /app

# Install runtime dependencies (including Docling PDF processing libs)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    libxcb1 \
    libx11-6 \
    libxext6 \
    libxrender1 \
    libgl1 \
    libglib2.0-0 \
    tesseract-ocr \
    tesseract-ocr-heb \
    tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder (rapidocr model-dir perms already fixed there)
COPY --from=builder /install /usr/local

# Create non-root user with home directory (needed for Docling cache)
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --shell /bin/bash --create-home appuser \
    && chown -R appuser:appuser /app

# Bake Docling's layout + table weights (~500MB) into the image. Fetching them
# from the Hugging Face Hub on the first convert() cost 58s (66.6s cold vs 8.1s
# with the cache warm) out of a job's timeout budget, and made every cold
# container depend on the Hub being up and not rate-limiting us. The VM's worker
# mounts no cache volume, so it paid that on every restart.
# Deliberately BEFORE the app COPY: this layer must survive a code change, or
# every build re-downloads 500MB.
USER appuser
COPY --chown=appuser:appuser infra/docker/prefetch_docling_models.py /tmp/prefetch.py
RUN python /tmp/prefetch.py && rm /tmp/prefetch.py

# Copy application code
COPY --chown=appuser:appuser backend/app ./app
COPY --chown=appuser:appuser backend/requirements.txt .

EXPOSE 8000

# Production entrypoint (no hot-reload)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
