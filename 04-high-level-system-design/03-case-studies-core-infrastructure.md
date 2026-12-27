# Chapter 16: HLD Case Studies — Core Infrastructure

> *"Infrastructure System Design interviews (Google, Amazon, Stripe, Cloudflare, Microsoft) strip away UI fluff and test pure distributed systems judgment: low latency, fault tolerance, hot keys, consensus, and clean operational degradation."*

---

> **30-Second Real-World Hook:** At 3:00 AM, a single quiet regional Kafka partition received zero ad clicks for 20 minutes — and froze **every real-time analytics dashboard across the entire company** because Flink's global watermark equals `min(all partitions)`. Infrastructure HLD interviews reward engineers who know these exact production failure edges.

## Case Study 1: Global Distributed Rate Limiter (10M RPS Edge Gateway)

**Target Loops:** Stripe, Cloudflare, Atlassian, Amazon, Google

### 1. Scope & Scale Math
- **Goal:** Enforce configurable per-client / per-API-key rate limits globally across 20 edge PoPs at **10M RPS peak** with **`< 5 ms` p99 added overhead** and **99.99% availability**.
- **Math:** 10M RPS across 20 regions ≈ `500K RPS/region`. A single Redis node caps at `~100K ops/s` → **therefore** we need a **sharded Redis Cluster per region** (~8–10 shards with headroom) PLUS **local token batching** for hot keys!
- **Key Storage:** 50M active keys × 64 bytes ≈ `3.2 GB RAM` total (easily fits in Redis RAM!).

### 2. API Contract & Data Model
```http
POST /v1/ratelimit/check
Content-Type: application/json
{ "client_id": "org_42", "route": "POST:/v1/orders", "cost": 1 }

200 OK | 429 Too Many Requests
X-RateLimit-Limit: 1000
X-RateLimit-Remaining: 412
Retry-After: 4
```

```sql
-- Control Plane Rule Store (PostgreSQL, cached in Envoy via xDS)
CREATE TABLE rate_limit_rules (
    rule_id        UUID PRIMARY KEY,
    scope_type     VARCHAR(16) NOT NULL CHECK (scope_type IN ('ORG', 'API_KEY', 'IP')),
    route_pattern  VARCHAR(128) NOT NULL,
    capacity       INT NOT NULL CHECK (capacity > 0),
    refill_per_sec NUMERIC(10,2) NOT NULL,
    fail_mode      VARCHAR(12) NOT NULL DEFAULT 'OPEN' CHECK (fail_mode IN ('OPEN', 'CLOSED')),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (scope_type, route_pattern)
);
-- Hot Redis Key Layout (Hash-tagged for single-slot cluster atomicity):
-- rl:{org_42}:POST:/v1/orders  -> HASH { tokens: 412.5, last_refill_ms: 1735344000123 }  TTL = 2 * window
```

### 3. High-Level Architecture

```mermaid
flowchart LR
    Client["Global Clients"] --> Edge["L7 API Gateway Fleet<br/>(Envoy + Local Limiter Cache)"]
    Edge -- "1. Fast Path: Check Local<br/>Token Batch / Hot-Key Cache" --> App["Upstream Services"]
    Edge -- "2. Atomic Redis Lua Script<br/>(Batch Refill / Sliding Counter)" --> Redis["Regional Redis Cluster<br/>(Sharded by hash(client_id))"]
    Redis -. "Async CRDT/Delta Gossip<br/>(Every 1–2s for Global Limits)" .-> PeerRedis["Other Regions' Redis"]
    Admin["Control Plane / Rule UI"] --> ConfigDB["Rule Store (Postgres/etcd)"]
    ConfigDB -- "Push via xDS / PubSub" --> Edge
```

