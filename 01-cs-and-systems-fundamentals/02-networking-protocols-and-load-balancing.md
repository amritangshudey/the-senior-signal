# Chapter 2: Networking, Protocols & Load Balancing

> *"The network is not a reliable pipe with zero latency. Every 'simple RPC call' traverses DNS caches, kernel SYN queues, TLS state machines, TCP congestion windows, and load balancers — and every one of those layers can silently destroy your p99."*

---

> **30-Second Real-World Hook:** A team migrated an internal REST API to gRPC behind a Kubernetes `ClusterIP` L4 service and scaled from 2 pods to 10 pods during a Black Friday surge — yet the original 2 pods stayed pegged at 98% CPU while 8 brand-new pods sat completely idle. Why? **HTTP/2 multiplexes all RPCs onto one persistent TCP connection**, and L4 load balancers only balance new connections!

## 1. The Interview Signal

Networking shows up everywhere in Senior interviews: System Design ("handle 5M global RPS"), Debugging ("why did p99 jump 40ms?"), and Architecture ("gRPC vs REST vs WebSockets", "L4 vs L7 Load Balancers").

| Topic | Mid-Level Answer (L4) | **Senior Strong-Hire Answer (L5)** |
| :--- | :--- | :--- |
| **TCP vs. UDP** | "TCP is reliable and ordered; UDP is fast and unreliable." | Explains *how* TCP costs latency (3-way handshake, Slow Start CWND, Head-of-Line blocking, `TIME_WAIT` port exhaustion) and why **QUIC / HTTP/3** builds reliability & multiplexing *on top of UDP* to eliminate TCP HoL blocking. |
| **HTTP/1.1 → 2 → 3** | "HTTP/2 is faster because it multiplexes requests." | Explains binary framing + single TCP connection, identifies **TCP-level HoL blocking** under packet loss, and spots the **gRPC + L4 Load Balancer skew trap** in Kubernetes! |
| **Load Balancing** | "Put a load balancer in front of app servers using Round Robin." | Contrasts **L4 (NAT / DSR / Maglev)** vs. **L7 (Envoy / TLS termination / path routing)**, explains why Round Robin fails under heterogeneous request cost, and recommends **Power of Two Choices (P2C) + Least Outstanding Requests**. |
| **Real-Time Comms** | "Use WebSockets for real-time updates." | Compares **SSE vs. WebSockets vs. gRPC streaming vs. Long Polling** across directionality, proxy/firewall friendliness, stateful connection draining during deploys, and reconnection storms. |

---

## 2. Core Mechanics & Mental Models

### 2.1 Anatomy of a Connection: DNS, Kernel Queues & Handshakes

Before a single byte of your JSON or Protobuf reaches your application code, the request runs an obstacle course:

```
Client                          Edge / Server Kernel                        App Process
  │                                      │                                       │
  ├── 1. DNS Lookup (Cache → Recursive → Authoritative) ──► IP (e.g. Anycast)    │
  │                                      │                                       │
  ├── 2. TCP SYN ───────────────────────►│ Enqueue in SYN Queue (half-open)      │
  │◄──── TCP SYN-ACK ────────────────────┤                                       │
  ├── 3. TCP ACK ───────────────────────►│ Move to Accept Queue (ESTABLISHED)    │
  │                                      │◄────────── accept() syscall ──────────┤
  │                                      │                                       │
  ├── 4. TLS 1.3 ClientHello (+KeyShare)►│ (1-RTT! Cert + Finished returned)     │
  │◄──── ServerHello + Cert + Finished ──┤                                       │
  ├── 5. HTTP Request (with TLS Finish)─►├───────────► read() ──────────────────►│
```

#### Production Failure Point #1: SYN Queue & Accept Queue Overflows
Linux maintains **two kernel queues** per listening socket:
1. **SYN Queue (`tcp_max_syn_backlog`):** Holds connections that sent `SYN` and are waiting for final `ACK`. Targeted by SYN Flood DDoS attacks (mitigated via **SYN Cookies**).
2. **Accept Queue (`somaxconn` / `listen(backlog)`):** Holds completed 3-way handshakes waiting for your app thread to call `accept()`.
   - **What happens when your app is slow to call `accept()` (e.g., GC pause or overloaded event loop)?** The Accept Queue fills up, Linux **silently drops incoming `ACK`s**, clients retransmit after 1 second (exponential backoff: 1s → 3s → 7s!), and your p99 jumps from 10ms to **1,010ms** even though app processing time is still 5ms!

