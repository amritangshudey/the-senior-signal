#!/usr/bin/env python3
"""
Static Web Book Compiler for *The Senior Signal*.
Zero third-party Python dependencies.

Compiles pure Markdown chapters + ./site_src/{style.css,app.js,widgets.js}
into a flagship static web book under ./docs/ (offline-friendly & GitHub Pages ready):
  - Editorial Cover + Bento-Grid Homepage with Company Loop Filters & Mastery Tracker
  - Signature Chapter Hero Headers & Scroll-Spy TOC
  - Semantic Callouts & L4 vs. L5 Signal Diff Tables
  - Progressive-Disclosure "Think-First" Gauntlet Interview Cards
  - Embedded Samwho/Josh-Comeau-style Interactive Visual Labs
  - Dynamic Theme-Aware Mermaid Diagrams + Full-Screen Zoom Lightbox
  - Full-Text Cmd+K Search Index, Print-All PDF Edition, and AI-Ready llms.txt
"""

from __future__ import annotations

import html
import json
import math
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "site_src"
OUT_DIR = ROOT / "docs"

# Part metadata: (kicker, title, description, featured_bento, chapters)
# Chapter tuple: (md_rel, nav_title, html_name, chapter_num, companies, widget_anchor_tuple_or_None)
# widget_anchor: (heading_substring_to_inject_after, widget_id)
BOOK_SPEC = [
    (
        "Front Matter",
        "Orientation & Scoring Engine",
        "Decode how Google HC, Microsoft AA, Atlassian Values/Craft, Meta E5, and Amazon Bar Raisers actually grade Senior candidates.",
        False,
        [
            ("00-prologue/00-the-senior-bar-and-hiring-rubrics.md", "Prologue: The Senior Bar & Rubrics", "00-prologue.html", "00", ["google", "microsoft", "atlassian", "meta", "amazon"], None),
        ],
    ),
    (
        "Part I",
        "CS & Systems Fundamentals",
        "First-principles mechanics from the Linux kernel, CPU cache lines, and TCP sockets to B+ Trees, MVCC isolation, Raft consensus, and fencing tokens.",
        True,
        [
            ("01-cs-and-systems-fundamentals/01-os-concurrency-and-memory-models.md", "Ch 1: OS, Concurrency & Memory", "01-os-concurrency.html", "01", ["google", "microsoft", "atlassian", "meta"], ("CPU Caches", "cache-line")),
            ("01-cs-and-systems-fundamentals/02-networking-protocols-and-load-balancing.md", "Ch 2: Networking & Load Balancing", "02-networking.html", "02", ["google", "microsoft", "meta", "amazon"], ("TLS 1.3", "latency-waterfall")),
            ("01-cs-and-systems-fundamentals/03-database-and-storage-internals.md", "Ch 3: Database & Storage Internals", "03-databases.html", "03", ["google", "microsoft", "atlassian", "amazon"], ("B+ Trees vs. LSM-Trees", "storage-engine")),
            ("01-cs-and-systems-fundamentals/04-distributed-systems-primitives.md", "Ch 4: Distributed Systems Primitives", "04-distributed-systems.html", "04", ["google", "microsoft", "atlassian", "meta", "amazon"], [("Sharding & Consistent Hashing", "consistent-hash"), ("Consensus (Raft)", "motion-raft")]),
        ],
    ),
    (
        "Part II",
        "DSA: Pattern Mastery & Practical Craft",
        "Invariant-driven problem solving, amortized & hardware bounds, plus Atlassian/Stripe practical coding and 2026 PR code-review debugging.",
        False,
        [
            ("02-dsa-pattern-mastery/01-complexity-amortized-and-cache-locality.md", "Ch 5: Complexity, Amortized & Cache", "05-complexity-cache.html", "05", ["google", "meta"], None),
            ("02-dsa-pattern-mastery/02-linear-window-and-monotonic-patterns.md", "Ch 6: Linear, Window & Monotonic", "06-linear-window-monotonic.html", "06", ["google", "meta", "amazon", "microsoft"], ("Binary Search", "binary-search")),
            ("02-dsa-pattern-mastery/03-trees-tries-and-heaps.md", "Ch 7: Trees, Tries & Heaps", "07-trees-tries-heaps.html", "07", ["google", "meta", "microsoft", "amazon"], None),
            ("02-dsa-pattern-mastery/04-graphs-at-scale.md", "Ch 8: Graphs at Scale", "08-graphs-at-scale.html", "08", ["google", "meta", "amazon"], ("Master Graph Algorithm Selector", "pathfinding-grid")),
            ("02-dsa-pattern-mastery/05-dynamic-programming-and-greedy.md", "Ch 9: DP & Greedy Proofs", "09-dp-and-greedy.html", "09", ["google", "microsoft"], None),
            ("02-dsa-pattern-mastery/06-practical-engineering-coding.md", "Ch 10: Practical Coding & PR Review", "10-practical-coding-pr-review.html", "10", ["atlassian", "microsoft", "google", "meta"], None),
        ],
    ),
    (
        "Part III",
        "Low-Level Design & Machine Coding",
        "Pragmatic SOLID, thread-safe extensible APIs, testability, and Senior worked blueprints — including an Agent Tool-Gateway SDK.",
        False,
        [
            ("03-low-level-design-and-machine-coding/01-pragmatic-solid-and-interview-patterns.md", "Ch 11: Pragmatic SOLID & Patterns", "11-solid-patterns.html", "11", ["atlassian", "microsoft", "amazon"], None),
            ("03-low-level-design-and-machine-coding/02-concurrency-safe-apis-and-testing.md", "Ch 12: Concurrency-Safe APIs & Testing", "12-concurrency-apis.html", "12", ["atlassian", "microsoft", "google"], None),
            ("03-low-level-design-and-machine-coding/03-worked-senior-lld-blueprints.md", "Ch 13: Worked Senior LLD Blueprints", "13-lld-blueprints.html", "13", ["atlassian", "microsoft", "amazon"], ("Blueprint 1", "rate-limiter")),
        ],
    ),
    (
        "Part IV",
        "High-Level System Design",
        "The 45-minute L5 driving framework, back-of-the-envelope scale math, core distributed building blocks, and end-to-end global architectures.",
        False,
        [
            ("04-high-level-system-design/01-the-45-minute-l5-framework.md", "Ch 14: The 45-Min L5 Framework", "14-hld-framework.html", "14", ["google", "meta", "amazon", "microsoft", "atlassian"], [("Phase 2: Surgical Back-of-the-Envelope", "scale-calc"), ("Phase 4: High-Level Architecture", "motion-request-flow")]),
            ("04-high-level-system-design/02-core-distributed-building-blocks.md", "Ch 15: Core Building Blocks", "15-hld-building-blocks.html", "15", ["google", "meta", "amazon", "atlassian"], ("Caching & Stampede Defense", "cache-stampede")),
            ("04-high-level-system-design/03-case-studies-core-infrastructure.md", "Ch 16: Case Studies — Infra", "16-hld-infra-cases.html", "16", ["google", "microsoft", "amazon"], None),
            ("04-high-level-system-design/04-case-studies-global-products.md", "Ch 17: Case Studies — Products", "17-hld-product-cases.html", "17", ["meta", "atlassian", "google", "amazon"], ("Hybrid Fan-Out", "fanout-sim")),
        ],
    ),
    (
        "Part V",
        "AI Systems, LLMs & Agentic Architecture",
        "2026 mandatory pillar: KV-cache & inference economics, Hybrid ACL-aware RAG, durable MCP agents & sandboxing, prompt-injection security, and evals.",
        False,
        [
            ("05-ai-systems-and-agents/01-llm-inference-serving-and-economics.md", "Ch 18: LLM Inference & Economics", "18-llm-inference.html", "18", ["google", "microsoft", "meta"], [("Physics of Transformer Inference", "motion-llm-pipeline"), ("KV-Cache VRAM Math", "llm-economics")]),
            ("05-ai-systems-and-agents/02-production-rag-and-hybrid-search.md", "Ch 19: Production RAG & Hybrid Search", "19-production-rag.html", "19", ["google", "microsoft", "atlassian"], ("Hybrid Retrieval Funnel", "hybrid-rag")),
            ("05-ai-systems-and-agents/03-agentic-systems-tools-and-sandboxing.md", "Ch 20: Agentic Systems & Sandboxing", "20-agentic-systems.html", "20", ["google", "microsoft", "atlassian", "meta"], ("Tool Calling, MCP", "agent-tracer")),
            ("05-ai-systems-and-agents/04-ai-guardrails-evals-and-case-studies.md", "Ch 21: Guardrails, Evals & AI HLD", "21-ai-guardrails-evals.html", "21", ["google", "microsoft", "atlassian", "meta", "amazon"], None),
            ("05-ai-systems-and-agents/05-ai-research-and-publications-guild.md", "Ch 21B: AI Research Guild & Boss Quests", "21b-ai-research-guild.html", "21B", ["google", "microsoft", "meta", "amazon"], [("Transformer Architecture, Attention", "motion-llm-pipeline"), ("Stage 3 — Playable AI Research Quests", "ai-research-quests")]),
        ],
    ),
    (
        "Part VI",
        "Senior Tie-Breakers & Appendices",
        "Observability & incident triage, Security/AuthZ (OAuth2, OIDC, Google Zanzibar), L5 leadership stories, scale cheat sheets, and the 12-week battle plan.",
        False,
        [
            ("06-senior-tie-breakers/01-observability-debugging-and-incident-triage.md", "Ch 22: Observability & Incident Triage", "22-observability-triage.html", "22", ["google", "microsoft", "amazon"], ("Tail-Latency Amplification", "tail-latency")),
            ("06-senior-tie-breakers/02-security-authz-and-multi-tenancy.md", "Ch 23: Security, AuthZ & Zanzibar", "23-security-authz.html", "23", ["google", "atlassian", "microsoft"], None),
            ("06-senior-tie-breakers/03-senior-behavioral-and-leadership.md", "Ch 24: Senior Behavioral & Leadership", "24-behavioral-leadership.html", "24", ["google", "microsoft", "atlassian", "meta", "amazon"], None),
            ("appendices/A-latency-scale-and-math-cheatsheet.md", "Appendix A: Scale & LLM Math Sheet", "appendix-a-math.html", "A", ["google", "meta", "amazon"], None),
            ("appendices/B-complexity-and-pattern-selector.md", "Appendix B: Algorithm Pattern Selector", "appendix-b-patterns.html", "B", ["google", "meta"], None),
            ("appendices/C-12-week-battle-plan.md", "Appendix C: 12-Week Battle Plan", "appendix-c-plan.html", "C", ["google", "microsoft", "atlassian", "meta", "amazon"], None),
            ("appendices/D-1-year-research-networking-and-master-plan.md", "Appendix D: 1-Year Research & Master Plan (2027→2028)", "appendix-d-1yr-master-plan.html", "D", ["google", "microsoft", "atlassian", "meta", "amazon"], ("Master Timeline — Phase 1", "master-calendar")),
        ],
    ),
]

