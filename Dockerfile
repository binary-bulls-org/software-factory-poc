# Agent image: latest Ubuntu + Claude Code + Hermes Agent (fallback) + this repo's dependencies and content.
# Runs as non-root user "agent" (UID/GID 1001, same as GitHub-hosted runners, so mounted workspaces are writable).
FROM ubuntu:latest

LABEL org.opencontainers.image.source="https://github.com/binary-bulls-org/software-factory-poc"

ARG CLAUDE_CODE_VERSION=latest
# Empty = latest stable Hermes release; set a commit SHA to pin it.
ARG HERMES_COMMIT=
ENV DEBIAN_FRONTEND=noninteractive \
    DISABLE_AUTOUPDATER=1

# Base tools, GitHub CLI, Node.js 22 (needed to install Claude Code).
# xz-utils and libatomic1 are needed by the tools the Hermes installer downloads.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        git curl ca-certificates gnupg jq ripgrep openssh-client build-essential xz-utils libatomic1; \
    install -d -m 0755 /etc/apt/keyrings; \
    curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
        -o /etc/apt/keyrings/githubcli-archive-keyring.gpg; \
    chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg; \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
        > /etc/apt/sources.list.d/github-cli.list; \
    curl -fsSL https://deb.nodesource.com/setup_22.x | bash -; \
    apt-get install -y --no-install-recommends gh nodejs; \
    rm -rf /var/lib/apt/lists/*

# Claude Code.
RUN set -eux; \
    npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}"; \
    npm cache clean --force; \
    claude --version

# uv (Python package manager used by this repo).
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

# Non-root user.
RUN groupadd --gid 1001 agent \
    && useradd --uid 1001 --gid 1001 --create-home --shell /bin/bash agent \
    && mkdir -p /workspace /opt/venv /opt/uv-python \
    && chown -R agent:agent /workspace /opt/venv /opt/uv-python

# The runner mounts the workspace at a repo-dependent path, so trust any directory.
RUN git config --system --add safe.directory '*'

# Permission rules for headless runs (managed settings: highest precedence, the agent cannot override them).
COPY docker/managed-settings.json /etc/claude-code/managed-settings.json

# Gives gh and git the GitHub token for agents that may use GitHub (see run_agent.py).
COPY --chmod=755 docker/with-github-auth.sh /usr/local/bin/with-github-auth

USER agent
WORKDIR /workspace

# Hermes Agent (Nous Research): fallback agent on OpenRouter when no Claude token is given.
# Installed before the uv settings below so its own uv/Python environment is not redirected to /opt/venv.
# The download caches are removed to keep the image smaller; max_turns caps tool calls per run
# (each one is a request, and OpenRouter's free tier allows few per day).
RUN set -eux; \
    curl -fsSL https://hermes-agent.nousresearch.com/install.sh -o /tmp/hermes-install.sh; \
    bash /tmp/hermes-install.sh --non-interactive --skip-browser --skip-computer-use \
        ${HERMES_COMMIT:+--commit "$HERMES_COMMIT"}; \
    rm -rf /tmp/hermes-install.sh ~/.hermes/cache/uv ~/.hermes/cache/pnpm; \
    ~/.local/bin/hermes config set agent.max_turns 40; \
    ~/.local/bin/hermes --version

# The venv lives outside /workspace so mounting or checking out the repo over it does not remove it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_INSTALL_DIR=/opt/uv-python \
    PATH="/opt/venv/bin:/home/agent/.local/bin:${PATH}"

# Repo content, then the app's Python dependencies if the repo has a uv project yet.
COPY --chown=agent:agent . .
RUN if [ -f uv.lock ]; then uv sync --frozen --no-install-project; fi

CMD ["bash"]
