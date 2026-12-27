# Chapter 17: HLD Case Studies — Global Products

> *"Product System Design interviews (Meta, Atlassian, Google, Amazon, Netflix) test whether you can translate messy human workflows — typing together in a doc, messaging 500M people, scrolling a celebrity feed, moving real money, streaming 4K video — into clean, rock-solid distributed systems."*

---

> **30-Second Real-World Hook:** Every customer ride payment credited the exact same single `merchant_id = 'uber'` wallet row in Postgres — and at 3,000 TPS, row-lock contention collapsed throughput to 200 TPS. Product HLD interviews test how you turn messy global workflows into lock-free, low-latency distributed systems.

## Case Study 5: Real-Time Collaborative Document Editor (Google Docs / Atlassian Confluence)

**Target Loops:** Google, Atlassian, Microsoft, Notion, Figma

### 1. Scope & Core Technical Choice
- **Goal:** Multiple users edit the same document simultaneously (`< 100 ms` keystroke sync across peers), live cursors/presence, version history, and **offline editing with automatic merge on reconnect**.
- **Scale Math:** 50M DAU, ~2M concurrent active editors, ~2 ops/sec/editor ≈ `4M tiny ops/sec` (~100 bytes each = `400 MB/s`), mostly localized within small groups of 2–50 collaborators per document!

### 2. The #1 Senior Decision: OT vs. CRDT

| Dimension | **Operational Transformation (OT)** *(Google Docs)* | **CRDT — e.g., Yjs / Automerge** *(Figma, Confluence, Linear)* |
| :--- | :--- | :--- |
| **How Conflicts Resolve** | A **central server** assigns a canonical sequence number and transforms concurrent ops (`insert(pos=3)` shifted to `pos=4`) before broadcasting. | Every character has a **globally unique fractional/Lamport ID** (`RGA` / `Fugue`). Edits are mathematically **commutative & associative** — any merge order converges to the exact same state! |
| **Offline & Peer-to-Peer** | Harder (requires rebasing long offline queues against central server). | **Native!** Merge offline edits effortlessly without central coordination. |
| **Server Complexity** | High (central transform engine is notoriously tricky to prove bug-free). | Low (server is mostly a fast relay + durable log/snapshot store!). |
| **Memory / Metadata Overhead** | Low (plain text + revision int). | Higher (per-character IDs + tombstones; requires periodic garbage-collected snapshots). |

### 3. API Contract & Storage Schemas
```http
WS  wss://collab.acme.com/v1/docs/{doc_id}?token=JWT
-> Client Op:  { "client_id": "c_7", "base_rev": 1042, "crdt_delta_b64": "..." }
<- Broadcast:  { "server_rev": 1043, "author": "u_2", "crdt_delta_b64": "..." }
```

```sql
-- Metadata & Snapshot Pointer (PostgreSQL)
CREATE TABLE documents (
    doc_id            UUID PRIMARY KEY,
    owner_id          UUID NOT NULL,
    latest_rev        BIGINT NOT NULL DEFAULT 0,
    snapshot_rev      BIGINT NOT NULL DEFAULT 0,
    snapshot_s3_uri   TEXT NOT NULL,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Append-Only Operation Log (Cassandra — Partitioned by doc_id + rev_bucket to cap partition size!)
CREATE TABLE collab.doc_ops (
    doc_id       UUID,
    rev_bucket   INT,          -- server_rev / 10000 prevents unbounded wide partitions
    server_rev   BIGINT,
    author_id    UUID,
    delta_bytes  BLOB,
    created_at   TIMESTAMP,
    PRIMARY KEY ((doc_id, rev_bucket), server_rev)
) WITH CLUSTERING ORDER BY (server_rev ASC);
```

### 4. High-Level Architecture (Sticky Document Collaboration Gateway)

```mermaid
flowchart LR
    U1["User A (WebSocket)"] --> Edge["L7 Proxy<br/>(Consistent Hash by doc_id!)"]
    U2["User B (WebSocket)"] --> Edge
    Edge --> Collab["Collaboration Server<br/>(Holds hot doc_id in RAM +<br/>Applies OT/CRDT + Broadcasts)"]
    Collab -- "Append Op Log<br/>(Async Batch every 500ms)" --> OpLog[("Op Log Store<br/>(Cassandra / Kafka)")]
    Collab -- "Periodic Full Snapshot<br/>(Every 100 ops or 60s)" --> S3[("Snapshot Blob Store (S3) +<br/>Postgres Metadata / ACLs")]
    Collab -. "Multi-Pod Fan-Out<br/>(if >1 pod holds doc)" .- PubSub["Redis Pub/Sub"]
```

