# Chapter 22: Observability, SLOs, Flamegraphs & Incident Triage

> *"Writing code that works on a sunny Tuesday afternoon is half the job. Senior Engineers earn their level at 3:14 AM when p99 latency jumps 10x, CPU is strangely flat, and you have 5 minutes to stop customer bleeding before finding the root cause."*

---

> **30-Second Real-World Hook:** A routine microservice deploy behind Kubernetes and AWS ALB triggered 0.5% `502 Bad Gateway` errors for 60 seconds every release, while app logs showed zero 500s. Two silent culprits: `SIGTERM` closed sockets before `EndpointSlice`/ALB drained the Pod IP (fixed by **`preStop: sleep 8`**), and a `livenessProbe` checking Postgres restarted healthy pods during a 5-second DB blip!

## 1. The Interview Signal

Google (**Troubleshooting / SRE-flavored SWE**), Microsoft (**Debugging & Architecture**), Amazon (**Operational Excellence**), and Stripe test whether you can actually **operate** the distributed systems you design.

| Dimension | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Alerting & Monitoring** | Pages on-call whenever CPU > 80% or 1 error happens → instant alert fatigue! | Pages strictly on **user-facing SLO Error-Budget Burn Rate** (RED metrics: Rate, Errors, Duration), using USE metrics (Utilization, Saturation, Errors) for diagnosis! |
| **Incident Response** | Starts reading code and debugging the root cause while checkout is 100% down! | **Mitigates FIRST** (rollback deploy, flip feature flag, shed load, shift regional traffic) to stop customer impact in minutes — *then* investigates root cause systematically! |
| **Performance Profiling** | Guesses *"maybe it's GC or a slow DB query?"* and tries random config tweaks. | Measures first with **Distributed Traces (OpenTelemetry)**, **CPU/Alloc/Lock Flamegraphs**, and Linux saturation checks (`vmstat`, `iostat`, `ss`, `EXPLAIN ANALYZE`)! |
| **Postmortems** | Concludes *"engineer made a typo — be more careful next time."* | Writes **Blameless Postmortems** that eliminate the *class* of failure structurally (canary rollouts, automated schema lock timeouts, circuit breakers, load tests). |

---

## 2. Core Mechanics & Mental Models

### 2.1 The 3 Pillars of Observability — Used Together, Not Separately

1. **Metrics (Fast, Cheap, Aggregated — *"Something is broken!"*):**
   - **RED Method (For Services):** **R**ate (RPS), **E**rrors (5xx %), **D**uration (**histograms for p50/p95/p99** — NEVER average latency, which hides catastrophic tail spikes!).
   - **USE Method (For Resources — CPU, RAM, Disk, Network, Thread Pools):** **U**tilization, **S**aturation (queue length!), **E**rrors.
   - **Cardinality Trap:** Putting high-cardinality labels like `user_id` or `request_id` on Prometheus metrics explodes time-series memory and crashes your monitoring stack! Keep high-cardinality IDs in **Logs & Traces**!
2. **Distributed Traces (OpenTelemetry — *"WHICH hop is slow?"*):**
   - Propagates a `traceparent` (`trace_id`, `span_id`) HTTP/gRPC header across every microservice, cache, queue, and DB query.
   - **Tail-Based Sampling (Senior Scale Trick):** At 100K RPS, storing 100% of traces costs a fortune; storing a random 1% head-sample misses rare 500 errors! **Tail-based sampling** buffers traces briefly in an OTel Collector and keeps **100% of errors & high-latency p99 traces** while sampling only 0.5% of boring 200 OK traces!
3. **Structured Logs (JSON with `trace_id` — *"WHY did that exact request fail?"*):**
   - Emit machine-parseable JSON carrying `trace_id`, `tenant_id`, `service`, `error_code` — NEVER log raw PII, passwords, Bearer tokens, or credit cards!

---

### 2.2 SLOs, Error Budgets & Multi-Window Burn-Rate Alerts

