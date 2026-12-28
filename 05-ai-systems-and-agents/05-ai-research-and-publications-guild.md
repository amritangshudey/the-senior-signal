# Chapter 21B: AI Research Guild — Foundations, Papers & Boss Quests

> *"You don't become an AI Systems researcher by passively bookmarking 400 arXiv PDFs. You level up by mastering the math & systems bedrock, dissecting the exact 24 canonical papers that shaped modern LLMs, and shipping reproducible empirical benchmarks that survive peer review."*

> **30-Second Real-World Hook:** A Senior SWE with 5 YoE wanted to transition into Google DeepMind / AI Infrastructure teams, but every cold application got filtered out as "generic backend." Over 16 weeks, she completed Stanford CS336's Transformer-from-scratch modules, dissected FlashAttention & PagedAttention, built a clean 600-line open-source vLLM multi-tenant benchmark repo, and published an 8-page empirical study on arXiv. Within 3 weeks of sharing her plots, **three Staff AI Infra engineers reached out directly** — turning a closed door into fast-tracked L5 interviews.

---

## 1. Stage 1 — The Curriculum: Everything You Need to Learn First

Before touching a research benchmark, build first-principles fluency across these **5 Core AI Research Pillars**. Every module below pairs the exact concepts you must master with the **highest-signal free technical resources & official docs** on the internet:

