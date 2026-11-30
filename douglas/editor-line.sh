#!/usr/bin/env bash
# douglas/editor-line.sh — a line to Douglas for the owner's code editor
# (Continue in VS Code), on the owner's own computer.
#
# Run ON DOUGLAS, from a checkout:   sudo ./douglas/editor-line.sh
#                                    sudo ./douglas/editor-line.sh off
#
# What it is. The voice pipeline answers /v1/chat/completions in the OpenAI
# wire format on its own port (VOICE_PTT_PORT, 10800). The chat page's token
# opens that from this machine only. This gives the editor a token of its
# own, DOUGLAS_EDITOR_TOKEN in /etc/douglas/voice.env, and that one line is
# answered from the tailnet as well, since the editor is on another machine
# (DOUGLAS_EDITOR_FROM narrows or widens which addresses). Nothing is
# published: it is this machine's tailnet address and a token.
#
# What comes in on it is Douglas himself, not the bare model: his
# instructions, his memory, his tools, and a conversation of its own for
# each chat in the editor, kept with his others. A message may be long and
# keeps its line breaks, for the code it carries. A yes typed there counts
# for nothing: what needs one waits in Mission Control, as from the chat
# page. By himself he cannot open or change files on the owner's computer.
# In the editor's agent mode he can, through the editor's own tools and
# with the leave the editor asks the owner for: see "the editor's agent
# mode" in douglas-voice.py for what that is held to.
#
# It does not restart douglas-voice, which is how he learns of the line: do
# that when nobody is talking to him (sudo systemctl restart douglas-voice).
# Idempotent: a token that is there is kept. `off` takes the line away.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
voice=/etc/douglas/voice.env
[ -f "$voice" ] || { echo "there is no $voice: Douglas is not set up here (./douglas/provision.sh)"; exit 1; }
envval() { sed -n "s/^$2=//p" "$1" 2>/dev/null | tail -n1 | sed 's/^"\(.*\)"$/\1/'; }

if [ "${1:-}" = "off" ]; then
    if grep -q '^DOUGLAS_EDITOR_TOKEN=' "$voice"; then
        sed -i '/^# The owner.s code editor/d; /^DOUGLAS_EDITOR_TOKEN=/d' "$voice"
        echo "The editor's line is out of $voice: restart douglas-voice when nobody is talking to him."
    else
        echo "There was no editor's line."
    fi
    exit 0
fi
[ $# -eq 0 ] || { echo "usage: sudo $0 [off]"; exit 2; }

if [ -n "$(envval "$voice" DOUGLAS_EDITOR_TOKEN)" ]; then
    echo "The editor's line has a token already: kept."
else
    token="$(python3 -I -c 'import secrets; print(secrets.token_urlsafe(32))')"
    sed -i '/^DOUGLAS_EDITOR_TOKEN=/d' "$voice"
    printf "\n# The owner's code editor (Continue): its own line to Douglas, answered from the tailnet.\nDOUGLAS_EDITOR_TOKEN=%s\n" "$token" >> "$voice"
    echo "DOUGLAS_EDITOR_TOKEN is in $voice now: restart douglas-voice when nobody is talking to him."
fi
chown root:root "$voice" && chmod 600 "$voice"

port="$(envval "$voice" VOICE_PTT_PORT)"; port="${port:-10800}"
host="$(envval "$voice" VOICE_PTT_HOST)"
case "$host" in 127.*|localhost|::1)
    echo "!! VOICE_PTT_HOST is $host: the pipeline listens on this machine only, so the editor cannot reach it."
    echo "   Set VOICE_PTT_HOST=0.0.0.0 in $voice for the line to be reachable from the tailnet." ;;
esac
name="$(tailscale status --json 2>/dev/null \
    | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
name="${name:-douglas}"
llm_port="$(envval /etc/douglas/llama.env LLAMA_PORT)"; llm_port="${llm_port:-8081}"

cat <<CONF

For Continue, in its config.yaml (the gear in Continue's panel opens it).
The token is not printed here. To see it, on this machine:

    sudo sed -n 's/^DOUGLAS_EDITOR_TOKEN=//p' $voice

models:
  - name: Douglas
    provider: openai
    model: douglas
    apiBase: http://$name:$port/v1
    apiKey: <the token>
    roles:
      - chat
    # What lets Continue offer him its agent mode, in which he may call the
    # editor's own tools (read a file, change one, run a command). Continue
    # asks you before it runs what you have not allowed. Leave this out and
    # he answers in words only.
    capabilities:
      - tool_use
  # The bare model, for what is not a conversation: inline edits and
  # autocomplete go to it, not to him.
  - name: Douglas (bare model)
    provider: openai
    model: douglas
    apiBase: http://$name:$llm_port/v1
    apiKey: none
    roles:
      - edit
      - apply
      - autocomplete

Chat with "Douglas" selected is Douglas himself. He answers in one piece
once he has thought, so the panel shows nothing until then. In Continue's
agent mode he works in the project that is open: what he asks the editor to
run is listed, by name, in his record in Mission Control.
CONF
