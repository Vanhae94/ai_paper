"""연도 분리(탭·연간 페이지·연간 롤업) 테스트."""
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "ai-paper-trends" / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(f"paper_trends_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


render = load("render")
rollup = load("rollup")


def paper(pid, category="LLM/Agents", tags=("agent-harness",), upvotes=10, deep=False):
    return {
        "id": pid,
        "title": f"Paper {pid}: subtitle",
        "rank": 1,
        "authors": [],
        "published_at": None,
        "raw": {"upvotes": upvotes, "num_comments": 0, "github_stars": 0},
        "links": [],
        "classify": {"primary_category": category, "categories": [category], "topic_tags": list(tags)},
        "tier1": {"one_liner": f"{pid} 한 줄"},
        "tier2": {"claude_note": "메모"} if deep else None,
        "learning": None,
    }


def week(week_id, month, papers):
    return {
        "week_id": week_id,
        "month_folder": month,
        "date_range_ko": "",
        "papers": papers,
        "week_summary": {"headline_ko": f"{week_id} 헤드라인"},
    }


WEEKS = [
    week("2026-W51", "2026.12", [paper("a", upvotes=5), paper("b", "Vision", ("jepa",), 7, deep=True)]),
    week("2026-W53", "2026.12", [paper("a", upvotes=9), paper("c", tags=("agent-harness", "gui-agent"))]),
]
NEXT_YEAR = week("2027-W01", "2027.01", [paper("a", upvotes=11)])


def write_site(root, weeks, years=None):
    week_dir = Path(root) / "_data" / "weeks"
    week_dir.mkdir(parents=True)
    for w in weeks:
        (week_dir / f"{w['week_id']}.json").write_text(json.dumps(w), encoding="utf-8")
    for year, data in (years or {}).items():
        year_dir = Path(root) / "_data" / "years"
        year_dir.mkdir(parents=True, exist_ok=True)
        (year_dir / f"{year}.json").write_text(json.dumps(data), encoding="utf-8")


def render_site(weeks, years=None, taxonomy=None):
    index = {"per_year": rollup.build_per_year(weeks, {}), "keyword_freq": {}, "per_week": {}}
    with tempfile.TemporaryDirectory() as temp_dir:
        write_site(temp_dir, weeks, years)
        render.render_indexes(temp_dir, taxonomy or {}, index)
        root = Path(temp_dir)
        return {
            p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for p in root.rglob("*.html")
        }


def panel(html, year):
    found = re.search(rf'<section class="year-panel[^"]*" id="y{year}".*?</section><!-- /y{year} -->', html, re.S)
    return found.group(0) if found else None


class PerYearRollupTests(unittest.TestCase):
    def test_counts_slots_unique_papers_and_missing_weeks(self):
        year = rollup.build_per_year(WEEKS, {})["2026"]

        self.assertEqual(year["weeks"], ["2026-W51", "2026-W53"])
        self.assertEqual(year["missing_weeks"], ["2026-W52"])
        self.assertEqual((year["papers"], year["unique_papers"], year["deep_papers"]), (4, 3, 1))
        self.assertEqual(year["total_upvotes"], 31)
        self.assertEqual(year["category_by_month"]["2026.12"], {"LLM/Agents": 3, "Vision": 1})
        self.assertEqual(year["keywords"]["agent-harness"], {"count": 3, "papers": 2, "weeks": 2})
        self.assertEqual(year["top_papers"][0]["id"], "a")
        self.assertEqual(year["top_papers"][0]["weeks"], 2)

    def test_each_year_only_counts_its_own_weeks(self):
        years = rollup.build_per_year(WEEKS + [NEXT_YEAR], {})

        self.assertEqual(sorted(years), ["2026", "2027"])
        self.assertEqual(years["2027"]["papers"], 1)
        self.assertEqual(years["2027"]["missing_weeks"], [])

    def test_skipped_first_week_counts_as_missing_in_the_new_year(self):
        skipped = week("2027-W02", "2027.01", [paper("a")])

        years = rollup.build_per_year(WEEKS + [skipped], {})

        self.assertEqual(years["2027"]["missing_weeks"], ["2027-W01"])
        self.assertEqual(years["2026"]["missing_weeks"], ["2026-W52"])

    def test_week_belongs_to_the_year_of_its_month_folder(self):
        # 2026-W01의 월요일은 2025-12-29라 폴더가 2025.12다
        years = rollup.build_per_year([week("2026-W01", "2025.12", [paper("a")])], {})

        self.assertEqual(sorted(years), ["2025"])


class YearTabTests(unittest.TestCase):
    def test_months_and_weeks_are_split_by_year(self):
        html = render_site(WEEKS + [NEXT_YEAR])["index.html"]

        self.assertIn("2026-W53_주간리포트.html", panel(html, 2026))
        self.assertNotIn("2027-W01_주간리포트.html", panel(html, 2026))
        self.assertIn("2027-W01_주간리포트.html", panel(html, 2027))
        self.assertNotIn("2026-W53_주간리포트.html", panel(html, 2027))

    def test_latest_year_with_reports_is_the_default_tab(self):
        html = render_site(WEEKS + [NEXT_YEAR])["index.html"]

        self.assertEqual(re.findall(r'aria-selected="true"[^>]*aria-controls="(y\d{4})"', html), ["y2027"])
        self.assertIn("is-active", panel(html, 2027).split(">")[0])
        self.assertNotIn("is-active", panel(html, 2026).split(">")[0])

    def test_empty_next_year_tab_appears_after_the_last_week_of_the_year(self):
        pages = render_site(WEEKS)

        self.assertIn("is-active", panel(pages["index.html"], 2026).split(">")[0])
        self.assertIn("2027-W01", panel(pages["index.html"], 2027))
        self.assertNotIn("2027/index.html", pages)

    def test_no_next_year_tab_in_the_middle_of_a_year(self):
        html = render_site([WEEKS[0]])["index.html"]

        self.assertIsNone(panel(html, 2027))

    def test_year_keywords_do_not_mix_years(self):
        other = week("2027-W01", "2027.01", [paper("z", tags=("new-topic",))])

        html = render_site(WEEKS + [other])["index.html"]

        self.assertNotIn("new-topic", panel(html, 2026))
        self.assertNotIn("agent-harness", panel(html, 2027))


class YearPageTests(unittest.TestCase):
    def test_page_without_synthesis_still_renders_numbers(self):
        html = render_site(WEEKS)["2026/index.html"]

        self.assertIn("연말에 생성됩니다", html)
        self.assertIn('href="../2026.12/index.html"', html)
        self.assertNotIn("{{", html)

    def test_page_embeds_synthesis_and_escapes_it(self):
        data = {
            "year": "2026",
            "headline_ko": "한 해 <요약>",
            "synthesis": [{"title": "흐름", "tag": "persist", "lead": "핵심", "body": "첫 문단.\n\n둘째 문단.", "takeaway": "배울 점"}],
            "industry": [{"title": "산업", "body": "본문"}],
            "picks": [{"id": "b", "why": "이유"}],
            "watch": ["관전"],
            "caveats_ko": "한계",
        }

        html = render_site(WEEKS, {"2026": data})["2026/index.html"]

        self.assertIn("한 해 &lt;요약&gt;", html)
        self.assertIn("<p>첫 문단.</p><p>둘째 문단.</p>", html)
        self.assertIn('href="../2026.12/2026-W51_주간리포트.html"', html)
        for text in ("핵심", "배울 점", "산업", "이유", "관전", "한계"):
            self.assertIn(text, html)

    def test_charts_use_the_everyday_name_of_a_paper(self):
        self.addCleanup(render.SHORT_TITLES.clear)
        html = render_site(WEEKS, taxonomy={"paper_short_titles": {"Paper a": "에이논문"}})["2026/index.html"]

        self.assertIn("에이논문", html)
        self.assertNotIn(">Paper a<", html)
        self.assertIn("Paper c", html)

    def test_missing_week_leaves_a_gap_in_the_attention_chart(self):
        chart = render.build_year_columns(
            [("2026-W51", 12, "a"), ("2026-W52", None, ""), ("2026-W53", 19, "b")]
        )

        self.assertEqual(chart.count("<i style="), 2)
        self.assertIn("W52 · 미수집", chart)

    def test_keyword_map_separates_new_papers_from_returning_ones(self):
        chart = render.build_keyword_map(WEEKS, ["2026-W52"], {"agent-harness": {"count": 3, "papers": 2, "weeks": 2},
                                                               "jepa": {"count": 1, "papers": 1, "weeks": 1}})
        returning = render.build_keyword_map([WEEKS[0], week("2026-W53", "2026.12", [paper("a")])], [],
                                             {"agent-harness": {"count": 2, "papers": 1, "weeks": 2}})

        self.assertNotIn("재등장만", chart)
        self.assertIn("W53 · Paper a · 재등장만", returning)


class TopPapersTests(unittest.TestCase):
    def test_ranking_never_shows_only_part_of_a_tie(self):
        rows = [{"weeks": n} for n in (9, 5, 3, 3, 3)]

        self.assertEqual([r["weeks"] for r in render.top_without_partial_ties(rows, 4)], [9, 5])
        self.assertEqual([r["weeks"] for r in render.top_without_partial_ties(rows, 5)], [9, 5, 3, 3, 3])
        self.assertEqual([r["weeks"] for r in render.top_without_partial_ties(rows, 2)], [9, 5])


class SparklineLabelTests(unittest.TestCase):
    def test_long_series_thins_labels_but_keeps_both_ends(self):
        points = [(f"2026-W{n:02d}", n) for n in range(25, 54)]

        svg = render.build_sparkline(points)
        labels = re.findall(r">W(\d\d)</text>", svg)

        self.assertLessEqual(len(labels), 8)
        self.assertEqual((labels[0], labels[-1]), ("25", "53"))
        self.assertEqual(svg.count("<circle"), len(points))


if __name__ == "__main__":
    unittest.main()