### 1.1 Transformer Architecture, Attention & Memory Physics
- **What You Must Master:** Scaled Dot-Product Attention $\text{softmax}\left(\frac{QK^T}{\sqrt{d_k}}\right)V$, Rotary Positional Embeddings (**RoPE**), **Grouped-Query Attention (GQA)** vs. MHA/MQA, **Mixture of Experts (MoE)** top-k routing & load-balancing loss, why **Prefill** is compute-bound (FLOPs/byte arithmetic intensity) while **Decode** is memory-bandwidth-bound (HBM3 streaming), and **FlashAttention** IO-aware SRAM tiling (eliminating $O(N^2)$ HBM materialization!).
- **Top Learning Resources & Docs:**
  - [Andrej Karpathy — Neural Networks: Zero to Hero & Let's Build GPT](https://karpathy.ai/zero-to-hero.html) — Build autograd, BPE tokenization, and GPT-2 from scratch in clean PyTorch.
  - [Stanford CS336 — Language Modeling from Scratch (Course Notes & Assignments)](https://stanford-cs336.github.io/spring2025/) — The single best 2025–2026 systems-first AI research syllabus (kernels, scaling laws, parallelism, post-training).
  - [The Illustrated Transformer (Jay Alammar)](https://jalammar.github.io/illustrated-transformer/) — Crisp visual mental model of Q/K/V projections and multi-head attention.
  - [Hugging Face — The Ultra-Scale Playbook (Distributed Training on GPUs)](https://huggingface.co/spaces/nanotron/ultrascale-playbook) — Deep visual animations of Data, Tensor, Pipeline, and Context Parallelism + ZeRO/FSDP.

### 1.2 LLM Inference Engines, Quantization & GPU Profiling
- **What You Must Master:** **Continuous Batching** (Orca), **PagedAttention** virtual-memory KV blocks (vLLM), **RadixAttention** automatic prefix trees (SGLang), **Chunked Prefill**, **Disaggregated Prefill/Decode**, **Speculative Decoding** (draft model + parallel target verification guaranteeing exact output distribution!), and **FP8 / INT4 AWQ / GPTQ** quantization trade-offs.
- **Top Official Docs & Engineering Blogs:**
  - [vLLM Official Documentation & Architecture Design](https://docs.vllm.ai/en/latest/) — Read the PagedAttention, Automatic Prefix Caching, and Chunked Prefill design docs.
  - [SGLang Documentation (RadixAttention & Structured Decoding)](https://docs.sglang.ai/) — Study zero-overhead FSM constrained JSON generation and KV-tree sharing.
  - [PyTorch Profiler & NVIDIA Nsight Systems Guide](https://pytorch.org/tutorials/recipes/recipes/profiler_recipe.html) — Learn to capture real GPU kernel traces and separate CPU overhead from CUDA compute/memory stalls.
  - [Triton Language Tutorials (Write Your Own Fused GPU Kernels)](https://triton-lang.org/main/getting-started/tutorials/index.html) — Write a fused Softmax and FlashAttention kernel in 80 lines of Python!

### 1.3 Post-Training, Reasoning & Alignment (`SFT → DPO / GRPO`)
- **What You Must Master:** Why **Supervised Fine-Tuning (SFT)** teaches format/style while **Preference Optimization / RL** teaches judgment & reasoning; **RLHF (PPO)** vs. reward-model-free **DPO (Direct Preference Optimization)** vs. **GRPO (Group Relative Policy Optimization)** (used in DeepSeek-R1 to unlock test-time chain-of-thought reasoning with verifiable rewards — zero critic model needed!).
- **Top Resources:**
  - [Nathan Lambert — RLHF Book (Open-Source Textbook)](https://rlhfbook.com/) — Comprehensive, practical coverage of SFT, Reward Models, PPO, DPO, GRPO, and constitutional alignment.
  - [Anthropic Research & Engineering Blog](https://www.anthropic.com/engineering) — Production deep dives on Building Effective Agents, Contextual Retrieval, Prompt Caching, and Eval design.

### 1.4 Retrieval, Agents & Rigorous Evaluation Science
- **What You Must Master:** **BM25 + Dense Bi-Encoder + RRF + Cross-Encoder Reranking**, Late Interaction (**ColBERT / MaxSim**), HNSW graph navigation & **ACL Pre-Filtering** recall collapse, **MCP (Model Context Protocol)** tool schemas, **Evaluation Validity** (bootstrap 95% confidence intervals, paired t-tests, eliminating LLM-as-a-Judge position/verbosity bias, preventing train/test benchmark contamination!).
- **Top Official Docs & Benchmarks:**
  - [Model Context Protocol (MCP) Specification](https://modelcontextprotocol.io/introduction) — Official protocol spec for standardized agent tool & resource servers.
  - [SWE-bench Official Leaderboard & Harness](https://www.swebench.com/) — Gold-standard execution-based evaluation for autonomous coding agents.
  - [Qdrant Vector Search & Filtering Internals Docs](https://qdrant.tech/articles/filtrable-hnsw/) — Deep dive into how filterable HNSW avoids recall collapse under strict metadata/ACL filters.

### 1.5 How to Read & Write a Publishable Empirical Paper (3-Pass Method)
- **Reading (S. Keshav's 3-Pass Method):**
  1. *Pass 1 (5 min):* Title, Abstract, Section Headings, Conclusions, and **Main Figures/Tables** — decide if it's worth deeper reading.
  2. *Pass 2 (30 min):* Read the full body skipping dense proofs; annotate every **baseline, assumption, and ablation**.
  3. *Pass 3 (2 hrs — for your 3–5 closest papers):* Virtually re-implement the paper's key algorithm/experiment on paper and spot what breaks at scale!
- **Writing Structure That Survives Peer Review (6–8 Pages in LaTeX):**
  1. **Abstract (150 words):** Problem → Gap in prior work → Your exact method/benchmark → **Concrete quantitative result** (e.g., *"reduces p99 TTFT by 43% at <1.2% accuracy drop"*).
  2. **Methodology & Experimental Setup:** Exact hardware (GPU model, CUDA/vLLM versions), dataset/workload distribution, **strong baselines** (never compare against strawmen!), and **3+ seeds / confidence intervals**.
  3. **Ablation Study & Threats to Validity:** Remove one component at a time to prove *which* mechanism caused the gain, and honestly state where your method fails — reviewers *love* candid failure analysis!

---

## 2. Stage 2 — The 24 Canonical Papers Reading Vault (Tiered E-Rank → S-Rank)

Every paper below links directly to its official **arXiv** page. Master them tier by tier — you do **not** need to read all 24 before starting Quest 1; read the tier matching your active quest!

### 🟢 E-Rank & D-Rank — Architecture & Scaling Foundations
1. **[Attention Is All You Need (Vaswani et al., 2017)](https://arxiv.org/abs/1706.03762)** — The Transformer blueprint (self-attention, multi-head projections, residual LayerNorm).
2. **[Scaling Laws for Neural Language Models (Kaplan et al., 2020)](https://arxiv.org/abs/2001.08361)** — Power-law relationships between compute, parameters, dataset size, and loss.
3. **[Training Compute-Optimal Large Language Models — Chinchilla (Hoffmann et al., 2022)](https://arxiv.org/abs/2203.15556)** — Proved models were massively under-trained; ~20 tokens per parameter for compute-optimal training.
4. **[RoFormer: Enhanced Transformer with Rotary Position Embedding — RoPE (Su et al., 2021)](https://arxiv.org/abs/2104.09864)** — Relative positional rotation powering Llama, Qwen, Mistral, and Gemma.
5. **[GQA: Training Generalized Multi-Query Transformer Models (Ainslie et al., 2023)](https://arxiv.org/abs/2305.13245)** — How Grouped-Query Attention slashes KV-cache VRAM 8× with near-zero quality loss.
6. **[Mixtral of Experts (Jiang et al., 2024)](https://arxiv.org/abs/2401.04088)** — Sparse Top-2 MoE routing delivering 70B-class quality at 13B active-parameter inference cost.

### 🔵 C-Rank — Inference Systems, GPU Kernels & Memory Efficiency
7. **[FlashAttention: Fast and Memory-Efficient Exact Attention with IO-Awareness (Dao et al., 2022)](https://arxiv.org/abs/2205.14135)** — Hardware-aware SRAM tiling cutting attention memory from $O(N^2)$ to $O(N)$ with exact math!
8. **[FlashAttention-2 (Dao, 2023)](https://arxiv.org/abs/2307.08691)** — Better GPU warp partitioning and sequence-length parallelism achieving 2× speedup over FA-1.
9. **[Efficient Memory Management for Large Language Model Serving with PagedAttention — vLLM (Kwon et al., 2023)](https://arxiv.org/abs/2309.06180)** — Virtual-memory paging for KV caches eliminating ~60% fragmentation and boosting serving throughput 2–4×.
10. **[SGLang: Efficient Execution of Structured Language Model Programs (Zheng et al., 2023)](https://arxiv.org/abs/2312.07104)** — RadixAttention prefix trees + compressed FSM constrained decoding.
11. **[Fast Inference from Transformers via Speculative Decoding (Leviathan et al., 2022)](https://arxiv.org/abs/2211.17192)** — Draft-and-verify decoding giving 2–3× decode speedup with mathematically identical output distribution.
12. **[DistServe: Disaggregating Prefill and Decoding for Goodput-Optimized LLM Serving (Zhong et al., 2024)](https://arxiv.org/abs/2401.09670)** — Separating compute-bound prefill GPUs from bandwidth-bound decode GPUs to crush TTFT/TPOT interference.
13. **[AWQ: Activation-aware Weight Quantization (Lin et al., 2023)](https://arxiv.org/abs/2306.00978)** — Protecting the 1% salient weight channels for crisp 4-bit LLM serving.

### 🟣 B-Rank — Production RAG, Embeddings & Retrieval Systems
14. **[Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks (Lewis et al., 2020)](https://arxiv.org/abs/2005.11401)** — The original RAG formulation uniting non-parametric retrieval with parametric generation.
15. **[Efficient and Robust Approximate Nearest Neighbor Search Using HNSW Graphs (Malkov & Yashunin, 2016)](https://arxiv.org/abs/1603.09320)** — The exact hierarchical navigable small-world graph behind Qdrant, Pinecone, Milvus, and pgvector.
16. **[ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction (Khattab & Zaharia, 2020)](https://arxiv.org/abs/2004.12832)** — Token-level MaxSim matching bridging the gap between fast bi-encoders and accurate cross-encoders.
17. **[Lost in the Middle: How Language Models Use Long Contexts (Liu et al., 2023)](https://arxiv.org/abs/2307.03172)** — Why stuffing 100K tokens degrades recall on middle chunks and why tight reranked Top-K wins.

### 🟠 A-Rank & S-Rank — Post-Training, Reasoning, Agents & Security
18. **[Direct Preference Optimization — DPO (Rafailov et al., 2023)](https://arxiv.org/abs/2305.18290)** — Closed-form alignment replacing unstable RLHF reward models + PPO loops.
19. **[DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via RL (DeepSeek-AI, 2025)](https://arxiv.org/abs/2501.12948)** — Pure RL (**GRPO**) with verifiable rewards inducing emergent self-reflection and test-time scaling!
20. **[ReAct: Synergizing Reasoning and Acting in Language Models (Yao et al., 2022)](https://arxiv.org/abs/2210.03629)** — Interleaving thought traces with external tool calls (the foundation of modern agents).
21. **[SWE-bench: Can Language Models Resolve Real-World GitHub Issues? (Jimenez et al., 2023)](https://arxiv.org/abs/2310.06770)** — Execution-verified software engineering benchmark separating toy demos from real coding agents.
22. **[Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena (Zheng et al., 2023)](https://arxiv.org/abs/2306.05685)** — Quantifies position bias, verbosity bias, and calibration rules for automated evals.
23. **[Not What You've Signed Up For: Indirect Prompt Injection (Greshake et al., 2023)](https://arxiv.org/abs/2302.12173)** — Defines the security threat model for tool-using agents consuming untrusted data.
24. **[The Tail at Scale (Dean & Barroso — Google, CACM 2013)](https://research.google/pubs/the-tail-at-scale/)** — Mandatory Google systems classic unifying hedged requests, tied requests, and fan-out tail amplification across both infra and AI serving!

---

## 3. Stage 3 — Playable AI Research Quests & Boss Dungeons (Earn XP!)

Complete these **6 escalating Research Quests** in order. Every quest produces a real public artifact (benchmark plot, reproducible repo, merged PR, or arXiv paper) AND awards live **Hunter XP** toward your **S-Rank / National-Level** status!

*(Interact with the live Quest Board below to track papers read, accept quests, and claim XP!)*

---

## 4. The Gauntlet (AI Research & Systems Interview Probes)

### Question 1: Why Does FlashAttention Achieve Exact Attention With $O(N)$ Memory Instead of $O(N^2)$?
**Prompt (Google DeepMind / Anthropic / Meta AI Infra):** *Standard attention materializes an $N \times N$ matrix $S = QK^T$ in HBM. How does FlashAttention compute the exact same output without ever writing $S$ to HBM?*

- **Model L5 Walkthrough:**
  1. **Memory Hierarchy Reality:** GPU **SRAM** (on-chip cache, ~20 MB) runs at **~19 TB/s**, while **HBM3** (80 GB VRAM) runs at **~3.35 TB/s** — a ~6× bandwidth cliff! Standard PyTorch attention writes the giant $N \times N$ matrix `S → HBM`, reads it back for `softmax`, writes `P → HBM`, and reads it again for `PV`.
  2. **Tiling + Online Softmax:** FlashAttention slices $Q, K, V$ into small blocks that fit inside fast on-chip **SRAM**, computes block scores, and uses the **Online Softmax trick** (maintaining running row-max $m_i$ and rescaling factor $\ell_i$ as each $K/V$ tile streams through SRAM!) so the final output is mathematically **bit-equivalent** to full softmax without ever materializing $N \times N$ in HBM!
  3. **Backward Pass Recomputation:** Instead of storing $O(N^2)$ attention matrices for backprop, FlashAttention stores only the tiny $O(N)$ normalization stats $(m, \ell)$ and **recomputes** attention tiles on-the-fly inside SRAM during backprop — paradoxically running *faster* despite extra FLOPs because it avoids HBM traffic!

---

### Question 2: Designing a Contamination-Free, Statistically Valid AI Benchmark Paper
**Prompt (Google Research / OpenAI):** *You claim your new hybrid routing algorithm beats the baseline by 4% on 100 test prompts. A Staff reviewer challenges your methodology. How do you make your paper bullet-proof?*

- **Model L5 Walkthrough:**
  1. **Statistical Power & Confidence Intervals:** 4% on $N=100$ has a standard error of ~$\pm 4\%$ (pure noise!). Scale to $N \ge 500\text{–}1{,}000$ stratified samples across realistic difficulty buckets, run **paired bootstrap resampling (1,000 iterations)**, and report **95% CIs + p-values**!
  2. **Strong, Fair Baselines & Same-Budget Comparison:** Compare at **equal dollar/GPU-second budget** (Pareto frontier plot: Quality vs. Latency/Cost!) — beating a cheap baseline by spending 3× more tokens proves nothing!
  3. **Ablations & Reproducibility:** Include an ablation table disabling each mechanism individually, release exact seeds, Docker/vLLM versions, and raw per-sample logs so any reviewer can reproduce your plots in one command (`make bench`)!

---

### Chapter 21B Quick-Reference Checklist
- [ ] Have I studied the core systems physics (RoPE, GQA, FlashAttention SRAM tiling, PagedAttention, DPO/GRPO, HNSW filtering)?
- [ ] Have I read at least 10+ papers from the 24-Paper Vault using the 3-Pass Method and logged takeaways?
- [ ] Have I completed Quests 1–4 (reproducible profiling + benchmark repo) and targeted Quest 5–6 (Tier-1 OSS PRs + arXiv/Workshop Paper)?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Learn First:** **Karpathy Zero-to-Hero + Stanford CS336 + HF Ultra-Scale Playbook + vLLM/SGLang/MCP Docs** give you 95% of modern AI Systems & Research depth without needing a PhD.
- **Core Systems Breakthroughs:** **FlashAttention** = SRAM tiling + Online Softmax ($O(N)$ HBM); **PagedAttention** = virtual-memory KV blocks; **Speculative Decoding** = draft + parallel exact verification; **GRPO (DeepSeek-R1)** = critic-free RL on verifiable rewards; **DistServe** = Prefill/Decode disaggregation.
- **Research Credibility Rule:** Strong baselines + equal-cost Pareto curves + ablations + 95% bootstrap CIs + 1-command reproducible GitHub repo (`make bench`) = Google Staff-engineer respect!