---

### 2.2 TCP Internals That Bite Senior Engineers in Production

You don't need to memorize RFC byte offsets, but you **must** know four TCP behaviors that cause real outages:

1. **Flow Control (`RWND`) vs. Congestion Control (`CWND`):**
   - **Flow Control (Receiver-driven):** Protects a slow *receiver* from buffer overflow via the advertised Receive Window (`RWND`).
   - **Congestion Control (Network-driven):** Protects the *network routers* from packet collapse via Congestion Window (`CWND`). Effective bytes in flight = `min(RWND, CWND)`.
   - **Slow Start Penalty:** A fresh TCP connection starts with `CWND = 10 segments (~14 KB)`. Even on a 10 Gbps link, a new connection cannot burst immediately — it takes multiple RTTs to ramp up! **This is why persistent connection pools are mandatory between microservices.**
   - **Cubic vs. BBR:** Classic TCP (Cubic) treats packet loss as congestion and halves `CWND` (hurting high-BDP WAN links with occasional random loss). **Google's BBR** estimates actual bottleneck bandwidth and minimum RTT, keeping pipes full with minimal bufferbloat.

2. **Nagle's Algorithm + TCP Delayed ACK (The Infamous 40ms Latency Cliff):**
   - *Nagle's Algorithm* buffers tiny outgoing writes until either an MSS (1460 B) is full or the previous packet is ACKed.
   - *Delayed ACK* waits up to **40ms (Linux) / 200ms (Windows)** hoping to piggyback the ACK on a reply.
   - If your app does two small `write()` calls before reading (e.g., HTTP header then body), Nagle waits for an ACK while the receiver waits for more data → **40ms deadlock on every single request!**
   - **Fix:** Always set **`TCP_NODELAY`** on low-latency RPC/HTTP/DB sockets (and buffer writes in user space instead).

3. **`TIME_WAIT` & Ephemeral Port Exhaustion:**
   - Whichever side initiates `close()` enters **`TIME_WAIT`** for **2 × MSL (60 seconds on Linux)** to ensure delayed packets from the old connection don't corrupt a new connection on the same 4-tuple `(src_ip, src_port, dst_ip, dst_port)`.
   - An outbound client making short-lived HTTP calls to one backend IP only has ~28,000–60,000 ephemeral source ports (`ip_local_port_range`). At **1,000 new connections/sec**, you exhaust all 60,000 ports in 60 seconds and crash with **`EADDRNOTAVAIL`**!
   - **Fix:** **HTTP Keep-Alive / Connection Pooling** (reuse sockets!). Secondarily, widen ephemeral port range or use multiple backend IPs. (Be careful with `tcp_tw_recycle` — it was removed in Linux 4.12 because it breaks NAT!)

---

### 2.3 TLS 1.3 & Protocol Evolution (HTTP/1.1 → HTTP/2 → HTTP/3)

#### TLS 1.2 vs. TLS 1.3
- **TLS 1.2:** Costs **2 full RTTs** after TCP handshake before the first HTTP byte flies.
- **TLS 1.3:** Cuts handshake to **1 RTT** (client guesses key-exchange parameters in `ClientHello`), removes weak cipher suites, mandates Forward Secrecy (ECDHE), and supports **0-RTT session resumption** (sends encrypted HTTP data on the very first packet — **Senior Catch:** 0-RTT data is vulnerable to **replay attacks**, so only allow it for strictly **idempotent** requests like `GET`, never `POST /pay`!).

#### HTTP/1.1 vs. HTTP/2 vs. HTTP/3 (QUIC)

```
HTTP/1.1 (Pipelining broken → 6 TCP conns/origin)
  Conn 1: [ Req A ]──►[ Resp A ]──►[ Req B ]──►[ Resp B ]   (Application HoL Blocking)

HTTP/2 (Single TCP conn, multiplexed binary streams)
  Conn 1: [Stream1-F1][Stream2-F1][Stream1-F2][Stream3-F1]
          ▲ If ONE TCP packet drops, Kernel stalls ALL streams until retransmit! (TCP HoL Blocking)

HTTP/3 / QUIC (UDP + Integrated TLS 1.3 + Independent Streams)
  UDP:    Stream 1: [Pkt 1]──[LOST!]──(only Stream 1 pauses!)
          Stream 2: [Pkt 1]──[Pkt 2]──► Delivered immediately!
          + Connection ID survives Wi-Fi → 5G IP change (Connection Migration!)
```

