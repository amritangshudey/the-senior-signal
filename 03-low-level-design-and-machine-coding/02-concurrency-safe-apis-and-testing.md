# Chapter 12: Concurrency-Safe APIs, Extensibility & Testing

> *"The difference between an L4 and an L5 Low-Level Design is almost always revealed the moment the interviewer asks: 'Great, now 200 threads are calling your class concurrently — what breaks?'"*

---

> **30-Second Real-World Hook:** Two concurrent transfers (`Alice → Bob` and `Bob → Alice`) locked accounts in argument order and deadlocked a fintech microservice under load — even though every single-threaded unit test passed 100%. Senior LLD requires climbing the Concurrency Ladder deliberately and writing deterministic stress tests.

## 1. The Interview Signal

Writing single-threaded OOP is table stakes. In Senior LLD rounds (Atlassian, Microsoft, Google, Amazon), **thread safety, deadlock freedom, non-blocking fan-out, and deterministic testing** are what convert a *Hire (L4)* into a *Strong Hire (L5)*.

| Topic | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Adding Thread Safety** | Slaps `synchronized` on every method (global lock kills multi-core scalability!) OR blindly swaps `HashMap` for `ConcurrentHashMap` while leaving check-then-act races intact. | Chooses deliberately along the **Concurrency Hierarchy**: Immutability → Lock-Free Atomics / `ConcurrentHashMap.compute()` → Fine-Grained Per-Key Locks (with canonical lock ordering) → Coarse `ReentrantLock`. |
| **Callback / Observer Safety** | Invokes user callbacks/listeners while holding the internal mutex → instant **deadlock** or stalled writers! | Copies/snapshots the listener list under the lock, **releases the lock**, and dispatches asynchronously with bounded queues & panic/exception isolation! |
| **API Encapsulation** | Returns raw internal `List`/`Map` references (`return this.items;`), letting callers bypass locks and corrupt invariants. | Returns **immutable views / defensive copies** (`List.copyOf(...)` / value structs) and validates all inputs at the API boundary. |
| **Concurrency Testing** | Writes 2 sequential happy-path tests and says "it looks thread-safe." | Writes deterministic barrier-synchronized stress tests (`CountDownLatch` / `sync.WaitGroup` + `go test -race`) verifying **conservation invariants** (e.g., total money across all accounts never changes!). |

---

## 2. Core Mechanics & Mental Models

### 2.1 The Concurrency-Safe API Ladder (Pick the Highest Rung That Works!)

```mermaid
flowchart TD
    L1["Rung 1: Immutability & Atomic Pointer Swap<br/>(Config hot-reload, Feature Flags, Routing Tables)<br/>ZERO read locks — scales linearly to 128 cores!"] --> L2["Rung 2: Atomic Single-Key Operations<br/>(ConcurrentHashMap.compute / AtomicLong / CAS)<br/>No global lock; per-bucket concurrency"]
    L2 --> L3["Rung 3: Fine-Grained Per-Entity Locks + Canonical Ordering<br/>(Bank Transfers, Per-Key Rate Limiters, Inventory)<br/>Locks only touched entities; deadlock-free via ID sort"]
    L3 --> L4["Rung 4: Coarse ReentrantLock + Condition Variables<br/>(Bounded Queues, Multi-Key Coordinated Waits, LRU Cache)<br/>Simple & provably correct when hold time is tiny"]
```

---

### 2.2 The 4 Silent Concurrency Bugs That Destroy LLD Rounds

#### Bug #1: The `ConcurrentHashMap` Check-Then-Act Trap
```java
// ❌ BROKEN EVEN WITH ConcurrentHashMap!
// Two threads can BOTH see count == null or read 5, and both write 6 (lost update)!
Integer current = counts.get(key);
if (current == null) {
    counts.put(key, 1);
} else {
    counts.put(key, current + 1);
}

// ✅ ATOMIC & LOCK-STRIPED (Executes inside the bucket's internal bin lock!)
counts.merge(key, 1, Integer::sum);

// ✅ For complex per-key state machines (e.g., TokenBucket refill + consume):
boolean allowed = buckets.compute(clientId, (k, bucket) -> {
    TokenBucket b = (bucket == null) ? new TokenBucket(cap, rate, now) : bucket;
    b.tryConsume(now); // Safe because ConcurrentHashMap locks ONLY this key's hash bin!
    return b;
}).wasLastAllowed();
```
> **Production Trap:** Never perform **blocking network/DB I/O** inside `ConcurrentHashMap.compute()`! That holds the hash bin's internal lock and can even stall *other unrelated keys* that hash to the same bin (or cause recursive-update `IllegalStateException`!). Keep `compute()` strictly pure, fast in-memory math!

