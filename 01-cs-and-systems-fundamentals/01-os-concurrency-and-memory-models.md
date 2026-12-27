# Chapter 1: Operating Systems, Concurrency & Memory Models

> *"Every distributed systems bug you've ever seen is just a concurrency bug with worse latency. If you don't understand threads, memory visibility, and the OS kernel on one machine, you are guessing on a thousand."*

---

> **30-Second Real-World Hook:** At peak checkout traffic, a lock-free Java metrics service suddenly dropped from 2M ops/sec to 90K ops/sec despite zero locks and 100% CPU. The culprit? Two `AtomicLong` counters sat adjacent in memory on the **exact same 64-byte CPU cache line**, causing L1 MESI invalidation ping-pong across cores (**False Sharing**). Padding them with `LongAdder`/`@Contended` recovered 20× throughput overnight.

## 1. The Interview Signal

Why do Google, Microsoft, Atlassian, and Meta probe OS and concurrency fundamentals even for backend/cloud Senior roles? Because **high-scale systems die at the OS boundary**: thread-pool exhaustion, lock contention, false sharing across CPU cores, memory visibility races, page-cache thrashing, and `epoll` saturation.

| Topic | Mid-Level Answer (L4) | **Senior Strong-Hire Answer (L5)** |
| :--- | :--- | :--- |
| **Threads vs. Processes** | "Threads share memory; processes don't. Threads are lighter." | Explains *why* process switching is expensive (page table switch → **TLB flush** + L1/L2 cache cold start), compares OS threads (1–2 MB stack, kernel scheduler) vs. user-space green threads (Go goroutines / JVM virtual threads, KB stacks, M:N scheduling). |
| **Locks & Visibility** | "Use `synchronized` or a mutex so two threads don't modify data at once." | Distinguishes **mutual exclusion (atomicity)** from **memory visibility (happens-before)** and **instruction reordering**. Knows when to move from coarse locks → lock striping → `ReadWriteLock` → lock-free CAS (`AtomicLong` / `LongAdder`). |
| **High-Concurrency I/O** | "Use async or Node.js because threads are slow." | Explains the **C10K problem**, kernel socket buffers, why `select`/`poll` are $O(N)$ vs. Linux `epoll` ($O(1)$ readiness events), and why blocking CPU work inside an event loop stalls every connection on that core. |
| **Disk & Zero-Copy** | "RAM is faster than disk, so keep everything in Redis." | Explains **OS Page Cache**, sequential vs. random disk I/O, and how `sendfile()` eliminates 2 unnecessary CPU copies and 2 context switches between kernel space and user space. |

---

## 2. Core Mechanics & Mental Models

### 2.1 Processes, OS Threads, and User-Space Schedulers (M:N)

When you run a program, the OS gives it a **Process** — an isolated virtual address space (code, heap, file descriptor table, virtual memory page table). Inside that process live one or more **OS Threads**, which share the heap and file descriptors, but each owns its own **program counter, CPU registers, and call stack** (typically 1–8 MB reserved virtual memory).

```
┌──────────────────────────────────────────────────────────────────────┐
│                          PROCESS (PID 4210)                          │
│  ┌──────────────────────────┐    ┌────────────────────────────────┐  │
│  │  Shared Heap & Globals   │    │  File Descriptors / Sockets    │  │
│  │  (Objects, Caches, Maps) │    │  (FD 0,1,2, Socket FDs...)     │  │
│  └──────────────────────────┘    └────────────────────────────────┘  │
│                                                                      │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐             │
│  │  OS Thread 1 │   │  OS Thread 2 │   │  OS Thread 3 │             │
│  │  Stack (1MB) │   │  Stack (1MB) │   │  Stack (1MB) │             │
│  │  Registers/PC│   │  Registers/PC│   │  Registers/PC│             │
│  └──────────────┘   └──────────────┘   └──────────────┘             │
└──────────────────────────────────────────────────────────────────────┘
```

