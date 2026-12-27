# Chapter 15: Core Distributed Building Blocks

> *"High-Level System Design isn't memorizing 50 distinct architectures — it is mastering 6 core distributed building blocks deeply enough to compose, size, and harden ANY system on the fly."*

---

> **30-Second Real-World Hook:** At Meta and Amazon, a single hot homepage key expiring in Redis every 60 seconds unleashed 500,000 simultaneous DB queries and melted Postgres in 4 seconds (**Cache Stampede**). Mastering the 7 core building blocks lets you snap battle-tested defenses into any HLD whiteboard in seconds.

## 1. The Interview Signal

| Building Block | Mid-Level Usage (L4) | **Senior Strong-Hire Usage (L5)** |
| :--- | :--- | :--- |
| **Caching (Redis)** | "Put Redis in front of the DB with a 5-minute TTL." | Selects **Cache-Aside vs. Write-Through**, prevents **Cache Stampedes (Singleflight / XFetch)**, **Avalanches (Jittered TTLs)**, and **Penetration (Bloom Filter / Null Cache)**, and knows Redis's single-threaded 100K ops/s limit. |
| **Queues & Streams (Kafka)** | "Put Kafka between services so it's async and scalable." | Reasons about **Partition Key ordering**, **Consumer Group parallelism cap** (`consumers <= partitions`), `acks=all` + `min.insync.replicas=2`, **DLQs + Poison Pills**, and when SQS beats Kafka! |
| **Search (Elasticsearch)** | "Store everything in Elasticsearch so we can search it." | Explains **Inverted Indexes + BM25 + Lucene Segments**, keeps Postgres/DynamoDB as Source of Truth feeding ES via **CDC**, and avoids ES as a primary transactional DB! |
| **Unique IDs & Media** | "Use DB auto-increment IDs and upload videos to my REST server." | Uses **Snowflake / UUIDv7** (time-sortable, B+ Tree friendly, notes clock rollback!), and **Direct-to-S3 Presigned Multipart Uploads + Immutable CDN URLs** to keep binary traffic off app servers! |

---

## 2. Building Block 1: Caching & Stampede Defense

### Caching Patterns — Pick Deliberately
- **Cache-Aside (Lazy Loading — Default 80% Choice):** App checks Redis → on miss, reads DB, populates Redis with TTL. *Pro:* Only hot data consumes RAM; survives Redis outage gracefully (degrades to DB if protected). *Con:* First request pays cache-miss penalty; stale window until TTL or explicit invalidation.
- **Write-Through:** App writes to Cache + DB synchronously. *Pro:* Cache always fresh. *Con:* Higher write latency; caches cold data never read.
- **Write-Behind (Write-Back):** App writes to Cache (returns immediately!) and asynchronously flushes batched deltas to DB. *Use:* High-write counters (view counts, likes). *Danger:* Data loss if cache crashes before flush!

### The 3 Production Cache Failure Modes (And Exact L5 Defenses)

```mermaid
flowchart TD
    Cache["Redis Cache Layer"] --> F1["1. Cache Stampede / Thundering Herd<br/>1 hot key expires → 50K reqs slam DB at once!"]
    Cache --> F2["2. Cache Avalanche<br/>100K keys share same TTL (or Redis restarts)<br/>→ massive synchronized miss wave!"]
    Cache --> F3["3. Cache Penetration<br/>Attacker queries random non-existent IDs<br/>→ 100% miss rate straight to DB!"]

    F1 --> D1["Fixes: Singleflight coalescing +<br/>Probabilistic Early Refresh (XFetch) +<br/>Background Refresh / Stale-While-Revalidate"]
    F2 --> D2["Fixes: Jittered TTLs (TTL + rand(0, 20%)) +<br/>Multi-tier L1 local cache + Circuit Breaker"]
    F3 --> D3["Fixes: Cache negative results (NULL, 30s TTL) +<br/>In-memory Bloom Filter at Edge/App!"]
```

> **Production Trap — The Cache Invalidation Race Condition:**
> Why do Seniors **DELETE** a cache key on DB update (`UPDATE db → DEL cache`) instead of **OVERWRITING** (`UPDATE db → SET cache`)?
> Because if Request A updates `val=1` and Request B updates `val=2` concurrently, Request A's `SET cache=1` can arrive *after* Request B's `SET cache=2` — leaving `1` stuck permanently in Redis while DB holds `2`! Deleting the key (`DEL`, or even better, **CDC-driven invalidation** from the DB WAL in exact commit order!) eliminates write-write overwrite races!