#### Bug #2: Calling Alien Callbacks While Holding a Lock
```java
// ❌ DEADLOCK & LATENCY BOMB!
public void publish(Event e) {
    lock.lock();
    try {
        for (Subscriber s : subscribers) {
            s.onEvent(e); // What if s calls unsubscribe() or blocks on HTTP for 5s?!
        }
    } finally {
        lock.unlock();
    }
}

// ✅ SNAPSHOT UNDER LOCK, DISPATCH OUTSIDE LOCK (or use CopyOnWriteArrayList!)
public void publish(Event e) {
    List<Subscriber> snapshot;
    lock.lock();
    try {
        snapshot = List.copyOf(subscribers);
    } finally {
        lock.unlock();
    }
    for (Subscriber s : snapshot) {
        executor.execute(() -> safeInvoke(s, e)); // Isolated + non-blocking!
    }
}
```

#### Bug #3: Lock-Free Hot-Reloading via Atomic Snapshot Swap (Read-Mostly Gold Standard!)
For **Feature Flags, Routing Tables, or Rate-Limit Policies** (99.99% reads, updated once a minute):
- Don't wrap every read in a mutex or `RWMutex` (even `RWMutex.RLock()` writes to a shared atomic reader count on the same CPU cache line, causing cache-line bouncing at 500K RPS!).
- Instead, build a brand-new **immutable** config map in the background and swap a single **`AtomicReference<ConfigSnapshot>`** (Java) or **`atomic.Pointer[ConfigSnapshot]`** (Go)! Readers perform **one single volatile load** — **zero locks, zero contention, 100% consistent point-in-time reads!**

#### Bug #4: Deadlock on Two-Entity Mutations
Whenever an operation locks two dynamic entities (`transfer(from, to)` or `merge(groupA, groupB)`), Thread 1 locking `(A, B)` while Thread 2 locks `(B, A)` **will** deadlock under load.
- **Universal Fix:** Sort lock acquisition by a strict total order (e.g., `fromId.compareTo(toId) < 0`). And ALWAYS check `if (fromId.equals(toId))` first so you don't double-lock or double-debit!

---

## 3. Worked Production Examples & Code

### Example 1: Deadlock-Free Concurrent Account Transfer + Conservation Stress Test (Java)

Notice: per-account locks, canonical ordering, integer minor-unit cents, input validation, and a **real concurrency stress test** asserting the **conservation-of-money invariant**!

```java
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.locks.ReentrantLock;

public final class LedgerService {
    private static final class Account {
        final String id;
        final ReentrantLock lock = new ReentrantLock();
        long balanceCents;

        Account(String id, long initialCents) {
            this.id = id;
            this.balanceCents = initialCents;
        }
    }

    private final ConcurrentHashMap<String, Account> accounts = new ConcurrentHashMap<>();

    public void createAccount(String id, long initialCents) {
        if (initialCents < 0) throw new IllegalArgumentException("Negative initial balance");
        if (accounts.putIfAbsent(id, new Account(id, initialCents)) != null) {
            throw new IllegalStateException("Account already exists: " + id);
        }
    }

    public boolean transfer(String fromId, String toId, long amountCents) {
        if (amountCents <= 0) throw new IllegalArgumentException("Amount must be > 0");
        if (fromId.equals(toId)) throw new IllegalArgumentException("Self-transfer disallowed");

        Account from = accounts.get(fromId);
        Account to = accounts.get(toId);
        if (from == null || to == null) throw new IllegalArgumentException("Unknown account");

        // Canonical lock ordering breaks Coffman's Circular Wait condition!
        Account first = fromId.compareTo(toId) < 0 ? from : to;
        Account second = (first == from) ? to : from;

        first.lock.lock();
        try {
            second.lock.lock();
            try {
                if (from.balanceCents < amountCents) return false;
                from.balanceCents -= amountCents;
                to.balanceCents += amountCents;
                return true;
            } finally {
                second.lock.unlock();
            }
        } finally {
            first.lock.unlock();
        }
    }

    public long balanceOf(String id) {
        Account acc = accounts.get(id);
        if (acc == null) throw new IllegalArgumentException("Unknown account");
        acc.lock.lock();
        try {
            return acc.balanceCents;
        } finally {
            acc.lock.unlock();
        }
    }
}
```