#### Why Context Switching Actually Hurts
The direct CPU cost of saving/restoring registers during a thread context switch is small (~1–3 µs). The **real killer is the indirect cost (10–100+ µs)**:
1. **L1/L2 CPU Cache Pollution:** The newly scheduled thread evicts the previous thread's hot working set from the core's private L1 (32–64 KB) and L2 (256 KB–1 MB) caches.
2. **TLB (Translation Lookaside Buffer) Flush:** On a *process* switch (without PCID optimization), virtual-to-physical address translations cached in the MMU's TLB are invalidated, causing expensive page-table walks.
3. **Kernel Mode Crossing:** Every OS thread block/wakeup crosses from user space (Ring 3) to kernel space (Ring 0) via a syscall (`futex`).

#### M:N Scheduling: Go Goroutines & Java 21 Virtual Threads
If your server handles 100,000 concurrent HTTP requests, spawning 100,000 OS threads requires ~100 GB of stack address space and causes catastrophic OS scheduler thrashing.

Modern runtimes solve this with **M:N user-space scheduling** — multiplexing $M$ lightweight user-space tasks onto $N$ OS threads (where $N \approx \text{CPU cores}$):
- **Go's G-M-P Scheduler:** `G` (Goroutine, starts with a **2 KB** growable stack) runs on `P` (Logical Processor with a local run queue, count = `GOMAXPROCS`), executed by `M` (OS Machine Thread). When a goroutine blocks on network I/O, the Go runtime parks `G` on the netpoller (`epoll`/`kqueue`) in **~200 nanoseconds** — no OS thread blocks, no kernel context switch!
- **Java 21+ Virtual Threads (Project Loom):** Lightweight threads mounted onto a `ForkJoinPool` of carrier OS threads. Blocking I/O unmounts the virtual thread (copying its stack chunk to the heap) and frees the carrier thread. **Senior Catch:** Watch out for *pinning* (in older JDK 21–23, holding a `synchronized` monitor during blocking I/O pinned the carrier OS thread; fixed in JDK 24 via JEP 491, or avoided using `ReentrantLock`).

---

### 2.2 Virtual Memory, OS Page Cache & Zero-Copy

Applications never touch physical RAM addresses directly. The CPU's **MMU (Memory Management Unit)** translates virtual pages (typically **4 KB**) into physical frames using page tables, accelerated by the **TLB**.

#### The OS Page Cache (Your Secret Weapon)
Linux aggressively uses free physical RAM as the **Page Cache** to buffer disk reads and writes:
- When you call `write()` to a file (without `O_DIRECT` or `fsync`), the kernel copies bytes into RAM (dirty page) and returns immediately in microseconds. The kernel flushes dirty pages asynchronously in the background.
- **Durability Implication:** If power fails before `fsync()`, those writes vanish! This is why databases (PostgreSQL, RocksDB) must call `fsync()` on their **Write-Ahead Log (WAL)** before acknowledging a `COMMIT`.

#### Standard I/O vs. Zero-Copy (`sendfile`)
Consider a web server or message broker (like **Kafka**) sending a 1 MB file from disk to a network socket.

**Traditional `read()` + `write()` (4 context switches, 4 data copies — 2 by CPU!):**
```
Disk ──(DMA)──► Kernel Page Cache ──(CPU copy)──► User Buffer
                                                       │
NIC  ◄──(DMA)── Kernel Socket Buf ◄──(CPU copy)────────┘
```

**Zero-Copy `sendfile()` (2 context switches, 0 CPU copies!):**
```
Disk ──(DMA)──► Kernel Page Cache ──(SG-DMA descriptor)──► NIC
                   (User space never touches the payload bytes!)
```

> **Interview Gold:** This is *literally* why Kafka writes straight to sequential disk log segments and relies on the OS Page Cache + `sendfile()` rather than maintaining an in-JVM object cache (which would trigger massive JVM Garbage Collection pauses and double memory usage).

---

### 2.3 CPU Caches, False Sharing & Memory Models

On a modern multi-core CPU, memory is **not** a single flat array that all cores see instantaneously.

