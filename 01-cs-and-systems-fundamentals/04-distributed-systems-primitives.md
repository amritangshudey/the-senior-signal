# Chapter 4: Distributed Systems Primitives

> *"Distributed systems don't fail cleanly. Nodes don't politely announce their death — they pause for 15 seconds during a Garbage Collection cycle, packets get delayed or duplicated, clocks drift backward, and two servers both believe they are the leader. Senior engineers design for that exact reality."*

---

> **30-Second Real-World Hook:** Worker A acquired a 30-second Redis distributed lock, froze for 35 seconds during a JVM Stop-the-World GC pause, and woke up right after Worker B acquired the same lock — silently overwriting Worker B's payment ledger. In distributed systems, **leases without monotonic Fencing Tokens are never safe for correctness**.

## 1. The Interview Signal

This chapter is the **engine room of High-Level System Design**. Every Tier-1 HLD interview (Google, Meta, Atlassian, Microsoft, Amazon) is secretly testing whether you can assemble these exact primitives cleanly without falling into classic traps like unsafe Redis locks, dual writes, or naive retries.

| Topic | Mid-Level Answer (L4) | **Senior Strong-Hire Answer (L5)** |
| :--- | :--- | :--- |
| **CAP Theorem** | "You can only pick 2 of C, A, P. Choose CP for banks and AP for social media." | Explains that **P is non-negotiable** in any network, reframes everyday behavior using **PACELC** (Latency vs. Consistency when healthy), and distinguishes **Linearizability** from **Serializability**. |
| **Sharding** | "Hash the user ID mod N servers." | Uses **Consistent Hashing with Virtual Nodes** (and **Bounded Loads** for hot keys), handles shard splitting/rebalancing without downtime, and knows how to salt/cache celebrity keys. |
| **Distributed Locks** | "Use Redis `SETNX` with a TTL." | Proves why a TTL lock breaks under **GC pauses / network delays** (split-brain write!) and pairs leases with **monotonically increasing Fencing Tokens** validated by the storage layer. |
| **Messaging & Retries** | "Write to DB, publish to Kafka, and retry failed calls." | Identifies the **Dual-Write Problem** (fixes with **Transactional Outbox + CDC**), enforces **Idempotency Keys** for effectively-once semantics, and stops **Retry Storms** with Exponential Backoff + Full Jitter + Retry Budgets. |

---

## 2. Core Mechanics & Mental Models

### 2.1 Why Wall Clocks Lie — And How Distributed Systems Order Events

Every machine has two clocks:
1. **Time-of-Day (Wall) Clock (`CLOCK_REALTIME`):** Synced via **NTP**. Can jump **forward OR backward** abruptly when NTP corrects drift! **Never measure elapsed timeouts or TTL durations with a wall clock.**
2. **Monotonic Clock (`CLOCK_MONOTONIC`):** Guaranteed to move forward steadily on a single machine (ideal for timeouts/durations), meaningless when compared *across* two machines.

#### Why Last-Write-Wins (LWW) With Wall Clocks Silently Corrupts Data
Node A's clock is 50ms ahead of Node B.
- At real time `10:00:00.000`, Client 1 writes `X = "v1"` on Node A (stamped `10:00:00.050`).
- At real time `10:00:00.020` (causally *later!*), Client 2 writes `X = "v2"` on Node B (stamped `10:00:00.020`).
- Under LWW, `10:00:00.050 > 10:00:00.020` → **`"v2"` is silently discarded!**

#### How Real Systems Solve Ordering
- **Lamport Timestamps:** Single logical counter `L` attached to every message (`L = max(L_local, L_msg) + 1`). Gives total order (with node ID tie-breaker), captures *happens-before*, but cannot detect whether two events were **concurrent**.
- **Vector Clocks:** Array of counters `[c_1, c_2, ..., c_n]` (one per replica/client). Detects **causal conflicts** (neither vector dominates the other → surface sibling conflict to app or merge via **CRDT**).
- **Hybrid Logical Clocks (HLC — CockroachDB, MongoDB, YugabyteDB):** Combines physical wall time + logical counter so timestamps stay close to real time while strictly preserving causal monotonicity.
- **Google Spanner TrueTime:** GPS + Atomic Clocks in every datacenter return an uncertainty interval `[earliest, latest]` (typically $\pm 1\text{–}7\text{ ms}$). Before confirming a write commit, Spanner executes **Commit-Wait** (sleeps ~7ms until `now().earliest > commit_timestamp`), guaranteeing **External Consistency (Strict Serializability)** globally!

