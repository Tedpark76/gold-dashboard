"""순금·은 시세 수집 (살 때, 팔 때).

수집 위치: https://msi-lsh.tail30ec9f.ts.net/gold-data
응답이 JSON이면 키 이름에서 순금·은, 살 때·팔 때를 찾아 읽고(키 이름이 조금 달라도 읽습니다),
JSON이 아니면 예전처럼 '오늘의 시세' 화면(HTML) 글자에서 읽습니다.
읽은 가격과 변동 금액은 site/data/domestic.json에 저장합니다.
"""
from __future__ import annotations

import datetime as dt
import html as htmlmod
import json
import pathlib
import re
import urllib.request

URL = "https://msi-lsh.tail30ec9f.ts.net/gold-data"
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}
PRICE_FIELDS = ("gold_buy", "gold_sell", "silver_buy", "silver_sell")
# 가격 범위 점검 (원/돈). 벗어나면 잘못 읽은 것으로 보고 버린다.
SANE = {"gold": (100_000, 5_000_000), "silver": (1_000, 200_000)}

ROW = r"{label}[^0-9]*?([\d,]+)\s*원\s*([\d,]+)\s*([\d,]+)\s*원\s*([\d,]+)"
UP = re.compile(r"(?<![a-z])(?:up|plus|rise|increase)(?![a-z])|▲|상승", re.I)
DOWN = re.compile(r"(?<![a-z])(?:down|minus|fall|decrease)(?![a-z])|▼|하락", re.I)


def _text(raw: str) -> str:
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = htmlmod.unescape(s)
    return re.sub(r"\s+", " ", s)


def _num(s: str) -> int:
    return int(s.replace(",", ""))


def _hint(window: str) -> int:
    """변동 숫자 앞쪽 HTML(클래스 이름, 화살표)에서 방향을 추정한다. +1, -1, 0(모름)."""
    up, down = bool(UP.search(window)), bool(DOWN.search(window))
    if up and not down:
        return 1
    if down and not up:
        return -1
    return 0


def _hints(raw: str, label: str, tokens: list) -> list:
    """[살 때, 살 때 변동, 팔 때, 팔 때 변동] 순서의 방향 추정값 두 개를 돌려준다."""
    base = raw.find("오늘의 시세")
    start = raw.find(label, max(base, 0))
    pos = start if start >= 0 else 0
    out = []
    for i, tok in enumerate(tokens):
        j = raw.find(tok, pos)
        if j < 0:
            if i % 2 == 1:
                out.append(0)
            continue
        if i % 2 == 1:
            out.append(_hint(raw[pos:j]))
        pos = j + len(tok)
    while len(out) < 2:
        out.append(0)
    return out


def parse(raw: str) -> dict:
    """페이지 HTML에서 순금·은 가격과 변동을 읽는다."""
    text = _text(raw)
    start = text.find("오늘의 시세")
    seg = text[start:start + 2500] if start >= 0 else text
    gm = re.search(ROW.format(label=r"순금\s*시세"), seg)
    cut = seg.find("백금")
    sm = re.search(ROW.format(label=r"은\s*시세"), seg[cut:] if cut >= 0 else seg)
    if not gm or not sm:
        raise ValueError("오늘의 시세 영역에서 순금·은 가격을 찾지 못했습니다")
    out = {}
    for metal, m, label in (("gold", gm, "순금"), ("silver", sm, "은")):
        buy, buy_c, sell, sell_c = m.groups()
        lo, hi = SANE[metal]
        if not (lo <= _num(buy) <= hi and lo <= _num(sell) <= hi):
            raise ValueError(f"{metal} 가격 범위가 이상합니다: {buy}, {sell}")
        h_buy, h_sell = _hints(raw, label, [buy, buy_c, sell, sell_c])
        out[f"{metal}_buy"] = _num(buy)
        out[f"{metal}_sell"] = _num(sell)
        out[f"{metal}_buy_abs"] = _num(buy_c)
        out[f"{metal}_sell_abs"] = _num(sell_c)
        out[f"{metal}_buy_hint"] = h_buy
        out[f"{metal}_sell_hint"] = h_sell
    return out


