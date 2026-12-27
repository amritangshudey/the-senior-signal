# Chapter 3: Database & Storage Engine Internals

> *"To a mid-level engineer, a database is a black box where you send SQL and pray. To a senior engineer, it is a B+ Tree or LSM-Tree sitting on top of a Write-Ahead Log, a Buffer Pool, and an MVCC snapshot engine — and every latency spike or race condition is completely predictable from those four pieces."*

---

> **30-Second Real-World Hook:** An on-call scheduling app ran under PostgreSQL's default `REPEATABLE READ` (Snapshot Isolation). Two doctors clicked 'Go Off-Call' at the same millisecond; both read `active_doctors = 2`, both committed, and the ER was left with **zero doctors on call** (**Write Skew**). Knowing B+ Trees, LSM compaction, and MVCC isolation prevents silent data corruption.

## 1. The Interview Signal

Databases are where 70% of real production bottlenecks and data-corruption bugs live. Tier-1 interviewers (especially Google, Microsoft, Atlassian, and Stripe) love probing beneath the SQL layer.

| Topic | Mid-Level Answer (L4) | **Senior Strong-Hire Answer (L5)** |
| :--- | :--- | :--- |
| **SQL vs. NoSQL** | "SQL is relational with schemas; NoSQL is web-scale and schema-less." | Compares **storage engines (B+ Tree vs. LSM-Tree)**, access patterns (point lookups, range scans, write throughput), transaction boundaries, and secondary-index amplification. |
| **Indexing** | "Add an index on columns in the `WHERE` clause to make queries faster." | Applies the **leftmost prefix rule**, places equality columns before range columns, leverages **covering indexes (Index-Only Scans)**, and weighs **write amplification + RAM footprint** before adding every index. |
| **Transactions & Isolation** | "Use ACID transactions or `REPEATABLE READ` so there are no race conditions." | Explains **MVCC internals**, proves why **Snapshot Isolation still allows Write Skew** (double-booking / negative balance bugs), and knows exactly when to use `SELECT ... FOR UPDATE`, Optimistic Locking (`version`), or `SERIALIZABLE` (SSI). |
| **Pagination & Migrations** | "Use `LIMIT`/`OFFSET` and run `ALTER TABLE` during deployment." | Knows why `OFFSET 1,000,000` destroys CPU/I/O (replaces with **Keyset/Cursor Pagination**) and executes zero-downtime migrations via `CREATE INDEX CONCURRENTLY` and **Expand-and-Contract**. |

---

## 2. Core Mechanics & Mental Models

### 2.1 B+ Trees vs. LSM-Trees (The Two Pillars of Storage Engines)

Nearly every modern transactional database uses one of two on-disk index structures. Knowing their exact disk mechanics tells you instantly which database fits a workload.

#### Engine A: B+ Tree (PostgreSQL, MySQL InnoDB, SQL Server, Oracle)
A B+ Tree is a **balanced, high-fanout tree of fixed-size disk pages** (typically 8 KB in Postgres, 16 KB in InnoDB).
- Internal nodes store only **routing keys + child page pointers** (high branching factor: ~500–1,000 keys per page).
- **All actual row data (or row pointers) lives in the leaf pages**, which are linked sequentially as a doubly linked list (making `BETWEEN` / range scans blazing fast!).
- **Math that impresses interviewers:** A 4-level B+ Tree with a branching factor of 500 indexes $500^3 = 125\text{ million}$ leaf entries. The top 2–3 levels stay pinned in RAM (Buffer Pool), so **any point lookup in a 100M-row table takes 0 or 1 disk read!**

```
                        [  40  |  80  ]                  ◄── Root Page (Pinned in RAM)
                       /       |       \
          [10 | 25]        [50 | 65]        [90 | 110]   ◄── Internal Pages (Pinned in RAM)
          /   |   \        /   |   \        /   |    \
       [1..9]↔[10..24]↔[25..39]↔[40..49]↔...             ◄── Leaf Pages (Doubly Linked List)
```

