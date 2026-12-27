# Chapter 20: Agentic Systems, Tool Use, Memory & Sandboxing

> *"A toy AI agent is a 10-line `while True` loop calling tools until it gets lucky or burns $40 in an infinite retry storm. A production Tier-1 agent is a **durable, budgeted, checkpointed distributed state machine** running untrusted code inside microVMs with strict least-privilege tool governance."*

---

> **30-Second Real-World Hook:** An autonomous support agent entered a retry loop calling a flaky Jira tool 140 times in 4 minutes, burning $38 in Frontier tokens and creating 140 duplicate P0 incidents before anyone noticed. In 2026 interviews, production agents are judged on **bounded loops, durability, idempotent tools, and microVM isolation**.

## 1. The Interview Signal

| Topic | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Agent Pattern Choice** | Immediately builds a 6-agent "autonomous crew" for every problem. | Picks the **simplest deterministic pattern that works** (Workflow → Single ReAct → Plan-and-Execute → Orchestrator-Worker only when context isolation or parallelism genuinely demands it!). |
| **Tool Execution & Reliability** | Runs tools blindly in-process with no retries, no idempotency, and raw megabyte outputs stuffed into context. | Designs **MCP-standardized, idempotent tools**, enforces output truncation, separates read-only vs. destructive **Human-in-the-Loop approval gates**, and bounds loops with **step/token/time circuit breakers**. |
| **Long-Running Resilience** | Holds agent loop state in memory inside an HTTP request handler (pod restart loses 8 minutes of work!). | Uses **Durable Execution (Temporal / Event-Sourced Checkpoints)** so crashes or 4-hour human approval pauses resume cleanly from Step $K$ with zero duplicate side effects! |
| **Code Execution Security** | Runs AI-generated Python/bash inside `exec()` or a standard Docker container. | Explains why shared-kernel Docker is unsafe against untrusted code → isolates execution in **Firecracker MicroVMs / gVisor** with warm snapshot pools (`< 150ms` boot) and default-deny network egress! |

---

## 2. Core Mechanics & Mental Models

### 2.1 The Agentic Architecture Spectrum (Choose Simplicity First!)

Every extra autonomous hop **multiplies latency, token cost, and compounding error probability** ($0.95^{10} = 59.8\%$ end-to-end reliability!). Always start at the left and move right *only* when ambiguity requires it:

```mermaid
flowchart LR
    L1["1. Deterministic Workflow<br/>Fixed DAG of LLM + Code steps<br/>(Highest reliability, lowest cost)"] --> L2["2. Single ReAct Agent<br/>Reason → Tool → Observe loop<br/>(Capped steps/tokens/wall-time)"]
    L2 --> L3["3. Plan-and-Execute<br/>Frontier Planner emits DAG →<br/>Fast/cheap workers run steps"]
    L3 --> L4["4. Orchestrator-Worker<br/>Parallel isolated subagents<br/>(Subagents return clean summaries<br/>so main context stays pristine!)"]
```

- **When Multi-Agent / Subagents ACTUALLY Make Engineering Sense:**
  1. **Context Window Hygiene (Biggest Real-World Reason!):** Searching 40 files in a repo burns 80K tokens of messy grep/file noise. Delegating research to a subagent isolates those 80K messy tokens in the subagent's disposable context; the subagent returns a crisp 500-token summary to the parent!
  2. **Parallel Fan-Out:** Auditing 5 microservices or running 3 independent review lenses (Security, Concurrency, Performance) concurrently cuts wall-clock latency by 3–5×!
  3. **Privilege Isolation:** A read-only researcher subagent has zero write/deploy credentials, limiting blast radius if it reads untrusted web content!

---

### 2.2 Tool Calling, MCP (Model Context Protocol) & Idempotency

**MCP (Model Context Protocol)** has become the universal USB-C standard connecting AI hosts/agents to external tools, databases, and resources via structured JSON-RPC schemas (local `stdio` or remote Streamable HTTP + OAuth2).

