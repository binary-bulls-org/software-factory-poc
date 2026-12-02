#!/usr/bin/env bash
# Usage: with-github-auth COMMAND [ARGS...]
#
# If GH_TOKEN is set, store it where gh and git find it, remove it from the environment and run
# COMMAND. Hermes hides GH_TOKEN from the shell commands it runs (it treats it as its own
# credential), so the agent's gh and git calls read the token from this config instead.
set -euo pipefail

if [ -n "${GH_TOKEN:-}" ]; then
    export GH_CONFIG_DIR="$HOME/.factory-gh"
    umask 077
    mkdir -p "$GH_CONFIG_DIR"
    printf 'github.com:\n    oauth_token: %s\n    user: github-actions[bot]\n    git_protocol: https\n' \
        "$GH_TOKEN" > "$GH_CONFIG_DIR/hosts.yml"
    unset GH_TOKEN
    # git asks gh for the token when it pushes or fetches over HTTPS.
    export GIT_CONFIG_COUNT=1 \
        GIT_CONFIG_KEY_0=credential.https://github.com.helper \
        GIT_CONFIG_VALUE_0='!gh auth git-credential'
fi

exec "$@"
