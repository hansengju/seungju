# -*- coding: utf-8 -*-
"""PreToolUse(Edit|Write|NotebookEdit|Bash|PowerShell) — 행동 시점 안내 카드 (2026-12-21 사용자 승인 '층 구조').

트리거:
  EDIT    — 그 턴 첫 수정 직전: Edit/Write/NotebookEdit(임시 폴더·메모리 파일 제외),
            또는 셸 명령에 파일 쓰기 흔적(open(...,'w')·write_text·Set-Content·Out-File·sed -i)이 있고 임시 폴더만 가리키지 않을 때
  DELIVER — 복사·압축·이동 명령 직전(.bak 백업 복사·임시 폴더만 가리키는 명령 제외). 질의에서 이미 넣었으면 생략
측정: harness-logs/events-YYYYMM.jsonl ev=ActionCard(card·tool).
위반 시: 막지 않는다 — 도구 결과 옆에 안내만 붙인다(permissionDecision 없음). 턴당 카드별 1회.
오류가 나도 아무것도 붙이지 않고 끝난다(fail-open, action-errors.log).
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness_cards as hc  # noqa: E402

TEMP_RE = re.compile(r"[\\/]AppData[\\/]Local[\\/]Temp[\\/]|[\\/]scratchpad([\\/]|$)|^/tmp/|[\\/]\.claude[\\/]projects[\\/][^\\/]+[\\/]memory[\\/]",
                     re.I)
ABS_PATH_RE = re.compile(r"[A-Za-z]:[\\/][^\s'\"<>|]*|(?<![\w.])/(?:c|d|tmp)/[^\s'\"<>|]*", re.I)
WRITE_CMD_RE = re.compile(r"open\([^)]*['\"](?:w|wb|a|ab|w\+|r\+)['\"]|\.write_(?:text|bytes)\(|Set-Content|Add-Content|Out-File|"
                          r"\bsed\s+-i", re.I)
COPY_CMD_RE = re.compile(r"Copy-Item|(?<![\w-])cp\s|robocopy|xcopy|Compress-Archive|ZipFile|shutil\.copy|Move-Item|(?<![\w-])mv\s",
                         re.I)


def only_temp(cmd):
    """명령에 나온 절대 경로가 있고, 모두 임시 폴더면 True."""
    paths = ABS_PATH_RE.findall(cmd)
    return bool(paths) and all(TEMP_RE.search(p) for p in paths)


def cards_for(tool, ti):
    if tool in ("Edit", "Write", "NotebookEdit"):
        p = ti.get("file_path") or ti.get("notebook_path") or ""
        return [] if (not p or TEMP_RE.search(p)) else ["edit"]
    if tool in ("Bash", "PowerShell"):
        cmd = ti.get("command") or ""
        if not isinstance(cmd, str) or only_temp(cmd):
            return []
        out = []
        if WRITE_CMD_RE.search(cmd):
            out.append("edit")
        if COPY_CMD_RE.search(cmd) and ".bak" not in cmd:
            out.append("deliver")
        return out
    return []


def main():
    d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    tool = d.get("tool_name", "")
    want = cards_for(tool, d.get("tool_input") or {})
    texts = []
    for card in want:
        if hc.take(d.get("session_id"), d.get("agent_id"), card):
            texts.append(hc.EDIT if card == "edit" else hc.DELIVER)
            hc.log_event("ActionCard", session=d.get("session_id"), agent_id=d.get("agent_id"), card=card, tool=tool)
    if texts:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                            "additionalContext": "\n".join(texts)}}, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        try:
            os.makedirs(hc.LOG_DIR, exist_ok=True)
            with open(os.path.join(hc.LOG_DIR, "action-errors.log"), "a", encoding="utf-8") as f:
                f.write("%s %r\n" % (datetime.datetime.now().isoformat(timespec="seconds"), e))
        except Exception:
            pass
    sys.exit(0)
