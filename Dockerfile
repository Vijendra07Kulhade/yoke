# The tag is descriptive; the digest fixes the actual base manifest.
ARG PYTHON_BASE=python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
FROM ${PYTHON_BASE} AS build
WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir setuptools==80.9.0 wheel==0.45.1 \
    && python -m pip wheel --no-build-isolation --no-deps --wheel-dir /wheels .

FROM ${PYTHON_BASE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/yoke \
    MODEL_PROVIDER=ollama \
    YOKE_WORKSPACE_ROOT=/workspace \
    YOKE_SESSION_DIR=/state/sessions \
    YOKE_EVENT_DIR=/state/events
COPY --from=build /wheels/ /tmp/wheels/
RUN python -m pip install --no-cache-dir --no-deps /tmp/wheels/*.whl \
    && rm -rf /tmp/wheels \
    && groupadd --gid 10001 yoke \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin yoke \
    && mkdir -p /state/sessions /state/events /workspace \
    && chown -R 10001:10001 /state /home/yoke \
    && chmod 0700 /state /state/sessions /state/events
COPY docker/workspace/ /workspace/
USER 10001:10001
WORKDIR /workspace
VOLUME ["/state"]
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD ["python", "-m", "yoke.app.container_smoke", "--check-only"]
ENTRYPOINT ["python", "-m", "yoke"]
CMD ["--help"]
