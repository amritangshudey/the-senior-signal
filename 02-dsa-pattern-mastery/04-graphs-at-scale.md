# Chapter 8: Graphs at Scale

> *"The hardest part of a Tier-1 graph interview is rarely writing BFS or Dijkstra. It is realizing that a currency conversion problem, a build system, a word transformation, or a game with 'K teleport passes' is secretly a shortest-path problem on an implicit state-space graph."*

---

> **30-Second Real-World Hook:** During a Google Maps / Uber routing round, a candidate applied vanilla Dijkstra to 'cheapest flight with at most K stops' and failed a 4-node test case — because a slightly pricier route with fewer stops was prematurely pruned. Senior graph mastery is **modeling constraints as State-Space Graphs `(node, budget)`**.

## 1. The Interview Signal

Google and Meta **love** graph problems for L5/E5 loops because they test abstraction, state modeling, edge-case discipline (cycles, disconnected components, self-loops, duplicate edges), and picking the exact right algorithm for the graph's properties.

| Topic | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Algorithm Selection** | Uses BFS/DFS for everything, or reaches for Dijkstra on unweighted graphs. | Selects precisely from the **Shortest Path Matrix** (BFS vs. 0-1 BFS vs. Bidirectional BFS vs. Dijkstra vs. Bellman-Ford vs. A\*). |
| **State Modeling** | Treats only physical locations/IDs as graph nodes. | Models compound constraints as **State-Space Graphs** `(node, remaining_fuel)` or `(row, col, keys_bitmask)` seamlessly! |
| **Cycle & Dependency Logic** | Gets confused between directed and undirected cycle detection. | Uses **Kahn's BFS Topological Sort** (counts processed nodes to detect cycles + naturally exposes parallel execution levels!) or **3-Color DFS (White/Gray/Black)**. |
| **Dynamic Connectivity & SPOFs** | Re-runs DFS from scratch after every added edge ($O(E \cdot V)$). | Reaches immediately for **Union-Find (Path Compression + Union by Rank)** for $O(\alpha(N))$ dynamic connectivity and **Tarjan's Algorithm** for critical bridges / single points of failure. |

---

## 2. Core Mechanics & Mental Models

### 2.1 The Master Graph Algorithm Selector

```mermaid
flowchart TD
    G["Graph Problem"] --> Q1{"Shortest Path?"}
    Q1 -- "Unweighted (cost = 1)" --> BFS["Standard / Multi-Source BFS<br/>(or Bidirectional BFS if start & end known!)"]
    Q1 -- "Weights in {0, 1}" --> Z1["0-1 BFS (Deque)<br/>Push 0-cost to front, 1-cost to back — O(V+E)!"]
    Q1 -- "Non-negative weights" --> DIJ["Dijkstra (Min-Heap)<br/>O((V + E) log V)"]
    Q1 -- "Negative weights OR<br/>At most K stops" --> BF["Bellman-Ford<br/>O(K · E) or O(V · E)"]
    Q1 -- "All-pairs (small V ≤ 500)" --> FW["Floyd-Warshall<br/>O(V³)"]

    G --> Q2{"Ordering / Dependencies?"}
    Q2 -- "DAG Ordering + Cycle Check" --> TOPO["Kahn's BFS Topological Sort<br/>O(V + E)"]

    G --> Q3{"Connectivity / Components?"}
    Q3 -- "Dynamic edge additions / MST" --> DSU["Union-Find (DSU) / Kruskal<br/>O(E · α(V))"]
    Q3 -- "Single Points of Failure /<br/>Directed Cycles (SCC)" --> TAR["Tarjan's Algorithm<br/>Bridges & SCCs — O(V + E)"]
```

---

### 2.2 The 5 Essential Graph Mechanics (With Subtle Bugs Eliminated)

#### 1. BFS — Mark `visited` On ENQUEUE, Not On Dequeue!
If you mark `visited` when *popping* from the queue instead of when *pushing*, the same node can be pushed hundreds of times by different neighbors on the same level — causing **$O(2^V)$ memory/time explosion** on dense grids!
- **Multi-Source BFS:** Need shortest distance from *any* gate/hospital/rotten-orange to every cell? Push **all sources** into the queue at `dist = 0` simultaneously — single $O(V + E)$ pass instead of $K$ separate BFS runs!
- **Bidirectional BFS:** When both `start` and `target` are known (e.g., Word Ladder, Social Network 6-Degrees), alternate expanding the **smaller frontier** from both ends. Cuts explored nodes from $b^d$ down to **$2 \cdot b^{d/2}$** (e.g., from $10^6$ to $2{,}000$!).