**How a Senior Candidate Tests This in 20 Lines (Deterministic Concurrency Invariant Test):**
```java
// Launch 16 threads executing 10,000 random bidirectional transfers simultaneously
// Start all threads together using a CountDownLatch "starting gun" to maximize contention!
CountDownLatch startGate = new CountDownLatch(1);
CountDownLatch doneGate = new CountDownLatch(16);
for (int t = 0; t < 16; t++) {
    executor.submit(() -> {
        try {
            startGate.await();
            for (int i = 0; i < 10_000; i++) {
                String a = "acct-" + ThreadLocalRandom.current().nextInt(5);
                String b = "acct-" + ThreadLocalRandom.current().nextInt(5);
                if (!a.equals(b)) ledger.transfer(a, b, 100);
            }
        } catch (InterruptedException ignored) {
        } finally {
            doneGate.countDown();
        }
    });
}
startGate.countDown(); // Fire all 16 threads at exact same instant!
doneGate.await();
// Assert conservation of money: sum of all 5 accounts MUST equal initial total (5 * 100_000)!
```

---

### Example 2: Non-Blocking Thread-Safe Pub/Sub Broker With Slow-Subscriber Isolation (Go)

Classic Microsoft/Atlassian/Uber concurrency LLD: *"Build an in-memory Pub/Sub broker where **one slow subscriber never blocks publishing to fast subscribers**, and `Unsubscribe()` is race-free."*

```go
package pubsub

import (
	"errors"
	"sync"
)

var ErrBrokerClosed = errors.New("broker is closed")

type Message struct {
	Topic   string
	Payload []byte
}

type Broker struct {
	mu     sync.RWMutex
	subs   map[string]map[chan Message]struct{}
	closed bool
}

func NewBroker() *Broker {
	return &Broker{
		subs: make(map[string]map[chan Message]struct{}),
	}
}

// Subscribe returns a buffered channel and an idempotent unsubscribe function.
func (b *Broker) Subscribe(topic string, bufferSize int) (<-chan Message, func(), error) {
	if bufferSize <= 0 {
		bufferSize = 64
	}
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.closed {
		return nil, nil, ErrBrokerClosed
	}
	ch := make(chan Message, bufferSize)
	if b.subs[topic] == nil {
		b.subs[topic] = make(map[chan Message]struct{})
	}
	b.subs[topic][ch] = struct{}{}

	var once sync.Once
	unsub := func() {
		once.Do(func() {
			b.mu.Lock()
			defer b.mu.Unlock()
			if topicSubs, ok := b.subs[topic]; ok {
				if _, exists := topicSubs[ch]; exists {
					delete(topicSubs, ch)
					close(ch)
				}
				if len(topicSubs) == 0 {
					delete(b.subs, topic)
				}
			}
		})
	}
	return ch, unsub, nil
}

// Publish fans out non-blockingly under RLock; returns count of dropped messages
// for slow subscribers whose buffers are full (explicit backpressure policy!).
func (b *Broker) Publish(topic string, payload []byte) (dropped int, err error) {
	b.mu.RLock()
	defer b.mu.RUnlock()
	if b.closed {
		return 0, ErrBrokerClosed
	}

	// Defensive copy so publisher mutating payload later can't race with subscribers!
	msg := Message{Topic: topic, Payload: append([]byte(nil), payload...)}

	for ch := range b.subs[topic] {
		select {
		case ch <- msg:
		default:
			// Slow subscriber buffer full: drop (or track metric / disconnect slow consumer)
			// instead of stalling every healthy subscriber on this topic!
			dropped++
		}
	}
	return dropped, nil
}

func (b *Broker) Close() {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.closed {
		return
	}
	b.closed = true
	for topic, topicSubs := range b.subs {
		for ch := range topicSubs {
			close(ch)
		}
		delete(b.subs, topic)
	}
}
```

