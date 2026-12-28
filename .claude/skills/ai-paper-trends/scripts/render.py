#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
render.py — 분석 JSON → 예쁜 HTML 리포트 (템플릿 주입)

주차별 weeks/*.json(Claude가 분석 채움) + index.json(정량 롤업)을 읽어
report.html / monthly.html / yearly.html / master_index.html / paper_card.html 템플릿에 주입한다.
조건부 렌더(빈 링크·미수행 심층 생략), 순수 CSS/SVG 시각화, 인덱스 멱등 재생성.

사용:
  py render.py --root "C:\\...\\논문정리" --week 2026-W25   # 주간 렌더 + 인덱스 재생성
  py render.py --root "C:\\...\\논문정리"                    # 인덱스만 재생성
"""
import argparse
import datetime
import glob
import html
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL_DIR = os.path.join(SKILL_DIR, "templates")
LEFTOVER = re.compile(r"\{\{[A-Z_]+\}\}")


# ----------------------------- 유틸 -----------------------------
def esc(s):
    return html.escape(str(s if s is not None else ""))


def paras(s):
    """빈 줄로 구분된 긴 글(method_detail 등)을 <p> 여러 개로 나눈다."""
    chunks = [c.strip() for c in re.split(r"\n\s*\n", str(s or "")) if c.strip()]
    return "".join(f"<p>{esc(c)}</p>" for c in chunks)


def short(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "0"
    if n >= 1000:
        return f"{n/1000:.1f}k".replace(".0k", "k")
    return str(n)


def load_tpl(name):
    with open(os.path.join(TPL_DIR, name), encoding="utf-8") as f:
        return f.read()


def fill(tpl, mapping):
    for k, v in mapping.items():
        tpl = tpl.replace("{{" + k + "}}", v if v is not None else "")
    return LEFTOVER.sub("", tpl)  # 미사용 토큰 제거


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_all_weeks(root):
    weeks = []
    for p in sorted(glob.glob(os.path.join(root, "_data", "weeks", "*.json"))):
        if p.endswith(".raw.json"):
            continue
        weeks.append(load_json(p))
    weeks.sort(key=lambda w: w.get("week_id", ""))
    return weeks


def cat_label_map(taxonomy):
    m = {}
    for c in (taxonomy.get("primary_categories") or []):
        m[c["key"]] = c.get("label_ko", c["key"])
    return m


def now_str():
    return datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")


def first_sentence(text):
    t = (text or "").replace("\n", " ").strip()
    if not t:
        return ""
    for sep in ["다. ", ". ", "다.", "."]:
        idx = t.find(sep)
        if 0 < idx < 160:
            return t[:idx + (1 if sep.strip() == "." else 2)].strip()
    return t[:140].strip()


def paper_tags(paper):
    cls = paper.get("classify") or {}
    if cls.get("topic_tags"):
        return cls["topic_tags"]
    return [k.strip().lower().replace(" ", "-") for k in (paper.get("raw", {}).get("ai_keywords") or [])]


# ----------------------------- 카드 -----------------------------
def build_card(paper, idx, cat_labels, streak=1):
    raw = paper.get("raw", {})
    t1 = paper.get("tier1") or {}
    t2 = paper.get("tier2")
    learn = paper.get("learning") or {}
    cls = paper.get("classify") or {}

    pid = paper.get("id", "")
    hf_url = next((l["url"] for l in paper.get("links", []) if l.get("rank") == 1),
                  f"https://huggingface.co/papers/{pid}")

    # 카테고리 라벨
    cat = ""
    if cls.get("primary_category") and cls["primary_category"] != "(미분류)":
        cat = cat_labels.get(cls["primary_category"], cls["primary_category"])

    # 저자
    authors = paper.get("authors") or []
    if authors:
        head = ", ".join(authors[:3])
        authors_str = head + (f" 외 {len(authors)-3}명" if len(authors) > 3 else "")
    else:
        authors_str = "저자 정보 없음"
    if paper.get("published_at"):
        pub = str(paper["published_at"])[:10]
    else:
        pub = ""

    # 배지
    badges = [f'<span class="badge badge--up">▲ {short(raw.get("upvotes"))}</span>',
              f'<span class="badge badge--cm">💬 {raw.get("num_comments", 0)}</span>']
    has_github_link = any(
        "github.com" in str(link.get("url", "")).lower()
        for link in (paper.get("links") or [])
    )
    if raw.get("github_stars") and has_github_link:
        badges.append(f'<span class="badge badge--star">★ {short(raw["github_stars"])}</span>')
    if streak and streak >= 2:
        badges.insert(0, f'<span class="badge badge--streak">🔁 {streak}주 연속</span>')
    badges_html = "".join(badges)

    # 키워드 칩
    chips = paper_tags(paper)[:6]
    chips_html = "".join(f'<span class="chip">{esc(c)}</span>' for c in chips)

    # 한 줄 요약
    one = t1.get("one_liner") or first_sentence(raw.get("ai_summary") or raw.get("summary")) or esc(paper.get("title"))
    oneliner = esc(one)

    # 본문
    if t1.get("problem") or t1.get("approach"):
        body_parts = []
        if t1.get("problem"):
            body_parts.append(f'<p>{esc(t1["problem"])}</p>')
        if t1.get("approach"):
            body_parts.append(f'<p>{esc(t1["approach"])}</p>')
        body_html = "".join(body_parts)
    else:
        fallback = raw.get("ai_summary") or (raw.get("summary") or "")[:400]
        body_html = f'<p>{esc(first_sentence_or_full(fallback))}</p>'

    # 기여
    contrib_html = ""
    if t1.get("contributions"):
        lis = "".join(f"<li>{esc(c)}</li>" for c in t1["contributions"])
        contrib_html = f'<ul class="pc-contrib">{lis}</ul>'

    # 메타
    meta_bits = []
    if t1.get("difficulty"):
        meta_bits.append(f'<span class="pc-diff">{esc(t1["difficulty"])}</span>')
    if t1.get("recommended_reader"):
        meta_bits.append(f'<span>{esc(t1["recommended_reader"])}</span>')
    if pub:
        meta_bits.append(f'<span>📅 {esc(pub)}</span>')
    if pid:
        meta_bits.append(f'<span>arXiv:{esc(pid)}</span>')
    meta_html = " · ".join(meta_bits)

    # 핵심 용어
    terms_html = ""
    if learn.get("key_terms"):
        terms_html = "".join(
            f'<span class="term"><b>{esc(kt.get("term"))}</b> {esc(kt.get("gloss"))}</span>'
            for kt in learn["key_terms"]
        )

    # 링크 버튼 (null은 fetch가 이미 제외)
    btns = []
    for l in sorted(paper.get("links", []), key=lambda x: x.get("rank", 99)):
        cls_b = "btn"
        if l.get("rank") == 1:
            cls_b = "btn btn--primary"
        elif "코드" in l.get("label", "") or "GitHub" in l.get("label", ""):
            cls_b = "btn btn--code"
        btns.append(f'<a class="{cls_b}" href="{esc(l["url"])}" target="_blank" rel="noopener">{esc(l["label"])}</a>')
    links_html = "".join(btns)

    # 회상 퀴즈
    quiz_html = ""
    rq = learn.get("recall_quiz") or {}
    if rq.get("question"):
        quiz_html = (
            '<div class="quiz">'
            f'<p class="quiz__q"><b>RECALL ↺</b> {esc(rq["question"])}</p>'
            f'<details><summary>정답 보기</summary><p class="quiz__a">{esc(rq.get("answer"))}</p></details>'
            '</div>'
        )

    # 심층 분석 (tier2 있을 때만)
    deep_html = ""
    deepbadge = ""
    if t2:
        deepbadge = '<span class="deep-badge">🔬 심층</span>'
        deep_html = build_deep(t2)

    return fill(load_tpl("paper_card.html"), {
        "STAGGER": str(idx),
        "TAGS": esc(" ".join((t1.get("field_tags") or []) + chips)).lower(),
        "RANK": str(paper.get("rank", idx)),
        "CAT": esc(cat),
        "URL_HF": esc(hf_url),
        "TITLE": esc(paper.get("title")),
        "DEEPBADGE": deepbadge,
        "AUTHORS": esc(authors_str),
        "BADGES": badges_html,
        "CHIPS": chips_html,
        "ONELINER": oneliner,
        "BODY": body_html,
        "CONTRIB": contrib_html,
        "META": meta_html,
        "TERMS": terms_html,
        "LINKS": links_html,
        "QUIZ": quiz_html,
        "DEEP": deep_html,
    })


def first_sentence_or_full(text):
    t = (text or "").replace("\n", " ").strip()
    return t


def related_item(arrow, x):
    """연결 연구 한 줄. 심층 분석마다 키 이름이 달라(name/title, relation/why/note/status) 모두 받는다."""
    label = x.get("name") or x.get("title") or ""
    ref = x.get("id") or x.get("arxiv_id") or x.get("arxiv") or x.get("ref") or ""
    if label and ref:
        label = f"{label} ({ref})"
    reason = x.get("relation") or x.get("why") or x.get("note") or x.get("status") or ""
    head = f"{arrow} {esc(label)}: " if label else f"{arrow} "
    return f"<li>{head}{esc(reason)}</li>"


def build_deep(t2):
    parts = ['<details class="deep"><summary><span class="caret">▸</span> 🔬 심층 분석 보기</summary><div class="deep__body">']
    if t2.get("method_detail"):
        parts.append(f'<h4>방법 상세</h4>{paras(t2["method_detail"])}')
    if t2.get("experiment_setup"):
        lis = "".join(f"<li>{esc(x)}</li>" for x in t2["experiment_setup"])
        parts.append(f'<h4>실험 셋업</h4><ul>{lis}</ul>')
    if t2.get("datasets"):
        ds = "".join(
            f'<li>{esc(d.get("name",""))}'
            + (f' — {esc(d.get("scale",""))}' if d.get("scale") else "")
            + (f' ({esc(d.get("domain",""))})' if d.get("domain") else "")
            + "</li>"
            for d in t2["datasets"]
        )
        parts.append(f'<h4>데이터셋</h4><ul>{ds}</ul>')
    lim = t2.get("limitations") or {}
    if lim.get("by_authors") or lim.get("by_claude"):
        lis = ""
        for x in (lim.get("by_authors") or []):
            lis += f"<li>{esc(x)} <small>(저자 인정)</small></li>"
        for x in (lim.get("by_claude") or []):
            lis += f"<li>{esc(x)} <small>(추가 의문)</small></li>"
        parts.append(f'<h4>한계 · 비판</h4><ul>{lis}</ul>')
    rp = t2.get("reproducibility") or {}
    if rp:
        cells = []
        for label, key in [("코드", "code"), ("가중치", "weights"), ("데이터", "data"), ("라이선스", "license")]:
            if rp.get(key):
                cells.append(f'<span>{label} <b>{esc(rp[key])}</b></span>')
        note = f'<p>{esc(rp["note"])}</p>' if rp.get("note") else ""
        if cells:
            parts.append(f'<h4>재현 가능성</h4><div class="repro">{"".join(cells)}</div>{note}')
    if t2.get("my_learning_points"):
        lis = "".join(f"<li>{esc(x)}</li>" for x in t2["my_learning_points"])
        parts.append(f'<h4>📌 내 학습 포인트</h4><ul>{lis}</ul>')
    rw = t2.get("related_work") or {}
    if rw.get("prior") or rw.get("followup"):
        lis = ""
        for x in (rw.get("prior") or []):
            lis += related_item("←", x)
        for x in (rw.get("followup") or []):
            lis += related_item("→", x)
        parts.append(f'<h4>연결 연구</h4><ul>{lis}</ul>')
    if t2.get("claude_note"):
        parts.append(f'<h4>Claude 종합 코멘트</h4>{paras(t2["claude_note"])}')
    parts.append("</div></details>")
    return "".join(parts)


# ----------------------------- 시각화 -----------------------------
def build_kwbar(tag_counts, title="이번 주 키워드 빈도"):
    if not tag_counts:
        return ""
    rows = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    vmax = max(v for _, v in rows) or 1
    out = [f'<h4>{esc(title)}</h4>']
    for i, (t, v) in enumerate(rows):
        pct = round(v / vmax * 100)
        out.append(
            f'<div class="kwbar__row"><span title="{esc(t)}">{esc(t)}</span>'
            f'<div class="kwbar__track"><i style="--v:{pct}%;--d:{0.15+i*0.08:.2f}s"></i></div>'
            f'<b>{v}</b></div>'
        )
    return "".join(out)


def build_sparkline(points, label="주차별 관심도(업보트) 추이"):
    """points: [(wid, value), ...] 오름차순"""
    if len(points) < 2:
        return ('<h4 style="margin-top:1.4rem">' + esc(label) + '</h4>'
                '<p style="font-size:.75rem;color:var(--text-faint);font-family:var(--font-mono)">'
                '데이터 축적 중 — 2주 이상부터 추이가 표시됩니다.</p>')
    W, H, px, py = 300, 90, 14, 14
    vals = [v for _, v in points]
    vmax, vmin = max(vals), min(vals)
    span = (vmax - vmin) or 1
    n = len(points)
    coords = []
    for i, (_, v) in enumerate(points):
        x = px + i * (W - 2 * px) / (n - 1)
        y = (H - py) - (v - vmin) / span * (H - 2 * py)
        coords.append((x, y))
    line_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area = f'M {coords[0][0]:.1f},{H-py} ' + " ".join(f"L {x:.1f},{y:.1f}" for x, y in coords) + f' L {coords[-1][0]:.1f},{H-py} Z'
    dots = "".join(f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="2.6"/>' for x, y in coords)
    labels = ""
    step = max(1, -(-(n - 1) // 7))  # 주차가 늘어도 라벨이 겹치지 않게 최대 8개만
    for i, (wid, _) in enumerate(points):
        if i != n - 1 and (i % step or n - 1 - i < step):
            continue
        wk = wid.split("-W")[-1] if "-W" in wid else wid
        anchor = "start" if i == 0 else ("end" if i == n - 1 else "middle")
        labels += f'<text x="{coords[i][0]:.1f}" y="{H-2}" text-anchor="{anchor}">W{esc(wk)}</text>'
    return (
        f'<h4 style="margin-top:1.4rem">{esc(label)}</h4>'
        f'<svg class="trend-svg" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(label)}">'
        '<defs>'
        '<linearGradient id="auroraStroke" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#3DDC97"/><stop offset="1" stop-color="#2BB6C9"/></linearGradient>'
        '<linearGradient id="auroraFill" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#3DDC97"/><stop offset="1" stop-color="#3DDC97" stop-opacity="0"/></linearGradient>'
        '</defs>'
        f'<path class="area" d="{area}"/><polyline class="line" points="{line_pts}"/>{dots}{labels}'
        '</svg>'
    )


def build_insight(week, index_data):
    ws = week.get("week_summary") or {}
    # 좌: 서술형 인사이트
    notes = []
    if ws.get("narrative_ko"):
        notes.append(f'<div class="insight__note"><h3>📋 이번 주 요약</h3><p>{esc(ws["narrative_ko"])}</p></div>')
    if ws.get("recent_trend_ko"):
        notes.append(f'<div class="insight__note"><h3>🌊 최근 동향</h3><p>{esc(ws["recent_trend_ko"])}</p></div>')
    if ws.get("emerging_keywords"):
        chips = "".join(f'<span class="chip">{esc(k)}</span>' for k in ws["emerging_keywords"])
        notes.append(f'<div class="insight__note"><h3>✨ 새로 부상 <span class="tag tag--emerging">EMERGING</span></h3><div class="chip-row" style="margin-top:.5rem">{chips}</div></div>')
    if not notes:
        notes.append('<div class="insight__note"><p style="color:var(--text-faint)">동향 분석이 아직 작성되지 않았습니다.</p></div>')

    # 우: 이번 주 키워드 빈도 + 누적 업보트 추이
    tag_counts = {}
    for p in (week.get("papers") or []):
        for t in set(paper_tags(p)):
            tag_counts[t] = tag_counts.get(t, 0) + 1
    kwbar = build_kwbar(tag_counts)

    spark = ""
    per_week = (index_data or {}).get("per_week") or {}
    # 리포트 주차 시점까지만(as-of) — 과거 주를 재렌더해도 미래 주차가 섞이지 않게
    cutoff = week.get("week_id") or max(per_week, default="")
    if per_week:
        pts = [(w, per_week[w].get("total_upvotes", 0)) for w in sorted(per_week) if w <= cutoff]
        spark = build_sparkline(pts)

    return (
        '<div class="insight"><div class="insight__grid">'
        f'<div>{"".join(notes)}</div>'
        f'<aside class="kwbar">{kwbar}{spark}</aside>'
        '</div></div>'
    )


def stat_block(num, label):
    return f'<div class="stat"><span class="stat__num">{num}</span><span class="stat__label">{esc(label)}</span></div>'


# ----------------------------- 주간 리포트 -----------------------------
def render_week(root, week_id, taxonomy, index_data):
    week = load_json(os.path.join(root, "_data", "weeks", f"{week_id}.json"))
    if not week:
        print(f"ERROR: {week_id}.json 없음", file=sys.stderr)
        sys.exit(1)
    cat_labels = cat_label_map(taxonomy)
    papers = week.get("papers") or []
    ws = week.get("week_summary") or {}

    # 연속 등장(streak): 이번 주에서 거슬러 올라가며 연속으로 트렌딩한 주차 수
    paper_weeks = (index_data or {}).get("paper_weeks") or {}

    def streak_for(pid):
        appears = set(paper_weeks.get(pid, []))
        appears.add(week_id)  # 이번 주는 당연히 포함
        match = re.fullmatch(r"(\d{4})-W(\d{2})", week_id)
        if not match:
            return 1
        try:
            monday = datetime.date.fromisocalendar(
                int(match.group(1)), int(match.group(2)), 1
            )
        except ValueError:
            return 1
        s = 0
        while True:
            iso = monday.isocalendar()
            candidate = f"{iso.year}-W{iso.week:02d}"
            if candidate not in appears:
                break
            s += 1
            monday -= datetime.timedelta(days=7)
        return s

    cards = "\n".join(build_card(p, i + 1, cat_labels, streak_for(p.get("id"))) for i, p in enumerate(papers))

    total_up = sum(int(p.get("raw", {}).get("upvotes") or 0) for p in papers)
    distinct_tags = len({t for p in papers for t in paper_tags(p)})
    stats = stat_block(len(papers), "논문") + stat_block(short(total_up), "총 업보트") + stat_block(distinct_tags, "키워드")

    headline = ws.get("headline_ko") or "이번 주 트렌딩 논문을 수집·분석했습니다."
    lede = f'이번 주 한 줄 트렌드: <b>{esc(headline)}</b>' if ws.get("headline_ko") else esc(headline)
    caveat = ws.get("caveats_ko") or "주 6편 트렌딩 표본 기준이며 HuggingFace 커뮤니티 인기 편향이 있습니다. 업보트는 중요도가 아닌 ‘관심도’ 지표입니다."

    out = fill(load_tpl("report.html"), {
        "TITLE": f"{week_id} 주간 AI 논문 리포트",
        "ASSETS": "../_assets",
        "ROOT": "..",
        "MONTH_LABEL": esc(week.get("month_folder", "")),
        "YEAR": esc(year_of(week)),
        "EYEBROW": esc(f'{week_id} · {week.get("date_range_ko","")}'),
        "HERO_TITLE": f'이번 주 가장 주목받은 <em>AI 논문 {len(papers)}편</em>',
        "LEDE": lede,
        "STATS": stats,
        "COUNT": str(len(papers)),
        "CARDS": cards,
        "INSIGHT": build_insight(week, index_data),
        "CAVEAT": esc(caveat),
        "GENERATED": now_str(),
    })

    month_dir = os.path.join(root, week.get("month_folder", "misc"))
    os.makedirs(month_dir, exist_ok=True)
    out_path = os.path.join(month_dir, f"{week_id}_주간리포트.html")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"WROTE {out_path}")
    return out_path


# ----------------------------- 주차 카드 -----------------------------
def week_card(week, href):
    papers = week.get("papers") or []
    ws = week.get("week_summary") or {}
    total_up = sum(int(p.get("raw", {}).get("upvotes") or 0) for p in papers)
    tag_counts = {}
    for p in papers:
        for t in set(paper_tags(p)):
            tag_counts[t] = tag_counts.get(t, 0) + 1
    top = [t for t, _ in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    chips = "".join(f'<span class="chip">{esc(t)}</span>' for t in top)
    title = ws.get("headline_ko") or "주간 트렌딩 리포트"
    return (
        f'<a class="week-card" href="{esc(href)}" data-tags="{esc(" ".join(top)).lower()}">'
        f'<span class="week-card__wk">{esc(week.get("week_id"))} · {esc(week.get("date_range_ko",""))}</span>'
        f'<div class="week-card__title">{esc(title)}</div>'
        f'<div class="week-card__meta"><span>📄 {len(papers)}편</span><span>▲ {short(total_up)}</span></div>'
        f'<div class="chip-row">{chips}</div>'
        '</a>'
    )


# ----------------------------- 인덱스 재생성 -----------------------------
def render_indexes(root, taxonomy, index_data):
    SHORT_TITLES.clear()
    SHORT_TITLES.update(taxonomy.get("paper_short_titles") or {})
    weeks = load_all_weeks(root)
    by_month = {}
    for w in weeks:
        by_month.setdefault(w.get("month_folder", "misc"), []).append(w)

    # 월간 인덱스
    for month, mweeks in by_month.items():
        mweeks_sorted = sorted(mweeks, key=lambda w: w.get("week_id", ""), reverse=True)
        cards = "\n".join(week_card(w, f'{w.get("week_id")}_주간리포트.html') for w in mweeks_sorted)
        m_papers = sum(len(w.get("papers") or []) for w in mweeks)
        m_up = sum(int(p.get("raw", {}).get("upvotes") or 0) for w in mweeks for p in (w.get("papers") or []))
        stats = stat_block(len(mweeks), "주차") + stat_block(m_papers, "논문") + stat_block(short(m_up), "총 업보트")
        y, mm = month.split(".") if "." in month else (month, "")
        synthesis = build_monthly_synthesis(root, month, mweeks, index_data)
        out = fill(load_tpl("monthly.html"), {
            "TITLE": f"{month} 월간 AI 논문",
            "ASSETS": "../_assets",
            "ROOT": "..",
            "YEAR": esc(y),
            "EYEBROW": esc(f"{month} · 월간 관측 일지"),
            "HERO_TITLE": f"{esc(y)}년 {esc(mm)}월 <em>AI 논문 흐름</em>",
            "LEDE": f"이 달 {len(mweeks)}개 주차, 총 {m_papers}편의 트렌딩 논문을 정리했습니다.",
            "STATS": stats,
            "SYNTHESIS": synthesis,
            "WEEK_CARDS": cards,
            "GENERATED": now_str(),
        })
        mdir = os.path.join(root, month)
        os.makedirs(mdir, exist_ok=True)
        with open(os.path.join(mdir, "index.html"), "w", encoding="utf-8") as f:
            f.write(out)
        print(f"WROTE {os.path.join(mdir, 'index.html')}")

    # 마스터 인덱스
    total_papers = sum(len(w.get("papers") or []) for w in weeks)
    distinct_kw = len((index_data or {}).get("keyword_freq") or {})
    stats = stat_block(len(weeks), "주차") + stat_block(total_papers, "논문") + stat_block(distinct_kw or "—", "누적 키워드")

    # 연간 페이지 + 연도 탭
    by_year = {}
    for w in weeks:
        by_year.setdefault(year_of(w), []).append(w)
    per_year = (index_data or {}).get("per_year") or {}
    for year, yweeks in by_year.items():
        render_year(root, year, yweeks, per_year.get(year) or {}, taxonomy)

    out = fill(load_tpl("master_index.html"), {
        "STATS": stats,
        "YEARS": build_year_tabs(root, by_year, per_year),
        "GENERATED": now_str(),
    })
    with open(os.path.join(root, "index.html"), "w", encoding="utf-8") as f:
        f.write(out)
    print(f"WROTE {os.path.join(root, 'index.html')}")


# ----------------------------- 연도 탭 / 연간 페이지 -----------------------------
def year_of(week):
    """연도는 월 폴더와 같은 기준(그 주 월요일). rollup.year_of와 같은 규칙."""
    return str(week.get("month_folder") or week.get("week_id") or "")[:4]


def upcoming_year(weeks):
    """마지막 수집 주의 다음 주가 새해로 넘어가면 (연도, 주차 라벨)을 돌려준다."""
    if not weeks:
        return None
    y, w = max(x["week_id"] for x in weeks).split("-W")
    monday = datetime.date.fromisocalendar(int(y), int(w), 1)
    nxt = monday + datetime.timedelta(days=7)
    if nxt.year == monday.year:
        return None
    iso = nxt.isocalendar()
    return str(nxt.year), f"{iso[0]}-W{iso[1]:02d}", nxt.isoformat()


def build_year_tabs(root, by_year, per_year):
    if not by_year:
        return ('<div class="empty-state"><div class="big">아직 리포트가 없습니다</div>'
                '<p>스킬을 실행해 첫 주간 리포트를 생성하세요.</p></div>')
    current = max(by_year)  # 리포트가 있는 가장 최근 해를 기본으로 연다
    nxt = upcoming_year([w for yweeks in by_year.values() for w in yweeks])
    years = sorted(by_year) + ([nxt[0]] if nxt else [])
    tabs, panels = [], []
    for year in years:
        on = year == current
        count = f"{len(by_year[year])}주" if year in by_year else "준비 중"
        tabs.append(
            f'<a role="tab" class="year-tab" id="tab-{year}" href="#y{year}" aria-selected="{"true" if on else "false"}"'
            f' aria-controls="y{year}">{year} <small>{count}</small></a>'
        )
        if year in by_year:
            body = build_year_panel(root, year, by_year[year], per_year.get(year) or {})
        else:
            body = (f'<div class="empty-state"><div class="big">{year}년 관측은 곧 시작됩니다</div>'
                    f'<p>{esc(nxt[1])}({esc(nxt[2])} 시작) 리포트부터 이 탭에 쌓입니다.</p></div>')
        panels.append(
            f'<section class="year-panel{" is-active" if on else ""}" id="y{year}" role="tabpanel"'
            f' aria-labelledby="tab-{year}">{body}</section><!-- /y{year} -->'
        )
    return (f'<div class="year-tabs" role="tablist" aria-label="연도 선택">{"".join(tabs)}</div>' + "\n".join(panels))


def build_year_panel(root, year, yweeks, stats):
    data = load_json(os.path.join(root, "_data", "years", f"{year}.json")) or {}
    counts = {t: r["count"] for t, r in (stats.get("keywords") or {}).items()}
    headline = data.get("headline_ko") or f"{year}년 리포트 {len(yweeks)}주를 모았습니다. 연간 종합은 연말에 생성됩니다."
    label = "연간 종합 보기" if data else "연간 통계 보기"
    parts = [
        '<div class="insight year-intro"><div class="insight__grid"><div>'
        f'<h2 class="year-intro__title">{year}년 한눈에</h2>'
        f'<p class="year-intro__lede">{esc(headline)}</p>'
        f'<p class="year-intro__meta">{len(yweeks)}주 관측 · 논문 {stats.get("papers", 0)}자리 · '
        f'서로 다른 논문 {stats.get("unique_papers", 0)}편</p>'
        f'<a class="btn btn--primary" href="{year}/index.html">{year}년 {label}</a>'
        f'</div><aside class="kwbar">{build_kwbar(counts, title=f"{year}년 상위 키워드")}</aside></div></div>'
    ]
    by_month = {}
    for w in yweeks:
        by_month.setdefault(w.get("month_folder", "misc"), []).append(w)
    for month in sorted(by_month, reverse=True):
        mweeks = sorted(by_month[month], key=lambda w: w.get("week_id", ""), reverse=True)
        cards = "\n".join(week_card(w, f'{month}/{w.get("week_id")}_주간리포트.html') for w in mweeks)
        parts.append(
            f'<div class="month-band"><h2>{esc(month)}</h2><div class="rule"></div>'
            f'<a href="{esc(month)}/index.html">월간 상세 →</a></div>'
            f'<div class="card-grid">{cards}</div>'
        )
    return "".join(parts)


def tag_badge(tag):
    cls, text = {"persist": ("tag--persist", "지속"), "emerging": ("tag--emerging", "부상"),
                 "cooling": ("tag--cooling", "식어감")}.get(tag, ("", ""))
    return f'<span class="tag {cls}">{text}</span>' if text else ""


SHORT_TITLES = {}  # taxonomy.json의 paper_short_titles (짧게 자른 제목 -> 본문에서 부르는 이름)


def short_title(title):
    name = " ".join(str(title or "").split()).split(":")[0].replace("^2", "²")
    return SHORT_TITLES.get(name, name)


def top_without_partial_ties(rows, limit=10):
    """상위 limit개. 마지막 순위가 동점에서 잘리면 그 동점 무리를 통째로 뺀다."""
    if len(rows) > limit and rows[limit]["weeks"] == rows[limit - 1]["weeks"]:
        cut = rows[limit]["weeks"]
        kept = [r for r in rows[:limit] if r["weeks"] > cut]
        return kept or rows[:limit]
    return rows[:limit]


def build_essays(blocks):
    """연간 종합/산업 흐름: 핵심 한 문장 + 본문 문단 + 학습 포인트."""
    out = []
    for b in blocks or []:
        lead = f'<p class="essay__lead">{esc(b["lead"])}</p>' if b.get("lead") else ""
        take = f'<p class="essay__take"><b>학습 포인트</b> {esc(b["takeaway"])}</p>' if b.get("takeaway") else ""
        out.append(f'<article class="essay"><h3>{esc(b.get("title"))} {tag_badge(b.get("tag"))}</h3>'
                   f'{lead}{paras(b.get("body"))}{take}</article>')
    return "".join(out)


def build_year_columns(points):
    """주차별 관심도 합계. points: [(wid, 합계 또는 None, 설명)]. None은 미수집 주로 빈칸을 남긴다."""
    vals = [v for _, v, _ in points if v is not None]
    if not vals:
        return ""
    unit = 250 if max(vals) > 500 else 100
    top = -(-max(vals) // unit) * unit
    peak = max(vals)
    n = len(points)
    step = max(1, -(-(n - 1) // 7))
    cols = []
    for i, (wid, v, note) in enumerate(points):
        wk = "W" + wid.split("-W")[-1]
        show = i == n - 1 or (i % step == 0 and n - 1 - i >= step)
        tick = f'<span class="yc-x">{wk}</span>' if show else ""
        if v is None:
            cols.append(f'<div class="yc-col yc-col--none" tabindex="0" data-tip="{wk} · 미수집" aria-label="{wk} 미수집">{tick}</div>')
            continue
        cap = f'<b class="yc-cap">{v:,}</b>' if v == peak else ""
        tip = f"{wk} · ▲ {v:,}" + (f" · 최다 {note}" if note else "")
        cols.append(f'<div class="yc-col" tabindex="0" data-tip="{esc(tip)}" aria-label="{esc(tip)}">'
                    f'<i style="height:{v / top * 100:.1f}%">{cap}</i>{tick}</div>')
    grid = "".join(f'<span class="yc-grid" style="bottom:{g / top * 100:.1f}%"><small>{g:,}</small></span>'
                   for g in range(0, top + 1, unit * 2 if top > unit * 4 else unit))
    rows = "".join(f'<tr><th scope="row">{esc(w)}</th><td>{"미수집" if v is None else f"{v:,}"}</td><td>{esc(note)}</td></tr>'
                   for w, v, note in points)
    return (f'<div class="yc"><div class="yc-plot">{grid}{"".join(cols)}</div></div>'
            '<details class="yt"><summary>표로 보기</summary><div class="yt-scroll"><table class="ytable"><thead><tr>'
            '<th scope="col">주차</th><th scope="col">업보트 합계</th><th scope="col">그 주 최다 논문</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div></details>')


def build_category_heat(by_month, categories, cat_labels):
    """1차 카테고리 x 월. 칸의 숫자는 논문 자리 수, 농도는 그 달에서 차지하는 비중."""
    if not by_month:
        return ""
    months = sorted(by_month)
    totals = {m: sum(by_month[m].values()) for m in months}
    head = "".join(f'<th scope="col">{int(m.split(".")[1])}월<small>{totals[m]}자리</small></th>' for m in months)
    rows = []
    for cat, rec in sorted(categories.items(), key=lambda kv: (-kv[1]["count"], kv[0])):
        cells = ""
        for m in months:
            c = by_month[m].get(cat, 0)
            share = round(c / totals[m] * 100)
            cells += (f'<td class="heat" style="--v:{share * .72:.0f}%" data-tip="{esc(m)} · {c}자리 · {share}%">{c}</td>'
                      if c else '<td class="heat heat--zero">·</td>')
        rows.append(f'<tr><th scope="row">{esc(cat_labels.get(cat, cat))}</th>{cells}'
                    f'<td class="ytable__sum">{rec["count"]}</td><td class="ytable__sum">{rec["papers"]}</td></tr>')
    return ('<div class="yt-scroll"><table class="ytable ytable--heat"><thead><tr><th scope="col">1차 카테고리</th>'
            f'{head}<th scope="col">합계<small>자리</small></th><th scope="col">논문<small>서로 다른</small></th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def build_keyword_map(yweeks, missing, keywords, limit=12):
    """키워드 x 주차. 처음 오른 논문이 가져온 주와 재등장 논문만 있는 주를 구분한다."""
    picked = sorted(keywords.items(), key=lambda kv: (-kv[1]["papers"], -kv[1]["weeks"], kv[0]))[:limit]
    if not picked:
        return ""
    by_week, seen = {}, set()
    for w in sorted(yweeks, key=lambda x: x["week_id"]):
        tags = by_week.setdefault(w["week_id"], {})
        for p in (w.get("papers") or []):
            for t in set(paper_tags(p)):
                cell = tags.setdefault(t, {"new": False, "names": []})
                cell["new"] = cell["new"] or p["id"] not in seen
                cell["names"].append(short_title(p.get("title")))
        seen |= {p["id"] for p in (w.get("papers") or [])}
    cols = sorted(list(by_week) + list(missing))
    rows = []
    for t, rec in picked:
        cells = ""
        for wid in cols:
            wk = "W" + wid.split("-W")[-1]
            if wid not in by_week:
                cells += f'<i class="km-none" data-tip="{wk} · 미수집"></i>'
            elif t in by_week[wid]:
                c = by_week[wid][t]
                kind = "처음 오른 논문 포함" if c["new"] else "재등장만"
                cells += (f'<i class="{"km-new" if c["new"] else "km-rep"}" '
                          f'data-tip="{wk} · {esc(", ".join(c["names"]))} · {kind}"></i>')
            else:
                cells += "<i></i>"
        rows.append(f'<div class="km-row"><span class="km-name" title="{esc(t)}">{esc(t)}</span>'
                    f'<span class="km-cells" style="--n:{len(cols)}" aria-hidden="true">{cells}</span>'
                    f'<span class="km-sum">{rec["papers"]}편 · {rec["weeks"]}주</span></div>')
    first, last = "W" + cols[0].split("-W")[-1], "W" + cols[-1].split("-W")[-1]
    return ('<p class="legend"><span><i class="km-new"></i>처음 오른 논문 포함</span>'
            '<span><i class="km-rep"></i>재등장 논문만</span><span><i class="km-none"></i>미수집</span></p>'
            f'<div class="km">{"".join(rows)}<div class="km-row km-axis"><span></span>'
            f'<span class="km-ends"><small>{first}</small><small>{last}</small></span><span></span></div></div>')


def build_rank_bars(rows, unit=""):
    """rows: [(이름, 값, 툴팁)]. 한 색 가로 막대."""
    if not rows:
        return ""
    vmax = max(v for _, v, _ in rows) or 1
    return '<div class="hbar">' + "".join(
        f'<div class="hbar__row" data-tip="{esc(tip)}"><span class="hbar__name">{esc(name)}</span>'
        f'<span class="hbar__track"><i style="width:{v / vmax * 100:.1f}%"></i></span><b>{v}{unit}</b></div>'
        for name, v, tip in rows) + "</div>"


ORG_TYPE_KO = {"bigtech": "대형 기업", "company": "그 밖의 기업(스타트업 포함)", "academia": "대학",
               "nonprofit": "비영리·공공 연구소", "community": "커뮤니티·독립 연구자"}
REGION_KO = {"US": "미국", "China": "중국", "Europe": "유럽", "Other": "기타 지역", "Mixed": "공동 주도", "Unknown": "확인 안 됨"}
WEIGHTS_KO = {"open": "MIT·Apache로 온전히 공개", "restricted": "조건부·일부 공개", "none": "비공개",
              "not_applicable": "학습한 모델 없음", "unknown": "확인 안 됨"}


def build_org_stats(orgs):
    """서로 다른 논문 기준의 발표 주체·개방 정도. orgs: {arxiv_id: {...}}"""
    if not orgs:
        return ""

    def tally(key, labels=None):
        groups = {}
        for r in orgs.values():
            groups.setdefault(r.get(key) or "unknown", []).append(short_title(r.get("name")))
        return sorted(((labels or {}).get(k, k), len(v), ", ".join(v)) for k, v in groups.items())

    def bars(rows):
        return build_rank_bars(sorted(rows, key=lambda r: (-r[1], r[0])))

    lead = [r for r in tally("lead_org") if r[1] >= 2]
    cards = [("논문을 2편 이상 낸 주도 기관", bars(lead)), ("주도 기관의 유형", bars(tally("org_type", ORG_TYPE_KO))),
             ("주도 기관의 본거지", bars(tally("region", REGION_KO))), ("모델 가중치 공개", bars(tally("weights", WEIGHTS_KO)))]
    return '<div class="stat-grid">' + "".join(
        f'<div class="chart-card"><h4>{esc(t)}</h4>{h}</div>' for t, h in cards) + "</div>"


def render_year(root, year, yweeks, stats, taxonomy):
    yweeks = sorted(yweeks, key=lambda w: w["week_id"])
    data = load_json(os.path.join(root, "_data", "years", f"{year}.json")) or {}
    orgs = load_json(os.path.join(root, "_data", "years", f"{year}.orgs.json")) or {}
    missing = stats.get("missing_weeks") or []

    # 논문 -> 링크할 주간 리포트(심층 분석이 있는 최근 주 우선)
    where = {}
    for w in yweeks:
        for p in (w.get("papers") or []):
            if p.get("tier2") or not where.get(p["id"], {}).get("deep"):
                where[p["id"]] = {"href": f'../{w["month_folder"]}/{w["week_id"]}_주간리포트.html', "week": w["week_id"],
                                  "deep": bool(p.get("tier2")), "title": p.get("title"),
                                  "one": (p.get("tier1") or {}).get("one_liner")}

    points = {}
    for w in yweeks:
        ps = w.get("papers") or []
        best = max(ps, key=lambda p: int(p["raw"].get("upvotes") or 0), default=None)
        points[w["week_id"]] = (sum(int(p["raw"].get("upvotes") or 0) for p in ps),
                                f'{short_title(best["title"])} ▲{best["raw"].get("upvotes") or 0}' if best else "")
    columns = build_year_columns([(wid, *points.get(wid, (None, ""))) for wid in sorted(list(points) + list(missing))])

    sections = []
    if data.get("synthesis"):
        sections.append(("synthesis", "종합", f"{year}년을 관통한 흐름", build_essays(data["synthesis"])))
    else:
        sections.append(("synthesis", "종합", "연간 종합",
                         '<div class="caveat"><span>🗓️</span><p>연간 종합은 <b>연말에 생성됩니다</b>. '
                         '아래 숫자는 지금까지 수집한 주차로 자동 집계한 값입니다.</p></div>'))
    top = [(short_title(r["title"]), r["weeks"], f'{r["first"]} ~ {r["last"]} · 최고 ▲{r["max_upvotes"]}')
           for r in top_without_partial_ties(stats.get("top_papers") or [])]
    charts = [
        ("주차별 관심도", "그 주 6편의 업보트 합계", columns),
        ("월별 카테고리 구성", "숫자는 논문 자리 수, 색이 진할수록 그 달에서 차지한 비중이 크다",
         build_category_heat(stats.get("category_by_month") or {}, stats.get("categories") or {}, cat_label_map(taxonomy))),
        ("키워드가 이어진 방식", "같은 논문이 머문 것인지 새 논문이 들어온 것인지", build_keyword_map(yweeks, missing, stats.get("keywords") or {})),
        ("오래 머문 논문", "트렌딩에 오른 주 수", build_rank_bars(top, "주")),
    ]
    sections.append(("numbers", "숫자", f"숫자로 본 {year}년", "".join(
        f'<div class="chart-card"><h4>{esc(t)}</h4><p class="chart-card__sub">{esc(sub)}</p>{h}</div>'
        for t, sub, h in charts if h)))
    if data.get("industry") or orgs:
        sections.append(("industry", "산업", "논문으로 본 AI 산업의 흐름", build_org_stats(orgs) + build_essays(data.get("industry"))))
    if data.get("picks"):
        items = ""
        for i, pick in enumerate(data["picks"], 1):
            ref = where.get(pick["id"])
            if not ref:
                raise SystemExit(f"ERROR: years/{year}.json picks의 {pick['id']}가 그 해 리포트에 없음")
            items += (f'<li><a href="{esc(ref["href"])}">{esc(short_title(ref["title"]))}</a> '
                      f'<small>{esc(ref["week"])}{" · 심층 분석" if ref["deep"] else ""}</small>'
                      f'<p>{esc(ref["one"])}</p><p class="pick__why">{esc(pick.get("why"))}</p></li>')
        sections.append(("picks", "논문", "다시 읽을 논문", f'<ol class="picks">{items}</ol>'))
    if data.get("watch"):
        sections.append(("watch", "다음 해", f"{int(year) + 1}년에 지켜볼 것",
                         '<ul class="watch">' + "".join(f"<li>{esc(x)}</li>" for x in data["watch"]) + "</ul>"))
    month_rows = ""
    for month in sorted({w["month_folder"] for w in yweeks}):
        m = load_json(os.path.join(root, "_data", "months", f"{month}.json")) or {}
        n = sum(1 for w in yweeks if w["month_folder"] == month)
        month_rows += (f'<a class="month-row" href="../{esc(month)}/index.html"><b>{int(month.split(".")[1])}월</b>'
                       f'<span>{esc(m.get("headline_ko") or "월간 종합 준비 중")}</span><small>{n}주</small></a>')
    sections.append(("months", "월별", "월별 기록", f'<div class="month-rows">{month_rows}</div>'))

    body = "".join(f'<section class="section" id="{i}"><h2 class="section-title">{esc(title)}</h2>{h}</section>'
                   for i, _, title, h in sections)
    if data.get("caveats_ko"):
        body += f'<div class="caveat"><span>⚠️</span><p>{esc(data["caveats_ko"])}</p></div>'
    unique = stats.get("unique_papers", 0)
    lede = data.get("headline_ko") or f"{year}년에 수집한 {len(yweeks)}주의 트렌딩 논문을 자동 집계했습니다."
    out = fill(load_tpl("yearly.html"), {
        "TITLE": f"{year}년 AI 논문 연간 종합",
        "ASSETS": "../_assets",
        "ROOT": "..",
        "YEAR": year,
        "EYEBROW": f"{year} · 연간 관측 일지",
        "HERO_TITLE": f"{year}년 <em>AI 논문 흐름</em>",
        "LEDE": esc(lede),
        "STATS": (stat_block(len(yweeks), "주차") + stat_block(stats.get("papers", 0), "논문 자리")
                  + stat_block(unique, "서로 다른 논문") + stat_block(stats.get("deep_papers", 0), "심층 분석")),
        "TOC": "".join(f'<a href="#{i}">{esc(label)}</a>' for i, label, _, _ in sections),
        "BODY": body,
        "GENERATED": now_str(),
    })
    ydir = os.path.join(root, year)
    os.makedirs(ydir, exist_ok=True)
    with open(os.path.join(ydir, "index.html"), "w", encoding="utf-8") as f:
        f.write(out)
    print(f"WROTE {os.path.join(ydir, 'index.html')}")


def build_monthly_synthesis(root, month, mweeks, index_data):
    """_data/months/{month}.json 이 있으면 월간 종합 섹션을 임베드. 없으면 안내."""
    data = load_json(os.path.join(root, "_data", "months", f"{month}.json"))
    if not data:
        return ('<div class="caveat"><span>🗓️</span><p>월간 종합 트렌드는 <b>월말</b>에 생성됩니다. '
                '현재는 주차별 리포트를 누적 중입니다.</p></div>')
    notes = []
    for blk in (data.get("synthesis") or []):
        tagcls = {"persist": "tag--persist", "emerging": "tag--emerging", "cooling": "tag--cooling"}.get(blk.get("tag"), "tag--persist")
        tagtxt = {"persist": "지속", "emerging": "부상", "cooling": "식어감"}.get(blk.get("tag"), "")
        tag_html = f'<span class="tag {tagcls}">{tagtxt}</span>' if tagtxt else ""
        notes.append(f'<div class="insight__note"><h3>{esc(blk.get("title"))} {tag_html}</h3><p>{esc(blk.get("body"))}</p></div>')
    # 월간 추이 (이 달 주차별 업보트)
    pts = [(w.get("week_id"), sum(int(p.get("raw", {}).get("upvotes") or 0) for p in (w.get("papers") or [])))
           for w in sorted(mweeks, key=lambda x: x.get("week_id", ""))]
    spark = build_sparkline(pts, label="이 달 주차별 관심도 추이")
    headline = data.get("headline_ko") or "이 달의 AI 연구 흐름"
    return (
        '<section class="section"><h2 class="section-title"><span class="ix">∑</span> 월간 종합 트렌드</h2>'
        f'<p class="hero__lede" style="margin-bottom:1.3rem">{esc(headline)}</p>'
        '<div class="insight"><div class="insight__grid">'
        f'<div>{"".join(notes)}</div><aside class="kwbar">{spark}</aside>'
        '</div></div></section>'
    )


# ----------------------------- main -----------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--week", default=None, help="YYYY-Wnn (지정 시 주간 렌더)")
    args = ap.parse_args()
    root = args.root

    taxonomy = load_json(os.path.join(root, "_data", "taxonomy.json"), {})
    index_data = load_json(os.path.join(root, "_data", "index.json"), {})

    if args.week:
        render_week(root, args.week, taxonomy, index_data)
    render_indexes(root, taxonomy, index_data)
    print("STATUS=ok")


if __name__ == "__main__":
    main()