- **How Writes Work (In-Place Mutation):** To insert/update a key, the engine modifies the target 8 KB page in the in-memory **Buffer Pool** (marking it dirty) and appends the change to the **Write-Ahead Log (WAL)** for crash durability. Later, a background checkpointer flushes dirty pages back to random disk offsets.
- **The Achilles' Heel:** Random inserts (like UUIDv4 primary keys!) scatter across random leaf pages → constant **page splits**, random disk writes, fragmented pages (50% empty space), and high **Write Amplification**! *(Tip: Use monotonically increasing keys like UUIDv7 / ULID / Snowflake IDs to keep inserts localized to the rightmost leaf page!)*

---

#### Engine B: LSM-Tree — Log-Structured Merge-Tree (RocksDB, Cassandra, ScyllaDB, HBase, LevelDB)
Designed specifically to turn **random writes into pure sequential appends**:

```mermaid
flowchart TB
    W["Incoming Write (Key, Value)"] --> WAL["1. Append to Disk WAL<br/>(Sequential fsync — crash safety)"]
    W --> Mem["2. Insert into In-Memory MemTable<br/>(Sorted SkipList / Red-Black Tree)"]
    Mem -- "MemTable full (~64 MB)" --> Imm["Immutable MemTable"]
    Imm -- "Sequential Flush to Disk" --> L0["Level 0 SSTables<br/>(Immutable, Sorted, Overlapping Keys)"]
    L0 -- "Background Compaction<br/>(Merge-Sort + Drop Tombstones)" --> L1["Level 1 SSTables<br/>(Non-overlapping key ranges)"]
    L1 -- "Compaction (10x size per level)" --> L2["Level 2 SSTables"]
```

- **How Writes Work:** Append to WAL + insert into RAM `MemTable`. **Zero random disk I/O!** Deletes simply write a special **Tombstone** marker.
- **How Reads Work (The Cost):** A read checks `MemTable` → `L0 SSTables` (newest to oldest) → `L1` → `L2`... In the worst case (a key that does not exist!), you might check multiple SSTables.
  - **Bloom Filters Save the Day:** Every SSTable has an in-memory **Bloom Filter** (bit array + $k$ hash functions). It answers *"definitely NOT in this SSTable"* in nanoseconds (0% false negatives, ~1% false positives), skipping unnecessary disk seeks!
- **The Achilles' Heel:** **Compaction Storms** (background merge-sorting eats CPU and SSD I/O bandwidth, causing periodic **p99 tail-latency spikes**!) and **Tombstone Accumulation** (range scans over deleted keys slow to a crawl until compaction runs).

#### Head-to-Head Trade-Off Matrix (The RUM Conjecture)

| Dimension | **B+ Tree** (Postgres, InnoDB) | **LSM-Tree** (RocksDB, Cassandra) |
| :--- | :--- | :--- |
| **Random Write Throughput** | Moderate (in-place page updates + page splits) | **Very High** (sequential WAL + MemTable) |
| **Point Read Latency (p99)** | **Predictable & Fast** (fixed tree depth, 1 path) | Slower worst-case (checks MemTable + levels + Bloom filters) |
| **Range Scans** | **Fast** (linked leaf pages) | Slower (must merge-iterate across multiple SSTables) |
| **Space / Compression** | Higher overhead (fragmented ~65% full pages) | **Better** (compact immutable SSTables compress tightly) |
| **Tail Latency Hazard** | Checkpoints & lock contention on hot pages | **Background Compaction I/O spikes** |
| **Best Workload** | Balanced OLTP, complex queries, strict point-update latency | Write-heavy ingestion, time-series, telemetry, append-heavy KV |

---

### 2.2 Write-Ahead Logging (WAL) & Crash Durability

Why can a database commit a transaction in **0.5 ms** when updating 5 different B+ Tree pages scattered across a 2 TB disk?