### 4. Senior Deep Dives
1. **Why Consistent Hashing by `doc_id` Is Game-Changing:** Routing all editors of `doc_42` to the **same Collaboration Server** lets it hold the live document state in RAM and broadcast keystrokes directly over local WebSockets in `< 20 ms` (with Redis Pub/Sub only needed as a cross-node fallback during rolling deploys or viral 1,000-viewer docs!).
2. **Snapshots + Op-Log Compaction (Fast Document Load!):** Replaying 500,000 historical keystrokes when opening a doc would take 10 seconds! Periodically compact `Snapshot(rev=10,000)` to S3; opening a doc simply fetches `Snapshot(10,000)` + replays the tiny tail `ops[10,001..10,042]` in `< 50 ms` — AND powers **Time-Travel Version History** for free!
3. **Separating Ephemeral Presence from Durable Edits:** Never write cursor positions or "Alice is typing..." to disk or Kafka! Broadcast presence purely in-memory over WebSockets with a 5-second heartbeat TTL.

---

## Case Study 6: Global Real-Time Chat System (WhatsApp / Slack — 500M DAU)

**Target Loops:** Meta E5, Microsoft Teams, Slack, Atlassian

### 1. Scope & Scale Math
- **Goal:** 1-on-1 chat, group chat (up to 500 members — plus Slack curveball: 50K-member channel!), online/offline delivery, read receipts, strict per-conversation message ordering, multi-device sync.
- **Math:** 500M DAU × 40 messages/day = `20B msgs/day` ≈ `230K avg msg/s`, **`700K peak msg/s`**. Concurrent open WebSockets ≈ `50M connections` → at ~100K WebSockets per tuned `epoll`/Go/Erlang gateway node, we need **`~500–600 Chat Gateway nodes`**!
- **Storage:** `20B msgs/day × 200 B = 4 TB/day ≈ 1.4 PB/year` → **LSM-Tree Wide-Column Store (Cassandra / HBase / ScyllaDB)** partitioned by `(conversation_id, message_id DESC)`!

### 2. API Contract & Cassandra Message Schema
```http
WS   wss://chat.acme.com/v1/ws   -> { "type": "SEND", "conv_id": "c_88", "client_msg_id": "uuid", "body": "hi" }
GET  /v1/conversations/{conv_id}/messages?before_seq=9021&limit=50
```

```sql
-- Cassandra Message Store (Time-bucketed Partition Key prevents 10-year chats from exceeding 100MB!)
CREATE TABLE chat.messages_by_conv (
    conversation_id  UUID,
    month_bucket     INT,       -- e.g. 202612 (YYYYMM)
    seq_id           BIGINT,    -- Server-assigned monotonic per-conversation sequence
    sender_id        UUID,
    client_msg_id    UUID,      -- Idempotent retry deduplication
    body_ciphertext  BLOB,
    created_at       TIMESTAMP,
    PRIMARY KEY ((conversation_id, month_bucket), seq_id)
) WITH CLUSTERING ORDER BY (seq_id DESC);

-- Inbox Metadata (Last-read cursor & unread counters per user)
CREATE TABLE chat.user_conversations (
    user_id            UUID,
    conversation_id    UUID,
    last_read_seq_id   BIGINT,
    last_msg_ts        TIMESTAMP,
    PRIMARY KEY ((user_id), last_msg_ts, conversation_id)
) WITH CLUSTERING ORDER BY (last_msg_ts DESC);
```

### 3. High-Level Architecture

```mermaid
flowchart LR
    Alice["Alice (WS)"] --> GW1["Stateful WS Gateway #1"]
    GW1 -- "gRPC SendMessage" --> ChatSvc["Stateless Chat Service<br/>(Assigns Monotonic SeqID)"]
    ChatSvc --> DB[("Message Store (Cassandra)<br/>PK: conversation_id<br/>CK: seq_id DESC")]
    ChatSvc --> Dir["Session Directory (Redis)<br/>user_id → [gateway_node_id]"]
    ChatSvc -- "Online: Direct gRPC Push" --> GW2["Stateful WS Gateway #2"]
    GW2 --> Bob["Bob (WS)"]
    ChatSvc -- "Offline: Async Push" --> Push["APNs / FCM Push Queue"]
```

