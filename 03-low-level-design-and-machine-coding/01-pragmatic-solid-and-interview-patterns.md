# Chapter 11: Pragmatic SOLID & Patterns That Actually Appear in Interviews

> *"Nothing screams 'mid-level engineer' louder in a Low-Level Design round than building an `AbstractSingletonProxyFactoryBean` before you've written a single working line of business logic. Senior engineers introduce an interface only where requirements genuinely vary."*

---

> **30-Second Real-World Hook:** A candidate asked to design a Parking Lot spent 25 minutes drawing 14 `AbstractFactory` and `Singleton` UML boxes — and never wrote a single working method. Atlassian, Amazon, and Microsoft reject over-engineered ceremony; they hire engineers who isolate the **real axes of change** cleanly.

## 1. The Interview Signal

Atlassian (**Code Design**), Microsoft (**LLD / Practical Architecture**), Amazon (**OOD**), and Stripe test whether you can turn an ambiguous product spec into clean, extensible, maintainable code under a 45-minute clock.

| Dimension | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Design Patterns** | Forces Gang-of-Four patterns everywhere to "show off" (*"I'll make a Singleton, Factory, Visitor, and Builder"*). | Uses **only the 5–7 high-ROI patterns** (Strategy, State, Decorator, Chain of Responsibility, Observer, Registry) strictly where a clear **axis of change** exists. |
| **Abstraction Timing** | Over-engineers 12 empty classes in minute 10 and runs out of time before core logic works. | Ships a **clean, cohesive, working v1** by minute 20, with crisp interfaces along the 1–2 obvious extension seams so v2/v3 curveballs slot in cleanly. |
| **Inheritance vs. Composition** | Builds deep inheritance trees (`TimedConcurrentLruCache extends ConcurrentLruCache extends LruCache`). | Uses **Composition + Decorators + Interfaces** so behaviors mix freely without combinatorial class explosion. |
| **Testability** | Hardcodes `System.currentTimeMillis()`, `new Random()`, or static DB singletons inside business logic. | Injects **`Clock`, `Store`, and `Strategy` dependencies** through constructors so every edge case is unit-tested deterministically in milliseconds. |

---

## 2. Core Mechanics & Mental Models

### 2.1 The 45-Minute Senior LLD Pacing Blueprint

```mermaid
flowchart LR
    P1["0–5 min<br/>Scope & Change Axes<br/>Clarify 3 core flows +<br/>what might change in v2"] --> P2["5–12 min<br/>Interfaces & Data Model<br/>Define 3–5 clean entities,<br/>state & thread-safety model"]
    P2 --> P3["12–32 min<br/>Clean Working Core<br/>Idiomatic code, edge cases,<br/>no dead abstractions"]
    P3 --> P4["32–45 min<br/>Tests & Live Extensions<br/>Handle interviewer's v2 twist<br/>+ concurrency/failure review"]
```

**The Golden Question to Ask Yourself in Minute 4:** *"What are the 1–2 things the interviewer is almost guaranteed to change in Minute 30?"*
- Designing a **Rate Limiter**? → The **algorithm** (Token Bucket vs. Sliding Window) and **key granularity** (User vs. IP vs. API Key) will change → **Strategy interface!**
- Designing a **Parking Lot / Pricing Engine**? → **Spot allocation** and **pricing rules** (hourly, surge, weekend flat rate) will change → **Strategy / Chain of Rules!**
- Designing an **Order / Elevator / Circuit Breaker**? → **Lifecycle transitions** will grow → **State Machine!**
- Designing an **HTTP / AI Gateway**? → **Cross-cutting filters** (Auth, Rate Limit, PII Redaction, Logging) will stack → **Chain of Responsibility / Decorator!**

---

### 2.2 Pragmatic SOLID — Without Academic Dogma

Memorizing acronyms gets zero points. Applying the underlying engineering trade-offs gets Strong Hire:

1. **Single Responsibility Principle (SRP) = One Reason to Change:**
   - Don't mix *HTTP parsing*, *rate-limit math*, and *Redis persistence* in one class. Keep domain logic pure (in-memory, fast to test) and isolate I/O behind thin repository/gateway interfaces.
