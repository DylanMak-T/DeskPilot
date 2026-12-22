#!/bin/bash
set -eu
cd "$(dirname "$0")"
echo '先关闭空白入会表单，确保腾讯会议首页可见。'
echo '仅选择腾讯会议首页，系统会提示共享单个窗口。不要选整屏或授予长期录制权限。'
echo '系统会短暂共享所选窗口给本机检查工具。收到第一张画面并确认启动后立即请求停止，停止成功才检查文字。'
echo '不录音、不保存图片或原文、不上传、不点击。若要求整屏或长期录制权限，请取消。'
read -r -p '本次同意请按回车，退出请按 Control+C。' _
bash scripts/meeting-labels.sh --once
python3 - <<'PY'
import json
from pathlib import Path
result=json.loads(Path("data/meeting-labels.json").read_text())
status=result["status"]
if status=="checked":
    for name, key in [("加入会议","join"), ("快速会议","quick")]:
        print(name, "文字已识别" if result[key] else "文字未匹配")
elif status=="timeout":
    print("系统未返回窗口选择，未识别文字。不要重复打开程序，请回复「选择超时」。")
elif status=="cancelled":
    print("已取消，未识别文字。")
elif status=="not_authorized":
    print("系统未允许此次单窗共享。不用开启整屏录制权限。")
else:
    print("检查没有完成，未能得到有效结果。")
if status!="timeout":
    print("结果已留在本机，直接回复「检查好了」即可。无需发图。")
PY
