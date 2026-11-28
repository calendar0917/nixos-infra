#!/bin/sh
# 安装/更新用户级 decide service+timer。
# 改频率只改一个数：AXONHUB_DECIDE_INTERVAL_MINUTES=30 ./install-axonhub-decide.sh
# 默认 1440（每天 04:30 一次）；>=1440 分钟渲染成 OnCalendar，否则渲染 OnUnitActiveSec。
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
INTERVAL=${AXONHUB_DECIDE_INTERVAL_MINUTES:-1440}
case "$INTERVAL" in
    ''|*[!0-9]*) echo "AXONHUB_DECIDE_INTERVAL_MINUTES 必须是正整数" >&2; exit 2 ;;
esac
if [ "$INTERVAL" -lt 1 ]; then
    echo "AXONHUB_DECIDE_INTERVAL_MINUTES 必须 >= 1" >&2
    exit 2
fi
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"
install -m 0644 "$HERE/axonhub-decide.service" "$UNIT_DIR/axonhub-decide.service"
install -m 0644 "$HERE/axonhub-decide.timer" "$UNIT_DIR/axonhub-decide.timer"
# 仓库模板保留默认 1440（每天 04:30）；安装目录按同一个环境变量同步渲染。
sed -i "s/^Environment=AXONHUB_DECIDE_INTERVAL_MINUTES=.*/Environment=AXONHUB_DECIDE_INTERVAL_MINUTES=$INTERVAL/" \
    "$UNIT_DIR/axonhub-decide.service"

# 调度行二选一：按天用 OnCalendar（否则 OnUnitActiveSec 会在开机或上一轮结束后
# 又跑一轮，跟「每天一次」的意图冲突）。重写前先删掉模板里的旧调度行。
if [ "$INTERVAL" -ge 1440 ]; then
    SCHEDULE_LINE='OnCalendar=*-*-* 04:30:00'
else
    SCHEDULE_LINE="OnUnitActiveSec=${INTERVAL}min"
fi
TMP_TIMER="$UNIT_DIR/axonhub-decide.timer.tmp"
awk -v line="$SCHEDULE_LINE" '
    /^\[Timer\]$/ { print; print line; next }
    /^(OnCalendar|OnUnitActiveSec|OnBootSec)=/ { next }
    { print }
' "$UNIT_DIR/axonhub-decide.timer" > "$TMP_TIMER"
mv "$TMP_TIMER" "$UNIT_DIR/axonhub-decide.timer"

chmod 0755 "$HERE/run-decide.sh"
systemctl --user daemon-reload
systemctl --user enable --now axonhub-decide.timer
if [ "$INTERVAL" -ge 1440 ]; then
    printf 'installed interval=%smin（每天 04:30 一次；按需手动 start）unit_dir=%s\n' "$INTERVAL" "$UNIT_DIR"
else
    printf 'installed interval=%smin unit_dir=%s\n' "$INTERVAL" "$UNIT_DIR"
fi
systemctl --user list-timers axonhub-decide.timer --no-pager