#### 5 Senior Rules for Production Agent Tools
1. **Dynamic / Progressive Tool Discovery (Stop Prompt Bloat!):** Stuffing 150 raw MCP tool schemas into every prompt burns ~30,000 input tokens *before the user even says hello* AND degrades tool-selection accuracy! Expose a small core set + a `search_tools(query)` meta-tool (or group tools by task phase) to load schemas lazily.
2. **Idempotency Keys on Every Mutating Tool:** If an agent calls `create_jira_issue` or `send_slack_message` and the network times out, the retry MUST pass a deterministic `idempotency_key = hash(run_id, step_index, tool_name)` so the agent never spams 4 duplicate tickets!
3. **Strict Output Truncation & Spill-to-Artifact:** Never return a raw 2 MB `kubectl logs` dump directly into the LLM message array! Truncate inline output to e.g. 4–8 KB (head + tail), save the full output to a scratch file/blob, and tell the model: *"[Truncated: 48,210 lines saved to `/scratch/step4.log`; use grep/read_range to inspect.]"*
4. **Actionable Error Messages:** Returning `Error: 400` makes an agent blindly repeat the exact same broken call 5 times! Return self-correcting errors: `"Error: 'start_date' must be ISO-8601 YYYY-MM-DD (got '12/27/26')."`
5. **Risk-Tiered Tool Governance:** Tag every tool as `READ_ONLY`, `REVERSIBLE_WRITE`, or `DESTRUCTIVE_EXTERNAL`. Automatically pause the workflow and request **Human-in-the-Loop (HITL)** approval before executing destructive tools!

---

### 2.3 Memory Architecture & Context Window Compaction

Even with 200K–1M token context windows, **accuracy degrades ("context rot") and latency/cost explode** as raw conversation history grows past 40–60 turns!

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    AGENT MEMORY HIERARCHY                               │
├──────────────────────┬──────────────────────────────────────────────────┤
│ 1. Working Memory    │ Active system prompt + recent turns + tool logs. │
│    (In-Context RAM)  │ Managed via COMPACTION when tokens > 75% budget! │
├──────────────────────┼──────────────────────────────────────────────────┤
│ 2. Durable Run State │ Checkpointed step log in Postgres/Temporal.      │
│    (Crash Recovery)  │ Survives pod restarts & multi-hour HITL pauses!  │
├──────────────────────┼──────────────────────────────────────────────────┤
│ 3. Long-Term Memory  │ Cross-session user prefs & verified facts stored │
│    (Episodic DB/RAG) │ with provenance, TTL, and conflict resolution.   │
└──────────────────────┴──────────────────────────────────────────────────┘
```

#### How Senior Context Compaction Works Without Losing Critical Facts
When active context hits e.g. 75% of target budget:
1. **Prune Old Raw Tool Outputs First (Cheapest Win!):** Keep the tool call + a 1-line summary of Step 3's 500-line file read while dropping raw file contents from 15 turns ago!
2. **Structured Rolling Summary:** Summarize older turns into a strict schema (`Goal`, `Confirmed Facts & File Paths`, `Decisions Made`, `Open Todos`, `Errors Already Tried`) — preserving exact identifiers/IDs while discarding dead-end chatter!
3. **Keep Prefix Cache Intact:** Compact only when necessary (in chunky thresholds, not every turn!), because rewriting earlier messages invalidates the GPU's **KV Prefix Cache**!

---

### 2.4 Durable Execution & MicroVM Sandboxing

#### Durable Execution (Temporal / Event-Sourced Workflow Pattern)
Why you **never** run a 10-minute autonomous agent inside a stateless REST handler:
- Every LLM call and Tool call is persisted as an **immutable checkpoint record** `(run_id, step_seq, type, input, output, token_usage)` in durable storage!
- If the worker pod gets OOM-killed at Step 9 — or pauses at Step 5 waiting 2 hours for an engineer to click *"Approve PR Merge"* — a new worker replays Steps 1–4 from the checkpoint log in milliseconds (zero re-billing to the LLM, zero re-executing tools!) and resumes cleanly at Step 5!

#### Sandboxed Execution — Why Raw Docker Fails for Untrusted AI Code
When a coding/data-analysis agent runs Python or shell commands generated by an LLM (potentially influenced by untrusted data or prompt injection!):
- **Standard Docker Container:** Shares the **host Linux kernel**! One kernel syscall vulnerability (`Dirty Pipe`, cgroup escape) compromises the host node and every other tenant's containers on that machine!
- **Tier-1 Production Sandboxes:**
  - **Firecracker MicroVMs** *(AWS Lambda / E2B / Modal)*: Full hardware virtualization (**KVM**) with a dedicated minimal guest Linux kernel per sandbox! Boots from a **pre-warmed memory snapshot** in **`< 150 ms`** with ~5 MB memory overhead!
  - **gVisor / Kata Containers:** User-space kernel interception (gVisor) or lightweight VM wrapper inside Kubernetes.
  - **Mandatory Sandbox Hardening:** Default-deny outbound internet (`iptables`/proxy allowlist — prevents data exfiltration & crypto-mining!), strict CPU/RAM/disk/PID cgroups, ephemeral auto-destroy TTL (e.g., 15 min idle), and **ZERO host credentials/IMDS metadata access (`169.254.169.254` blocked!)**.

---

## 3. Worked Production Code: Durable Bounded Agent Executor (Python)

Clean, interview-ready skeleton showing **Event-Sourced Checkpointing, Budget Circuit Breakers, Idempotent Tool Dispatch, Output Truncation, and HITL Approval Pause**:

```python
from dataclasses import dataclass, field
from enum import Enum
import hashlib, json, time
from typing import Any, Callable, Protocol

