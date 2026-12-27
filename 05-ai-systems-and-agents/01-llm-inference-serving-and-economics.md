# Chapter 18: LLM Inference, Serving & Cost/Latency Economics

> *"Mid-level engineers treat an LLM as a stateless REST endpoint that magically returns text. Senior engineers understand the GPU memory-bandwidth wall, KV-cache VRAM scaling, prefill-vs-decode disaggregation, prefix caching, and token economics — and can cut an AI system's latency and cloud bill by 5x without degrading quality."*

---

> **30-Second Real-World Hook:** A startup scaled its self-hosted vLLM cluster from 2 GPUs to 20 GPUs behind a standard Round-Robin load balancer — and watched their **Prefix Cache hit rate crash from 85% to 5%**, quadrupling TTFT and monthly GPU spend. In 2026 Senior loops, LLM serving physics and token economics are as mandatory as database internals.

## 1. The Interview Signal

In 2026 Tier-1 Senior interviews (Google, Microsoft, Meta, Atlassian, Amazon, Stripe), AI System Design is no longer a niche ML-researcher round — it is a core **Backend & Distributed Systems** interview. You are not asked to derive backpropagation; you are asked to **serve, scale, budget, and harden LLM systems in production**.

| Topic | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **LLM Latency** | "LLM calls are just slow, so show a loading spinner." | Splits latency into **TTFT (Time-to-First-Token, compute-bound Prefill)** vs. **TPOT (Time-Per-Output-Token, memory-bandwidth-bound Decode)**, streams tokens via **SSE**, and cuts TTFT with **Prefix Caching** and **Prefill/Decode Disaggregation**. |
| **GPU & VRAM Scaling** | "Just buy more GPUs or call the biggest frontier model for every request." | Calculates exact **Model Weight + KV-Cache VRAM**, explains **PagedAttention & Continuous Batching**, uses **FP8/INT8 quantization**, and builds **Model Cascading / Routing** (small model first, frontier fallback). |
| **Rate Limiting & Quotas** | Limits by requests/minute (RPM) only. | Enforces **Dual-Dimension Limits (RPM + TPM)** with pre-call `reserve()` + post-call `reconcile()` so one 100K-token prompt doesn't melt the fleet! |
| **Caching** | "Can't cache LLMs because every prompt is slightly different." | Combines **Exact KV Prefix Caching** (shared system prompts/docs — 50–90% savings!) with **Tenant-Scoped Semantic Caching** for high-frequency support queries. |

---

## 2. Core Mechanics & Mental Models

### 2.1 The Physics of Transformer Inference: Prefill vs. Decode

Every LLM request executes in **two completely different hardware regimes** on a GPU (e.g., NVIDIA H100 with 80 GB HBM3 and 3.35 TB/s memory bandwidth):

```mermaid
flowchart LR
    Prompt["Input Prompt<br/>(e.g. 8,000 tokens)"] --> Prefill["PHASE 1: PREFILL<br/>Processes ALL 8,000 tokens in parallel<br/>(Dense GEMM matrix-matrix math)<br/>⚡ COMPUTE-BOUND → Drives TTFT"]
    Prefill -- "Produces 1st token +<br/>Populates KV Cache in VRAM" --> Decode["PHASE 2: DECODE (Loop)<br/>Generates 1 token per forward pass<br/>Must read ALL weights + KV Cache from HBM!<br/>🧱 MEMORY-BANDWIDTH-BOUND → Drives TPOT"]
    Decode -- "Stream token via SSE" --> Client["User Sees Live Tokens"]
```

1. **Prefill Phase (Drives TTFT — Time to First Token):**
   - Computes attention across all prompt tokens simultaneously and caches their **Key (`K`) and Value (`V`) tensors** in GPU VRAM so they never have to be recomputed during generation.
   - **Bottleneck:** GPU Tensor Core FLOPs (compute-bound). Attention cost scales super-linearly with prompt length — a 100K-token prompt takes seconds to prefill!
2. **Decode Phase (Drives TPOT / ITL — Inter-Token Latency):**
   - Autoregressive: generating token #101 requires token #100! On *every single output token*, the GPU must stream **the entire model's weights** (e.g., 140 GB for a 70B FP16 model!) plus the **growing KV Cache** from HBM memory into SRAM compute units!
   - **Back-of-the-Envelope Physics Proof:** Reading `70 GB` (70B model in FP8) across `3.35 TB/s` HBM bandwidth takes at minimum `70 / 3350 ≈ 21 ms/token` (~48 tok/s max at batch size 1!).
   - **Why Batching Is Magical During Decode:** Because Decode is memory-bandwidth-bound (Tensor Cores sit 95% idle waiting on HBM!), loading the 70 GB weights *once* to decode **64 concurrent users in one batch** takes almost the same ~25 ms — multiplying throughput by **~50x** until the **KV Cache runs out of VRAM**!