#### 2. Dijkstra's Algorithm — The Lazy Stale-Entry Pattern
Python's `heapq` doesn't support `decrease_key`. Instead, push `(new_dist, neighbor)` whenever you relax an edge, and **skip stale entries** upon popping:
```python
if dist > best_dist[node]:
    continue  # Already settled with a strictly shorter path!
```
- **Why Dijkstra BREAKS on Negative Weights:** Dijkstra assumes that once a node is popped as the minimum-distance frontier, no future path through other unvisited nodes can shorten it. A negative edge downstream violates that monotonicity!

#### 3. Directed Cycle Detection — Why a Single `visited` Set Fails!
In an **undirected** graph, seeing a visited neighbor (other than `parent`) proves a cycle.
In a **directed** graph (`A → B`, `A → C`, `B → C`), `C` is visited twice via a diamond — **NO cycle!**
- **Fix (3-Color DFS):**
  - `0 = UNVISITED` (White)
  - `1 = IN_CURRENT_STACK` (Gray) → hitting a Gray node is a **Back Edge = CYCLE!**
  - `2 = FULLY_EXPLORED` (Black) → safe cross/forward edge, skip immediately!

#### 4. Kahn's Topological Sort (Why Seniors Prefer It Over DFS)
Compute `in_degree[v]` for all nodes, enqueue all nodes with `in_degree == 0`, and repeatedly pop `u`, decrementing `in_degree[v]` for each neighbor `v` (enqueuing `v` when it hits `0`).
- **Two Bonus Superpowers:**
  1. If `len(order) < V`, the graph **contains a cycle**!
  2. Processing level-by-level tells you the **minimum parallel execution time** (critical path depth for CI/CD build systems or DAG schedulers!).

#### 5. Disjoint Set Union (Union-Find) — Production Template
```python
class UnionFind:
    """Path Compression + Union by Size: O(α(N)) ≈ O(1) amortized per op."""
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.size = [1] * n
        self.components = n

    def find(self, x: int) -> int:
        # Iterative path halving avoids recursion stack limits on deep chains
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False  # Already connected (adding this edge creates a cycle!)
        if self.size[ra] < self.size[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        self.size[ra] += self.size[rb]
        self.components -= 1
        return True
```

---

## 3. Worked Production Examples & Code

### Example 1: State-Space Dijkstra — Shortest Path With At Most `K` Wall Removals / Fuel Refills

**Problem (Google Classic):** Given an $M \times N$ grid with obstacles (`1`) and open cells (`0`), find the shortest path from `(0, 0)` to `(M-1, N-1)` where you can blast through **at most `K` obstacles**.

**Mental Model:** A node is NOT `(r, c)` — it is `(r, c, rem_k)`! And **Senior Pruning Optimization**:
1. If `k >= (M - 1) + (N - 1) - 1`, the Manhattan path `(M-1)+(N-1)` is immediately reachable in **$O(1)$**!
2. Track `max_rem_k[r][c]` (highest remaining blasts seen at `(r, c)`). If you arrive at `(r, c)` later in BFS with `<= max_rem_k[r][c]`, you are **strictly worse** (later step AND fewer/equal blasts left) → **prune immediately!**

```python
from collections import deque

def shortest_path_with_k_eliminations(grid: list[list[int]], k: int) -> int:
    rows, cols = len(grid), len(grid[0])
    if rows == 1 and cols == 1:
        return 0

    # Fast-path: enough blasts to walk straight along Manhattan perimeter
    if k >= rows + cols - 2:
        return rows + cols - 2

    # max_rem[r][c] = best remaining k with which we've reached (r, c)
    max_rem = [[-1] * cols for _ in range(rows)]
    max_rem[0][0] = k
    queue = deque([(0, 0, k, 0)])  # (r, c, remaining_k, steps)

    while queue:
        r, c, rem, steps = queue.popleft()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols:
                nrem = rem - grid[nr][nc]
                if nrem < 0 or nrem <= max_rem[nr][nc]:
                    continue
                if nr == rows - 1 and nc == cols - 1:
                    return steps + 1
                max_rem[nr][nc] = nrem
                queue.append((nr, nc, nrem, steps + 1))

    return -1
```
- **Complexity:** $O(M \cdot N \cdot \min(K, M + N))$ time and space!

