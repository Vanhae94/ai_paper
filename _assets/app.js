/* Aurora Ink — 최소 vanilla JS (외부 의존 0)
   1) 다크/라이트 테마 토글 + 기억
   2) (선택) 인덱스 페이지 키워드 필터 — 있으면 동작, 없으면 무시
   3) 첫 화면 연도 탭(#y2026 형태의 주소로 바로 열 수 있음)
   4) 연간 페이지 차트 툴팁([data-tip]) */
(function () {
  "use strict";
  var KEY = "aipw-theme";
  var root = document.documentElement;

  // 초기 테마 (head 인라인 스니펫이 이미 적용했을 수 있으나 안전망)
  try {
    var saved = localStorage.getItem(KEY);
    if (saved) root.setAttribute("data-theme", saved);
  } catch (e) {}

  function bindToggle() {
    var btn = document.getElementById("themeToggle");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem(KEY, next); } catch (e) {}
    });
  }

  // 인덱스 페이지용 키워드 필터(진보적 향상): 칩 클릭 → 매칭 카드만 표시
  function bindFilter() {
    var bar = document.querySelector("[data-filter-bar]");
    if (!bar) return;
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-tags]"));
    bar.addEventListener("click", function (ev) {
      var chip = ev.target.closest("[data-tag]");
      if (!chip) return;
      var tag = chip.getAttribute("data-tag");
      var active = chip.classList.toggle("is-active");
      bar.querySelectorAll("[data-tag]").forEach(function (c) {
        if (c !== chip) c.classList.remove("is-active");
      });
      cards.forEach(function (card) {
        if (!active || tag === "*") { card.style.display = ""; return; }
        var tags = (card.getAttribute("data-tags") || "").toLowerCase();
        card.style.display = tags.indexOf(tag.toLowerCase()) !== -1 ? "" : "none";
      });
    });
  }

  // 연도 탭: 기본 탭은 서버가 정하고, 주소의 #yYYYY가 있으면 그 해를 연다
  function bindYearTabs() {
    var tabs = Array.prototype.slice.call(document.querySelectorAll(".year-tab"));
    if (!tabs.length) return;
    function open(tab, remember) {
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute("aria-selected", on ? "true" : "false");
        t.tabIndex = on ? 0 : -1;
        document.getElementById(t.getAttribute("aria-controls")).classList.toggle("is-active", on);
      });
      if (remember) history.replaceState(null, "", tab.getAttribute("href"));
    }
    function fromHash() {
      return tabs.filter(function (t) { return t.getAttribute("href") === location.hash; })[0];
    }
    tabs.forEach(function (tab, i) {
      tab.addEventListener("click", function (ev) { ev.preventDefault(); open(tab, true); });
      tab.addEventListener("keydown", function (ev) {
        var step = { ArrowRight: 1, ArrowLeft: -1 }[ev.key];
        if (!step) return;
        ev.preventDefault();
        var next = tabs[(i + step + tabs.length) % tabs.length];
        open(next, true);
        next.focus();
      });
    });
    window.addEventListener("hashchange", function () { if (fromHash()) open(fromHash(), false); });
    var linked = fromHash();
    open(linked || tabs.filter(function (t) { return t.getAttribute("aria-selected") === "true"; })[0], false);
    if (linked) window.scrollTo(0, 0);
  }

  // 차트 툴팁: 값은 표나 라벨로도 읽을 수 있고, 툴팁은 보조 수단이다
  function bindTips() {
    if (!document.querySelector("[data-tip]")) return;
    var tip = document.createElement("div");
    tip.className = "tip";
    tip.setAttribute("role", "status");
    document.body.appendChild(tip);
    function show(el) {
      tip.textContent = el.getAttribute("data-tip");
      tip.classList.add("is-on");
      var r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
      var x = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), document.documentElement.clientWidth - w - 8);
      tip.style.left = x + "px";
      tip.style.top = (r.top - h - 8 < 4 ? r.bottom + 8 : r.top - h - 8) + "px";
    }
    function hide() { tip.classList.remove("is-on"); }
    function target(ev) { return ev.target.closest && ev.target.closest("[data-tip]"); }
    document.addEventListener("pointerover", function (ev) { var el = target(ev); if (el) show(el); else hide(); });
    document.addEventListener("focusin", function (ev) { var el = target(ev); if (el) show(el); else hide(); });
    window.addEventListener("scroll", hide, { passive: true });
  }

  function init() { bindToggle(); bindFilter(); bindYearTabs(); bindTips(); }
  if (document.readyState !== "loading") init();
  else document.addEventListener("DOMContentLoaded", init);
})();
