#!/bin/bash
# 一键启动「小说转剧本」本地栈（接 GPU Broker :9988）
# 用法（在 WSL Ubuntu-24.04 内）：bash run_local.sh
export PATH="$HOME/.nvm/versions/node/v22.22.0/bin:$PATH"
ROOT="$(cd "$(dirname "$0")" && pwd)"
BE=${BE:-8010}; FE=${FE:-5199}
# 本地大模型路由（可改）
export LLM_BASE_URL="${LLM_BASE_URL:-http://127.0.0.1:9988/v1}"
export LLM_MODEL="${LLM_MODEL:-ornith-1.5-9b}"

for pid in $(pgrep -f "feng-novel"); do kill -9 "$pid" 2>/dev/null; done
sleep 2

cd "$ROOT/backend" && setsid bash -c "exec uv run uvicorn novel_to_script.main:app --host 0.0.0.0 --port $BE" > "$ROOT/backend.log" 2>&1 < /dev/null & disown
cd "$ROOT/frontend" && setsid bash -c "exec npm run dev -- --host 0.0.0.0 --port $FE --strictPort" > "$ROOT/frontend.log" 2>&1 < /dev/null & disown

for i in $(seq 1 15); do sleep 2; F=$(curl -s -m5 http://127.0.0.1:$FE/api/health); [ "${F#*0.1.0}" != "$F" ] && break; done
echo "LLM route : $LLM_BASE_URL  (model=$LLM_MODEL)"
echo "backend   : http://127.0.0.1:$BE/api/health -> $(curl -s -m5 http://127.0.0.1:$BE/api/health)"
echo "frontend  : http://127.0.0.1:$FE/  (proxy /api -> :$BE) -> $F"