class RiskLevel(Enum):
    READ_ONLY = "read_only"
    DESTRUCTIVE = "destructive"

class RunStatus(Enum):
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    BUDGET_EXCEEDED = "budget_exceeded"

@dataclass(frozen=True)
class ToolSpec:
    name: str
    risk: RiskLevel
    handler: Callable[[dict[str, Any], str], str]  # (args, idempotency_key) -> output

@dataclass
class AgentRunState:
    run_id: str
    messages: list[dict[str, Any]]
    status: RunStatus = RunStatus.RUNNING
    step_count: int = 0
    total_tokens: int = 0
    pending_tool_call: dict[str, Any] | None = None
    final_answer: str | None = None

class CheckpointStore(Protocol):
    def save(self, state: AgentRunState) -> None: ...
    def load(self, run_id: str) -> AgentRunState: ...

class DurableAgentRunner:
    def __init__(
        self,
        llm_step: Callable[[list[dict[str, Any]]], tuple[dict[str, Any], int]],
        tools: dict[str, ToolSpec],
        store: CheckpointStore,
        max_steps: int = 15,
        max_tokens: int = 80_000,
        max_wall_sec: float = 120.0,
        max_tool_chars: int = 6_000,
    ) -> None:
        self.llm_step = llm_step
        self.tools = tools
        self.store = store
        self.max_steps = max_steps
        self.max_tokens = max_tokens
        self.max_wall_sec = max_wall_sec
        self.max_tool_chars = max_tool_chars

    def execute(self, run_id: str, approved_pending: bool = False) -> AgentRunState:
        state = self.store.load(run_id)
        deadline = time.monotonic() + self.max_wall_sec

        # Resume cleanly if human just approved a paused destructive tool call!
        if state.status == RunStatus.AWAITING_APPROVAL and state.pending_tool_call:
            if not approved_pending:
                return state
            self._run_tool_and_checkpoint(state, state.pending_tool_call)
            state.pending_tool_call = None
            state.status = RunStatus.RUNNING
            self.store.save(state)

        while state.status == RunStatus.RUNNING:
            # 1. Hard Circuit Breakers (Stop runaway loops & cost explosions!)
            if (
                state.step_count >= self.max_steps
                or state.total_tokens >= self.max_tokens
                or time.monotonic() > deadline
            ):
                state.status = RunStatus.BUDGET_EXCEEDED
                self.store.save(state)
                return state

            # 2. Invoke LLM step + checkpoint immediately
            reply, tokens_used = self.llm_step(state.messages)
            state.step_count += 1
            state.total_tokens += tokens_used
            state.messages.append(reply)

            tool_call = reply.get("tool_call")
            if not tool_call:
                state.final_answer = reply.get("content", "")
                state.status = RunStatus.COMPLETED
                self.store.save(state)
                return state

            # 3. Check Risk Governance Gate before executing side effects!
            spec = self.tools.get(tool_call["name"])
            if not spec:
                state.messages.append({
                    "role": "tool",
                    "content": f"Error: Unknown tool '{tool_call['name']}'. Check available tools.",
                })
                self.store.save(state)
                continue

            if spec.risk == RiskLevel.DESTRUCTIVE:
                state.pending_tool_call = tool_call
                state.status = RunStatus.AWAITING_APPROVAL
                self.store.save(state)  # Pod can now exit safely while human decides!
                return state

            self._run_tool_and_checkpoint(state, tool_call)

        return state

    def _run_tool_and_checkpoint(self, state: AgentRunState, tool_call: dict[str, Any]) -> None:
        spec = self.tools[tool_call["name"]]
        idem_raw = f"{state.run_id}:{state.step_count}:{spec.name}:{json.dumps(tool_call['args'], sort_keys=True)}"
        idem_key = hashlib.sha256(idem_raw.encode()).hexdigest()[:24]

        try:
            raw_out = spec.handler(tool_call["args"], idem_key)
        except Exception as exc:
            raw_out = f"ToolError ({type(exc).__name__}): {exc}. Adjust arguments or try an alternative."

        # Truncate massive outputs to protect context window & token budget
        if len(raw_out) > self.max_tool_chars:
            half = self.max_tool_chars // 2
            raw_out = f"{raw_out[:half]}\n...[TRUNCATED {len(raw_out) - self.max_tool_chars} chars]...\n{raw_out[-half:]}"

        state.messages.append({"role": "tool", "name": spec.name, "content": raw_out})
        self.store.save(state)
