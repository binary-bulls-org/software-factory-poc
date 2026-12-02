# Agent image: latest Ubuntu + Claude Code + this repo's dependencies and content.
# Runs as non-root user "agent" (UID/GID 1001, same as GitHub-hosted runners, so mounted workspaces are writable).
FROM ubuntu:latest

LABEL org.opencontainers.image.source="https://github.com/binary-bulls-org/software-factory-poc"

ARG CLAUDE_CODE_VERSION=latest
ENV DEBIAN_FRONTEND=noninteractive \
    DISABLE_AUTOUPDATER=1

# Base tools, GitHub CLI, Node.js 22 (needed to install Claude Code).
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        git curl ca-certificates gnupg jq ripgrep openssh-client build-essential; \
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

USER agent
WORKDIR /workspace

# The venv lives outside /workspace so mounting or checking out the repo over it does not remove it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_INSTALL_DIR=/opt/uv-python \
    PATH="/opt/venv/bin:${PATH}"

# Dependencies first (cached layers).
COPY --chown=agent:agent pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

# Repo content.
COPY --chown=agent:agent . .

CMD ["bash"]