| Feature | HTTP/1.1 | HTTP/2 | HTTP/3 (QUIC) |
| :--- | :--- | :--- | :--- |
| **Transport** | TCP | TCP | **UDP** (reliability in user space) |
| **Handshake (Cold)** | TCP (1) + TLS 1.3 (1) = **2 RTT** | **2 RTT** | **1 RTT** (0-RTT resumed) |
| **Multiplexing** | No (1 req/conn at a time) | Yes (single TCP conn) | Yes (independent streams) |
| **Head-of-Line Blocking** | Both HTTP & TCP | **TCP layer only** | **None across streams** |
| **Header Compression** | None (verbose text) | HPACK | QPACK |
| **Mobile Roaming** | Breaks on IP change | Breaks on IP change | **Survives Wi-Fi ↔ 5G** (64-bit Conn ID) |

---

### 2.4 API & Real-Time Communication Protocols

| Protocol | Direction | Transport / Format | Best For | Operational Sharp Edge |
| :--- | :--- | :--- | :--- | :--- |
| **REST (JSON)** | Request-Response | HTTP/1.1 or 2, JSON | Public APIs, browser clients, cacheable reads (`GET` + CDN). | Verbose serialization; weak schema enforcement without OpenAPI. |
| **gRPC** | Unary + Bi-Di Streaming | HTTP/2 + Protobuf (binary) | High-throughput internal microservice-to-microservice RPCs. | **L4 Load Balancers do NOT balance individual gRPC calls!** Requires L7 LB (Envoy) or client-side LB. |
| **SSE (Server-Sent Events)** | **Server → Client** (1-way) | Plain HTTP (chunked stream) | Live feeds, notifications, **LLM token streaming**, dashboards. | Built-in auto-reconnect (`Last-Event-ID`), firewall-friendly; 6-conn limit if accidentally served over HTTP/1.1. |
| **WebSockets** | **Full-Duplex** (Bi-Di) | HTTP Upgrade → persistent TCP frames | Chat apps, multiplayer games, collaborative editing. | **Stateful connections!** Complicates rolling deploys (draining), requires sticky routing or a Pub/Sub backplane (Redis/Kafka) across gateway nodes. |

#### API & Protobuf Wire Evolution (Zero-Downtime Compatibility)
During rolling deployments, **v1 and v2 servers run simultaneously** and talk to each other over gRPC/HTTP/Kafka. Breaking wire compatibility turns a routine deploy into a fleet-wide outage.

- **Protobuf Encodes Field *Numbers* (Tags), NOT Field Names:** On the wire, a message is a sequence of `(field_number, wire_type, payload)` tuples (`varint`, `64-bit`, `length-delimited`).
  - **SAFE Changes:** Adding a new optional field with a **brand-new tag number**; renaming a field in `.proto` (safe on binary wire, **BREAKING for ProtoJSON/REST**!); moving a field into a brand-new `oneof` only if backward readers don't rely on presence semantics.
  - **CATASTROPHIC (Breaking) Changes:** **Reusing a deleted tag number** (old messages in Kafka/caches deserialize garbage into the new type!), changing wire type (e.g., `int32` → `string`, or `int32` → `sint32` ZigZag encoding!), changing `singular` ↔ `repeated` for non-packable types.
  - **Mandatory Hygiene:** Always declare **`reserved 4, 9 to 11; reserved "legacy_tax";`** when retiring fields, and always make enum value `0` an explicit `*_UNSPECIFIED = 0` so missing fields aren't silently misread as a real business state (like `STATUS_PAID = 0`!).

```protobuf
syntax = "proto3";
package payments.v1;

message ChargeRequest {
  reserved 4;                    // NEVER reuse retired field tag #4!
  reserved "amount_dollars";     // Protects ProtoJSON clients from accidental name reuse

  string idempotency_key = 1;
  int64  amount_minor    = 2;    // Minor units (cents) — safe evolution from float
  string currency        = 3;
  string merchant_ref    = 5;    // Safe additive optional field (old servers safely ignore!)
}
```