> **Senior Details Interviewers Notice Instantly:**
> 1. `append([]byte(nil), payload...)` — **defensive byte-slice copy** prevents subtle data races if the caller reuses their byte buffer after `Publish()` returns!
> 2. `sync.Once` inside `unsub` makes unsubscribe **100% idempotent** (calling `unsub()` twice never double-closes a channel and panics!).
> 3. Holding `RLock` during the **non-blocking** `select { case ch <- msg: default: }` guarantees `Publish` can never race with `close(ch)` in `Unsubscribe`/`Close`, while never blocking!

---

## 4. The Gauntlet (Tier-1 Concurrency LLD Questions)

### Question 1: Build a Thread-Safe Request Coalescer (`Singleflight`)
**Prompt (Google / Meta / Go Stdlib Classic):** *1,000 threads simultaneously miss cache for the same hot key `"product:42"` and call `getOrLoad("product:42", dbFetch)`. Design a thread-safe coalescer so `dbFetch` runs **exactly ONCE**, and all 1,000 threads receive the exact same result (or error)!*

- **Model L5 Walkthrough:**
  - Maintain a `ConcurrentHashMap<K, CompletableFuture<V>> inFlight`.
  - When a caller arrives for `key`:
    1. Create a fresh `CompletableFuture<V> myFuture = new CompletableFuture<>()`.
    2. Call `CompletableFuture<V> existing = inFlight.putIfAbsent(key, myFuture)` (**atomic claim!**).
    3. If `existing != null`: **you are a follower!** Simply return `existing.join()` (or `existing` async!) — zero extra DB call!
    4. If `existing == null`: **you are the leader!** Execute `V val = loader.get()` inside `try / catch / finally`:
       - In `try`: `myFuture.complete(val)`.
       - In `catch (Throwable t)`: `myFuture.completeExceptionally(t)`.
       - In `finally`: **`inFlight.remove(key, myFuture)`** (so future calls after completion can trigger a fresh load, AND removing conditionally with `(key, myFuture)` avoids removing a newer entry!).
- **Interviewer Curveball:** *"What if the leader thread gets cancelled by its caller's 100ms timeout while 999 followers still have 2 seconds left on their timeout?"*
  - **L5 Answer:** "Never bind the leader's `loader` call directly to Caller 1's `Context`! Run the shared fetch with a **detached/shared timeout** (or cancel only when *all* waiting callers have abandoned it using an atomic waiter count!), so one impatient client doesn't abort the load for 999 healthy callers!"

---

### Question 2: Slow-Subscriber Backpressure Policies in an Event Bus
**Prompt (Microsoft / Atlassian):** *In your Pub/Sub broker above, dropping messages when a subscriber's buffer fills up isn't acceptable for billing events, yet blocking the publisher breaks real-time UI subscribers. How do you support both?*

- **Model L5 Walkthrough:**
  - Make **Overflow Policy** a per-subscriber **Strategy** (`OverflowPolicy`):
    1. **`DROP_NEWEST`:** Discard incoming message and increment dropped counter (metrics, stock ticks, live cursors).
    2. **`DROP_OLDEST` (Ring Buffer):** Pop oldest unread item from buffer and push newest (real-time sensor/price feeds where only latest state matters).
    3. **`BLOCK_WITH_TIMEOUT`:** Apply backpressure to publisher up to `timeoutMs`, then fail/DLQ (important transactional consumers).
    4. **`SPILL_TO_DISK / DURABLE QUEUE`:** Decouple via Kafka/WAL when zero message loss is non-negotiable (at which point move from in-memory Pub/Sub to a durable broker!).

---

### Question 3: Atomic Multi-Field Consistency Without Global Locks
**Prompt:** *A `MetricsSnapshot` tracks `(requestCount, errorCount, totalLatencyMs)` updated by 64 threads and read periodically to compute `errorRate = errorCount / requestCount`. A teammate used 3 separate `AtomicLong`s. What subtle bug can happen?*