**The WAL Contract:** Before *any* modified data page is flushed to disk, the database sequentially appends a compact log record describing the change to the **WAL** and calls `fsync()`.
- Sequential `fsync()` on NVMe SSD takes ~0.1–0.5 ms (and **Group Commit** batches 50 concurrent transactions into a *single* `fsync()`!).
- If power dies 1 ms later, the Buffer Pool in RAM is lost, but on reboot the database replays the WAL (**Redo** committed transactions, **Undo** uncommitted ones — the **ARIES** recovery algorithm) and recovers to an exact consistent state.
- **Bonus Role:** The WAL is *also* the replication stream! Streaming WAL bytes from Primary → Read Replicas (Physical Replication) or decoding WAL into row events (Logical Replication / Debezium CDC) powers almost all modern distributed data pipelines.

---

### 2.3 Indexing Internals That Make or Break Query Performance

1. **Clustered Index vs. Secondary Index:**
   - **MySQL InnoDB:** The table *is* the B+ Tree ordered by Primary Key (Clustered Index). Secondary index leaves store `(indexed_col, primary_key)` — so a secondary index lookup does **two B+ Tree traversals** (Secondary → PK) unless it's a **Covering Index**!
   - **PostgreSQL:** Table rows live in an unordered **Heap**. Every index (including PK) maps `key → CTID` (physical page + slot pointer). Every non-covering index scan hits the index, then fetches the heap page (and verifies MVCC visibility!).

2. **Composite Index Rule: Equality First, Range Second, Sort/Cover Last!**
   Suppose your query is:
   ```sql
   SELECT order_id, total_cents
   FROM orders
   WHERE tenant_id = 42 AND status = 'PAID' AND created_at >= '2026-01-01'
   ORDER BY created_at DESC
   LIMIT 20;
   ```
   - **Wrong Index:** `(created_at, tenant_id, status)` — once the B+ Tree enters a range scan on `created_at`, `tenant_id` is scattered across all matching timestamps!
   - **Optimal Covering Index:** `(tenant_id, status, created_at DESC) INCLUDE (order_id, total_cents)`
     - Jumps straight to `(42, 'PAID')`, walks `created_at DESC` in already-sorted order (zero `Sort` step!), grabs 20 rows, and satisfies `SELECT` directly from the index leaf (**Index-Only Scan** — zero table heap fetches!).

3. **Why Every Index Has a Tax:** Every `INSERT`/`DELETE` (and non-HOT `UPDATE`) must update **every single secondary index** on the table, increasing write latency, WAL volume, and Buffer Pool pressure. Never blindly index low-cardinality columns like `is_deleted BOOLEAN` — use a **Partial Index** instead: `CREATE INDEX idx_active_jobs ON jobs(run_at) WHERE status = 'PENDING';` (tiny index, stays 100% in RAM!).

---

### 2.4 MVCC & Transaction Isolation Levels (The #1 Senior SQL Differentiator)

#### How MVCC (Multi-Version Concurrency Control) Works
Instead of locking rows on reads, databases keep **multiple physical versions of a row** tagged with transaction IDs:
- **PostgreSQL:** Each row version (tuple) stores `xmin` (creating Tx ID) and `xmax` (deleting/updating Tx ID). An `UPDATE` is literally a `DELETE` (sets `xmax` on old tuple) + `INSERT` (new tuple with new `xmin`). Each transaction takes a **Snapshot** of active Tx IDs and only sees versions committed *before* its snapshot.
  - **Consequence:** Readers NEVER block writers, and writers NEVER block readers!
  - **Postgres Operational Tax:** Old dead tuples accumulate in heap pages (**table bloat**) until **`VACUUM`** cleans them up. If a long-running analytics query holds an open snapshot for 4 hours, `VACUUM` *cannot* reclaim any tuple created after that snapshot started!
- **MySQL InnoDB:** Updates the row in-place in the clustered index and writes the old version to a separate **Undo Log** chain (better for update-heavy tables, cheaper rollback cleanup, slower for very old snapshot readers walking long undo chains).

#### Isolation Levels & The Anomalies That Actually Break Production