- **REST Versioning & Evolution:** Prefer **additive, backward-compatible evolution** (ignore unknown JSON fields, never remove/rename/change types in place) over proliferating `/v1`, `/v2`, `/v3` URLs. Reserve major URL versions strictly for fundamental resource-model breaks, paired with `Deprecation` & `Sunset` HTTP headers and automated contract testing (`buf breaking` / OpenAPI diff in CI!).

---

### 2.5 Load Balancing Architecture: L4 vs. L7 & Algorithms

At Tier-1 scale (Google, Cloudflare, Meta, Atlassian), you almost never use a single load balancer tier. You stack **Global DNS/Anycast → L4 Load Balancers → L7 Proxies → App Servers**.

```mermaid
flowchart LR
    User["Global Clients"] -- "Anycast BGP / GeoDNS" --> Edge["Edge L4 LB Fleet<br/>(Maglev / IPVS + DSR)<br/>10M+ RPS, stateless/consistent hash"]
    Edge --> L7A["L7 Proxy (Envoy)<br/>TLS Termination, Auth,<br/>Path Routing, Rate Limit"]
    Edge --> L7B["L7 Proxy (Envoy)"]
    L7A -- "HTTP/2 Pool + P2C" --> App1["App Pod 1"]
    L7A --> App2["App Pod 2"]
    L7B --> App2
    L7B --> App3["App Pod 3"]
```

#### L4 (Transport Layer) vs. L7 (Application Layer)
- **L4 Load Balancer (TCP/UDP):** Inspects only IP + Port (4-tuple). Does **not** terminate TLS or parse HTTP. Blazing fast (millions of packets/sec per box using kernel bypass like **XDP/DPDK**).
  - **Direct Server Return (DSR):** Request flows `Client → L4 LB → Backend`, but the Backend responds **directly** to the Client (bypassing the LB!). Because HTTP responses (video, HTML, JSON) are often 10x–100x larger than requests, DSR multiplies L4 LB capacity by an order of magnitude.
  - **Consistent Hashing (Google Maglev):** Each L4 LB hashes the 5-tuple to the same backend *without* sharing connection state across L4 boxes — so if an L4 node dies and BGP reroutes packets to another L4 node, active TCP connections **don't break**!
- **L7 Load Balancer / Reverse Proxy (Envoy, Nginx, ALB):** Terminates TCP & TLS, inspects HTTP headers, URLs, cookies, and gRPC frames. Maintains *separate* connection pools to backends. Essential for canary routing, per-route rate limiting, retries, auth, and **gRPC per-request balancing**.

#### Load Balancing Algorithms — Why Round Robin Fails in Production
- **Round Robin:** Assumes all servers are identical and all requests cost the same. In reality, one request might be a 1ms cache hit and the next a 500ms report query — or one pod might be in a GC pause!
- **Least Connections / Least Outstanding Requests:** Sends traffic to the least busy server. *Trap:* If a brand-new server boots up or a broken server starts returning `500 Internal Server Error` in 0.2ms, it has 0 active connections and becomes a **black hole** that sucks in 100% of traffic! (Mitigate with **outlier detection / circuit breaking** + slow-start warm-up.)
- **Power of Two Choices (P2C — Industry Gold Standard in Envoy/Linkerd/NGINX):** Pick **2 random healthy backends** and route to the one with fewer active requests (or lower EWMA latency). Mathematically reduces max load from $O(\log N / \log \log N)$ to **$O(\log \log N)$** — near-optimal load balance with $O(1)$ CPU and **zero herd behavior** across multiple independent L7 proxies!
- **Consistent Hashing (Bounded Loads):** Routes requests with the same key (e.g., `user_id` or `document_id`) to the same backend to maximize **in-memory local cache hit rate** (Chapter 4 covers virtual nodes and bounded-load balancing in depth).

---

## 3. Worked Production Examples & Code

### Example 1: Back-of-the-Envelope Latency Budget (Cold vs. Warm)
Suppose a user in New York calls an API hosted in US-West (`RTT = 70 ms`):

