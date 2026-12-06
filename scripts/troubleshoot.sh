#!/usr/bin/env bash
# Check the talent desk and keep a single chat model loaded.
# Run from anywhere: scripts/troubleshoot.sh
# With no terminal, it prints the checks and exits. On a terminal it offers to start
# what is down and to leave either Qwen 3.6 or Qwen 3.8 running.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

WEB_URL="${WEB_URL:-http://127.0.0.1:3010/admin/login}"
API_URL="${API_URL:-http://127.0.0.1:18000/health}"
OLLAMA_URL="${OLLAMA_URL:-http://127.0.0.1:11434}"
VLLM_URL="${VLLM_URL:-http://127.0.0.1:18765/v1/models}"
DESIRED="$ROOT/runtime/desired-model.json"

pass=0
fail=0

say() { printf '%s\n' "$*"; }

ok() {
  pass=$((pass + 1))
  say "  ok    $1"
}

bad() {
  fail=$((fail + 1))
  say "  FAIL  $1"
}

have() { command -v "$1" >/dev/null 2>&1; }

http_code() {
  curl -sS -o /dev/null -w '%{http_code}' --max-time 5 "$1" 2>/dev/null || echo "000"
}

listening() {
  ss -ltn 2>/dev/null | awk '{print $4}' | grep -q ":$1$"
}

vllm_container() {
  local id cmd
  have docker || return 0
  while read -r id; do
    [ -n "$id" ] || continue
    cmd="$(docker inspect --format '{{json .Config.Cmd}}' "$id" 2>/dev/null || true)"
    case "$cmd" in
      *Qwen3.8-27B-NVFP4*)
        printf '%s\n' "$id"
        return 0
        ;;
    esac
  done < <(docker ps -aq 2>/dev/null)
}

ollama_loaded() {
  # Chat models resident in Ollama. The embedding tag is not a second chat model.
  have ollama || return 0
  ollama ps 2>/dev/null | awk 'NR > 1 {print $1}' | grep -v '^nomic-embed-text' | grep -v '^$' || true
}

check_stack() {
  say ""
  say "Desk"
  if have docker && docker compose ps --status running --services 2>/dev/null | grep -qx postgres; then
    ok "postgres container is running"
  else
    bad "postgres container is not running"
  fi
  if have docker && docker compose ps --status running --services 2>/dev/null | grep -qx api; then
    ok "api container is running"
  else
    bad "api container is not running"
  fi
  if have docker && docker compose ps --status running --services 2>/dev/null | grep -qx web; then
    ok "web container is running"
  else
    bad "web container is not running"
  fi
  if have docker && docker compose ps --status running --services 2>/dev/null | grep -qx ollama-bridge; then
    ok "ollama bridge container is running"
  else
    bad "ollama bridge container is not running"
  fi

  if listening 5432; then ok "postgres port 5432 is open"; else bad "nothing is listening on 5432"; fi
  if listening 18000; then ok "API port 18000 is open"; else bad "nothing is listening on 18000"; fi
  if listening 3010; then ok "desk port 3010 is open"; else bad "nothing is listening on 3010"; fi
  if listening 11434; then ok "Ollama port 11434 is open"; else bad "nothing is listening on 11434"; fi

  local code
  code="$(http_code "$API_URL")"
  if [ "$code" = "200" ]; then ok "API health returned 200"; else bad "API health returned $code"; fi
  code="$(http_code "$WEB_URL")"
  if [ "$code" = "200" ]; then ok "desk sign-in page returned 200"; else bad "desk sign-in page returned $code"; fi

  if have docker && docker exec talent-chat-postgres-1 pg_isready -U postgres -d talent >/dev/null 2>&1; then
    ok "postgres accepts connections"
  else
    bad "postgres is not accepting connections"
  fi
}