---

### Example 2: Tarjan's Bridge-Finding Algorithm (Finding Single Points of Failure in a Network)

**Problem (Amazon / Google Network Topology):** Given an undirected network of `n` datacenters and fiber links `connections`, return all **critical connections (bridges)** whose removal disconnects the network.

**Mental Model:** Run DFS assigning each node a discovery timestamp `disc[u]` and `low[u]` = the *earliest* discovery timestamp reachable from `u`'s subtree using at most one back-edge. Edge `(u, v)` is a **bridge** iff **`low[v] > disc[u]`** (meaning `v`'s entire subtree has NO alternate path back to `u` or any ancestor of `u`!).

```python
from collections import defaultdict

def find_critical_connections(n: int, connections: list[list[int]]) -> list[list[int]]:
    graph: dict[int, list[int]] = defaultdict(list)
    for u, v in connections:
        graph[u].append(v)
        graph[v].append(u)

    disc = [-1] * n
    low = [0] * n
    timer = 0
    bridges: list[list[int]] = []

    def dfs(u: int, parent: int) -> None:
        nonlocal timer
        disc[u] = low[u] = timer
        timer += 1

        for v in graph[u]:
            if v == parent:
                continue  # Don't immediately traverse back along the tree edge
            if disc[v] == -1:
                dfs(v, u)
                low[u] = min(low[u], low[v])
                if low[v] > disc[u]:
                    bridges.append([u, v])
            else:
                # Back-edge to an already-visited ancestor
                low[u] = min(low[u], disc[v])

    for i in range(n):
        if disc[i] == -1:
            dfs(i, -1)
    return bridges
```
- **Complexity:** **$O(V + E)$** time, **$O(V + E)$** space (mention: convert to iterative stack if $V > 10^4$ in Python!).

---

## 4. The Gauntlet (Tier-1 Interview Questions)

### Question 1: Alien Dictionary — Inferring Order + Catching Subtle Edge Cases
**Prompt (Google / Meta / Airbnb):** *Given a list of words sorted lexicographically in an unknown alien alphabet, derive a valid character ordering (or return `""` if inconsistent).*

- **Model L5 Walkthrough:**
  1. Compare each adjacent pair `(w1, w2)`. Find the **first differing index `i`** → add directed edge `w1[i] → w2[i]`, then **break**!
  2. **The Classic Edge Case Trap That Sinks 50% of Candidates:** What if `w1 = "abc"` and `w2 = "ab"` (no differing char, `w2` is a strict prefix of `w1`, yet `len(w1) > len(w2)`)? That is **impossible** in any lexicographical order → immediately return `""`!
  3. **Second Trap:** Initialize `in_degree[ch] = 0` for **every unique character** across *all* words (even characters with no edges!), and deduplicate parallel edges `(u, v)` so `in_degree[v]` isn't double-counted!
  4. Run **Kahn's Topological Sort**. If `len(result) < len(unique_chars)`, a cycle exists → return `""`.
  5. **Complexity:** $O(C)$ where $C$ is total characters across all words.

```python
from collections import defaultdict, deque

def alien_order(words: list[str]) -> str:
    adj: dict[str, set[str]] = defaultdict(set)
    in_deg: dict[str, int] = {ch: 0 for w in words for ch in w}

    for w1, w2 in zip(words, words[1:]):
        min_len = min(len(w1), len(w2))
        if len(w1) > len(w2) and w1[:min_len] == w2[:min_len]:
            return ""  # Invalid prefix ordering (e.g., "abc" before "ab")
        for c1, c2 in zip(w1, w2):
            if c1 != c2:
                if c2 not in adj[c1]:  # Deduplicate parallel edges!
                    adj[c1].add(c2)
                    in_deg[c2] += 1
                break

    q = deque(ch for ch, deg in in_deg.items() if deg == 0)
    order: list[str] = []
    while q:
        u = q.popleft()
        order.append(u)
        for v in adj[u]:
            in_deg[v] -= 1
            if in_deg[v] == 0:
                q.append(v)

    return "".join(order) if len(order) == len(in_deg) else ""
```

