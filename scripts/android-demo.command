#!/bin/bash
# Start a disposable emulator only. Do not install on connected phones.
set -euo pipefail
cd "$(dirname "$0")/.."
sdk=${ANDROID_HOME:-"$HOME/Library/Android/sdk"}
export PATH="$sdk/platform-tools:$sdk/emulator:/opt/homebrew/bin:$PATH"
avd=${WEIGHT_BET_AVD:-Pixel_9_Pro_XL}
apk=dist/Weight-Bet-local-demo.apk
if [[ ! -f "$apk" ]]; then
    (cd android && ./gradlew :app:assembleDebug)
    apk=android/app/build/outputs/apk/debug/app-debug.apk
fi
emulator -list-avds | grep -Fxq "$avd" || { echo "找不到模拟器 $avd"; exit 1; }
python3 -c 'import socket, alembic, fastapi, uvicorn
for port in (18080, 5580, 5581):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))'
tmp=$(mktemp -d)
cleanup() {
    if [[ -n "${emu_pid:-}" ]]; then kill "$emu_pid" 2>/dev/null || true; fi
    if [[ -n "${api_pid:-}" ]]; then kill "$api_pid" 2>/dev/null || true; fi
    rm -f "$tmp/api.log" "$tmp/emulator.log"
    rmdir "$tmp" || true
}
trap cleanup EXIT
trap 'exit 0' INT TERM HUP
python3 scripts/local_demo.py --serve >"$tmp/api.log" 2>&1 &
api_pid=$!
echo '正在准备模拟账户和临时数据库…'
for n in {1..40}; do
    if grep -q 'Uvicorn running' "$tmp/api.log"; then break; fi
    if ! kill -0 "$api_pid" 2>/dev/null; then tail "$tmp/api.log"; exit 1; fi
    sleep 1
done
grep -q 'Uvicorn running' "$tmp/api.log" || exit 1
echo '正在启动只读模拟器…'
emulator -avd "$avd" -read-only -no-snapshot -no-audio -port 5580 >"$tmp/emulator.log" 2>&1 &
emu_pid=$!
device=(adb -s emulator-5580)
for n in {1..150}; do
    if ! kill -0 "$emu_pid" 2>/dev/null; then tail "$tmp/emulator.log"; exit 1; fi
    if [[ "$("${device[@]}" shell getprop sys.boot_completed 2>/dev/null)" == 1 ]]; then break; fi
    sleep 1
done
[[ "$("${device[@]}" shell getprop sys.boot_completed)" == 1 ]] || exit 1
"${device[@]}" reverse tcp:18080 tcp:18080
"${device[@]}" install -r "$apk"
"${device[@]}" shell wm dismiss-keyguard
"${device[@]}" shell am start -n com.weightloss.betting/.ui.auth.SplashActivity
grep '^DEMO ONLY' "$tmp/api.log"
echo '仅限模拟资金。关闭模拟器或按 Control+C 结束并清除本轮数据。'
wait "$emu_pid"