```

---

## 4. The Gauntlet (Tier-1 Agentic Architecture Questions)

### Question 1: Designing a `< 200 ms` Cold-Start Sandbox Pool for 10,000 Concurrent Coding Agents
**Prompt (Google / Microsoft / Anthropic / OpenAI):** *Every user prompt can spin up an isolated Linux environment with Python, Node, and Git to execute untrusted code. Booting a fresh VM from scratch takes 4–8 seconds. How do you achieve `< 200 ms` startup safely at 10,000 concurrent sessions?*

- **Model L5 Walkthrough:**
  1. **Firecracker MicroVM Snapshots (Memory + Disk CoW):** Pre-boot a clean base VM image (OS + Python/Node/Git already loaded in memory!), pause it, and save its **VM memory snapshot + Copy-on-Write (CoW) rootfs overlay**! Restoring a Firecracker snapshot takes **`~50–120 ms`**!
  2. **Pre-Warmed Standby Pool:** Maintain an autoscaling pool of e.g. 5–10% warm idle microVMs across worker hosts so 99% of user requests grab an already-running microVM in **`< 20 ms`**!
  3. **Strict Isolation & Cleanup:** Never reuse a dirty microVM across two different users/tenants! Destroy the microVM + CoW overlay upon session expiry so zero state leaks between tenants!

---

### Question 2: Stopping an Agent Stuck in a "Doom Loop" Burning $5/Minute
**Prompt (Atlassian / Stripe):** *An autonomous support agent calls `search_tickets(query="billing")` 18 times in a row with slightly reworded queries, burning 120K tokens before timing out. How do you detect and break doom loops automatically?*

- **Model L5 Walkthrough:**
  1. **Hard Budgets:** Cap `max_steps`, `max_total_tokens`, and `max_wall_time` at the orchestrator layer (never trust the LLM to stop itself!).
  2. **Loop Detector (Deterministic State Hashing):** Track `(tool_name, normalized_args)` and consecutive identical/error outcomes. If the agent calls the same tool with equivalent args or gets 3 consecutive failures, **inject a steering system intervention** (*"You have called `search_tickets` 3 times with no new results — stop searching and either ask the user for clarification or escalate to a human agent"*) OR force-remove that tool from the next turn's schema!

---

### Question 3: Partial Side-Effect Failure Mid-Plan ("Booked Flight, Failed Hotel!")
**Prompt:** *An agent executes a 3-step plan: (1) `charge_card`, (2) `create_reservation`, (3) `send_confirmation`. Step 2 fails permanently. How do you prevent orphaned side effects?*

- **Model L5 Walkthrough:**
  - Treat multi-step mutating agent plans like a **Distributed Saga (Chapter 4!)**:
    1. **Plan & Dry-Run First:** Validate inventory/preconditions with read-only tools *before* invoking irreversible mutations!
    2. **Register Compensating Actions:** Every `REVERSIBLE_WRITE` tool pairs with a deterministic rollback tool (`refund_charge`, `cancel_reservation`) executed by the **deterministic workflow orchestrator** (don't rely on the LLM remembering to refund cleanly on crash!).
    3. **Idempotent Execution Log:** Persist every completed side effect in the checkpoint store so compensating transactions know *exactly* what committed!

---

### Question 4: Why Did Switching From 1 Agent to a 5-Agent "Crew" Make Accuracy WORSE?
**Prompt:** *A team split a working single-agent workflow into 5 specialized agents passing messages back and forth. Latency tripled and accuracy dropped 12%. Explain why.*

- **Model L5 Walkthrough:**
  1. **Telephone-Game Information Loss:** Every handoff between agents compresses nuance into a brief text message — critical details (exact error trace, edge constraints) get dropped between Agent 1 → Agent 2 → Agent 3!
  2. **Compounding Error & Non-Determinism:** 5 sequential probabilistic steps compound errors ($p^5$) and destroy **KV Prefix Cache reuse** (each agent starts a fresh system prompt!).
  3. **When to Merge Back:** Use **1 strong agent with well-designed tools** when shared nuanced context matters; use **subagents strictly for parallel independent tasks or heavy read-only search** where context isolation outweighs handoff overhead!

---

### Question 5: Long-Term Agent Memory Poisoning & Stale Facts
**Prompt:** *Your coding assistant remembers user preferences across sessions ("always use Python 3.12", "repo uses Postgres"). Six months later, the team migrates to Go and MySQL — now the agent keeps generating broken Postgres code because of stale memory. How do you design reliable long-term memory?*

- **Model L5 Walkthrough:**
  - Never treat long-term memory as an append-only blob of unverified LLM quotes!
  - Store **typed structured memory entries** with `(key, value, scope [user/repo/org], source_provenance, created_at, last_verified_at, confidence)`.
  - Run **Contradiction Detection & Upsert** on write (new explicit fact supersedes old fact for the same key), **decay/expire** unverified memories, allow **users to inspect/delete memories transparently**, and always prioritize **live ground-truth repo files (`go.mod`, `package.json`)** over cached historical memory!

---

### Chapter 20 Quick-Reference Checklist
- [ ] Do I always start with the simplest pattern (Deterministic Workflow → Single ReAct) and justify subagents by context isolation or parallelism?
- [ ] Do my agent tools enforce strict schemas, deterministic idempotency keys, output truncation, and risk-tiered HITL approval gates?
- [ ] Can I explain why **Durable Execution** (checkpointing every step) is mandatory for long-running or approval-paused agents?
- [ ] Can I explain why raw Docker is unsafe for untrusted AI code and how **Firecracker MicroVM snapshot pools** achieve `< 150ms` secure isolation?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Simplicity Spectrum:** Deterministic Workflow → Router → Single ReAct Agent → Multi-Agent (only when contexts/permissions truly isolate — multi-agent crews often *hurt* accuracy via telephone-game drift!).
- **Hard Execution Budgets:** Enforce **Max Steps**, **Max Token/Dollar Cost**, **Wall-Clock Deadline**, and **Duplicate-Call Doom-Loop Detection** inside the orchestrator!
- **Tool & MCP Hygiene:** Strict JSON schemas, **deterministic idempotency keys** on mutating tools, **Human-in-the-Loop approval** for destructive/external actions, and output truncation + context compaction.
- **Durability & Sandboxing:** Persist every step in a **Durable Workflow Engine** (Temporal/DB checkpoints) so crashes resume without re-running side effects; execute untrusted AI code in **Firecracker/gVisor MicroVM snapshot pools (< 200ms)** with egress deny-by-default — NEVER raw Docker!
