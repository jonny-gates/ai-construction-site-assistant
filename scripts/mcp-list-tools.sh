#!/usr/bin/env bash
# List the tools an MCP server exposes over streamable HTTP.
#
# Usage: scripts/mcp-list-tools.sh [url]        (default: http://localhost:$PHOTOS_MCP_PORT/mcp)
#        scripts/mcp-list-tools.sh --json [url] (print the raw tools/list result)
#
# MCP over HTTP needs a handshake before any request: initialize (which returns a session id),
# then a notifications/initialized message, then tools/list on the same session.
set -euo pipefail

RAW=false
if [[ "${1:-}" == "--json" ]]; then
  RAW=true
  shift
fi
URL="${1:-http://localhost:${PHOTOS_MCP_PORT:-8001}/mcp}"

command -v jq >/dev/null || { echo "jq is required (brew install jq)" >&2; exit 1; }

TMP="$(mktemp -d)"
SESSION_ID=""
PROTOCOL_VERSION="2025-06-18"

cleanup() {
  # End the session so the server can free it; ignore failures.
  if [[ -n "$SESSION_ID" ]]; then
    curl -sS -o /dev/null -X DELETE "$URL" -H "mcp-session-id: $SESSION_ID" 2>/dev/null || true
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT

# POST one JSON-RPC message. Prints the JSON reply (replies may come back as plain JSON or as
# server-sent events, so unwrap "data:" lines). Response headers are saved to $TMP/headers.
rpc() {
  local body="$1"
  local args=(
    -sS -X POST "$URL"
    -D "$TMP/headers"
    -H "Content-Type: application/json"
    -H "Accept: application/json, text/event-stream"
    -H "mcp-protocol-version: $PROTOCOL_VERSION"
    --data "$body"
  )
  [[ -n "$SESSION_ID" ]] && args+=(-H "mcp-session-id: $SESSION_ID")

  local response
  if ! response="$(curl "${args[@]}")"; then
    echo "Could not reach $URL. Is the server running? (make up)" >&2
    exit 1
  fi

  if [[ "$response" == "{"* ]]; then
    printf '%s\n' "$response"
  else
    printf '%s\n' "$response" | sed -n 's/^data: *//p'
  fi
}

fail_on_error() {
  local reply="$1" step="$2"
  if [[ -z "$reply" ]]; then
    echo "$step: empty reply from $URL" >&2
    exit 1
  fi
  if jq -e '.error' >/dev/null <<<"$reply"; then
    echo "$step failed: $(jq -c '.error' <<<"$reply")" >&2
    exit 1
  fi
}

# 1. initialize
init_reply="$(rpc '{
  "jsonrpc": "2.0", "id": 1, "method": "initialize",
  "params": {
    "protocolVersion": "'"$PROTOCOL_VERSION"'",
    "capabilities": {},
    "clientInfo": {"name": "mcp-list-tools.sh", "version": "0.1.0"}
  }
}')"
fail_on_error "$init_reply" "initialize"

SESSION_ID="$(grep -i '^mcp-session-id:' "$TMP/headers" | cut -d' ' -f2 | tr -d '\r' || true)"
PROTOCOL_VERSION="$(jq -r '.result.protocolVersion' <<<"$init_reply")"
server="$(jq -r '.result.serverInfo | "\(.name) \(.version)"' <<<"$init_reply")"

# 2. notifications/initialized (a notification: no id, no reply body)
rpc '{"jsonrpc": "2.0", "method": "notifications/initialized"}' >/dev/null

# 3. tools/list
tools_reply="$(rpc '{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}')"
fail_on_error "$tools_reply" "tools/list"

if $RAW; then
  jq '.result' <<<"$tools_reply"
  exit 0
fi

echo "Server:   $server (protocol $PROTOCOL_VERSION)"
echo "URL:      $URL"
echo "Tools:    $(jq '.result.tools | length' <<<"$tools_reply")"
echo
jq -r '.result.tools[] |
  "\(.name)(\(.inputSchema.properties // {} | to_entries
      | map("\(.key): \(.value.type // "any")") | join(", ")))\n  \(.description // "" | gsub("\n"; "\n  "))\n"' \
  <<<"$tools_reply"
