# Chapter 23: Security, AuthN/AuthZ, Google Zanzibar & Multi-Tenancy

> *"Security isn't a checklist you hand to the AppSec team the night before launch. At Google, Atlassian, Microsoft, and Stripe, knowing how OAuth2/OIDC, JWT revocation, Google Zanzibar ReBAC, KMS envelope encryption, and SSRF defenses actually work is core Senior SWE literacy."*

---

> **30-Second Real-World Hook:** A developer built a webhook delivery service that checked `if is_private_ip(dns_lookup(url)): reject()`, then passed the URL to `http.Get(url)`. An attacker returned a public IP on the first lookup (TTL=0s) and `169.254.169.254` on the second lookup (**DNS Rebinding SSRF**), stealing AWS IAM credentials in 200ms.

## 1. The Interview Signal

| Topic | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Authentication (AuthN)** | "Issue a 30-day JWT on login and validate its signature on every request." | Knows **stateless JWTs cannot be revoked** easily → pairs **short-lived (5–15 min) Access JWTs** with **rotating, revocable Refresh Tokens** (and OAuth2 Authorization Code + **PKCE**). |
| **Authorization (AuthZ)** | "Add an `is_admin` column or hardcode `if (role == 'EDITOR')` checks." | Distinguishes **RBAC vs. ABAC vs. ReBAC (Google Zanzibar)** for fine-grained hierarchical permissions (Google Drive / Jira / GitHub) and solves **Zanzibar's "New Enemy Problem"** with Zookies! |
| **Encryption & Secrets** | "Encrypt everything with one AES key stored in an `.env` file." | Uses **Envelope Encryption (KMS KEK + per-object/tenant DEK)** for seamless zero-downtime key rotation, **Argon2id/bcrypt** for passwords, and **mTLS / SPIFFE** for service-to-service identity! |
| **Backend Exploits** | Mentions SQL injection and stops. | Proactively closes **IDOR (Broken Object-Level AuthZ)**, **SSRF (blocking cloud IMDS `169.254.169.254`)**, **Timing Attacks (`constant-time compare`)**, and **Tenant Data Leaks**! |

---

## 2. Core Mechanics & Mental Models

### 2.1 Authentication (AuthN): OAuth2 / OIDC + The JWT Revocation Trap

- **OAuth 2.0** = Delegated **Authorization** (*"Allow App X to read my Google Calendar"*).
- **OIDC (OpenID Connect)** = **Authentication** layer built on top of OAuth 2.0 (adds a signed `id_token` proving *who* the user is).
- **Modern Gold Standard Flow (Web & Mobile):** **Authorization Code Flow + PKCE** (Proof Key for Code Exchange — prevents authorization-code interception even for public SPA/mobile clients without client secrets!). *Never use the deprecated Implicit Flow!*

#### JWT vs. Opaque Session Tokens (Know Both Sides Cold!)

| Dimension | **Stateless JWT** (Signed RS256/EdDSA) | **Opaque Session Token** (Random 256-bit ID → Redis) |
| :--- | :--- | :--- |
| **Verification Cost** | **Zero DB/Redis hop** (verify public-key signature locally in CPU in `< 0.1ms`!). | Requires 1 fast Redis lookup (`< 1ms`). |
| **Instant Revocation (Logout / Fired Employee)** | **HARD!** Valid until `exp` expires! | **Instant!** `DEL session:<id>` in Redis revokes globally in 1ms! |
| **Payload Size & Privacy** | Large (sent on every HTTP header); payload is Base64-encoded (**NOT encrypted — anyone can read it!** Never put secrets inside!). | Tiny 32-byte cookie (`HttpOnly; Secure; SameSite=Lax`); zero internal claims exposed! |
| **Production Best Practice** | Use **short-lived Access JWTs (5–15 min)** for edge/microservice fan-out + **revocable DB/Redis Refresh Tokens** with **Refresh Token Rotation & Reuse Detection**! | Ideal for traditional web apps behind an API Gateway / BFF (**Backend-for-Frontend** swaps opaque browser cookie for internal short-lived JWT at the edge!). |

---

### 2.2 Authorization at Global Scale: RBAC vs. ABAC vs. Google Zanzibar (ReBAC)