---

### 2.2 Replication, Quorums & Consistency Models

#### Linearizability vs. Serializability (Never Confuse These!)
- **Linearizability (Strong Consistency — Single Object, Real-Time):** Recency guarantee. Once a write `X = 2` completes at time $t$, *every* subsequent read of `X` from *any* client anywhere in the world must return `2` (or newer) — behaves as if there were a single copy of `X`.
- **Serializability (Isolation — Multi-Object Transactions):** Isolation guarantee. Concurrent transactions produce the same final state as *some* serial order — does *not* by itself guarantee real-time recency!
- **Strict Serializability (External Consistency — Spanner):** Both! Serializable transactions ordered in real wall-clock time.

#### Three Replication Architectures

| Topology | Examples | Read/Write Behavior | Key Failure Mode / Sharp Edge |
| :--- | :--- | :--- | :--- |
| **Single-Leader** | Postgres, MySQL, Kafka partitions, Raft | All writes go to Leader; followers replicate log (sync or async). | **Async Replication Lag** causes stale reads (violates Read-Your-Writes); **Split-Brain** on faulty failover; single leader write ceiling. |
| **Multi-Leader** | Cross-region Active-Active, offline-first apps (Docs/Calendar) | Local low-latency writes in multiple regions; async sync between leaders. | **Write-Write Conflicts!** Requires deterministic conflict resolution (CRDTs, OT, or domain merge logic). |
| **Leaderless (Quorum)** | DynamoDB (classic), Cassandra, Riak | Client/coordinator writes to $W$ of $N$ replicas and reads from $R$ of $N$ replicas ($W + R > N$). | **Even with $W + R > N$, NOT strictly linearizable!** (See Gauntlet Q3 for the exact proof.) |

#### Living With Async Replication Lag (Practical UX Guarantees)
When your Read Replicas lag 200ms behind the Primary, users post a comment, refresh the page, and think their comment vanished! Three L5 patterns to fix this:
1. **Read-Your-Writes Consistency:** Route reads of data the user *themselves* just modified to the Primary (e.g., for 5 seconds after a write, or track a session cookie `last_write_lsn` and wait/route until replica `replay_lsn >= last_write_lsn`).
2. **Monotonic Reads:** Pin each user session to the *same* replica (consistent hash on `user_id`) so time never appears to move backward between a 50ms-lagging replica and a 500ms-lagging replica.
3. **Causal Consistency:** Pass a causal token/version vector so a reply to a comment is never shown before the comment itself.

---

### 2.3 Sharding & Consistent Hashing (With Virtual Nodes & Bounded Loads)

Naive `shard = hash(key) % N` is catastrophic: adding 1 server (`N → N+1`) remaps **~90%+ of all keys**, triggering a massive cache miss storm or terabytes of cross-network shard migration!

#### Consistent Hashing Ring + Virtual Nodes (VNodes)
Map both **servers** and **keys** onto a circular hash ring $[0, 2^{32}-1]$. A key belongs to the **first server encountered clockwise**.
- **Adding/removing 1 server** only moves **$K / N$ keys** (only the keys between the new node and its predecessor)!
- **Why Virtual Nodes Are Mandatory:** With only 3 physical servers on a ring, random hash positions can give Server A 65% of the ring and Server B 10% (severe skew!). Giving each physical server **100–200 Virtual Nodes** (`"server-A#0"`, `"server-A#1"`, ...) smooths standard deviation to **< 5%**, allows heterogeneous server weights (a 2x beefier machine gets 2x VNodes), and spreads recovery load evenly across *all* surviving nodes when one node dies!

```
                    0 / 2^32
                 .-'   │   '-.
              .-'  [A#1]      '-.
            .'                   '.
       [C#2]         RING          [B#1]  ◄── Key H("user:42") lands here
            '.                   .'           walks clockwise → Node B!
              '-.  [B#2]  [A#2] -'
                 '-.   │   .-'
```

