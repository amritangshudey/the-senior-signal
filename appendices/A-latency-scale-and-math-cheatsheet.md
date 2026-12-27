# Appendix A: Latency, Scale, GPU & Back-of-the-Envelope Cheat Sheet

> *"Keep this single reference sheet taped next to your desk during prep. Memorize the orders of magnitude — not exact decimals — so you can derive any global system's architecture in 60 seconds."*

---

## 1. Latency Numbers Every Senior Engineer Must Know (2026 Modern Hardware)

| Operation | Latency | Human Scale Analogy (`1 ns = 1 sec`) |
| :--- | ---: | :--- |
| L1 CPU Cache Hit | `~1 ns` | 1 second |
| Branch Mispredict | `~3–5 ns` | 4 seconds |
| L2 CPU Cache Hit | `~4–10 ns` | 7 seconds |
| Mutex Lock / Unlock (uncontended) | `~15–25 ns` | 20 seconds |
| Main Memory (RAM) Reference | `~100 ns` | 1.6 minutes |
| Compress 1 KB (LZ4 / Snappy) | `~1–3 µs` | 30 minutes |
| NVMe SSD Random 4 KB Read | `~50–100 µs` | ~1 day |
| Same-AZ Datacenter Network RTT | `~0.3–0.5 ms` | ~5 days |
| Cross-AZ Network RTT (same region) | `~1–2 ms` | ~2 weeks |
| Redis Point `GET` (same AZ) | `~0.5–1.5 ms` | ~10 days |
| Postgres Indexed Point Query | `~1–5 ms` | ~1 month |
| US-East ↔ US-West Round Trip | `~65–75 ms` | ~2.2 years |
| US-East ↔ Europe (London/Frankfurt) | `~75–90 ms` | ~2.7 years |
| US-West ↔ APAC (Tokyo/Singapore) | `~110–180 ms` | ~4.5 years |
| Fast Small LLM TTFT (Streaming) | `~150–400 ms` | ~9 years |
| Frontier Reasoning LLM TTFT | `~1–4 sec` | ~60+ years |

---

## 2. Powers of 2 & 10 (Zero-Hesitation Arithmetic)

| Power | Exact / Approx | Data Size | Quick Interview Shortcut |
| :--- | :--- | :--- | :--- |
| $10^3$ / $2^{10}$ | `1,000` / `1,024` | **1 KB** | 1 tweet + metadata ≈ 1 KB |
| $10^6$ / $2^{20}$ | `1 Million` | **1 MB** | 1M × 1 KB = **1 GB** |
| $10^9$ / $2^{30}$ | `1 Billion` | **1 GB** | 1B × 1 KB = **1 TB** |
| $10^{12}$ / $2^{40}$ | `1 Trillion` | **1 TB** | 1B × 1 MB = **1 PB** |

- **Seconds / Day:** `86,400` → **`10^5`** (`100M req/day ≈ 1,000 avg RPS`, **`3,000 peak RPS`** at 3×!)
- **Seconds / Month:** `2.6 × 10^6` | **Seconds / Year:** `3.15 × 10^7` | **Days / 5 Years:** `~1,825` (`≈ 2,000`)
- **Bandwidth Shortcut:** `100 MB/s ≈ 0.8 Gbps` (`1 GB/s = 8 Gbps` — remember `1 Byte = 8 bits`!)

---

## 3. Single-Node Practical Throughput Ceilings

| Component | Safe Single-Node Ceiling | Scale-Out Trigger |
| :--- | :--- | :--- |
| **Stateless App Server (16 vCPU)** | `5K–20K RPS` | Autoscale behind L7 LB (`≥ 3` pods across AZs) |
| **PostgreSQL / MySQL Primary (NVMe)** | `5K–15K writes/s`, `30K–50K reads/s`, `≤ 4 TB` | Read Replicas → Cache → Partitioning → Horizontal Sharding |
| **Redis Single Node (64 GB)** | `80K–120K ops/s` (single-threaded) | Redis Cluster + L1 local in-process cache for hot keys |
| **Kafka Single Partition** | `10–50 MB/s` writes | Add partitions (`max_consumers == partitions`) |
| **WebSocket Gateway (`epoll`/Go)** | `50K–150K` open idle conns / node | Horizontal GW fleet + Redis Session Directory |
| **HNSW Vector Index (1536d FP32)** | `~10M vectors ≈ 70–90 GB RAM` | INT8 Scalar Quantization (4× smaller!) or DiskANN / Sharded |

---

## 4. Availability ("The Nines") Downtime Table

| Availability SLA | Allowed Downtime / Year | Allowed Downtime / Month (30d) | Architecture Required |
| :--- | :--- | :--- | :--- |
| **99% (Two 9s)** | `3.65 days` | `7.2 hours` | Single AZ + automated restart |
| **99.9% (Three 9s)** | `8.76 hours` | `43.2 minutes` | Multi-AZ HA, zero-downtime deploys |
| **99.95%** | `4.38 hours` | `21.6 minutes` | Multi-AZ + automatic failover + circuit breakers |
| **99.99% (Four 9s)** | `52.6 minutes` | `4.3 minutes` | Multi-Region Active-Active / Fast Failover + Cells |
| **99.999% (Five 9s)** | `5.26 minutes` | `26 seconds` | Global Active-Active (Spanner/Anycast) + Automated Chaos |

---

## 5. 2026 GPU, LLM & Agentic Economics Cheat Sheet

- **Token Conversion Rule of Thumb:** `1 token ≈ 4 English characters ≈ 0.75 words` (`1,000 tokens ≈ 750 words`).
- **Model Weight VRAM:** `Params (B) × Bytes/Param` (`70B FP16 = 140 GB`, `70B FP8 = 70 GB`, `8B FP16 = 16 GB`).
- **KV-Cache VRAM Formula:** $2 \times L \times H_{kv} \times D_{head} \times \text{Bytes} \times \text{SeqLen} \times \text{BatchSize}$
  - *Rule of thumb (70B GQA FP16):* `~320 KB / token` → `10 GB` per single `32K`-context user!
- **NVIDIA H100 (80 GB HBM3):** `3.35 TB/s` memory bandwidth (~72 GB usable VRAM after CUDA overhead).
  - Decode floor @ batch=1 for `70 GB` FP8 model: `70 GB / 3.35 TB/s ≈ 21 ms/token` (`~48 tok/s`).
- **Prefix Caching Savings:** `50–90%` input cost reduction & `5–10×` faster TTFT when static instructions + tool schemas come **first** in prompts and multi-turn routing uses **prefix-aware consistent hashing**.
- **Firecracker MicroVM Cold Start:** From memory snapshot: **`~50–150 ms`** (`~5 MB` RAM overhead per sandbox).
