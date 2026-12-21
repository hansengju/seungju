# -*- coding: utf-8 -*-
"""하네스 안내 카드 — 매 턴 통째로 넣지 않고, 필요해지는 시점에 해당 카드만 넣는다 (2026-12-21 사용자 승인 '층 구조').

  항상(질의마다)   CORE    — 증거 수준 · 불변 · 목적/결론부터 · 한국어
  알림·시스템 턴   NOTIFY  — 한국어 한 줄 (정정 감지 안 함)
  질의 신호        DELIVER — '복사/전달/넣어/보내/맞추기' 가 질의에 있을 때
  행동 시점        EDIT    — 그 턴 첫 수정 직전 (action_cards.py, PreToolUse)
                   DELIVER — 복사·압축 명령 직전 (질의에서 이미 넣었으면 생략)
  답 끝 검사       상투 문구 · 영어 답 (tail_gate.py, Stop)

카드는 턴마다 한 번만 넣는다. 이번 턴에 넣은 카드 목록은 state/<session>-turn.json 에 둔다
(harness_reminder 가 새 질의마다 덮어쓰고, action_cards 가 읽고 덧붙인다).
"""
import datetime
import json
import os
import re

LOG_DIR = os.environ.get("HARNESS_LOG_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "harness-logs")

CORE = (
    "[하네스 — 이번 턴]\n"
    "1) 주장 강도 = 증거 범위: '없다·전수·원인은·실행된다'엔 검색 범위·측정·대조군, 부족하면 '이 범위에서 확인됨/미확인'. "
    "grep 매치(L1.5 liveness)·에이전트 결과는 확인 전 사실 아님.\n"
    "2) 불변: 추측·비밀값 노출·범위 밖 금지, 인코딩·BOM·EOL 보존. 변경은 4-check→검증→보고.\n"
    "3) 목적만·결론부터 짧게, 도구는 대상 생태계부터, 요청 안 한 산출물·완료 신호 뒤 제안 금지. 설명·보고는 한국어."
)
NOTIFY = "[하네스 — 알림 턴] 보고는 한국어로 결론만 짧게. 서브에이전트·워크플로 결과는 원문 확인 전 '미검증'."
DELIVER = (
    "[하네스 — 전달] '복사/전달/넣어/보내/맞추기' 산출물은 그 목적(빌드·배포·검토)에 필요한 것만 담는다. "
    "'오늘 손댄 파일 전부'가 아니라 받는 쪽(빌드 PC·배포본·원본) 기준으로 대조해 빠진 것(dpk·dproj 등록 등)과 "
    "섞인 것(미배포 작업·되돌리기만 한 파일)을 먼저 가리고, 애매하면 목록과 근거를 보이고 묻는다."
)
EDIT = (
    "[하네스 — 수정 직전] 이번 턴 첫 변경이다. L4.6 4-check(호출 지점 grep · 외부 API 시그니처 · 플랫폼 quirk · "
    "기존 동작 보존)를 마쳤는지 확인하고 인코딩·BOM·EOL 을 보존한다(cp949 Delphi 는 Python 절차). "
    "변경 뒤 V1 구문·V3 타입·V4 시험, 끝나면 Phase6 보고(TL;DR + 변경 파일·리스크·게이트·선택 이유·미해결·롤백 좌표)."
)

# 사람이 친 질의가 아닌 턴(백그라운드 알림·다른 세션 보고·CI 감시)
NOTIFY_RE = re.compile(r"^\s*(\[SYSTEM NOTIFICATION[^\]]*\]\s*)?<(task-notification|side-sessions-event|ci-monitor-event)\b",
                       re.I)
ASK_DELIVER_RE = re.compile(r"복사|전달|넣어|보내|옮겨|맞추|zip|압축|배포", re.I)


def is_notify(prompt):
    return bool(NOTIFY_RE.search(prompt or ""))


def _turn_path(session, agent_id=None):
    key = "%s-%s-turn" % (session or "none", agent_id) if agent_id else "%s-turn" % (session or "none")
    return os.path.join(LOG_DIR, "state", re.sub(r"[^\w-]", "_", key) + ".json")


def new_turn(session, cards):
    os.makedirs(os.path.join(LOG_DIR, "state"), exist_ok=True)
    with open(_turn_path(session), "w", encoding="utf-8") as f:
        json.dump({"ts": datetime.datetime.now().isoformat(timespec="seconds"), "cards": list(cards)}, f)


def take(session, agent_id, card):
    """이번 턴(서브에이전트는 그 에이전트 전체)에 card 를 아직 안 넣었으면 기록하고 True."""
    p = _turn_path(session, agent_id)
    try:
        st = json.load(open(p, encoding="utf-8"))
    except Exception:
        st = {"ts": None, "cards": []}
    if card in st.get("cards", []):
        return False
    st.setdefault("cards", []).append(card)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(st, f)
    return True


def log_event(ev, **kw):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        rec = dict(ts=datetime.datetime.now().astimezone().isoformat(timespec="seconds"), ev=ev, **kw)
        with open(os.path.join(LOG_DIR, "events-%s.jsonl" % datetime.date.today().strftime("%Y%m")), "ab") as f:
            f.write((json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
    except Exception:
        pass