- **Consistent Hashing with Bounded Loads (Google / Vimeo / HAProxy):** Even with VNodes, a viral celebrity key (`user:taylor_swift`) lands on ONE node and melts it. Bounded Loads sets a per-node cap `C = ceil((1 + ε) * avg_load)` (e.g., 1.25× average). If the primary clockwise node is at cap `C`, the router simply steps clockwise to the next node with spare capacity!

---

### 2.4 Consensus (Raft) & Safe Distributed Locking (Fencing Tokens)

#### Raft Consensus Intuition (What Actually Comes Up in Interviews)
Used by **etcd (Kubernetes), CockroachDB, TiKV, Consul, Kafka KRaft** to keep a replicated state machine strictly consistent despite crashes and partitions.
- **Cluster Size:** Always **odd** — `3` tolerates 1 failure, `5` tolerates 2 failures (quorum = $\lfloor N/2 \rfloor + 1$). Moving from 3 → 4 nodes gives **zero** extra fault tolerance (still tolerates only 1 failure since quorum jumps from 2 → 3!) while *increasing* write latency!
- **Two Phases:**
  1. **Leader Election:** Nodes increment `term` and request votes using **randomized election timeouts** (e.g., 150–300ms) so split votes resolve quickly. Only a candidate with an *up-to-date log* can win.
  2. **Log Replication:** Leader appends command to its log, sends `AppendEntries` RPCs to followers. Once a **majority (quorum)** acknowledges, the entry is **committed** and applied to the state machine.
- **Split-Brain Immunity:** If a network partition isolates the old leader on the minority side (1 node out of 3), the majority side (2 nodes) elects a new leader in `term + 1`. The old leader can **never** commit writes because it cannot reach a majority quorum!

#### Why Redis `SET NX EX` Locks Break — And How Fencing Tokens Fix Them

Study this sequence diagram closely. Explaining this unprompted in a Tier-1 interview immediately signals **L5/L6 mastery**:

```mermaid
sequenceDiagram
    participant C1 as Client 1
    participant Lock as Lock Service (etcd / ZooKeeper)
    participant DB as Storage Service

    C1->>Lock: Acquire Lock
    Lock-->>C1: Lease Granted (Token = 33)
    Note over C1: STOP-THE-WORLD GC PAUSE (15 sec)!<br/>Lease expires at t = 10s!
    participant C2 as Client 2
    C2->>Lock: Acquire Lock
    Lock-->>C2: Lease Granted (Token = 34)
    C2->>DB: Write(data="B", token=34)
    DB-->>C2: OK (DB records max_token = 34)
    Note over C1: Client 1 wakes up!<br/>Still thinks it holds the lock!
    C1->>DB: Write(data="A", token=33)
    DB-->>C1: REJECTED! (33 < max_token 34)
```

- **Without Fencing Tokens:** Client 1 wakes up from GC pause and **silently overwrites** Client 2's valid data! (Note: Redlock does *not* solve this either — it has no monotonic fencing token and relies on wall-clock timing assumptions!)
- **With Fencing Tokens:** A consensus-backed lock service (etcd/ZooKeeper) issues a strictly monotonic **Fencing Token** (`33`, `34`, ...). The **Storage layer** persists `max_seen_token` and rejects any write carrying a lower token!
- **Rule of Thumb:** Use Redis locks only for **efficiency** (avoiding duplicate harmless work like regenerating a cache). For **correctness** (money, inventory, leader writes), you MUST use consensus leases + Fencing Tokens (or database transactions).

---

### 2.5 Solving Dual Writes, Distributed Transactions & Retry Storms

#### The Dual-Write Problem → Transactional Outbox + CDC
**Broken Code Seen in 90% of Interviews:**
```java
orderRepo.save(order);         // 1. Commits to Postgres
kafkaProducer.send(orderEvt);  // 2. Process crashes right here → Kafka NEVER gets event!
```
Swapping the order is equally broken (Kafka gets the event, then Postgres fails/rolls back → phantom event!).