2. **Open/Closed Principle (OCP) = Add Features by Adding Classes, Not Editing Giant `if/else` Blocks:**
   - When the interviewer says *"Now add a Sliding Window Counter algorithm alongside Token Bucket"*, you shouldn't have to dissect a 200-line `if (type == ...)` inside `RateLimiterService`. Register a new `RateLimitStrategy` implementation!
3. **Liskov Substitution Principle (LSP) = Don't Lie in Interfaces:**
   - If `ReadOnlyCache implements Cache` throws `UnsupportedOperationException` on `put()`, your abstraction is broken! Split `ReadableCache<K, V>` and `WritableCache<K, V>` (Interface Segregation!).
4. **Interface Segregation Principle (ISP) = Tiny, Focused Contracts:**
   - Go gets this right natively: `io.Reader` has **one method** (`Read([]byte) (int, error)`). A 1-method or 2-method interface is trivial to mock, compose, and decorate.
5. **Dependency Inversion Principle (DIP) = Inject External World Dependencies:**
   - Anything non-deterministic or external (**Time/Clock, Randomness, Network, Database, ID Generator**) goes in via constructor injection!

> **Interview Gold:** Calling out **YAGNI (You Ain't Gonna Need It)** explicitly is massive Senior signal: *"I'm keeping storage as an in-memory map behind a tiny `RuleStore` interface for now so we have a clean seam for Redis/Postgres later, without wasting time building a DAO framework today."*

---

### 2.3 The 7 Design Patterns That Actually Show Up in Tier-1 LLD Rounds

| Pattern | Exact Interview Trigger | Clean Structure | Classic L4 Anti-Pattern |
| :--- | :--- | :--- | :--- |
| **1. Strategy** | Multiple interchangeable algorithms (Rate Limiting, Eviction, Pricing, Routing, Ranking). | `interface Algorithm { Result execute(Ctx); }` injected per rule/key. | Giant `switch (algoType)` duplicated across 4 methods. |
| **2. State** | Entity moves through strict lifecycle states with different valid transitions (Circuit Breaker, Order, Elevator, Vending Machine). | Explicit transition table or `State` objects validating allowed transitions. | 5 boolean flags (`isPaid`, `isShipped`, `isCancelled`, `isRefunded`) creating impossible states! |
| **3. Decorator** | Stack orthogonal cross-cutting behaviors (`Caching`, `Retrying`, `Metrics`, `CircuitBreaker`) around a core client. | `RetryingClient implements Client` wrapping another `Client`. | Subclass explosion (`RetryingCachedMetricsClient`). |
| **4. Chain of Responsibility** | Ordered pipeline of filters/validators that can inspect, mutate, or short-circuit a request (HTTP middleware, AI Prompt Guardrails). | `List<Filter>` or `Filter.handle(req, next)` pipeline. | One 300-line `validateAndProcess()` method doing 8 unrelated checks. |
| **5. Observer / Event Bus** | 1 domain action triggers $N$ independent reactions (Order Placed → Email + Analytics + Inventory). | `EventBus.publish(event)` with decoupled subscribers. | Tight coupling (`OrderService` directly imports 6 downstream services) OR firing observers while holding a lock! |
| **6. Registry / Factory** | Instantiate or look up strategies/handlers dynamically from config (`"TOKEN_BUCKET"` → instance). | `Map<String, Function<Config, Strategy>>` registry. | Hardcoded `new` calls scattered across caller code. |
| **7. Immutable Value Object + Builder** | Complex config/request objects with many optional params (e.g., `RateLimitPolicy`, `RetryConfig`). | Java `record` / Go options pattern `WithTimeout(...)` validating invariants in constructor. | Mutable POJOs with 12 setters allowing half-initialized invalid objects! |

> **Production Trap — Why `Singleton` Is Almost Always a Red Flag in Interviews:**
> Global static singletons (`Database.getInstance()`) hide dependencies, couple all callers to global mutable state, and make parallel unit testing impossible! Instead, create **one instance at application startup (Composition Root)** and pass it via constructor injection!

---

## 3. Worked Production Example: Clean Composable Client Pipeline (Java)

Watch how **Decorator + State Machine (Circuit Breaker) + Dependency Injection (`Clock`)** solve a real Tier-1 LLD prompt (*"Design a resilient outbound HTTP / LLM Client with retries, circuit breaking, and metrics"*) in ~95 lines of crystal-clear Java:

```java
import java.time.Clock;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;

// 1. Tiny segregated core interface (ISP)
@FunctionalInterface
public interface ServiceClient {
    String call(String payload) throws ServiceException;
}

class ServiceException extends RuntimeException {
    private final boolean retryable;
    ServiceException(String msg, boolean retryable) { super(msg); this.retryable = retryable; }
    boolean isRetryable() { return retryable; }
}

// 2. Decorator #1: Exponential Backoff Retry (only retries transient failures!)
public final class RetryingClient implements ServiceClient {
    private final ServiceClient delegate;
    private final int maxAttempts;

    public RetryingClient(ServiceClient delegate, int maxAttempts) {
        if (maxAttempts < 1) throw new IllegalArgumentException("maxAttempts >= 1");
        this.delegate = delegate;
        this.maxAttempts = maxAttempts;
    }

    @Override
    public String call(String payload) {
        ServiceException lastErr = null;
        for (int attempt = 1; attempt <= maxAttempts; attempt++) {
            try {
                return delegate.call(payload);
            } catch (ServiceException ex) {
                lastErr = ex;
                if (!ex.isRetryable() || attempt == maxAttempts) throw ex;
                // In production: inject Sleeper + Full Jitter backoff here
            }
        }
        throw lastErr;
    }
}

// 3. Decorator #2: Thread-Safe Circuit Breaker State Machine (CLOSED -> OPEN -> HALF_OPEN)
public final class CircuitBreakerClient implements ServiceClient {
    enum State { CLOSED, OPEN, HALF_OPEN }

    private final ServiceClient delegate;
    private final Clock clock;
    private final int failureThreshold;
    private final long openCooldownMs;

    private final AtomicReference<State> state = new AtomicReference<>(State.CLOSED);
    private final AtomicInteger consecutiveFailures = new AtomicInteger(0);
    private final AtomicLong openedAtMs = new AtomicLong(0);

    public CircuitBreakerClient(ServiceClient delegate, Clock clock, int failureThreshold, Duration cooldown) {
        this.delegate = delegate;
        this.clock = clock;
        this.failureThreshold = failureThreshold;
        this.openCooldownMs = cooldown.toMillis();
    }

    @Override
    public String call(String payload) {
        State current = state.get();
        if (current == State.OPEN) {
            if (clock.millis() - openedAtMs.get() >= openCooldownMs) {
                // CAS guarantees ONLY ONE probe thread transitions OPEN -> HALF_OPEN!
                if (state.compareAndSet(State.OPEN, State.HALF_OPEN)) {
                    return executeProbe(payload);
                }
            }
            throw new ServiceException("Circuit OPEN — fast failing", false);
        }
        if (current == State.HALF_OPEN) {
            // Reject excess traffic while the single probe is in flight
            throw new ServiceException("Circuit HALF_OPEN — probe in flight", false);
        }

        try {
            String res = delegate.call(payload);
            consecutiveFailures.set(0);
            return res;
        } catch (ServiceException ex) {
            if (consecutiveFailures.incrementAndGet() >= failureThreshold) {
                openedAtMs.set(clock.millis());
                state.set(State.OPEN);
            }
            throw ex;
        }
    }

    private String executeProbe(String payload) {
        try {
            String res = delegate.call(payload);
            consecutiveFailures.set(0);
            state.set(State.CLOSED);
            return res;
        } catch (ServiceException ex) {
            openedAtMs.set(clock.millis());
            state.set(State.OPEN);
            throw ex;
        }
    }
}
```

**Notice the Composition Order (Huge Senior Subtlety!):**
```java
// Outer Retry wraps Inner CircuitBreaker? OR Outer CircuitBreaker wraps Inner Retry?
// Usually: CircuitBreaker -> RetryingClient -> RawHttpClient (so retries trip the breaker cleanly
// AND an OPEN circuit fast-fails immediately without burning retries!)
ServiceClient client = new CircuitBreakerClient(
    new RetryingClient(rawHttpClient, 3),
    Clock.systemUTC(), 5, Duration.ofSeconds(30)
);
```
Calling out *decorator ordering* (`CircuitBreaker` vs. `Retry` vs. `Cache` vs. `Timeout`) in a Senior LLD round is instant **Strong Hire** signal!

---

## 4. The Gauntlet (Tier-1 LLD Judgment Questions)

### Question 1: Decorator Ordering — Cache, Retry, Timeout, and Circuit Breaker
**Prompt (Atlassian / Microsoft):** *You have 4 client decorators: `Caching`, `Retrying`, `PerAttemptTimeout`, and `CircuitBreaker`. In what exact order do you wrap them from outermost (closest to caller) to innermost (closest to network), and what breaks if you get it wrong?*

- **Model L5 Walkthrough:**
  - **Optimal Stack (Outermost → Innermost):**
    1. **`Caching`** (outermost — cache hits return in 0.1ms and never touch retries, timeouts, or circuit breakers!).
    2. **`Retrying`** (retries transient failures across attempts; respects an overall request deadline).
    3. **`CircuitBreaker`** (if the circuit is `OPEN`, it throws a **non-retryable** `CircuitOpenException` so `Retrying` aborts immediately instead of retrying 3 times against a dead downstream!).
    4. **`PerAttemptTimeout`** (innermost — bounds each single network call so a hung socket fails fast and counts as a failure in the `CircuitBreaker`!).
- **Interviewer Curveball:** *"What if you put `CircuitBreaker` OUTSIDE `Retrying` instead?"*
  - **L5 Answer:** "Putting `CircuitBreaker` outside `Retrying` means 1 logical request with 3 retries only counts as 1 failure (slower to trip, and if you retry 3 times on a degraded host you still amplify traffic 3x before tripping). Putting `CircuitBreaker` inside `Retrying` lets every failed attempt immediately feed the breaker AND stops retries the instant the breaker flips `OPEN`!"

---

### Question 2: Avoiding Boolean-Flag State Explosion in an Order / Payment Lifecycle
**Prompt (Amazon / Stripe):** *An existing `Order` class has `boolean isPaid, isCancelled, isShipped, isRefunded`. Engineers keep causing bugs where orders are simultaneously `isCancelled = true` and `isShipped = true`. Redesign it.*

- **Model L5 Walkthrough:**
  1. Replace 4 booleans ($2^4 = 16$ combinations, 11 of them illegal!) with a single explicit `OrderState` enum (`CREATED`, `PAID`, `SHIPPED`, `DELIVERED`, `CANCELLED`, `REFUNDED`).
  2. Encode **allowed transitions explicitly** in a transition map `Map<OrderState, Set<OrderState>>` (or polymorphic `OrderState` objects if each state has distinct behavior):
     - `CREATED → {PAID, CANCELLED}`
     - `PAID → {SHIPPED, REFUNDED}`
     - `SHIPPED → {DELIVERED}`
  3. Centralize mutations inside `order.transitionTo(nextState)` which validates legality atomically and appends an immutable `StateTransitionEvent(from, to, timestamp, actor)` for auditability!
- **Red Flags:** Leaving public `setStatus(OrderState s)` setters exposed so callers can bypass transition validation!

---

### Question 3: When Does Strategy Beat Inheritance? (The Combinatorial Explosion Proof)
**Prompt (Atlassian):** *Design a notification sender supporting 3 channels (Email, SMS, Push) × 2 formatting styles (Plain, Rich HTML) × 2 delivery modes (Immediate, Batched). A teammate starts creating `BatchedRichEmailSender extends RichEmailSender`. Push back cleanly.*

- **Model L5 Walkthrough:**
  - Inheritance multiplies dimensions: $3 \times 2 \times 2 = 12$ classes today; adding Slack + Markdown + Scheduled explodes to $4 \times 3 \times 3 = \mathbf{36}$ classes!
  - **Fix (Bridge / Strategy Composition):** Separate the **3 orthogonal axes** into 3 independent interfaces (`Channel`, `Formatter`, `DeliveryScheduler`) composed inside one `NotificationService`:
    `3 + 2 + 2 = 7` tiny, independently testable classes instead of $3 \times 2 \times 2 = 12$!
  - Adding Slack requires adding **1 single `SlackChannel` class** — zero edits to formatters or schedulers (pure OCP!).

---

### Question 4: Designing Extensible Rule Evaluation (Pricing / Promotions / Discount Engine)
**Prompt (Amazon / Uber / Atlassian):** *Design a shopping-cart discount engine supporting percentage off, flat $10 off over $100, Buy-1-Get-1, and "Apply best single discount OR stack non-exclusive coupons."*

- **Model L5 Walkthrough:**
  - Model every rule via a clean **Specification + Strategy** interface:
    - `boolean isEligible(Cart cart)`
    - `Money computeDiscount(Cart cart)`
    - `boolean isStackable()`
  - Separate **Combination Policy** into its own `DiscountCombiner` strategy (`BestSingleCombiner`, `StackablePriorityCombiner`), so switching from "pick highest single discount" to "stackable promo codes with a 30% total cap" is a 1-class swap!
  - Always use **integer minor units (cents)** or `BigDecimal` with explicit rounding mode (`HALF_EVEN` / `FLOOR`) — never `double`!

---

### Question 5: Refactoring an Untestable Legacy Service With Static Dependencies
**Prompt (Microsoft):** *You inherit a `TokenService` calling `System.currentTimeMillis()`, `UUID.randomUUID()`, and `RedisPool.getStaticClient().set(...)` directly inside its methods. How do you make it 100% deterministically testable without breaking existing callers?*

- **Model L5 Walkthrough:**
  - Introduce a package-private (or public) constructor accepting `Clock`, `Supplier<String> idGen`, and `TokenStore` interface.
  - Keep the existing zero-arg constructor as a thin delegating constructor (`this(Clock.systemUTC(), () -> UUID.randomUUID().toString(), RedisTokenStore.defaultInstance())`) for **backwards compatibility** during incremental refactoring!
  - Now unit tests pass `FakeClock` + sequential ID generator + in-memory `FakeTokenStore` — running 500 edge-case tests (exact expiry millisecond, clock drift, duplicate IDs) in **20 milliseconds** with zero flaky `Thread.sleep()` calls!

---

### Chapter 11 Quick-Reference Checklist
- [ ] In minute 4 of an LLD round, do I identify the 1–2 real **axes of change** before drawing classes?
- [ ] Do I avoid global `Singleton`s and always inject `Clock`, `Store`, and `IdGenerator`?
- [ ] Can I explain Decorator ordering (`Cache → Retry → CircuitBreaker → Timeout`) cleanly?
- [ ] Do I use explicit State Machines instead of tangled boolean flags, and Composition instead of deep inheritance?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **45-Min LLD Pacing:** Clarify scope & 2–3 change axes (5m) → Core entities & invariants (8m) → Clean interfaces + Strategy/State/Decorator (10m) → Working core code (15m) → Concurrency & unit tests (7m).
- **Pragmatic SOLID:** Depend on small focused interfaces (ISP/DIP), swap algorithms via **Strategy** instead of subclass explosion, and model lifecycles with **State** instead of 8 boolean flags!
- **Decorator Ordering Matters:** Outer → Inner: **Timeout → Circuit Breaker → Retry → Cache → Client** (never cache failed retries or retry inside a short outer timeout blindly!).
- **Testability First:** Eliminate hidden `static` calls (`System.currentTimeMillis()`, global singletons) via constructor dependency injection.
