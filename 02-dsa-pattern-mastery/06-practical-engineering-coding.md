# Chapter 10: Practical Engineering Coding & Code-Review Rounds

> *"Hundreds of candidates who can solve Hard LeetCode problems in 15 minutes get rejected at Atlassian, Stripe, Google, and Meta because they cannot build a clean, extensible, thread-safe 120-line module — or spot 5 subtle production bugs in a real Pull Request."*

---

> **30-Second Real-World Hook:** At Atlassian, Stripe, and 2026 Google/Meta loops, candidates increasingly skip abstract puzzles and face a 45-minute **multi-part evolving API build** or a **live buggy PR review** (often AI-generated code hiding subtle TOCTOU races, SQL injection, and float money bugs). Clean modularity and S.C.A.L.E. auditing win Strong Hire fast.

## 1. The Interview Signal

In **2026**, Tier-1 Senior coding rounds have evolved far beyond pure puzzle algorithms. Atlassian, Stripe, Databricks, Google (Practical/Craft), Microsoft, and Meta increasingly run two high-signal formats:

1. **Practical Data-Structures / Multi-Part Evolution Coding:** Start with a clean working v1 in 15 minutes (e.g., an HTTP Path Router, File Collection Tracker, Rate Limiter, or In-Memory Cache), then evolve it cleanly across **2–3 live requirement changes** (wildcards, TTL, Top-K queries, concurrency, pluggable strategies) without rewriting from scratch!
2. **Real-Codebase / AI-Generated PR Code Review & Debugging:** You are handed a 100–250 line PR (often subtly flawed like AI-generated code!) and asked to review it, catch hidden production bugs (races, N+1 queries, security holes, memory leaks), and fix them cleanly.

| Dimension | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Multi-Part Coding** | Writes a monolithic script with `dict[str, tuple]` hacks that collapses when Requirement #2 arrives. | Separates clean domain types/interfaces from storage, keeps v1 **simple (not over-engineered!)**, writes targeted unit tests, and extends cleanly for v2 & v3. |
| **Concurrency & Edge Cases** | Ignores thread safety, clock skew, eviction ties, and input validation. | Injects a **`Clock`** interface for deterministic testing, guards shared state with appropriate locks/atomics, and validates boundaries cleanly. |
| **PR Code Review** | Nitpicks variable naming, formatting, and comments while missing a race condition and SQL injection! | Triages **P0 (Data Loss / Security / Concurrency)** → **P1 (Scalability / Memory Leaks / Error Handling)** → **P2 (Maintainability)** systematically and proposes exact fixes. |

---

## 2. The Four High-Frequency Practical Coding Archetypes

### Archetype 1: Production LRU Cache With TTL + Testable Clock + Thread Safety (Java)

Atlassian, Google, Amazon, and Microsoft love evolving LRU Cache:
- **Part 1:** Standard $O(1)$ `get` / `put` using `HashMap` + Doubly Linked List.
- **Part 2:** Add per-key **TTL expiration** (lazy expiry on `get` + optional background/bounded cleanup) using an injected `Clock` so unit tests never call `Thread.sleep()`!
- **Part 3:** Make it **thread-safe** — and discuss the Senior concurrency trade-off!

