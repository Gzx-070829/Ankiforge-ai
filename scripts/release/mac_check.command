#!/bin/sh
# Finder can use a different current directory and a minimal PATH.
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
finish() {
    if [ -t 0 ]; then
        printf '%s\n' '按回车结束。'
        read -r answer || :
    fi
    exit "$1"
}
printf '%s\n' 'AnkiForge AI · Mac 可选自检' '安装插件和本机试答可直接照「先读这个.txt」操作。'
base=$(CDPATH= cd -P "$(/usr/bin/dirname "$0")" && pwd -P) || finish 5
if [ ! -r "$base/mac_diagnostics.py" ] || [ -L "$base/mac_diagnostics.py" ]; then
    printf '%s\n' '缺少自检脚本，请重新解压完整的 Mac 文件夹。'
    finish 5
fi
if [ "$#" -gt 1 ]; then
    printf '%s\n' '如需指定独立 Python，请只提供一个完整路径。'
    finish 2
fi
case "$1" in
    /*) set -- "$1" ;;
    "") set -- /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3 ;;
    *) printf '%s\n' '请提供 Python 可执行文件的绝对路径。'; finish 2 ;;
esac
for py do
    if [ -f "$py" ] && [ -x "$py" ] &&
       "$py" -I -S -B -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
        "$py" -I -S -B -X utf8 "$base/mac_diagnostics.py" --mac --human
        finish "$?"
    fi
done
printf '%s\n' '未找到可用的独立 Python 3.9 或更新版本。可以跳过自检，继续安装插件。'
finish 127