### 4. Senior Deep Dives
1. **Per-Conversation Ordering Without Wall-Clock Bugs:** Never order messages by client timestamps (phones have skewed clocks!). The Chat Service assigns a **server-side Snowflake / per-conversation monotonic `seq_id`** (`1, 2, 3...`), guaranteeing every participant and device displays the exact same conversation order!
2. **Small Group (≤ 500) vs. Mega-Channel (50K Members — Slack Curveball!):**
   - *Small Group:* Fan-out on write — look up each member's active gateway in Redis and push directly.
   - *Mega-Channel (50K members):* Don't copy 50K rows to every user's inbox! Store the message **once** in `channel_messages(channel_id, seq_id)`. Maintain a channel-level Pub/Sub subscription per Gateway node (so if 200 members sit on Gateway #7, send **1 message** to Gateway #7 and let it fan out locally in memory!).
3. **Sync-On-Reconnect & Multi-Device Consistency:** Each device persists `last_acked_seq_id` per conversation locally (SQLite). After waking from airplane mode, the client sends `GET /sync?since_cursor=...` and pulls every missed message cleanly in chronological batches — eliminating message gaps!
4. **Presence Heartbeat Storm Prevention:** Never broadcast "User X came online" to all 1,000 friends globally on every reconnect! Use **Lazy / Pull-on-Open Presence** (only query/subscribe to presence for contacts currently visible in the user's open chat list!) with a 30s Redis TTL heartbeat!

---

## Case Study 7: High-Scale Social Timeline / Home Feed (X / Instagram / LinkedIn)

**Target Loops:** Meta E5, Google, Amazon, LinkedIn

### 1. Scope & Scale Math
- **Goal:** Follow users, publish posts (text + media), render personalized Home Feed (`< 200 ms` p99).
- **Math:** 300M DAU, 100:1 read/write ratio → **`300K feed reads/s`**, **`3K post writes/s`**.

### 2. API Contract & Timeline Data Model
```http
POST /v1/posts                      { "text": "...", "media_ids": ["m_1"] }  -> 201 Created { "post_id": "7284..." }
GET  /v1/feed/home?cursor=728400&limit=30   -> 200 OK { "items": [...], "next_cursor": "728310" }
```

```sql
-- Canonical Post & Follow Graph (Sharded PostgreSQL / MySQL)
CREATE TABLE posts (
    post_id       BIGINT PRIMARY KEY,       -- 64-bit Snowflake ID (time-sortable!)
    author_id     BIGINT NOT NULL,
    body          TEXT NOT NULL,
    media_urls    JSONB,
    is_deleted    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_posts_author_time ON posts (author_id, post_id DESC);

CREATE TABLE follows (
    follower_id   BIGINT NOT NULL,
    followee_id   BIGINT NOT NULL,
    is_celebrity  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (follower_id, followee_id)
);
CREATE INDEX idx_follows_followee ON follows (followee_id, follower_id);
-- Redis Home Timeline (ONLY 16 bytes/entry!):
-- ZADD timeline:{user_id} <snowflake_post_id> <post_id>  +  ZREMRANGEBYRANK timeline:{user_id} 0 -501
```

### 3. The Signature Senior Architecture: Hybrid Fan-Out!

```mermaid
flowchart TB
    Author["Author Publishes Post"] --> PostSvc["Post Service"]
    PostSvc --> PostDB[("Post Store (Sharded DB) +<br/>Media via S3 Presigned + CDN")]
    PostSvc --> Check{"Author Followers<br/>> 10K (Celebrity)?"}
    Check -- "No (99.9% Normal Users)<br/>Fan-Out-On-Write (Push)" --> Kafka["Kafka Fan-Out Workers"]
    Kafka --> Inbox[("Precomputed Home Timelines<br/>Redis Lists/ZSETs<br/>(Stores ONLY post_id + score!)")]
    Check -- "Yes (0.1% Celebrities)<br/>Fan-Out-On-Read (Pull)" --> CelebCache[("Celebrity Post Cache<br/>(Author's Recent Posts)")]

    Viewer["Viewer Requests Feed"] --> FeedSvc["Feed Aggregator + ML Ranker"]
    FeedSvc --> Inbox
    FeedSvc --> CelebCache
    FeedSvc -- "Hydrate Top 50 post_ids<br/>(Batch MGET from Post Cache)" --> PostDB
```

### 3. Senior Deep Dives
1. **Why Pure Push AND Pure Pull Both Fail:**
   - *Pure Fan-Out-on-Write (Push):* Instant $O(1)$ feed reads, **BUT** when Taylor Swift (100M followers) tweets, writing 100M Redis entries stalls the entire fan-out fleet for minutes (**Celebrity Write Amplification!**).
   - *Pure Fan-Out-on-Read (Pull):* Zero write amplification, **BUT** a user following 2,000 accounts triggers 2,000 scatter-gather DB reads on every scroll!
   - **Hybrid Solution:** Push for normal accounts (`< 10K` followers); Pull + merge the ~5–20 celebrities the viewer follows at read time (each celebrity's recent 50 posts sit in a tiny hot L1/Redis cache!).
2. **Store ONLY `(post_id, timestamp)` in Timeline Caches (Tiny RAM Footprint!):**
   - Never duplicate full post JSON into 10,000 followers' feeds! Storing 16 bytes per entry × 500 cached posts/user × 100M active users = `800 GB` total across Redis shards — AND editing/deleting a post updates the single canonical Post object automatically!
3. **2-Stage Ranking Funnel:** Candidate Generation (top 500 from Inbox + Celebrities + Out-of-Network recs) → Lightweight Scorer → Heavy ML Ranker on Top 50 → Hydration + Cursor Pagination!

---

## Case Study 8: Global Double-Entry Payment & Ledger System (Stripe / Google Pay)

**Target Loops:** Stripe, Google, Amazon, Uber, Atlassian

### 1. Scope & Non-Negotiable Invariants
- **Goal:** Process **5,000 payments/sec peak** with **ZERO double-charges, ZERO lost money, 100% auditability**, integrating with unreliable external Payment Service Providers (Visa/Mastercard/Stripe/Adyen).
- **Consistency Mandate:** Strict **ACID / Serializability (PC/EC)** — never use eventual consistency for balances!

### 2. API Contract & Strict ACID Double-Entry DDL (PostgreSQL)
```http
POST /v1/payments
Idempotency-Key: pay_req_01J9X...
{ "merchant_id": "m_uber", "buyer_account_id": "a_91", "amount_minor": 1850, "currency": "USD" }

200 OK  { "payment_id": "pmt_441", "status": "CAPTURED" }
```

```sql
-- 1. Payment State Machine & Idempotency Barrier
CREATE TABLE payments (
    payment_id       UUID PRIMARY KEY,
    merchant_id      UUID NOT NULL,
    idempotency_key  VARCHAR(128) NOT NULL,
    amount_minor     BIGINT NOT NULL CHECK (amount_minor > 0),  -- Integer cents (NEVER float!)
    currency         CHAR(3) NOT NULL,
    status           VARCHAR(16) NOT NULL CHECK (status IN ('PENDING','AUTHORIZED','CAPTURED','FAILED')),
    psp_ref_id       VARCHAR(128),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (merchant_id, idempotency_key)
);

-- 2. Immutable Append-Only Double-Entry Ledger (Sum of signed legs per journal_id MUST == 0!)
CREATE TABLE ledger_entries (
    entry_id         BIGSERIAL PRIMARY KEY,
    journal_id       UUID NOT NULL,          -- Groups matching Debit + Credit legs atomically
    account_id       UUID NOT NULL,
    direction        CHAR(1) NOT NULL CHECK (direction IN ('D', 'C')),
    amount_minor     BIGINT NOT NULL CHECK (amount_minor > 0),
    currency         CHAR(3) NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_ledger_account_time ON ledger_entries (account_id, created_at DESC);
```

### 3. High-Level Architecture

```mermaid
flowchart LR
    Client["Checkout Client<br/>(Idempotency-Key: UUID)"] --> PayAPI["Payment Service<br/>(State Machine:<br/>INIT → AUTH → CAPTURED)"]
    PayAPI -- "1. Atomic ACID Tx:<br/>Claim Key + Ledger Debit/Credit<br/>+ Outbox Event" --> LedgerDB[("Double-Entry Ledger DB<br/>(Sharded Postgres / Spanner)")]
    PayAPI -- "2. External Call w/<br/>Same Idempotency Key" --> PSP["External PSP<br/>(Stripe / Adyen / Card Network)"]
    PSP -- "3. Async Webhook<br/>(Signed HMAC + Dedupe)" --> PayAPI
    LedgerDB -- "CDC / Nightly T+1" --> Recon["Reconciliation Engine<br/>(Compares Internal Ledger vs.<br/>PSP Settlement File → Flags Drift!)"]
```

### 4. Senior Deep Dives
1. **Strict End-to-End Idempotency (Client → Us → PSP):**
   - Client generates `Idempotency-Key` before clicking Pay. We enforce a `UNIQUE` constraint on `(merchant_id, idempotency_key)` inside our ACID transaction AND pass a deterministic derived key to the external PSP so network timeouts + retries NEVER double-charge a card!
2. **Never Hold a DB Transaction Open Across an External HTTP Call to a PSP!**
   - *Classic L4 Mistake:* `BEGIN TX → call Stripe API (takes 2 seconds!) → COMMIT`. At 5,000 TPS, 10,000 open DB connections melt Postgres in 3 seconds!
   - **L5 Pattern (3-Step State Machine):**
     1. *Fast Local Tx 1 (5ms):* Persist payment in `PENDING` state + claim idempotency key → `COMMIT`.
     2. *External Network Call (no DB lock held!):* Call PSP with timeout & idempotency key.
     3. *Fast Local Tx 2 (5ms):* Transition `PENDING → SUCCEEDED / FAILED`, append balanced double-entry `LedgerJournal` legs (sum = 0!), write `OutboxEvent` → `COMMIT`.
3. **Reconciliation (The Secret Weapon of Real Fintech Systems):**
   - What if our server crashes right after the PSP captures `$50` and before Tx 2 commits?
   - Two nets catch it: (a) Async **PSP Webhook** reconciles the `PENDING` payment within seconds; (b) **Daily T+1 Settlement Reconciliation** diffs every cent in our internal ledger against the bank's settlement file, auto-resolving known pending states and paging on-call for *any* $0.01 discrepancy!

---

## Case Study 9: Global Video Streaming & Adaptive Bitrate Platform (YouTube / Netflix)

**Target Loops:** Google (YouTube), Netflix, Meta, Amazon Prime Video

### 1. Scope & Scale Math
- **Goal:** Upload videos up to 10 GB, transcode into multiple resolutions/codecs, and stream globally to **100M DAU** with instant start (`< 1s`) and zero buffering across 3G to Fiber.
- **Math:** 100M DAU × 30 min/day × ~3 Mbps avg bitrate ≈ **`~100+ Tbps` global egress bandwidth!**
  - **Therefore:** Origin servers CANNOT serve video! 95%+ of bytes MUST be served from **Global Edge CDN / ISP-embedded PoPs** (like Netflix Open Connect / Google Global Cache)!

### 2. API Contract & Video / Transcode Metadata Schema
```http
POST /v1/videos/init-upload   { "title": "...", "size_bytes": 4200000000 }
-> 201 Created { "video_id": "vid_91", "presigned_part_urls": ["https://s3.../part1", ...] }

GET  /v1/videos/vid_91/manifest.m3u8   -> Redirects to nearest Edge CDN ABR HLS Playlist
```

```sql
CREATE TABLE videos (
    video_id        UUID PRIMARY KEY,
    creator_id      UUID NOT NULL,
    status          VARCHAR(20) NOT NULL CHECK (status IN ('UPLOADING','TRANSCODING','READY','FAILED')),
    duration_sec    INT,
    raw_s3_uri      TEXT NOT NULL,
    hls_manifest_url TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE transcode_chunks (
    video_id        UUID NOT NULL,
    chunk_index     INT NOT NULL,
    rendition       VARCHAR(16) NOT NULL,   -- '360p_h264', '1080p_h264', '4k_av1'
    status          VARCHAR(16) NOT NULL,
    output_s3_uri   TEXT,
    PRIMARY KEY (video_id, chunk_index, rendition)
);
```

### 3. High-Level Architecture (Direct Upload → Async DAG Transcode → Edge HLS/DASH)

```mermaid
flowchart LR
    Creator["Creator App"] -- "1. Init Upload" --> UploadSvc["Upload Service"]
    Creator -- "2. Multipart Direct Upload<br/>(Presigned S3 URLs)" --> RawS3[("Raw Video Bucket (S3)")]
    RawS3 -- "3. S3 Event → Kafka" --> DAG["Transcoding DAG Orchestrator<br/>Split into 4s GOP Chunks →<br/>Parallel GPU/CPU Workers<br/>(360p/720p/1080p/4K + AV1/H.264)"]
    DAG --> EncS3[("Encoded Segments (S3)<br/>+ HLS/DASH Manifests (.m3u8)")]
    EncS3 --> Shield["Origin Shield"]
    Shield --> CDN["Global Edge CDN / ISP PoPs<br/>(Top 5% Viral Videos Pushed;<br/>Long-Tail Pulled on Demand)"]
    Viewer["Viewer Player (ABR)"] -- "Adaptive Bitrate Fetch<br/>4s Chunks" --> CDN
```

### 3. Senior Deep Dives
1. **Parallel Chunked Transcoding (Cuts 2-Hour Encode to 3 Minutes!):**
   - Encoding a 2-hour 4K video sequentially on 1 machine takes hours. Split the raw video at **GOP (Group of Pictures / Keyframe) boundaries** into hundreds of 4–10 second chunks, transcode all chunks in parallel across spot-instance workers, and stitch into **HLS / MPEG-DASH** manifest playlists!
2. **Adaptive Bitrate Streaming (ABR):**
   - The video player downloads a tiny `.m3u8` manifest listing available bitrates (`360p`, `720p`, `1080p`, `4K`) for every 4-second segment. Every 4 seconds, the client measures download throughput + buffer health and switches resolutions seamlessly mid-playback without stalling!
3. **Hot vs. Long-Tail CDN Caching Economics:**
   - **Power-Law Distribution:** Top 5% of videos drive ~85% of global traffic! **Proactively push** new viral/major-release videos to Edge ISP PoPs during off-peak night hours; serve the 95% long-tail via **Pull CDN + Origin Shield** (coalesces regional PoP misses so Origin S3 isn't hammered!).

---

## Case Study 10: Uber / Proximity Search & Real-Time Dispatch (Geohash vs. QuadTree vs. H3)

**Target Loops:** Uber, Lyft, DoorDash, Google Maps, Grab, Amazon

### 1. Scope & Scale Math
- **Goal:** Track live GPS locations of **5M active drivers** (updating every 4 seconds), find nearby drivers within 3 km in **`< 100 ms` p99**, compute road-network ETAs, and dispatch a trip atomically (zero double-assignments!).
- **Scale Math:** `5M drivers / 4 sec` = **`1.25M GPS location writes/sec`!**
  - **Crucial Architectural Deduction:** PostgreSQL / disk-backed B+ Trees CANNOT absorb 1.25M random geo-updates/sec! Live driver locations are **ephemeral** (stale after 10 seconds!) → **therefore** store live coordinates purely in an **In-Memory Spatial Index Fleet** (sharded by city/region), while asynchronously persisting sampled breadcrumbs to Cassandra for trip history & ML!
- **RAM Math:** `5M drivers × 64 bytes` ≈ **`320 MB` total live state!** Fits comfortably in RAM across a handful of regional memory nodes!

### 2. The #1 Senior Spatial Decision: Geohash vs. QuadTree vs. Uber H3

| Spatial Index | How It Partitions the Earth | Strengths | Weaknesses / Senior Gotchas |
| :--- | :--- | :--- | :--- |
| **Geohash (Redis GEO)** | Interleaves lat/lon bits into a Base32 string (`9q8yy`) representing a Z-order grid rectangle. | Native in Redis (`GEOADD` / `GEOSEARCH`), $O(\log N)$ sorted-set prefix scan, dead simple to shard. | **Boundary Seam Trap:** Two points 10m apart across a meridian can share zero prefix! Must query **center + 8 neighbors**. Rectangles distort near poles and diagonal neighbors are $\sqrt{2}\times$ farther! |
| **QuadTree** | Recursively splits a 2D box into 4 quadrants whenever node count > `K` (e.g., 100). | **Adaptive density:** tiny boxes in dense Manhattan, huge boxes in rural desert — great for **static POIs (Yelp/Google Maps)**! | **Expensive under 1.25M writes/sec:** Moving drivers constantly trigger tree splits/merges + mutex contention! |
| **Uber H3 (Hexagonal Grid)** | Tiles the globe with **uniform hexagons** at 16 hierarchical resolutions (`res 7` ≈ 1.2 km edge, `res 9` ≈ 174 m). | **Every hexagon has 6 equidistant neighbors** (no diagonal distortion!), $O(1)$ bitwise `kRing(cell, k)` lookup, clean parent/child aggregation for **real-time surge pricing**! | Slightly imperfect parent-child area containment (~1% edge wobble — irrelevant for ride dispatch & heatmaps). |

### 3. API Contract & Data Models (In-Memory H3 + Durable Postgres Trips)
```http
PUT  /v1/drivers/me/location      { "lat": 37.7749, "lng": -122.4194, "heading": 182, "ts_ms": 1735344000 }
POST /v1/trips/request            Idempotency-Key: ride_01J...
                                  { "rider_id": "r_5", "pickup": [37.7749, -122.4194], "dropoff": [...] }
```

```sql
-- Durable Trip Lifecycle (PostgreSQL — Sharded by city_id)
CREATE TABLE trips (
    trip_id          UUID PRIMARY KEY,
    city_id          INT NOT NULL,
    rider_id         UUID NOT NULL,
    driver_id        UUID,
    pickup_h3_res8   BIGINT NOT NULL,
    status           VARCHAR(20) NOT NULL CHECK (status IN ('REQUESTED','OFFERED','MATCHED','EN_ROUTE','DONE','CANCELLED')),
    fare_minor       BIGINT NOT NULL,
    idempotency_key  VARCHAR(128) NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (rider_id, idempotency_key)
);

-- Historical Driver GPS Breadcrumbs (Cassandra — TTL 30 days for dispute/ETA replay)
CREATE TABLE geo.driver_breadcrumbs (
    driver_id   UUID,
    day_bucket  INT,
    ts_ms       BIGINT,
    h3_res9     BIGINT,
    lat         DOUBLE,
    lng         DOUBLE,
    PRIMARY KEY ((driver_id, day_bucket), ts_ms)
) WITH CLUSTERING ORDER BY (ts_ms DESC) AND default_time_to_live = 2592000;
-- Live In-Memory H3 Index (Per Regional Shard):
-- Map<H3CellId, ConcurrentHashMap<DriverId, {lat, lng, status, updated_ms}>>
-- Dispatch Offer Lock (Redis): SET driver_offer:{driver_id} {trip_id} NX PX 15000
```

### 4. High-Level Architecture

```mermaid
flowchart LR
    Driver["Driver App<br/>(4s GPS Ping)"] --> Ingest["Location Ingest Service<br/>(Computes H3 Res-8/9 Cell)"]
    Ingest -- "O(1) RAM Upsert<br/>(TTL 15s)" --> GeoIdx["Regional H3 Spatial Index<br/>(In-Memory + Replicated)"]
    Ingest -. "Sampled 30s Async" .-> Kafka["Kafka → Cassandra Breadcrumbs<br/>& H3 Surge Aggregator"]

    Rider["Rider Requests Ride"] --> Dispatch["Dispatch / Matching Engine<br/>1. Query H3 k-Ring (7 or 19 cells)<br/>2. Rank Top 20 by Road ETA<br/>3. Atomic Redis Offer Lock (15s)"]
    Dispatch --> GeoIdx
    Dispatch --> ETA["Routing / ETA Service<br/>(Contraction Hierarchies / OSRM)"]
    Dispatch --> TripDB[("Trips DB (Postgres)<br/>ACID State Machine")]
```

### 5. Senior Deep Dives
1. **Why Straight-Line Distance Fails (2-Stage Spatial Filter → Road-Network ETA):**
   - A driver 300m away across a divided highway or river takes 12 minutes to reach the rider!
   - **Stage 1 (Fast Spatial Candidate Retrieval):** Expand H3 `kRing(pickup_h3, k=1..3)` (7 → 19 → 37 hexagons) to grab the ~30 nearest `AVAILABLE` drivers in `< 2 ms`.
   - **Stage 2 (Road ETA Ranking):** Call the **Routing Engine** (precomputed road graph using **Contraction Hierarchies** + live traffic edge weights!) to compute true driving ETAs for those 30 candidates in `< 20 ms`, then run **Batched Bipartite Matching** (every 2 seconds, globally optimize driver-to-rider pairs instead of greedy FCFS — cuts city-wide wait times by 15–20%!).
2. **Preventing Double-Dispatch Race Conditions (Atomic Offer Lease):**
   - Two riders request a ride at the same millisecond and both pick Driver #42!
   - Acquire an atomic distributed lock **`SET driver_offer:42 trip_A NX PX 15000`** in Redis (15-second accept window). If Driver #42 ignores or declines, release the key and cascade to the next candidate; upon accept, atomically transition `trips.status = 'MATCHED'` in Postgres and mark Driver #42 `ON_TRIP` in the H3 index!
3. **Real-Time Surge Pricing via H3 Cell Windows:**
   - Every ride request and driver heartbeat emits its `h3_res7` cell to Kafka/Flink. Flink computes a 2-minute sliding `demand / supply` ratio per H3 hexagon (smoothed across the 6 adjacent hexagons so surge doesn't jump 3× across one street!).

---

## 4. The Gauntlet (Global Product Curveballs)

### Question 1: Collaborative Editor — What Happens When 10,000 Viewers Open One Viral Google Doc?
**Prompt (Google / Atlassian):** *Your sticky Collaboration Server handles 50 active editors smoothly, until a CEO tweets a public doc link and 50,000 read-only viewers open it simultaneously.*

- **Model L5 Walkthrough:**
  - **Decouple Writers from Read-Only Viewers!** Keep only the active **Editors** (~50 people) connected to the authoritative stateful Collaboration Server.
  - Fan out read-only document snapshots + batched 1-second update streams through a **stateless Read-Only Fan-Out Tree / CDN / Edge SSE tier** (and disable live cursor broadcasts once viewers > 100!).

---

### Question 2: Payment System — Handling a Hot Merchant Account Row Lock (e.g., Uber / Starbucks)
**Prompt (Stripe / Amazon):** *Every single customer payment credits the same single `merchant_wallet_id = 'uber'` row in Postgres. At 3,000 payments/sec to Uber, row-lock contention on `uber` collapses throughput to 200 TPS! Fix it.*

- **Model L5 Walkthrough:**
  - **Append-Only Ledger + Sharded Sub-Accounts!**
  - Never execute `UPDATE wallets SET balance = balance + $5 WHERE id = 'uber'` on every payment!
  - Instead: (1) Insert an immutable `ledger_entry` row (pure append — **zero row-lock contention**!), AND (2) if real-time balance checks are required, shard hot merchant accounts into **`K=32` sub-wallets (`uber#0 .. uber#31`)**, randomly crediting one sub-wallet per payment (32× write concurrency!) and summing/sweeping them periodically during settlement!

---

### Question 3: Chat System — End-to-End Encryption (E2EE) Impacts on Architecture
**Prompt (Meta / WhatsApp):** *Product enables Signal-protocol End-to-End Encryption. Which parts of our Chat architecture break or change?*

- **Model L5 Walkthrough:**
  - **Server-side full-text search & spam content scanning break** (server only sees opaque ciphertext → search moves **client-side** on local encrypted SQLite index!).
  - **Media thumbnails & link previews** can no longer be generated on the server → client encrypts the blob with a random AES key before uploading to S3 and sends `(media_url, aes_key)` inside the E2EE message!
  - **Group fan-out** uses **Sender Keys** (encrypt payload once with a group symmetric key instead of encrypting $N$ times per recipient!).

---

### Question 4: News Feed — Handling "User Deletes a Post" or "User Blocks Someone" Immediately
**Prompt (Meta):** *After a user deletes an embarrassing post (or blocks a harasser), seeing it linger in cached timelines for 5 minutes is unacceptable. How do you guarantee instant removal?*

- **Model L5 Walkthrough:**
  - Because Home Timeline caches store **ONLY `post_id`s** (not full post bodies!), during **Feed Hydration**, any deleted `post_id` returns `NOT_FOUND` from the Post Cache/DB and is **filtered out instantaneously** — zero need to hunt and delete `post_id` from 10M followers' Redis lists!
  - For **Blocks/Mutes**, fetch the viewer's tiny `blocked_user_ids` set (cached in Redis) during feed assembly and filter out posts from blocked authors on read!

---

### Question 5: Uber Dispatch — The Airport Staging Lot & Hot H3 Cell Contention
**Prompt (Uber / Lyft):** *500 drivers wait inside the exact same H3 cell at JFK Airport, while 200 riders land simultaneously from a flight. Standard proximity matching breaks fairness (drivers closest to the exit always win) and hammers one H3 cell. Fix it.*

- **Model L5 Walkthrough:**
  - **Geofenced Virtual FIFO Queue!** Detect when a driver enters the airport staging polygon (`ST_Contains` / precomputed airport H3 cell set) and switch them from **Spatial Proximity Mode** to a **Redis FIFO Queue (`RPUSH airport:JFK:queue driver_id`)** with heartbeat eviction if they leave the geofence!
  - Dispatch pops drivers strictly in FIFO order (fairness guaranteed!), while pre-assigning incoming riders **Rematch** (drivers dropping off at Departures get priority match at Arrivals to eliminate deadhead miles!).

---

### Chapter 17 Quick-Reference Checklist
- [ ] Can I contrast **OT vs. CRDT** cleanly and explain sticky doc routing + snapshot compaction?
- [ ] In Chat HLD, do I assign server-side per-conversation `seq_id`s, bucket Cassandra partitions by month, separate small groups from 50K mega-channels, and use lazy presence?
- [ ] In Social Feed HLD, do I use **Hybrid Fan-Out** (Push normal, Pull celebrity) storing ONLY `post_id`s in timelines?
- [ ] In Payments HLD, do I NEVER hold a DB transaction open during external PSP HTTP calls, enforce end-to-end idempotency, shard hot merchant accounts, and run T+1 reconciliation?
- [ ] In Video HLD, do I use Direct Multipart S3 Uploads, GOP-chunk parallel transcoding, ABR HLS/DASH, and Push/Pull CDN economics?
- [ ] In Uber/Proximity HLD, can I contrast Geohash vs. QuadTree vs. H3, justify in-memory spatial indexing for 1.25M writes/sec, explain 2-stage H3→Road ETA matching, and prevent double-dispatch with atomic TTL offer locks?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Collab Doc & Global Chat:** Docs = **CRDT (Yjs) vs OT** + sticky `doc_id` routing + S3 snapshots + separate read-only viewer fan-out; Chat = server monotonic `seq_id`, Cassandra `(conv_id, month_bucket)`, lazy presence.
- **Social Feed:** **Hybrid Fan-Out** (Push for <10K followers, Pull-merge for celebrities) storing **ONLY `post_id`s** in Redis timelines (instant deletes on hydration!).
- **Payments & Video:** Payments = **3-step state machine (NEVER hold DB tx across PSP HTTP!)** + Idempotency Key + Sharded Hot Merchant sub-wallets + T+1 Reconciliation; Video = Presigned S3 → GOP chunk parallel transcode → ABR HLS/DASH CDN.
- **Uber / Proximity Search:** `1.25M GPS writes/s` live in **In-Memory H3 Hexagonal Shards** (6 equidistant neighbors > Geohash seams / QuadTree write locks) → H3 `kRing` → Contraction-Hierarchy Road ETA → atomic Redis `SET NX PX 15000` offer lock.
