# -*- coding: utf-8 -*-
"""층 구조 훅 시험 (2026-12-21) — harness_reminder(카드) · action_cards(행동 시점) · tail_gate(상투 문구·영어 답).
실제 로그와 섞이지 않게 임시 폴더(HARNESS_LOG_DIR)를 쓴다. stdin 은 실제 훅처럼 바이트로 넣는다."""
import json
import os
import subprocess
import sys
import tempfile

H = os.path.join(os.path.expanduser("~"), ".claude", "hooks")
tmp = tempfile.mkdtemp(prefix="layer_")
env = dict(os.environ, HARNESS_LOG_DIR=os.path.join(tmp, "logs"))
env.pop("PYTHONIOENCODING", None)
cases = []


def run(script, payload, raw=None):
    p = subprocess.run([sys.executable, os.path.join(H, script)],
                       input=raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                       capture_output=True, env=env)
    out = p.stdout.decode("utf-8", "replace").strip()
    return p.returncode, (json.loads(out) if out else None), out


def ctx(o):
    return ((o or {}).get("hookSpecificOutput") or {}).get("additionalContext", "")


def check(name, got, want):
    cases.append((name, got == want, got, want))


# ── harness_reminder: 카드 선택
rc, o, raw = run("harness_reminder.py", {"prompt": "push 해줘", "session_id": "s"})
t = ctx(o)
check("reminder: 평범한 질의 → 핵심만", ("[하네스 — 이번 턴]" in t, "[하네스 — 전달]" in t, "[하네스 — 수정 직전]" in t), (True, False, False))
check("reminder: 핵심 분량 400자 이하", len(t) <= 400, True)
check("reminder: 출력 ASCII JSON", all(ord(c) < 128 for c in raw), True)
rc, o, _ = run("harness_reminder.py", {"prompt": "수정한 파일 새 폴더에 복사해줘", "session_id": "s"})
check("reminder: 복사 질의 → 핵심+전달", ("[하네스 — 이번 턴]" in ctx(o), "[하네스 — 전달]" in ctx(o)), (True, True))
note = "<task-notification>\n<task-id>x</task-id>\n<result>요약에 거짓이라는 말이 들어 있음</result>\n</task-notification>"
rc, o, _ = run("harness_reminder.py", {"prompt": note, "session_id": "s"})
check("reminder: 알림 턴 → 한국어 한 줄만", (ctx(o).startswith("[하네스 — 알림 턴]"), "[하네스 — 이번 턴]" in ctx(o)), (True, False))
corr = os.path.join(tmp, "logs", "corrections.jsonl")
check("reminder: 알림 턴 '거짓' 은 정정으로 안 셈", os.path.exists(corr), False)
rc, o, _ = run("harness_reminder.py", {"prompt": "지금 거짓말하잖아 검증했어?", "session_id": "s"})
check("reminder: 정정 발화 → 재확인 지시 + 기록", ("정정 감지" in ctx(o), os.path.exists(corr)), (True, True))
rc, o, _ = run("harness_reminder.py", None, raw=b"")
check("reminder: 빈 입력 → 핵심 안내", "[하네스 — 이번 턴]" in ctx(o), True)

# ── action_cards: 행동 시점 카드(턴당 1회)
REAL = r"C:\work\proj\src\a.py"
TEMP = r"C:\Users\x\AppData\Local\Temp\claude\s\1\scratchpad\t.py"
run("harness_reminder.py", {"prompt": "소스 고쳐", "session_id": "a"})          # 새 턴
rc, o, _ = run("action_cards.py", {"session_id": "a", "tool_name": "Edit", "tool_input": {"file_path": REAL}})
check("action: 첫 Edit → 수정 카드", "[하네스 — 수정 직전]" in ctx(o), True)
check("action: 차단 필드 없음", "permissionDecision" in json.dumps(o), False)
rc, o, _ = run("action_cards.py", {"session_id": "a", "tool_name": "Write", "tool_input": {"file_path": REAL}})
check("action: 같은 턴 두 번째 → 없음", o, None)
run("harness_reminder.py", {"prompt": "다음 것도 고쳐", "session_id": "a"})     # 다음 턴
rc, o, _ = run("action_cards.py", {"session_id": "a", "tool_name": "Edit", "tool_input": {"file_path": TEMP}})
check("action: 임시 폴더 Edit → 없음", o, None)
rc, o, _ = run("action_cards.py", {"session_id": "a", "tool_name": "Edit", "tool_input": {"file_path": REAL}})
check("action: 새 턴 첫 Edit → 다시 카드", "[하네스 — 수정 직전]" in ctx(o), True)
mem = r"C:\Users\x\.claude\projects\C--Users-x\memory\feedback_a.md"
run("harness_reminder.py", {"prompt": "기억해", "session_id": "m"})
rc, o, _ = run("action_cards.py", {"session_id": "m", "tool_name": "Write", "tool_input": {"file_path": mem}})
check("action: 메모리 파일 Write → 없음", o, None)