check_models() {
  say ""
  say "Models"
  local names loaded count=0 vllm="down" id
  if [ "$(http_code "$OLLAMA_URL/api/tags")" = "200" ]; then
    names="$(curl -sS --max-time 5 "$OLLAMA_URL/api/tags" | python3 -c 'import json,sys; print(" ".join(m.get("name","") for m in json.load(sys.stdin).get("models",[])))' 2>/dev/null || true)"
    ok "Ollama is answering"
    say "        installed: ${names:-none}"
    case " $names " in
      *" qwen3.6:latest "*) ok "Qwen 3.6 is installed in Ollama" ;;
      *) bad "Qwen 3.6 (qwen3.6:latest) is not in Ollama" ;;
    esac
  else
    bad "Ollama is not answering on 11434"
    names=""
  fi

  if [ "$(http_code "$VLLM_URL")" = "200" ]; then
    vllm="up"
    ok "Qwen 3.8 is answering on port 18765"
  else
    id="$(vllm_container || true)"
    if [ -n "${id:-}" ]; then
      bad "Qwen 3.8 container exists and is not answering on 18765"
    else
      say "  --    Qwen 3.8 is not running (port 18765)"
    fi
  fi

  loaded="$(ollama_loaded | tr '\n' ' ' | sed 's/ *$//')"
  if [ -n "$loaded" ]; then
    say "        Ollama has loaded: $loaded"
    count=$(printf '%s\n' "$loaded" | wc -w | tr -d ' ')
  fi
  if [ "$vllm" = "up" ] && [ "${count:-0}" -gt 0 ]; then
    bad "Qwen 3.8 and an Ollama chat model are both loaded. Only one should be running."
  elif [ "${count:-0}" -gt 1 ]; then
    bad "More than one Ollama chat model is loaded ($loaded)."
  elif [ "$vllm" = "up" ] && { [ ! -f "$DESIRED" ] || ! grep -q '"engine": "vllm"' "$DESIRED"; }; then
    bad "Qwen 3.8 is loaded, and the desk is still set to Ollama. The next answer would load a second model. Run this script in a terminal and pick one model."
  else
    ok "At most one chat model is loaded"
  fi

  if [ -f "$DESIRED" ]; then
    say "        Settings last saved: $(tr '\n' ' ' < "$DESIRED")"
  else
    say "        Settings has not saved a model choice into runtime/desired-model.json yet."
  fi
}

start_desk() {
  say "Starting postgres, the API, the site, and the bridge."
  docker compose up -d postgres api web ollama-bridge
}

stop_ollama_chats() {
  local name
  while read -r name; do
    [ -n "$name" ] || continue
    say "Unloading $name from Ollama."
    ollama stop "$name" >/dev/null 2>&1 || true
  done < <(ollama_loaded)
}

keep_qwen36() {
  local id
  id="$(vllm_container || true)"
  if [ -n "${id:-}" ]; then
    say "Stopping the Qwen 3.8 container so the GPU is free for Qwen 3.6."
    docker stop "$id" >/dev/null
  fi
  stop_ollama_chats
  say "Qwen 3.6 will load the next time the desk asks it a question."
}

keep_qwen38() {
  local id
  stop_ollama_chats
  id="$(vllm_container || true)"
  if [ -z "${id:-}" ]; then
    bad "No Qwen 3.8 container was found to start."
    return
  fi
  say "Starting the Qwen 3.8 container."
  docker start "$id" >/dev/null
  say "Waiting for port 18765."
  local i code
  for i in 1 2 3 4 5 6 7 8 9 10; do
    code="$(http_code "$VLLM_URL")"
    [ "$code" = "200" ] && break
    sleep 3
  done
  if [ "$code" = "200" ]; then ok "Qwen 3.8 is answering"; else bad "Qwen 3.8 did not answer in time"; fi
}

apply_saved() {
  local engine
  if [ ! -f "$DESIRED" ]; then
    bad "No saved model choice. Pick a model in Settings first."
    return
  fi
  engine="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("engine",""))' "$DESIRED" 2>/dev/null || true)"
  case "$engine" in
    vllm) keep_qwen38 ;;
    ollama) keep_qwen36 ;;
    *) bad "The saved choice does not name ollama or vllm." ;;
  esac
}

check_stack
check_models

say ""
say "$pass checks passed, $fail failed."

if [ ! -t 0 ]; then
  [ "$fail" -eq 0 ]
  exit
fi

say ""
say "What should I do?"
say "  1  Start anything in the desk that is stopped"
say "  2  Leave Qwen 3.6 as the only chat model"
say "  3  Leave Qwen 3.8 27B as the only chat model"
say "  4  Apply the model last saved in Settings"
say "  5  Done"
printf 'Choice [5]: '
read -r choice || exit 0
case "${choice:-5}" in
  1) start_desk; check_stack; check_models ;;
  2) keep_qwen36; check_models ;;
  3) keep_qwen38; check_models ;;
  4) apply_saved; check_models ;;
  *) ;;
esac

say ""
say "Open the desk at http://192.168.1.189:3010"
say "Switch models in Settings. Saving points the desk at that one model."
say "Come back here and pick 2, 3, or 4 so the other model is not left loaded."