---

### 2.2 KV-Cache VRAM Math & PagedAttention (vLLM)

Why can't you just batch 1,000 concurrent users on one GPU? Because **each active request keeps its own KV Cache pinned in GPU VRAM** for the entire duration of generation!

$$\text{KV Cache per Token} = 2 \times L \times H_{kv} \times D_{head} \times B_{\text{bytes}}$$

Where $L$ = layers, $H_{kv}$ = KV heads (drastically shrunk by **GQA — Grouped-Query Attention**!), $D_{head}$ = head dimension (usually 128), and $B_{\text{bytes}}$ = 2 bytes (FP16/BF16) or 1 byte (FP8).

- **Concrete Example (Llama-3-style 70B with GQA: $L=80, H_{kv}=8, D=128$, FP16):**
  - Per token: $2 \times 80 \times 8 \times 128 \times 2 = \mathbf{320\text{ KB/token}}$!
  - One 32,000-token context window = `32,000 × 320 KB` = **~10.2 GB of VRAM for a SINGLE user**!
  - Even on 2× H100s (160 GB total, minus 70 GB FP8 weights = 90 GB free), you can fit **at most 8 concurrent 32K-context requests** before VRAM OOMs!

#### How Modern Serving Engines (vLLM / TensorRT-LLM / SGLang) 4× Concurrency
1. **PagedAttention (OS Virtual Memory Applied to GPU VRAM!):**
   - Earlier engines pre-allocated a contiguous max-length buffer per request, wasting **60–80% of VRAM** to internal fragmentation!
   - **PagedAttention** splits each request's KV cache into tiny fixed-size **non-contiguous blocks** (e.g., 16 tokens/block) mapped via a **Block Table** (literally Chapter 1's OS page table!). Eliminates fragmentation AND enables **Copy-on-Write KV sharing** across shared system prompts!
2. **Continuous (Iteration-Level) Batching:**
   - Static batching forces short 20-token answers to sit idle holding GPU slots until the slowest 2,000-token essay in the batch finishes!
   - **Continuous Batching** schedules at the *single-token iteration* boundary: the instant Request A emits `<EOS>`, its VRAM blocks are freed and Request B slots into the batch on the very next millisecond!
3. **Prefill-Decode Disaggregation (2025–2026 Tier-1 Standard):**
   - If a 64K-token Prefill runs on the same GPU decoding 30 users, every decoding user freezes for 2 seconds (terrible TPOT jitter!).
   - **Fix:** Dedicate **Prefill Pool GPUs** (optimized for compute) and **Decode Pool GPUs** (optimized for HBM bandwidth), transferring the populated KV Cache over high-speed RDMA/NVLink!

---

### 2.3 Prefix Caching, Speculative Decoding & Model Routing

#### 1. Prefix Caching (KV-Cache Reuse — Biggest Free Win in 2026!)
In agents and RAG systems, **80–95% of prompt tokens are identical** across consecutive turns (system instructions + tool JSON schemas + conversation history).
- By hashing fixed-size token blocks (e.g., SGLang **RadixAttention** / Anthropic & OpenAI Prompt Caching), the serving engine **skips Prefill completely** on matching prefixes — cutting TTFT by **5–10×** and input token costs by **up to 90%**!
- **Crucial Architectural Rule:** **Never put volatile timestamps (`Current time: 22:04:19`) or random request IDs at the TOP of your system prompt!** A single changed byte at token #5 invalidates the entire KV prefix cache! Always structure prompts **Static → Semi-Static → Volatile**:
  `[System Prompt + Tool Schemas] → [Retrieved Repo/Docs] → [Conversation History] → [Latest User Message + Timestamp]`!
- **Load Balancer Implication:** Route multi-turn sessions using **Prefix-Aware / Session-Sticky Consistent Hashing** so Turn 2 lands on the **same GPU replica** holding Turn 1's warm KV blocks!

#### 2. Speculative Decoding (Faster Decode, Zero Quality Loss!)
Because Decode is memory-bandwidth-bound, verifying **5 candidate tokens** in one parallel forward pass of a giant 70B/frontier model costs almost the exact same time as generating **1 token**!
- A tiny fast **Draft Model** (e.g., 1B–3B, or Medusa/EAGLE heads) proposes 5 tokens rapidly; the big **Target Model** verifies all 5 in parallel and accepts all matching prefixes (with mathematical rejection sampling guaranteeing the **exact identical probability distribution** as the target model alone!) → **2×–3× faster TPOT!**

