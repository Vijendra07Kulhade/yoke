# Lesson 19: package and run Yoke with Docker

An **image** packages application code and a runtime. A **container** runs a process
from that image, with its own filesystem/network view. Replacing a container does
not recover data written only to its writable layer. A **bind mount** exposes a host
directory; a named **volume** provides separately retained container data.

This lesson packages the installed Yoke CLI, adds an offline health/smoke check,
uses a non-root runtime, and separates read-only workspace input from writable state.
It does not include Ollama, model weights, host credentials, a server API or enterprise
infrastructure. The image contains the standard-library runtime; the optional MCP
SDK is not installed. Existing host MCP exercises still use the documented extra.

## Image contents and reproducibility

The [Dockerfile](../Dockerfile) builds a wheel in one stage and installs it into a
separate runtime stage. The official Python 3.12.16 slim Bookworm base is pinned by
manifest digest. Build tooling is pinned to setuptools 80.9.0 and wheel 0.45.1.
No application runtime dependency is downloaded. Updating the Python/tool pins is
an explicit maintenance task; pinning does not replace security review or patching.
Builds still need registry/package access and can vary in metadata/timestamps;
this is not a claim of a fully offline or bit-for-bit reproducible build.

The [.dockerignore](../.dockerignore) uses an allowlist: package source, pyproject,
Dockerfile and the curated synthetic container workspace. It excludes host state,
agent configuration, Git history, environments, credentials, caches and model-weight
formats. Tests, examples and the documentation are not installed into the image.
Review source for accidentally embedded secrets; filename exclusions cannot detect
a credential hardcoded into an allowed Python file.