- **SLI (Indicator):** Measured ratio — e.g., `% of /checkout requests returning non-5xx in < 300ms`.
- **SLO (Objective):** Target — e.g., **`99.9%` over 30 days** (= **43.2 minutes** of allowed total downtime / error budget!).
- **Error Budget Policy:** While budget remains, ship fast! If a bad release burns >50% of the monthly budget in 1 day, freeze risky features and invest in reliability!
- **Why Burn-Rate Alerts Beat Static Thresholds:** Alerting if `5xx > 1%` for 5 minutes catches a rapid outage; alerting if `2%` of the monthly budget burns in 1 hour (`14.4× burn rate`) pages immediately on major incidents while ignoring harmless 3-second blips!

---

### 2.3 Tail-Latency Amplification ("The Tail at Scale")

Why does Google obsess over **p99** instead of median (**p50**)? Do the math!
Suppose an API page fans out to **$N = 50$ backend RPCs/shards** in parallel, and each individual shard has a great `99%` fast rate (`1%` chance of a slow 500ms p99 response):

$$P(\text{user hits at least ONE slow shard}) = 1 - (1 - 0.01)^{50} = 1 - 0.605 = \mathbf{39.5\%!}$$

Nearly **40% of your users** experience the p99 tail latency!
- **Senior Fixes:** (1) **Hedged Requests** (fire a backup read to a replica if the first doesn't reply by p95 — cuts tail latency 60%+ at only 5% extra load!), (2) **Tied Requests / Cancellation**, (3) **Partial Degradation** (if the non-critical "Recommendations" widget times out at 80ms, return the page without it instead of stalling checkout!).

---

### 2.4 The S.T.O.P. Incident Triage Playbook

```mermaid
flowchart LR
    S["1. STABILIZE FIRST<br/>(0–5 min)<br/>Stop bleeding! Rollback deploy,<br/>flip feature flag, shed load,<br/>drain bad AZ/region"] --> T["2. TRIAGE BY SIGNAL<br/>(5–15 min)<br/>What changed? Deploy/Config/Traffic?<br/>Check RED metrics + Traces +<br/>Downstream dependency health"]
    T --> O["3. OBSERVE & PROVE<br/>(15–30 min)<br/>Flamegraph / Lock Profile /<br/>EXPLAIN ANALYZE / Thread Dump<br/>Verify hypothesis with data!"]
    O --> P["4. PREVENT (Postmortem)<br/>Blameless 5-Whys +<br/>Structural fix (canary, timeout,<br/>circuit breaker, regression test)"]
```

---

### 2.5 Kubernetes Probes & Zero-Downtime Graceful Shutdown

Rolling deploys shouldn't drop a single HTTP 200 request — yet misconfigured Kubernetes probes and abrupt `SIGTERM` exits are one of the **top causes of mysterious 502/503 spikes during deployments**!

| Probe | What Failure Triggers | What It SHOULD Check | **The Production Disaster Trap** |
| :--- | :--- | :--- | :--- |
| **`startupProbe`** | Kills & restarts slow-booting container (disables liveness/readiness until it passes!). | App finished JVM warmup / model load / migrations. | Skipping `startupProbe` forces overly loose `livenessProbe` delays — or triggers infinite `CrashLoopBackOff` on slow boots! |
| **`readinessProbe`** | Removes Pod IP from Service `EndpointSlice` (stops new traffic; **does NOT restart pod!**). | Ready to serve traffic (warmed caches, local queue not overloaded, critical local state loaded). | Returning `200` too early sends traffic to half-initialized pods! |
| **`livenessProbe`** | **Kubelet `SIGKILL`s and restarts the container!** | Only whether the **process itself is deadlocked** (e.g., `/healthz` returns `200 OK` if event loop / main thread is alive!). | **CASCADING OUTAGE TRAP:** NEVER check Postgres or Redis inside `livenessProbe`! If Postgres blips for 10s, Kubelet kills & restarts ALL 100 healthy app pods simultaneously, creating a cold-start thundering herd that kills Postgres completely! |

#### The Kubernetes Rolling-Deploy 502 Race (And Exact 4-Step Fix!)
When Kubernetes terminates a Pod, **two things happen asynchronously in parallel**:
1. Kubelet sends `SIGTERM` to your container **immediately**.
2. The K8s Control Plane removes the Pod IP from `EndpointSlice` and notifies `kube-proxy` / AWS ALB / Envoy across every node — which takes **1–5 seconds to propagate!**

If your app immediately stops listening on `SIGTERM`, Envoy/ALB is still routing live requests to your dead port for 2–5 seconds → **burst of `502 Bad Gateway` errors on every deploy!**

```yaml
# Production-Hardened Kubernetes Graceful Shutdown & Probe Spec
spec:
  terminationGracePeriodSeconds: 45   # Must exceed preStop + max in-flight request drain!
  containers:
    - name: checkout-api
      startupProbe:
        httpGet: { path: /health/startup, port: 8080 }
        failureThreshold: 30
        periodSeconds: 2              # Allows up to 60s cold boot safely
      readinessProbe:
        httpGet: { path: /health/ready, port: 8080 }
        periodSeconds: 5
      livenessProbe:
        httpGet: { path: /health/live, port: 8080 }   # Process deadlock check ONLY — NO DB pings!
        periodSeconds: 10
        failureThreshold: 3
      lifecycle:
        preStop:
          exec:
            command: ["/bin/sh", "-c", "sleep 8"]     # Keeps serving while ALB/Envoy removes Pod IP!
```

**Exact Graceful Shutdown Sequence Inside Your App:**
1. **`preStop` sleeps 5–10s** (meanwhile Readiness fails and Envoy/ALB drains Pod IP cleanly from all nodes!).
2. App receives **`SIGTERM`** → stops accepting *new* connections (`server.Shutdown(ctx)`), sends HTTP/2 `GOAWAY` / `Connection: close`.
3. **Wait for in-flight requests to finish** (up to e.g. 25s) while keeping DB & Kafka clients **open**!
4. **Flush metrics/traces/buffered Kafka producers**, close DB connection pools cleanly, and exit `0` *before* `terminationGracePeriodSeconds` triggers a hard `SIGKILL`!

---

## 3. Reading Flamegraphs & Resource Signatures (Instant Diagnosis Matrix)

| Live Symptom | What It Usually Means | First Diagnostic Command / Profile |
| :--- | :--- | :--- |
| **p99 latency 10× higher, CPU flat at 15%** | **I/O Wait, Lock Contention, Connection Pool Exhaustion, or Downstream Timeout!** | Distributed Trace Waterfall + **Off-CPU / Lock Contention Profile** + DB pool wait queue metrics! |
| **CPU pegged at 100%, RPS dropped 50%** | Tight loop / ReDoS regex, GC thrashing, spinlock/thread thrashing, or heavy serialization. | **CPU Flamegraph** (`perf` / `async-profiler` / Go `pprof`) — look for wide flat plateaus! |
| **Memory climbs linearly every hour → OOMKilled** | **Unbounded in-memory cache/map**, unclosed HTTP bodies/goroutines, or leaked listeners! | **Heap Allocation Diff / Heap Dump** (`jmap`/Eclipse MAT or `go tool pprof -alloc_space` + goroutine count!). |
| **Sudden 502 / 504 at L7 Proxy, App logs show ZERO errors** | **Keep-Alive idle timeout mismatch** (app closed idle conn before LB did!), Accept Queue drop, or OOMKilled pod before response flushed! | Check L7 proxy upstream reset codes (`UC`/`URX` in Envoy) + `dmesg` (OOM killer) + `netstat -s` listen overflows! |

---

## 4. The Gauntlet (Live Production Debugging Interviews)

### Question 1: p99 Latency Jumped From 40ms to 2,100ms — Yet CPU, RAM, and DB CPU Are All Under 25%!
**Prompt (Google / Meta / Amazon Debugging Round):** *Checkout p99 suddenly jumped to 2.1 seconds after traffic rose 30%. App CPU is 20%, Postgres CPU is 18%, Redis is 5%. Walk me through how you find the bug in 5 minutes.*

- **Model L5 Walkthrough:**
  1. **Hypothesis From Signature (Low CPU + High Latency = Waiting on a Limited Resource!):** Almost always **Pool Exhaustion** (DB connection pool, HTTP client pool, worker thread pool) OR **Row/Application Lock Contention** OR **DNS/TCP Accept Queue stall**!
  2. **Step 1 — Open a Slow Distributed Trace (`duration > 2s`):** See *which exact span* ate the 2,000ms!
  3. **Case A (Time spent *before* SQL runs):** Check DB connection pool metrics (`active == max_size`, `wait_queue_time = 1,980ms`)! A downstream slow query or leaked connection (`connection not closed in finally`) starved the 20-connection pool!
  4. **Case B (Time spent *inside* 1 SQL `UPDATE`):** Check `pg_stat_activity` for `wait_event_type = 'Lock'` — hundreds of transactions are queueing on a single **hot row lock** (or an `ALTER TABLE` lock queue!).
  5. **Case C (Time spent on outbound HTTP):** Check `MaxIdleConnsPerHost` / `TIME_WAIT` exhaustion or a slow third-party API missing a circuit breaker!

---

### Question 2: The Mysterious Sawtooth-Then-Crash Memory Leak (Java / Go)
**Prompt (Microsoft / Atlassian):** *Every 18 hours, your stateless microservice gets OOMKilled by Kubernetes (`Exit Code 137`). Memory climbs slowly and steadily from 1 GB → 8 GB despite constant RPS. How do you pinpoint the exact leak?*

- **Model L5 Walkthrough:**
  1. **Immediate Stabilization:** Temporarily raise pod memory headroom or enable graceful rolling recycle while capturing forensic data (don't blindly restart before grabbing a heap snapshot!).
  2. **Forensic Capture:** Take **two Heap Snapshots** 30 minutes apart (`pprof /debug/pprof/heap` in Go, `jcmd GC.heap_dump` in Java) + check live **goroutine / thread count** (`pprof/goroutine`)!
  3. **Diff the Two Snapshots (`pprof -base heap1.pb.gz heap2.pb.gz`):** Look exclusively at objects whose retained size grew monotonically!
  4. **Top 4 Production Culprits:**
     - Unbounded `ConcurrentHashMap` / `map` cache missing eviction/TTL (e.g., per-IP rate-limiter buckets!).
     - **Leaked Goroutines / Threads** blocked forever sending on an unbuffered channel with no `ctx.Done()`!
     - `ThreadLocal` values in Java thread pools never cleared via `.remove()` in `finally`!
     - Retaining tiny slices of giant backing arrays/buffers in Go (`sub := hugeBuf[:10]` pins the entire 10 MB `hugeBuf` in RAM!).

---

### Question 3: Intermittent 502 Bad Gateway Errors Right After Deploying Behind AWS ALB / Envoy
**Prompt:** *Load tests show 0.5% random `502 Bad Gateway` errors at the L7 Load Balancer, yet the backend app logs show zero 500s and healthy CPU. What classic networking race is happening?*

- **Model L5 Walkthrough:**
  - **The Keep-Alive Timeout Race!** Suppose the backend app (Node/Go/Spring) closes idle HTTP keep-alive connections after **5 seconds**, while the L7 Load Balancer's idle pool timeout is **60 seconds**.
  - At `t = 5.000s`, the backend sends `TCP FIN` to close the idle socket at the exact millisecond the Load Balancer sends a brand-new HTTP request down that same socket → backend replies `TCP RST` → LB returns **`502 Bad Gateway`**!
  - **Fix:** Always configure the **Backend Server's Keep-Alive Idle Timeout to be STRICTLY GREATER than the Load Balancer's Idle Timeout** (e.g., LB = `60s`, Backend = `65s–75s`) so the Load Balancer always closes idle connections first cleanly!

---

### Question 4: Why Did Our 1% Canary Deploy Take Down 100% of Production?
**Prompt:** *A team rolled out a new feature to just 1% of pods (1 canary pod out of 100). Within 4 minutes, all 100 pods went down. How is that possible, and how do you prevent it?*

- **Model L5 Walkthrough:**
  - **Shared Blast-Radius Dependencies!** Even 1% of stateless pods can destroy 100% of production if the canary:
    1. Ran a **shared DB schema migration** (`ALTER TABLE` lock queue!).
    2. Wrote a **corrupted/incompatible schema into shared Redis/Kafka** that crashes the other 99 pods when they deserialize it!
    3. Triggered a **query bug** (missing `WHERE` clause / infinite retry loop) that pegged the **shared Primary Database** at 100% CPU!
  - **Structural Prevention:** Expand-and-contract forward/backward compatible serialization (Protobuf), **Cell-Based Canary Isolation** (canary runs in a tiny dedicated cell first!), strict DB statement timeouts + per-pod query budgets, and automated rollback triggered by shared-DB CPU/latency SLOs!

---

### Question 5: Designing an Automated Chaos / Load-Testing Strategy Before Black Friday
**Prompt (Amazon L6):** *Traffic will spike 10× next month. How do you prove your architecture will survive — not just guess?*

- **Model L5 Walkthrough:**
  1. **Shadow Traffic Replay (Production-Realistic Mix):** Mirror live production read traffic (multiplied 5×–10×) to a staging cluster — synthetic uniform load tests miss real **power-law hot keys**!
  2. **Find the Breaking Point Deliberately:** Ramp until the first bottleneck saturates (DB connections? Redis shard? NAT gateway? Ephemeral ports?), fix it, and repeat until headroom is **2× projected peak**.
  3. **Verify Graceful Degradation (GameDays):** Intentionally kill Redis, inject 500ms latency on a non-critical downstream, and fail over the DB Primary during business hours to verify **Circuit Breakers, Load Shedding, and Fallback Paths** actually work under fire!

---

### Chapter 22 Quick-Reference Checklist
- [ ] Do I alert on **SLO Error-Budget Burn Rate** (RED metrics) instead of noisy CPU spikes, and avoid high-cardinality metric labels?
- [ ] In live incidents, do I always **Stabilize/Mitigate FIRST** before deep-diving root cause?
- [ ] Can I diagnose low-CPU/high-latency spikes, OOM heap diffs, and L7 Keep-Alive 502 races systematically?
- [ ] Do I know how **Tail-Latency Amplification** works ($1 - 0.99^{50} \approx 40\%$) and how Hedged Requests + Partial Degradation mitigate it?
- [ ] Do I keep external DB/Redis checks OUT of Kubernetes `livenessProbe` and always pair `preStop` sleep + `SIGTERM` request draining for zero-downtime deploys?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Alerting & Pillars:** Page strictly on **SLO Error-Budget Burn Rate (RED metrics)**; never put high-cardinality `user_id` in Prometheus labels; use **Tail-Based OTel Trace Sampling** (100% errors/p99!).
- **S.T.O.P. Triage:** **S**tabilize FIRST (rollback, flag flip, shed load) → **T**riage by signal → **O**bserve & prove (Trace / Flamegraph / Heap Diff / Lock Profile) → **P**revent via Blameless Postmortem.
- **Tail Amplification:** $P(\text{slow}) = 1 - (1 - p)^N$ ($N=50, p=1\% \implies 39.5\%$ slow!). Mitigate with **Hedged Requests @ p95** (with retry budget!) and **Partial Degradation**.
- **K8s Zero-Downtime:** `startupProbe` for slow boot; `readinessProbe` for traffic routing; `livenessProbe` for **process deadlock ONLY (NO DB pings!)**; `preStop` sleep + `SIGTERM` drain + Backend Keep-Alive > LB Idle Timeout!