```java
import java.time.Clock;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.locks.ReentrantLock;

/**
 * O(1) Thread-Safe LRU Cache with Lazy TTL Expiration and Injectable Clock.
 * Senior Trade-off Note: Uses a single ReentrantLock because every get() mutates
 * the Doubly Linked List (so ReadWriteLock does NOT help!). For ultra-high core
 * contention, shard into N StripedLruCache segments keyed by hash(key) % N.
 */
public final class TtlLruCache<K, V> {
    private static final class Node<K, V> {
        final K key;
        V value;
        long expiresAtMillis; // Long.MAX_VALUE means no expiry
        Node<K, V> prev, next;

        Node(K key, V value, long expiresAtMillis) {
            this.key = key;
            this.value = value;
            this.expiresAtMillis = expiresAtMillis;
        }
    }

    private final int capacity;
    private final Clock clock;
    private final Map<K, Node<K, V>> map;
    private final Node<K, V> head; // Sentinel MRU side
    private final Node<K, V> tail; // Sentinel LRU side
    private final ReentrantLock lock = new ReentrantLock();

    public TtlLruCache(int capacity, Clock clock) {
        if (capacity <= 0) throw new IllegalArgumentException("capacity must be > 0");
        this.capacity = capacity;
        this.clock = clock;
        this.map = new HashMap<>(capacity * 2);
        this.head = new Node<>(null, null, Long.MAX_VALUE);
        this.tail = new Node<>(null, null, Long.MAX_VALUE);
        head.next = tail;
        tail.prev = head;
    }

    public Optional<V> get(K key) {
        lock.lock();
        try {
            Node<K, V> node = map.get(key);
            if (node == null) return Optional.empty();

            if (isExpired(node, clock.millis())) {
                unlink(node);
                map.remove(key);
                return Optional.empty();
            }

            moveToFront(node);
            return Optional.of(node.value);
        } finally {
            lock.unlock();
        }
    }

    public void put(K key, V value, long ttlMillis) {
        if (key == null || value == null) throw new NullPointerException("null key/value");
        if (ttlMillis <= 0) throw new IllegalArgumentException("ttlMillis must be > 0");

        long now = clock.millis();
        long expiry = now + ttlMillis;

        lock.lock();
        try {
            Node<K, V> existing = map.get(key);
            if (existing != null) {
                existing.value = value;
                existing.expiresAtMillis = expiry;
                moveToFront(existing);
                return;
            }

            if (map.size() >= capacity) {
                // Evict LRU node (tail.prev) — in production you could also sample expired keys first
                Node<K, V> lru = tail.prev;
                if (lru != head) {
                    unlink(lru);
                    map.remove(lru.key);
                }
            }

            Node<K, V> fresh = new Node<>(key, value, expiry);
            insertAtFront(fresh);
            map.put(key, fresh);
        } finally {
            lock.unlock();
        }
    }

    private boolean isExpired(Node<K, V> node, long nowMillis) {
        return nowMillis >= node.expiresAtMillis;
    }

    private void moveToFront(Node<K, V> node) {
        unlink(node);
        insertAtFront(node);
    }

    private void insertAtFront(Node<K, V> node) {
        node.next = head.next;
        node.prev = head;
        head.next.prev = node;
        head.next = node;
    }

    private void unlink(Node<K, V> node) {
        node.prev.next = node.next;
        node.next.prev = node.prev;
        node.prev = null; // Help GC
        node.next = null;
    }
}
```

> **Interviewer Follow-Up Trap:** *"Why didn't you use a `ReadWriteLock` so `get()` calls run concurrently?"*
> **L5 Answer:** "Because in an LRU cache, **every `get()` mutates the linked list** (moving the node to MRU)! Using a `ReadWriteLock` would either corrupt the linked list under concurrent reads or still require a write lock on every `get()`. To scale reads across 32 cores, either (1) **Shard/Stripe** the cache into 64 independent segments (like Guava / Caffeine), or (2) **Buffer read accesses** in a lock-free ring buffer and drain them asynchronously onto the LRU list (how **Caffeine** achieves millions of ops/sec!)."

---

### Archetype 2: Hierarchical Path Router With Wildcards & Priority (Atlassian Signature!)

**Prompt:** *Build an in-memory HTTP Router with `add_route(path, handler)` and `route(path) -> handler`. Support:*
- *Part 1:* Exact paths (`/api/v1/users`).
- *Part 2:* Single-segment wildcards (`*`) and path parameters (`:id`) like `/api/*/users/:id`, where **exact segments ALWAYS take higher priority than wildcards**!

**Why a Segment Trie Wins Over Regex List Scanning:**
- Scanning a list of $R$ regex routes is **$O(R \cdot L)$** per request!
- A **Segment Trie** (splitting on `/`) resolves paths in **$O(D)$** where $D$ is URL depth (~5 segments!), regardless of whether you have 10 or 100,000 routes — AND naturally expresses priority via DFS order (`exact match` → `:param` → `*`)!