**Dry-Run Trace (`words = ["wrt", "wrf", "er", "ett", "rftt"]`):**
```text
Adjacent pairs -> edges:
  ("wrt","wrf") -> t->f | ("wrf","er") -> w->e | ("er","ett") -> r->t | ("ett","rftt") -> e->r
in_deg: {w:0, e:1, r:1, t:1, f:1}
Kahn BFS: q=[w] -> pop w (e->0) -> pop e (r->0) -> pop r (t->0) -> pop t (f->0) -> pop f
order = "wertf" (len 5 == 5 unique chars -> valid!)
```

---

### Question 2: Cheapest Flights Within `K` Stops (Why Vanilla Dijkstra Fails!)
**Prompt (Google / Uber):** *Given flight prices `(src, dst, price)`, find the cheapest price from `start` to `end` with **at most `K` intermediate stops**.*

- **What the Interviewer Is Probing:** Recognizing why standard Dijkstra breaks when there is a secondary constraint (`stops <= K`)! A slightly *more expensive* path to node `X` with **fewer stops** might beat a cheaper path to `X` that runs out of stops!
- **Model L5 Walkthrough (Compare Two Clean Solutions):**
  - **Option A — Bellman-Ford (K+1 iterations — Cleanest!):** Copy `prev = dist[:]` at the start of each iteration (crucial! Without copying `prev`, one iteration can chain multiple hops!) and relax all edges `K + 1` times. **$O(K \cdot E)$ time, $O(V)$ space**.
  - **Option B — Modified Dijkstra With `min_stops[node]` Pruning:** Min-heap pops `(cost, node, stops)`. Because Dijkstra pops in strictly increasing order of `cost`, if we already visited `node` with **fewer or equal `stops`** (and lower cost!), we can skip! Otherwise update `min_stops[node] = stops` and expand (if `stops <= K`). Faster on sparse graphs with large `K`!

```python
def find_cheapest_price(n: int, flights: list[tuple[int, int, int]], src: int, dst: int, k: int) -> int:
    INF = float("inf")
    dist = [INF] * n
    dist[src] = 0

    for _ in range(k + 1):  # At most K stops == at most K + 1 flight edges
        nxt = dist[:]       # Snapshot prevents chaining >1 edge in a single round!
        updated = False
        for u, v, price in flights:
            if dist[u] != INF and dist[u] + price < nxt[v]:
                nxt[v] = dist[u] + price
                updated = True
        dist = nxt
        if not updated:
            break

    return -1 if dist[dst] == INF else int(dist[dst])
```

**Dry-Run Trace (`n=4, flights=[(0,1,100),(1,2,100),(2,3,100),(0,2,500)], src=0, dst=3, k=1`):**
```text
Init:    dist = [0, inf, inf, inf]
Round 1: nxt  = [0, 100, 500, inf]   (1 flight max: 0->1=100, 0->2=500)
Round 2: nxt  = [0, 100, 200, 600]   (2 flights max: 0->2->3 = 500+100 = 600!
                                      Notice 0->1->2->3 would need Round 3 -> rejected!)
Result: 600 (vanilla Dijkstra visiting 2 via 0->1->2=200 would have pruned 0->2=500 and FAILED!)
```

---

### Question 3: Accounts Merge / Entity Resolution at Scale
**Prompt (Meta / Atlassian):** *Given user accounts `[[name, email1, email2], ...]`, merge any two accounts sharing at least one email, returning each merged account with sorted unique emails.*

- **Model L5 Walkthrough:**
  - Map each unique email to its first owner account index.
  - Union all accounts that share an email using **Union-Find** ($O(N \cdot \alpha(N))$).
  - Group emails by `uf.find(account_idx)` and sort each group.