**The Production Fix: Transactional Outbox Pattern**
1. In the **same single ACID Postgres transaction**, insert the `order` row AND insert an event row into an `outbox_events` table. (Atomic! Either both commit or neither does.)
2. A separate relay process (either polling `outbox_events` or tailing Postgres WAL via **Debezium CDC**) publishes outbox rows to Kafka (**At-Least-Once** delivery) and marks them published.
3. Downstream consumers deduplicate using the event's unique `event_id` (**Idempotent Consumer**) → **Effectively-Once Processing!**

#### 2PC vs. Saga Pattern
- **Two-Phase Commit (2PC):** Coordinator asks all participants to `PREPARE` (write to WAL, hold locks), then sends `COMMIT`. **Fatal flaw:** If the coordinator crashes after `PREPARE`, participants stay **blocked holding locks indefinitely** waiting to learn the verdict. Used inside tightly coupled databases (Spanner/CockroachDB), rarely across independent microservices.
- **Saga Pattern:** Break a distributed workflow (`Reserve Inventory → Charge Card → Create Shipment`) into local ACID transactions. If step 3 fails, execute **Compensating Transactions** in reverse (`Refund Card → Release Inventory`).
  - *Trade-off:* Gives up **Isolation** (intermediate states are visible — mitigate with **Semantic Locks** like `status = 'PENDING_PAYMENT'`) in exchange for high availability and zero cross-service locking.

#### Stopping Retry Storms (Cascading Failure Killer)
Suppose Service A calls Service B, which slows down due to high load. Service A times out and retries 3x immediately. Traffic jumps **4x**! If Service A is called by Gateway G which also retries 3x, traffic jumps **$4 \times 4 = 16\times$** — turning a 10% slowdown into a total global outage!