---

## 3. Building Block 2: Message Queues & Event Streaming (Kafka Internals)

### How Kafka Actually Achieves 1M+ Messages/Sec & Ordering
A Kafka **Topic** is split into **$P$ append-only immutable log Partitions** distributed across brokers:
- **Ordering Guarantee:** Strictly ordered **ONLY within a single Partition** — never globally across a Topic! Choose your **Partition Key** carefully (e.g., `order_id` or `user_id` so all events for one order arrive in exact sequence!).
- **Parallelism Ceiling:** Inside a single **Consumer Group**, each partition is assigned to **at most ONE consumer instance**! Adding a 13th consumer to a 12-partition topic leaves the 13th consumer **100% idle**!
- **Durability Triad (Never Lose Committed Messages):**
  1. Replication Factor `RF = 3` across 3 Availability Zones.
  2. Broker config: `min.insync.replicas = 2`.
  3. Producer config: `acks = all` (waits until Leader + at least 1 ISR follower persist the record) + `enable.idempotence = true` (prevents broker duplicates on producer retry!).

```
Topic: "orders" (3 Partitions)                     Consumer Group A (Billing)
  Partition 0: [0][1][2][3][4] ──► offset=4 ──►   Consumer A1 (owns P0, P1)
  Partition 1: [0][1][2]       ──► offset=2 ──►   Consumer A1
  Partition 2: [0][1][2][3]    ──► offset=3 ──►   Consumer A2 (owns P2)

                                                   Consumer Group B (Analytics)
  Reads the EXACT SAME log independently at its own offsets! (Replayable!)
```

### Kafka vs. SQS / RabbitMQ (State This Trade-Off Cleanly!)
- **Choose Kafka / Redpanda / Pulsar when:** Multiple independent downstream consumers need the same event stream (**Pub/Sub fan-out**), you need **event replay** (rebuilding a search index or ML feature store from 7 days ago), strict per-key ordering, or ultra-high throughput (100K+ msg/s).
- **Choose SQS / RabbitMQ when:** You want a simple **Competing-Consumers Work Queue** with per-message ACK/NACK, visibility timeouts, delayed delivery, and arbitrary worker scaling (`1,000` workers pulling from `1` queue without pre-planning partition counts!).
- **Poison Pill Defense (Mandatory on BOTH!):** If one malformed JSON message crashes a consumer, infinite retry blocks the entire partition forever! Cap retries (e.g., 3 tries with backoff) and route the message + stack trace to a **Dead-Letter Queue (DLQ)** with alerts and a replay tool!

---

## 4. Building Block 3: Search Engines & Inverted Indexes (Elasticsearch / Lucene)

Why can't `SELECT * FROM docs WHERE body LIKE '%distributed%'` scale on Postgres? Because leading-wildcard `LIKE '%...%'` **cannot use a B+ Tree** — it forces a full sequential table scan!

- **Inverted Index:** Tokenizes documents (`"Distributed Systems"` → `["distribut", "system"]`) and maps each **Term → Sorted Postings List of Doc IDs + Term Frequencies + Positions**.
- **BM25 Ranking:** Scores matches using **TF** (term frequency with saturation), **IDF** (rare terms like `"fencing"` outweigh common terms like `"the"`), and **Document Length Normalization**.
- **Lucene Immutable Segments & Near-Real-Time (NRT):** Writes buffer in memory and flush into immutable Lucene segments every `1s` (`refresh_interval`), merged by background compaction — very similar to an LSM-Tree!
- **Golden Architectural Rule:** **Never make Elasticsearch your primary source of truth!** Store authoritative data in Postgres/DynamoDB, and stream changes asynchronously into Elasticsearch via **Debezium CDC → Kafka → Search Indexer** (so you can always wipe and reindex cleanly when tokenization/schema changes!).

---

## 5. Building Block 4: Distributed Unique ID Generation