| Isolation Level | Dirty Read | Non-Repeatable Read | Phantom Read | **Write Skew** | How Databases Implement It |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Read Uncommitted** | Possible | Possible | Possible | Possible | Reads uncommitted data (rarely used). |
| **Read Committed** *(Postgres default)* | Prevented | Possible | Possible | Possible | New MVCC snapshot per **statement**. |
| **Repeatable Read / Snapshot Isolation** *(MySQL default)* | Prevented | Prevented | Prevented* (in PG/InnoDB MVCC) | **POSSIBLE!** | One MVCC snapshot for the entire **transaction**. |
| **Serializable** | Prevented | Prevented | Prevented | **Prevented** | 2PL (locking) or **SSI (Serializable Snapshot Isolation)** in Postgres. |

> **CRITICAL SENIOR INSIGHT — Write Skew under Snapshot Isolation:**
> Suppose a hospital requires **at least 1 doctor on call**. Both Alice and Bob are currently on call. At the exact same millisecond, both click "Go Off Call":
> - **Tx 1 (Alice):** `SELECT COUNT(*) FROM on_call WHERE active = true;` → sees `2` (safe!). Runs `UPDATE on_call SET active = false WHERE doctor = 'Alice';` → `COMMIT`.
> - **Tx 2 (Bob):** `SELECT COUNT(*) FROM on_call WHERE active = true;` → sees `2` (from its MVCC snapshot — safe!). Runs `UPDATE on_call SET active = false WHERE doctor = 'Bob';` → `COMMIT`.
> - **Result:** Both transactions modified **different rows**, so row-level write locks didn't conflict, yet the invariant ("at least 1 doctor on call") is **violated — 0 doctors are on call!**
>
> This exact anomaly causes **double-booked meeting rooms, overdrafts across linked accounts, and duplicate coupon redemptions** in production systems running `READ COMMITTED` or `REPEATABLE READ`!

---

### 2.5 Row-Oriented (OLTP) vs. Column-Oriented (OLAP) Storage

```
Row Store (Postgres / InnoDB):         Column Store (ClickHouse / Parquet / BigQuery):
[Row 1: id=1, dept='Eng', sal=200k]    id:   [1, 2, 3, ...]        (Delta-encoded)
[Row 2: id=2, dept='Eng', sal=180k]    dept: ['Eng'×2, 'Ops'×1]    (Run-Length / Dict encoded!)
[Row 3: id=3, dept='Ops', sal=150k]    sal:  [200k, 180k, 150k...] (SIMD vectorized SUM!)
```
- **OLTP (Row Store):** Reading/updating 1 user profile touches 1 disk block. Awesome for high-concurrency point CRUD.
- **OLAP (Column Store):** Running `SELECT AVG(sal) FROM emp WHERE dept = 'Eng'` across 100M rows with 80 columns reads **only 2 columns** (2.5% of data!), compresses repeating strings 10x–50x, and executes CPU **SIMD vectorized aggregations** across contiguous arrays. Terrible for single-row updates (must rewrite columnar stripes/blocks).

---

## 3. Worked Production Examples & SQL

### Example 1: Fixing Write Skew & Lost Updates — Three Production Patterns

Scenario: Deducting `$100` from an account (`balance >= 100`) or reserving a unique seat.

#### Pattern A: Pessimistic Row Locking (`SELECT ... FOR UPDATE`)
Best when **contention on the same row is high** (e.g., flash-sale inventory, hot ledger account) so retries would thrash.
```sql
BEGIN;

-- Acquires an exclusive row lock; concurrent Tx on account 42 waits here.
-- Note: For Write Skew across MULTIPLE rows (e.g., on-call doctors),
-- lock ALL rows that the invariant depends on (or lock a parent 'shift_id' row!).
SELECT balance_cents
FROM accounts
WHERE account_id = 42
FOR UPDATE;

-- Application verifies: balance_cents >= 10000
UPDATE accounts
SET balance_cents = balance_cents - 10000
WHERE account_id = 42;

COMMIT;
```
- *Senior Shortcut for Single-Row Atomic Checks:* You don't even need a multi-statement lock if the logic fits in one atomic conditional update:
  ```sql
  UPDATE accounts
  SET balance_cents = balance_cents - 10000
  WHERE account_id = 42 AND balance_cents >= 10000
  RETURNING balance_cents;
  -- If 0 rows returned → insufficient funds! Single network RTT, zero long-held locks!
  ```