#### 3. Model Routing / Cascading (Cutting Cloud AI Bills by 60–80%)
Don't burn a $15/1M-token Frontier Reasoning model to classify support tickets or extract JSON!
- **Tiered Router:**
  - **Tier 0 (Deterministic / Small Encoder — `$0.0001`):** Regex / DeBERTa / Intent classifier handles obvious routing, moderation, and extraction.
  - **Tier 1 (Fast Small LLM — `8B / Flash / Haiku`):** Handles 70–80% of straightforward summarization, Q&A, and simple tool calls (`< 300ms` TTFT, 10–30× cheaper!).
  - **Tier 2 (Frontier / Reasoning Model):** Reserved for complex multi-step planning, tricky code generation, or low-confidence escalations from Tier 1!

---

## 3. Worked Production Example: Cost & Latency Budget Math

Suppose you launch an AI Coding Assistant for **200,000 daily active developers**:
- Each dev sends **25 turns/day** = **5M LLM calls/day** (`~58 avg RPS`, **`~200 peak RPS`**).
- Average prompt: **6,000 input tokens** (4,500 cached prefix + 1,500 fresh) and **400 output tokens**.
- **Naive Cost (No Prefix Caching, 100% Frontier Model @ `$3/1M in, $15/1M out`):**
  - Input: `5M × 6,000 = 30B tokens/day × $3/1M = $90,000/day`!
  - Output: `5M × 400 = 2B tokens/day × $15/1M = $30,000/day`!
  - **Total = `$120,000 / day` (`$43.8M / year`)!**
- **Senior Optimized Cost (Prefix Caching 90% discount on 4,500 prefix tokens + 70% Routed to Fast Model @ `$0.30/1M in, $1.50/1M out`):**
  - Frontier share (30%) with cached prefix: `~$13,500/day`.
  - Fast model share (70%) with cached prefix: `~$2,800/day`.
  - **Total = `~$16,300 / day` — an 86% cost reduction (`$37.8M/yr` saved!) AND 3× lower median latency!**

---

## 4. The Gauntlet (Tier-1 AI Inference & Serving Questions)

### Question 1: Why Did One Enterprise Customer Uploading a 100K-Token PDF Freeze Streaming for Everyone Else?
**Prompt (Google / Microsoft / OpenAI):** *Your self-hosted vLLM cluster smoothly streams 45 tokens/sec to 40 concurrent users. Whenever one user submits a 100K-token document, all 40 users' streams stutter for 3 seconds. Diagnose and fix.*

- **Model L5 Walkthrough:**
  1. **Root Cause (Prefill Interference + Chunked Prefill Absence):** A single 100K-token Prefill saturates GPU Tensor Cores for ~2–3 seconds. Under naive scheduling, Decode iterations for the other 39 active users are starved until that giant Prefill completes!
  2. **Fix 1 (Chunked Prefill):** Split the 100K-token prompt into small chunks (e.g., 2,048 tokens per step) and interleave them with active Decode steps so streaming users experience smooth TPOT!
  3. **Fix 2 (Prefill-Decode Disaggregation):** Route long-context Prefills to dedicated **Prefill Worker GPUs**, then transfer the finished KV Cache via RDMA to **Decode Worker GPUs** — complete latency isolation!
  4. **Fix 3 (Product/Architecture):** Never stuff raw 100K-token PDFs into every turn — index into RAG (Chapter 19) or cache the document's KV prefix on a dedicated long-context pool!

---

### Question 2: Prefix Caching Hit Rate Collapsed From 85% to 5% After Scaling From 2 to 20 GPUs!
**Prompt:** *After autoscaling our inference fleet from 2 replicas to 20 replicas behind a standard Round-Robin L7 Load Balancer, TTFT doubled and GPU utilization spiked. Why?*

- **Model L5 Walkthrough:**
  - **Root Cause:** Round-Robin sends Turn 1 of a conversation to GPU #1, Turn 2 to GPU #2, Turn 3 to GPU #3... **Every turn misses the local GPU's KV Prefix Cache** and forces a full re-prefill of the entire conversation history!
  - **Fix:** Switch the L7 Gateway to **Prefix-Aware Consistent Hashing with Bounded Loads** (hash on `(tenant_id, session_id)` or the first 512-token prefix block hash!) so consecutive turns land on the **same warm GPU replica** — while spilling over to the next ring neighbor only if that GPU's KV VRAM queue exceeds a threshold!

---