| Strategy | Size | Time-Sortable? | Coordination Needed? | Sharp Edge / Trade-Off |
| :--- | :---: | :---: | :---: | :--- |
| **DB Auto-Increment** | 64-bit | Yes | **Central DB bottleneck** | Leaks business volume (`/orders/1042`); hard to shard. |
| **UUIDv4 (Random)** | 128-bit | **No!** | None | **Destroys B+ Tree write performance** (random leaf page splits!). |
| **Snowflake ID** | **64-bit** | **Yes!** | Minimal (10-bit `worker_id` lease via etcd/ZK) | **Clock Rollback Trap!** If NTP steps clock backward, node can generate duplicate IDs! *(Fix: refuse/sleep for small drift < 5ms, or rotate `worker_id` / use monotonic sequence!)* |
| **UUIDv7 / ULID** | 128-bit | **Yes!** | **None!** (48-bit ms timestamp + 74–80 random bits) | 2× larger than 64-bit Snowflake, but zero coordination & native DB `UUID` type support! |

**Snowflake 64-Bit Bit Layout:**
```
┌───┬─────────────────────────────────────────┬────────────┬──────────────┐
│ 0 │     41 bits: Timestamp (ms since epoch) │ 10 bits:   │ 12 bits:     │
│1b │     (~69 years lifespan!)               │ Machine ID │ Sequence/ms  │
└───┴─────────────────────────────────────────┴────────────┴──────────────┘
  ▲                                            (1,024 nodes) (4,096 IDs/ms/node
Sign=0                                                       = 4M IDs/sec/node!)
```

---

## 6. Building Block 5: Blob Storage, Direct Uploads & Global CDN

**The #1 Rookie HLD Mistake:** Routing a 200 MB image/video upload `Client → Load Balancer → App Server → S3`. That ties up app server threads, saturates NIC bandwidth twice, and explodes cloud egress costs!

**The Senior Pattern: Direct-to-Object-Store Presigned URLs + Async Verification:**
1. Client calls `POST /v1/media/init` (tiny 200-byte JSON: filename, size, SHA-256 checksum).
2. App Server authenticates user, creates a `PENDING` metadata row in DB, and returns a short-lived (5 min) **S3 Presigned Multipart Upload URL** (with `Content-Length` & `Content-Type` cryptographically signed!).
3. Client uploads binary chunks **directly to S3** (resumable per chunk on flaky mobile networks!).
4. S3 fires an **S3 Event Notification → SQS/Kafka** → Media Worker verifies checksum/virus-scan/transcodes → marks DB row `READY`!
5. **Global Reads:** Serve via **CDN (CloudFront / Cloudflare)** with **Content-Addressed Immutable URLs** (`cdn.example.com/media/9f8a2c...webp`, `Cache-Control: public, max-age=31536000, immutable`) — **zero cache invalidation needed!**

---

## 7. Building Block 6: Multi-Tenant Isolation & Cell-Based Architecture

Atlassian (Jira/Confluence Cloud), Slack, AWS, and Shopify serve millions of tenants on shared cloud infrastructure. One mega-tenant running a broken API script can take down everyone if you don't isolate blast radius!

1. **Cell-Based Architecture (Bulkheads at Macro Scale):** Partition your global deployment into independent **Cells** (each holding e.g. 1–5% of tenants with its own App pods, Redis, DB cluster, and Kafka). A bad deploy, poisoned query, or DB failover in Cell 7 affects **at most 2% of customers** — never 100%!
2. **Shuffle Sharding (AWS Route 53 / DynamoDB Secret Weapon!):**
   - Suppose you have **8 worker pools** and assign each tenant a **random subset of 2 pools** instead of 1 shared pool.
   - Total unique pairs = $\binom{8}{2} = \mathbf{28}$ combinations! If a noisy tenant melts *both* of its assigned pools, a random innocent tenant has only a $\frac{1}{28} \approx 3.5\%$ chance of sharing both pools (and still has at least 1 healthy pool 96.5% of the time!).
   - With 100 workers and 4 per tenant, $\binom{100}{4} = \mathbf{3.9\text{ million}}$ distinct virtual shards — near-dedicated isolation at pooled-infrastructure cost!

---

## 7.5 Building Block 7: Schema Registry & Expand-and-Contract Evolution