```python
from collections import defaultdict

def accounts_merge(accounts: list[list[str]]) -> list[list[str]]:
    uf = UnionFind(len(accounts))
    email_owner: dict[str, int] = {}

    for idx, acc in enumerate(accounts):
        for email in acc[1:]:
            if email in email_owner:
                uf.union(idx, email_owner[email])
            else:
                email_owner[email] = idx

    groups: dict[int, list[str]] = defaultdict(list)
    for email, owner_idx in email_owner.items():
        groups[uf.find(owner_idx)].append(email)

    return [[accounts[root][0], *sorted(emails)] for root, emails in groups.items()]
```

**Dry-Run Trace (`[["Ali","a@x","b@x"], ["Ali","b@x","c@x"], ["Bo","d@x"]]`):**
```text
idx=0: email_owner = {"a@x":0, "b@x":0}
idx=1: "b@x" seen at 0 -> uf.union(1, 0)! email_owner["c@x"] = 1
idx=2: email_owner["d@x"] = 2
roots: find(0)=find(1)=0 -> ["Ali", "a@x", "b@x", "c@x"]; find(2)=2 -> ["Bo", "d@x"]
```

- **Interviewer Curveball:** *"Now we have 500 million accounts across 100 machines — how does Union-Find scale?"*
  - **L5 Answer:** Single-machine Union-Find fails when the graph exceeds RAM. Switch to **Distributed Connected Components** in Spark/GraphX or Pregel (iterative **Label Propagation / Hash-to-Min** — each node broadcasts its minimum seen component ID to neighbors until convergence in $O(\log D)$ supersteps!).

---

### Question 4: Bidirectional BFS — Word Ladder / Shortest Social Graph Path
**Prompt (Meta / Amazon):** *Find the shortest transformation sequence from `beginWord` to `endWord` changing 1 letter at a time using a dictionary of 50,000 words.*

- **Model L5 Walkthrough:**
  1. **Edge Construction Optimization:** Don't compare all pairs of words ($O(N^2 \cdot L)$!). Generate 26 character mutations on the fly when $26 \cdot L$ is small (fast `set` lookup in $O(L)$!), or precompute wildcard buckets (`"h*t"`, `"*ot"`, `"ho*"`).
  2. **Bidirectional BFS:** Maintain `front = {beginWord}` and `back = {endWord}`. At each step, always expand `min(front, back, key=len)`! The instant a neighbor appears in the opposite set, return `steps + 1`!
  3. **Complexity Drop:** Reduces explored nodes exponentially from $O(b^d)$ to $O(b^{d/2})$.

```python
import string

def ladder_length(begin_word: str, end_word: str, word_list: list[str]) -> int:
    word_set = set(word_list)
    if end_word not in word_set:
        return 0

    front, back = {begin_word}, {end_word}
    word_set.discard(begin_word)
    word_set.discard(end_word)
    steps = 1

    while front and back:
        # Always expand the SMALLER frontier to minimize branching factor
        if len(front) > len(back):
            front, back = back, front
        nxt_front: set[str] = set()
        for word in front:
            for i in range(len(word)):
                prefix, suffix = word[:i], word[i + 1 :]
                for ch in string.ascii_lowercase:
                    cand = prefix + ch + suffix
                    if cand in back:
                        return steps + 1
                    if cand in word_set:
                        word_set.remove(cand)
                        nxt_front.add(cand)
        front = nxt_front
        steps += 1
    return 0
```

**Dry-Run Trace (`begin="hit", end="cog", dict=["hot","dot","dog","lot","log","cog"]`):**
```text
Init:   front={"hit"}, back={"cog"}, steps=1
Step 1: expand front({"hit"}) -> nxt={"hot"}, steps=2
Step 2: |front|=1 == |back|=1 -> expand {"hot"} -> nxt={"dot","lot"}, steps=3
Step 3: |front|=2 > |back|=1  -> SWAP! expand {"cog"} -> nxt={"dog","log"}, steps=4
Step 4: expand {"dot","lot"}  -> "dot" mutates to "dog" IN back! -> returns 4+1 = 5!
```

---

### Question 5: Currency Arbitrage / Dynamic Exchange Rate Queries
**Prompt (Stripe / Google):** *Given exchange rates `(USD, EUR, 0.92)`, `(EUR, GBP, 0.85)`, answer queries `rate(A, B)` — and follow-up: detect if an **arbitrage loop** (product of cycle rates > 1.0) exists!*

