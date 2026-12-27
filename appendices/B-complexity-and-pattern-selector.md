# Appendix B: Algorithm Pattern Selector & Complexity Reference

> *"In a 45-minute coding interview, identifying the exact pattern in the first 3 minutes is 80% of the battle. Use this symptom-to-pattern lookup table to build instant muscle memory."*

---

## 1. The Master Interview Pattern Selector

| Problem Clue / Symptom | First Pattern to Reach For | Target Complexity | Classic Trap to Watch Out For |
| :--- | :--- | :--- | :--- |
| Contiguous subarray/substring + **non-negative** numbers or char counts | **Sliding Window** (Ch 6) | $O(N)$ time, $O(1)$/$O(\Sigma)$ | Breaks completely if array has **negative numbers**! |
| Contiguous subarray sum **`== K`** with **negative numbers** | **Prefix Sum + HashMap** (Ch 6) | $O(N)$ time, $O(N)$ space | Forgetting initial `{0: 1}` entry; negative `%` in Java/Go! |
| Shortest subarray sum **`>= K`** with **negative numbers** | **Prefix Sum + Monotonic Deque** (Ch 6) | $O(N)$ time, $O(N)$ space | Trying to hack Sliding Window when sum drops `< 0`. |
| Next Greater/Smaller Element, Histogram Area, Window Max | **Monotonic Stack / Deque** (Ch 6) | $O(N)$ amortized | Store **indices**, not values; check `<` vs `<=` for duplicates! |
| *"Minimize the Maximum"* or *"Maximize the Minimum"* + monotonic check | **Binary Search on Answer Space** (Ch 6) | $O(N \log(\text{Range}))$ | Use the half-open `first_true` `[lo, hi+1)` template! |
| Overlapping schedules, peak concurrency, bulk range `+delta` updates | **Sweep Line / Difference Array** (Ch 6) | $O(N \log N)$ / $O(N+M)$ | At equal timestamps, process **`end (-1)` BEFORE `start (+1)`**! |
| Top `K` elements, K-Way Merge, Running Median | **Min-Heap ($K$) / Two Heaps + Lazy Delete** (Ch 7) | $O(N \log K)$ / $O(\log N)$ | Never call `heap.remove(x)` ($O(N)$) — use tombstone Lazy Delete! |
| Dynamic array point updates + range sums | **Fenwick Tree (BIT)** / Segment Tree (Ch 7) | $O(\log N)$ update & query | Fenwick Tree is **1-indexed** (`i += i & -i`). |
| Prefix lookup, Autocomplete, Word Search II, URL Router | **Trie / Compressed Radix Tree** (Ch 7) | $O(L)$ per op | Prune empty Trie branches in grid DFS; watch Unicode charset! |
| Shortest path — **Unweighted** | **BFS / Multi-Source / Bidirectional BFS** (Ch 8) | $O(V + E)$ | Mark `visited` on **ENQUEUE**, never on dequeue! |
| Shortest path — **Weights `{0, 1}`** | **0-1 BFS (Deque)** (Ch 8) | $O(V + E)$ | Push 0-cost to front, 1-cost to back! |
| Shortest path — **Non-negative weights** | **Dijkstra (Min-Heap)** (Ch 8) | $O((V+E) \log V)$ | Skip stale popped entries (`if d > dist[u]: continue`); fails on negative edges! |
| Shortest path — **Negative edges OR $\le K$ stops** | **Bellman-Ford** (Ch 8) | $O(K \cdot E)$ / $O(V \cdot E)$ | Copy `prev = dist[:]` each iteration for exact $K$-stop bound! |
| Dependencies, Build order, Directed cycle detection | **Kahn's BFS Topological Sort / 3-Color DFS** (Ch 8) | $O(V + E)$ | Single `visited` set fails on directed diamonds — use 3 colors! |
| Dynamic edge connectivity, Accounts Merge, MST | **Union-Find (DSU)** (Ch 8) | $O(\alpha(N)) \approx O(1)$ | Include both Path Compression AND Union by Size/Rank! |
| Network Single Points of Failure (Bridges / Articulation) | **Tarjan's Algorithm (`low[v] > disc[u]`)** (Ch 8) | $O(V + E)$ | Skip immediate `parent` edge in undirected DFS! |
| Optimal subset/partition/coin choice (**overlapping subproblems**) | **DP (5-Step Derivation)** (Ch 9) | `States × Transition` | 0/1 Knapsack loops capacity **backwards**; Unbounded loops **forwards**! |
| Small set assignment / visiting all nodes ($N \le 20$) | **Bitmask DP** (Ch 9) | $O(N \cdot 2^N)$ | Check $2^{20} \approx 10^6$ fits comfortably! |
| Data exceeds RAM (100 GB file / 4B ints / 10B stream) | **External Merge Sort / Bitmap / Reservoir / HLL** (Ch 5) | $O(K)$ / $O(1)$ RAM | Always ask about memory budget & streaming constraints! |

---

## 2. Core Data Structure Time & Space Complexity Matrix

| Data Structure | Access / Search | Insert | Delete | Auxiliary Space | Production Hardware Reality |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Dynamic Array (`list` / `ArrayList`)** | $O(1)$ idx / $O(N)$ scan | $O(1)$ amort end / $O(N)$ mid | $O(1)$ end / $O(N)$ mid | $O(N)$ | **Best L1 cache locality** (contiguous prefetching!) |
| **Hash Table (`dict` / `HashMap`)** | $O(1)$ avg / $O(N)$ worst | $O(1)$ amort | $O(1)$ avg | $O(N)$ | String hashing is $O(L)$! Use SipHash seed vs DoS. |
| **Doubly Linked List / `deque`** | $O(N)$ | $O(1)$ w/ node ptr | $O(1)$ w/ node ptr | $O(N)$ | Poor cache locality (pointer chasing); great for LRU/queues. |
| **Balanced BST (`TreeMap` / Red-Black)** | $O(\log N)$ | $O(\log N)$ | $O(\log N)$ | $O(N)$ | Ordered predecessor/successor & range scans! |
| **Binary Heap (`heapq` / `PriorityQueue`)** | $O(1)$ min/max | $O(\log N)$ | $O(\log N)$ top / $O(N)$ arb | $O(N)$ | Array-backed (cache-friendly!); `heapify` is **$O(N)$**! |
| **Trie (Prefix Tree)** | $O(L)$ | $O(L)$ | $O(L)$ | $O(\text{chars})$ | Compress with **Radix Tree** to cut pointer RAM 5×–10×! |
| **Bloom Filter** | $O(k)$ | $O(k)$ | No* (Counting BF) | $O(m)$ bits | **0% false negatives**, tunable ~1% false positives! |
| **HyperLogLog** | $O(1)$ cardinality | $O(1)$ | No | **~12 KB fixed!** | ~0.81% error for billions of uniques; **mergeable**! |