| Stage | Cold Connection (HTTP/1.1 + TLS 1.2) | Cold Connection (HTTP/3 / QUIC) | **Warm Pooled Connection** (or Edge PoP at 10ms RTT) |
| :--- | :--- | :--- | :--- |
| DNS Lookup (uncached) | 30 ms | 30 ms | 0 ms (cached) |
| TCP Handshake (1 RTT) | 70 ms | 0 ms (merged!) | 0 ms (reused) |
| TLS Handshake | 140 ms (2 RTT) | 70 ms (1 RTT) | 0 ms (reused) |
| HTTP Request + Server (15ms) | 85 ms | 85 ms | 25 ms (Edge PoP + Origin) |
| **Total Time-to-First-Byte** | **325 ms** | **185 ms** | **25 ms** |

> **System Design Takeaway:** Terminating TCP & TLS at a nearby **Edge PoP (Cloudflare / CloudFront / Google Front End)** turns 2–3 cross-continent 70ms handshakes into 10ms local handshakes, and forwards requests over persistent, pre-warmed HTTP/2 tunnels to origin!

---

### Example 2: Production-Hardened HTTP Client in Go (Preventing Port Exhaustion & Hanging Goroutines)

Go's default `http.Client` has **no timeout** and sets `MaxIdleConnsPerHost = 2`! In a microservice calling a downstream API at 500 RPS, Go opens and closes 498 TCP connections every second → instant `TIME_WAIT` port exhaustion!

```go
package httpclient

import (
	"net"
	"net/http"
	"time"
)

// NewProductionClient configures connection pooling and layered timeouts
// to prevent FD leaks, TIME_WAIT exhaustion, and cascading hangs.
func NewProductionClient() *http.Client {
	transport := &http.Transport{
		DialContext: (&net.Dialer{
			Timeout:   2 * time.Second,  // Fail fast if backend is unreachable
			KeepAlive: 30 * time.Second, // OS-level TCP keepalive probes
		}).DialContext,

		// CRITICAL: Default MaxIdleConnsPerHost is 2!
		// Size this to match your expected peak concurrency per downstream host.
		MaxIdleConns:          500,
		MaxIdleConnsPerHost:   100,
		MaxConnsPerHost:       200, // Caps blast radius if downstream slows down
		IdleConnTimeout:       90 * time.Second,

		TLSHandshakeTimeout:   2 * time.Second,
		ResponseHeaderTimeout: 3 * time.Second, // Guards against slow-drip servers
		ForceAttemptHTTP2:     true,
	}

	return &http.Client{
		Transport: transport,
		Timeout:   5 * time.Second, // End-to-end hard deadline (can also use ctx)
	}
}
```

> **Go-Specific Bonus Trap:** Even with this client, if you don't **drain and close `resp.Body`** (`io.Copy(io.Discard, resp.Body); resp.Body.Close()`), Go refuses to return the TCP connection to the idle pool — silently defeating connection reuse!

---

## 4. The Gauntlet (Tier-1 Interview Questions)

### Question 1: The gRPC + Kubernetes L4 Load Balancer Skew Bug
**Prompt:** *Your team migrated an internal service from REST (HTTP/1.1) to gRPC (HTTP/2) behind a Kubernetes `ClusterIP` service (kube-proxy / L4). We scaled the backend from 2 pods to 10 pods during a traffic spike, yet the original 2 pods stay pegged at 95% CPU while the 8 new pods sit at 0%. What happened, and how do you fix it?*

- **What the Interviewer Is Probing:** Deep understanding of HTTP/2 connection multiplexing vs. L4 vs. L7 load balancing.
- **Model L5 Walkthrough:**
  1. **Root Cause:** An L4 Load Balancer balances **TCP connections**, not individual RPC requests. With HTTP/1.1, clients opened many short-lived connections that spread across pods. With **gRPC over HTTP/2**, each client opens **one long-lived persistent TCP connection** and multiplexes thousands of RPCs over it. When the 8 new pods came online, existing clients stayed pinned to their already-established TCP connections on the original 2 pods!
  2. **Three Production Fixes (Compare Trade-offs):**
     - **Option A — L7 Proxy / Service Mesh (Envoy / Istio / Linkerd):** Terminates HTTP/2 and balances *individual RPC streams* across all 10 pods using P2C. Best operational ergonomics, slight extra network hop (~0.5–1ms).
     - **Option B — Client-Side Load Balancing (Headless K8s Service / xDS):** Client resolves all pod IPs (via DNS or xDS control plane), opens connections to all 10 pods, and balances locally. Zero extra hop (lowest latency), but couples LB logic into every language SDK.
     - **Option C — Server-Side `MaxConnectionAge` (Quick Mitigation):** Configure the gRPC server to gracefully send an HTTP/2 `GOAWAY` frame every ~5 minutes so clients periodically reconnect and pick up newly scaled pods. *(Great band-aid, not instant for sudden spikes.)*