COMPANY_LABELS = {
    "google": "Google L5",
    "microsoft": "Microsoft L63",
    "atlassian": "Atlassian P40",
    "meta": "Meta E5",
    "amazon": "Amazon L6",
}


@dataclass
class ChapterMeta:
    part_kicker: str
    part_title: str
    md_rel: str
    nav_title: str
    html_name: str
    num: str
    companies: list[str]
    widget_anchor: tuple[str, str] | list[tuple[str, str]] | None
    exists: bool
    h1_title: str = ""
    epigraph: str = ""
    word_count: int = 0
    read_mins: int = 0
    headings: list[tuple[int, str, str]] = field(default_factory=list)
    body_html: str = ""
    plain_text: str = ""
    gauntlet_cards: list[dict[str, str]] = field(default_factory=list)


def slugify(text: str) -> str:
    clean = re.sub(r"`([^`]+)`", r"\1", text)
    clean = re.sub(r"<[^>]+>", "", clean)
    clean = re.sub(r"[^a-zA-Z0-9\s-]", "", clean).strip().lower()
    return re.sub(r"[-\s]+", "-", clean) or "section"


def build_md_link_map() -> dict[str, str]:
    m: dict[str, str] = {"README.md": "index.html", "./README.md": "index.html"}
    for _, _, _, _, chapters in BOOK_SPEC:
        for md_rel, _, html_name, _, _, _ in chapters:
            m[md_rel] = html_name
            m["./" + md_rel] = html_name
            m[Path(md_rel).name] = html_name
    return m


MD_LINK_MAP = build_md_link_map()


