# -*- coding: utf-8 -*-
"""Stop 훅 — 답 끝 상투 문구 검사 (2026-12-21, 사용자 지시 "대답할 때 훅으로 잡아라").

사고: D:\\X(git 아님) 소스를 고친 보고 끝에 "커밋은 하지 않았습니다", "백그라운드 작업은 모두 끝났습니다" 를
습관으로 붙였다 → 사용자 "뭘 커밋을 안 했다는 거지? / 쓸데없는 말을 왜 했어?".

트리거: 최종 답(last_assistant_message)에
  ① 커밋 안 함 문구 — 이번 턴에 git 명령을 쓰지 않았고 사용자 질문에도 커밋·git·push 가 없을 때
  ② 백그라운드 정리 보고(0개·모두 끝·정리함) — 사용자 질문에 백그라운드가 없을 때
  ③ 영어 답 (2026-12-21 층 구조, 안내 6번 강제) — 코드·인라인 코드·경로·URL·인용을 뺀 글자가 40자 이상이고
     한글 비율 5% 미만. 지난 답 2,520개 재생: 걸린 32개 모두 실제 영어 답, 바로 위 구간은 파일명 표가 든 한국어 답(15%).
     'You've hit your limit' 같은 앱 합성 메시지는 제외.
측정: harness-logs/events-YYYYMM.jsonl 에 ev=TailGate, flagged·english.
위반 시: 턴당 1회(stop_hook_active) 되돌려 ①② 는 한 줄 정정, ③ 은 한국어로 다시 쓰게 한다.
코드 블록·인용(>) 줄·따옴표 안 문구는 보지 않는다. 오류가 나도 응답을 막지 않는다(fail-open, tail-errors.log).
"""
import datetime
import json
import os
import re
import sys

LOG_DIR = os.environ.get("HARNESS_LOG_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "harness-logs")

COMMIT = re.compile(r"커밋(은|을|도|까지는)?\s*(하지\s*않|안\s*(했|함|하였|합니다))|커밋하지\s*않|커밋\s*없이")
BG = re.compile(r"백그라운드[^\n.。]{0,30}(0\s*개|모두\s*(끝|정리|종료)|다\s*(끝|정리|종료)|"
                r"남(은|아\s*있는)\s*(것|작업)?\s*(은|이)?\s*없|정리했|종료했|정리됐)")
ASK_COMMIT = re.compile(r"커밋|(?<![A-Za-z])(commit|git|push)(?![A-Za-z])|깃|푸시", re.I)   # digit·pushed 류 제외, git을 은 포함
ASK_BG = re.compile(r"백그라운드|background", re.I)
# 저장소를 다루는 git 명령만 센다(-c k=v·-C 경로 같은 앞 옵션 허용). 파일 비교용 'git diff --no-index' 는 제외.
GIT_CMD = re.compile(r"(?<![\w.-])git(?:\.exe)?(?:\s+(?:-[cC]\s+(?:\"[^\"]*\"|'[^']*'|\S+)|--?[\w-]+(?:=\S+)?))*\s+"
                     r"(commit|add|push|pull|fetch|status|log|show|stash|checkout|switch|branch|merge|rebase|reset|"
                     r"restore|tag|revert|cherry-pick|diff(?![^;&|\n]*--no-index))\b", re.I)
CODE_FENCE = re.compile(r"```.*?```", re.S)
META = re.compile(r"^\s*\S{0,3}\s*(문구|문장|표현|상투|줄은|줄을|말은|말이)")   # '…0개 문구는' 처럼 문구 자체를 설명하는 줄
QUOTED = re.compile(r'"[^"\n]*"|“[^”\n]*”|「[^」\n]*」|‘[^’\n]*’|`[^`\n]*`')   # 문구를 인용해 설명하는 줄은 제외
INLINE = re.compile(r"`[^`\n]*`")
URL = re.compile(r"https?://\S+")
PATH = re.compile(r"[A-Za-z]:[\\/][^\s,)]*|(?<!\w)[~.]?/[\w./~-]+|"
                  r"\b[\w.-]+\.(py|pas|dfm|json|md|xml|html|xlsx|log|zip|bpl|dll|exe|txt|jsonl)\b")
QUOTE_LINE = re.compile(r"^\s*>.*$", re.M)
SYNTHETIC = re.compile(r"^(You've hit your|API Error|Failed to authenticate|Prompt is too long|Request timed out|Credit balance)")
MIN_LETTERS, MIN_KO_RATIO = 40, 0.05


def visible_lines(text):
    text = CODE_FENCE.sub(" ", text or "")
    return [ln for ln in text.splitlines() if not ln.lstrip().startswith(">")]


def turn_context(transcript_path):
    """이번 턴의 사용자 질문과, 이번 턴에 쓴 git 명령이 있는지."""
    prompt, used_git = "", False
    if not transcript_path or not os.path.isfile(transcript_path):
        return prompt, used_git
    with open(transcript_path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 4 * 1024 * 1024))
        lines = f.read().decode("utf-8", errors="replace").splitlines()
    for ln in reversed(lines):
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        msg = d.get("message") or {}
        content = msg.get("content")
        if d.get("type") == "user":
            if isinstance(content, str):
                prompt = content
                break
            if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in content) \
                    and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                prompt = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
                break
        if d.get("type") == "assistant" and isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    cmd = (b.get("input") or {}).get("command") or ""
                    if isinstance(cmd, str) and GIT_CMD.search(cmd):
                        used_git = True
    return prompt, used_git


