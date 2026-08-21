#!/usr/bin/env bash
set -euo pipefail

backup_dir="/opt/claw/backups/corporate_adjustment_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$backup_dir"

for unit in market-daily-eod.service corporate-actions-adjustment.service corporate-actions-adjustment.timer; do
  if [ -f "/etc/systemd/system/${unit}" ]; then
    sudo cp "/etc/systemd/system/${unit}" "${backup_dir}/${unit}"
  fi
done

sudo cp /opt/claw/market_daily/deploy/market-daily-eod.service /etc/systemd/system/market-daily-eod.service
sudo cp /opt/claw/claw_crawl/deploy/corporate-actions-adjustment.service /etc/systemd/system/corporate-actions-adjustment.service
sudo cp /opt/claw/claw_crawl/deploy/corporate-actions-adjustment.timer /etc/systemd/system/corporate-actions-adjustment.timer

sudo systemctl daemon-reload
sudo systemctl enable corporate-actions-adjustment.timer

echo "## backup_dir=${backup_dir}"
echo "## unit files"
systemctl cat market-daily-eod.service corporate-actions-adjustment.service corporate-actions-adjustment.timer
echo "## timer state"
systemctl status corporate-actions-adjustment.timer --no-pager || true
echo "## relevant timers"
systemctl list-timers --all | grep -E 'market-daily-eod|corporate-actions-adjustment' || true
echo "## service not started"
systemctl is-active corporate-actions-adjustment.service || true
