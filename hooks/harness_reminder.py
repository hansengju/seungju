# -*- coding: utf-8 -*-
"""UserPromptSubmit 훅: 질의마다 하네스 핵심 안내를 주입한다.

2026-09-29 구조 개편 3단계(사용자 결정):
  - 뺀 것: '응답 첫 줄 Rule ID 명시', 'L0.3 자기점검 1줄' — 117회 중 위반을 한 번도 잡지 못했고 형식만 남았다.
  - 넣은 것: 주장 강도 = 증거 범위, L1.5 liveness, 정정 발화 감지(기록 + 재확인 지시).
2026-12-21 층 구조(사용자 승인): 8항목을 매 턴 통째로 넣던 것을 카드로 나눴다(harness_cards.py).
  - 질의마다 CORE, 질의에 전달 신호가 있으면 DELIVER, 알림·시스템 턴은 NOTIFY 한 줄만(정정 감지 안 함).
  - 수정 직전 안내는 action_cards.py(PreToolUse), 상투 문구·영어 답은 tail_gate.py(Stop)가 맡는다.
  - 근거: 지난 대화 45개에서 안내 1,061회·62만 자 중 186회(18%)가 알림 턴, 정정 기록 11건 중 2건이 알림 턴 오탐.
stdin 은 바이트로 받아 UTF-8 로 푼다(훅 stdin 기본 인코딩이 cp949).
ensure_ascii=True 로 ASCII-only JSON 출력 → Windows cp949 파이프에서도 한글 안 깨짐.
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import harness_cards as hc  # noqa: E402
except Exception:  # 카드 모듈이 깨져도 핵심 안내는 남긴다
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": (
        "[하네스 — 이번 턴] (카드 모듈 오류 — 최소 안내) 주장 강도 = 증거 범위 · 추측 금지 · 비밀값 노출 금지 · "
        "인코딩 보존 · 요청 범위 밖 금지 · 결론부터 짧게 · 한국어.")}}, ensure_ascii=True))
    sys.exit(0)

LOG_DIR = hc.LOG_DIR
CORRECTION_RE = re.compile(r"틀렸|틀린 거|아니잖|아니라니까|검증했어|확인했어\?|제대로 안|대충 보|빠뜨렸|빠졌잖|거짓|"
                           r"잘못 (알|말|했|봤)|또 틀|왜 .{0,20}(안 ?했|말했)")
CORRECTION = (
    "\n[하네스 — 사용자 정정 감지] 직전 답의 근거를 원문·도구로 다시 확인한다. 틀렸으면 무엇이 왜 틀렸는지 한 줄로 정정하고"
    " (변명·장황한 사과 없이) harness.v2.xml 의 해당 룰 violations 와 I1 에 기록한다."
)


def build(prompt):
    """(주입할 글, 넣은 카드 목록, 정정 일치 문자열 또는 None)"""
    if hc.is_notify(prompt):
        return hc.NOTIFY, ["notify"], None
    text, cards = hc.CORE, ["core"]
    if hc.ASK_DELIVER_RE.search(prompt):
        text += "\n" + hc.DELIVER
        cards.append("deliver")
    m = CORRECTION_RE.search(prompt)
    if m:
        text += CORRECTION
        cards.append("correction")
    return text, cards, (m.group(0) if m else None)


def main():
    raw = sys.stdin.buffer.read()
    try:
        d = json.loads(raw.decode("utf-8", errors="replace")) if raw.strip() else {}
    except ValueError:
        d = {}
    prompt = d.get("prompt") or ""
    session = d.get("session_id")
    text, cards, match = build(prompt)
    try:
        hc.new_turn(session, cards)
    except Exception:
        pass
    hc.log_event("Reminder", session=session, cards=cards, chars=len(text))
    if match:
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(os.path.join(LOG_DIR, "corrections.jsonl"), "ab") as f:
                f.write((json.dumps({"ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                                     "session": session, "match": match,
                                     "prompt_head": prompt[:200]}, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception:
            pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": text}}, ensure_ascii=True))


if __name__ == "__main__":
    main()
