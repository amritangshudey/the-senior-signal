# Chapter 13: Worked Senior LLD Blueprints

> *"Studying abstract patterns is like reading a swimming manual on dry land. Here are five complete, production-grade Low-Level Designs — the exact blueprints tested at Atlassian, Microsoft, Amazon, Stripe, and 2026 AI-first engineering teams."*

---

> **30-Second Real-World Hook:** Every major Tier-1 machine-coding prompt — Rate Limiter, Delayed Task Scheduler, Feature Flag Engine, Double-Entry Ledger, and the 2026 AI Agent Tool-Gateway — tests the exact same Senior craft: crisp invariants, atomic state transitions, zero clock flakiness, and clean extensibility under Minute-35 curveballs.

## 1. How to Study These 5 Blueprints

Every blueprint below is structured exactly the way you should present it on a whiteboard or live CoderPad/IDE in a **45–60 minute Senior round**:
1. **Requirements & Axes of Change** (3 minutes)
2. **Clean Architecture & Interface Diagram** (5 minutes)
3. **Thread-Safe, Extensible Production Code** (Java & Go)
4. **Live Minute-35 Curveballs** (the exact twists interviewers throw once v1 compiles!)

---

## Blueprint 1: Pluggable Thread-Safe Rate Limiter SDK (Atlassian / Stripe #1 Classic)

### Requirements & Change Axes
- Allow or reject requests per `clientKey` (user ID, API key, IP) returning a rich `RateLimitDecision(allowed, remaining, retryAfterMs)` (needed for `X-RateLimit-Remaining` and `Retry-After` headers!).
- **Axis of Change #1:** Support multiple algorithms (**Token Bucket** for controlled bursts, **Sliding Window Log** for strict accuracy, **Fixed Window** for low memory) configurable **per route/tier**!
- **Axis of Change #2:** Thread-safe under high concurrency, **zero memory leak** from expired inactive keys, and **100% deterministic unit tests** via injected `Clock`.

```mermaid
classDiagram
    class RateLimiterService {
        -Clock clock
        -ConcurrentHashMap~String, RateLimitBucket~ buckets
        -PolicyRegistry policies
        +allow(clientId, route) RateLimitDecision
    }
    class RateLimitBucket {
        <<interface>>
        +tryConsume(nowMs, permits) RateLimitDecision
    }
    class TokenBucket {
        -double tokens
        -long lastRefillMs
        +tryConsume(nowMs, permits) RateLimitDecision
    }
    class SlidingWindowLogBucket {
        -Deque~Long~ timestamps
        +tryConsume(nowMs, permits) RateLimitDecision
    }
    RateLimiterService --> RateLimitBucket : per-key atomic compute
    RateLimitBucket <|.. TokenBucket
    RateLimitBucket <|.. SlidingWindowLogBucket
```

### Core Implementation (Java — Clean, Atomic, Zero Clock Flakiness)