#### Pattern B: Optimistic Concurrency Control (OCC — Compare-And-Swap in SQL)
Best when **contention is low** and user think-time happens between read and write (e.g., editing a Jira ticket or Confluence doc).
```sql
-- Step 1: Read row + current version (NO DB lock held while user edits!)
SELECT id, title, body, version FROM issues WHERE id = 991;
-- Returns version = 7

-- Step 2: Atomic compare-and-swap update
UPDATE issues
SET title = 'Fix WAL recovery', version = version + 1
WHERE id = 991 AND version = 7;

-- If affected_rows == 0 → someone else modified issue 991! Return HTTP 409 Conflict or retry.
```

---

### Example 2: Fixing the `OFFSET` Pagination Cliff (4.2 Seconds → 1.8 ms)

**The Anti-Pattern (Destroys Every Large Feed/Audit Log):**
```sql
-- At page 50,000, Postgres must fetch and DISCARD 1,000,000 rows before returning 20!
SELECT id, created_at, payload
FROM audit_events
WHERE org_id = 77
ORDER BY created_at DESC, id DESC
LIMIT 20 OFFSET 1000000;
```
Not only is this $O(\text{offset})$ CPU/I/O, it also causes **duplicate or skipped rows** if new events are inserted while the user paginates!

**The Senior Fix: Keyset (Cursor) Pagination + Composite Index**
```sql
CREATE INDEX CONCURRENTLY idx_audit_org_time_id
ON audit_events (org_id, created_at DESC, id DESC);

-- Client sends opaque Base64 cursor encoding last row's (created_at, id)
SELECT id, created_at, payload
FROM audit_events
WHERE org_id = 77
  AND (created_at, id) < ('2026-12-20T10:15:00Z', 884120) -- Tuple comparison!
ORDER BY created_at DESC, id DESC
LIMIT 20;
```
- **Why include `id` as a tie-breaker?** Multiple events can share the exact same `created_at` millisecond! Without a unique tie-breaker `(created_at, id)`, rows with identical timestamps get silently skipped across page boundaries.
- **Complexity:** Pure **$O(\log N + \text{limit})$** at page 1 *and* at page 50,000!
- **Trade-off to state aloud:** You give up arbitrary "Jump to Page 47" navigation in exchange for constant-time latency and stable pagination under live writes.

---

## 4. The Gauntlet (Tier-1 Interview Questions)

### Question 1: Why Did Our Write-Heavy Telemetry Service Melt PostgreSQL?
**Prompt:** *An IoT service ingests 60,000 metric writes/sec into PostgreSQL with a UUIDv4 primary key and 3 secondary indexes. Disk IOPS are saturated at 100%, latency is 800ms, and storage grew 3x faster than raw data. Why, and how do you architect it properly?*

- **Model L5 Walkthrough:**
  1. **UUIDv4 + B+ Tree = Random I/O Nightmare:** Random UUIDs hit completely random leaf pages across the entire B+ Tree, thrashing the Buffer Pool (working set >> RAM) and causing constant page splits (leaving pages ~50% empty → space bloat).
  2. **4x Index Write Amplification:** Every single insert mutates the heap + PK B+ Tree + 3 secondary B+ Trees = 4+ random 8 KB page dirties per tiny 100-byte row!
  3. **MVCC + WAL Overhead:** Every 8 KB page modified after a checkpoint writes a **Full Page Image (FPI)** to Postgres WAL (preventing torn pages), massively amplifying disk writes.
  4. **Fixes (Progressive Options):**
     - *If staying on Postgres:* Switch to time-ordered **range partitioning** (daily/hourly partitions, e.g., TimescaleDB) + **UUIDv7** / monotonic `(device_id, timestamp)` + drop unnecessary secondary indexes + batch inserts (`COPY` / multi-row `INSERT`). Old partitions drop via instant `DROP TABLE` instead of expensive `DELETE` + `VACUUM`!
     - *If pure high-volume ingestion:* Move to an **LSM-Tree** engine (Cassandra / ScyllaDB / RocksDB / ClickHouse for analytics) where writes append sequentially in memory + WAL with zero random disk seeks.