**The L5 Defense Stack (Name All 4):**
1. **Exponential Backoff + Full Jitter:** `sleep = random(0, min(cap, base * 2^attempt))`. Prevents synchronized retry waves ("thundering herds").
2. **Client-Side Retry Budgets:** Allow retries to add at most **10% extra traffic** (token bucket refilled by successful requests). When failure rate spikes, stop retrying!
3. **Retry Only At One Layer (Usually Edge or Immediate Caller) + Only On Idempotent/Transient Errors:** Never retry `400 Bad Request` or non-idempotent `POST /charge` without an `Idempotency-Key`!
4. **Circuit Breakers & Adaptive Load Shedding:** Open the circuit when error rates spike; on the server side, shed excess load early with `503 Service Unavailable` (LIFO queue / Little's Law concurrency limit) so good requests still succeed fast.

---

## 3. Worked Production Examples & Code

### Example 1: Thread-Safe Consistent Hashing Ring With Virtual Nodes (Go)

Clean, interview-ready implementation using `sync.RWMutex`, sorted ring slice, and $O(\log(N \cdot V))$ binary search (`sort.Search`).

```go
package consistenthash

import (
	"fmt"
	"hash/crc32"
	"slices"
	"sort"
	"sync"
)

type Ring struct {
	mu       sync.RWMutex
	replicas int               // Number of Virtual Nodes per physical node
	keys     []uint32          // Sorted hash positions on the ring
	hashMap  map[uint32]string // Virtual node hash -> physical node ID
	nodes    map[string]bool   // Track active physical nodes
}

func NewRing(virtualReplicas int) *Ring {
	if virtualReplicas <= 0 {
		virtualReplicas = 150 // Good default for <5% load skew
	}
	return &Ring{
		replicas: virtualReplicas,
		hashMap:  make(map[uint32]string),
		nodes:    make(map[string]bool),
	}
}

func (r *Ring) AddNode(nodeID string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.nodes[nodeID] {
		return
	}
	r.nodes[nodeID] = true
	for i := 0; i < r.replicas; i++ {
		h := hashKey(fmt.Sprintf("%s#%d", nodeID, i))
		// Note: In ultra-large rings, handle rare CRC32 collisions by rehashing or using 64-bit FNV/xxHash
		r.keys = append(r.keys, h)
		r.hashMap[h] = nodeID
	}
	slices.Sort(r.keys)
}

func (r *Ring) RemoveNode(nodeID string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if !r.nodes[nodeID] {
		return
	}
	delete(r.nodes, nodeID)
	filtered := r.keys[:0]
	for _, h := range r.keys {
		if r.hashMap[h] == nodeID {
			delete(r.hashMap, h)
		} else {
			filtered = append(filtered, h)
		}
	}
	r.keys = filtered
}

// GetNodes returns up to 'count' distinct physical nodes clockwise (for replication factor N).
func (r *Ring) GetNodes(key string, count int) []string {
	r.mu.RLock()
	defer r.mu.RUnlock()
	if len(r.keys) == 0 || count <= 0 {
		return nil
	}
	if count > len(r.nodes) {
		count = len(r.nodes)
	}

	h := hashKey(key)
	// Binary search for first virtual node >= h
	idx := sort.Search(len(r.keys), func(i int) bool { return r.keys[i] >= h })

	result := make([]string, 0, count)
	seen := make(map[string]bool, count)
	for i := 0; i < len(r.keys) && len(result) < count; i++ {
		pos := (idx + i) % len(r.keys)
		node := r.hashMap[r.keys[pos]]
		if !seen[node] {
			seen[node] = true
			result = append(result, node)
		}
	}
	return result
}

func hashKey(s string) uint32 {
	return crc32.ChecksumIEEE([]byte(s))
}
```

> **Senior Detail in `GetNodes(key, count)`:** When picking $N=3$ replicas for a key on a VNode ring, walking clockwise can hit two *virtual nodes belonging to the same physical server*! Deduplicating via `seen[node]` (and in production, deduplicating by **Availability Zone / Rack**) prevents putting two replicas on the same failing machine or rack!

---

### Example 2: Idempotent Payment Endpoint + Transactional Outbox (Java + SQL)

How Stripe/PayPal/Atlassian prevent double charges when a mobile client retries after a 504 timeout:

```java
// Client MUST send: Idempotency-Key: <client-generated-UUID>
@Transactional
public PaymentResponse charge(String idempotencyKey, ChargeRequest req) {
    // 1. Atomic claim on idempotency_keys table (PRIMARY KEY on key)
    //    INSERT INTO idempotency_keys(key, request_hash, status)
    //    VALUES (:key, :hash, 'IN_PROGRESS') ON CONFLICT DO NOTHING
    boolean claimed = idempotencyRepo.tryClaim(idempotencyKey, req.sha256());

    if (!claimed) {
        IdempotencyRecord existing = idempotencyRepo.findByKeyForUpdate(idempotencyKey);
        if (!existing.requestHash().equals(req.sha256())) {
            // Guard against client reusing the same key with a different dollar amount!
            throw new IdempotencyMismatchException("Key reused with different payload");
        }
        if (existing.status() == Status.COMPLETED) {
            return existing.cachedResponse(); // Safe deterministic replay!
        }
        throw new ConcurrentRequestException("Request currently in progress; retry shortly");
    }

    // 2. Execute domain mutation + write Outbox event in SAME ACID transaction
    LedgerEntry entry = ledgerService.debit(req.accountId(), req.amountCents());
    outboxRepo.insert(new OutboxEvent(
        UUID.randomUUID(), "PAYMENT_CAPTURED", entry.toJson()
    ));

    PaymentResponse response = PaymentResponse.success(entry.id());
    idempotencyRepo.markCompleted(idempotencyKey, response);
    return response;
}
```

---

## 4. The Gauntlet (Tier-1 Interview Questions)

### Question 1: Prove Why $W + R > N$ Does NOT Guarantee Linearizability
**Prompt:** *In a Dynamo-style leaderless store with $N=3, W=2, R=2$, every read overlaps with at least one replica from the latest write. So it's strongly consistent (Linearizable), right?*

- **Model L5 Walkthrough:** **No — $W + R > N$ is necessary, NOT sufficient for Linearizability!** Name 3 concrete counterexamples:
  1. **Read-Repair Race (Stale Read After New Read):** Client A writes `v2` to Replica 1 (succeeds) and Replica 2 (still in flight). Client B reads `{R1, R3}` → sees `v2`! Immediately after, Client C reads `{R2, R3}` (before `v2` reaches R2) → sees `v1`! Even though Client B already observed `v2`, a later read by Client C went *backward in time* (violates Linearizability!). *(Fix: **ABD Algorithm** — readers must write back the highest value they read to a quorum before returning!)*
  2. **Failed Write Rollback Absence:** A write succeeds on 1 replica and fails on 2 (returns error to client because $1 < W$). That 1 replica still holds the "failed" value — a future read hitting that replica can suddenly return data from a *failed* write!
  3. **Sloppy Quorums & Hinted Handoff:** If 2 home nodes are unreachable, Cassandra/Dynamo may accept the write on 2 temporary standby nodes (sloppy quorum) to stay available — so a read from home nodes misses the write completely!
  4. **Concurrent Writes With Wall-Clock LWW:** Clock skew drops the causally newer write.

---

### Question 2: Handling a "Celebrity Hot Shard" (100x Traffic Skew)
**Prompt:** *Your database is hash-sharded across 64 shards by `user_id`. Everything runs at 15% CPU — until a celebrity posts a viral link and Shard #17 hits 100% CPU while the other 63 shards sit idle. How do you mitigate this for reads AND for writes?*

- **Model L5 Walkthrough (Split Reads vs. Writes — Huge Signal!):**
  - **For Read Hotspots (e.g., Celebrity Profile / Viral Post):**
    1. **Multi-Tier Caching + Local In-Process L1 Cache:** Even a single Redis shard melts at 500K QPS on 1 key! Put a short-TTL (1–5s) **in-process L1 cache** inside every stateless app server (plus CDN edge caching) so 100 app servers absorb millions of reads with ~20 backend calls/sec.
    2. **Key Replication / Read-Key Salting in Redis:** Duplicate the hot key into `post:99#0 ... post:99#9` across 10 Redis shards; readers pick a random suffix `rand(0, 9)`.
    3. **Request Coalescing (Singleflight):** If a hot key expires, collapse 5,000 simultaneous cache misses on an app server into **1 single backend fetch** while the other 4,999 callers wait on the same in-flight promise.
  - **For Write Hotspots (e.g., Viral Counter / Flash-Sale Likes / Celebrity Followers):**
    1. **Write Sharding (Salted Keys):** Append a random suffix `0..K-1` (`likes:post99#0 .. likes:post99#15`) to spread writes across 16 shards! *Trade-off:* Reads must now scatter-gather sum all 16 shards (or aggregate asynchronously into a materialized counter).
    2. **Buffered / Batched Aggregation:** Push raw click/like events to Kafka partitioned randomly, and have a stream processor (Flink / batch workers) flush summed deltas (`+4,210 likes`) to the DB once per second — turning 100K DB writes/sec into **1 DB write/sec**!
    3. **Dedicated Shard Isolation:** Dynamically detect hot tenants (via heavy-hitter Count-Min Sketch) and isolate them onto dedicated shards.

---

### Question 3: PACELC in Real Life — Choosing Between DynamoDB, Spanner, and Cassandra
**Prompt:** *During a system design interview, the interviewer challenges you: "CAP theorem says you have to pick CP or AP. Why are you talking about latency?"*

- **Model L5 Walkthrough:**
  - CAP only describes behavior **during a network partition (`P`)**, which happens < 0.01% of the time. The other 99.99% of the time, the network is healthy (`E` = Else) — yet you *still* face a hard physics trade-off between **Latency (`L`)** and **Consistency (`C`)** (speed of light between US-East and EU-West is ~75ms RTT!).
  - **PACELC Classification:**
    - **PA/EL** *(Cassandra, DynamoDB eventual reads):* During partition → stay Available; Else → return fast local reads (Latency over Consistency).
    - **PC/EC** *(Google Spanner, CockroachDB, etcd, Postgres Sync):* During partition → refuse minority writes (Consistency); Else → pay cross-replica consensus RTT on every write (Consistency over Latency).
    - **PA/EC** *(MongoDB default / DynamoDB strong reads with quorum):* Balanced hybrid depending on read/write concern flags.
  - **Takeaway:** Always match each *subsystem* (not the whole company!) to its PACELC profile: **PC/EC** for payment ledger & auth credentials; **PA/EL** for view counts, recommendations, and social feeds.

---

### Question 4: Why Did Adding a 4th Node to Our 3-Node etcd/Raft Cluster Make Availability WORSE?
**Prompt:** *An ops engineer thought adding a 4th node to a 3-node Raft cluster would increase redundancy. Instead, latency went up and fault tolerance didn't improve. Explain mathematically.*

- **Model L5 Walkthrough:**
  - Raft requires a strict majority quorum: $Q = \lfloor N/2 \rfloor + 1$.
  - **3 nodes:** Quorum = 2 → tolerates **1 node failure** ($3 - 2 = 1$).
  - **4 nodes:** Quorum = 3 → STILL tolerates only **1 node failure** ($4 - 3 = 1$)!
  - **Why it is strictly WORSE:**
    1. You now have **4 independent machines that can fail** (higher probability that 2 machines fail simultaneously, bringing down the whole cluster!).
    2. A clean 2-vs-2 network partition freezes **both** halves (neither side has quorum of 3!).
    3. Every write must wait for 2 followers instead of 1, increasing tail latency.
  - **Rule:** Always scale consensus clusters in odd numbers: **3** (tolerates 1) → **5** (tolerates 2, allows 1 planned maintenance reboot + 1 unexpected crash!). Beyond 5–7 nodes, write latency degrades; add **non-voting Learner/Read Replicas** instead of voting members.

---

### Question 5: Designing an End-to-End "Exactly-Once" Webhook Delivery Pipeline
**Prompt:** *Customers accuse our billing platform of both (a) missing payment webhooks and (b) occasionally firing the same webhook twice, causing duplicate shipments. How do you guarantee reliable delivery?*

- **Model L5 Walkthrough:**
  1. **First Principles Clarification:** True mathematical "exactly-once delivery" over an unreliable network is impossible (Two Generals' Problem). What we build in production is **Effectively-Once Processing = Guaranteed At-Least-Once Delivery + Receiver Idempotency**.
  2. **Fix Missed Webhooks (Producer Side):** Write the payment record + webhook task into a **Transactional Outbox** in the same DB transaction; stream via CDC/relay to a durable queue (Kafka/SQS) with exponential backoff + jitter + **Dead-Letter Queue (DLQ)** + customer replay API.
  3. **Fix Duplicate Processing (Consumer / Contract Side):**
     - Attach a deterministic, immutable **`event_id`** (e.g., `evt_01J9...`) and HMAC signature header to every webhook attempt.
     - Document and provide SDK helpers showing receivers how to store `event_id` in a `processed_events` table with a `UNIQUE` constraint inside the same transaction as their business logic (`INSERT ... ON CONFLICT DO NOTHING`).
     - Include a `created_at` timestamp + sequence version so receivers can ignore out-of-order stale state updates!

---

### Chapter 4 Quick-Reference Checklist
- [ ] Can I explain why wall clocks break LWW and contrast Lamport, Vector, HLC, and Spanner TrueTime?
- [ ] Can I cleanly distinguish Linearizability vs. Serializability and explain PACELC?
- [ ] Can I implement Consistent Hashing with Virtual Nodes (and explain Bounded Loads for hot keys)?
- [ ] Can I draw the GC-pause race against Redis locks and fix it with Fencing Tokens?
- [ ] Do I instinctively reach for Transactional Outbox + CDC (dual writes), Idempotency Keys (retries), and Full Jitter + Retry Budgets (retry storms)?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Time & Quorums:** Wall clocks drift — use monotonic clocks for durations and HLC/Lamport/Snowflake for ordering. $W + R > N$ alone does **NOT** guarantee Linearizability without read-repair/consensus!
- **PACELC & Consensus:** Raft needs odd clusters (`3` or `5` — 4 nodes give the same 1-fault tolerance as 3!). Always pair distributed locks with **Fencing Tokens** validated by the storage layer.
- **Sharding:** Use **Consistent Hashing + 100–200 Virtual Nodes** (cuts skew <5%, moves only $1/(N+1)$ keys on resize) + **Bounded Loads** or key salting for celebrity hot shards.
- **Reliability Triad:** Fix dual writes with **Transactional Outbox + CDC**; make retries safe with **Idempotency Keys**; stop retry storms with **Exponential Backoff + Full Jitter + Retry Budgets**.