1. **RBAC (Role-Based):** `User → Role → Permissions` (`Alice is ADMIN`). Simple, but breaks completely when permissions depend on **specific resources** (*"Alice can edit Doc #42 and Folder #7, but only comment on Doc #99"*!).
2. **ABAC (Attribute-Based):** Dynamic policy rules (`allow if user.dept == doc.dept && time in business_hours`). Great for compliance rules (OPA/Rego), harder to answer *"List all docs Alice can view"* efficiently!
3. **ReBAC — Relationship-Based Access Control (Google Zanzibar / OpenFGA / SpiceDB):**
   Powers **Google Drive, YouTube, Docs, Atlassian Permissions, GitHub, and Notion**!
   - Models **every permission as a directed graph of Relation Tuples**:
     ```
     folder:eng#viewer@group:platform#member     (Platform members can view Eng folder)
     group:platform#member@user:alice            (Alice is a member of Platform)
     doc:rfc_99#parent@folder:eng                (RFC 99 lives inside Eng folder)
     doc:rfc_99#viewer@doc:rfc_99#parent->viewer (Folder viewers inherit doc viewer!)
     ```
   - `Check(user:alice, viewer, doc:rfc_99)` traverses this graph in **`< 10 ms` p99** using specialized in-memory set-intersection indexes (**Leopard Index**) and consistent-hash caching!

```mermaid
flowchart LR
    Alice["user:alice"] -- "member" --> Grp["group:platform"]
    Grp -- "viewer" --> Folder["folder:eng"]
    Doc["doc:rfc_99"] -- "parent" --> Folder
    Check["Zanzibar Check:<br/>Can alice view doc:rfc_99?<br/>(Graph Path Found → ALLOW!)"] -.-> Doc
```

> **Interview Gold — Zanzibar's "New Enemy Problem" & Zookies!**
> Suppose Alice removes Bob from `doc:secret` at `t=1`, then writes confidential layoff notes to `doc:secret` at `t=2`. If Zanzibar serves Bob's permission check from a **stale cache snapshot from `t=0`** (when Bob still had access!) while the Document DB serves the fresh `t=2` content, Bob reads the secret notes **after being revoked!**
> **Google's Fix (Zookies):** Every doc write returns an opaque causal timestamp token (**Zookie**) encoding `t=2` stored alongside the doc. Any Zanzibar `Check()` for that doc passes the Zookie, forcing Zanzibar to evaluate permissions at a snapshot **$\ge t_2$** (never older than the content being read!) — achieving causal security without destroying read caching!

---

### 2.3 Encryption, Envelope KMS & Zero-Trust Microservices

