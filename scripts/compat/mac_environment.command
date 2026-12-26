#!/bin/sh
# Keep stdout machine-readable even when Finder opens Terminal.
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
finish() {
    if [ -t 0 ]; then
        printf '%s\n' '按回车结束。' >&2
        read -r answer || :
    fi
    exit "$1"
}
failed() {
    printf '{"result":"unavailable","failed":["%s"],"exit_code":%s}\n' "$1" "$2"
    printf '%s\n' '未完成。请核对脚本和外部 Python 3.9+ 可执行文件的绝对路径。' >&2
    finish "$2"
}
base=$(CDPATH= cd -P "$(/usr/bin/dirname "$0")" && pwd -P) || failed location 5
printf '%s\n' 'AnkiForge · 本机自检。真实客户端、版本和权限仍需本人核对。请勿分享路径。' >&2
[ -f "$base/mac_environment.py" ] && [ -r "$base/mac_environment.py" ] || failed diagnostic 5
mode=${2:-mcp}
case "$mode" in mcp|desktop|tools) ;; *) failed scope 2 ;; esac
chosen=
issue=python_missing
rc=127
for py in "$1" /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
    case "$py" in /*) ;; "") continue ;; *) failed absolute_path 2 ;; esac
    if [ -f "$py" ]; then
        if [ ! -x "$py" ]; then
            issue=python_permission
            rc=126
        elif "$py" -I -B -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
            chosen=$py
            break
        else
            issue=python_start
            rc=5
        fi
    fi
    if [ -n "$1" ]; then break; fi
done
[ -n "$chosen" ] || failed "$issue" "$rc"
if [ -n "$3" ]; then
    set -- --link "$3"
else
    set --
fi
# Preserve the interpreter's status through the optional Finder pause.
report=$("$chosen" -I -B -X utf8 "$base/mac_environment.py" --mac --mode "$mode" "$@" 2>/dev/null)
rc=$?
case "$rc" in 0|4|5) ;; *) failed diagnostic 5 ;; esac
# A mixed or truncated copy must never turn a failed JSON field into a green exit.
printf '%s' "$report" | "$chosen" -I -B -c '
import json, sys
data = json.load(sys.stdin)
mode, status = sys.argv[1], int(sys.argv[2])
if data.get("scope") != mode or data.get("exit_code") != status:
    sys.exit(1)
if not status:
    must = {"system":"Darwin", "cli":"ready"}
    if mode != "tools":
        must.update(anki_process="detected", connection="authenticated")
    if mode == "mcp":
        must["mcp_sdk"] = "ready"
    if (data.get("failed") != [] or data.get("result") != "checks_passed" or
        not data.get("mac_required") or any(data.get(k) != v for k,v in must.items()) or
        data.get("arm64_capable") not in ("yes","no") or
        data.get("python_arch") not in ("arm64","aarch64","x86_64") or
        not data.get("macos") or data.get("macos") == "unverified"):
        sys.exit(1)
elif not data.get("failed"):
    sys.exit(1)
' "$mode" "$rc" 2>/dev/null || failed inconsistent_report 5
printf '%s\n' "$report"
if [ "$rc" = 0 ]; then
    printf '%s\n' '指定子项通过。仍需核对 manual 中的项目。' >&2
else
    printf '%s\n' '未就绪。请查看 failed 中的项目。' >&2
fi
finish "$rc"