In distributed systems, **you cannot atomically upgrade all producers, consumers, databases, and mobile apps at the exact same millisecond**. Every API, Kafka event, and DB schema change must survive mixed-version fleets:

| Schema Registry Compatibility Mode | What It Guarantees | Required Rollout Order |
| :--- | :--- | :--- |
| **`BACKWARD` (Default)** | **New consumers** can read data written by **old producers** (e.g., adding an optional field with a default, deleting an optional field). | Upgrade **Consumers FIRST**, then Producers. |
| **`FORWARD`** | **Old consumers** can read data written by **new producers** (e.g., adding fields old readers ignore, deleting optional fields). | Upgrade **Producers FIRST**, then Consumers. |
| **`FULL` (Gold Standard for Multi-Region / Kafka)** | Both `BACKWARD` and `FORWARD` hold simultaneously (strictly additive optional fields with defaults; never repurpose/rename in-place!). | Upgrade producers and consumers in **any order** + safe instant rollback! |

- **The 3-Phase Expand-and-Contract Playbook** (renaming/splitting a field or changing type without downtime):
  1. **Expand:** Add the new field (`amount_minor`) alongside the old field (`amount_dollars`). Producers **dual-write** both; consumers read `amount_minor ?? (amount_dollars * 100)`.
  2. **Migrate & Verify:** Backfill historical records and monitor metrics until `0%` of consumers read the legacy field.
  3. **Contract:** Stop writing the legacy field, remove it from readers, and mark its Protobuf tag **`reserved`** (or drop the DB column in a later release!).

---

## 8. The Gauntlet (Building-Block Deep-Dive Questions)

### Question 1: Surviving a 500K RPS Redis Cache Stampede Without Melting Postgres
**Prompt (Meta / Amazon):** *A homepage config key cached in Redis with a 60s TTL serves 500,000 RPS across 100 app pods. Every 60 seconds when it expires, Postgres CPU spikes to 100% for 8 seconds. Fix it with defense-in-depth.*

- **Model L5 Walkthrough:**
  1. **Layer 1 — Per-Pod Singleflight (100x Reduction Instantly):** Collapse 5,000 concurrent misses on each app pod into 1 backend fetch → cuts DB load from 500,000 queries down to **100 queries**!
  2. **Layer 2 — Probabilistic Early Expiration (XFetch) / Background Soft-TTL:** Store `(value, soft_ttl=50s, hard_ttl=120s)`. After 50s, the **first** caller (claiming a short Redis mutex `SET lock NX EX 5`) refreshes the key asynchronously in the background while all other 499,999 callers keep receiving the slightly stale cached value with **0ms extra latency**!
  3. **Layer 3 — Local In-Process L1 Cache (2–5s TTL):** Keeps 500K RPS from saturating a *single* Redis shard's 100K ops/s ceiling in the first place!

---

### Question 2: Fixing a Hot Kafka Partition Without Breaking Per-Entity Ordering
**Prompt (Atlassian / Uber):** *Your `events` Kafka topic has 32 partitions keyed by `tenant_id`. One Fortune-500 tenant generates 60% of all events, so Partition #9 lags 45 minutes behind while 31 partitions are idle. How do you fix it?*

- **Model L5 Walkthrough:**
  1. **First Ask:** *"Do we truly need strict global ordering across the entire tenant, or only per `issue_id` / `user_id` / `order_id`?"* Changing the partition key to a finer-grained entity `(tenant_id, issue_id)` immediately spreads the whale tenant across all 32 partitions while preserving exact per-issue order!
  2. **If Strict Tenant-Wide Ordering Is Truly Required:** Move that mega-tenant onto a **dedicated high-throughput topic / Cell** with beefier consumer hardware and **batched DB writes** (processing 500 events per bulk DB upsert instead of 1 DB call per event — often a 20x throughput jump!).
  3. **If Consumers Are Slow on Downstream I/O:** Decouple ordering from I/O concurrency using a **Keyed In-Memory Worker Pool** inside the consumer (partitioned by `entity_id` hash) with **tracked out-of-order offset committing** (only commit offset `N` once `0..N` have all succeeded — Confluent Parallel Consumer pattern!).

---

### Question 3: Snowflake ID Clock Rollback in Production
**Prompt (Google / Twitter):** *One of your ID-generator nodes has an NTP clock adjustment that jumps its system clock backward by 300ms. What happens, and how do you handle it safely?*