def format_inline_styles(s: str) -> str:
    s = s.replace(r"\*", "\x01STAR\x01")
    s = re.sub(r"\*\*\*([^*]+)\*\*\*", r"<strong><em>\1</em></strong>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    return s.replace("\x01STAR\x01", "*")


def format_inline(text: str) -> str:
    tokens: list[str] = []

    def stash(frag: str) -> str:
        idx = len(tokens)
        tokens.append(frag)
        return f"\x00TOK{idx}\x00"

    text = re.sub(
        r"`([^`]+)`",
        lambda m: stash(f"<code>{html.escape(m.group(1))}</code>"),
        text,
    )
    text = re.sub(
        r"(?<!\$)\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\$)",
        lambda m: stash(f'<span class="math-inline">${html.escape(m.group(1))}$</span>'),
        text,
    )

    def repl_link(m: re.Match[str]) -> str:
        label, href = m.group(1), m.group(2).strip()
        norm = href.lstrip("./")
        if href in MD_LINK_MAP:
            href = MD_LINK_MAP[href]
        elif norm in MD_LINK_MAP:
            href = MD_LINK_MAP[norm]
        elif Path(norm).name in MD_LINK_MAP:
            href = MD_LINK_MAP[Path(norm).name]
        inner = format_inline_styles(html.escape(label))
        return stash(f'<a href="{html.escape(href)}">{inner}</a>')

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", repl_link, text)
    escaped = format_inline_styles(html.escape(text))
    for idx, frag in enumerate(tokens):
        escaped = escaped.replace(f"\x00TOK{idx}\x00", frag)
    return escaped


def classify_callout(raw_lines: list[str]) -> tuple[str, str]:
    """Return (css_modifier, badge_label) for semantic blockquotes."""
    joined = " ".join(raw_lines).lower()
    if "30-second real-world hook" in joined:
        return "callout-hook", "⚡ 30-Second Real-World Hook"
    if any(k in joined for k in ("trap", "red flag", "warning", "bug", "avoid", "broken")):
        return "callout-trap", "⚠️ Production Trap"
    if any(k in joined for k in ("interview gold", "senior detail", "follow-up", "system design takeaway", "golden rule")):
        return "callout-gold", "★ Interview Gold"
    if any(k in joined for k in ("critical senior insight", "key reality check", "senior signal")):
        return "callout-signal", "◆ Senior Signal"
    if any(k in joined for k in ("math", "complexity", "quorum", "formula")):
        return "callout-math", "∑ First-Principles Math"
    return "callout-quote", "Editorial Note"


def render_code_block(code_str: str, lang: str) -> str:
    if lang == "mermaid":
        return (
            '<div class="diagram-card">'
            '<div class="diagram-toolbar">'
            '<span class="diagram-badge">◆ Architecture Diagram</span>'
            '<button class="diagram-zoom-btn" type="button" onclick="openDiagramLightbox(this)">⤢ Expand &amp; Zoom</button>'
            "</div>"
            f'<div class="mermaid" data-mermaid-src="{html.escape(code_str, quote=True)}">{html.escape(code_str)}</div>'
            "</div>"
        )
    lang_label = lang if lang else "diagram / layout"
    lang_cls = f"language-{html.escape(lang)}" if lang else "language-plaintext ascii-art"
    return (
        '<div class="code-block">'
        '<div class="code-header">'
        '<div class="code-header-left">'
        '<span class="code-dots"><span></span><span></span><span></span></span>'
        f'<span class="code-lang">{html.escape(lang_label)}</span>'
        "</div>"
        '<button class="copy-btn" type="button" onclick="copyCode(this)">Copy</button>'
        "</div>"
        f'<pre><code class="{lang_cls}">{html.escape(code_str)}</code></pre>'
        "</div>"
    )


def parse_list(lines: list[str], start: int) -> tuple[str, int]:
    n = len(lines)

    def get_item(idx: int) -> tuple[int, str, str] | None:
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", lines[idx])
        if not m:
            return None
        indent = len(m.group(1).replace("\t", "  "))
        kind = "ol" if m.group(2)[0].isdigit() else "ul"
        return indent, kind, m.group(3)

    def build_level(idx: int, base_indent: int, kind: str) -> tuple[str, int]:
        items: list[str] = []
        is_checklist = False
        while idx < n:
            if not lines[idx].strip():
                if idx + 1 < n:
                    nxt = get_item(idx + 1)
                    if nxt and nxt[0] >= base_indent:
                        idx += 1
                        continue
                    nxt_indent = len(lines[idx + 1]) - len(lines[idx + 1].lstrip())
                    if lines[idx + 1].strip() and nxt_indent > base_indent:
                        idx += 1
                        continue
                break
            info = get_item(idx)
            if not info:
                line_indent = len(lines[idx]) - len(lines[idx].lstrip())
                if items and line_indent > base_indent:
                    fence = re.match(r"^(`{3,})(.*)$", lines[idx].strip())
                    if fence:
                        ticks = fence.group(1)
                        lang = fence.group(2).strip().lower()
                        cl = []
                        idx += 1
                        while idx < n and not lines[idx].strip().startswith(ticks):
                            cl.append(lines[idx])
                            idx += 1
                        if idx < n:
                            idx += 1
                        # Dedent common leading whitespace inside list code block
                        non_empty = [len(x) - len(x.lstrip()) for x in cl if x.strip()]
                        trim = min(non_empty) if non_empty else 0
                        dedented = "\n".join(x[trim:] if len(x) >= trim else x for x in cl)
                        items[-1] = items[-1][:-5] + render_code_block(dedented, lang) + "</li>"
                        continue
                    items[-1] = items[-1][:-5] + " " + format_inline(lines[idx].strip()) + "</li>"
                    idx += 1
                    continue
                break
            indent, item_kind, content = info
            if indent < base_indent:
                break
            if indent > base_indent:
                sub_html, idx = build_level(idx, indent, item_kind)
                if items:
                    items[-1] = items[-1][:-5] + sub_html + "</li>"
                continue
            if item_kind != kind:
                break
            chk = re.match(r"^\[([ xX])\]\s+(.*)$", content)
            if chk:
                is_checklist = True
                checked = "checked" if chk.group(1).lower() == "x" else ""
                items.append(
                    f'<li class="task-item"><label><input type="checkbox" {checked} /> '
                    f'<span>{format_inline(chk.group(2))}</span></label></li>'
                )
            else:
                items.append(f"<li>{format_inline(content)}</li>")
            idx += 1

        cls = ' class="checklist"' if is_checklist else ""
        return f"<{kind}{cls}>{''.join(items)}</{kind}>", idx

    first = get_item(start)
    assert first is not None
    return build_level(start, first[0], first[1])


def parse_markdown_body(
    md_text: str,
    widget_anchor: tuple[str, str] | list[tuple[str, str]] | None = None,
    chapter_html: str = "",
    chapter_title: str = "",
) -> tuple[str, str, str, list[tuple[int, str, str]], list[dict[str, str]]]:
    """
    Parse Markdown into:
      (h1_title, epigraph, body_html, headings, gauntlet_cards)
    Automatically upgrades:
      - L4 vs L5 Signal Diff tables
      - Semantic Callouts & 30-Second Real-World Hooks
      - 60-Second Morning-of-Interview TL;DR Cheat Cards
      - Zoomable Mermaid Diagrams
      - Progressive-Disclosure Gauntlet Interview Cards + SRS Confidence Rating
      - Embedded Interactive Labs
    """
    lines = md_text.splitlines()
    h1_title = ""
    epigraph = ""
    i = 0
    n = len(lines)

    # Extract leading H1 and epigraph blockquote into the Signature Chapter Hero
    while i < n and not lines[i].strip():
        i += 1
    if i < n and lines[i].startswith("# "):
        h1_title = lines[i][2:].strip()
        i += 1
    while i < n and not lines[i].strip():
        i += 1
    if i < n and lines[i].strip().startswith(">"):
        ep_lines = []
        while i < n and lines[i].strip().startswith(">"):
            ep_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
            i += 1
        epigraph = " ".join(ep_lines).strip()
    while i < n and (not lines[i].strip() or re.match(r"^[-*_]{3,}$", lines[i].strip())):
        i += 1

    # Split remaining body into normal content vs Gauntlet questions
    headings: list[tuple[int, str, str]] = []
    gauntlet_cards: list[dict[str, str]] = []
    used_ids: dict[str, int] = {}

    def unique_id(text: str) -> str:
        base = slugify(text)
        cnt = used_ids.get(base, 0)
        used_ids[base] = cnt + 1
        return base if cnt == 0 else f"{base}-{cnt}"

    widget_anchors: list[tuple[str, str]] = (
        [] if widget_anchor is None else ([widget_anchor] if isinstance(widget_anchor, tuple) else list(widget_anchor))
    )

    def render_blocks(block_lines: list[str], allow_widget: bool = True) -> str:
        out: list[str] = []
        j = 0
        m = len(block_lines)
        injected_widgets: set[int] = set()
        in_gauntlet = False

        while j < m:
            line = block_lines[j]
            stripped = line.strip()
            if not stripped:
                j += 1
                continue
            if re.match(r"^[-*_]{3,}$", stripped):
                out.append("<hr />")
                j += 1
                continue

            # Display math $$
            if stripped.startswith("$$"):
                if stripped.endswith("$$") and len(stripped) > 4:
                    out.append(f'<div class="math-block">$${html.escape(stripped[2:-2].strip())}$$</div>')
                    j += 1
                    continue
                ml = []
                j += 1
                while j < m and not block_lines[j].strip().endswith("$$"):
                    ml.append(block_lines[j])
                    j += 1
                if j < m:
                    tail = block_lines[j].strip()[:-2].strip()
                    if tail:
                        ml.append(tail)
                    j += 1
                out.append(f'<div class="math-block">$${html.escape(chr(10).join(ml))}$$</div>')
                continue

            # Fenced code block / Mermaid
            fence = re.match(r"^(`{3,})(.*)$", stripped)
            if fence:
                ticks = fence.group(1)
                lang = fence.group(2).strip().lower()
                cl = []
                j += 1
                while j < m and not block_lines[j].strip().startswith(ticks):
                    cl.append(block_lines[j])
                    j += 1
                if j < m:
                    j += 1
                code_str = "\n".join(cl)
                if lang == "mermaid":
                    out.append(
                        '<div class="diagram-card">'
                        '<div class="diagram-toolbar">'
                        '<span class="diagram-badge">◆ Architecture Diagram</span>'
                        '<button class="diagram-zoom-btn" type="button" onclick="openDiagramLightbox(this)">⤢ Expand &amp; Zoom</button>'
                        "</div>"
                        f'<div class="mermaid" data-mermaid-src="{html.escape(code_str, quote=True)}">{html.escape(code_str)}</div>'
                        "</div>"
                    )
                else:
                    lang_label = lang if lang else "diagram / layout"
                    lang_cls = f"language-{html.escape(lang)}" if lang else "language-plaintext ascii-art"
                    out.append(
                        '<div class="code-block">'
                        '<div class="code-header">'
                        '<div class="code-header-left">'
                        '<span class="code-dots"><span></span><span></span><span></span></span>'
                        f'<span class="code-lang">{html.escape(lang_label)}</span>'
                        "</div>"
                        '<button class="copy-btn" type="button" onclick="copyCode(this)">Copy</button>'
                        "</div>"
                        f'<pre><code class="{lang_cls}">{html.escape(code_str)}</code></pre>'
                        "</div>"
                    )
                continue

            # Headings
            hm = re.match(r"^(#{1,4})\s+(.+)$", stripped)
            if hm:
                lvl = len(hm.group(1))
                raw_title = hm.group(2).strip()
                hid = unique_id(raw_title)

                # Detect start of Gauntlet section
                if lvl == 2:
                    in_gauntlet = "gauntlet" in raw_title.lower()

                # Detect 60-Second Morning-of-Interview TL;DR Cheat Card!
                if lvl in (2, 3) and "morning-of-interview tl;dr" in raw_title.lower():
                    c_end = j + 1
                    in_f = False
                    while c_end < m:
                        s_nxt = block_lines[c_end].strip()
                        if s_nxt.startswith("```"):
                            in_f = not in_f
                        elif not in_f and re.match(r"^#{1,3}\s+", s_nxt):
                            break
                        c_end += 1
                    card_body = render_blocks(block_lines[j + 1 : c_end], allow_widget=False)
                    headings.append((lvl, re.sub(r"[`*]", "", raw_title), hid))
                    out.append(
                        f'<section class="tldr-card" id="{hid}">'
                        '<div class="tldr-head">'
                        '<span class="tldr-badge">⚡ 60-Sec Exam Cram</span>'
                        f'<h3>{format_inline(raw_title)}</h3>'
                        "</div>"
                        f'<div class="tldr-body">{card_body}</div>'
                        "</section>"
                    )
                    j = c_end
                    continue

                # Detect Gauntlet Question card!
                if in_gauntlet and lvl == 3 and re.match(r"^Question\s+\d+", raw_title, re.I):
                    q_end = j + 1
                    in_f = False
                    while q_end < m:
                        s_nxt = block_lines[q_end].strip()
                        if s_nxt.startswith("```"):
                            in_f = not in_f
                        elif not in_f and re.match(r"^#{2,3}\s+", s_nxt):
                            break
                        q_end += 1
                    q_lines = block_lines[j + 1 : q_end]
                    headings.append((3, re.sub(r"[`*]", "", raw_title), hid))
                    out.append(render_gauntlet_card(raw_title, hid, q_lines))
                    j = q_end
                    continue

                if lvl in (2, 3):
                    headings.append((lvl, re.sub(r"[`*]", "", raw_title), hid))
                out.append(
                    f'<h{lvl} id="{hid}">{format_inline(raw_title)}<a class="anchor" href="#{hid}">#</a></h{lvl}>'
                )

                if lvl == 2 and in_gauntlet:
                    out.append(
                        '<div class="gauntlet-bar">'
                        '<span><strong>Think-First Mode:</strong> Read each prompt and sketch your approach for 2 minutes before revealing the L5 walkthrough.</span>'
                        '<button class="btn" type="button" onclick="toggleAllGauntlet(this)">Reveal All Answers</button>'
                        "</div>"
                    )

                # Inject interactive lab(s) right after matching section heading!
                if allow_widget and widget_anchors:
                    for w_idx, (anchor_substr, widget_id) in enumerate(widget_anchors):
                        if w_idx not in injected_widgets and anchor_substr.lower() in raw_title.lower():
                            out.append(f'<div class="widget-mount" data-widget="{html.escape(widget_id)}"></div>')
                            injected_widgets.add(w_idx)

                j += 1
                continue

            # Blockquote (Semantic Callout)
            if stripped.startswith(">"):
                bql = []
                while j < m and block_lines[j].strip().startswith(">"):
                    bql.append(re.sub(r"^>\s?", "", block_lines[j].strip()))
                    j += 1
                mod, tag = classify_callout(bql)
                inner_html = "<br />".join(format_inline(x) if x else "</p><p>" for x in bql)
                out.append(
                    f'<blockquote class="callout {mod}">'
                    f'<div class="callout-tag">{tag}</div>'
                    f"<p>{inner_html}</p></blockquote>"
                )
                continue

            # Table (with L4 vs L5 Signal Diff auto-detection)
            if "|" in line and j + 1 < m and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", block_lines[j + 1]):
                headers = [c.strip() for c in line.strip().strip("|").split("|")]
                align_cells = [c.strip() for c in block_lines[j + 1].strip().strip("|").split("|")]
                aligns = []
                for ac in align_cells:
                    if ac.startswith(":") and ac.endswith(":"):
                        aligns.append("center")
                    elif ac.endswith(":"):
                        aligns.append("right")
                    else:
                        aligns.append("left")
                j += 2
                rows = []
                while j < m and "|" in block_lines[j] and block_lines[j].strip():
                    rows.append([c.strip() for c in block_lines[j].strip().strip("|").split("|")])
                    j += 1
                hdr_joined = " ".join(headers).lower()
                is_signal = ("mid-level" in hdr_joined or "l4" in hdr_joined) and ("senior" in hdr_joined or "l5" in hdr_joined)
                wrap_cls = "table-wrap signal-diff" if is_signal else "table-wrap"
                th_html = "".join(
                    f'<th style="text-align:{aligns[k] if k < len(aligns) else "left"}">{format_inline(h)}</th>'
                    for k, h in enumerate(headers)
                )
                tr_html = "".join(
                    "<tr>"
                    + "".join(
                        f'<td style="text-align:{aligns[k] if k < len(aligns) else "left"}">{format_inline(c)}</td>'
                        for k, c in enumerate(r)
                    )
                    + "</tr>"
                    for r in rows
                )
                out.append(f'<div class="{wrap_cls}"><table><thead><tr>{th_html}</tr></thead><tbody>{tr_html}</tbody></table></div>')
                continue

            # Lists
            if re.match(r"^(\s*)([-*]|\d+\.)\s+", line):
                l_html, j = parse_list(block_lines, j)
                out.append(l_html)
                continue

            # Paragraph
            pl = [stripped]
            j += 1
            while j < m:
                nxt = block_lines[j].strip()
                if (
                    not nxt
                    or nxt.startswith("#")
                    or nxt.startswith(">")
                    or nxt.startswith("```")
                    or nxt.startswith("$$")
                    or re.match(r"^[-*_]{3,}$", nxt)
                    or re.match(r"^([-*]|\d+\.)\s+", nxt)
                    or ("|" in block_lines[j] and j + 1 < m and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", block_lines[j + 1]))
                ):
                    break
                pl.append(nxt)
                j += 1
            out.append(f"<p>{format_inline(' '.join(pl))}</p>")

        return "\n".join(out)

    def render_gauntlet_card(raw_title: str, hid: str, q_lines: list[str]) -> str:
        # Clean trailing --- divider inside q_lines
        while q_lines and (not q_lines[-1].strip() or re.match(r"^[-*_]{3,}$", q_lines[-1].strip())):
            q_lines.pop()

        qm = re.match(r"^(Question\s+\d+)\s*:\s*(.*)$", raw_title, re.I)
        q_num = qm.group(1) if qm else "Challenge"
        q_title = qm.group(2) if qm else raw_title

        # Separate Prompt lines (until first list item starting the walkthrough/probe)
        prompt_lines: list[str] = []
        answer_lines: list[str] = []
        split_found = False
        for ln in q_lines:
            if not split_found and re.match(r"^[-*]\s+\*\*", ln.strip()):
                split_found = True
            if split_found:
                answer_lines.append(ln)
            else:
                prompt_lines.append(ln)

        if not answer_lines:
            # Fallback if prompt wasn't followed by bullet list
            answer_lines = prompt_lines[1:]
            prompt_lines = prompt_lines[:1]

        # Optionally split out Curveball / Red Flags into dedicated second drawer!
        main_ans: list[str] = []
        curve_ans: list[str] = []
        in_curve = False
        for ln in answer_lines:
            if re.match(r"^[-*]\s+\*\*(Interviewer Curveball|Follow-[Uu]p|Red Flags)", ln.strip()):
                in_curve = True
            if in_curve:
                curve_ans.append(ln)
            else:
                main_ans.append(ln)

        prompt_html = render_blocks(prompt_lines, allow_widget=False)
        main_html = render_blocks(main_ans, allow_widget=False)
        curve_drawer = ""
        if curve_ans:
            curve_html = render_blocks(curve_ans, allow_widget=False)
            curve_drawer = (
                '<details class="gauntlet-reveal">'
                '<summary>🔥 Interviewer Curveballs &amp; Red Flags</summary>'
                f'<div class="gauntlet-reveal-body">{curve_html}</div>'
                "</details>"
            )

        card_id = f"{chapter_html}#{hid}" if chapter_html else hid
        clean_q_title = re.sub(r"[`*]", "", q_title).strip()
        if chapter_html:
            gauntlet_cards.append(
                {
                    "id": card_id,
                    "chapterUrl": chapter_html,
                    "chapterTitle": chapter_title or chapter_html,
                    "qNum": q_num,
                    "title": clean_q_title,
                }
            )

        esc_cid = html.escape(card_id, quote=True)
        return (
            f'<div class="gauntlet-card" id="{hid}" data-srs-card="{esc_cid}">'
            '<div class="gauntlet-head">'
            f'<div class="gauntlet-q-meta"><span class="gauntlet-badge">{html.escape(q_num)}</span>'
            f'<span class="srs-pill" data-srs-badge>Unrated</span></div>'
            f'<h3>{format_inline(q_title)}</h3>'
            "</div>"
            f'<div class="gauntlet-prompt">{prompt_html}</div>'
            '<details class="gauntlet-reveal">'
            '<summary>💡 Reveal Senior (L5) Walkthrough &amp; Trade-offs</summary>'
            f'<div class="gauntlet-reveal-body">{main_html}</div>'
            "</details>"
            f"{curve_drawer}"
            f'<div class="srs-bar">'
            '<span class="srs-prompt-lbl">Rate recall confidence:</span>'
            '<div class="srs-actions">'
            f'<button class="srs-btn srs-again" type="button" data-rating="again" onclick="rateGauntletCard(\'{esc_cid}\', \'again\')">🔴 Again <small>1d</small></button>'
            f'<button class="srs-btn srs-hard" type="button" data-rating="hard" onclick="rateGauntletCard(\'{esc_cid}\', \'hard\')">🟡 Hard <small>3d</small></button>'
            f'<button class="srs-btn srs-mastered" type="button" data-rating="mastered" onclick="rateGauntletCard(\'{esc_cid}\', \'mastered\')">🟢 Mastered <small>14d</small></button>'
            "</div>"
            "</div>"
            "</div>"
        )

    body_html = render_blocks(lines[i:], allow_widget=True)
    return h1_title, epigraph, body_html, headings, gauntlet_cards


def render_sidebar(all_chapters: list[ChapterMeta], active_html: str) -> str:
    parts_html = [
        '<div class="part-group">'
        '<div class="part-title">Book Home</div>'
        f'<a class="nav-link{" active" if active_html == "index.html" else ""}" href="index.html"><span>🏠 Cover &amp; Study Hub</span></a>'
        "</div>"
    ]
    for kicker, part_title, _, _, ch_specs in BOOK_SPEC:
        links = []
        for _, nav_title, html_name, _, _, _ in ch_specs:
            meta = next(c for c in all_chapters if c.html_name == html_name)
            if meta.exists:
                act = " active" if html_name == active_html else ""
                links.append(
                    f'<a class="nav-link{act}" href="{html_name}">'
                    f'<span>{html.escape(nav_title)}</span>'
                    '<span class="nav-check">✓</span></a>'
                )
            else:
                links.append(
                    f'<span class="nav-link planned"><span>{html.escape(nav_title)}</span>'
                    '<span class="pill-soon">Soon</span></span>'
                )
        parts_html.append(
            f'<div class="part-group"><div class="part-title">{html.escape(kicker)} — {html.escape(part_title)}</div>{"".join(links)}</div>'
        )
    return "".join(parts_html)


def render_topbar_timer() -> str:
    return (
        '<button class="btn rank-hud-btn" id="hunter-rank-pill" type="button" onclick="openSystemModal()" '
        'title="Open [SYSTEM] Hunter Status, XP, Stats &amp; Daily Quest">'
        '<span class="rank-emblem" id="hud-rank-letter">E</span>'
        '<span class="hud-lvl" id="hud-lvl-txt">Lv.1</span></button>'
        '<button class="btn plan-bell-btn" id="plan-bell-btn" type="button" onclick="openPlannerModal()" '
        'title="2027→2028 Study Calendar, Daily Checklist &amp; Backlog Notifications">'
        '<span class="btn-ico">📅</span><span class="hide-sm">Plan</span><span class="plan-badge" id="plan-badge">…</span></button>'
        '<button class="btn hide-mobile" id="sync-btn" type="button" onclick="openSyncModal()" '
        'title="Sync Progress Between Laptop &amp; Phone (Magic Link / Code / JSON)">☁️ Sync</button>'
        '<div class="interview-timer hide-tablet" id="interview-timer" title="Mock Interview Countdown Timer (persists across chapters)">'
        '<button class="timer-preset" type="button" data-mins="25" onclick="setInterviewTimer(25)">25m</button>'
        '<button class="timer-preset active" type="button" data-mins="45" onclick="setInterviewTimer(45)">45m</button>'
        '<span class="timer-display" id="timer-display">45:00</span>'
        '<button class="timer-ctrl" id="timer-toggle" type="button" onclick="toggleInterviewTimer()" title="Start / Pause Timer">▶</button>'
        '<button class="timer-ctrl" type="button" onclick="resetInterviewTimer()" title="Reset Timer">↺</button>'
        "</div>"
    )


def render_mobile_dock(is_chapter: bool) -> str:
    if is_chapter:
        return (
            '<nav class="mobile-dock" aria-label="Mobile Quick Navigation">'
            '<button class="dock-btn" type="button" onclick="toggleSidebar()"><span>☰</span><small>Chapters</small></button>'
            '<button class="dock-btn" type="button" onclick="openMobileToc()"><span>📑</span><small>Outline</small></button>'
            '<button class="dock-btn" type="button" onclick="openPlannerModal()"><span class="dock-ico-wrap">📅<b class="dock-badge" id="dock-plan-badge"></b></span><small>Plan</small></button>'
            '<button class="dock-btn" id="dock-qa-btn" type="button" onclick="toggleReadingViewQuick()"><span>💬</span><small>Q&amp;A</small></button>'
            '<button class="dock-btn" type="button" onclick="openSyncModal()"><span>☁️</span><small>Sync</small></button>'
            "</nav>"
        )
    return (
        '<nav class="mobile-dock" aria-label="Mobile Quick Navigation">'
        '<a class="dock-btn active" href="index.html"><span>🏠</span><small>Home</small></a>'
        '<button class="dock-btn" type="button" onclick="openPlannerModal()"><span class="dock-ico-wrap">📅<b class="dock-badge" id="dock-plan-badge"></b></span><small>Plan</small></button>'
        '<button class="dock-btn" type="button" onclick="openSearch()"><span>🔍</span><small>Search</small></button>'
        '<button class="dock-btn" type="button" onclick="openSyncModal()"><span>☁️</span><small>Sync</small></button>'
        '<button class="dock-btn" type="button" onclick="cycleTheme()"><span>🎨</span><small>Theme</small></button>'
        "</nav>"
    )


def shared_modals_and_scripts() -> str:
    return """
  <div class="sidebar-backdrop" id="sidebar-backdrop" onclick="closeSidebar()"></div>

  <button class="back-to-top" id="back-to-top" type="button" onclick="window.scrollTo({top:0,behavior:'smooth'})" aria-label="Back to top">↑</button>

  <div class="levelup-banner" id="levelup-banner" aria-live="polite"></div>

  <div class="modal-backdrop" id="system-modal">
    <div class="system-modal">
      <div class="system-modal-bar">
        <div style="display:flex;align-items:center;gap:10px;">
          <span class="sys-kicker">[ SYSTEM ]</span>
          <strong style="font-size:.96rem;letter-spacing:.04em;text-transform:uppercase;">Hunter Status &amp; Daily Quest</strong>
        </div>
        <button class="btn" type="button" onclick="closeSystemModal()">✕ Close</button>
      </div>
      <div class="system-modal-body" id="system-modal-body"></div>
    </div>
  </div>

  <div class="modal-backdrop" id="mobile-toc-modal">
    <div class="sync-modal">
      <div class="planner-modal-bar">
        <strong style="font-size:.95rem;">📑 On This Page</strong>
        <button class="btn" type="button" onclick="closeMobileToc()">✕ Close</button>
      </div>
      <div class="mobile-toc-body" id="mobile-toc-body"></div>
    </div>
  </div>

  <div class="modal-backdrop" id="sync-modal">
    <div class="sync-modal">
      <div class="planner-modal-bar">
        <div style="display:flex;align-items:center;gap:10px;">
          <span class="widget-pill">Laptop ↔ Phone</span>
          <strong style="font-size:.95rem;">Sync Study Progress &amp; Calendar Checkmarks</strong>
        </div>
        <button class="btn" type="button" onclick="closeSyncModal()">✕ Close</button>
      </div>
      <div class="sync-modal-body">
        <p style="margin:0 0 12px;font-size:.86rem;color:var(--text-secondary);">
          Transfers all <strong>60 Calendar milestones</strong>, <strong>115 SRS Gauntlet ratings</strong>, <strong>Mastered chapters</strong>, and <strong>Q&amp;A view preference</strong> with zero server login.
        </p>
        <div class="sync-actions-row">
          <button class="btn btn-primary" type="button" onclick="copyMagicSyncLink(this)">🔗 Copy 1-Tap Magic Sync Link</button>
          <button class="btn" type="button" onclick="copySyncCode(this)">📋 Copy Sync Code</button>
          <button class="btn" type="button" onclick="downloadProgressJson()">⬇ Backup JSON</button>
          <label class="btn" style="cursor:pointer;">⬆ Load JSON <input type="file" accept="application/json" style="display:none" onchange="importProgressJsonFile(this)" /></label>
        </div>
        <div style="margin-top:14px;">
          <label for="sync-code-input" style="display:block;font-size:.78rem;font-weight:700;color:var(--text-muted);margin-bottom:5px;text-transform:uppercase;letter-spacing:.05em;">Paste Sync Code or Magic Link From Other Device:</label>
          <textarea id="sync-code-input" class="sync-textarea" rows="3" placeholder="Paste sync code or https://...#sync=... link here..."></textarea>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:8px;gap:10px;flex-wrap:wrap;">
            <span id="sync-status" style="font-size:.8rem;color:var(--emerald);font-weight:600;"></span>
            <button class="btn btn-primary" type="button" onclick="applyPastedSyncCode()">✓ Restore Progress</button>
          </div>
        </div>
      </div>
    </div>
  </div>

  <div class="modal-backdrop" id="planner-modal">
    <div class="planner-modal">
      <div class="planner-modal-bar">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span class="widget-pill">2027 → 2028 Roadmap</span>
          <strong style="font-size:.96rem;">Interactive Study Calendar, Checklist &amp; Backlog</strong>
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          <a class="btn" href="appendix-d-1yr-master-plan.html" style="font-size:.76rem;">Full Guide ↗</a>
          <button class="btn" type="button" onclick="closePlannerModal()">✕ Close</button>
        </div>
      </div>
      <div class="planner-modal-body" id="planner-modal-body"></div>
    </div>
  </div>

  <div class="modal-backdrop" id="search-modal">
    <div class="search-modal">
      <div class="search-input-wrap">
        <span>🔍</span>
        <input id="search-input" type="text" placeholder="Search concepts, patterns, algorithms, failure modes..." autocomplete="off" />
        <span class="kbd">ESC</span>
      </div>
      <div id="search-results"></div>
    </div>
  </div>

  <div class="lightbox-backdrop" id="diagram-lightbox">
    <div class="lightbox-panel">
      <div class="lightbox-bar">
        <strong style="font-size:.88rem;">Architecture Diagram — Interactive Zoom</strong>
        <div style="display:flex;gap:8px;">
          <button class="btn" type="button" onclick="zoomLightbox(-0.2)">−</button>
          <button class="btn" type="button" onclick="zoomLightbox(0.2)">+</button>
          <button class="btn" type="button" onclick="closeDiagramLightbox()">✕ Close</button>
        </div>
      </div>
      <div class="lightbox-stage" id="lightbox-stage"></div>
    </div>
  </div>

  <script src="assets/search-index.js"></script>
  <script src="assets/gauntlet-index.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/highlight.js@11.10.0/lib/highlight.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
  <script src="assets/widgets.js"></script>
  <script src="assets/app.js"></script>
"""


def count_labs(chapters: list[ChapterMeta]) -> int:
    total = 0
    for c in chapters:
        if not c.widget_anchor:
            continue
        total += 1 if isinstance(c.widget_anchor, tuple) else len(c.widget_anchor)
    return total


def render_homepage(all_chapters: list[ChapterMeta]) -> str:
    live = [c for c in all_chapters if c.exists]
    total_words = sum(c.word_count for c in live)
    lab_count = count_labs(live)

    bento_cards: list[str] = []
    for kicker, part_title, part_desc, featured, ch_specs in BOOK_SPEC:
        part_chapters = [next(c for c in all_chapters if c.html_name == h) for _, _, h, _, _, _ in ch_specs]
        live_in_part = sum(1 for c in part_chapters if c.exists)
        status_cls = "live" if live_in_part > 0 else "soon"
        status_txt = f"{live_in_part}/{len(part_chapters)} Live" if live_in_part > 0 else "Coming Next"

        rows_html = []
        for ch in part_chapters:
            comp_attr = ",".join(ch.companies)
            if ch.exists:
                lab_pill = '<span class="sim-dot">⚡ Lab</span>' if ch.widget_anchor else ""
                rows_html.append(
                    f'<a class="chapter-row" href="{ch.html_name}" data-companies="{comp_attr}">'
                    f'<span class="ch-row-left"><span class="ch-check">✓</span><span>{html.escape(ch.nav_title)}</span></span>'
                    f'<span class="ch-row-meta">{lab_pill}<span>{ch.read_mins}m</span></span>'
                    "</a>"
                )
            else:
                rows_html.append(
                    f'<span class="chapter-row planned" data-companies="{comp_attr}">'
                    f'<span class="ch-row-left"><span class="ch-check"></span><span>{html.escape(ch.nav_title)}</span></span>'
                    '<span class="ch-row-meta"><span>Planned</span></span>'
                    "</span>"
                )

        feat_cls = " featured" if featured else ""
        bento_cards.append(
            f'<section class="part-card{feat_cls}">'
            '<div class="part-card-head">'
            f'<div><div class="part-kicker">{html.escape(kicker)}</div><h2>{html.escape(part_title)}</h2></div>'
            f'<span class="part-status {status_cls}">{status_txt}</span>'
            "</div>"
            f'<p class="part-desc">{html.escape(part_desc)}</p>'
            f'<div class="chapter-list">{"".join(rows_html)}</div>'
            "</section>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-title" content="Senior Signal" />
  <meta name="theme-color" content="#3b5bdb" />
  <title>The Senior Signal — First-Principles Systems, Algorithms &amp; Architecture</title>
  <link rel="stylesheet" href="assets/style.css" />
</head>
<body>
  <div id="progress-bar"></div>
  <header class="topbar">
    <a class="brand" href="index.html">
      <span class="brand-mark">L5</span>
      <span class="brand-name">The Senior Signal</span>
      <span class="brand-sub">Tier-1 Engineering Interview Manual</span>
    </a>
    <div class="topbar-actions">
      {render_topbar_timer()}
      <button class="btn" type="button" onclick="openSearch()" aria-label="Search">🔍 <span class="hide-sm">Search</span> <span class="kbd hide-mobile">⌘K</span></button>
      <a class="btn hide-mobile" href="print-all.html">🖨️ Full PDF</a>
      <button class="btn" id="theme-btn" type="button" onclick="cycleTheme()">☀️ Paper</button>
    </div>
  </header>

  <main class="home-shell">
    <section class="home-hero">
      <div class="hero-left">
        <div class="hero-kicker">◆ 2026 Edition • Senior / Staff Bar</div>
        <h1 class="hero-title">The <em>Senior</em> Signal</h1>
        <p class="hero-subtitle">
          First-principles systems, algorithms, architecture, and AI engineering — written for engineers targeting
          <strong>Google L5, Microsoft L63/64, Atlassian P40/50, Meta E5, and Amazon SDE III</strong>.
          No LeetCode fluff. Built with interactive labs, real production code, and Think-First interview gauntlets.
        </p>
        <div class="hero-cta-row">
          <a class="btn btn-primary" id="resume-reading-btn" href="00-prologue.html">Start Reading Prologue →</a>
          <button class="btn" type="button" onclick="openPlannerModal()">📅 2027→2028 Calendar &amp; Backlog</button>
          <a class="btn" href="01-os-concurrency.html">Jump to Systems (Ch 1)</a>
          <a class="btn" href="llms.txt">🤖 llms.txt</a>
        </div>
      </div>

      <div class="hero-right">
        <div class="mastery-card hunter-card" id="home-hunter-card">
          <div class="hunter-top">
            <div class="hunter-crest" id="home-rank-crest">E</div>
            <div class="hunter-id">
              <div class="hunter-sys-tag">[ SYSTEM • PLAYER STATUS ]</div>
              <div class="hunter-title" id="home-rank-title">E-Rank • Awakened Novice</div>
              <div class="hunter-sub" id="home-xp-sub">Level 1 • 0 / 200 XP • 🔥 1d Streak</div>
            </div>
          </div>
          <div class="mastery-bar-track xp-track">
            <div class="mastery-bar-fill xp-fill" id="home-xp-bar"></div>
          </div>
          <div class="hunter-mini-stats" id="home-stat-bars"></div>
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin:10px 0 12px;font-size:.8rem;color:var(--text-secondary);">
            <span>Chapters: <strong id="home-mastery-count">0 / {len(live)}</strong> (<span id="home-mastery-pct">0%</span>)</span>
            <button class="btn" type="button" onclick="openSystemModal()" style="padding:4px 10px;font-size:.76rem;">⚔️ Status &amp; Quests</button>
          </div>
          <div class="mastery-bar-track" style="height:5px;margin-bottom:12px;">
            <div class="mastery-bar-fill" id="home-mastery-bar"></div>
          </div>
          <div class="hero-stats-grid">
            <div class="stat-box"><div class="stat-num">{len(live)}</div><div class="stat-lbl">Chapters</div></div>
            <div class="stat-box"><div class="stat-num">{total_words // 1000}k+</div><div class="stat-lbl">Words</div></div>
            <div class="stat-box"><div class="stat-num">{lab_count}</div><div class="stat-lbl">Labs &amp; Motion</div></div>
          </div>
        </div>
      </div>
    </section>

    <section class="arcade-strip">
      <div class="arcade-head">
        <div>
          <div class="part-kicker">◆ Interactive Motion Explainers &amp; AI Research Guild</div>
          <h2 class="review-deck-title">Playable Dungeons &amp; Animated Visuals</h2>
        </div>
        <button class="btn" type="button" onclick="openSystemModal()" style="font-size:.78rem;">⚔️ View Rank &amp; Achievements</button>
      </div>
      <div class="arcade-grid">
        <a class="arcade-card arcade-boss" href="21b-ai-research-guild.html">
          <span class="arcade-tag">⚔️ AI GUILD • 6 QUESTS</span>
          <strong>AI Research Guild: Curriculum, 24 Papers &amp; Boss Quests</strong>
          <span>From Karpathy/CS336 &amp; arXiv Vault → arXiv Preprint Boss Dungeon (+1,900 XP)</span>
        </a>
        <a class="arcade-card" href="18-llm-inference.html#21-the-physics-of-transformer-inference-prefill-vs-decode">
          <span class="arcade-tag">🎬 ANIMATED MOTION</span>
          <strong>Transformer Prefill vs. Decode &amp; KV-Cache Flow</strong>
          <span>Watch parallel prefill saturate Tensor Cores vs. memory-bound decode streaming</span>
        </a>
        <a class="arcade-card" href="04-distributed-systems.html#24-consensus-raft-safe-distributed-locking-fencing-tokens">
          <span class="arcade-tag">🎬 ANIMATED MOTION</span>
          <strong>Raft Leader Election &amp; Split-Brain Simulator</strong>
          <span>Kill the Leader mid-heartbeat &amp; watch Election Timeouts + Quorum recovery live</span>
        </a>
        <a class="arcade-card" href="14-hld-framework.html#phase-4-high-level-architecture-v1-minutes-1524">
          <span class="arcade-tag">🎬 ANIMATED MOTION</span>
          <strong>End-to-End Request Packet Lifecycle</strong>
          <span>Follow a live packet through Anycast → Envoy → Singleflight → Redis → Postgres</span>
        </a>
      </div>
    </section>

    <section class="plan-banner" id="home-plan-banner" onclick="openPlannerModal()" role="button" tabindex="0">
      <div class="plan-banner-left">
        <span class="plan-banner-icon">🔔</span>
        <div>
          <div class="plan-banner-title" id="home-plan-title">Loading your 2027 → Jan 1, 2028 Master Schedule…</div>
          <div class="plan-banner-sub" id="home-plan-sub">Track monthly milestones, research/publication deadlines, and unfinished backlog items.</div>
        </div>
      </div>
      <div class="plan-banner-right">
        <span class="plan-banner-pill" id="home-plan-pill">Open Calendar →</span>
      </div>
    </section>

    <section class="review-deck" id="weak-cards-deck">
      <div class="review-deck-head">
        <div>
          <div class="part-kicker">◆ Spaced-Repetition Active Recall</div>
          <h2 class="review-deck-title">Due for Review — Weak-Cards Deck</h2>
        </div>
        <div class="review-deck-stats" id="srs-deck-stats"></div>
      </div>
      <div class="review-deck-controls">
        <div class="loop-chips">
          <button class="loop-chip active" type="button" data-srs-filter="due" onclick="setSrsDeckFilter('due', this)">Due &amp; Weak</button>
          <button class="loop-chip" type="button" data-srs-filter="again" onclick="setSrsDeckFilter('again', this)">🔴 Again</button>
          <button class="loop-chip" type="button" data-srs-filter="hard" onclick="setSrsDeckFilter('hard', this)">🟡 Hard</button>
          <button class="loop-chip" type="button" data-srs-filter="all" onclick="setSrsDeckFilter('all', this)">All Rated</button>
        </div>
        <button class="btn" id="srs-reset-btn" type="button" onclick="resetAllSrsRatings()" style="display:none;font-size:.78rem;">Reset SRS</button>
      </div>
      <div class="review-deck-list" id="weak-cards-list"></div>
    </section>

    <div class="loop-section">
      <div class="loop-title">Highlight Priority Chapters By Target Company Loop</div>
      <div class="loop-chips">
        <button class="loop-chip active" type="button" onclick="filterCompanyLoop('all', this)">All Loops</button>
        <button class="loop-chip" type="button" onclick="filterCompanyLoop('google', this)">Google L5</button>
        <button class="loop-chip" type="button" onclick="filterCompanyLoop('microsoft', this)">Microsoft L63/64</button>
        <button class="loop-chip" type="button" onclick="filterCompanyLoop('atlassian', this)">Atlassian P40/50</button>
        <button class="loop-chip" type="button" onclick="filterCompanyLoop('meta', this)">Meta E5</button>
        <button class="loop-chip" type="button" onclick="filterCompanyLoop('amazon', this)">Amazon L6</button>
      </div>
    </div>

    <div class="bento-grid">
      {"".join(bento_cards)}
    </div>
  </main>

  {render_mobile_dock(False)}
  {shared_modals_and_scripts()}
</body>
</html>
"""


def render_chapter_page(
    ch: ChapterMeta,
    all_chapters: list[ChapterMeta],
    prev_ch: ChapterMeta | None,
    next_ch: ChapterMeta | None,
) -> str:
    sidebar_html = render_sidebar(all_chapters, ch.html_name)
    toc_links = "".join(
        f'<a class="lvl-{lvl}" href="#{hid}">{html.escape(label)}</a>'
        for lvl, label, hid in ch.headings
    )
    company_pills = "".join(
        f'<span class="company-pill">{html.escape(COMPANY_LABELS[c])}</span>'
        for c in ch.companies
        if c in COMPANY_LABELS
    )
    epigraph_html = f'<p class="chapter-epigraph">{format_inline(ch.epigraph)}</p>' if ch.epigraph else ""

    prev_html = (
        f'<a class="pager-card prev" href="{prev_ch.html_name}">'
        '<span class="pager-label">← Previous Chapter</span>'
        f'<span class="pager-title">{html.escape(prev_ch.nav_title)}</span></a>'
        if prev_ch
        else '<a class="pager-card prev" href="index.html"><span class="pager-label">← Back</span><span class="pager-title">Book Cover &amp; Study Hub</span></a>'
    )
    next_html = (
        f'<a class="pager-card next" href="{next_ch.html_name}">'
        '<span class="pager-label">Next Chapter →</span>'
        f'<span class="pager-title">{html.escape(next_ch.nav_title)}</span></a>'
        if next_ch
        else "<div></div>"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-title" content="Senior Signal" />
  <meta name="theme-color" content="#3b5bdb" />
  <title>{html.escape(ch.h1_title or ch.nav_title)} — The Senior Signal</title>
  <link rel="stylesheet" href="assets/style.css" />
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/highlight.js@11.10.0/styles/tokyo-night-dark.min.css" />
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css" />
</head>
<body>
  <div id="progress-bar"></div>
  <header class="topbar">
    <div class="topbar-left">
      <button class="btn menu-toggle" type="button" onclick="toggleSidebar()" aria-label="Chapters">☰ <span class="hide-sm">Chapters</span></button>
      <a class="brand" href="index.html">
        <span class="brand-mark">L5</span>
        <span class="brand-name">The Senior Signal</span>
        <span class="brand-sub">{html.escape(ch.part_kicker)}</span>
      </a>
    </div>
    <div class="topbar-actions">
      {render_topbar_timer()}
      <button class="btn" type="button" onclick="openSearch()" aria-label="Search">🔍 <span class="hide-sm">Search</span> <span class="kbd hide-mobile">⌘K</span></button>
      <a class="btn hide-mobile" href="print-all.html" title="Full Book Printable PDF Edition">🖨️ Full PDF</a>
      <button class="btn" id="theme-btn" type="button" onclick="cycleTheme()">☀️ Paper</button>
    </div>
  </header>

  <div class="layout">
    <aside class="sidebar" id="sidebar">{sidebar_html}</aside>

    <main class="content">
      <header class="chapter-hero">
        <div class="chapter-watermark">{html.escape(ch.num)}</div>
        <div class="chapter-kicker">◆ {html.escape(ch.part_kicker)} • {html.escape(ch.part_title)}</div>
        <h1>{format_inline(ch.h1_title or ch.nav_title)}</h1>
        {epigraph_html}
        <div class="chapter-meta-bar">
          <span>⏱ ~{ch.read_mins} min read</span>
          <span>•</span>
          <span>{ch.word_count:,} words</span>
          <span>•</span>
          {company_pills}
        </div>
      </header>

      <div class="view-mode-bar" id="view-mode-bar">
        <div class="view-mode-tabs" role="tablist" aria-label="Reading Mode">
          <button class="view-tab active" type="button" data-view-tab="book" onclick="setReadingView('book')">📖 Book View</button>
          <button class="view-tab" type="button" data-view-tab="qa" onclick="setReadingView('qa')">💬 Q&amp;A Study View</button>
        </div>
        <div class="view-bar-right">
          <div class="qa-mode-controls" id="qa-mode-controls">
            <span class="qa-count-pill" id="qa-count-pill"></span>
            <button class="btn" id="qa-quiz-toggle" type="button" onclick="toggleAllQaAnswers()">🙈 Quiz Mode</button>
          </div>
          <div class="font-controls" title="Adjust reading text size">
            <button class="font-btn" type="button" onclick="adjustFontScale(-0.08)" aria-label="Decrease font size">A−</button>
            <button class="font-btn" type="button" onclick="adjustFontScale(0.08)" aria-label="Increase font size">A+</button>
          </div>
        </div>
      </div>

      <article>
        {ch.body_html}
      </article>

      <div class="mastery-footer-card" id="mastery-footer-card">
        <div>
          <strong style="display:block;font-size:.95rem;">Finished the Gauntlet &amp; Checklist?</strong>
          <span style="font-size:.83rem;color:var(--text-secondary);">Track your progress across all 24 Senior interview chapters locally in your browser.</span>
        </div>
        <button class="btn btn-primary" id="mastery-toggle-btn" type="button" onclick="toggleChapterMastery()">Mark Chapter Mastered ✓</button>
      </div>

      <nav class="chapter-pager">
        {prev_html}
        {next_html}
      </nav>
    </main>

    <aside class="toc">
      <div class="toc-title">On This Page</div>
      {toc_links or '<span style="color:var(--text-muted)">Overview</span>'}
    </aside>
  </div>

  {render_mobile_dock(True)}
  {shared_modals_and_scripts()}
</body>
</html>
"""


def render_print_all(live_chapters: list[ChapterMeta]) -> str:
    sections = []
    for idx, ch in enumerate(live_chapters):
        cls = "print-chapter-break" if idx > 0 else ""
        # Pre-open all Gauntlet details in the printable edition
        expanded_body = ch.body_html.replace('<details class="gauntlet-reveal">', '<details class="gauntlet-reveal" open>')
        sections.append(
            f'<section class="{cls}">'
            f'<h1>{format_inline(ch.h1_title or ch.nav_title)}</h1>'
            f'{f"<blockquote class=callout><p>{format_inline(ch.epigraph)}</p></blockquote>" if ch.epigraph else ""}'
            f"{expanded_body}</section>"
        )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>The Senior Signal — Full Printable PDF Edition</title>
  <link rel="stylesheet" href="assets/style.css" />
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/highlight.js@11.10.0/styles/tokyo-night-dark.min.css" />
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css" />
</head>
<body>
  <header class="topbar">
    <a class="brand" href="index.html"><span class="brand-mark">L5</span><span>The Senior Signal — Printable Edition</span></a>
    <div class="topbar-actions">
      <a class="btn" href="index.html">← Back to Reader</a>
      <button class="btn btn-primary" type="button" onclick="window.print()">🖨️ Print / Save as PDF</button>
    </div>
  </header>
  <main class="content" style="max-width:920px;">
    <article>{"".join(sections)}</article>
  </main>
  {shared_modals_and_scripts()}
</body>
</html>
"""


def generate_llms_txt(live_chapters: list[ChapterMeta]) -> str:
    lines = [
        "# The Senior Signal — First-Principles Systems, Algorithms & Architecture",
        "",
        "> Practical field manual for Tier-1 Senior Software Engineer interviews (Google L5, Microsoft L63/64, Atlassian P40/50, Meta E5, Amazon L6).",
        "",
        "## Live Chapters",
    ]
    for ch in live_chapters:
        lines.append(f"- [{ch.h1_title or ch.nav_title}]({ch.html_name}) — {ch.part_kicker}: {ch.part_title} ({ch.word_count:,} words, source: `{ch.md_rel}`)")
    return "\n".join(lines) + "\n"


def main() -> None:
    assets_dir = OUT_DIR / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    for asset_name in ("style.css", "app.js", "widgets.js"):
        shutil.copy2(SRC_DIR / asset_name, assets_dir / asset_name)

    all_chapters: list[ChapterMeta] = []
    for kicker, part_title, _, _, ch_specs in BOOK_SPEC:
        for md_rel, nav_title, html_name, num, companies, widget_anchor in ch_specs:
            md_path = ROOT / md_rel
            if md_path.exists():
                raw = md_path.read_text(encoding="utf-8")
                h1_title, epigraph, body_html, headings, g_cards = parse_markdown_body(
                    raw, widget_anchor, html_name, nav_title
                )
                words = len(raw.split())
                plain = re.sub(r"[#*`>|_\[\]()]+", " ", raw)
                plain = re.sub(r"\s+", " ", plain).strip()
                all_chapters.append(
                    ChapterMeta(
                        part_kicker=kicker,
                        part_title=part_title,
                        md_rel=md_rel,
                        nav_title=nav_title,
                        html_name=html_name,
                        num=num,
                        companies=companies,
                        widget_anchor=widget_anchor,
                        exists=True,
                        h1_title=h1_title,
                        epigraph=epigraph,
                        word_count=words,
                        read_mins=max(1, math.ceil(words / 220)),
                        headings=headings,
                        body_html=body_html,
                        plain_text=plain,
                        gauntlet_cards=g_cards,
                    )
                )
            else:
                all_chapters.append(
                    ChapterMeta(
                        part_kicker=kicker,
                        part_title=part_title,
                        md_rel=md_rel,
                        nav_title=nav_title,
                        html_name=html_name,
                        num=num,
                        companies=companies,
                        widget_anchor=widget_anchor,
                        exists=False,
                    )
                )

    live = [c for c in all_chapters if c.exists]

    # 1. Flagship Homepage
    (OUT_DIR / "index.html").write_text(render_homepage(all_chapters), encoding="utf-8")

    # 2. Individual Chapter Pages
    for idx, ch in enumerate(live):
        prev_ch = live[idx - 1] if idx > 0 else None
        next_ch = live[idx + 1] if idx + 1 < len(live) else None
        (OUT_DIR / ch.html_name).write_text(
            render_chapter_page(ch, all_chapters, prev_ch, next_ch),
            encoding="utf-8",
        )

    # 3. Search Index & Gauntlet SRS Index (offline-safe JS)
    search_payload = [
        {"title": c.h1_title or c.nav_title, "url": c.html_name, "text": c.plain_text}
        for c in live
    ]
    (assets_dir / "search-index.js").write_text(
        "window.SEARCH_INDEX = " + json.dumps(search_payload, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )
    all_gauntlet = [card for c in live for card in c.gauntlet_cards]
    (assets_dir / "gauntlet-index.js").write_text(
        "window.GAUNTLET_INDEX = " + json.dumps(all_gauntlet, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )

    # 4. Printable PDF Edition + AI-ready llms.txt + .nojekyll for GitHub Pages
    (OUT_DIR / "print-all.html").write_text(render_print_all(live), encoding="utf-8")
    (OUT_DIR / "llms.txt").write_text(generate_llms_txt(live), encoding="utf-8")
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")

    total_words = sum(c.word_count for c in live)
    labs = count_labs(live)
    print(
        f"Built flagship homepage + {len(live)} chapters ({labs} interactive labs, "
        f"{len(all_gauntlet)} SRS gauntlet cards, {total_words:,} words) + print-all.html + llms.txt in {OUT_DIR}"
    )


if __name__ == "__main__":
    main()
