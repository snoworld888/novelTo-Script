#!/bin/bash
# 以 root 运行一次：把 Novel-to-Script 前后端从 user 级服务迁移到 system 级服务，
# 使其不受 systemd --user(user@1001) 抖动影响，随 VM 常驻。
# 用法:  sudo bash /home/k/feng-novel/install_system_services.sh
set -e
SRC=/mnt/c/08code/FengJiahao123project/backend
FE=/home/k/feng-novel/frontend
VENV=/home/k/feng-novel/backend/.venv
RUNTIME_DIR=/run/user/1001

# 停掉并禁用同名 user 级服务，避免端口冲突
systemctl --user stop novel-script-backend novel-script-frontend 2>/dev/null || true
systemctl --user disable novel-script-backend novel-script-frontend 2>/dev/null || true

cat > /etc/systemd/system/novel-script-backend.service <<EOF
[Unit]
Description=Novel-to-Script backend :8010 (system)
After=network-online.target

[Service]
User=k
Group=k
WorkingDirectory=$SRC
Environment=HOME=/home/k
Environment=XDG_RUNTIME_DIR=$RUNTIME_DIR
Environment=LLM_BASE_URL=http://127.0.0.1:9988/v1
Environment=LLM_MODEL=ornith-1.5-9b
Environment=PYTHONPATH=$SRC/src
ExecStart=$VENV/bin/python -m uvicorn novel_to_script.main:app --host 0.0.0.0 --port 8010
Restart=always
RestartSec=3
StandardOutput=append:/home/k/feng-novel/backend.log
StandardError=append:/home/k/feng-novel/backend.err.log

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/novel-script-frontend.service <<EOF
[Unit]
Description=Novel-to-Script frontend Vite :5199 (system)
After=network-online.target novel-script-backend.service

[Service]
User=k
Group=k
WorkingDirectory=$FE
Environment=HOME=/home/k
Environment=PATH=/home/k/.nvm/versions/node/v22.22.0/bin:/usr/bin:/bin
ExecStart=/home/k/.nvm/versions/node/v22.22.0/bin/npm run dev -- --host 0.0.0.0 --port 5199 --strictPort
Restart=always
RestartSec=3
StandardOutput=append:/home/k/feng-novel/frontend.log
StandardError=append:/home/k/feng-novel/frontend.err.log

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now novel-script-backend novel-script-frontend
sleep 7
systemctl --no-pager status novel-script-backend novel-script-frontend 2>&1 | grep -E '●|Active:|Main PID'
echo "BE=$(curl -s -m6 http://127.0.0.1:8010/api/health)"
echo "FE=$(curl -s -m8 http://127.0.0.1:5199/api/health)"