```
   ┌──────────────┐               ┌──────────────┐
   │    Core 0    │               │    Core 1    │
   │  Store Buf   │               │  Store Buf   │
   │  L1 (32 KB)  │               │  L1 (32 KB)  │
   │  L2 (512 KB) │               │  L2 (512 KB) │
   └──────┬───────┘               └──────┬───────┘
          └──────────────┬───────────────┘
                 ┌───────▼────────┐
                 │  Shared L3     │  (Cache Coherency via MESI protocol)
                 │  (16 - 64 MB)  │  Transfer unit = 64-byte Cache Line
                 └───────┬────────┘
                 ┌───────▼────────┐
                 │   Main RAM     │  (~100 ns vs ~1 ns for L1!)
                 └────────────────┘
```

#### Two Hardware Realities That Break Naive Concurrency Code

1. **False Sharing (The Silent Performance Killer):**
   CPUs fetch and invalidate memory in **64-byte cache lines**, not individual bytes. Suppose Thread A on Core 0 increments `counterA` (8 bytes) and Thread B on Core 1 increments `counterB` (8 bytes), and they sit adjacent in memory on the **same 64-byte cache line**.
   Even though the threads touch *completely independent variables*, every write by Core 0 invalidates Core 1's entire cache line (MESI coherency traffic), turning an L1 hit (~1 ns) into an inter-core cache miss (~40–80 ns) — a **10x–50x slowdown** with zero locks!
   - **Fix:** Pad hot independent counters to 64-byte boundaries (e.g., Java's `@Contended` used inside `LongAdder` and `ConcurrentHashMap`, or explicit `[8]uint64` padding in Go).

2. **Visibility & Reordering (Why You Need Memory Models):**
   Both the **compiler** and the **CPU** reorder instructions (and buffer writes in per-core Store Buffers) for performance as long as *single-threaded* semantics stay unchanged.
   Look at this classic bug:
   ```java
   // Shared state (NOT volatile!)
   boolean ready = false;
   int payload = 0;

   // Thread 1 (Writer)          // Thread 2 (Reader)
   payload = 42;                 while (!ready) { /* spin */ }
   ready = true;                 System.out.println(payload); // Can hang FOREVER or print 0!
   ```
   Two bugs happen here:
   - **Visibility:** Thread 2 may hoist `ready` into a CPU register and spin forever because nothing establishes a **happens-before** edge.
   - **Reordering:** Thread 1's CPU/compiler can execute `ready = true` *before* `payload = 42`, causing Thread 2 to print `0`!

   **The Memory Model Contract (JMM / Go Memory Model / C++11):**
   A **happens-before** relationship guarantees that all memory writes before action A are visible to all reads after action B, and prevents unsafe reordering across the barrier. You create happens-before edges via:
   - Lock release → subsequent lock acquire on the same mutex
   - Write to a `volatile` / atomic (`release`) → subsequent read of that `volatile` / atomic (`acquire`)
   - Channel send → corresponding channel receive (in Go)
   - Thread start / thread join

---

### 2.4 Synchronization Primitives & Lock-Free CAS

Choosing the wrong primitive is a classic Senior red flag. Know the exact mechanics:

| Primitive | How It Works | Best Use Case | Sharp Edge / Trap |
| :--- | :--- | :--- | :--- |
| **Mutex / `ReentrantLock`** | Sleeps waiting threads via OS `futex` (after brief adaptive spin). | General critical sections, I/O or medium hold times. | High contention causes thread parking/wakeups; coarse locking kills throughput. |
| **Spinlock** | Busy-loops on an atomic flag without sleeping. | Ultra-short kernel critical sections (< 1 µs) where sleeping costs more than spinning. | **Disaster in user space** if the lock holder is preempted by the OS scheduler — waiters burn 100% CPU waiting for a descheduled thread! |
| **Read-Write Lock (`RWLock`)** | Allows $N$ concurrent readers OR 1 exclusive writer. | Read-heavy (>90% reads), non-trivial read critical sections. | Under high read traffic, **writer starvation** occurs unless fair queueing is enabled; RWLock itself has higher atomic overhead than a simple mutex for tiny reads. |
| **Semaphore** | Atomic counter allowing up to $K$ concurrent holders. | Rate/concurrency limiting (e.g., max 50 concurrent DB connections). | No ownership concept — any thread can `release()`, making misuse harder to debug than a mutex. |
| **Condition Variable** | Atomically releases a mutex and sleeps until signaled (`signal`/`broadcast`). | Producer-consumer queues, waiting for a state predicate. | **Always wait in a `while` loop, NEVER `if`!** (Spurious wakeups + another thread stealing the condition before you reacquire the lock.) |
| **CAS (Compare-And-Swap)** | Hardware atomic instruction (`LOCK CMPXCHG` on x86): *"If `*addr == expected`, set `*addr = new`, return true."* | Lock-free counters, stacks, non-blocking state transitions. | **High-contention retry storms** (use `LongAdder` striped cells instead!) and the **ABA problem**. |

#### The ABA Problem in Lock-Free Structures
In a lock-free linked list/stack using CAS:
1. Thread 1 reads head pointer `A` (pointing to `B`), prepares `CAS(&head, A, B)`, and gets preempted.
2. Thread 2 pops `A`, pops `B`, frees `B`, and pushes a recycled node at the *same memory address* `A` (now pointing to `C`).
3. Thread 1 resumes, executes `CAS(&head, A, B)` — it **succeeds** because head is `A` again, corrupting the stack by pointing head to freed node `B`!
- **Fixes:** Tagged pointers (version counter packed with pointer via Double-Word CAS), Hazard Pointers, or Garbage Collection (Java/Go prevent premature address reuse of live references, though logical ABA can still happen with pooled objects!).

---

### 2.5 Deadlocks, Livelocks & Priority Inversion

#### The 4 Coffman Conditions for Deadlock (ALL 4 must hold simultaneously)
1. **Mutual Exclusion:** Resource cannot be shared.
2. **Hold and Wait:** Thread holds Lock A while waiting for Lock B.
3. **No Preemption:** Locks cannot be forcibly revoked.
4. **Circular Wait:** T1 holds A waits for B; T2 holds B waits for A.

**Practical Production Fixes (Break Condition #4 or #2):**
- **Global Lock Ordering (Gold Standard):** Always acquire locks in a deterministic canonical order — e.g., when transferring money between accounts `from` and `to`, lock `min(from.id, to.id)` first, then `max(from.id, to.id)`. (Handle equal IDs cleanly!)
- **Timed `tryLock()` with Randomized Backoff:** Prevents indefinite waits and avoids **livelock** (where two threads endlessly back off and retry in lockstep).

#### Priority Inversion
A low-priority thread holds Mutex M; a high-priority thread blocks waiting on M; medium-priority threads preempt the low-priority thread indefinitely, starving the high-priority thread (famously rebooted the Mars Pathfinder!).
- **Fix:** **Priority Inheritance** — temporarily boost the lock holder's priority to match the highest-priority waiter.

---

### 2.6 I/O Models & Linux `epoll` (Solving the C10M Problem)

How does a single Nginx or Envoy worker thread juggle 100,000 open TCP connections?

```mermaid
flowchart LR
    C1["Socket FD 101<br/>(Idle)"] --> K["Linux Kernel<br/>epoll Instance<br/>(Red-Black Tree of FDs)"]
    C2["Socket FD 102<br/>(Data Arrived!)"] --> K
    C3["Socket FD 103..100k<br/>(Idle)"] --> K
    K -- "NIC Interrupt → Callback appends<br/>ONLY ready FDs to Ready List" --> R["Ready List<br/>[FD 102]"]
    R -- "epoll_wait() returns in O(ready)" --> Loop["Single Event Loop Thread<br/>(Non-blocking read/write)"]
```

- **`select` / `poll` ($O(N)$ per call):** On every call, you copy the entire array of 100,000 FDs into the kernel, and the kernel linearly scans all 100,000 sockets to see which ones have data.
- **`epoll` ($O(\text{ready})$ per call):** You register FDs once (`epoll_ctl`) into a kernel Red-Black tree. When packets arrive at the NIC, a kernel callback adds *only the ready FD* to an $O(1)$ linked list. `epoll_wait()` returns only active sockets!
- **Edge-Triggered (`EPOLLET`) vs. Level-Triggered (`EPOLLLT`):**
  - *Level-Triggered (default):* Keeps notifying you as long as unread bytes remain in the kernel buffer (safer, slightly more syscalls).
  - *Edge-Triggered:* Notifies *once* on state transition (empty → readable). You **must** drain the non-blocking socket in a loop until `EAGAIN`/`EWOULDBLOCK` — otherwise remaining bytes sit unread forever!
- **The Next Frontier (`io_uring`):** Eliminates syscalls on the hot path altogether via shared kernel/user-space lock-free ring buffers (Submission Queue + Completion Queue) — supports true async **disk** I/O as well as network I/O (note: `epoll` always reports regular disk files as immediately ready!).

---

## 3. Worked Production Examples & Code

### Example 1: Production-Grade Bounded Blocking Queue (Java)

A classic Atlassian/Microsoft/Google concurrency prompt. Notice every Senior detail: **explicit lock + two separate conditions** (`notEmpty` and `notFull` so producers only wake consumers, avoiding thundering herds), **`while` loops for spurious wakeups**, **`try/finally` unlock**, and **`InterruptedException` propagation**.

```java
import java.util.concurrent.locks.Condition;
import java.util.concurrent.locks.ReentrantLock;

public final class BoundedBlockingQueue<T> {
    private final Object[] items;
    private final ReentrantLock lock;
    private final Condition notEmpty;
    private final Condition notFull;

    private int head = 0;  // Next index to dequeue
    private int tail = 0;  // Next index to enqueue
    private int count = 0;

    public BoundedBlockingQueue(int capacity, boolean fair) {
        if (capacity <= 0) {
            throw new IllegalArgumentException("Capacity must be > 0");
        }
        this.items = new Object[capacity];
        // Fairness prevents starvation at ~10-30% throughput cost under contention
        this.lock = new ReentrantLock(fair);
        this.notEmpty = lock.newCondition();
        this.notFull = lock.newCondition();
    }

    public void enqueue(T item) throws InterruptedException {
        if (item == null) throw new NullPointerException("Null items disallowed");
        lock.lockInterruptibly();
        try {
            // CRITICAL: 'while', never 'if' — guards against spurious wakeups
            // and another producer sneaking in before we reacquire 'lock'.
            while (count == items.length) {
                notFull.await();
            }
            items[tail] = item;
            tail = (tail + 1) % items.length;
            count++;
            notEmpty.signal(); // Wake one waiting consumer (not signalAll!)
        } finally {
            lock.unlock();
        }
    }

    @SuppressWarnings("unchecked")
    public T dequeue() throws InterruptedException {
        lock.lockInterruptibly();
        try {
            while (count == 0) {
                notEmpty.await();
            }
            T item = (T) items[head];
            items[head] = null; // Prevent memory leak (allow GC of dequeued reference!)
            head = (head + 1) % items.length;
            count--;
            notFull.signal(); // Wake one waiting producer
            return item;
        } finally {
            lock.unlock();
        }
    }

    public int size() {
        lock.lock();
        try {
            return count;
        } finally {
            lock.unlock();
        }
    }
}
```

> **Senior Details Interviewers Love Spotting Here:**
> 1. `items[head] = null;` — without nulling out the slot, the ring buffer retains stale object references and causes subtle **memory leaks**.
> 2. Two `Condition` variables (`notFull`, `notEmpty`) instead of Java's `Object.wait()/notifyAll()`. Using `notify()` on a single monitor can cause **deadlock** if a producer accidentally wakes another producer instead of a consumer!
> 3. `lockInterruptibly()` allows graceful shutdown if a worker thread is cancelled while blocked.

---

### Example 2: Bounded Worker Pool With Backpressure & Clean Cancellation (Go)

In Go interviews, spawning `go handle(req)` unboundedly is an immediate L4 red flag (OOM under traffic spikes + goroutine leaks on timeout). Here is the idiomatic Senior pattern:

```go
package workerpool

import (
	"context"
	"errors"
	"sync"
)

var ErrPoolClosed = errors.New("worker pool is closed")

type Task func(ctx context.Context) error

type Pool struct {
	tasks   chan Task
	wg      sync.WaitGroup
	cancel  context.CancelFunc
	mu      sync.RWMutex
	closed  bool
}

func New(parentCtx context.Context, workers, queueSize int) *Pool {
	ctx, cancel := context.WithCancel(parentCtx)
	p := &Pool{
		tasks:  make(chan Task, queueSize),
		cancel: cancel,
	}

	p.wg.Add(workers)
	for i := 0; i < workers; i++ {
		go func() {
			defer p.wg.Done()
			for {
				select {
				case <-ctx.Done():
					return
				case task, ok := <-p.tasks:
					if !ok {
						return
					}
					// Isolate panics so one bad task doesn't kill the worker
					func() {
						defer func() { _ = recover() }()
						_ = task(ctx)
					}()
				}
			}
		}()
	}
	return p
}

// Submit applies backpressure if queue is full, and respects caller timeout.
func (p *Pool) Submit(ctx context.Context, t Task) error {
	p.mu.RLock()
	defer p.mu.RUnlock()
	if p.closed {
		return ErrPoolClosed
	}
	select {
	case p.tasks <- t:
		return nil
	case <-ctx.Done():
		return ctx.Err() // Caller timed out — prevents goroutine leak!
	}
}

// Shutdown drains queued tasks gracefully, then waits for all workers to exit.
func (p *Pool) Shutdown() {
	p.mu.Lock()
	if !p.closed {
		p.closed = true
		close(p.tasks) // Safe because all Submit() calls hold RLock!
	}
	p.mu.Unlock()
	p.wg.Wait()
	p.cancel()
}
```

> **Why the `RWMutex` around `Submit` and `Shutdown`?** In Go, sending on a closed channel **panics**. Holding `RLock` during `Submit` and exclusive `Lock` during `close(p.tasks)` guarantees a race-free shutdown — though note a subtle curveball: if the queue is full and `Submit` blocks while holding `RLock`, `Shutdown` will wait until either a worker drains a slot or `Submit`'s `ctx` expires. Discussing that exact edge case in an interview is pure L5 gold!

---

## 4. The Gauntlet (Tier-1 Interview Questions)

### Question 1: The 100% CPU / Low-Throughput Mystery
**Prompt:** *A Java/Go backend service handles 10,000 RPS smoothly on a 16-core machine with 32 threads. Someone bumps the thread pool to 2,000 threads expecting higher throughput. Instead, CPU pegs at 100%, throughput drops by 60%, and p99 latency spikes 10x. What is happening?*

- **What the Interviewer Is Probing:** Do you understand scheduler thrashing, lock convoying, CPU cache locality, and GC pressure?
- **Model L5 Walkthrough:**
  1. **OS Scheduler Thrashing & Cache Eviction:** With 2,000 runnable threads on 16 cores, each thread runs for a brief timeslice before being preempted. L1/L2 caches stay perpetually cold; cores spend massive cycles in kernel scheduling + cache misses instead of useful work.
  2. **Lock Contention & Lock Convoying:** Any shared lock (connection pool, metrics counter, allocator) now has hundreds of waiters spinning/sleeping via `futex`. Worse, if a thread is preempted *while holding a lock*, every waiter stalls behind it.
  3. **Memory & GC Pressure:** 2,000 threads × ~1–2 MB stack = 2–4 GB RAM wasted on stacks alone, plus 2,000 live stack roots for the Garbage Collector to scan during safepoints.
  4. **How to Diagnose on Linux:** Run `vmstat 1` (watch `cs` context switches/sec and `r` run queue length), `pidstat -w 1` (voluntary vs. involuntary context switches), and a **CPU Flamegraph (`perf` / `async-profiler`)** + **Lock Contention Profile**.
  5. **The Fix:** Size CPU-bound pools to `~N_cores` (or `N_cores + 1`). For I/O-bound workloads, use Little's Law ($L = \lambda W$) or switch to non-blocking async I/O / Virtual Threads / goroutines with bounded concurrency semaphores.
- **Red Flags:** Blaming "Java is slow" or blindly saying "add more servers" without checking run-queue length and lock contention.

---

### Question 2: Implement a Writer-Preferring Read-Write Lock
**Prompt:** *Multiple reader threads and writer threads share a config map. Design a Read-Write lock that allows concurrent reads, exclusive writes, and prevents writer starvation.*

- **Clarifying Questions:** Should it be reentrant? Should it support lock downgrading (write → read)?
- **Model L5 Walkthrough (Core State Machine):**
  Track 3 integers under a single internal mutex + condition variable:
  - `activeReaders` (currently reading)
  - `activeWriter` (boolean: 0 or 1)
  - `waitingWriters` (writers waiting to acquire)

  **Invariants:**
  - `acquireRead()`: Wait `while (activeWriter || waitingWriters > 0)`. Then `activeReaders++`. *(Checking `waitingWriters > 0` stops new readers from jumping ahead of a queued writer!)*
  - `releaseRead()`: `activeReaders--`. If `activeReaders == 0`, `broadcast()` (or signal writer condition).
  - `acquireWrite()`: `waitingWriters++`. Wait `while (activeWriter || activeReaders > 0)`. Then `waitingWriters--`, `activeWriter = true`.
  - `releaseWrite()`: `activeWriter = false`, `broadcast()` (wakes waiting writers and readers).
- **Interviewer Curveball:** *"Wait — if writers arrive continuously, doesn't this starve readers now?"*
  - **L5 Answer:** "Yes! Strict writer-preference flips the starvation risk onto readers. To make it **strictly fair (FIFO)** for both, use an explicit FIFO wait queue (like Java's `AbstractQueuedSynchronizer` in `ReentrantReadWriteLock(true)`), where consecutive queued readers are batched together, but a reader behind a queued writer must wait."
- **Red Flags:** Forgetting `waitingWriters--` if a thread is interrupted while waiting (leaves the lock permanently deadlocked for future readers!). Always decrement in a `finally` block or catch-and-rethrow.

---

### Question 3: `volatile` vs. `AtomicInteger` vs. `synchronized` — And Double-Checked Locking
**Prompt:** *Why doesn't `volatile int count; count++;` work safely across threads? And why does Double-Checked Locking break in Java without `volatile`?*

- **Model L5 Walkthrough:**
  1. **`count++` is NOT atomic** — it compiles to 3 operations: `LOAD count` → `ADD 1` → `STORE count`. `volatile` guarantees **visibility** and **ordering**, NOT compound atomicity. Two threads both read `5`, compute `6`, and overwrite each other (lost update).
  2. **`AtomicInteger.incrementAndGet()`** uses hardware **CAS** (`LOCK XADD` / `CMPXCHG`) — both atomic and provides memory barrier visibility, without OS-level lock blocking.
  3. **Double-Checked Locking Bug:**
     ```java
     if (instance == null) {
         synchronized (Singleton.class) {
             if (instance == null) {
                 instance = new Singleton(); // <-- 3 steps: (1) allocate, (2) construct, (3) assign!
             }
         }
     }
     ```
     Without `volatile` on `instance`, the JVM/CPU can reorder steps (2) and (3): assign the reference *before* the constructor finishes! A second thread sees `instance != null` at the outer `if` and reads a **half-constructed object** with zeroed fields. Marking `instance` as `volatile` inserts a store-store/load-load memory barrier preventing publication before construction finishes.
- **Interviewer Curveball:** *"Under 64 threads doing 100M increments/sec, even `AtomicLong` becomes a bottleneck. Why, and what replaces it?"*
  - **L5 Answer:** Every `AtomicLong` CAS writes to the **same single 64-byte cache line**, causing massive MESI cache-line bouncing across all 64 cores and CAS retry loops. Replace it with **`LongAdder`** (striped cell array padded with `@Contended` so each core increments its own cache line independently; `sum()` aggregates cells on read).

---

### Question 4: Why Is Sequential Disk I/O Sometimes Faster Than Random RAM Access?
**Prompt:** *A teammate says "Kafka writes every message to disk, so it can never match Redis's throughput." Push back using OS mechanics.*

- **Model L5 Walkthrough:**
  1. **Hardware Prefetching & Sequentiality:** Modern SSDs/NVMe drives (and even HDDs) deliver GB/s on sequential append-only writes/reads because the OS read-ahead prefetcher streams contiguous blocks before the app even requests them. Random pointer-chasing in RAM incurs CPU cache misses (~100 ns each) and TLB misses.
  2. **OS Page Cache:** Kafka doesn't read from raw disk on hot consumers — consumers tailing the log read straight from the **kernel Page Cache** in RAM at memory speed.
  3. **Zero-Copy (`sendfile`):** Data moves from Page Cache → NIC via DMA without touching user-space memory or triggering JVM GC.
  4. **Nuance (Trade-off):** Redis still wins massively on **random point lookups and sub-millisecond single-key mutations** (e.g., `GET user:42`). Kafka wins on **high-throughput append-only streaming** because its access pattern aligns 100% with the OS and disk hardware.

---

### Question 5: Thread-Per-Connection vs. Event Loop (`epoll`) vs. Goroutines
**Prompt:** *You are designing a high-throughput API gateway proxy handling 200,000 concurrent HTTP/2 connections. Which concurrency model do you pick and why?*

- **Model L5 Walkthrough:**
  - **Thread-per-connection (Classic blocking):** Fails immediately at 200K connections (~200 GB stack memory + scheduler collapse).
  - **Thread-per-core Event Loop (`epoll` — Envoy / Nginx / Netty):** Pin 1 event-loop thread per CPU core (16 threads on 16 cores), `SO_REUSEPORT` to shard incoming connections across cores with zero cross-core lock contention. **Best choice for an ultra-low-latency proxy** because memory footprint per connection is just a few KB and CPU cache affinity stays pristine.
    - *Sharp Edge:* One blocking syscall (DNS lookup, synchronous disk log, heavy regex/crypto) on an event-loop thread freezes *all* ~12,500 connections assigned to that core. Offload CPU/blocking work to a separate worker pool!
  - **M:N Green Threads (Go goroutines / Java Virtual Threads):** Also scales easily to 200K connections (~400 MB–1 GB for stacks) with much simpler sequential code than callback/async-await state machines — ideal for business-logic microservices; slightly higher tail latency (GC pauses + scheduler overhead) than C++/Rust thread-per-core `epoll` proxies like Envoy.

---

### Chapter 1 Quick-Reference Checklist
- [ ] Can I explain why context switches hurt beyond saving registers? *(L1/L2 cache cold start + TLB flush)*
- [ ] Do I know why `while` (not `if`) is mandatory with condition variables? *(Spurious wakeups + race on lock reacquisition)*
- [ ] Can I explain false sharing and how `LongAdder` / `@Contended` fixes it? *(64-byte cache line invalidation)*
- [ ] Can I explain how `epoll` + Page Cache + `sendfile()` achieve C10M / zero-copy throughput?
- [ ] Do I always check for lock ordering (deadlock), visibility (`happens-before`), and bounded queues (backpressure)?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Memory Hierarchy:** L1 ≈ `1 ns`, L2 ≈ `4 ns`, RAM ≈ `100 ns`, NVMe ≈ `100 µs`. Avoid pointer chasing; pad hot concurrent counters to **64 bytes** (`LongAdder`/`@Contended`).
- **Concurrency Invariants:** Always guard condition variables in a **`while` loop** (spurious wakeups!); prevent deadlocks via **strict global lock ordering**; avoid holding locks across I/O.
- **C10M & Zero-Copy:** Linux `epoll` (O(ready) event loop) + **OS Page Cache** + `sendfile()` (DMA directly from page cache to NIC, skipping user-space copies) power Kafka & NGINX.
- **Bounded Backpressure:** Unbounded thread pools & queues cause OOM — always bound queues and reject/shed load explicitly!