```python
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class RouteMatch:
    handler: str
    params: dict[str, str]

@dataclass
class _TrieNode:
    children: dict[str, "_TrieNode"] = field(default_factory=dict)
    param_child: Optional["_TrieNode"] = None
    param_name: Optional[str] = None
    wildcard_child: Optional["_TrieNode"] = None
    handler: Optional[str] = None

class PathRouter:
    def __init__(self) -> None:
        self._root = _TrieNode()

    @staticmethod
    def _normalize(path: str) -> list[str]:
        if not path or not path.startswith("/"):
            raise ValueError(f"Invalid path: {path!r}")
        stripped = path.strip("/")
        return stripped.split("/") if stripped else []

    def add_route(self, path: str, handler: str) -> None:
        node = self._root
        for seg in self._normalize(path):
            if seg == "*":
                if node.wildcard_child is None:
                    node.wildcard_child = _TrieNode()
                node = node.wildcard_child
            elif seg.startswith(":"):
                name = seg[1:]
                if node.param_child is None:
                    node.param_child = _TrieNode(param_name=name)
                elif node.param_child.param_name != name:
                    raise ValueError(
                        f"Conflicting param names at same level: :{node.param_child.param_name} vs :{name}"
                    )
                node = node.param_child
            else:
                node = node.children.setdefault(seg, _TrieNode())
        node.handler = handler

    def route(self, path: str) -> Optional[RouteMatch]:
        segments = self._normalize(path)
        params: dict[str, str] = {}

        def dfs(node: _TrieNode, idx: int) -> Optional[str]:
            if idx == len(segments):
                return node.handler

            seg = segments[idx]

            # Priority 1: Exact segment match
            if seg in node.children:
                res = dfs(node.children[seg], idx + 1)
                if res is not None:
                    return res

            # Priority 2: Named path parameter (:id)
            if node.param_child is not None:
                pname = node.param_child.param_name
                params[pname] = seg
                res = dfs(node.param_child, idx + 1)
                if res is not None:
                    return res
                del params[pname]  # Backtrack cleanly!

            # Priority 3: Wildcard (*)
            if node.wildcard_child is not None:
                res = dfs(node.wildcard_child, idx + 1)
                if res is not None:
                    return res

            return None

        handler = dfs(self._root, 0)
        return RouteMatch(handler=handler, params=params) if handler else None
```
- **Clean Extensibility:** Need HTTP method routing (`GET`, `POST`)? Key separate Tries per HTTP method! Need multi-segment catch-all `**`? Add a `catch_all_handler` field checked as Priority 4!

---

### Archetype 3: File Collection Aggregator — Multi-Part Evolution (Atlassian Classic!)

**Prompt Progression:**
- **v1:** Given files `(file_name, size, collection_id)`, compute (a) total size of all files, and (b) Top `K` collections by total size.
- **v2:** A single file can now belong to **multiple collections** (`list[collection_id]`) — don't double-count the file in total system size!
- **v3:** Files arrive as a **live stream** with `add_file()` and `get_top_k(k)` called interleaved, plus **nested/hierarchical collections** (parent collection sums include child collections!).

**Senior Design Strategy:**
1. Keep **total size** tracked strictly per unique `file_id` (dedup map `file_sizes[file_id]`) so multi-collection membership NEVER double-counts total size.
2. Track `collection_sizes[col_id]` incrementally on `add_file()`.
3. **Read-Heavy vs. Write-Heavy Trade-Off for `get_top_k(k)`:**
   - *Write-heavy, rare `get_top_k`:* Just run `heapq.nlargest(k, collection_sizes.items(), key=...)` in $O(C \log K)$.
   - *Read-heavy (`get_top_k` called 100K/sec):* Maintain an ordered set / balanced BST (`SortedList` in Python / `TreeSet` in Java) updated in $O(\log C)$ on `add_file()` so `get_top_k(k)` is **$O(K)$**!
4. **For v3 Hierarchical Collections:** Store `parent[col_id]`. Check for **cycles** when linking parent-child! Either propagate `+size` up the ancestor chain on write ($O(\text{depth})$ write, $O(1)$ read — great when tree depth is shallow!) or aggregate via DFS with memoization on read.

---

### Archetype 4: Versioned Key-Value Store (`TimeMap` + Snapshots)

**Prompt (Google / Databricks / Snowflake):** *Implement `set(key, val, timestamp)` and `get(key, timestamp)` returning the value with the largest `ts <= timestamp`.*

- **v1 (Monotonic timestamps):** Append `(ts, val)` to `store[key]` in **$O(1)$**; `get()` runs **`bisect_right`** in **$O(\log V)$**!
- **v2 (Out-of-order timestamps):** Switch per-key list to a **Balanced BST (`TreeMap` in Java / `SortedDict` in Python)** so both `set` and `get` stay **$O(\log V)$**!
- **v3 (Memory-Efficient Snapshots / MVCC):** Only store **deltas** per snapshot ID (`history[key] = [(snap_id, val), ...]`), never copying the whole map on `snapshot()` ($O(1)$ snapshot!).

---

## 3. The 2026 Mandatory Skill: Code Review & AI-Codebase Debugging Rounds

More Tier-1 companies (Meta, Stripe, Atlassian, Airbnb, frontier AI labs) now include a **Code Review or Multi-File Debugging Round**. Why? Because in an era where AI generates plausible-looking code in seconds, a Senior Engineer's highest-leverage skill is **rapidly spotting silent production killers**!

### The S.C.A.L.E. PR Review Framework (Use This Exact Priority Order!)

Never start a code review by commenting on indentation or naming. Scan in strict severity order:

```
  S — Security & AuthZ     : Auth/tenant check missing? SQLi/SSRF? Secrets logged? IDOR?
  C — Concurrency & Races  : Check-then-act race? Missing DB lock/OCC? Shared mutable state?
  A — API & Data Invariants: Non-idempotent retry? Partial failure/dual write? Precision (float money!)?
  L — Latency & Resources  : N+1 DB queries? Unbounded memory/cache? Unclosed sockets/files? O(N²) loop?
  E — Edge Cases & Errors  : Swallowed exceptions? Null/empty input? Timezone/clock skew? Off-by-one?
```

---

### Worked PR Audit Exercise: Find All 7 Senior-Level Bugs!

Imagine a junior engineer (or an AI coding assistant) opens this "clean-looking" Python PR for a **Wallet Transfer & Webhook Notification** endpoint. **Pause for 90 seconds and hunt every bug before reading the review below!**

```python
# PR #482: Add instant wallet-to-wallet transfer endpoint
def transfer_funds(request, db, http_client):
    sender_id = request.json["from_account_id"]      # Line 1
    receiver_id = request.json["to_account_id"]      # Line 2
    amount = float(request.json["amount"])           # Line 3

    sender = db.query(f"SELECT * FROM wallets WHERE id = '{sender_id}'")[0]   # Line 4
    receiver = db.query(f"SELECT * FROM wallets WHERE id = '{receiver_id}'")[0] # Line 5

    if sender.balance < amount:                      # Line 6
        return {"error": "Insufficient funds"}, 400

    db.execute(                                      # Line 7
        "UPDATE wallets SET balance = %s WHERE id = %s",
        (sender.balance - amount, sender_id),
    )
    db.execute(                                      # Line 8
        "UPDATE wallets SET balance = %s WHERE id = %s",
        (receiver.balance + amount, receiver_id),
    )

    # Notify all webhook subscribers for receiver
    webhooks = db.query("SELECT url FROM webhooks WHERE user_id = %s", (receiver_id,)) # Line 9
    for wh in webhooks:
        try:
            http_client.post(wh.url, json={"event": "credit", "amount": amount})       # Line 10
        except Exception:
            pass                                                                       # Line 11

    return {"status": "ok"}, 200
```

#### The L5 Staff-Grade PR Review (All 7 Critical Bugs Caught!)

1. **[P0 — Security / AuthZ — Line 1]: Broken Access Control (IDOR) & Missing Validation!**
   - `sender_id` is trusted blindly from `request.json` without verifying `sender_id == request.authenticated_user.id`! Any attacker can drain *anyone else's* wallet! Also missing `amount > 0` check (a negative `amount = -1000` *steals* $1,000 from the receiver!) and `sender_id != receiver_id` check (self-transfer doubles money on Line 7/8!).
2. **[P0 — Security — Lines 4–5]: Classic SQL Injection!**
   - String f-interpolation `f"... id = '{sender_id}'"` lets an attacker execute arbitrary SQL. Must use **parameterized queries** (`%s`).
3. **[P0 — Data Integrity — Line 3]: Floating-Point Arithmetic for Money!**
   - `float("0.1") + float("0.2") == 0.30000000000000004`! Never use binary `float` for currency. Store **integer minor units (`amount_cents: int`)** or fixed-precision `Decimal`.
4. **[P0 — Concurrency & Atomicity — Lines 4–8]: No Transaction + Lost-Update Race + Deadlock Risk!**
   - Two simultaneous `$100` requests on a `$100` balance both read `balance = 100` on Line 4 and both succeed → **free money / double spend!**
   - No `BEGIN ... COMMIT` transaction: if the process crashes between Line 7 and Line 8, money vanishes from the universe!
   - **Fix:** Wrap in a single ACID transaction, acquire row locks with **`SELECT ... FOR UPDATE` in deterministic ascending ID order** (`min(sender, receiver)` then `max(sender, receiver)`) to prevent **deadlocks** when Alice pays Bob while Bob pays Alice, and check `balance >= amount` *inside* the locked transaction!
5. **[P0 — API / Reliability]: Zero Idempotency Key!**
   - If the client times out after Line 8 and retries, the sender gets charged **twice**! Require an `Idempotency-Key` header enforced via a `UNIQUE` constraint inside the same transaction.
6. **[P1 — Latency & Failure Coupling — Lines 9–11]: Synchronous Outbound Webhooks Inside Request Path + Dual Write + SSRF!**
   - Calling arbitrary external `wh.url` synchronously blocks the transfer API (and has **no timeout** — a malicious slow server hangs all app worker threads!).
   - Calling user-supplied `wh.url` without egress IP filtering creates an **SSRF vulnerability** (attackers point webhook to `http://169.254.169.254/latest/meta-data/`!).
   - Swallowing exceptions (`except Exception: pass`) silently drops webhooks.
   - **Fix:** Insert a webhook event into a **Transactional Outbox** inside the same DB transaction; deliver asynchronously from isolated egress workers with timeouts, retries + jitter, SSRF allow/blocklists, and a DLQ!