- **Model L5 Walkthrough:**
  - **Torn Snapshot Read!** Even though each `AtomicLong` is individually atomic, reading `errorCount` and then `requestCount` is **not atomic together**. Between the two reads, 50 new errors arrive → you can observe **`errorCount > requestCount` (error rate > 100%)**!
  - **Fix (Two Options):**
    - *Option A — Immutable Record + `AtomicReference.updateAndGet(...)` (or CAS loop):* Atomic multi-field updates; great at moderate contention.
    - *Option B — Striped Counters (`LongAdder` cells) + Epoch Swap:* For 10M+ ops/sec where a single `AtomicReference` CAS contends, keep two rotating striped banks (Active vs. Draining) or tolerate slight eventual consistency for dashboards while using an atomic snapshot only for billing/SLO gates!

---

### Question 4: Designing a Thread-Safe Object / Connection Pool
**Prompt (Google / Amazon):** *Design a bounded `ConnectionPool` with `borrow(timeout)` and `release(conn)` handling: max size, idle eviction, broken-connection health checks, and callers forgetting to call `release()`!*

- **Model L5 Walkthrough:**
  - Core primitives: `Semaphore(maxConnections)` (or `ReentrantLock` + `Condition` waiting for an available slot up to `timeoutNanos`) + `ArrayDeque<PooledConn>` idle pool (LIFO order keeps warm connections hot and lets excess connections idle-expire!).
  - **Senior Production Safeguards:**
    1. **Double-Release Guard:** Wrap each raw connection in a `PoolHandle` (`AutoCloseable` with an `AtomicBoolean released`) so calling `release(conn)` twice never inflates pool capacity or hands the same socket to 2 threads simultaneously!
    2. **Validate on Borrow/Return:** Check `conn.isValid()` *outside* the pool lock before handing it out (if dead, discard and decrement count so a new one can be created!).
    3. **Leak Detection:** Record borrow timestamp + stack trace (in debug/sampling mode) so connections held > 30s emit leak alerts!

---

### Question 5: Catching Subtle Concurrency Bugs With Automated Tools
**Prompt (Atlassian / Go / Java):** *Unit tests pass 100/100 times locally, yet the service corrupts state in production twice a week. Why do naive concurrency tests miss races, and how do you catch them systematically?*

- **Model L5 Walkthrough:**
  1. **Why naive tests pass:** Without a synchronization barrier (`CountDownLatch` / `CyclicBarrier`), Thread 1 often finishes its tiny critical section before Thread 2 even boots up!
  2. **Proactive Detection Tooling:**
     - **Go:** Always run `go test -race ./...` (ThreadSanitizer detects unsynchronized memory accesses deterministically even when values happen not to corrupt!).
     - **Java:** Use **JCStress** (OpenJDK concurrency stress harness testing memory-model reorderings) + `CountDownLatch` starting-gun tests with conservation invariants + **Loom / Virtual Thread pinning checks** (`-Djdk.tracePinnedThreads=full`).
     - **Rust:** Ownership/borrow checker + `Send`/`Sync` eliminates data races at compile time!

---

### Chapter 12 Quick-Reference Checklist
- [ ] Do I always check `ConcurrentHashMap` usage for check-then-act races and replace them with `compute()` / `merge()`?
- [ ] Do I snapshot listeners/callbacks and invoke them **outside** the lock?
- [ ] Do I use canonical lock ordering whenever acquiring 2+ dynamic entity locks?
- [ ] Do I return defensive copies / immutable records so internal state can't leak outside synchronization boundaries?
- [ ] Do I test concurrency using `CountDownLatch` starting guns and invariant assertions (and `go test -race`)?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Concurrency Ladder (Pick Highest Rung!):** Immutability → Lock-Free Atomics / CAS (`ConcurrentHashMap.compute`) → Fine-Grained / Striped Locks → `ReadWriteLock` / `StampedLock` → Coarse Mutex (last resort).
- **4 Silent Killers:** TOCTOU check-then-act outside locks, Lock-Order Deadlocks (fix: **sort lock keys globally**!), Holding Locks Across Network I/O, and Unbounded Slow-Subscriber Queues!
- **Request Coalescing (`Singleflight`):** Collapse 5,000 concurrent misses for the same key into 1 in-flight future (cleanly propagate errors and evict failed futures!).
- **Proving Thread Safety:** Write **conservation-invariant stress tests** (100 threads × 10K transfers → total system balance unchanged!) and run Go `-race` / Java `jcstress`.