### 3. Senior Deep Dives (Where L5 Offers Are Won)
1. **Atomic Execution Without Race Conditions (Redis Lua Script):**
   - Never do `GET → compute in app → SET` (race condition drops counts!). Execute a **Sliding Window Counter** or **Token Bucket** inside a single **Redis Lua script** (runs atomically on Redis's single thread in 1 RTT!).
   - **Sliding Window Counter Formula (Best Memory-vs-Accuracy Trade-Off):**
     `est_count = prev_window_count * (1 - elapsed_fraction) + curr_window_count` — uses only **2 integers per key** ($O(1)$ RAM!) with `< 0.01%` approximation error!
2. **Eliminating the Redis Hop for 100K RPS Hot Keys (Local Token Batching):**
   - If a mega-tenant sends 200K RPS, hitting 1 Redis shard melts it! Each Envoy pod maintains a **local token buffer** — instead of requesting `1` token per call from Redis, it claims a **batch of `K=50` tokens** (dynamically scaled by request rate!) and decrements locally in **100 nanoseconds**!
3. **Global Multi-Region Limits (PACELC Trade-Off):**
   - Synchronous cross-continent Redis calls add 150ms RTT (violates `< 5ms` SLA!).
   - **Solution:** Enforce limits **locally per region** and asynchronously broadcast usage deltas every 500ms–2s (or dynamically allocate regional quota slices based on live regional traffic share!). Accept slight temporary overshoot (e.g., 5–10% across regions during bursts) in exchange for `< 2ms` latency!
4. **Failure Mode — Fail-Open vs. Fail-Closed:**
   - Redis cluster unreachable? **Fail-Open** (allow traffic with conservative local per-pod fallback cap!) for core revenue paths (`/checkout`), and **Fail-Closed** (`429/503`) for security-critical auth/password endpoints (`/login`)!

---

## Case Study 2: Distributed Job Scheduler & Delayed Task Engine (100M Jobs/Day)

**Target Loops:** Google, Uber, Microsoft, Amazon EventBridge, Atlassian

### 1. Scope & Scale Math
- **Goal:** Schedule one-shot (`run_at`) and recurring (`cron`) jobs; execute **at-least-once** within `±2 seconds` of target time; support retries, priorities, and horizontal scaling to **100M jobs/day** (~1,200 avg jobs/sec, **10K jobs/sec peak** at top-of-the-hour `:00` spikes!).
- **Storage:** 100M jobs/day × 1 KB × 30-day retention ≈ `3 TB` → sharded time-bucketed relational store (Postgres / CockroachDB / DynamoDB).

### 2. API Contract & Partitioned Job Store DDL
```http
POST /v1/jobs
Idempotency-Key: inv-2026-09-8841
{ "tenant_id": "t_9", "queue": "CRITICAL", "run_at": "2026-12-28T09:00:00Z", "cron": null, "payload": {...} }

202 Accepted  { "job_id": "job_01J...", "status": "SCHEDULED" }
```

```sql
-- Time-bucketed PostgreSQL table (1-minute bucket + 16-way salt prevents single-page lock hot spots)
CREATE TABLE scheduled_jobs (
    minute_bucket    BIGINT NOT NULL,                -- FLOOR(EXTRACT(EPOCH FROM run_at) / 60)
    shard_salt       SMALLINT NOT NULL,              -- 0..15
    job_id           UUID NOT NULL,
    tenant_id        UUID NOT NULL,
    idempotency_key  VARCHAR(128) NOT NULL,
    priority         SMALLINT NOT NULL DEFAULT 1,    -- 0=CRITICAL, 1=DEFAULT, 2=BULK
    status           VARCHAR(16) NOT NULL CHECK (status IN ('PENDING','QUEUED','RUNNING','DONE','DLQ')),
    run_at           TIMESTAMPTZ NOT NULL,
    lease_until      TIMESTAMPTZ,
    fencing_token    BIGINT NOT NULL DEFAULT 0,
    attempts         SMALLINT NOT NULL DEFAULT 0,
    payload          JSONB NOT NULL,
    PRIMARY KEY (minute_bucket, shard_salt, job_id),
    UNIQUE (tenant_id, idempotency_key, minute_bucket)
) PARTITION BY RANGE (minute_bucket);

CREATE INDEX idx_jobs_poll ON scheduled_jobs (minute_bucket, shard_salt, status, run_at)
    WHERE status IN ('PENDING', 'QUEUED');
```

### 3. High-Level Architecture

```mermaid
flowchart LR
    API["Submission API<br/>(Idempotency-Key)"] --> DB[("Sharded Job Store<br/>Partitioned by (time_bucket, shard_id)")]
    Poller["Time-Bucket Pollers<br/>(Leased per Shard via etcd)"] -- "Poll next 60s window<br/>FOR UPDATE SKIP LOCKED" --> DB
    Poller -- "Enqueue Ready Jobs<br/>(High / Normal / Low Priority)" --> Q["Kafka / SQS<br/>Priority Queues"]
    Q --> Workers["Stateless Worker Fleet<br/>(Heartbeat Lease + Fencing Token)"]
    Workers -- "Status + Next Cron Run" --> DB
    Workers -- "Failed > Max Retries" --> DLQ["Dead-Letter Queue + Alerts"]
```

### 3. Senior Deep Dives
1. **Why Polling `WHERE run_at <= NOW()` Fails at 100M Rows (Time-Bucket Sharding!):**
   - A single giant table indexed on `run_at` causes lock contention and massive table bloat.
   - **Solution:** Partition jobs by **minute time-buckets + random salt** `(minute_bucket = floor(run_at / 60s), salt = 0..15)`. Each Poller leases a bucket shard, fetches due jobs in bulk using `FOR UPDATE SKIP LOCKED` (updating `status = 'QUEUED', lease_until = NOW() + 60s`), and pushes them into priority queues!
2. **Preventing Duplicate Execution & Zombie Workers:**
   - What if Worker A runs a 90-second job while its lease expires at 60 seconds, so Worker B starts the exact same job?
   - **Two-Part Fix:** (a) Worker A sends a periodic **Heartbeat** every 20s to extend its lease; (b) every execution attempt increments a monotonic **`attempt_fencing_token`** passed to downstream idempotent handlers (if Worker A wakes up late, its stale token is rejected!).
3. **Surviving Top-of-the-Hour `:00` Cron Thundering Herds:**
   - 40% of user cron jobs schedule at `00:00` sharp! **Fixes:** (1) Support **cron jitter** (`0 * * * * ~5m` spreads execution cleanly), (2) **Pre-fetch** jobs 30 seconds ahead into worker memory delay wheels, (3) Separate **Priority Queues** (`CRITICAL`, `DEFAULT`, `BULK`) with weighted fair dequeuing so 500K bulk report jobs never starve a 10ms billing webhook!
4. **Preventing Cron Missed-Run Storms:** When scheduling the next occurrence of a recurring job, update the current row to `COMPLETED` and insert the next run in the **same single ACID transaction** using a deterministic `idempotency_key = hash(job_id, scheduled_epoch)`!

---

## Case Study 3: Distributed Key-Value Store (Dynamo / Cassandra vs. Spanner Trade-Offs)

**Target Loops:** Google L5, Amazon L6, Meta E5, Microsoft Azure

### 1. Scope & Core Decision
- **Goal:** Store petabytes of `(key, value)` pairs (`< 1 MB` values), `1M+ ops/sec`, high availability (`99.99%`), linear horizontal scalability, tunable consistency.
- **Core Architectural Split to State Upfront:**
  - **Path A (AP / Eventual — Dynamo / Cassandra):** Consistent Hashing Ring + Virtual Nodes + Quorum ($N=3, W=2, R=2$) + LSM-Tree node engine. Ultra-low latency, survives multi-AZ partitions, handles conflicts via Vector Clocks / CRDTs.
  - **Path B (CP / Linearizable — Spanner / CockroachDB / TiKV):** Range-partitioned shards (**Tablets / Ranges**) where **each shard is its own 3-node Raft Consensus Group**! Guarantees strict linearizability & distributed transactions (via 2PC across Raft groups).

### 2. API Contract & Storage Schema (Cassandra / Dynamo Style)
```protobuf
service KeyValueStore {
  rpc Get(GetRequest) returns (GetResponse);       // consistency: ONE | QUORUM | ALL
  rpc Put(PutRequest) returns (PutResponse);       // includes vector_clock / context token
  rpc Delete(DeleteRequest) returns (DeleteResponse);
}
```

```sql
-- Wide-Column / Cassandra Equivalent Schema (Partitioned by consistent-hashed key)
CREATE KEYSPACE kv_prod WITH replication = {
  'class': 'NetworkTopologyStrategy', 'us-east': 3, 'eu-west': 3
};
CREATE TABLE kv_prod.entries (
    key_hash       BLOB,          -- Partition Key (Murmur3 token on Consistent Hash Ring)
    sub_key        TEXT,          -- Clustering Key (sorted inside SSTables)
    value_bytes    BLOB,
    vector_clock   MAP<TEXT, BIGINT>,
    tombstone_ts   BIGINT,
    PRIMARY KEY ((key_hash), sub_key)
) WITH gc_grace_seconds = 864000  -- 10-day tombstone retention prevents zombie resurrection!
  AND compaction = { 'class': 'LeveledCompactionStrategy' };
```

### 3. High-Level Architecture (Leaderless Dynamo-Style Node Internals)

```mermaid
flowchart TB
    Client["Client"] --> Coord["Coordinator Node<br/>(Consistent Hash Ring + VNodes)"]
    Coord -- "Write (W=2 of N=3)" --> N1["Replica 1 (AZ-a)<br/>WAL + MemTable + SSTables"]
    Coord -- "Write" --> N2["Replica 2 (AZ-b)<br/>WAL + MemTable + SSTables"]
    Coord -- "Write (Down!)" --> N3["Replica 3 (AZ-c)<br/>(Hinted Handoff Standby)"]
    N1 -. "Anti-Entropy Sync<br/>(Merkle Tree Diff)" .- N2
```

### 3. Senior Deep Dives
1. **Cluster Membership & Failure Detection (Gossip Protocol):**
   - No central SPOF registry! Every second, each node exchanges heartbeat tables with 2–3 random peers (**Gossip** — propagates state to 1,000 nodes in $O(\log N)$ rounds!). Use **Phi Accrual Failure Detector** (continuous suspicion score $\phi$ based on heartbeat jitter rather than a brittle hard timeout!).
2. **Fast Synchronization After Outages (Merkle Trees):**
   - When Replica 3 comes back online after 2 hours, scanning 500 GB of keys to find 1,200 missed writes would saturate the network!
   - Instead, each node maintains a **Merkle Tree (Hash Tree)** over its key range: peers compare root hashes → recurse *only* down differing subtrees → pinpoint the exact 1,200 missing keys in **$O(\log N)$ bandwidth**!
3. **Storage Engine Per Node (WAL + LSM-Tree + Bloom Filters):**
   - Refer directly to Chapter 3: sequential WAL `fsync()` → RAM MemTable → immutable SSTables + Bloom Filters + Leveled Compaction.
4. **Handling Permanent Deletes (Tombstones & GC Grace Period):**
   - If Replica 3 was offline when a `DELETE` happened and compaction immediately erased the tombstone on R1/R2, Replica 3 would **resurrect the deleted zombie key** during anti-entropy sync!
   - **Fix:** Keep tombstones for `gc_grace_seconds` (e.g., 10 days) and run anti-entropy repair within that window!

---

## Case Study 4: Global Search Autocomplete / Typeahead (`< 50 ms` p99)

**Target Loops:** Google, Amazon, Meta, Atlassian

### 1. Scope & Scale Math
- **Goal:** Return **Top 5–10 query completions** as the user types every keystroke (`< 50 ms` p99 end-to-end!), supporting **50M DAU**, ~10 searches/day × 5 keystrokes/search = **2.5B autocomplete requests/day** (`~30K avg RPS`, **`100K peak RPS`**).
- **Storage:** 100M unique historical queries × ~30 bytes ≈ `3 GB` raw text → **Trie with Top-10 precomputed per prefix node** fits easily in **~20–40 GB RAM** (sharded across a few in-memory nodes!).

### 2. API Contract & Trie Snapshot Metadata Schema
```http
GET /v1/autocomplete?q=sys&locale=en-US&limit=5
Cache-Control: public, max-age=300  (for prefixes <= 3 chars at Edge CDN)

200 OK
{ "prefix": "sys", "suggestions": [
    { "query": "system design interview", "score": 98420 },
    { "query": "system design primer",    "score": 71200 }
]}
```

```sql
-- Offline Aggregated Phrase Weights (PostgreSQL / BigQuery source for immutable Trie snapshots)
CREATE TABLE autocomplete_phrases (
    locale         VARCHAR(10) NOT NULL,
    phrase         VARCHAR(64) NOT NULL,
    decayed_score  DOUBLE PRECISION NOT NULL,  -- Exponential decay: score * e^(-lambda * dt)
    is_blocked     BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at     TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (locale, phrase)
);
```

### 3. High-Level Architecture (Decoupled Read Path vs. Offline/Streaming Build Path)

```mermaid
flowchart LR
    User["User Keystroke<br/>(Debounced 100ms +<br/>Browser Local Cache)"] --> CDN["Edge CDN / PoP<br/>(Caches top 1–3 char prefixes!)"]
    CDN -- "Cache Miss" --> TrieSvc["Stateless Prefix Read Fleet<br/>(Sharded In-Memory Trie /<br/>Precomputed Top-K per Node)"]

    SearchLogs["Completed Search Events<br/>(Kafka)"] --> Agg["Streaming + Batch Aggregator<br/>(Exponential Decay Weights +<br/>Toxic/PII Filter)"]
    Agg --> Snap["Immutable Trie Snapshot<br/>(S3 / Object Store)"]
    Snap -- "Atomic Blue/Green Swap<br/>Every 15–60 min" --> TrieSvc
```

### 3. Senior Deep Dives
1. **Why We NEVER Mutate the Live Serving Trie Per Search:**
   - Mutating a shared Trie on 100K writes/sec causes lock contention, GC pauses, and corrupts read p99!
   - **Solution:** Separate **Read Path** (read-only, lock-free immutable Trie snapshot loaded into RAM!) from **Write/Aggregation Path** (sample logs at 1–10%, aggregate with **Exponential Time Decay** so breaking news trends fast without erasing evergreen queries, build a fresh Trie snapshot offline/nearline, and **atomically pointer-swap** into serving nodes!).
2. **Client & Edge Optimizations (Cuts Backend Traffic by 80%!):**
   - **Debounce** keystrokes by `100ms` (don't fire on every character while typing fast!).
   - **Browser & CDN Caching:** 1-char and 2-char prefixes (`"a"`, `"am"`, `"ama"`) account for huge traffic and rarely change minute-to-minute — cache at CDN (`Cache-Control: max-age=300`)!
   - **Cap Prefix Length:** Only index prefixes up to **30–50 characters** (99% of autocomplete happens in the first 15 chars!).
3. **Sharding the Trie Without Skew:**
   - Naive sharding by first letter (`'a'` → Shard 1, `'z'` → Shard 26) creates massive skew (`'s'` has 50× more queries than `'x'`)!
   - **Fix:** **Range-Shard by Historical Prefix Volume** (`"aa"–"am"` → Shard 1, `"an"–"az"` → Shard 2, `"x"–"z"` → Shard 16) using a tiny ZooKeeper/etcd routing map!
4. **Safety, Personalization & Typo Tolerance:**
   - Run a **Blocklist / Safety Classifier** during snapshot build (and an emergency instant-delete override table in Redis for sudden PR/legal takedowns!).
   - Merge **Global Top-K** with **User Personal History** (tiny per-user Redis ZSET) + **Regional/Language Shards**!

---

## Case Study 5: Real-Time Ad-Click Analytics & Aggregation Pipeline (Apache Flink + Watermarks)

**Target Loops:** Google Ads, Meta Ads, Amazon Ads, Uber, TikTok, Confluent

### 1. Scope & Scale Math
- **Goal:** Ingest global ad clicks, compute **1-minute tumbling aggregations** (clicks, spend, unique users per `campaign_id` / `country`) with **`< 5 seconds` dashboard freshness**, **billing-grade accuracy (no double-counting!)**, and handle mobile events arriving **up to 2 minutes late** out of order.
- **Scale Math:** `1M peak clicks/sec` (~`30B clicks/day`), `~200 bytes/event` = **`200 MB/s` peak ingestion** (~`6 TB/day` raw). Aggregated 1-minute metrics across 10M active ads shrink data by **~1,000×**!

### 2. API Contract & OLAP Storage DDL (ClickHouse / Pinot)
```http
POST /v1/events/click  (Edge Collector — returns 204 immediately after Kafka ack)
{ "click_id": "clk_01J...", "ad_id": "ad_901", "campaign_id": "cmp_44",
  "user_id": "u_77", "event_time_ms": 1735344012450, "cpc_micros": 450000 }

GET /v1/analytics/campaigns/cmp_44?from=2026-12-28T00:00Z&to=2026-12-28T01:00Z&granularity=1m
200 OK  { "buckets": [ { "window_start": "...", "clicks": 14820, "spend_usd": 6669.00 } ] }
```

```sql
-- ClickHouse Real-Time OLAP Table (Columnar MergeTree partitioned by day, sorted by query filter keys!)
CREATE TABLE ad_click_metrics_1m (
    window_start   DateTime,
    advertiser_id  UInt64,
    campaign_id    UInt64,
    ad_id          UInt64,
    country        LowCardinality(String),
    click_count    UInt64,
    spend_micros   UInt64,
    version_ts     UInt64   -- Monotonic timestamp so late-data corrections overwrite cleanly
) ENGINE = ReplacingMergeTree(version_ts)
PARTITION BY toYYYYMMDD(window_start)
ORDER BY (advertiser_id, campaign_id, window_start, ad_id, country);
```

### 3. High-Level Architecture

```mermaid
flowchart LR
    Edge["Ad Edge Collectors<br/>(Bot Filter + Signature Verify)"] -- "Partition by campaign_id<br/>(or salted hot campaigns)" --> Kafka["Kafka Raw Clicks<br/>(128+ Partitions, 7d Retention)"]
    Kafka --> Flink["Apache Flink Cluster<br/>1. Dedupe (click_id in RocksDB)<br/>2. Event-Time 1m Tumbling Window<br/>3. Watermarks + Late Side Output"]
    Flink -- "Chandy-Lamport Checkpoints<br/>(Every 30s)" --> S3CP[("S3 Checkpoint Store")]
    Flink -- "Upsert Aggregated Windows<br/>(Idempotent Write)" --> OLAP[("ClickHouse / Apache Pinot<br/>Real-Time Dashboard OLAP")]
    Kafka -- "Raw Immutable Archive" --> Lake[("S3 Iceberg / Parquet<br/>Hourly Billing Reconciliation")]
```

### 4. Senior Deep Dives (Where L5 Offers Are Won)
1. **Event-Time vs. Processing-Time & Watermarks (The #1 Streaming Concept!):**
   - Never window by server **Processing Time**! If a mobile user clicks an ad inside a subway tunnel and reconnects 45 seconds later, Processing Time assigns the click to the wrong minute and breaks billing reconciliation.
   - Use **Event-Time** with a **Bounded-Out-Of-Orderness Watermark**: $W(t) = \max(\text{seen\_event\_time}) - L$ (e.g., $L = 15\text{s}$). When $W(t)$ passes a window's end time (`10:01:00`), Flink triggers and emits the window result!
   - **Late Data Handling:** Events arriving *after* the watermark (e.g., 2 minutes late) are NOT silently dropped! Route them via **Allowed Lateness** (re-emit an updated `version_ts` upsert into `ReplacingMergeTree`) or a **Late Side Output** merged during hourly batch reconciliation!
2. **End-to-End Exactly-Once Semantics (Chandy-Lamport Checkpoints):**
   - How does Flink survive a node crash without double-counting clicks? Every 30 seconds, Flink injects **Checkpoint Barriers** into the Kafka stream. When each operator receives barriers from all upstream partitions, it asynchronously snapshots its **RocksDB keyed state** (in-flight window counters + `click_id` dedup map) alongside the exact Kafka consumer offsets to S3!
   - Downstream sinks use **Idempotent Upserts** keyed by `(window_start, ad_id, country)` (or Two-Phase Commit sinks) so replaying from the last checkpoint produces bit-identical totals!
3. **Click Fraud & Duplicate Suppression at 1M RPS:**
   - Double-taps and replay bots send duplicate `click_id`s. Store seen `click_id`s in Flink's local **RocksDB state with a 15-minute TTL** (with an in-memory Bloom Filter in front of RocksDB SSTables) — handles 1M lookups/sec with sub-millisecond local NVMe access!
4. **Solving Hot-Campaign Skew (Super Bowl Ad = 300K Clicks/Sec on 1 Partition!):**
   - Keying directly by `campaign_id` melts a single Flink task slot during a viral campaign!
   - **Fix (Two-Stage Pre-Aggregation / Local-Global Combine):** Stage 1 keys by `(campaign_id, salt 0..63)` to aggregate 64× in parallel, then Stage 2 sums the 64 partial counts per minute (only 64 tiny rows/min!) by `campaign_id`!

---

## Case Study 6: Distributed Web Crawler (10B Pages/Month — Mercator Architecture)

**Target Loops:** Google, Microsoft Bing, Perplexity/AI Search, Common Crawl, Atlassian

### 1. Scope & Scale Math
- **Goal:** Crawl and refresh **10 Billion web pages/month**, respecting `robots.txt` and per-host politeness limits, avoiding infinite spider traps, and eliminating duplicate content.
- **Scale Math:** $10^{10} / (2.5 \times 10^6\text{ s/month}) \approx \mathbf{4{,}000\text{ pages/sec avg}}$, **`10,000 pages/sec peak`**. At `500 KB` avg HTML → **`5 GB/s` peak ingress bandwidth** (~**5 PB/month** raw storage!).

### 2. API Contract & Crawl Frontier / Metadata DDLs
```http
POST /v1/crawl/seeds
{ "urls": ["https://docs.example.com/"], "priority": 10, "recrawl_interval_sec": 86400 }

GET /v1/crawl/status?url_hash=sha256_hex
200 OK  { "last_fetched_at": "2026-12-28T00:00Z", "http_status": 200, "simhash": "0x8a3f...", "s3_key": "..." }
```

```sql
-- Cassandra / ScyllaDB Seen-URL & Crawl State Store (Keyed by URL hash for O(1) dedup)
CREATE TABLE crawler.url_metadata (
    url_hash          BLOB PRIMARY KEY,      -- SHA-256 of canonicalized URL
    canonical_url     TEXT,
    host              TEXT,
    last_fetched_ts   BIGINT,
    next_crawl_ts     BIGINT,
    etag              TEXT,                  -- Supports conditional GET (If-None-Match -> 304!)
    content_simhash   BIGINT,                -- 64-bit locality-sensitive hash for near-dedup
    http_status       INT,
    s3_blob_uri       TEXT
);

-- Host Politeness & robots.txt Metadata (PostgreSQL + Local Worker Cache)
CREATE TABLE host_policies (
    host              VARCHAR(255) PRIMARY KEY,
    crawl_delay_ms    INT NOT NULL DEFAULT 1000,
    robots_rules      TEXT NOT NULL,
    robots_expires_at TIMESTAMPTZ NOT NULL,
    next_allowed_ts   BIGINT NOT NULL
);
```

### 3. High-Level Architecture (Mercator Frontier Design)

```mermaid
flowchart LR
    Seeds["Seed URLs"] --> Frontier["URL Frontier (Mercator)<br/>1. Front Queues (Priority 1..K)<br/>2. Back Queues (1 Queue per Host<br/>   + Min-Heap of next_allowed_ts)"]
    Frontier --> Fetcher["Async HTML Fetcher Fleet<br/>(Local DNS Cache + robots.txt Cache)"]
    Fetcher --> Parse["Content Parser &<br/>SimHash Near-Dedup"]
    Parse -- "Unique HTML" --> Archive[("S3 / HDFS Web Archive<br/>(WARC Blobs)")]
    Parse -- "Extracted Outlinks" --> Filter["URL Canonicalizer +<br/>Spider-Trap Filter +<br/>Sharded RocksDB/Bloom URL Dedup"]
    Filter -- "Unseen URLs" --> Frontier
```

### 4. Senior Deep Dives
1. **The Mercator URL Frontier (Priority + Politeness Without Starvation!):**
   - A single global FIFO queue either violates **politeness** (100 workers hit `example.com` simultaneously → IP banned!) or violates **priority** (low-value spam pages drown out high-PageRank news sites).
   - **Mercator Two-Layer Solution:**
     - **Front Queues ($F_1 \dots F_K$):** Classify URLs by priority/freshness (e.g., news homepage = High, deep blog archive = Low). A biased selector pulls more often from high-priority queues.
     - **Back Queues ($B_1 \dots B_M$):** Each back queue holds URLs for **strictly ONE hostname** (`nytimes.com`), paired with a **Min-Heap keyed by `next_allowed_fetch_time`**! After fetching 1 page from `nytimes.com`, re-insert its queue into the heap at `now + crawl_delay_ms` — **mathematically guarantees politeness** while keeping all 10,000 fetcher slots saturated across different hosts!
2. **Eliminating the DNS Resolution Bottleneck:**
   - Standard OS `getaddrinfo()` is synchronous and blocks threads for 20–100ms! At 10K pages/sec, public DNS resolvers throttle you immediately.
   - **Fix:** Run a dedicated **local caching async DNS resolver** (Unbound / CoreDNS) inside every crawler cluster with TTL caching and pinned IP pools!
3. **Near-Duplicate Content Detection (SimHash — Avoiding 30% Boilerplate Waste!):**
   - ~29% of the web is duplicate or near-duplicate pages (same article with different ad banners or URL tracking params `?utm_source=...`). Exact MD5/SHA-256 misses 1-byte differences!
   - **Fix (Google's SimHash):** Tokenize page shingles → compute a **64-bit SimHash fingerprint** where near-identical documents differ in **$\le 3$ bits (Hamming distance $\le 3$)**. Split the 64-bit hash into **4 × 16-bit bands** (Pigeonhole Principle: if two hashes differ in $\le 3$ bits, at least one 16-bit band matches **identically**!) → $O(1)$ lookup across billions of documents!
4. **URL Normalization & Spider-Trap Defenses:**
   - Canonicalize URLs before dedup (lowercase host, strip `#fragment`, sort query params, strip `utm_*` tracking params).
   - Block infinite **Spider Traps** (`/calendar/2026/12/28/next/next/...`, infinite session IDs, huge paths) via max URL length (`2048`), max path depth (`12`), max pages-per-domain quota, and repeating path-segment detection!

---

## 4. The Gauntlet (Infrastructure Case-Study Curveballs)

### Question 1: Rate Limiter — Handling GraphQL / AI Endpoints Where 1 Request Costs 1,000x Another
**Prompt (Stripe / Atlassian / OpenAI):** *A flat "100 requests/min" rate limiter fails when one `/graphql` query fetches 1 field and another joins 50 tables (or one LLM prompt uses 100K tokens). How do you evolve the architecture?*

- **Model L5 Walkthrough:**
  - Switch from **Request Counting (RPM)** to **Cost-Based Token Buckets**!
  - Compute query complexity score statically *before* execution (AST depth/field weight for GraphQL; `input_tokens + max_output_tokens` for LLMs), deduct `cost` permits atomically via Lua, and **reconcile/refund** the difference once actual execution cost is measured!

---

### Question 2: Job Scheduler — Preventing One Tenant From Starving Everyone Else
**Prompt (Atlassian / AWS):** *Tenant A schedules 2 million webhook jobs at 9:00 AM. Tenant B schedules 5 urgent password-reset emails at 9:00:01 AM. Under a shared FIFO queue, Tenant B waits 25 minutes. Fix it.*

- **Model L5 Walkthrough:**
  1. Separate **SLA Priority Tiers** (`P0: Auth/Transactional` vs. `P2: Bulk Webhooks`) into isolated queues + dedicated worker pools.
  2. Within the same tier, apply **Per-Tenant Concurrency Caps + Weighted Fair Queuing (Virtual Queues)** — pull round-robin across active tenants (or use **Shuffle Sharding** across worker pools) so no single tenant can consume >10% of shared worker capacity!

---

### Question 3: Distributed KV Store — Read Latency Spikes During Compaction
**Prompt (Google / ScyllaDB):** *In your LSM-Tree KV store, p50 read latency is 2ms, but p99 spikes to 180ms every 10 minutes during SSTable compaction. How do you eliminate tail-latency spikes?*

- **Model L5 Walkthrough:**
  1. **I/O Rate-Limit Compaction** (cap background compaction disk bandwidth to e.g. 20% of NVMe capacity so foreground reads stay prioritized!).
  2. **Hedged Requests (Google "Tail at Scale" Technique!):** If a read to Replica 1 hasn't returned within `p95` (e.g., 8ms), send a speculative duplicate read to Replica 2 and take whichever finishes first! Adds only ~5% extra load while slashing p99 latency by **50–80%**!

---

### Question 4: Autocomplete — Supporting Mid-String / Multi-Word Fuzzy Matching
**Prompt:** *A strict prefix Trie matches `"macbook pro"` when typing `"mac"`, but fails when a user types `"pro"` or `"mabook"` (typo). How do you extend it cleanly?*

- **Model L5 Walkthrough:**
  - **Multi-Word Matching:** Index **word suffixes** (`"pro"` → `"macbook pro"`) OR use an Elasticsearch Edge-Ngram / Completion Suggester alongside the Trie.
  - **Typo Tolerance (`edit distance <= 1`):** Either run bounded **Levenshtein Automaton DFS** on the Trie (fast for distance 1!) or route 0-result prefix lookups to a secondary **BK-Tree / Fuzzy Spellcheck** fallback index!

---

### Question 5: Ad-Click Analytics — One Idle Kafka Partition Froze Every Flink Window!
**Prompt (Google / Confluent / Uber):** *At 3:00 AM, traffic in a small region drops to zero so Kafka Partition #19 receives no events for 20 minutes. Suddenly, ALL 1-minute dashboards across the entire company stop updating! Why?*

- **Model L5 Walkthrough:**
  - A Flink operator's global watermark equals **`min(watermark across ALL input partitions)`**! Because Partition #19 has no incoming events, its watermark stays frozen at `03:00:00`, holding back the global watermark for every downstream window!
  - **L5 Fix:** Configure **Source Idleness Detection** (`WatermarkStrategy.withIdleness(Duration.ofSeconds(10))`). When a partition stays idle for >10s, Flink temporarily marks it idle and excludes it from the global `min()` calculation until new events arrive!

---

### Question 6: Web Crawler — JavaScript-Heavy SPAs & Malicious Infinite Tar-Pits
**Prompt (Google / Perplexity):** *30% of modern sites return an empty `<div id="root"></div>` unless JavaScript executes, AND a malicious domain streams 1 byte every 5 seconds forever to tie up your crawler threads. How do you handle both without tanking throughput?*

- **Model L5 Walkthrough:**
  1. **Two-Tier Rendering Pipeline:** Keep 90% of crawls on ultra-fast stateless HTTP/HTML fetchers (10K RPS/cluster). Route only pages detected as JS-shells (or whitelisted SPA domains) to a separate, heavily rate-limited **Headless Chromium Pool** (isolated in microVMs with strict 5s CPU/wall-clock timeouts and ad/tracker domain blocking!).
  2. **Defending Against Slow-Loris / Tar-Pit Servers:** Enforce **BOTH** per-read socket idle timeout (`3s`) AND an **absolute total request deadline (`10s`)** PLUS a **max response body cap (`5 MB`)** — aborting any slow-dripping connection immediately so fetch slots never starve!

---

### Chapter 16 Quick-Reference Checklist
- [ ] In Rate Limiter HLD, do I combine Redis Lua scripts, Local Token Batching for hot keys, and explicit Fail-Open vs. Fail-Closed policies?
- [ ] In Job Scheduler HLD, do I use Time-Bucket Sharding + `SKIP LOCKED` + Lease Heartbeats + Fencing Tokens + Priority isolation?
- [ ] In Distributed KV HLD, can I articulate Gossip, Merkle Trees, Tombstone GC grace periods, and Hedged Requests?
- [ ] In Autocomplete HLD, do I separate the immutable lock-free serving Trie from the offline/streaming exponential-decay builder?
- [ ] In Real-Time Analytics HLD, can I explain Event-Time Watermarks, Late-Data Side Outputs, Idle-Partition Watermark Stalls, Chandy-Lamport Checkpoints, and 2-Stage Hot-Key Combine?
- [ ] In Web Crawler HLD, can I draw the Mercator Front/Back Politeness Frontier, Local Async DNS, 64-bit SimHash 4-band dedup, and Spider-Trap limits?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Rate Limiter (10M RPS):** Sharded Redis + atomic Lua Sliding Counter + **Local Envoy Token Batching** for hot keys + Fail-Open (revenue) vs Fail-Closed (auth).
- **Job Scheduler (100M/d):** Minute time-bucket + salt sharding + `FOR UPDATE SKIP LOCKED` + Heartbeat Leases + **Fencing Tokens** + Priority Queues.
- **Distributed KV & Autocomplete:** KV = Consistent Hash + VNodes + Gossip + Merkle Trees + `gc_grace_seconds` tombstones; Typeahead = immutable RAM Trie snapshots + CDN for 1–3 char prefixes.
- **Ad-Click Flink & Web Crawler:** Flink = **Event-Time Watermarks + Source Idleness + Late Side Outputs + Chandy-Lamport Checkpoints**; Crawler = **Mercator Front/Back Politeness Frontier + Local DNS + 64-bit SimHash (4×16b bands)**.