### Question 3: Choosing Between Self-Hosting Open-Weight Models (vLLM) vs. Managed APIs
**Prompt (Atlassian / Stripe):** *Your VP asks whether to self-host Llama/Qwen on H100 GPUs or use managed APIs (Gemini / Claude / GPT). Frame the Senior engineering trade-off.*

- **Model L5 Walkthrough:**
  - **Managed APIs Win When:** Traffic is **spiky/unpredictable** (zero idle GPU burn at 3 AM!), you need frontier-tier reasoning quality, fast time-to-market, or global multi-region compliance without an ML Infra team.
  - **Self-Hosting (vLLM/SGLang on Reserved GPUs) Wins When:** You have **steady, high baseline throughput** (>60–70% sustained GPU utilization), **fine-tuned / distilled domain models** (e.g., 8B/32B code or classification models beating frontier cost by 10x), strict **air-gapped/VPC data residency**, or ultra-low-latency custom speculative decoding!
  - **Most Common Tier-1 Hybrid:** Self-host high-volume Tier-1 tasks (embeddings, rerankers, small classifiers/fast models) + route complex Tier-2 reasoning to managed Frontier APIs behind a unified Gateway!

---

### Question 4: Why Can't We Use Simple `max_tokens` Static Timeouts on Streaming LLM Endpoints?
**Prompt:** *Our API Gateway kills streaming LLM responses at 30 seconds with `504 Gateway Timeout` even while tokens are actively streaming smoothly. Fix the timeout design.*

- **Model L5 Walkthrough:**
  - Replace a single rigid end-to-end timeout with **layered streaming timeouts**:
    1. **TTFT Timeout (e.g., 10s):** Fail fast and failover to a backup provider/region if the *first* token doesn't arrive within 10s.
    2. **Idle Inter-Token Timeout (e.g., 5s):** Reset the timer on every received SSE chunk — only kill the stream if tokens *stall* for 5 seconds!
    3. **Hard Total Wall-Clock Cap (e.g., 180s):** Protects against pathological infinite repetition loops!
  - Ensure Envoy / Nginx proxies disable response buffering (`X-Accel-Buffering: no`, `proxy_buffering off`) so SSE tokens flush immediately instead of sitting buffered until completion!

---

### Question 5: Designing Multi-Tenant Fair Queuing on a Shared GPU Cluster
**Prompt:** *One customer fires 500 batch summarization jobs at once and starves interactive chat users on the same inference cluster. How do you guarantee `< 500ms` TTFT for interactive users?*

- **Model L5 Walkthrough:**
  - **Separate Priority Lanes:** Tag requests as `INTERACTIVE` (real-time SSE) vs. `BATCH` (async summarization/indexing).
  - Serve `INTERACTIVE` from a **Priority Preemptive Queue** (and reserve a baseline GPU capacity floor for interactive traffic); spill `BATCH` jobs into spare off-peak GPU cycles or dedicated asynchronous **Batch APIs** (often 50% cheaper!) with strict per-tenant token-rate caps!

---

### Chapter 18 Quick-Reference Checklist
- [ ] Can I distinguish **Prefill (compute-bound → TTFT)** from **Decode (memory-bandwidth-bound → TPOT)**?
- [ ] Can I calculate **KV-Cache VRAM** and explain how **PagedAttention, Continuous Batching, and Prefill/Decode Disaggregation** scale concurrency?
- [ ] Do I always place static instructions/schemas FIRST in prompts and use prefix-aware consistent hashing to maximize **KV Prefix Cache** hits?
- [ ] Can I justify **Model Routing / Cascading** and **Dual-Dimension (RPM + TPM)** rate limiting with real cost math?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Prefill vs. Decode Physics:** **Prefill (TTFT)** is **compute-bound** (parallel matrix ops); **Decode (TPOT)** is **memory-bandwidth-bound** (streaming weights + KV cache from HBM3 every token!).
- **KV-Cache Math:** `2 × L × H_kv × D × bytes × seq_len × batch`. **GQA**, **FP8**, and **vLLM PagedAttention** (eliminates fragmentation) unlock 3×–5× larger concurrent batches!
- **Latency & Cost Levers:** **Continuous Batching** + **Chunked Prefill** (stops 100K-token PDFs from freezing streaming!), **Prefix-Aware Consistent-Hash Routing** (static system prompt FIRST!), **Speculative Decoding**, and **Model Routing** (80% cheap fast model → 20% frontier).
- **Rate Limiting:** Enforce **Dual-Dimension (RPM + TPM)** token buckets (pre-reserve worst-case tokens, reconcile actuals after stream ends!).