1. **Password Hashing:** NEVER use SHA-256 or MD5 (GPU cracks billions/sec!). Always use memory-hard slow KDFs: **Argon2id** (modern #1) or **bcrypt/scrypt** with a unique per-user random salt!
2. **Envelope Encryption (AWS KMS / GCP KMS — Zero-Downtime Key Rotation!):**
   - Don't encrypt 10 TB of database rows directly with 1 KMS Master Key (KMS API has low QPS limits, and rotating the key would require decrypting/re-encrypting all 10 TB!).
   - Instead: generate a local random **DEK (Data Encryption Key)** per file or per tenant to encrypt data fast with **AES-256-GCM**; encrypt *only the tiny 32-byte DEK* using the cloud **KMS KEK (Key Encryption Key)** and store `encrypted_dek` next to the ciphertext!
   - **Rotating the Master Key** only re-wraps the tiny `encrypted_dek`s — **instant, zero data rewrite!**
3. **Zero-Trust Internal Networking (mTLS + SPIFFE):** Never trust `"it came from our internal VPC IP"`! Every pod receives a short-lived cryptographic **X.509 SVID identity certificate** (auto-rotated every few hours by Envoy/Istio/SPIRE) and authenticates both client and server via **mTLS**!

---

### 2.4 The Top 5 Backend Security Exploits Every Senior Must Block Cold

1. **IDOR / BOLA (Broken Object-Level Authorization — #1 Real-World API Bug!):**
   - Endpoint `GET /v1/invoices/88412` checks *"is user logged in?"* (`AuthN`), forgets to check *"does invoice `88412` belong to `user.tenant_id`?"* (`AuthZ`)!
   - **Structural Fix:** Always scope DB queries centrally with `WHERE id = $1 AND tenant_id = $auth_tenant_id` (or PostgreSQL **Row-Level Security / RLS** as a safety net!).
2. **SSRF (Server-Side Request Forgery):**
   - Any feature fetching a user-supplied URL (webhooks, link previews, PDF generators, MCP web fetchers) lets an attacker pass `http://169.254.169.254/latest/meta-data/iam/security-credentials/` and steal cloud IAM keys!
   - **Structural Fix:** Resolve DNS once, reject all private/link-local/loopback CIDR ranges (`10.0.0.0/8`, `127.0.0.0/8`, `169.254.0.0/16`, `fc00::/7`) **at the socket dialer level** (preventing **DNS Rebinding** attacks where DNS resolves to public IP on check #1 and `169.254.169.254` on fetch #2!), disable HTTP redirects (or re-validate every redirect!), and enforce IMDSv2!
3. **SQL Injection:** 100% parameterized queries / prepared statements; allowlist dynamic `ORDER BY` column names!
4. **Timing Side-Channel Attacks:** Comparing webhook HMAC signatures or API keys with `sig == expected` returns early on the first mismatching byte, letting attackers brute-force signatures byte-by-byte! Always use **constant-time comparison** (`hmac.compare_digest` in Python, `subtle.ConstantTimeCompare` in Go, `MessageDigest.isEqual` in Java)!
5. **Secrets & PII Leakage:** Scan PRs with pre-commit secret scanners; never put API keys in URL query params (they end up in proxy/browser logs!); scrub sensitive headers in centralized logging middleware!

---

## 3. The Gauntlet (Tier-1 Security & AuthZ Questions)

### Question 1: Instant Revocation of a Compromised JWT Across 200 Microservices
**Prompt (Stripe / Atlassian / Google):** *An enterprise admin clicks "Revoke All Sessions" for a terminated employee who holds a valid JWT expiring in 12 minutes. How do you kick them out within 1 second without breaking stateless JWT performance?*

- **Model L5 Walkthrough:**
  1. **Keep Access JWT TTL Ultra-Short (5 minutes)** + immediately revoke the **Refresh Token** in DB/Redis so no new JWTs can be minted.
  2. **For Sub-Second Immediate Kill-Switch (Tiny Revocation Bloom/Set at the Edge Gateway):** Publish `(user_id, revoked_before_timestamp)` to a tiny Redis table pushed via Pub/Sub into **in-memory L1 caches on every API Gateway pod** (only stores active revocations from the last 5 minutes → just a few kilobytes of RAM!).
  3. On every incoming request, the API Gateway checks `jwt.iat < revoked_before[user_id]` in **50 nanoseconds in RAM** — instant global revocation with **zero per-request DB/Redis latency**!

---

### Question 2: Designing an SSRF-Proof Webhook Delivery Worker (Stopping DNS Rebinding!)
**Prompt (Stripe / Atlassian):** *Your security audit flags a DNS Rebinding SSRF bypass in your webhook sender: your app validated `dns.lookup(url)` returned a public IP, and 10ms later `http_client.post(url)` resolved DNS again and got `169.254.169.254`! Fix it structurally.*

- **Model L5 Walkthrough:**
  1. **Validate Inside a Custom Socket `DialContext` (Resolve ONCE, Connect to That Exact Validated IP!):** Never resolve DNS twice (TOCTOU race!). Inside your HTTP client's dialer, resolve the IP, verify it is strictly global unicast (blocking RFC1918, loopback, link-local, IPv6-mapped IPv4 `::ffff:169.254.169.254`!), and connect directly to that verified IP (preserving `Host` header + TLS SNI)!
  2. **Network-Layer Defense-in-Depth:** Run outbound webhook workers in an **isolated egress VPC subnet** with zero access to internal services/metadata APIs, routed through a hardened Egress Proxy (e.g., Stripe's **Smokescreen**)!

---

### Question 3: Preventing Cross-Tenant Data Leaks in a Shared Multi-Tenant Postgres Database
**Prompt (Atlassian / SaaS Architecture):** *A developer forgets `AND tenant_id = ?` on one endpoint in a shared multi-tenant Postgres DB and exposes Customer A's tickets to Customer B. How do you make this bug structurally impossible?*

- **Model L5 Walkthrough (Defense-in-Depth Across 3 Layers):**
  1. **Database-Layer Hard Floor — PostgreSQL Row-Level Security (RLS):** At the start of every transaction, middleware sets `SET LOCAL app.current_tenant_id = 'org_42'`. A Postgres RLS policy automatically enforces `USING (tenant_id = current_setting('app.current_tenant_id')::uuid)` on **every single SQL query** — even if an engineer forgets the `WHERE` clause, Postgres returns 0 foreign rows!
  2. **ORM / Query-Builder Enforcement:** Require a typed `TenantContext` parameter on every repository method (impossible to compile without a tenant scope!).
  3. **High-Compliance Enterprise Tier:** Offer **Database-per-Tenant / Cell Silo** isolation with **BYOK (Bring Your Own KMS Key)** for regulated banking/government tenants!

---

### Question 4: Why Can't We Simply Cache `Check(user, view, doc) -> ALLOW` for 10 Minutes in Redis?
**Prompt (Google Zanzibar Round):** *Permissions checks hit 1M QPS. A teammate caches `(user, doc) -> ALLOW` for 10 minutes in Redis. Explain the exact security failure and the Zanzibar fix.*

- **Model L5 Walkthrough:**
  - **Failure (The New Enemy Problem):** If the doc owner revokes Alice and immediately edits the doc with new secrets, a 10-minute TTL cache lets Alice read the *brand-new* secrets for 10 minutes after revocation!
  - **Zanzibar Fix:** Cache permission results keyed/stamped with a **monotonic snapshot revision**, and pass the document's **Zookie** (last-modified revision timestamp) on every check! If `cached_eval_time >= doc_zookie`, the cache hit is **100% causally safe** (even for hours on unchanged docs!); if the doc or ACL was modified more recently (`doc_zookie > cached_eval_time`), automatically bypass the stale entry and re-evaluate!

---

### Question 5: Securing Internal Microservice-to-Microservice Calls (Beyond API Keys!)
**Prompt:** *20 microservices currently share one static `INTERNAL_API_KEY` env var. One logging service gets compromised and the attacker immediately calls the Billing Service to issue refunds. Redesign service-to-service security.*

- **Model L5 Walkthrough:**
  1. **Cryptographic Workload Identity (mTLS via SPIFFE / Istio):** Every service receives its own auto-rotated X.509 identity (`spiffe://prod/ns/core/sa/logging-svc`).
  2. **Explicit Service-to-Service AuthZ Policy (Least Privilege):** Billing Service enforces an explicit Envoy/mTLS allowlist: *only* `checkout-svc` and `refund-worker` can call `/v1/refunds` — `logging-svc` gets `403 Forbidden` at the mesh layer!
  3. **End-User Context Propagation (Signed Short-Lived Assertion):** For user-triggered flows, pass a signed user-context token alongside mTLS so downstream services verify *both* the calling service AND the originating user's permissions!

---

### Chapter 23 Quick-Reference Checklist
- [ ] Can I contrast **Short-Lived JWTs + Rotating Refresh Tokens** vs. **Opaque Session Tokens**, and design sub-second JWT revocation?
- [ ] Can I explain **Google Zanzibar (ReBAC)** relation tuples and how **Zookies** solve the New Enemy Problem?
- [ ] Can I explain **Envelope Encryption (KMS KEK + DEK)** and why it enables zero-downtime key rotation?
- [ ] Do I know how to structurally prevent **IDOR (Postgres RLS)**, **DNS-Rebinding SSRF (Custom Dialer + Egress Proxy)**, and **Timing Attacks (`constant-time compare`)**?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **AuthN & Revocation:** Short-lived **JWTs (5–15m)** + Rotating Refresh Tokens (family reuse detection!) + emergency Redis `jti`/user-revocation timestamp for instant kill-switch.
- **AuthZ & Google Zanzibar (ReBAC):** Relation tuples `(doc:42#viewer@group:eng#member)`. Solve the **New Enemy Problem** (stale permission cache after revoke!) with **Zookies** (consistency tokens pinning read snapshot $\ge$ write timestamp).
- **Envelope Encryption:** Data encrypted with per-record **DEK** (AES-256-GCM); DEK encrypted by **KMS KEK** — enables instant key rotation without re-encrypting petabytes!
- **Top Exploits Blocked Structurally:** **IDOR** → Postgres Row-Level Security (`RLS`) + derived `tenant_id` from JWT; **SSRF** → Custom Dialer verifying resolved IP at `connect()` time; **mTLS (SPIFFE)** for internal zero-trust RPCs.