```java
import java.time.Clock;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

public final class RateLimiterSdk {

    public record Decision(boolean allowed, long remaining, long retryAfterMs) {}

    public enum Algorithm { TOKEN_BUCKET, SLIDING_WINDOW_LOG }

    public record Policy(Algorithm algorithm, long capacity, double refillPerSec, long windowMs) {}

    // Strategy interface: implementations are NOT individually locked;
    // concurrency is serialized per-key via ConcurrentHashMap.compute()!
    interface Bucket {
        Decision tryConsume(long nowMs, long permits);
    }

    static final class TokenBucket implements Bucket {
        private final long capacity;
        private final double refillPerMs;
        private double tokens;
        private long lastRefillMs;

        TokenBucket(long capacity, double refillPerSec, long nowMs) {
            this.capacity = capacity;
            this.refillPerMs = refillPerSec / 1000.0;
            this.tokens = capacity;
            this.lastRefillMs = nowMs;
        }

        @Override
        public Decision tryConsume(long nowMs, long permits) {
            // Monotonic guard against minor wall-clock backwards jitter
            long elapsed = Math.max(0, nowMs - lastRefillMs);
            tokens = Math.min(capacity, tokens + elapsed * refillPerMs);
            lastRefillMs = Math.max(lastRefillMs, nowMs);

            if (tokens >= permits) {
                tokens -= permits;
                return new Decision(true, (long) Math.floor(tokens), 0L);
            }
            double deficit = permits - tokens;
            long retryMs = (long) Math.ceil(deficit / refillPerMs);
            return new Decision(false, (long) Math.floor(tokens), retryMs);
        }
    }

    static final class SlidingWindowLogBucket implements Bucket {
        private final long maxRequests;
        private final long windowMs;
        private final Deque<Long> timestamps = new ArrayDeque<>();

        SlidingWindowLogBucket(long maxRequests, long windowMs) {
            this.maxRequests = maxRequests;
            this.windowMs = windowMs;
        }

        @Override
        public Decision tryConsume(long nowMs, long permits) {
            long cutoff = nowMs - windowMs;
            while (!timestamps.isEmpty() && timestamps.peekFirst() <= cutoff) {
                timestamps.pollFirst();
            }
            if (timestamps.size() + permits <= maxRequests) {
                for (int i = 0; i < permits; i++) timestamps.addLast(nowMs);
                return new Decision(true, maxRequests - timestamps.size(), 0L);
            }
            long oldest = timestamps.isEmpty() ? nowMs : timestamps.peekFirst();
            long retryMs = Math.max(1L, (oldest + windowMs) - nowMs);
            return new Decision(false, Math.max(0, maxRequests - timestamps.size()), retryMs);
        }
    }

    private final Clock clock;
    private final Map<String, Policy> routePolicies;
    private final ConcurrentHashMap<String, Bucket> buckets = new ConcurrentHashMap<>();

    public RateLimiterSdk(Clock clock, Map<String, Policy> routePolicies) {
        this.clock = clock;
        this.routePolicies = Map.copyOf(routePolicies);
    }

    public Decision allow(String clientId, String route, long permits) {
        if (permits <= 0) throw new IllegalArgumentException("permits must be > 0");
        Policy policy = routePolicies.get(route);
        if (policy == null) return new Decision(true, Long.MAX_VALUE, 0L); // Or fail-closed!

        String compositeKey = clientId + ":" + route;
        long now = clock.millis();
        Decision[] result = new Decision[1];

        // Atomic per-key execution: zero check-then-act race, zero global lock!
        buckets.compute(compositeKey, (k, existing) -> {
            Bucket bucket = (existing != null) ? existing : createBucket(policy, now);
            result[0] = bucket.tryConsume(now, permits);
            return bucket;
        });
        return result[0];
    }

    private Bucket createBucket(Policy p, long nowMs) {
        return switch (p.algorithm()) {
            case TOKEN_BUCKET -> new TokenBucket(p.capacity(), p.refillPerSec(), nowMs);
            case SLIDING_WINDOW_LOG -> new SlidingWindowLogBucket(p.capacity(), p.windowMs());
        };
    }
}
```

> **Minute-35 Curveball — Memory Leak From Millions of One-Off IPs:**
> An attacker rotates 10 million unique IPs → `buckets` grows unboundedly → OOM!
> **L5 Fix:** Back `buckets` with a bounded **TTL/LRU cache (Caffeine)** with `expireAfterAccess(window * 2)` so idle client buckets are automatically evicted! And note the **Atlassian Credit/Burst Extension**: our `permits` parameter already supports weighted endpoints (e.g., `/export` costs `10` permits while `/get` costs `1`, or **LLM token costs**!).

---

## Blueprint 2: Concurrent In-Memory Delayed Task Scheduler (Google / Microsoft / Uber)