# ---------- JSON 응답 읽기 ----------
METAL_KEYS = {
    "gold": ("gold", "순금", "au", "금"),
    "silver": ("silver", "은", "ag"),
}
SIDE_KEYS = {"buy": ("buy", "살때", "살", "구매", "customer_buy"), "sell": ("sell", "팔때", "팔", "판매")}
CHG_KEYS = ("chg", "change", "diff", "delta", "변동", "등락", "증감")


def _to_num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(round(v))
    if isinstance(v, str):
        m = re.fullmatch(r"\s*([+\-−▲▼]?)\s*([\d,]+(?:\.\d+)?)\s*원?\s*", v)
        if m:
            n = int(round(float(m.group(2).replace(",", ""))))
            return -n if m.group(1) in ("-", "−", "▼") else n
    return None


def _flatten(obj, path=()):
    """JSON을 (경로 글자들, 값) 목록으로 펼친다. 목록 안의 {name: '순금', ...}는 name을 경로에 넣는다."""
    out = []
    if isinstance(obj, dict):
        label = ""
        for nk in ("name", "label", "item", "type", "metal", "품목", "이름", "종목"):
            if isinstance(obj.get(nk), str):
                label = obj[nk]
                break
        for k, v in obj.items():
            out += _flatten(v, path + ((label,) if label and not path[-1:] == (label,) else ()) + (str(k),))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += _flatten(v, path + (str(i),))
    else:
        out.append((path, obj))
    return out


def _has(tokens: str, keys) -> bool:
    t = tokens.lower().replace(" ", "")
    return any(k in t for k in keys)


def parse_gold_data(data) -> dict | None:
    """새 주소의 응답 모양: {"prices": {"순금": [살 때, 팔 때], "은": [...]}, "changes": {"순금": [변동, 변동], ...}}"""
    if not isinstance(data, dict) or not isinstance(data.get("prices"), dict):
        return None
    if data.get("collection_ok") is False:
        raise ValueError("시세 제공 쪽에서 수집 실패(collection_ok=false)로 알려왔습니다")
    prices, changes = data["prices"], data.get("changes") or {}
    out = {}
    for metal, name in (("gold", "순금"), ("silver", "은")):
        pair = prices.get(name)
        if not (isinstance(pair, list) and len(pair) >= 2):
            raise ValueError(f"prices에 {name} [살 때, 팔 때]가 없습니다")
        chg = changes.get(name) if isinstance(changes.get(name), list) else [None, None]
        lo, hi = SANE[metal]
        for k, side in enumerate(("buy", "sell")):
            v = _to_num(pair[k])
            if v is None or not lo <= v <= hi:
                raise ValueError(f"{name} {side} 가격 값이 이상합니다: {pair[k]}")
            c = _to_num(chg[k]) if k < len(chg) else None
            key = f"{metal}_{side}"
            out[key] = v
            out[key + "_abs"] = abs(c) if c else 0
            out[key + "_hint"] = (1 if c > 0 else -1) if c else 0
            out[key + "_given"] = c is not None      # 제공처가 전일 대비 변동을 직접 알려 줌
    return out


