"""문장 끝을 '~했습니다', '~합니다', '~됩니다', '~있습니다'처럼 마무리하는 보조 도구.

모델에게 '~습니다' 체로 쓰라고 시키지만, 가끔 '~했어요' 체가 섞여 나올 수 있어
저장하기 전에 한 번 더 바꿉니다. 문장 끝(마침표·느낌표·줄 끝 바로 앞)의 흔한 어미만 바꾸고,
질문('~요?')과 문장 가운데 어미는 건드리지 않습니다.
"""
from __future__ import annotations

import re

_BASE, _JONG = 0xAC00, 28
END = r"(?=[.!…]|[”’\"')\]]|\s*$)"


def _split(ch: str):
    n = ord(ch) - _BASE
    return n // 588, (n % 588) // 28, n % 28          # 초성, 중성, 종성


def _join(a: int, b: int, c: int) -> str:
    return chr(_BASE + a * 588 + b * 28 + c)


def _is_syl(ch: str) -> bool:
    return "\uac00" <= ch <= "\ud7a3"


def _past_or_state(m):
    """X + (어|아|여) + 요: X의 받침에 따라 '습니다' / 'ㅂ니다'로."""
    x = m.group(1)
    if not _is_syl(x):
        return m.group(0)
    a, b, c = _split(x)
    if c == 0:
        return m.group(0)                              # 받침 없는 줄임 형태는 건드리지 않는다
    if c == 8:                                         # ㄹ 받침: 줄어요 → 줍니다, 늘어요 → 늡니다
        return _join(a, b, 17) + "니다"
    return x + "습니다"


def _b_irregular(m):                                   # 어려워요 → 어렵습니다
    x = m.group(1)
    if not _is_syl(x):
        return m.group(0)
    a, b, c = _split(x)
    if c != 0:
        return m.group(0)
    return _join(a, b, 17) + "습니다"                    # 17 = ㅂ 받침


def _reu(m):                                           # 올라요 → 오릅니다, 달라요 → 다릅니다
    x = m.group(1)
    if not _is_syl(x):
        return m.group(0)
    a, b, c = _split(x)
    if c != 8:
        return m.group(0)
    return _join(a, b, 0) + "릅니다"


_RULES = [
    (re.compile(r"아니에요" + END), "아닙니다"),
    (re.compile(r"(?:이라서요|라서요)" + END), "이기 때문입니다"),
    (re.compile(r"해서요" + END), "하기 때문입니다"),
    (re.compile(r"거예요" + END), "것입니다"),
    (re.compile(r"(?:이에요|예요)" + END), "입니다"),
    (re.compile(r"([가-힣])[어아여]요" + END), _past_or_state),
    (re.compile(r"([가-힣])워요" + END), _b_irregular),
    (re.compile(r"해요" + END), "합니다"),
    (re.compile(r"(?:돼요|되어요)" + END), "됩니다"),
    (re.compile(r"져요" + END), "집니다"),
    (re.compile(r"려요" + END), "립니다"),
    (re.compile(r"([가-힣])[라러]요" + END), _reu),
    (re.compile(r"봐요" + END), "봅니다"),
    (re.compile(r"줘요" + END), "줍니다"),
    (re.compile(r"(?<![도고])와요" + END), "옵니다"),
    (re.compile(r"나요(?=[.!…]|\s*$)"), "납니다"),
    (re.compile(r"가요(?=[.!…]|\s*$)"), "갑니다"),
    (re.compile(r"세요" + END), "십시오"),
]


def formalize(text):
    """문자열이면 문장 끝을 '~습니다' 체로 바꿔 돌려준다. 다른 형태는 그대로 둔다."""
    if not isinstance(text, str) or "요" not in text:
        return text
    out = text
    for pat, rep in _RULES:
        out = pat.sub(rep, out)
    return out


def formalize_tree(x):
    """딕셔너리·리스트 안의 모든 문자열에 formalize를 적용한다."""
    if isinstance(x, str):
        return formalize(x)
    if isinstance(x, list):
        return [formalize_tree(i) for i in x]
    if isinstance(x, dict):
        return {k: formalize_tree(v) for k, v in x.items()}
    return x