---

### Question 2: Zero-Downtime Schema Migration on a 500M-Row Production Table
**Prompt:** *You need to rename column `user_name` to `handle` and add a `NOT NULL` column `country_code` with an index on a live 500M-row table receiving 15,000 RPS. Running a naive `ALTER TABLE` took down staging. How do you do this with zero downtime?*

- **Model L5 Walkthrough:**
  1. **Why Naive `ALTER TABLE` Causes Outages:** Even a "fast" metadata-only DDL requires an **`ACCESS EXCLUSIVE` lock**. If a single slow query holds a read lock for 10 seconds, `ALTER TABLE` queues behind it — and then **every single new `SELECT`/`UPDATE`** queues behind `ALTER TABLE`, freezing the entire service in seconds! *(Always set `lock_timeout = '2s'` in migration scripts so migrations abort cleanly instead of wedging traffic!)*
  2. **Adding an Index Safely:** Use `CREATE INDEX CONCURRENTLY` (Postgres) / online DDL (MySQL `ALGORITHM=INPLACE, LOCK=NONE` or `gh-ost`/`pt-online-schema-change`). Takes longer, doesn't block reads/writes.
  3. **Renaming a Column Safely (Expand-and-Contract Pattern — 4 Deployments):**
     - **Step 1 (Expand):** Add new nullable column `handle` (instant metadata op in modern Postgres/MySQL).
     - **Step 2 (Dual-Write):** Deploy app code writing to *both* `user_name` and `handle` (reading from `user_name` or `COALESCE(handle, user_name)`).
     - **Step 3 (Throttled Backfill):** Backfill historical 500M rows in small batches (e.g., 5,000 rows/tx with sleeps so replication lag & autovacuum stay healthy).
     - **Step 4 (Switch Reads + Contract):** Add `NOT NULL` constraint using `NOT VALID` first, then `VALIDATE CONSTRAINT` (only takes `SHARE UPDATE EXCLUSIVE`, doesn't block traffic!). Switch all reads to `handle`, stop writing `user_name`, then drop `user_name` in a final release.

---

### Question 3: Design a Double-Booking-Proof Ticket Reservation System
**Prompt:** *10,000 users click "Reserve Seat 14A" at the exact same second for a concert. Walk through the database concurrency strategy — and what happens if a user abandons checkout after 5 minutes?*

- **Model L5 Walkthrough:**
  1. **Hard Invariant at DB Layer:** Put a **`UNIQUE` constraint** on `(event_id, seat_id)` (or conditional row state `status = 'AVAILABLE'`). Never rely purely on application-level `if (available) reserve()`.
  2. **Preventing Stampede Contention:** Use an atomic conditional update:
     ```sql
     UPDATE seats
     SET status = 'HELD', held_by = $user_id, hold_expires_at = NOW() + INTERVAL '5 minutes'
     WHERE event_id = $e AND seat_id = $s
       AND (status = 'AVAILABLE' OR (status = 'HELD' AND hold_expires_at < NOW()))
     RETURNING seat_id;
     ```
     - **Why this beats `SELECT FOR UPDATE` + separate `UPDATE`:** One round trip, atomic, naturally handles expired holds *lazily* without needing a background cron job to be 100% accurate to the millisecond!
  3. **Interviewer Curveball:** *"What if 50,000 users hammer the DB for the same single seat — won't row-lock queueing still overload Postgres?"*
     - **L5 Answer:** Put a fast **Redis Lua atomic gate** (or virtual waiting room) in front of Postgres to absorb the 49,999 losers in memory, while keeping Postgres's conditional `UPDATE` / `UNIQUE` constraint as the **source-of-truth safety net** in case Redis loses state on failover!

---

### Question 4: Why Did a 3-Hour Reporting Query Degrade Production OLTP Writes?
**Prompt:** *An analyst runs a 3-hour `SELECT` aggregation on the primary PostgreSQL database. Even though CPU is only 40%, OLTP latency climbs steadily over those 3 hours and disk usage balloons by 80 GB. Why?*

- **Model L5 Walkthrough:**
  1. **MVCC Snapshot Pinning:** The analyst's transaction holds an open MVCC snapshot from $T_0$. Postgres **cannot** let `autovacuum` remove *any* dead tuple deleted/updated across the entire database after $T_0$ (because the analyst's query might still need to read it!).
  2. **Bloat Cascade:** Hot OLTP tables updated 1,000 times/sec pile up tens of millions of dead tuples → tables and indexes bloat → Buffer Pool hit ratio collapses → every index lookup now scans dead heap versions!
  3. **Fixes:**
     - Route all analytics to an isolated **Read Replica** or dedicated **OLAP warehouse** (ClickHouse / BigQuery / Snowflake via CDC).
     - Enforce `statement_timeout` and `idle_in_transaction_session_timeout` on OLTP roles!
     - *(Bonus)* Beware: even on a Read Replica with `hot_standby_feedback = on`, a long replica query can feed back its `xmin` to the **Primary** and bloat the primary! Keep `hot_standby_feedback` carefully bounded or use a dedicated delayed/CDC analytics replica.