def parse_json(data) -> dict:
    """JSON에서 gold_buy, gold_sell, silver_buy, silver_sell(과 변동)을 찾는다."""
    fixed = parse_gold_data(data)
    if fixed:
        return fixed
    leaves = [(" ".join(p), v) for p, v in _flatten(data)]
    out = {}
    for metal in ("gold", "silver"):
        for side in ("buy", "sell"):
            hit = None
            for text, v in leaves:
                n = _to_num(v)
                if n is None or _has(text, CHG_KEYS):
                    continue
                other = "silver" if metal == "gold" else "gold"
                if not _has(text, METAL_KEYS[metal]) or _has(text, ("platinum", "백금")):
                    continue
                if metal == "gold" and _has(text, METAL_KEYS["silver"]) and not _has(text, ("gold", "순금")):
                    continue
                if not _has(text, SIDE_KEYS[side]):
                    continue
                if side == "buy" and _has(text, SIDE_KEYS["sell"]):
                    continue
                if side == "sell" and _has(text, SIDE_KEYS["buy"]):
                    continue
                hit = (text, n)
                break
            if not hit:
                raise ValueError(f"JSON에서 {metal} {side} 가격을 찾지 못했습니다 (키: {[t for t, _ in leaves][:12]})")
            lo, hi = SANE[metal]
            if not lo <= hit[1] <= hi:
                raise ValueError(f"{metal} 가격 범위가 이상합니다: {hit[1]}")
            key = f"{metal}_{side}"
            out[key] = hit[1]
            # 같은 경로의 변동 값 찾기
            chg = None
            for text, v in leaves:
                n = _to_num(v)
                if n is None or not _has(text, CHG_KEYS):
                    continue
                if _has(text, METAL_KEYS[metal]) and _has(text, SIDE_KEYS[side]) \
                        and not (side == "buy" and _has(text, SIDE_KEYS["sell"])) \
                        and not (side == "sell" and _has(text, SIDE_KEYS["buy"])):
                    if not (metal == "gold" and _has(text, METAL_KEYS["silver"]) and not _has(text, ("gold", "순금"))):
                        chg = n
                        break
            out[key + "_abs"] = abs(chg) if chg is not None else 0
            out[key + "_hint"] = (1 if chg > 0 else -1) if chg else 0
    return out


def round_gold(cur: dict) -> dict:
    """순금 살 때는 1,000원 미만 올림, 팔 때는 1,000원 미만 내림 (은은 그대로)."""
    if "gold_buy" in cur:
        cur["gold_buy"] = -(-int(cur["gold_buy"]) // 1000) * 1000
    if "gold_sell" in cur:
        cur["gold_sell"] = int(cur["gold_sell"]) // 1000 * 1000
    return cur


def parse_any(raw: str) -> dict:
    """JSON이면 JSON으로, 아니면 HTML로 읽는다. 실패하면 응답 앞부분을 로그에 남긴다."""
    body = raw.lstrip()
    if body[:1] in ("{", "["):
        try:
            return parse_json(json.loads(body))
        except Exception as e:
            print("응답 앞부분:", body[:300].replace("\n", " "))
            raise e
    try:
        return parse(raw)
    except Exception as e:
        print("응답 앞부분:", body[:300].replace("\n", " "))
        raise e


def signed_change(price: int, prev_price, mag: int, hint: int):
    """전일 대비 변동 금액(부호 포함). 방향을 알 수 없으면 None."""
    delta = None if prev_price is None else price - prev_price
    if delta not in (None, 0):
        return delta                       # 직전 기록과 비교한 값이 가장 확실하다
    if hint:
        return hint * mag
    return 0 if delta == 0 and mag == 0 else (None if mag else 0)


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")


def update(data_dir, now: dt.datetime, get=None) -> dict:
    """site/data/domestic.json을 갱신한다. 실패하면 이전 값을 그대로 둔다."""
    path = pathlib.Path(data_dir) / "domestic.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    try:
        cur = round_gold(parse_any((get or _get)(URL)))
    except Exception as e:
        print("국내 시세 수집 실패:", e)
        return old
    today = now.date().isoformat()
    if old.get("date") == today:
        prev = old.get("prev") or {}
    elif all(f in old for f in PRICE_FIELDS):
        prev = {f: old[f] for f in PRICE_FIELDS}
        prev["date"] = old.get("date")
    else:
        prev = {}
    out = {f: cur[f] for f in PRICE_FIELDS}
    for f in PRICE_FIELDS:
        mag, hint = cur[f + "_abs"], cur[f + "_hint"]
        if cur.get(f + "_given"):
            out[f + "_chg"] = hint * mag            # 제공처 값이 홈페이지 표시와 같으므로 그대로 쓴다
        else:
            out[f + "_chg"] = signed_change(cur[f], prev.get(f), mag, hint)
        out[f + "_abs"] = cur[f + "_abs"]
    out.update({
        "date": today,
        "updated_at": now.isoformat(timespec="minutes"),
        "source": URL,
        "prev": prev,
    })
    unknown = [f for f in PRICE_FIELDS if out[f + "_chg"] is None]
    if unknown:
        print("국내 시세 변동 방향을 알 수 없어 금액만 표시합니다:", ", ".join(unknown))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out
