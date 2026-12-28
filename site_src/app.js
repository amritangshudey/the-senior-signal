/* ==========================================================================
   THE SENIOR SIGNAL — Core Interactive Reader Engine
   Theme switching + dynamic Mermaid re-render, Scroll-Spy TOC, Cmd+K Search,
   Diagram Zoom Lightbox, Progressive Gauntlet Cards & Mastery Progress Tracker
   ========================================================================== */
(function () {
  const THEMES = ["light", "dark", "sepia", "shadow"];
  const MASTERED_KEY = "tss-mastered-chapters";
  const LAST_READ_KEY = "tss-last-read";
  const SRS_KEY = "tss-srs-cards";
  const TIMER_KEY = "tss-interview-timer";
  const VIEW_KEY = "tss-reading-view";
  const PLAN_KEY = "tss-1yr-plan-checks";
  const PLAN_MONTH_KEY = "tss-1yr-plan-active-month";
  const LABS_KEY = "tss-labs-explored";
  const AI_QUESTS_KEY = "tss-ai-quests";
  const AI_PAPERS_KEY = "tss-ai-papers";
  const STREAK_KEY = "tss-streak";
  const LAST_LVL_KEY = "tss-last-level";
  const SRS_DAYS = { again: 1, hard: 3, mastered: 14 };
  let srsDeckFilter = "due";
  let timerInterval = null;
  let qaInitialized = false;

  // 1. Theme Persistence + Dynamic Mermaid Re-Rendering
  const savedTheme =
    localStorage.getItem("tss-theme") ||
    (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.setAttribute("data-theme", savedTheme);

  function updateThemeBtn(t) {
    const btn = document.getElementById("theme-btn");
    if (!btn) return;
    const labels = {
      light: '☀️ <span class="hide-sm">Paper</span>',
      dark: '🌙 <span class="hide-sm">Midnight</span>',
      sepia: '📜 <span class="hide-sm">Sepia</span>',
      shadow: '🌌 <span class="hide-sm">Shadow</span>',
    };
    btn.innerHTML = labels[t] || t;
  }

  async function renderMermaidDiagrams(theme) {
    if (!window.mermaid) return;
    const isDark = theme === "dark" || theme === "shadow";
    mermaid.initialize({
      startOnLoad: false,
      theme: isDark ? "dark" : "neutral",
      securityLevel: "loose",
      flowchart: { curve: "basis", padding: 14 },
      themeVariables: isDark
        ? {
            primaryColor: "#1e293b",
            primaryTextColor: "#e6edf7",
            primaryBorderColor: "#6ea8fe",
            lineColor: "#94a3b8",
            secondaryColor: "#111827",
            tertiaryColor: "#0f172a",
          }
        : {
            primaryColor: "#eff6ff",
            primaryTextColor: "#141820",
            primaryBorderColor: "#3b5bdb",
            lineColor: "#475569",
          },
    });

    const nodes = document.querySelectorAll(".mermaid[data-mermaid-src]");
    for (let i = 0; i < nodes.length; i++) {
      const el = nodes[i];
      const src = el.getAttribute("data-mermaid-src");
      try {
        const { svg } = await mermaid.render("mmd-" + i + "-" + Date.now(), src);
        el.innerHTML = svg;
      } catch (e) {
        el.innerHTML = "<pre>" + src.replace(/</g, "&lt;") + "</pre>";
      }
    }
  }

  window.cycleTheme = function () {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    const next = THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length];
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("tss-theme", next);
    updateThemeBtn(next);
    renderMermaidDiagrams(next);
  };

  // 2. Sidebar (with Mobile Backdrop), Toast, Font Scale & Code Copy
  window.showToast = function (msg, kind) {
    document.querySelectorAll(".sync-toast").forEach((t) => t.remove());
    const toast = document.createElement("div");
    toast.className = "sync-toast" + (kind ? " toast-" + kind : "");
    toast.textContent = msg;
    document.body.appendChild(toast);
    setTimeout(() => {
      toast.classList.add("fade-out");
      setTimeout(() => toast.remove(), 260);
    }, 2400);
  };

  window.toggleSidebar = function () {
    const sb = document.getElementById("sidebar");
    const bd = document.getElementById("sidebar-backdrop");
    if (!sb) return;
    const isOpen = sb.classList.toggle("open");
    if (bd) bd.classList.toggle("open", isOpen);
    document.body.classList.toggle("nav-locked", isOpen);
  };
  window.closeSidebar = function () {
    const sb = document.getElementById("sidebar");
    const bd = document.getElementById("sidebar-backdrop");
    if (sb) sb.classList.remove("open");
    if (bd) bd.classList.remove("open");
    document.body.classList.remove("nav-locked");
  };

  window.openMobileToc = function () {
    const modal = document.getElementById("mobile-toc-modal");
    const body = document.getElementById("mobile-toc-body");
    const toc = document.querySelector(".toc");
    if (!modal || !body || !toc) return;
    body.innerHTML = toc.innerHTML;
    body.querySelectorAll("a[href^='#']").forEach((a) => {
      a.addEventListener("click", () => {
        window.closeMobileToc();
        const id = a.getAttribute("href").slice(1);
        const card = document.querySelector('.qa-card[data-qa-target="' + CSS.escape(id) + '"]');
        if (card && !card.classList.contains("qa-open")) {
          card.classList.add("qa-open");
          const btn = card.querySelector(".qa-question-btn");
          if (btn) {
            btn.setAttribute("aria-expanded", "true");
            const chev = btn.querySelector(".qa-chevron");
            if (chev) chev.textContent = "Hide ▴";
          }
        }
      });
    });
    modal.classList.add("open");
  };
  window.closeMobileToc = function () {
    const modal = document.getElementById("mobile-toc-modal");
    if (modal) modal.classList.remove("open");
  };

  window.adjustFontScale = function (delta) {
    const cur = Number(localStorage.getItem("tss-font-scale") || "1");
    const next = Math.min(1.24, Math.max(0.88, Math.round((cur + delta) * 100) / 100));
    localStorage.setItem("tss-font-scale", String(next));
    document.documentElement.style.setProperty("--reading-scale", String(next));
    window.showToast("Text size: " + Math.round(next * 100) + "%");
  };

  window.toggleReadingViewQuick = function () {
    const cur = document.body.getAttribute("data-reading-view") || "book";
    const next = cur === "qa" ? "book" : "qa";
    window.setReadingView(next);
    window.showToast(next === "qa" ? "💬 Switched to Q&A Study View" : "📖 Switched to Book View");
  };

  window.copyCode = function (btn) {
    const code = btn.closest(".code-block").querySelector("code").innerText;
    navigator.clipboard.writeText(code).then(() => {
      const old = btn.textContent;
      btn.textContent = "✓ Copied";
      setTimeout(() => {
        btn.textContent = old;
      }, 1400);
    });
  };

  // 3. Reading Progress Bar & Scroll-Spy TOC
  function initScrollAndToc() {
    const bar = document.getElementById("progress-bar");
    const tocLinks = Array.from(document.querySelectorAll(".toc a[href^='#']"));
    const sections = tocLinks
      .map((a) => document.getElementById(a.getAttribute("href").slice(1)))
      .filter(Boolean);

    function onScroll() {
      if (bar) {
        const h = document.documentElement;
        const pct = (h.scrollTop / (h.scrollHeight - h.clientHeight || 1)) * 100;
        bar.style.width = Math.min(100, Math.max(0, pct)) + "%";
      }
      const btt = document.getElementById("back-to-top");
      if (btt) btt.classList.toggle("visible", window.scrollY > 420);
      if (sections.length) {
        let current = sections[0].id;
        const y = window.scrollY + 110;
        for (const sec of sections) {
          if (sec.offsetTop <= y) current = sec.id;
        }
        tocLinks.forEach((a) => {
          a.classList.toggle("active", a.getAttribute("href") === "#" + current);
        });
      }
    }
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  // 4. Diagram Zoom Lightbox
  let lbZoom = 1;
  window.openDiagramLightbox = function (btn) {
    const card = btn.closest(".diagram-card");
    const svg = card ? card.querySelector(".mermaid svg") : null;
    const lb = document.getElementById("diagram-lightbox");
    const stage = document.getElementById("lightbox-stage");
    if (!svg || !lb || !stage) return;
    lbZoom = 1.25;
    stage.innerHTML = svg.outerHTML;
    const cloned = stage.querySelector("svg");
    if (cloned) {
      cloned.style.maxWidth = "none";
      cloned.style.transform = "scale(" + lbZoom + ")";
    }
    lb.classList.add("open");
  };
  window.closeDiagramLightbox = function () {
    const lb = document.getElementById("diagram-lightbox");
    if (lb) lb.classList.remove("open");
  };
  window.zoomLightbox = function (delta) {
    const svg = document.querySelector("#lightbox-stage svg");
    if (!svg) return;
    lbZoom = Math.min(2.6, Math.max(0.6, lbZoom + delta));
    svg.style.transform = "scale(" + lbZoom + ")";
  };

  // 5. Gauntlet Reveal-All Toggle + Auto-Open on Print
  window.toggleAllGauntlet = function (btn) {
    const drawers = document.querySelectorAll(".gauntlet-reveal");
    const anyClosed = Array.from(drawers).some((d) => !d.open);
    drawers.forEach((d) => (d.open = anyClosed));
    if (btn) btn.textContent = anyClosed ? "Collapse All Answers" : "Reveal All Answers";
  };
  window.addEventListener("beforeprint", () => {
    document.querySelectorAll(".gauntlet-reveal").forEach((d) => (d.open = true));
  });

  // 6. Mastery Tracker (Chapter + Homepage + Sidebar Sync)
  function getMastered() {
    try {
      return JSON.parse(localStorage.getItem(MASTERED_KEY) || "[]");
    } catch {
      return [];
    }
  }
  function saveMastered(list) {
    localStorage.setItem(MASTERED_KEY, JSON.stringify(Array.from(new Set(list))));
  }

  function syncMasteryUI() {
    const mastered = new Set(getMastered());
    const page = location.pathname.split("/").pop() || "index.html";

    // Track last visited chapter (ignore index & print)
    if (page && page !== "index.html" && page !== "print-all.html") {
      localStorage.setItem(LAST_READ_KEY, page);
    }

    // Sidebar ticks
    document.querySelectorAll(".sidebar .nav-link[href]").forEach((a) => {
      a.classList.toggle("mastered", mastered.has(a.getAttribute("href")));
    });

    // Chapter footer mastery button
    const btn = document.getElementById("mastery-toggle-btn");
    const card = document.getElementById("mastery-footer-card");
    if (btn && card) {
      const done = mastered.has(page);
      card.classList.toggle("mastered", done);
      btn.textContent = done ? "✓ Chapter Mastered (Undo)" : "Mark Chapter Mastered ✓";
      btn.className = done ? "btn" : "btn btn-primary";
    }

    // Homepage mastery progress + Resume CTA
    const rows = document.querySelectorAll(".chapter-row[href]");
    if (rows.length) {
      let doneCount = 0;
      rows.forEach((r) => {
        const isDone = mastered.has(r.getAttribute("href"));
        r.classList.toggle("mastered", isDone);
        if (isDone) doneCount++;
      });
      const pct = Math.round((doneCount / rows.length) * 100);
      const pctEl = document.getElementById("home-mastery-pct");
      const barEl = document.getElementById("home-mastery-bar");
      const cntEl = document.getElementById("home-mastery-count");
      if (pctEl) pctEl.textContent = pct + "%";
      if (barEl) barEl.style.width = pct + "%";
      if (cntEl) cntEl.textContent = doneCount + " / " + rows.length;

      const lastRead = localStorage.getItem(LAST_READ_KEY);
      const resumeBtn = document.getElementById("resume-reading-btn");
      if (resumeBtn && lastRead) {
        resumeBtn.href = lastRead;
        resumeBtn.textContent = "Continue Reading →";
      }
    }
  }

  window.toggleChapterMastery = function () {
    const page = location.pathname.split("/").pop();
    if (!page) return;
    const set = new Set(getMastered());
    if (set.has(page)) set.delete(page);
    else set.add(page);
    saveMastered(Array.from(set));
    syncMasteryUI();
    window.syncHunterRPG(true);
    window.showToast(set.has(page) ? "⚔️ +150 XP! Chapter Cleared!" : "Chapter mastery removed");
  };

  // 7. Homepage Target Company Loop Filter
  window.filterCompanyLoop = function (company, btn) {
    document.querySelectorAll(".loop-chip").forEach((c) => c.classList.remove("active"));
    if (btn) btn.classList.add("active");
    document.querySelectorAll(".chapter-row[data-companies]").forEach((row) => {
      const tags = (row.getAttribute("data-companies") || "").split(",");
      if (company === "all") {
        row.classList.remove("dimmed", "highlighted");
      } else if (tags.includes(company)) {
        row.classList.remove("dimmed");
        row.classList.add("highlighted");
      } else {
        row.classList.remove("highlighted");
        row.classList.add("dimmed");
      }
    });
  };

  // 8. Cmd+K Full-Text Search Modal
  window.openSearch = function () {
    const modal = document.getElementById("search-modal");
    const input = document.getElementById("search-input");
    if (!modal || !input) return;
    modal.classList.add("open");
    input.value = "";
    renderSearch("");
    setTimeout(() => input.focus(), 20);
  };
  window.closeSearch = function () {
    const modal = document.getElementById("search-modal");
    if (modal) modal.classList.remove("open");
  };

  function renderSearch(q) {
    const results = document.getElementById("search-results");
    if (!results || !window.SEARCH_INDEX) return;
    const query = q.trim().toLowerCase();
    if (!query) {
      results.innerHTML =
        '<div class="search-empty">Search any concept across all chapters — try <code>MVCC</code>, <code>Fencing Token</code>, <code>gRPC</code>, <code>Monotonic Stack</code>, or <code>S.C.A.L.E.</code></div>';
      return;
    }
    const matches = [];
    for (const doc of window.SEARCH_INDEX) {
      const hay = (doc.title + " " + doc.text).toLowerCase();
      const idx = hay.indexOf(query);
      if (idx !== -1) {
        const start = Math.max(0, idx - 60);
        const end = Math.min(doc.text.length, idx + 150);
        const snippet = doc.text.slice(start, end).replace(/\s+/g, " ");
        matches.push({ doc, snippet });
      }
    }
    if (!matches.length) {
      results.innerHTML =
        '<div class="search-empty">No matches for "' + query.replace(/</g, "&lt;") + '"</div>';
      return;
    }
    results.innerHTML = matches
      .slice(0, 12)
      .map(
        (m) =>
          '<a class="search-item" href="' +
          m.doc.url +
          '"><div class="search-item-title">' +
          m.doc.title +
          '</div><div class="search-item-snippet">...' +
          m.snippet.replace(/</g, "&lt;") +
          "...</div></a>"
      )
      .join("");
  }

  // 8.5 Spaced-Repetition Confidence Rating & Homepage Weak-Cards Deck
  function getSrsStore() {
    try {
      return JSON.parse(localStorage.getItem(SRS_KEY) || "{}");
    } catch {
      return {};
    }
  }
  function saveSrsStore(store) {
    localStorage.setItem(SRS_KEY, JSON.stringify(store));
  }

  function formatDueLabel(entry) {
    if (!entry) return "Unrated";
    const now = Date.now();
    const diffMs = entry.nextReviewAt - now;
    if (entry.rating === "again" || diffMs <= 0) return "Due Now";
    const days = Math.ceil(diffMs / 86400000);
    return days === 1 ? "Due in 1d" : "Due in " + days + "d";
  }

  function syncSrsCardUI() {
    const store = getSrsStore();
    document.querySelectorAll(".gauntlet-card[data-srs-card]").forEach((card) => {
      const cid = card.getAttribute("data-srs-card");
      const entry = store[cid];
      card.classList.remove("srs-state-again", "srs-state-hard", "srs-state-mastered");
      const badge = card.querySelector("[data-srs-badge]");
      card.querySelectorAll(".srs-btn").forEach((b) => {
        b.classList.toggle("active", Boolean(entry && b.getAttribute("data-rating") === entry.rating));
      });
      if (entry) {
        card.classList.add("srs-state-" + entry.rating);
        if (badge) {
          const labels = {
            again: "🔴 Again • Due Now",
            hard: "🟡 Hard • " + formatDueLabel(entry),
            mastered: "🟢 Mastered • " + formatDueLabel(entry),
          };
          badge.textContent = labels[entry.rating] || entry.rating;
          badge.className = "srs-pill " + entry.rating;
        }
      } else if (badge) {
        badge.textContent = "Unrated";
        badge.className = "srs-pill";
      }
    });
    renderWeakCardsDeck();
  }

  window.rateGauntletCard = function (cardId, rating) {
    const store = getSrsStore();
    const prev = store[cardId];
    const reps = prev ? (rating === "again" ? 0 : (prev.reps || 0) + 1) : 1;
    const baseDays = SRS_DAYS[rating] || 1;
    const intervalDays = rating === "mastered" ? Math.min(45, baseDays * Math.max(1, reps)) : baseDays;
    store[cardId] = {
      rating: rating,
      reps: reps,
      updatedAt: Date.now(),
      nextReviewAt: rating === "again" ? Date.now() : Date.now() + intervalDays * 86400000,
    };
    saveSrsStore(store);
    syncSrsCardUI();
    window.syncHunterRPG(true);
    const msgs = { again: "🔴 +5 XP • Added to Weak-Cards Deck", hard: "🟡 +15 XP • Rated Hard (Review in 3d)", mastered: "🟢 +40 XP • Mastered! (Next review in " + intervalDays + "d)" };
    window.showToast(msgs[rating] || "Saved rating");
  };

  window.setSrsDeckFilter = function (filter, btn) {
    srsDeckFilter = filter;
    const deck = document.getElementById("weak-cards-deck");
    if (deck) {
      deck.querySelectorAll("[data-srs-filter]").forEach((b) => b.classList.remove("active"));
      if (btn) btn.classList.add("active");
    }
    renderWeakCardsDeck();
  };

  window.resetAllSrsRatings = function () {
    localStorage.removeItem(SRS_KEY);
    syncSrsCardUI();
  };

  function renderWeakCardsDeck() {
    const listEl = document.getElementById("weak-cards-list");
    const statsEl = document.getElementById("srs-deck-stats");
    const resetBtn = document.getElementById("srs-reset-btn");
    if (!listEl || !statsEl || !window.GAUNTLET_INDEX) return;

    const store = getSrsStore();
    const now = Date.now();
    const indexMap = new Map(window.GAUNTLET_INDEX.map((c) => [c.id, c]));
    const rated = [];
    let againCnt = 0, hardCnt = 0, masteredCnt = 0, dueCnt = 0;

    for (const [id, entry] of Object.entries(store)) {
      const meta = indexMap.get(id);
      if (!meta) continue;
      if (entry.rating === "again") againCnt++;
      else if (entry.rating === "hard") hardCnt++;
      else if (entry.rating === "mastered") masteredCnt++;
      const isDue = entry.rating === "again" || entry.rating === "hard" || entry.nextReviewAt <= now;
      if (isDue) dueCnt++;
      rated.push({ meta, entry, isDue });
    }

    const totalCards = window.GAUNTLET_INDEX.length;
    statsEl.innerHTML =
      '<span class="srs-stat due">' + dueCnt + " Due / Weak</span>" +
      '<span class="srs-stat again">🔴 ' + againCnt + " Again</span>" +
      '<span class="srs-stat hard">🟡 ' + hardCnt + " Hard</span>" +
      '<span class="srs-stat mastered">🟢 ' + masteredCnt + " / " + totalCards + " Mastered</span>";

    if (resetBtn) resetBtn.style.display = rated.length ? "inline-flex" : "none";

    const filtered = rated
      .filter((item) => {
        if (srsDeckFilter === "again") return item.entry.rating === "again";
        if (srsDeckFilter === "hard") return item.entry.rating === "hard";
        if (srsDeckFilter === "all") return true;
        return item.isDue;
      })
      .sort((a, b) => {
        const prio = { again: 0, hard: 1, mastered: 2 };
        const pd = (prio[a.entry.rating] ?? 3) - (prio[b.entry.rating] ?? 3);
        return pd !== 0 ? pd : a.entry.nextReviewAt - b.entry.nextReviewAt;
      });

    if (!rated.length) {
      listEl.innerHTML =
        '<div class="review-empty">No Gauntlet cards rated yet — open any chapter\'s <strong>The Gauntlet</strong> and click <code>Again</code>, <code>Hard</code>, or <code>Mastered</code> to build your personal spaced-repetition weak-cards deck across all <strong>' +
        totalCards +
        "</strong> Tier-1 interview prompts.</div>";
      return;
    }

    if (!filtered.length) {
      listEl.innerHTML =
        '<div class="review-empty">🎉 Zero weak or overdue cards in this filter! Keep pushing through new chapter gauntlets.</div>';
      return;
    }

    listEl.innerHTML = filtered
      .slice(0, 14)
      .map((item) => {
        const { meta, entry } = item;
        const badgeLabel =
          entry.rating === "again"
            ? "🔴 Again • Review Now"
            : entry.rating === "hard"
            ? "🟡 Hard • " + formatDueLabel(entry)
            : "🟢 Mastered • " + formatDueLabel(entry);
        const safeTitle = meta.title.replace(/</g, "&lt;");
        const safeCh = meta.chapterTitle.replace(/</g, "&lt;");
        return (
          '<a class="review-card-row ' +
          entry.rating +
          '" href="' +
          meta.id +
          '">' +
          '<div class="review-card-left">' +
          '<span class="review-card-ch">' +
          safeCh +
          " • " +
          meta.qNum +
          "</span>" +
          '<span class="review-card-title">' +
          safeTitle +
          "</span>" +
          "</div>" +
          '<span class="srs-pill ' +
          entry.rating +
          '">' +
          badgeLabel +
          "</span>" +
          "</a>"
        );
      })
      .join("");
  }

  // 8.6 Persistent Top-Bar Interview Timer (25m / 45m)
  function loadTimerState() {
    try {
      const raw = JSON.parse(localStorage.getItem(TIMER_KEY) || "null");
      if (raw && typeof raw.durationSec === "number") return raw;
    } catch {}
    return { durationSec: 45 * 60, remainingSec: 45 * 60, running: false, endAtMs: 0 };
  }
  function saveTimerState(st) {
    localStorage.setItem(TIMER_KEY, JSON.stringify(st));
  }
  function chimeDone() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = 660;
      gain.gain.value = 0.08;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.35);
    } catch {}
  }

  function renderTimer() {
    const wrap = document.getElementById("interview-timer");
    const disp = document.getElementById("timer-display");
    const tog = document.getElementById("timer-toggle");
    if (!wrap || !disp || !tog) return;

    const st = loadTimerState();
    let rem = st.remainingSec;
    if (st.running) {
      rem = Math.max(0, Math.ceil((st.endAtMs - Date.now()) / 1000));
      if (rem <= 0) {
        st.running = false;
        st.remainingSec = 0;
        saveTimerState(st);
        chimeDone();
      }
    }

    const mm = String(Math.floor(rem / 60)).padStart(2, "0");
    const ss = String(rem % 60).padStart(2, "0");
    disp.textContent = mm + ":" + ss;
    tog.textContent = st.running ? "⏸" : "▶";
    wrap.classList.toggle("running", st.running);
    wrap.classList.toggle("warn", rem > 0 && rem <= 300 && st.running);
    wrap.classList.toggle("crit", rem === 0 || (rem <= 60 && st.running));
    wrap.querySelectorAll(".timer-preset").forEach((b) => {
      b.classList.toggle("active", Number(b.getAttribute("data-mins")) * 60 === st.durationSec);
    });
  }

  window.setInterviewTimer = function (mins) {
    const sec = mins * 60;
    saveTimerState({ durationSec: sec, remainingSec: sec, running: false, endAtMs: 0 });
    renderTimer();
  };
  window.toggleInterviewTimer = function () {
    const st = loadTimerState();
    if (st.running) {
      st.remainingSec = Math.max(0, Math.ceil((st.endAtMs - Date.now()) / 1000));
      st.running = false;
      st.endAtMs = 0;
    } else {
      if (st.remainingSec <= 0) st.remainingSec = st.durationSec;
      st.running = true;
      st.endAtMs = Date.now() + st.remainingSec * 1000;
    }
    saveTimerState(st);
    renderTimer();
  };
  window.resetInterviewTimer = function () {
    const st = loadTimerState();
    saveTimerState({ durationSec: st.durationSec, remainingSec: st.durationSec, running: false, endAtMs: 0 });
    renderTimer();
  };

  function initInterviewTimer() {
    renderTimer();
    if (timerInterval) clearInterval(timerInterval);
    timerInterval = setInterval(renderTimer, 500);
  }

  // 8.7 Always-Visible Top-Bar Calendar & Backlog Notification Engine
  window.syncPlannerNotifications = function () {
    const months = window.MASTER_PLAN_MONTHS;
    if (!months) return;
    let checks = {};
    try { checks = JSON.parse(localStorage.getItem(PLAN_KEY) || "{}"); } catch {}
    let activeMonth = Number(localStorage.getItem(PLAN_MONTH_KEY) || "0");
    if (!(activeMonth >= 1 && activeMonth <= 12)) {
      const now = new Date();
      activeMonth = now.getFullYear() < 2027 ? 1 : now.getFullYear() > 2027 ? 12 : now.getMonth() + 1;
    }

    const allTasks = months.flatMap((mo) => mo.tasks.map((t) => ({ ...t, month: mo.m })));
    const doneCnt = allTasks.filter((t) => checks[t.id]).length;
    const backlogCnt = allTasks.filter((t) => t.month < activeMonth && !checks[t.id]).length;
    const curObj = months[activeMonth - 1];
    const curLeft = curObj.tasks.filter((t) => !checks[t.id]).length;

    const bellBtn = document.getElementById("plan-bell-btn");
    const badge = document.getElementById("plan-badge");
    const dockBadge = document.getElementById("dock-plan-badge");
    if (bellBtn && badge) {
      bellBtn.classList.remove("has-backlog", "all-clear");
      if (backlogCnt > 0) {
        bellBtn.classList.add("has-backlog");
        badge.textContent = "!" + backlogCnt + " Backlog";
      } else if (curLeft > 0) {
        badge.textContent = curLeft + " due";
      } else {
        bellBtn.classList.add("all-clear");
        badge.textContent = "✓";
      }
    }
    if (dockBadge) {
      dockBadge.classList.remove("is-backlog", "is-done");
      if (backlogCnt > 0) {
        dockBadge.textContent = "!" + backlogCnt;
        dockBadge.classList.add("is-backlog");
      } else if (curLeft > 0) {
        dockBadge.textContent = String(curLeft);
      } else {
        dockBadge.textContent = "✓";
        dockBadge.classList.add("is-done");
      }
    }

    const bTitle = document.getElementById("home-plan-title");
    const bSub = document.getElementById("home-plan-sub");
    const bPill = document.getElementById("home-plan-pill");
    const banner = document.getElementById("home-plan-banner");
    if (bTitle && bSub && bPill && banner) {
      const target = new Date("2028-01-01T00:00:00");
      const days = Math.max(0, Math.ceil((target.getTime() - Date.now()) / 86400000));
      banner.classList.toggle("has-backlog", backlogCnt > 0);
      if (backlogCnt > 0) {
        bTitle.textContent = "⚠️ " + backlogCnt + " Backlog Item(s) Waiting • Active: Month " + activeMonth + " (" + curObj.label + ")";
        bSub.textContent = curLeft + " task(s) left in " + curObj.label + " • " + doneCnt + "/" + allTasks.length + " total milestones completed • " + days + " days to Jan 1, 2028 Apply Day.";
        bPill.textContent = "Clear Backlog →";
      } else {
        bTitle.textContent = "📅 Active Sprint: Month " + activeMonth + " (" + curObj.label + ") — " + (curLeft ? curLeft + " milestone(s) to finish" : "All caught up!");
        bSub.textContent = doneCnt + "/" + allTasks.length + " total milestones checked off • 0 Backlog • " + days + " days until Jan 1, 2028 Launch.";
        bPill.textContent = "Open Calendar (" + curLeft + " left) →";
      }
    }

    // Also refresh embedded Appendix D widget if present on current page
    const emb = document.getElementById("embedded-planner-mount");
    if (emb && window.renderMasterPlannerInto && !document.getElementById("planner-modal")?.classList.contains("open")) {
      window.renderMasterPlannerInto(emb);
    }
    if (window.syncHunterRPG) window.syncHunterRPG(true);
  };

  // 8.72 SOLO LEVELING [SYSTEM] RPG PROGRESSION ENGINE (Zero -> E-Rank -> S-Rank Monarch!)
  const RANKS = [
    { minXp: 0,     code: "E",  name: "E-Rank",         title: "Awakened Novice",      cls: "rank-e" },
    { minXp: 500,   code: "D",  name: "D-Rank",         title: "Dungeon Crawler",      cls: "rank-d" },
    { minXp: 1500,  code: "C",  name: "C-Rank",         title: "Systems Striker",      cls: "rank-c" },
    { minXp: 3200,  code: "B",  name: "B-Rank",         title: "Architecture Vanguard",cls: "rank-b" },
    { minXp: 5500,  code: "A",  name: "A-Rank",         title: "Senior Guild Ace (L5)",cls: "rank-a" },
    { minXp: 8500,  code: "S",  name: "S-Rank",         title: "Staff Monarch",        cls: "rank-s" },
    { minXp: 12000, code: "★",  name: "National Level", title: "Shadow Architect",     cls: "rank-n" },
  ];

  function updateDailyStreak() {
    const today = new Date().toISOString().slice(0, 10);
    let st = { count: 1, last: today };
    try {
      const raw = JSON.parse(localStorage.getItem(STREAK_KEY) || "null");
      if (raw && raw.last) {
        if (raw.last === today) st = raw;
        else {
          const prev = new Date(raw.last + "T00:00:00");
          const cur = new Date(today + "T00:00:00");
          const diffDays = Math.round((cur - prev) / 86400000);
          st = { count: diffDays === 1 ? (raw.count || 1) + 1 : 1, last: today };
        }
      }
    } catch {}
    localStorage.setItem(STREAK_KEY, JSON.stringify(st));
    return st.count;
  }

  function playLevelUpChime() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      [523.25, 659.25, 783.99, 1046.5].forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "triangle";
        osc.frequency.value = freq;
        const t = ctx.currentTime + idx * 0.08;
        gain.gain.setValueAtTime(0.06, t);
        gain.gain.exponentialRampToValueAtTime(0.001, t + 0.25);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(t);
        osc.stop(t + 0.26);
      });
    } catch {}
  }

  window.recordLabInteraction = function (widgetId) {
    if (!widgetId) return;
    let labs = [];
    try { labs = JSON.parse(localStorage.getItem(LABS_KEY) || "[]"); } catch {}
    if (!labs.includes(widgetId)) {
      labs.push(widgetId);
      localStorage.setItem(LABS_KEY, JSON.stringify(labs));
      window.syncHunterRPG(true);
      window.showToast("⚡ +30 XP! Interactive Lab Explored");
    }
  };

  function computeHunterState() {
    const mastered = getMastered();
    const srs = getSrsStore();
    let plan = {};
    try { plan = JSON.parse(localStorage.getItem(PLAN_KEY) || "{}"); } catch {}
    let labs = [];
    try { labs = JSON.parse(localStorage.getItem(LABS_KEY) || "[]"); } catch {}
    let aiQuests = {};
    try { aiQuests = JSON.parse(localStorage.getItem(AI_QUESTS_KEY) || "{}"); } catch {}
    let aiPapers = {};
    try { aiPapers = JSON.parse(localStorage.getItem(AI_PAPERS_KEY) || "{}"); } catch {}

    const QUEST_XP = { q1: 150, q2: 200, q3: 250, q4: 300, q5: 400, q6: 600 };
    const chXp = mastered.length * 150;
    let srsXp = 0, srsMastered = 0;
    for (const e of Object.values(srs)) {
      if (e.rating === "mastered") { srsXp += 40; srsMastered++; }
      else if (e.rating === "hard") srsXp += 15;
      else if (e.rating === "again") srsXp += 5;
    }
    const planDone = Object.values(plan).filter(Boolean).length;
    const planXp = planDone * 100;
    const labXp = labs.length * 30;
    const questDoneList = Object.entries(aiQuests).filter(([, v]) => v).map(([k]) => k);
    const questXp = questDoneList.reduce((acc, k) => acc + (QUEST_XP[k] || 200), 0);
    const paperCount = Object.values(aiPapers).filter(Boolean).length;
    const paperXp = paperCount * 25;

    const totalXp = chXp + srsXp + planXp + labXp + questXp + paperXp;
    const level = Math.floor(Math.sqrt(totalXp / 180)) + 1; // Smooth RPG curve: Lv1=0, Lv2=180, Lv5=2880, Lv10=14580
    const curLvlXp = Math.pow(level - 1, 2) * 180;
    const nxtLvlXp = Math.pow(level, 2) * 180;
    const lvlPct = Math.min(100, Math.round(((totalXp - curLvlXp) / Math.max(1, nxtLvlXp - curLvlXp)) * 100));

    let rank = RANKS[0];
    for (const r of RANKS) {
      if (totalXp >= r.minXp) rank = r;
    }

    // 5 Core RPG Attributes (0..100) computed from actual chapter/quest domains!
    const hasCh = (prefix) => mastered.filter((h) => h.startsWith(prefix)).length;
    const sysScore = Math.min(100, Math.round(((hasCh("01-") + hasCh("02-") + hasCh("03-") + hasCh("04-")) / 4) * 75 + (labs.filter((l) => ["cache-line", "latency-waterfall", "storage-engine", "consistent-hash", "motion-raft"].includes(l)).length * 5)));
    const algScore = Math.min(100, Math.round(((hasCh("05-") + hasCh("06-") + hasCh("07-") + hasCh("08-") + hasCh("09-") + hasCh("10-")) / 6) * 75 + Math.min(25, srsMastered * 2)));
    const arcScore = Math.min(100, Math.round(((hasCh("11-") + hasCh("12-") + hasCh("13-") + hasCh("14-") + hasCh("15-") + hasCh("16-") + hasCh("17-")) / 7) * 75 + (labs.filter((l) => ["rate-limiter", "scale-calc", "cache-stampede", "fanout-sim", "motion-request-flow"].includes(l)).length * 5)));
    const aiScore  = Math.min(100, Math.round(((hasCh("18-") + hasCh("19-") + hasCh("20-") + hasCh("21-") + hasCh("21b-")) / 5) * 45 + questDoneList.length * 7 + Math.min(15, paperCount)));
    const opsScore = Math.min(100, Math.round(((hasCh("22-") + hasCh("23-") + hasCh("24-") + hasCh("appendix-")) / 7) * 55 + Math.min(45, planDone * 2)));

    const achievements = [
      { id: "awaken",  icon: "⚡", name: "First Awakening",   desc: "Earn your first XP", unlocked: totalXp > 0 },
      { id: "labs",    icon: "🧪", name: "Lab Tactician",     desc: "Interact with 3+ Visual Labs", unlocked: labs.length >= 3 },
      { id: "srs",     icon: "🧠", name: "Gauntlet Breaker",  desc: "Master 10+ SRS Gauntlet cards", unlocked: srsMastered >= 10 },
      { id: "guild",   icon: "🤖", name: "AI Guild Initiate", desc: "Clear 1+ AI Research Quest", unlocked: questDoneList.length >= 1 },
      { id: "plan",    icon: "📅", name: "Iron Discipline",   desc: "Complete 5+ 1-Year Plan milestones", unlocked: planDone >= 5 },
      { id: "arch",    icon: "🏛️", name: "L5 Vanguard",       desc: "Master 10+ Chapters", unlocked: mastered.length >= 10 },
      { id: "arxiv",   icon: "📄", name: "ArXiv Pioneer",     desc: "Clear Boss Dungeon: arXiv Paper!", unlocked: Boolean(aiQuests.q6) },
      { id: "monarch", icon: "👑", name: "Shadow Monarch",    desc: "Reach S-Rank (8,500+ XP)", unlocked: totalXp >= 8500 },
    ];

    return {
      totalXp, level, curLvlXp, nxtLvlXp, lvlPct, rank,
      streak: updateDailyStreak(),
      counts: { mastered: mastered.length, srsMastered, planDone, labs: labs.length, quests: questDoneList.length, papers: paperCount },
      stats: [
        { k: "SYS", label: "Systems & OS", val: sysScore, col: "#38bdf8" },
        { k: "ALG", label: "DSA & Craft",  val: algScore, col: "#a78bfa" },
        { k: "ARC", label: "LLD & HLD",    val: arcScore, col: "#34d399" },
        { k: "AI",  label: "AI & Research",val: aiScore,  col: "#f472b6" },
        { k: "OPS", label: "Ops & Plan",   val: opsScore, col: "#fbbf24" },
      ],
      achievements,
    };
  }

  function triggerLevelUpBanner(oldLvl, newLvl, rank) {
    const el = document.getElementById("levelup-banner");
    if (!el) return;
    playLevelUpChime();
    el.innerHTML =
      '<div class="lvlup-kicker">[ SYSTEM NOTIFICATION ]</div>' +
      '<div class="lvlup-main">⚡ LEVEL UP! <span>Lv.' + oldLvl + " → Lv." + newLvl + "</span></div>" +
      '<div class="lvlup-sub">' + rank.name + " • " + rank.title + "</div>";
    el.classList.add("open");
    setTimeout(() => el.classList.remove("open"), 4200);
  }

  window.syncHunterRPG = function (announceLevelUp) {
    const st = computeHunterState();
    const prevLvl = Number(localStorage.getItem(LAST_LVL_KEY) || "0");
    if (announceLevelUp && prevLvl > 0 && st.level > prevLvl) {
      triggerLevelUpBanner(prevLvl, st.level, st.rank);
    }
    localStorage.setItem(LAST_LVL_KEY, String(st.level));

    // Top-bar Rank Pill
    const pill = document.getElementById("hunter-rank-pill");
    const rLet = document.getElementById("hud-rank-letter");
    const rLvl = document.getElementById("hud-lvl-txt");
    if (pill && rLet && rLvl) {
      pill.className = "btn rank-hud-btn " + st.rank.cls;
      rLet.textContent = st.rank.code;
      rLvl.textContent = "Lv." + st.level;
    }

    // Homepage Hunter Card
    const crest = document.getElementById("home-rank-crest");
    const title = document.getElementById("home-rank-title");
    const sub = document.getElementById("home-xp-sub");
    const xpBar = document.getElementById("home-xp-bar");
    const statWrap = document.getElementById("home-stat-bars");
    if (crest && title && sub && xpBar) {
      crest.className = "hunter-crest " + st.rank.cls;
      crest.textContent = st.rank.code;
      title.textContent = st.rank.name + " • " + st.rank.title;
      sub.textContent = "Level " + st.level + " • " + st.totalXp.toLocaleString() + " / " + st.nxtLvlXp.toLocaleString() + " XP • 🔥 " + st.streak + "d Streak";
      xpBar.style.width = st.lvlPct + "%";
    }
    if (statWrap) {
      statWrap.innerHTML = st.stats
        .map(
          (s) =>
            '<div class="h-stat-pill"><span>' + s.k + '</span><div class="h-stat-track"><div style="width:' +
            Math.max(4, s.val) + '%;background:' + s.col + '"></div></div><b>' + s.val + "</b></div>"
        )
        .join("");
    }

    // Refresh System Modal if currently open
    const modal = document.getElementById("system-modal");
    if (modal && modal.classList.contains("open")) renderSystemModalBody(st);
  };

  function renderSystemModalBody(st) {
    const body = document.getElementById("system-modal-body");
    if (!body) return;
    const nextRank = RANKS.find((r) => r.minXp > st.totalXp);
    const nextRankTxt = nextRank ? (nextRank.minXp - st.totalXp).toLocaleString() + " XP to " + nextRank.name + " (" + nextRank.title + ")" : "MAX RANK ACHIEVED — NATIONAL-LEVEL MONARCH!";

    const statRows = st.stats
      .map(
        (s) =>
          '<div class="sys-stat-row">' +
          '<div class="sys-stat-lbl"><strong>' + s.k + "</strong><span>" + s.label + "</span></div>" +
          '<div class="sys-stat-track"><div style="width:' + Math.max(4, s.val) + "%;background:" + s.col + '"></div></div>' +
          '<span class="sys-stat-val">' + s.val + "</span></div>"
      )
      .join("");

    const achHtml = st.achievements
      .map(
        (a) =>
          '<div class="sys-ach ' + (a.unlocked ? "unlocked" : "locked") + '">' +
          '<span class="sys-ach-ico">' + a.icon + "</span>" +
          '<div><strong>' + a.name + "</strong><small>" + a.desc + "</small></div></div>"
      )
      .join("");

    body.innerHTML =
      '<div class="sys-hero">' +
        '<div class="hunter-crest lg ' + st.rank.cls + '">' + st.rank.code + "</div>" +
        '<div style="flex:1;min-width:0;">' +
          '<div class="sys-rank-line">' + st.rank.name + " — " + st.rank.title + "</div>" +
          '<div class="sys-lvl-line">LEVEL <strong>' + st.level + "</strong> • " + st.totalXp.toLocaleString() + " Total XP • 🔥 " + st.streak + "-Day Streak</div>" +
          '<div class="mastery-bar-track xp-track" style="margin:8px 0 4px;"><div class="mastery-bar-fill xp-fill" style="width:' + st.lvlPct + '%"></div></div>' +
          '<div style="font-size:.75rem;color:var(--text-muted);font-family:var(--font-mono);">' + nextRankTxt + "</div>" +
        "</div>" +
      "</div>" +
      '<div class="sys-grid">' +
        '<div class="sys-panel"><h4>⚔️ Core Hunter Attributes</h4>' + statRows + "</div>" +
        '<div class="sys-panel"><h4>[!] Daily Quest — Train to Become Strong</h4>' +
          '<div class="sys-quest-list">' +
            '<div class="sys-q-item ' + (st.counts.mastered > 0 ? "done" : "") + '"><span>' + (st.counts.mastered > 0 ? "✓" : "○") + "</span> Clear Chapters (+150 XP each • " + st.counts.mastered + " cleared)</div>" +
            '<div class="sys-q-item ' + (st.counts.srsMastered > 0 ? "done" : "") + '"><span>' + (st.counts.srsMastered > 0 ? "✓" : "○") + "</span> Master Gauntlet SRS Cards (+40 XP • " + st.counts.srsMastered + " mastered)</div>" +
            '<div class="sys-q-item ' + (st.counts.labs > 0 ? "done" : "") + '"><span>' + (st.counts.labs > 0 ? "✓" : "○") + "</span> Explore Interactive Labs (+30 XP • " + st.counts.labs + " explored)</div>" +
            '<div class="sys-q-item ' + (st.counts.planDone > 0 ? "done" : "") + '"><span>' + (st.counts.planDone > 0 ? "✓" : "○") + "</span> Clear 1-Year Plan Milestones (+100 XP • " + st.counts.planDone + "/60)</div>" +
            '<div class="sys-q-item ' + (st.counts.quests > 0 ? "done" : "") + '"><span>' + (st.counts.quests > 0 ? "✓" : "○") + '</span> Clear AI Research Quests (+150–600 XP • ' + st.counts.quests + '/6)</div>' +
          "</div>" +
          '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;">' +
            '<a class="btn btn-primary" href="21b-ai-research-guild.html" style="font-size:.78rem;">⚔️ Enter AI Research Guild</a>' +
            '<button class="btn" type="button" onclick="activateShadowTheme()" style="font-size:.78rem;">🌌 Shadow Monarch Theme</button>' +
          "</div>" +
        "</div>" +
      "</div>" +
      '<div class="sys-panel" style="margin-top:14px;"><h4>🏆 Titles &amp; Achievements (' + st.achievements.filter((a) => a.unlocked).length + "/" + st.achievements.length + ')</h4><div class="sys-ach-grid">' + achHtml + "</div></div>";
  }

  window.openSystemModal = function () {
    const m = document.getElementById("system-modal");
    if (!m) return;
    renderSystemModalBody(computeHunterState());
    m.classList.add("open");
  };
  window.closeSystemModal = function () {
    const m = document.getElementById("system-modal");
    if (m) m.classList.remove("open");
  };
  window.activateShadowTheme = function () {
    document.documentElement.setAttribute("data-theme", "shadow");
    localStorage.setItem("tss-theme", "shadow");
    updateThemeBtn("shadow");
    renderMermaidDiagrams("shadow");
    window.showToast("🌌 Shadow Monarch Mode Activated!");
  };

  window.openPlannerModal = function () {
    const modal = document.getElementById("planner-modal");
    const body = document.getElementById("planner-modal-body");
    if (!modal || !body || !window.renderMasterPlannerInto) return;
    window.renderMasterPlannerInto(body);
    modal.classList.add("open");
  };
  window.closePlannerModal = function () {
    const modal = document.getElementById("planner-modal");
    if (modal) modal.classList.remove("open");
    window.syncPlannerNotifications();
  };

  // 8.75 Laptop <-> Phone Progress Sync (Magic Link + Sync Code + JSON Backup)
  function collectSyncPayload() {
    const data = {};
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith("tss-")) {
        data[k] = localStorage.getItem(k);
      }
    }
    return { v: 1, ts: Date.now(), data: data };
  }

  function encodeSyncCode(payload) {
    const json = JSON.stringify(payload);
    const bytes = new TextEncoder().encode(json);
    let bin = "";
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function decodeSyncCode(rawInput) {
    let str = (rawInput || "").trim();
    const hashIdx = str.indexOf("#sync=");
    if (hashIdx !== -1) str = str.slice(hashIdx + 6).trim();
    // Allow raw JSON paste too
    if (str.startsWith("{")) return JSON.parse(str);
    const b64 = str.replace(/-/g, "+").replace(/_/g, "/");
    const pad = b64 + "===".slice((b64.length + 3) % 4);
    const bin = atob(pad);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return JSON.parse(new TextDecoder().decode(bytes));
  }

  function restoreSyncPayload(payload) {
    const map = payload && payload.data ? payload.data : payload;
    if (!map || typeof map !== "object") throw new Error("Invalid sync data");
    let count = 0;
    for (const [k, v] of Object.entries(map)) {
      if (k.startsWith("tss-") && typeof v === "string") {
        localStorage.setItem(k, v);
        count++;
      }
    }
    if (!count) throw new Error("No Senior Signal progress keys found");
    // Refresh all live UI immediately
    const newTheme = localStorage.getItem("tss-theme");
    if (newTheme) {
      document.documentElement.setAttribute("data-theme", newTheme);
      updateThemeBtn(newTheme);
    }
    syncMasteryUI();
    syncSrsCardUI();
    window.syncPlannerNotifications();
    const savedV = localStorage.getItem(VIEW_KEY);
    if (savedV && document.getElementById("view-mode-bar")) window.setReadingView(savedV);
    return count;
  }

  function checkUrlHashSync() {
    if (location.hash && location.hash.startsWith("#sync=")) {
      try {
        const payload = decodeSyncCode(location.hash);
        const cnt = restoreSyncPayload(payload);
        history.replaceState(null, "", location.pathname + location.search);
        const toast = document.createElement("div");
        toast.className = "sync-toast";
        toast.textContent = "✓ Synced " + cnt + " progress stores from your other device!";
        document.body.appendChild(toast);
        setTimeout(() => toast.remove(), 4200);
      } catch (e) {
        console.warn("Sync hash ignored:", e);
      }
    }
  }

  window.openSyncModal = function () {
    const m = document.getElementById("sync-modal");
    const st = document.getElementById("sync-status");
    const inp = document.getElementById("sync-code-input");
    if (st) st.textContent = "";
    if (inp) inp.value = "";
    if (m) m.classList.add("open");
  };
  window.closeSyncModal = function () {
    const m = document.getElementById("sync-modal");
    if (m) m.classList.remove("open");
  };
  window.copyMagicSyncLink = function (btn) {
    const code = encodeSyncCode(collectSyncPayload());
    const base = location.href.split("#")[0];
    const link = base + "#sync=" + code;
    navigator.clipboard.writeText(link).then(() => {
      const st = document.getElementById("sync-status");
      if (st) { st.style.color = "var(--emerald)"; st.textContent = "✓ Magic Sync Link copied! Open it on your phone to sync in 1 tap."; }
      if (btn) { const old = btn.textContent; btn.textContent = "✓ Copied Link!"; setTimeout(() => (btn.textContent = old), 1600); }
    });
  };
  window.copySyncCode = function (btn) {
    const code = encodeSyncCode(collectSyncPayload());
    navigator.clipboard.writeText(code).then(() => {
      const st = document.getElementById("sync-status");
      if (st) { st.style.color = "var(--emerald)"; st.textContent = "✓ Sync Code copied! Paste it into Sync on your other device."; }
      if (btn) { const old = btn.textContent; btn.textContent = "✓ Copied!"; setTimeout(() => (btn.textContent = old), 1500); }
    });
  };
  window.downloadProgressJson = function () {
    const blob = new Blob([JSON.stringify(collectSyncPayload(), null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "the-senior-signal-progress.json";
    a.click();
    URL.revokeObjectURL(a.href);
  };
  window.importProgressJsonFile = function (input) {
    const file = input.files && input.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const st = document.getElementById("sync-status");
      try {
        const cnt = restoreSyncPayload(JSON.parse(String(reader.result || "{}")));
        if (st) { st.style.color = "var(--emerald)"; st.textContent = "✓ Imported " + cnt + " progress stores from JSON!"; }
      } catch (err) {
        if (st) { st.style.color = "var(--rose)"; st.textContent = "✕ Invalid backup JSON file."; }
      }
    };
    reader.readAsText(file);
  };
  window.applyPastedSyncCode = function () {
    const inp = document.getElementById("sync-code-input");
    const st = document.getElementById("sync-status");
    if (!inp || !inp.value.trim()) return;
    try {
      const cnt = restoreSyncPayload(decodeSyncCode(inp.value));
      if (st) { st.style.color = "var(--emerald)"; st.textContent = "✓ Restored " + cnt + " progress stores successfully!"; }
      inp.value = "";
    } catch {
      if (st) { st.style.color = "var(--rose)"; st.textContent = "✕ Could not decode sync code — copy the full link or code again."; }
    }
  };

  // 8.8 Dual Reading Mode: Book View <-> Q&A Study View (Non-Destructive DOM Wrapping!)
  function toInterviewQuestion(rawText) {
    const clean = rawText.replace(/#$/, "").trim();
    const stripped = clean.replace(/^(\d+(\.\d+)*\.?\s+)/, "").trim();
    if (!stripped) return clean;
    if (stripped.endsWith("?")) return stripped;
    if (/^Case Study\s+\d+\s*:/i.test(stripped)) {
      return "System Design Prompt — How would you architect: " + stripped.replace(/^Case Study\s+\d+\s*:\s*/i, "") + "?";
    }
    if (/^Blueprint\s+\d+/i.test(stripped)) {
      return "LLD Prompt — How would you design & code: " + stripped.replace(/^Blueprint\s+\d+[^:]*:\s*/i, "") + "?";
    }
    if (/^Building Block\s+\d+\s*:/i.test(stripped)) {
      return "Explain " + stripped.replace(/^Building Block\s+\d+\s*:\s*/i, "") + " — how does it work at scale?";
    }
    if (/^Example\s+\d+\s*:/i.test(stripped)) {
      return "Walk through a production implementation of: " + stripped.replace(/^Example\s+\d+\s*:\s*/i, "") + ".";
    }
    if (/^Archetype\s+\d+\s*:/i.test(stripped)) {
      return "Practical Coding Prompt — Implement: " + stripped.replace(/^Archetype\s+\d+\s*:\s*/i, "") + ".";
    }
    if (/^AI Case Study\s+[A-Z]\s*:/i.test(stripped)) {
      return "AI System Design Prompt — Architect: " + stripped.replace(/^AI Case Study\s+[A-Z]\s*:\s*/i, "") + "?";
    }
    if (/^(Why|How|What|When|Where)\b/i.test(stripped)) {
      return stripped + "?";
    }
    if (/\bvs\.?\b/i.test(stripped)) {
      return "Compare " + stripped + " — what are the exact Senior (L5) trade-offs?";
    }
    if (/Checklist/i.test(stripped)) {
      return "Self-Audit Check — " + stripped;
    }
    if (/The Interview Signal/i.test(stripped)) {
      return "What separates a Mid-Level (L4) answer from a Senior Strong-Hire (L5) answer in this topic?";
    }
    return "Explain " + stripped + " — how does it work under the hood and what fails in production?";
  }

  function initQaStudyView() {
    if (qaInitialized) return;
    const article = document.querySelector("main.content article");
    if (!article) return;
    qaInitialized = true;

    const children = Array.from(article.children);
    let qIdx = 0;
    let i = 0;

    while (i < children.length) {
      const el = children[i];
      const tag = el.tagName;
      // Leave special cards (30-sec Hook, Gauntlet cards, TL;DR card, Gauntlet bar) standalone
      const isHeading = tag === "H2" || tag === "H3";
      const isGauntletH2 = tag === "H2" && /gauntlet/i.test(el.textContent || "");

      if (!isHeading || isGauntletH2) {
        i++;
        continue;
      }

      // If this is an H2 immediately followed by an H3 (a container section header like "2. Core Mechanics"),
      // keep the H2 as a clean section divider and turn each H3 into its own crisp Q&A card!
      const nextEl = children[i + 1];
      if (tag === "H2" && nextEl && nextEl.tagName === "H3") {
        el.classList.add("qa-section-divider");
        i++;
        continue;
      }

      // Collect all content nodes belonging to this heading until next heading / special card / divider
      const bodyNodes = [];
      let j = i + 1;
      while (j < children.length) {
        const cur = children[j];
        if (
          cur.tagName === "H2" ||
          cur.tagName === "H3" ||
          cur.classList.contains("gauntlet-card") ||
          cur.classList.contains("gauntlet-bar") ||
          cur.classList.contains("tldr-card")
        ) {
          break;
        }
        // Stop before a trailing <hr> that separates major sections
        if (cur.tagName === "HR") {
          break;
        }
        bodyNodes.push(cur);
        j++;
      }

      if (!bodyNodes.length) {
        i++;
        continue;
      }

      qIdx++;
      const wrap = document.createElement("section");
      wrap.className = "qa-card qa-open";
      if (el.id) wrap.setAttribute("data-qa-target", el.id);

      const qPrompt = toInterviewQuestion(el.textContent || "");
      const qBtn = document.createElement("button");
      qBtn.type = "button";
      qBtn.className = "qa-question-btn";
      qBtn.setAttribute("aria-expanded", "true");
      qBtn.innerHTML =
        '<span class="qa-q-badge">Q' + qIdx + "</span>" +
        '<span class="qa-q-text">' + qPrompt.replace(/</g, "&lt;") + "</span>" +
        '<span class="qa-chevron">Hide ▴</span>';

      const ansWrap = document.createElement("div");
      ansWrap.className = "qa-answer-body";

      const ansTag = document.createElement("div");
      ansTag.className = "qa-answer-tag";
      ansTag.textContent = "A • Senior (L5) Deep-Dive Answer";

      // Insert wrapper right before the original heading, then move DOM nodes inside (preserves all event listeners!)
      el.parentNode.insertBefore(wrap, el);
      wrap.appendChild(qBtn);
      wrap.appendChild(el);
      ansWrap.appendChild(ansTag);
      bodyNodes.forEach((node) => ansWrap.appendChild(node));
      wrap.appendChild(ansWrap);

      qBtn.addEventListener("click", () => {
        const open = wrap.classList.toggle("qa-open");
        qBtn.setAttribute("aria-expanded", String(open));
        const chev = qBtn.querySelector(".qa-chevron");
        if (chev) chev.textContent = open ? "Hide ▴" : "Reveal Answer ▾";
        updateQuizToggleLabel();
      });

      i = j;
    }

    const cntPill = document.getElementById("qa-count-pill");
    if (cntPill) cntPill.textContent = qIdx + " Topic Q&As";

    // Auto-open Q&A card if user clicks a right-sidebar TOC link pointing inside it!
    document.querySelectorAll(".toc a[href^='#']").forEach((a) => {
      a.addEventListener("click", () => {
        const id = a.getAttribute("href").slice(1);
        const card = document.querySelector('.qa-card[data-qa-target="' + CSS.escape(id) + '"]');
        if (card && !card.classList.contains("qa-open")) {
          card.classList.add("qa-open");
          const btn = card.querySelector(".qa-question-btn");
          if (btn) {
            btn.setAttribute("aria-expanded", "true");
            const chev = btn.querySelector(".qa-chevron");
            if (chev) chev.textContent = "Hide ▴";
          }
        }
      });
    });

    const savedView = localStorage.getItem(VIEW_KEY) || "book";
    window.setReadingView(savedView);
  }

  function updateQuizToggleLabel() {
    const btn = document.getElementById("qa-quiz-toggle");
    if (!btn) return;
    const cards = Array.from(document.querySelectorAll(".qa-card"));
    const anyOpen = cards.some((c) => c.classList.contains("qa-open"));
    btn.textContent = anyOpen ? "🙈 Hide All (Quiz Mode)" : "👁 Show All Answers";
  }

  window.setReadingView = function (mode) {
    const view = mode === "qa" ? "qa" : "book";
    document.body.setAttribute("data-reading-view", view);
    localStorage.setItem(VIEW_KEY, view);
    document.querySelectorAll("[data-view-tab]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-view-tab") === view);
    });
    const ctrl = document.getElementById("qa-mode-controls");
    if (ctrl) ctrl.style.display = view === "qa" ? "flex" : "none";
    const dockQa = document.getElementById("dock-qa-btn");
    if (dockQa) dockQa.classList.toggle("active", view === "qa");
    updateQuizToggleLabel();
  };

  window.toggleAllQaAnswers = function () {
    const cards = Array.from(document.querySelectorAll(".qa-card"));
    const anyOpen = cards.some((c) => c.classList.contains("qa-open"));
    cards.forEach((c) => {
      c.classList.toggle("qa-open", !anyOpen);
      const btn = c.querySelector(".qa-question-btn");
      if (btn) {
        btn.setAttribute("aria-expanded", String(!anyOpen));
        const chev = btn.querySelector(".qa-chevron");
        if (chev) chev.textContent = !anyOpen ? "Hide ▴" : "Reveal Answer ▾";
      }
    });
    updateQuizToggleLabel();
  };

  // 9. Boot Everything on DOMContentLoaded
  window.addEventListener("DOMContentLoaded", () => {
    const savedScale = localStorage.getItem("tss-font-scale");
    if (savedScale) document.documentElement.style.setProperty("--reading-scale", savedScale);
    updateThemeBtn(savedTheme);
    initScrollAndToc();
    syncMasteryUI();
    syncSrsCardUI();
    initInterviewTimer();
    window.syncPlannerNotifications();

    const searchInput = document.getElementById("search-input");
    if (searchInput) searchInput.addEventListener("input", (e) => renderSearch(e.target.value));

    const modal = document.getElementById("search-modal");
    if (modal) modal.addEventListener("click", (e) => { if (e.target === modal) closeSearch(); });

    const pModal = document.getElementById("planner-modal");
    if (pModal) pModal.addEventListener("click", (e) => { if (e.target === pModal) closePlannerModal(); });

    const sModal = document.getElementById("sync-modal");
    if (sModal) sModal.addEventListener("click", (e) => { if (e.target === sModal) closeSyncModal(); });

    const tModal = document.getElementById("mobile-toc-modal");
    if (tModal) tModal.addEventListener("click", (e) => { if (e.target === tModal) closeMobileToc(); });

    const sysModal = document.getElementById("system-modal");
    if (sysModal) sysModal.addEventListener("click", (e) => { if (e.target === sysModal) closeSystemModal(); });

    const lb = document.getElementById("diagram-lightbox");
    if (lb) lb.addEventListener("click", (e) => { if (e.target === lb) closeDiagramLightbox(); });

    document.addEventListener("keydown", (e) => {
      const inField = ["INPUT", "TEXTAREA", "SELECT"].includes((document.activeElement || {}).tagName);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openSearch();
      } else if (e.key === "Escape") {
        closeSearch();
        closePlannerModal();
        closeSyncModal();
        closeSystemModal();
        closeMobileToc();
        closeSidebar();
        closeDiagramLightbox();
      } else if (!inField && !e.metaKey && !e.ctrlKey && !e.altKey) {
        const k = e.key.toLowerCase();
        if (k === "q" && document.getElementById("view-mode-bar")) window.toggleReadingViewQuick();
        else if (k === "p") window.openPlannerModal();
        else if (k === "s") window.openSystemModal();
      }
    });

    // Persist chapter checklist boxes
    const pageKey = "tss-checks:" + (location.pathname.split("/").pop() || "index");
    const checks = JSON.parse(localStorage.getItem(pageKey) || "{}");
    document.querySelectorAll(".checklist input[type='checkbox']").forEach((box, idx) => {
      if (checks[idx]) box.checked = true;
      box.addEventListener("change", () => {
        checks[idx] = box.checked;
        localStorage.setItem(pageKey, JSON.stringify(checks));
      });
    });

    if (window.hljs) {
      document.querySelectorAll("pre code:not(.ascii-art)").forEach((el) => hljs.highlightElement(el));
    }
    if (window.renderMathInElement) {
      renderMathInElement(document.body, {
        delimiters: [
          { left: "$$", right: "$$", display: true },
          { left: "$", right: "$", display: false },
        ],
        throwOnError: false,
      });
    }
    renderMermaidDiagrams(savedTheme);
    if (window.initInteractiveWidgets) {
      window.initInteractiveWidgets();
    }
    // Award +30 XP the first time user interacts with any Visual Lab / Motion Visualizer!
    document.querySelectorAll(".widget-mount[data-widget]").forEach((el) => {
      const wid = el.getAttribute("data-widget");
      el.addEventListener("click", () => window.recordLabInteraction(wid), { once: true });
    });
    initQaStudyView();
    checkUrlHashSync();
    window.syncPlannerNotifications();
    window.syncHunterRPG(false);
  });
})();
