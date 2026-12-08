#!/usr/bin/env bash
set -euo pipefail

UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"

cat > "$UNIT_DIR/sentai-thu-autopost.service" <<'EOF'
[Unit]
Description=Sen Tai Thu Auto-Post Service

[Service]
Type=oneshot
ExecStart=/home/bakarot/sen-tai-thu-marketing/auto_tool/run_scheduler.sh
EOF

cat > "$UNIT_DIR/sentai-thu-autopost.timer" <<'EOF'
[Unit]
Description=Run Sen Tai Thu Auto-Post daily at 11:30 and 19:30

[Timer]
OnCalendar=*-*-* 11:30:00
OnCalendar=*-*-* 19:30:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now sentai-thu-autopost.timer
echo "Đã bật lịch tự động chạy hàng ngày lúc 11:30 và 19:30!"
systemctl --user list-timers sentai-thu-autopost.timer --no-pager || true