Never put credentials into Dockerfile `ARG`, `ENV`, `COPY`, or image layers and then
try to delete them later. Docker documents build secret mounts for builds that
actually require secrets; this build requires none. Runtime credentials remain
separate, and runtime environment values can be inspected by people controlling
the Docker daemon. [Docker build-secret guidance](https://docs.docker.com/build/building/secrets/)

The default runtime user is UID/GID `10001:10001`. State paths are:

| Purpose | Container path | Configuration |
| --- | --- | --- |
| Workspace input | `/workspace` | `YOKE_WORKSPACE_ROOT` |
| Completed sessions | `/state/sessions` | `YOKE_SESSION_DIR` |
| Metadata events/audit traces | `/state/events` | `YOKE_EVENT_DIR` |
| State persistence boundary | `/state` | Named volume mounted here |

Fresh state directories are owned by UID 10001 with mode 0700. Existing session/event
stores create private files with mode 0600. A bind-mounted state directory needs
appropriate host ownership/permissions; do not solve a mismatch by granting blanket
write access or running the normal application as root. A fresh named volume is the
simple path for this tutorial. An existing volume keeps its existing permissions.

## Build and test without Ollama

Run from the checkout with a working local Docker Engine/Desktop:

```bash
docker build --tag yoke:lesson19 .
docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges:true --entrypoint python yoke:lesson19 -m yoke.app.container_smoke --check-only
```

The health command uses `FakeProvider` and the real `count_words` registry/runner.
Expected: `status: ok`, `word_count: 3`, and two scripted model calls. It makes no
model/network calls and changes no session/event state. The Dockerfile HEALTHCHECK
runs the same offline command while a container is running; the default CLI `--help`
command exits, so this image is not an always-running health endpoint.

## Verify persistence across replacement containers

Create a dedicated tutorial volume:

```bash
docker volume create yoke-tutorial-state
```

Then run the following command twice. Each invocation starts a new container and
removes it afterward, while reusing the same volume:

```bash
docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:rw,noexec,nosuid,size=16m --mount type=volume,source=yoke-tutorial-state,target=/state --mount "type=bind,source=$PWD/docker/workspace,target=/workspace,readonly" --entrypoint python yoke:lesson19 -m yoke.app.container_smoke --verify-read-only
```

For Windows PowerShell, use an absolute Windows source path in the quoted mount,
for example `"type=bind,source=C:\path\to\vk_harness\docker\workspace,target=/workspace,readonly"`.
The remaining options target Linux containers in Docker Desktop.

A fresh volume reports one completed turn on the first run and two on the second,
with the same reserved synthetic session ID and a different trace ID. Prior tutorial
runs may produce larger counts. The smoke script uses a dedicated fixed session ID
and checks its provider/model before appending. It reads the fixture README through
real workspace policy and saves only completed tool turns.

`--verify-read-only` tries to open the README for writing without writing or truncating
any bytes. It requires the kernel's `EROFS` result; a permission error alone is not
treated as proof of a read-only mount. Docker's `readonly` bind option protects writes
from the container, but host processes can still change the input. A read-only mount
is not a frozen snapshot or a confidentiality boundary.
[Docker bind-mount documentation](https://docs.docker.com/engine/storage/bind-mounts/)

Inspect persisted state with the regular CLI, without model configuration:

```bash
docker run --rm --read-only --network none --mount type=volume,source=yoke-tutorial-state,target=/state yoke:lesson19 list
docker run --rm --read-only --network none --mount type=volume,source=yoke-tutorial-state,target=/state yoke:lesson19 events TRACE_ID
```

Use a trace ID printed by the smoke command. Deleting a container does not delete
this named volume; deleting the volume would remove its saved sessions/events.
Volume persistence is not a backup—use the lesson 17 recovery procedure for retained
copies and a separate new-directory restore drill.

## Connect to host Ollama, with operating-system-specific setup

Ordinary container `localhost` refers to that container. Yoke intentionally accepts
only loopback Ollama URLs, so merely changing its URL to `host.docker.internal` is
rejected. This lesson preserves that boundary and uses explicit host networking.

On Linux Docker Engine, use `--network host`. On macOS/Windows Docker Desktop 4.34+,
first enable host networking in Settings → Resources → Network and apply/restart.
Desktop host networking is for Linux containers and is incompatible with Enhanced
Container Isolation. It allows host TCP/UDP services through localhost and reduces
network isolation. If unavailable under your organization’s configuration, stop and
use the host CLI or obtain an approved networking design; do not expose Ollama to
the LAN as a workaround. [Docker host-network documentation](https://docs.docker.com/engine/network/drivers/host/)

Verify the host's Ollama installation and use an exact already-installed model name
from `ollama list`; this image downloads no model. When host networking and Ollama
are configured, ask one local question:

```bash
docker run --rm --read-only --network host --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:rw,noexec,nosuid,size=16m --mount type=volume,source=yoke-tutorial-state,target=/state -e MODEL_NAME=YOUR_INSTALLED_MODEL -e MODEL_BASE_URL=http://127.0.0.1:11434 yoke:lesson19 --trace ask "Reply with one short greeting."
```

The normal image entry point is `python -m yoke`. Use `-it` and `start`/`resume ID`
for interactive conversations; `ask` is a one-shot call and does not save a session.
For repository tools, add a reviewed read-only repository mount and use `agent` or
`start --tools`. For knowledge, mount the chosen vault separately read-only and pass
its container path to `--vault-root`. Neither mount alone grants model tool access.
Gateway endpoints, credentials and processing-policy grants remain explicit runtime
configuration; do not put them in the image or treat Docker as routing authorization.

No explicit local model was configured in this implementation session, so the real
host-Ollama question and host-network setup were documented, not claimed as tested.
The offline image tests ran with networking disabled. No daemon setting was changed.

## Container limits and future centralized operation

Run only reviewed trusted code. Non-root execution, dropped capabilities, a read-only
root filesystem and read-only input mounts reduce exposure but do not create complete
isolation. Readable mounted secrets may still be disclosed, host networking exposes
host services, and Docker-daemon access is powerful. Do not mount the Docker socket,
your whole home directory, or unrelated credential paths. No privileged mode is used.

A shared service would additionally need real authenticated identity, tenant/source
entitlements, trusted classification, scoped secret delivery, network controls,
durable encrypted multi-writer storage, retention/recovery policies, quotas, controlled
concurrency and centralized observability/audit. The current single-process CLI and
single-writer JSON stores do not supply those services. This lesson deploys none of
that infrastructure and adds no server port or API.

## Recorded implementation evidence

The image was built and run on Docker Desktop's Linux/arm64 engine. Base manifest:
`sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64`.
The final locally tested image ID was
`sha256:84581d2f5764eaa675312f5232b590bc318b624cbb9aae86923d5466418829da`;
uncompressed image size reported by Docker was 212,635,133 bytes. Rebuilding may
change the result ID because source/build metadata changes.

Two replacement containers loaded the same session and produced turn counts 1 then 2,
new trace IDs, UID 10001, zero network calls and successful read-only verification.
The offline health check passed. Separate runtime inspection verified private state
directory modes, no copied workspace Git/environment/state paths, and inaccessible
root home. Linux/amd64 builds, Windows/macOS-specific host connectivity and live model
quality were not validated. The final exercise and full build guide are in
[the end-to-end documentation](end-to-end-harness.md).

Understanding check: which state survives removing a container, and why is a named
volume still insufficient protection against deleting or corrupting its data?

Stop here for learner validation; no centralized service has been deployed.