- **Model L5 Walkthrough:**
  - **The Risk:** Generating IDs with a timestamp earlier than `last_timestamp` risks issuing **duplicate primary keys**!
  - **3-Tier Defense:**
    1. **Small Drift ($\le 5\text{–}10\text{ ms}$):** Simply sleep/spin briefly until `now >= last_timestamp` (or borrow the next millisecond logically using a monotonic clock offset!).
    2. **Large Drift ($> 10\text{ ms}$):** Fail fast on this node (return `503` so the load balancer routes to healthy peer ID nodes) and trigger an alert!
    3. **Prevention:** Use **NTP slewing** (adjusting clock frequency gradually instead of hard step jumps — e.g., Google's leap-smear / AWS Time Sync Service) and keep 2–3 reserved `sequence_epoch` bits to bump on restart!

---

### Question 4: Why Did Deleting 100M Old Rows From Elasticsearch/Postgres Break Our Cluster?
**Prompt:** *A cron job runs `DELETE FROM logs WHERE created_at < NOW() - INTERVAL '90 days'` every night and causes 20-minute outages. Redesign data retention.*

- **Model L5 Walkthrough:**
  - Row-by-row `DELETE` writes massive WAL/tombstones, fragments B+ Tree/LSM storage, triggers autovacuum/compaction storms, and holds locks!
  - **Fix (Time-Based Partitioning / Rolling Indexes):** Store logs in **daily partitions / daily ES indexes** (`logs_2026_12_27`). Expiring 90-day-old data becomes a single **$O(1)$ instant metadata operation**: `DROP TABLE logs_2026_09_28` (or `DELETE /logs_2026_09_28`) — zero WAL bloat, zero vacuum, instant disk space reclamation!

---

### Question 5: Designing Shuffle Sharding for Multi-Tenant API Abuse Protection
**Prompt (AWS / Atlassian):** *We have 16 stateless backend workers serving 1,000 SaaS tenants. One buggy tenant sends a regex query that crashes whichever worker handles it, taking down all 16 workers within 30 seconds. How does Shuffle Sharding stop the blast radius?*

- **Model L5 Walkthrough:**
  - Instead of routing any tenant to any of the 16 workers, deterministically map each `tenant_id` to a unique **subset of 2 workers** (`hash(tenant_id)` → pick 2 distinct workers out of 16; $\binom{16}{2} = 120$ distinct virtual shards!).
  - Now when the buggy tenant crashes its 2 assigned workers, **only those 2 workers die** (14 workers stay 100% healthy!). Every other tenant sharing at most 1 of those workers automatically fails over via L7 health checks to its *other* healthy worker — **99.2% of tenants experience ZERO downtime!**

---

### Chapter 15 Quick-Reference Checklist
- [ ] Can I defend Redis against all 3 failure modes: Stampede (Singleflight/XFetch), Avalanche (Jitter), and Penetration (Bloom Filter/Null Cache)?
- [ ] Do I know Kafka's partition parallelism limit, `acks=all + min.insync.replicas=2`, per-partition ordering, and DLQ poison-pill defense?
- [ ] Do I always use Direct-to-S3 Presigned Multipart URLs for media and Time-Based Partitions for bulk retention?
- [ ] Can I explain Cell-Based Architecture and Shuffle Sharding when multi-tenant blast-radius questions appear?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Cache Triad:** Stampede → **Singleflight + XFetch / Soft-TTL**; Avalanche → **TTL Jitter (±15%)**; Penetration → **Bloom Filter + Short Null Cache**.
- **Kafka Internals:** Parallelism is capped by **partition count**; ordering holds **per partition only**; durability = `acks=all` + `min.insync.replicas=2`; isolate bad payloads via **DLQ**.
- **IDs & Media:** **64-bit Snowflake IDs** (time-sortable, watch NTP clock rollback!) or UUIDv7; always upload blobs via **Direct-to-S3 Presigned Multipart URLs** + CDN.
- **Blast Radius & Schemas:** Isolate noisy tenants with **Cell-Based Architecture** & **Shuffle Sharding** $\binom{N}{k}$; roll out Kafka/API changes safely via **FULL-compatible Schema Registry + Expand-and-Contract**.