---

### Question 5: `EXPLAIN ANALYZE` Triage — Why Isn't Postgres Using My Index?
**Prompt:** *You created an index on `orders(created_at)` and ran `SELECT * FROM orders WHERE DATE(created_at) = '2026-12-27';` — yet Postgres chose a full `Seq Scan`. Name 4 reasons an optimizer ignores an existing index.*

- **Model L5 Walkthrough:**
  1. **Non-Sargable Predicate (Function wrapping the column):** `DATE(created_at)` applies a function to every row, breaking B+ Tree ordering. **Fix:** Rewrite as a half-open range: `WHERE created_at >= '2026-12-27 00:00:00Z' AND created_at < '2026-12-28 00:00:00Z'` (or create a functional index).
  2. **Low Selectivity (Too many matching rows):** If the predicate matches >10–20% of the table, sequential disk scan is *faster* than bouncing randomly between index and heap pages!
  3. **Implicit Type Mismatch:** Comparing a `VARCHAR` column to an integer literal (`WHERE phone = 5551234`) forces an implicit cast on the column.
  4. **Stale Table Statistics:** Outdated `pg_statistic` histogram makes the cost-based optimizer misestimate row counts (fixed by `ANALYZE table_name`).

---

### Chapter 3 Quick-Reference Checklist
- [ ] Can I contrast B+ Trees vs. LSM-Trees across read/write/space amplification and tail latency?
- [ ] Can I design a composite covering index using the Equality → Range → Sort rule?
- [ ] Can I draw a concrete **Write Skew** timeline under Snapshot Isolation and fix it?
- [ ] Do I instinctively replace `OFFSET` with Keyset Pagination and use Expand-and-Contract for zero-downtime DDL?
- [ ] Can I explain why long-running transactions cause Postgres MVCC bloat and how WAL enables both durability and CDC?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **B+ Tree vs. LSM-Tree:** B+ Trees (Postgres/InnoDB) win predictable point reads & range scans; LSM-Trees (RocksDB/Cassandra) turn random writes into sequential WAL+MemTable appends (watch Bloom Filters + compaction p99!).
- **Indexing Rule:** Composite index order = **Equality → Range → Sort**; prefer **Covering Indexes**; replace `OFFSET 1000000` with **Keyset/Cursor Pagination**.
- **MVCC Isolation:** Read Committed allows Non-Repeatable Reads; Snapshot Isolation still allows **Write Skew**! Fix via `SELECT ... FOR UPDATE`, `UNIQUE` constraint, or `SERIALIZABLE` (SSI).
- **Zero-Downtime DDL:** Never run blocking `ALTER TABLE` locks — use **Expand-and-Contract** + `CREATE INDEX CONCURRENTLY` + `lock_timeout`.