- **Model L5 Walkthrough:**
  - **Basic Queries:** Build a weighted directed graph (`u → v: rate`, `v → u: 1/rate`). Answer queries via BFS/DFS ($O(V+E)$), or if **millions of queries** with static rates, precompute **Weighted Union-Find** (`weight[x]` = ratio to root!) for **$O(1)$ amortized queries**!
  - **Follow-Up (Arbitrage Detection — Pure Math Elegance!):**
    - We want a cycle where $r_1 \cdot r_2 \cdots r_k > 1$.
    - Take $-\log$ of every edge weight: $-\log(r_1) - \log(r_2) - \dots - \log(r_k) < 0$!
    - **Multiplicative arbitrage cycle $\iff$ Negative-Weight Cycle!** Run **Bellman-Ford** ($O(V \cdot E)$) starting all nodes at `dist = 0.0` (super-source trick to catch cycles in *any* disconnected component!): if any edge can still be relaxed on the $V$-th iteration, an arbitrage loop exists!

```python
import math

def has_currency_arbitrage(currencies: list[str], rates: list[tuple[str, str, float]]) -> bool:
    """Returns True iff a cycle exists whose rate product exceeds 1.0."""
    # Super-source initialization (dist=0.0 for all nodes) catches cycles in any component
    dist: dict[str, float] = {c: 0.0 for c in currencies}
    edges = [(u, v, -math.log(rate)) for u, v, rate in rates if rate > 0]
    eps = 1e-12  # Guard against floating-point noise on exact 1.0 cycles

    for i in range(len(currencies)):
        updated = False
        for u, v, w in edges:
            if dist[u] + w < dist[v] - eps:
                dist[v] = dist[u] + w
                updated = True
                if i == len(currencies) - 1:
                    return True  # Relaxed on V-th pass => negative cycle => arbitrage!
        if not updated:
            return False
    return False
```

**Dry-Run Trace (`rates = [("USD","EUR",0.9), ("EUR","JPY",160.0), ("JPY","USD",0.0071)]`):**
```text
Product = 0.9 * 160 * 0.0071 = 1.0224 > 1.0!
Weights w = -ln(rate): USD->EUR: +0.1054, EUR->JPY: -5.0752, JPY->USD: +4.9477
Cycle sum = +0.1054 - 5.0752 + 4.9477 = -0.0221 < 0!
Pass 1..2: distances shrink around USD->EUR->JPY->USD
Pass 3 (V-th pass): dist[v] STILL decreases by 0.0221 > eps -> returns True (Arbitrage detected!)
```

---

### Chapter 8 Quick-Reference Checklist
- [ ] Do I mark BFS nodes `visited` on **enqueue**, not on dequeue?
- [ ] Do I use **3-Color DFS** or **Kahn's BFS** for directed cycle detection (never a single `visited` set)?
- [ ] When a problem adds a secondary budget (`K` stops, `K` blasts, keys held), do I immediately elevate the node to a **State-Space Graph** `(node, budget)`?
- [ ] Do I know how to pick cleanly between BFS, 0-1 BFS, Bidirectional BFS, Dijkstra, Bellman-Ford, Union-Find, and Tarjan?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Shortest-Path Matrix:** Unweighted → **BFS** (or Bidirectional BFS $O(b^{d/2})$!); `{0,1}` weights → **0-1 Deque BFS**; non-negative → **Dijkstra** (skip stale `dist > best[u]`); negative weights or `<= K` stops → **Bellman-Ford** (snapshot `prev[:]` each round!).
- **Zero-Bug Rules:** Mark BFS `visited` **on enqueue** (not dequeue!); detect directed cycles via **3-Color DFS** (White/Gray/Black) or **Kahn's BFS Topo Sort** (`len(order) < V`).
- **Connectivity & SPOFs:** **Union-Find** (iterative path halving + union by size → $O(\alpha(N))$) for dynamic components/MST; **Tarjan's** (`low[v] > disc[u]`) for network bridges!
- **Hidden Graph Trick:** Currency arbitrage ($\prod r_i > 1$) transforms via $-\log(r_i)$ directly into **Bellman-Ford negative-cycle detection**!