7. **[P2 — Edge Cases — Lines 4–5]: Unhandled `IndexError` on Non-Existent Account!**
   - `[0]` throws an unhandled `500 Internal Server Error` if `sender_id` or `receiver_id` doesn't exist. Return clean `404 Not Found` (or `400`).

---

## 4. The Gauntlet (Practical Craft Follow-Ups)

### Question 1: Designing LFU Cache in Strict $O(1)$
**Prompt (Google / Microsoft):** *Upgrade your LRU Cache to an **LFU (Least Frequently Used)** Cache with LRU tie-breaking — still strict $O(1)$ `get` and `put`!*

- **Model L5 Walkthrough:**
  - Maintain **two hash maps** + an integer `min_freq`:
    1. `key_to_node: dict[K, Node]` (stores `key, val, freq`)
    2. `freq_to_dll: dict[int, DoublyLinkedList]` (each frequency bucket is its own LRU Doubly Linked List!)
  - On `get(key)`: remove `node` from `freq_to_dll[f]`, increment `node.freq = f + 1`, insert at front of `freq_to_dll[f + 1]`. If `f == min_freq` and `freq_to_dll[f]` is now empty, increment `min_freq += 1`!
  - On `put(key, val)` when full: evict tail of `freq_to_dll[min_freq]`, insert new node into `freq_to_dll[1]`, reset `min_freq = 1`!
  - **Complexity:** Pure **$O(1)$** time for every op!
  - **Real-World Senior Note:** Pure LFU suffers from **"frequency pollution"** (a key viral yesterday stays pinned in cache forever!). Modern production caches like **Caffeine** use **W-TinyLFU** (a 4-bit Count-Min Sketch that periodically halves all counters to decay old popularity!).

---

### Question 2: How Do You Structure Tests in a 45-Minute Machine-Coding Round?
**Prompt (Atlassian / Stripe):** *You have 8 minutes left after finishing your Router / Rate Limiter. What tests give the strongest Senior signal?*

- **Model L5 Walkthrough:** Don't waste time writing 10 redundant happy-path tests. Write **5 surgical tests** covering:
  1. **Happy path** (core contract works end-to-end).
  2. **Boundary / Edge cases** (empty input, capacity = 1, exact TTL boundary `now == expiresAt`, invalid/negative inputs).
  3. **Priority / Conflict behavior** (e.g., exact route beats `:param` beats `*`; LRU evicts least-recently *used*, not inserted).
  4. **Deterministic time progression** (using an injected `FakeClock.advance(5000)` — never `sleep()`!).
  5. **Concurrency stress test** (if thread-safety was required: `ExecutorService` + `CountDownLatch` launching 16 threads hammering shared keys simultaneously and asserting zero lost updates/exceptions).

---

### Chapter 10 Quick-Reference Checklist
- [ ] In practical coding rounds, do I keep v1 clean and modular (without premature over-engineering) so v2/v3 requirements slot in smoothly?
- [ ] Do I always inject a `Clock` / `TimeProvider` when time or TTL is involved?
- [ ] Do I know why `ReadWriteLock` fails on LRU caches and how lock striping / Caffeine read-buffers fix it?
- [ ] In Code Review / Debugging rounds, do I scan systematically using **S.C.A.L.E.** (Security → Concurrency → API/Invariants → Latency/Resources → Edge Cases)?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **4 Signature Practical Builds:** Thread-safe LRU + TTL + injectable `Clock`; Hierarchical Path Router (Radix/Trie + wildcard priority); Multi-part File Collection Aggregator; Versioned KV (`TimeMap` + `bisect_right`).
- **Evolution Discipline:** Keep Part 1 dead simple & working with unit tests in 15 min; structure interfaces so Part 2/3 requirements (weights, TTL, tags, snapshots) plug in without a rewrite!
- **S.C.A.L.E. PR Review Order:** **S**ecurity/AuthZ → **C**orrectness/Concurrency (TOCTOU, locks, floats for money!) → **A**vailability/Scale (N+1, unbounded queries, timeouts) → **L**egibility → **E**dge Cases & Tests.
- **Testing Signal:** Always inject `Clock` (zero `Thread.sleep()` flaky tests!) and test empty, duplicate, boundary, and concurrent contention cases.