### Requirements & Senior Signal
- `scheduleOnce(Runnable task, long delayMs)` and `scheduleFixedDelay(Runnable task, long initialDelayMs, long delayMs)`.
- **Zero busy-spinning** (don't poll every 10ms!) — sleep precisely until the next earliest task is due, and **wake up immediately** if a newly submitted task is due *earlier* than the current head!
- Execute tasks on a **separate worker thread pool** so a slow 5-second task NEVER blocks the dispatcher from firing other due tasks on time!

```java
import java.time.Clock;
import java.util.PriorityQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.locks.Condition;
import java.util.concurrent.locks.ReentrantLock;

public final class DelayedTaskScheduler {
    private static final class ScheduledTask implements Comparable<ScheduledTask> {
        final Runnable action;
        long nextRunMs;
        final long fixedDelayMs; // 0 for one-shot
        final AtomicBoolean cancelled = new AtomicBoolean(false);

        ScheduledTask(Runnable action, long nextRunMs, long fixedDelayMs) {
            this.action = action;
            this.nextRunMs = nextRunMs;
            this.fixedDelayMs = fixedDelayMs;
        }

        @Override
        public int compareTo(ScheduledTask o) {
            return Long.compare(this.nextRunMs, o.nextRunMs);
        }
    }

    private final Clock clock;
    private final PriorityQueue<ScheduledTask> pq = new PriorityQueue<>();
    private final ReentrantLock lock = new ReentrantLock();
    private final Condition earliestChanged = lock.newCondition();
    private final ExecutorService workers;
    private final Thread dispatcher;
    private volatile boolean shutdown = false;

    public DelayedTaskScheduler(Clock clock, int workerThreads) {
        this.clock = clock;
        this.workers = Executors.newFixedThreadPool(workerThreads);
        this.dispatcher = new Thread(this::dispatchLoop, "scheduler-dispatcher");
        this.dispatcher.start();
    }

    public Runnable scheduleOnce(Runnable action, long delayMs) {
        return enqueue(new ScheduledTask(action, clock.millis() + Math.max(0, delayMs), 0));
    }

    public Runnable scheduleFixedDelay(Runnable action, long initialDelayMs, long delayMs) {
        if (delayMs <= 0) throw new IllegalArgumentException("delayMs must be > 0");
        return enqueue(new ScheduledTask(action, clock.millis() + Math.max(0, initialDelayMs), delayMs));
    }

    private Runnable enqueue(ScheduledTask task) {
        lock.lock();
        try {
            if (shutdown) throw new IllegalStateException("Scheduler is shut down");
            pq.offer(task);
            // Only wake dispatcher if this new task became the NEW earliest deadline!
            if (pq.peek() == task) {
                earliestChanged.signal();
            }
        } finally {
            lock.unlock();
        }
        return () -> task.cancelled.set(true); // Returns clean cancellation handle!
    }

    private void dispatchLoop() {
        while (true) {
            ScheduledTask due = null;
            lock.lock();
            try {
                while (!shutdown && pq.isEmpty()) {
                    earliestChanged.await();
                }
                if (shutdown) return;

                ScheduledTask head = pq.peek();
                if (head.cancelled.get()) {
                    pq.poll();
                    continue;
                }
                long waitMs = head.nextRunMs - clock.millis();
                if (waitMs > 0) {
                    earliestChanged.await(waitMs, TimeUnit.MILLISECONDS);
                    continue; // Re-check head in case an earlier task arrived!
                }
                due = pq.poll();
            } catch (InterruptedException e) {
                if (shutdown) return;
            } finally {
                lock.unlock();
            }

            if (due != null && !due.cancelled.get()) {
                ScheduledTask task = due;
                workers.execute(() -> {
                    try {
                        task.action.run();
                    } finally {
                        // Fixed-Delay: reschedule AFTER task finishes (prevents overlapping runs!)
                        if (task.fixedDelayMs > 0 && !task.cancelled.get() && !shutdown) {
                            task.nextRunMs = clock.millis() + task.fixedDelayMs;
                            enqueue(task);
                        }
                    }
                });
            }
        }
    }

    public void shutdown() {
        lock.lock();
        try {
            shutdown = true;
            earliestChanged.signalAll();
        } finally {
            lock.unlock();
        }
        workers.shutdown();
    }
}
```

> **Senior Distinction — Fixed-Rate vs. Fixed-Delay:**
> - **Fixed-Delay** (shown above) waits `delayMs` *after completion* — safe for slow jobs so they never pile up concurrently!
> - **Fixed-Rate** schedules at `prevRunMs + periodMs` — maintains cadence, but if a job runs longer than `periodMs`, you must decide whether to skip missed ticks or run immediately!

---

## Blueprint 3: Lock-Free Feature Flag & Percentage Rollout Engine (Go — Atlassian / LaunchDarkly Style)

### Requirements & Senior Signal
- Evaluate `IsEnabled(flagKey, userCtx)` in **sub-microsecond latency** at 500K RPS (zero read locks!).
- Support: (1) Exact allowlist targeting (`country == "IN"` or `org == "enterprise"`), (2) **Deterministic Sticky Percentage Rollouts** (a user in the 10% rollout stays enabled when expanded to 25% — never flickers!), and (3) **Zero-Downtime Atomic Hot-Reload**!

```go
package featureflags

import (
	"hash/fnv"
	"sync/atomic"
)

type UserContext struct {
	UserID     string
	Attributes map[string]string // e.g., {"tier": "enterprise", "region": "eu"}
}

type Rule struct {
	AttrKey   string
	AttrValue string
	Serve     bool
}

type FlagConfig struct {
	Key        string
	Enabled    bool
	Rules      []Rule // Evaluated in priority order
	RolloutPct uint32 // 0..100 deterministic percentage bucket
}

type Engine struct {
	// Immutable snapshot map swapped atomically — ZERO read locks on hot path!
	snapshot atomic.Pointer[map[string]FlagConfig]
}

func NewEngine(initial map[string]FlagConfig) *Engine {
	e := &Engine{}
	e.Reload(initial)
	return e
}

// Reload swaps in a brand-new immutable defensive copy atomically.
func (e *Engine) Reload(flags map[string]FlagConfig) {
	copyMap := make(map[string]FlagConfig, len(flags))
	for k, v := range flags {
		rulesCopy := append([]Rule(nil), v.Rules...)
		v.Rules = rulesCopy
		copyMap[k] = v
	}
	e.snapshot.Store(&copyMap)
}

func (e *Engine) IsEnabled(flagKey string, ctx UserContext) bool {
	snap := e.snapshot.Load()
	if snap == nil {
		return false
	}
	flag, ok := (*snap)[flagKey]
	if !ok || !flag.Enabled {
		return false
	}

	// 1. Explicit targeting rules first (Chain of Rules)
	for _, r := range flag.Rules {
		if ctx.Attributes[r.AttrKey] == r.AttrValue {
			return r.Serve
		}
	}

	// 2. Deterministic percentage rollout using hash(flagKey + ":" + userID)
	//    CRITICAL: Including flagKey as salt prevents the SAME 10% of users from
	//    being guinea pigs for EVERY single experiment across the company!
	if flag.RolloutPct >= 100 {
		return true
	}
	if flag.RolloutPct == 0 {
		return false
	}
	bucket := stableBucket(flagKey, ctx.UserID) // 0..99
	return bucket < flag.RolloutPct
}

func stableBucket(flagKey, userID string) uint32 {
	h := fnv.New32a()
	_, _ = h.Write([]byte(flagKey))
	_, _ = h.Write([]byte{':'})
	_, _ = h.Write([]byte(userID))
	return h.Sum32() % 100
}
```

> **Interview Gold:** Pointing out **why `flagKey` must salt the user hash** (`hash(flagKey + ":" + userID)` instead of `hash(userID) % 100`) is pure Senior experimentation craft — without the flag salt, the exact same 5% of unlucky users get hit by *every* experimental canary feature simultaneously, invalidating A/B test independence!

---

## Blueprint 4: Immutable Double-Entry Ledger / Splitwise Core (Stripe / Fintech / Amazon)

### Why Naive `balance += amount` Fails Senior Scrutiny
Updating a mutable `balance` column leaves **zero audit trail** — if a bug corrupts balances, you cannot prove where $42.50 vanished.

### The Double-Entry Architectural Invariant
Every financial movement creates an **immutable `Transaction`** consisting of 2+ **`JournalEntry` legs** whose signed amounts **strictly sum to `0`**:
- Alice pays $60 dinner split equally among Alice, Bob, Carol:
  - `Leg 1:` Alice Receivable `+4000` cents (or Alice Paid `-6000`, Alice Share `+2000`)
  - `Leg 2:` Bob Payable `-2000` cents
  - `Leg 3:` Carol Payable `-2000` cents
  - **Hard Constructor Invariant:** `sum(legs) == 0` — throws immediately if unbalanced!
- **Splitting Remainder Pennies Deterministically:** Splitting `$10.00` (1000 cents) across 3 people gives `333, 333, 333` with `1` cent leftover! Never lose the penny: assign the remainder pennies (`1000 % 3 = 1`) deterministically (e.g., to the first `rem` sorted participants or payer) so `sum(shares) == totalCents` ALWAYS holds!
- **Debt Simplification Follow-Up ("Minimize Transactions in Splitwise"):**
  1. Compute each person's net balance (`net[u] = total_owed_to_u - total_u_owes`), discard `net[u] == 0`.
  2. Notice this is **NP-Complete** in general (Subset Sum partitioning into zero-sum subsets!).
  3. **Production Greedy Heuristic ($O(N \log N)$):** Put positive creditors in a Max-Heap and negative debtors in a Min-Heap; match the largest creditor with the largest debtor → settles at most $N - 1$ transactions cleanly! For small groups ($N \le 12$), backtracking finds the exact minimum!

### Core Implementation (Java — Thread-Safe, Deadlock-Free, Idempotent Double-Entry Ledger)

```java
import java.time.Clock;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.locks.ReentrantLock;

public final class DoubleEntryLedger {

    public record LedgerLeg(String accountId, long signedCents) {
        public LedgerLeg {
            Objects.requireNonNull(accountId, "accountId required");
            if (signedCents == 0) {
                throw new IllegalArgumentException("Ledger leg cannot be zero");
            }
        }
    }

    public record JournalTransaction(
            String txId,
            String idempotencyKey,
            String currency,
            Instant postedAt,
            List<LedgerLeg> legs) {
        public JournalTransaction {
            Objects.requireNonNull(txId);
            Objects.requireNonNull(idempotencyKey);
            Objects.requireNonNull(currency);
            Objects.requireNonNull(postedAt);
            if (legs == null || legs.size() < 2) {
                throw new IllegalArgumentException("Transaction requires >= 2 legs");
            }
            // HARD INVARIANT: Double-entry conservation of money (Debits + Credits == 0)
            long sum = 0L;
            for (LedgerLeg leg : legs) {
                sum = Math.addExact(sum, leg.signedCents());
            }
            if (sum != 0L) {
                throw new IllegalArgumentException("Unbalanced transaction! Net sum = " + sum);
            }
            legs = List.copyOf(legs); // Defensive immutable copy
        }
    }

    private static final class AccountState {
        final ReentrantLock lock = new ReentrantLock();
        final boolean allowOverdraft; // True for Liability/Revenue/System accounts; false for User wallets
        long balanceCents = 0L;

        AccountState(boolean allowOverdraft) {
            this.allowOverdraft = allowOverdraft;
        }
    }

    private final Clock clock;
    private final ConcurrentHashMap<String, AccountState> accounts = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<String, JournalTransaction> idempotencyIndex = new ConcurrentHashMap<>();
    private final List<JournalTransaction> journal = Collections.synchronizedList(new ArrayList<>());

    public DoubleEntryLedger(Clock clock) {
        this.clock = Objects.requireNonNull(clock);
    }

    public void createAccount(String accountId, boolean allowOverdraft) {
        if (accounts.putIfAbsent(accountId, new AccountState(allowOverdraft)) != null) {
            throw new IllegalStateException("Account already exists: " + accountId);
        }
    }

    /**
     * Atomically posts a balanced multi-leg transaction with:
     *  1. Idempotency deduplication (retries return the exact original transaction)
     *  2. Deadlock-free global lock ordering (sorted distinct accountIds)
     *  3. Overdraft enforcement BEFORE mutating any balance (all-or-nothing!)
     */
    public JournalTransaction post(String idempotencyKey, String currency, List<LedgerLeg> legs) {
        // Fast path: already committed under this idempotency key
        JournalTransaction existing = idempotencyIndex.get(idempotencyKey);
        if (existing != null) {
            return existing;
        }

        // Validate conservation invariant immediately before acquiring any locks
        JournalTransaction candidate = new JournalTransaction(
                UUID.randomUUID().toString(), idempotencyKey, currency, clock.instant(), legs);

        // Compute net delta per distinct account and lock in STRICT LEXICOGRAPHICAL ORDER (deadlock-free!)
        TreeMap<String, Long> netDeltas = new TreeMap<>();
        for (LedgerLeg leg : candidate.legs()) {
            netDeltas.merge(leg.accountId(), leg.signedCents(), Math::addExact);
        }

        List<AccountState> locked = new ArrayList<>(netDeltas.size());
        try {
            for (String accId : netDeltas.keySet()) {
                AccountState state = accounts.get(accId);
                if (state == null) {
                    throw new IllegalArgumentException("Unknown account: " + accId);
                }
                state.lock.lock();
                locked.add(state);
            }

            // Re-check idempotency INSIDE the lock to close concurrent-retry TOCTOU race!
            JournalTransaction raced = idempotencyIndex.get(idempotencyKey);
            if (raced != null) {
                return raced;
            }

            // Phase 1: Validate all balance preconditions (zero partial mutations on failure!)
            for (Map.Entry<String, Long> e : netDeltas.entrySet()) {
                AccountState state = accounts.get(e.getKey());
                long nextBal = Math.addExact(state.balanceCents, e.getValue());
                if (!state.allowOverdraft && nextBal < 0L) {
                    throw new IllegalStateException("Insufficient funds in account: " + e.getKey());
                }
            }

            // Phase 2: Commit balances + append immutable journal entry + record idempotency key
            for (Map.Entry<String, Long> e : netDeltas.entrySet()) {
                AccountState state = accounts.get(e.getKey());
                state.balanceCents = Math.addExact(state.balanceCents, e.getValue());
            }
            journal.add(candidate);
            idempotencyIndex.put(idempotencyKey, candidate);
            return candidate;
        } finally {
            for (int i = locked.size() - 1; i >= 0; i--) {
                locked.get(i).lock.unlock();
            }
        }
    }

    public long getBalanceCents(String accountId) {
        AccountState state = accounts.get(accountId);
        if (state == null) throw new IllegalArgumentException("Unknown account: " + accountId);
        state.lock.lock();
        try {
            return state.balanceCents;
        } finally {
            state.lock.unlock();
        }
    }

    /** Deterministic equal-split helper: never loses remainder pennies! */
    public static List<LedgerLeg> buildEqualSplit(
            String payerAccountId, List<String> participants, long totalCents) {
        if (totalCents <= 0 || participants.isEmpty()) {
            throw new IllegalArgumentException("Invalid split inputs");
        }
        List<String> sorted = new ArrayList<>(participants);
        Collections.sort(sorted);
        long baseShare = totalCents / sorted.size();
        long remainder = totalCents % sorted.size();

        List<LedgerLeg> legs = new ArrayList<>(sorted.size() + 1);
        legs.add(new LedgerLeg(payerAccountId, totalCents)); // Payer fronted +totalCents
        for (int i = 0; i < sorted.size(); i++) {
            long share = baseShare + (i < remainder ? 1L : 0L);
            legs.add(new LedgerLeg(sorted.get(i), -share));
        }
        return legs;
    }
}
```

> **Senior Design Highlights to Call Out:** Notice (1) `Math.addExact` guards against silent 64-bit integer overflow, (2) `TreeMap` enforces **strict lexicographical lock ordering** (making `A → B` vs `B → A` deadlocks mathematically impossible!), (3) **two-phase validation** guarantees zero partial state corruption if an overdraft check fails, and (4) **double-checked idempotency inside the lock** eliminates duplicate concurrent retries!

---

## Blueprint 5 *(2026 Mandatory!)*: AI Agent Tool-Gateway & Token-Budgeted LLM Router SDK

### Why This Is Appearing in 2026 Senior LLD Rounds
Companies building copilots & agents (Google, Microsoft, Atlassian Rovo, Stripe, OpenAI/Anthropic) now ask: *"Design the core SDK/Gateway that wraps LLM provider calls and agent tool invocations safely."*

### Clean Modular Architecture

```mermaid
flowchart LR
    Call["Agent Request<br/>(tenantId, prompt, tools)"] --> GIn["1. Input Guardrail Chain<br/>(PII Redaction, Max Tokens,<br/>Prompt-Injection Classifier)"]
    GIn --> RL["2. Dual Rate Limiter<br/>(RPM + Estimated TPM<br/>Token Bucket per Tenant)"]
    RL --> Router["3. Model Router Strategy<br/>(Complexity/Budget →<br/>Fast Model vs Frontier + Fallback)"]
    Router --> CB["4. Circuit Breaker +<br/>Streaming SSE Client"]
    CB --> ToolGate["5. Tool Policy Gate<br/>(RBAC/ACL Check + Read-Only vs<br/>Human-Approval Gate + Sandbox)"]
```

### Core Extensible Design (Python — Clean Typed Protocols)

```python
from dataclasses import dataclass
from typing import Protocol, Any

@dataclass(frozen=True)
class LLMRequest:
    tenant_id: str
    user_id: str
    prompt: str
    max_output_tokens: int
    tier: str = "standard"  # "fast" | "standard" | "reasoning"

@dataclass(frozen=True)
class LLMResponse:
    model_used: str
    content: str
    input_tokens: int
    output_tokens: int

class Guardrail(Protocol):
    """Chain-of-Responsibility filter: can inspect, redact, or raise PolicyViolation."""
    def check_input(self, req: LLMRequest) -> LLMRequest: ...
    def check_output(self, req: LLMRequest, resp: LLMResponse) -> LLMResponse: ...

class TokenBudgetLimiter(Protocol):
    """Dual-dimension limiter: pre-reserves worst-case tokens, reconciles actuals after call!"""
    def reserve(self, tenant_id: str, estimated_tokens: int) -> bool: ...
    def reconcile(self, tenant_id: str, estimated_tokens: int, actual_tokens: int) -> None: ...

class ModelProvider(Protocol):
    name: str
    def complete(self, req: LLMRequest) -> LLMResponse: ...

class LLMGateway:
    def __init__(
        self,
        guardrails: list[Guardrail],
        limiter: TokenBudgetLimiter,
        provider_chain: dict[str, list[ModelProvider]],  # Ordered primary -> fallback providers!
    ) -> None:
        self._guardrails = list(guardrails)
        self._limiter = limiter
        self._provider_chain = provider_chain

    def invoke(self, req: LLMRequest) -> LLMResponse:
        # 1. Input guardrail pipeline (PII scrub, injection check, length cap)
        clean_req = req
        for g in self._guardrails:
            clean_req = g.check_input(clean_req)

        # 2. Pre-reserve worst-case token budget (input_est + max_output_tokens)
        est_tokens = (len(clean_req.prompt) // 4) + clean_req.max_output_tokens
        if not self._limiter.reserve(clean_req.tenant_id, est_tokens):
            raise RuntimeError("429: Tenant TPM/token budget exhausted")

        # 3. Execute across ordered primary -> fallback providers (wrapped in CircuitBreakers)
        actual_tokens = 0
        try:
            resp = self._call_with_fallback(clean_req)
            actual_tokens = resp.input_tokens + resp.output_tokens
        finally:
            # Refund unused reserved tokens (e.g. if output was 200 tokens instead of 4096, or on error!)
            self._limiter.reconcile(clean_req.tenant_id, est_tokens, actual_tokens)

        # 4. Output guardrails (secret/PII leak scan, JSON schema validation)
        for g in self._guardrails:
            resp = g.check_output(clean_req, resp)
        return resp

    def _call_with_fallback(self, req: LLMRequest) -> LLMResponse:
        providers = self._provider_chain.get(req.tier) or []
        last_err: Exception | None = None
        for provider in providers:
            try:
                return provider.complete(req)
            except Exception as exc:
                last_err = exc  # Log + metric; fall through to secondary region/model
        raise RuntimeError(f"All providers failed for tier={req.tier}") from last_err
```

> **Senior Signal Highlight — `reserve()` + `reconcile()` Token Budgeting:**
> Unlike HTTP requests (where 1 request = 1 permit), you **don't know the exact output token count until the LLM finishes generating**! Pre-reserving `estimated_input + max_output_tokens` *before* calling the LLM prevents concurrent bursts from blowing past a tenant's TPM quota, and `reconcile()` in `finally` immediately refunds the unused remainder!

---

## 4. The Gauntlet (Minute-35 Live LLD Curveballs)

### Question 1: Rate Limiter Curveball — "Now Make It Distributed Across 20 API Gateway Pods!"
**Prompt (Atlassian / Stripe):** *Your in-memory `RateLimiterSdk` works great on 1 pod. Now we have 20 stateless pods behind a load balancer, and clients must share 1 global limit of 100 req/min.*

- **Model L5 Walkthrough:**
  1. **Clean Seam:** Swap the local `Bucket` storage behind a `DistributedBucketStore` interface backed by **Redis + an atomic Lua Script** (so `read → refill → check → write` executes atomically on Redis's single-threaded event loop in **1 RTT** with zero race conditions!).
  2. **Scaling Beyond 100K RPS (Eliminating Redis Hop per Request):** Use **Local Token Batching** — each pod fetches a batch of `N=10` tokens from Redis at once and serves them locally from memory (cuts Redis traffic 10x at the cost of tiny per-pod granularity slack!).
  3. **Failure Mode Decision:** Explicitly ask — if Redis is unreachable, do we **Fail-Open** (allow traffic so checkout stays up, relying on local fallback caps) or **Fail-Closed** (reject traffic for security/anti-abuse endpoints like `/login`)?

---

### Question 2: Feature Flag Curveball — "What If a Flag Evaluation Needs a Database Lookup?"
**Prompt:** *Product wants a targeting rule `user.total_orders_last_30_days >= 5`. Should `IsEnabled()` query the Orders DB inside the SDK?*

- **Model L5 Walkthrough:**
  - **Hard No!** Performing blocking DB/RPC calls inside a hot-path `IsEnabled()` destroys p99 latency, introduces cascading failure coupling, and breaks lock-free evaluation.
  - **Clean Architecture:** Keep `Engine.IsEnabled(flagKey, ctx)` **100% pure & in-memory**. Pre-populate `ctx.Attributes` once per request at the API edge (from JWT claims, session cache, or a single batched user-traits fetch)!

---

### Question 3: Task Scheduler Curveball — "What If the Process Crashes With 50,000 Pending Delayed Tasks?"
**Prompt (Microsoft / Uber):** *Your in-memory `PriorityQueue` loses all pending jobs on pod restart. How do you evolve the design into a durable scheduler?*

- **Model L5 Walkthrough:**
  - Persist tasks to a durable store indexed by `(status, next_run_at)` (e.g., Postgres `jobs` table + partial index `WHERE status = 'PENDING'`).
  - Use **Lease-Based Polling** with `SELECT ... FROM jobs WHERE status = 'PENDING' AND next_run_at <= NOW() ORDER BY next_run_at LIMIT 50 FOR UPDATE SKIP LOCKED`!
  - **`SKIP LOCKED`** allows 10 scheduler pods to claim disjoint batches concurrently with zero lock contention — and setting `lease_expires_at = NOW() + 60s` lets surviving pods automatically reclaim jobs if a worker crashes mid-execution (requiring **idempotent job handlers**!).

---

### Question 4: AI Gateway Curveball — "How Do You Prevent an Agent Tool Call From Running `DELETE FROM prod_users`?"
**Prompt (2026 Tier-1 AI Craft Round):** *Your LLM Gateway now dispatches tool calls (`search_docs`, `create_jira_ticket`, `refund_payment`). How do you design the `ToolExecutor` LLD safely?*

- **Model L5 Walkthrough:**
  1. Classify every registered `Tool` with explicit metadata: `RiskLevel` (`READ_ONLY`, `MUTATING_REVERSIBLE`, `DESTRUCTIVE_IRREVERSIBLE`) + strict JSON Schema parameter validation!
  2. Enforce **User-Scoped AuthZ** (pass the *caller's* auth token/identity, NEVER a superuser service account!) so Prompt Injection cannot escalate privileges.
  3. Wire a **`ToolApprovalPolicy` Strategy**: `READ_ONLY` auto-executes; `DESTRUCTIVE_IRREVERSIBLE` pauses execution, persists checkpoint state, and emits a **Human-in-the-Loop approval gate** before executing!
  4. Enforce **per-session circuit breakers**: `maxToolCalls = 20`, `maxTotalTokens = 100_000`, and `maxWallClockSec = 120` to stop infinite agent loops!

---

### Chapter 13 Quick-Reference Checklist
- [ ] Can I write a clean Strategy-based Rate Limiter with `ConcurrentHashMap.compute()` and an injectable `Clock` in 20 minutes?
- [ ] Can I build a zero-busy-wait Delayed Task Scheduler separating the dispatcher thread from the worker pool?
- [ ] Do I know why Feature Flag rollout hashes must include `flagKey` as a salt and use lock-free `atomic.Pointer` swaps?
- [ ] Can I design a double-entry ledger (zero-sum legs + penny remainder handling) and a `reserve()/reconcile()` LLM Token Gateway?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Rate Limiter:** `RateLimiterStrategy` + injectable `Clock` + `ConcurrentHashMap.compute()` for atomic per-key refill (distributed follow-up: Redis Lua + local token batching!).
- **Task Scheduler:** `PriorityQueue` + `ReentrantLock` + `Condition.await(waitMs)` (zero busy-wait!); distinguish **Fixed-Delay** (after finish) vs **Fixed-Rate**.
- **Feature Flags:** Lock-free `atomic.Pointer` snapshot swap for 500K RPS reads + `hash(flagKey + ":" + userID)` salt so experiments stay independent!
- **Double-Entry Ledger:** Integer minor units (`long cents`), hard constructor `sum(legs) == 0`, `TreeMap` global lock ordering, two-phase overdraft validation, and deterministic remainder-penny splitting!
- **AI Tool-Gateway:** Guardrail chain → Dual RPM+TPM token limiter (pre-reserve + reconcile) → Model Router → Tool RBAC/Approval Gate.