- **Red Flags:** Saying "switch to Round Robin on the L4 LB" (doesn't help existing connections!) or "disable HTTP/2."

---

### Question 2: Sudden `EADDRNOTAVAIL` Under Load
**Prompt:** *A newly deployed API aggregator calls a payment microservice at 2,500 RPS. After ~20 seconds of load testing, requests start failing with `Cannot assign requested address` (`EADDRNOTAVAIL`). CPU and RAM are below 20%. Diagnose and fix.*

- **Model L5 Walkthrough:**
  1. **Diagnosis:** Check `ss -s` or `netstat -tan | awk '{print $6}' | sort | uniq -c`. You will see ~28,000–60,000 sockets stuck in **`TIME_WAIT`**!
  2. **Why:** The aggregator is not reusing connections (missing HTTP Keep-Alive, `Connection: close` header, un-drained response body, or creating a fresh `http.Client` per request). Each request burns an ephemeral port `(src_ip, src_port, dst_ip, 443)` and locks it in `TIME_WAIT` for 60 seconds. `2,500 conn/s × 60s = 150,000 ports needed > ~28,232 default Linux ephemeral ports`!
  3. **Fix:**
     - **Primary (App Layer):** Reuse a singleton `http.Client` with HTTP Keep-Alive / HTTP/2 multiplexing and a properly sized idle pool (`MaxIdleConnsPerHost`). Properly drain and close response bodies.
     - **Secondary (OS Tuning if truly massive unique connections):** Expand `net.ipv4.ip_local_port_range = 1024 65535`, enable `net.ipv4.tcp_tw_reuse = 1` (for outbound connections with TCP timestamps enabled).
- **Interviewer Curveball:** *"What if the error was `EMFILE: Too many open files` instead?"*
  - **L5 Answer:** That's **File Descriptor (FD) exhaustion** (`ulimit -n`, often defaulting to 1,024!). Sockets are FDs; raise `nofile` limit (`LimitNOFILE=65535`) AND check for unclosed response bodies/sockets leaking FDs (stuck in `CLOSE_WAIT` means *our* app forgot to call `close()` after the remote peer closed!).

---

### Question 3: Explain Every Millisecond of `https://api.acme.com/orders` — And Where p99 Spikes Hide
**Prompt:** *Walk me through what happens from client call to response, and name 4 distinct network-layer causes of tail-latency (p99) spikes.*

- **Model L5 Walkthrough (Concise & High-Signal):**
  - Path: App → DNS cache / resolver → Socket create → TCP 3-way handshake (SYN/Accept queues) → TLS 1.3 handshake → HTTP/2 request frame → Anycast/L4 LB → L7 Proxy → Backend → Response back.
  - **4 Real p99 Culprits:**
    1. **DNS TTL Expiration + Recursive Lookup Miss** (and Linux `ndots:5` in Kubernetes triggering 4 failed search-domain lookups before the real FQDN!).
    2. **TCP Packet Loss & Retransmission Timeout (RTO):** Even 0.1% packet loss triggers 200ms+ RTO pauses and stalls all streams on an HTTP/2 connection (TCP HoL blocking).
    3. **Accept Queue Overflow / SYN Drop:** Triggers 1-second initial TCP SYN retry backoff.
    4. **Nagle + Delayed ACK Interaction:** Adds a deterministic 40ms stall on multi-write RPCs missing `TCP_NODELAY`.
    5. *(Bonus)* **Connection Pool Exhaustion:** Request waits in the client's connection pool queue before even hitting the wire!

---

### Question 4: Designing a Global 5M RPS Edge Ingress Layer
**Prompt:** *You're building the front door for a global SaaS product (like Jira or Google Docs) serving 5M RPS across North America, Europe, and APAC. How do you route and balance traffic reliably?*

- **Model L5 Walkthrough:**
  1. **Edge Routing:** Use **BGP Anycast** (single IP announced from 50+ global Edge PoPs; internet routers naturally send users to the topologically nearest PoP) combined with **GeoDNS** for regional steering and failover.
  2. **Edge L4 Tier:** Stateless/Consistent-Hash L4 fleet (**Maglev / Katran via XDP**) using **ECMP** from border routers and **DSR** where applicable. Survives individual L4 machine crashes without breaking TCP sessions.
  3. **Edge L7 Tier (Envoy):** Terminates TLS 1.3 / HTTP/3 close to the user (saves 100–200ms of handshake RTT!). Handles WAF/DDoS, auth token verification, rate limiting, and routes over persistent, pre-warmed HTTP/2/gRPC tunnels across private backbone links to the nearest healthy regional cluster.
  4. **Regional Balancing & Resilience:** Use **Power of Two Choices (P2C) + EWMA latency**, **Outlier Detection** (eject pods returning 5xx), **Adaptive Concurrency Limits / Load Shedding** (fail fast with `503` + `Retry-After` rather than letting queues grow to infinity), and **Zone-Aware Routing** (prefer pods in the same Availability Zone to avoid cross-AZ latency and cloud egress charges!).

---

### Question 5: Choosing the Right Real-Time Protocol (With Proxy & Deployment Reality)
**Prompt:** *Pick a protocol for: (a) Streaming tokens from an LLM chat API, (b) A multiplayer Google Docs collaborative editor, (c) Internal billing-to-ledger microservice calls.*

- **Model L5 Walkthrough:**
  - **(a) LLM Token Streaming → Server-Sent Events (SSE over HTTP/2):** Strictly unidirectional (server → client) after the initial `POST`. Works seamlessly through corporate firewalls/CDNs, supports standard HTTP headers/auth, built-in reconnection, zero WebSocket statefulness overhead.
  - **(b) Collaborative Editor → WebSockets (with fallback / QUIC WebTransport):** High-frequency bidirectional frames (keystrokes, cursors, presence, CRDT/OT deltas) where HTTP header overhead per keystroke is unacceptable. *Senior operational plan:* Terminate WebSockets at a horizontally scaled **Connection Gateway** tier backed by a distributed Pub/Sub (Redis Streams / Kafka / NATS) keyed by `doc_id`, and drain connections with **jittered reconnects** during deployments to avoid a thundering-herd reconnect storm!
  - **(c) Internal Billing → Ledger → gRPC (HTTP/2 + Protobuf + mTLS):** Strong schema contract (Protobuf backwards/forwards compatibility), compact binary payload, built-in deadline propagation across hops (critical to prevent zombie work after caller timeouts!), and strict L7 load balancing via Envoy.

---

### Chapter 2 Quick-Reference Checklist
- [ ] Can I explain SYN Queue vs. Accept Queue overflows and `TIME_WAIT` vs. `CLOSE_WAIT`?
- [ ] Do I know why HTTP/2 still has Head-of-Line blocking (TCP layer) and how HTTP/3 (QUIC) fixes it?
- [ ] Can I explain why L4 load balancers cause traffic skew with gRPC/HTTP/2 and name 3 fixes?
- [ ] Do I know why Power of Two Choices (P2C) + Least Outstanding Requests beats Round Robin?
- [ ] Do I instinctively ask about timeouts, connection pooling, `TCP_NODELAY`, and graceful connection draining?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Handshakes & HoL:** Cold HTTP/1.1+TLS1.2 = 3 RTT; HTTP/2+TLS1.3 = 2 RTT (still has **TCP HoL blocking**); HTTP/3 (QUIC/UDP) = 1 RTT + stream-independent recovery + Wi-Fi/5G migration.
- **Load Balancing:** Stack Anycast/DNS → L4 (Maglev/DSR) → L7 (Envoy). Prefer **Power of Two Choices (P2C)** over Round Robin; use L7 or client-side LB (or `MaxConnectionAge`) for gRPC!
- **Client Hygiene:** Reuse singleton HTTP clients, tune `MaxIdleConnsPerHost`, drain `resp.Body` to avoid `TIME_WAIT` (`EADDRNOTAVAIL`), and set layered timeouts.
- **Protobuf Evolution:** Wire encodes **tag numbers**, not names — **never reuse deleted tags**, always mark them `reserved`, and make enum `0` = `*_UNSPECIFIED`.