run("harness_reminder.py", {"prompt": "훅 고쳐", "session_id": "b"})
cmd_w = "python - <<'EOF'\np = r'C:/Users/x/.claude/hooks/x.py'\nopen(p, 'w', encoding='utf-8').write(s)\nEOF"
rc, o, _ = run("action_cards.py", {"session_id": "b", "tool_name": "Bash", "tool_input": {"command": cmd_w}})
check("action: 셸 파일 쓰기 → 수정 카드", "[하네스 — 수정 직전]" in ctx(o), True)
cmd_t = "python - <<'EOF'\nopen(r'C:/Users/x/AppData/Local/Temp/claude/s/1/scratchpad/o.txt', 'w').write('x')\nEOF"
run("harness_reminder.py", {"prompt": "측정해", "session_id": "c"})
rc, o, _ = run("action_cards.py", {"session_id": "c", "tool_name": "Bash", "tool_input": {"command": cmd_t}})
check("action: 임시 폴더만 쓰는 명령 → 없음", o, None)
rc, o, _ = run("action_cards.py", {"session_id": "c", "tool_name": "PowerShell",
                                   "tool_input": {"command": "Copy-Item 'C:\\src\\a.pas' 'C:\\Users\\x\\Desktop\\new\\'"}})
check("action: 복사 명령 → 전달 카드", "[하네스 — 전달]" in ctx(o), True)
run("harness_reminder.py", {"prompt": "백업 떠", "session_id": "d"})
rc, o, _ = run("action_cards.py", {"session_id": "d", "tool_name": "Bash", "tool_input": {"command": "cp -n settings.json settings.json.bak.20261221"}})
check("action: .bak 백업 복사 → 없음", o, None)
run("harness_reminder.py", {"prompt": "빌드 PC 폴더에 복사해줘", "session_id": "e"})
rc, o, _ = run("action_cards.py", {"session_id": "e", "tool_name": "PowerShell", "tool_input": {"command": "Copy-Item C:\\a C:\\b"}})
check("action: 질의에서 전달 카드 이미 넣음 → 없음", o, None)
rc, o, _ = run("action_cards.py", {"session_id": "e", "agent_id": "sub1", "tool_name": "Edit", "tool_input": {"file_path": REAL}})
check("action: 서브에이전트는 따로 셈 → 카드", "[하네스 — 수정 직전]" in ctx(o), True)
rc, o, _ = run("action_cards.py", {"session_id": "e", "tool_name": "Grep", "tool_input": {"pattern": "x"}})
check("action: 다른 도구 → 없음", o, None)
rc, o, _ = run("action_cards.py", None, raw=b"{broken")
check("action: 깨진 입력 → rc 0·출력 없음", (rc, o), (0, None))

# ── tail_gate: 영어 답
def tg(msg, active=False, agent=None):
    tr = os.path.join(tmp, "t_%d.jsonl" % len(cases))
    open(tr, "w", encoding="utf-8").write(json.dumps({"type": "user", "message": {"content": "고쳐"}}, ensure_ascii=False) + "\n")
    rc, o, _ = run("tail_gate.py", {"session_id": "g", "transcript_path": tr, "last_assistant_message": msg,
                                    "stop_hook_active": active, "agent_id": agent})
    return (o or {}).get("decision"), (o or {}).get("reason", "")


EN = "`uErpLink.pas` lines 441, 457 and 469 now have the same fix, and in the logs we have no value showing this path."
d, r = tg(EN)
check("tail: 영어 답 → 막고 한국어로 다시 쓰게", (d, "한국어로 다시 써라" in r), ("block", True))
check("tail: 한국어 답 → 통과", tg("수정했습니다. `a.py` 의 3줄을 바꿨고 시험 12/12 통과입니다.")[0], None)
check("tail: 파일명 표가 든 한국어 답 → 통과",
      tg("| 파일 | 드라이브 | 폴더 |\n|---|---|---|\n| branchFrameDR27.dpk | X | 81. Framework |\n| uApp.Log.Mask.pas | X | 81. Framework |\n"
         "| uCommon.Application.pas | X | 81. Framework |\n7개 모두 X 드라이브 프레임워크입니다.")[0], None)
check("tail: 짧은 영어(40자 미만) → 통과", tg("Done. See `a.py`.")[0], None)
check("tail: 앱 합성 메시지 → 통과", tg("You've hit your session limit · resets 6:30pm (Asia/Seoul)")[0], None)
check("tail: 코드 블록만 영어 → 통과", tg("아래처럼 바꿨습니다.\n```\nfor x in items:\n    print('hello world this is english code')\n```")[0], None)
check("tail: 되돌린 뒤(stop_hook_active) → 통과", tg(EN, active=True)[0], None)
check("tail: 서브에이전트 → 통과", tg(EN, agent="sub")[0], None)
d, r = tg(EN + "\nI didn't commit anything, and no background tasks are left.")
check("tail: 영어 답 우선(상투 문구가 영어여도 다시 쓰기)", (d, "한국어로 다시 써라" in r), ("block", True))
d, r = tg("반영했습니다. 커밋은 하지 않았습니다.")
check("tail: 상투 문구 → 한 줄 정정", (d, "정정:" in r), ("block", True))

fails = 0
for name, ok, got, want in cases:
    print("%s  %s%s" % ("OK  " if ok else "FAIL", name, "" if ok else "   got=%r want=%r" % (str(got)[:160], want)))
    fails += 0 if ok else 1
print("%d/%d 통과 → %s" % (len(cases) - fails, len(cases), "PASS" if not fails else "FAIL %d" % fails))
sys.exit(1 if fails else 0)