def hit(rx, s):
    """문구가 있고, 그 바로 뒤가 '문구/문장/표현' 같은 설명이 아닐 때만 참."""
    return any(not META.search(s[m.end():m.end() + 12]) for m in rx.finditer(s))


def korean_ratio(msg):
    """(한글 음절 수, 라틴 글자 수) — 코드 블록·인라인 코드·URL·경로·인용 줄 제외."""
    t = CODE_FENCE.sub(" ", msg or "")
    for rx in (QUOTE_LINE, INLINE, URL, PATH):
        t = rx.sub(" ", t)
    return len(re.findall("[\uac00-\ud7a3]", t)), len(re.findall("[A-Za-z]", t))


def is_english(msg):
    if SYNTHETIC.match((msg or "").strip()):
        return False
    h, l = korean_ratio(msg)
    return h + l >= MIN_LETTERS and h / (h + l) < MIN_KO_RATIO


def judge(msg, prompt, used_git):
    bad = []
    for ln in visible_lines(msg):
        s = QUOTED.sub(' ', ln).strip()
        if hit(COMMIT, s) and not used_git and not ASK_COMMIT.search(prompt):
            bad.append(s[:160])
        elif hit(BG, s) and not ASK_BG.search(prompt):
            bad.append(s[:160])
    return bad


def main():
    d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    msg = d.get("last_assistant_message") or ""
    prompt, used_git = turn_context(d.get("transcript_path"))
    bad = judge(msg, prompt, used_git)
    english = is_english(msg)
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(os.path.join(LOG_DIR, "events-%s.jsonl" % datetime.date.today().strftime("%Y%m")), "ab") as f:
        f.write((json.dumps({"ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "ev": "TailGate",
                             "session": d.get("session_id"), "agent_id": d.get("agent_id"),
                             "stop_hook_active": d.get("stop_hook_active"), "used_git": used_git,
                             "flagged": len(bad), "english": english}, ensure_ascii=False) + "\n").encode("utf-8"))
    if d.get("stop_hook_active") or d.get("agent_id"):
        return
    if english:
        reason = ("[답 끝 검사] 직전 답이 영어로 쓰였다(설명·보고·진행 안내는 항상 한국어). 같은 내용을 한국어로 다시 써라 "
                  "— 코드·명령·식별자·인용 원문은 그대로, 사과·설명 없이."
                  + ("\n다시 쓸 때 다음 상투 문구는 빼라:\n- " + "\n- ".join(bad[:3]) if bad else ""))
    elif bad:
        reason = ("[답 끝 검사] 직전 답에 이번 작업과 상관없는 상투 문구가 있다(커밋 여부는 git 을 다룬 턴만, "
                  "백그라운드 보고는 의도적 장기 실행이 남을 때만):\n- " + "\n- ".join(bad[:3]) +
                  "\n사용자에게 한 줄만 써라: '정정: 앞 답의 「…」 문장은 이번 작업에 해당 없는 말이라 지웁니다.' "
                  "(사과·설명·다른 내용 덧붙이지 말 것)")
    else:
        return
    sys.stdout.write(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(os.path.join(LOG_DIR, "tail-errors.log"), "a", encoding="utf-8") as f:
                f.write("%s %r\n" % (datetime.datetime.now().isoformat(timespec="seconds"), e))
        except Exception:
            pass
    sys.exit(0)
