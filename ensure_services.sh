#!/bin/bash
# 一键重建并启动「小说转剧本」WSL 服务（幂等）。运行：bash ~/feng-novel/ensure_services.sh
set -e
U=/home/k/.config/systemd/user
SRC=/mnt/c/08code/FengJiahao123project/backend
VENV=/home/k/feng-novel/backend/.venv
mkdir -p "$U"

cat > "$U/novel-script-backend.service" <<EOF
[Unit]
Description=Novel-to-Script backend :8010 (canonical source)
After=network.target

[Service]
WorkingDirectory=$SRC
Environment=LLM_BASE_URL=http://127.0.0.1:9988/v1
Environment=LLM_MODEL=ornith-1.5-9b
Environment=PYTHONPATH=$SRC/src
ExecStart=$VENV/bin/python -m uvicorn novel_to_script.main:app --host 0.0.0.0 --port 8010
Restart=always
RestartSec=3
StandardOutput=append:/home/k/feng-novel/backend.log
StandardError=append:/home/k/feng-novel/backend.err.log

[Install]
WantedBy=default.target
EOF

cat > "$U/novel-script-frontend.service" <<EOF
[Unit]
Description=Novel-to-Script frontend Vite :5199
After=network.target novel-script-backend.service

[Service]
WorkingDirectory=/home/k/feng-novel/frontend
Environment=PATH=/home/k/.nvm/versions/node/v22.22.0/bin:/usr/bin:/bin
ExecStart=/home/k/.nvm/versions/node/v22.22.0/bin/npm run dev -- --host 0.0.0.0 --port 5199 --strictPort
Restart=always
RestartSec=3
StandardOutput=append:/home/k/feng-novel/frontend.log
StandardError=append:/home/k/feng-novel/frontend.err.log

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now novel-script-backend novel-script-frontend
systemctl --user restart novel-script-backend novel-script-frontend
sleep 7
echo "backend=$(systemctl --user is-active novel-script-backend) frontend=$(systemctl --user is-active novel-script-frontend)"
echo "BE=$(curl -s -m6 http://127.0.0.1:8010/api/health)"
echo "FE=$(curl -s -m8 http://127.0.0.1:5199/api/health)"
