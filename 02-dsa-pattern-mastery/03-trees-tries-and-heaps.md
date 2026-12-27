# Chapter 7: Trees, Tries & Heaps

> *"Hierarchical structures power almost every real system you use — file systems, B+ Tree indexes, URL routers, autocomplete engines, task schedulers, and LSM compaction merges. Mastering trees, tries, and heaps is equally about recursion discipline and real-world engineering."*

---

> **30-Second Real-World Hook:** Go's `httprouter`, Linux IP routing tables, and Elasticsearch autocomplete all abandoned naive 26-slot Tries because pointer chasing blew out L1/L2 caches and gigabytes of RAM — switching to **Compressed Radix Trees** and precomputed Top-K nodes. In interviews, crisp recursion contracts and heap invariants win offers.

## 1. The Interview Signal

| Topic | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Tree Recursion** | Mutates messy global variables without clear recursive return contracts; ignores skewed-tree stack overflow. | Defines crisp **Post-Order (Bottom-Up)** vs. **Pre-Order (Top-Down)** contracts, separates *"value returned to parent"* from *"global answer updated at node"*, and knows when to convert to iterative stack. |
| **Tries (Prefix Trees)** | Always builds a `[26]` array per node (crashes on Unicode/punctuation or wastes gigabytes of RAM). | Weighs `dict` vs. fixed array vs. **Compressed Radix Tree** (memory savings), handles prefix vs. exact-word flags (`is_end`), and caches Top-K suggestions at nodes for $O(L)$ autocomplete. |
| **Heaps / Priority Queues** | Uses `sort()` repeatedly ($O(N \log N)$ per step) or tries to call `heap.remove(x)` ($O(N)$!). | Masters **Top-K Min-Heap ($O(N \log K)$)**, **K-Way Stream Merge**, **Two-Heap Running Median**, and **Lazy Deletion** (HashMap of tombstones) to achieve $O(\log N)$ arbitrary deletion! |
| **Dynamic Range Queries** | Doesn't know what to use when array elements are *updated* between range-sum queries. | Immediately deploys a **Fenwick Tree (BIT)** (15 lines of code!) or **Segment Tree** for $O(\log N)$ point updates + range queries. |

---

## 2. Core Mechanics & Mental Models

### 2.1 The Two Tree Recursion Archetypes

Almost every non-trivial Binary Tree interview problem (Google/Meta/Microsoft favorite!) fits one of two clean mental models:

1. **Top-Down (Pre-Order — Pass State Down):** Parent knows something the child needs (e.g., `min_allowed`, `max_allowed` for **Validate BST**, or `running_sum` for **Path Sum**).
2. **Bottom-Up (Post-Order — Aggregate Info Up):** Parent computes its answer from `(left_result, right_result)` — **the most powerful pattern in tree interviews**!
   - **Key Insight for Path/Diameter Problems:** A path through `node` can bend (`left → node → right`) to form a **candidate global answer**, *but* what `node` **returns to its parent** can only take **one** branch (`node + max(left, right)`) so the path doesn't fork!

```
          [Parent]
             │  ◄── Can only return ONE single branch upward (no forking!)
           [Node]
          /      \
     (Left)      (Right)   ◄── Complete candidate path CAN bend through Node!
```

---

### 2.2 Lowest Common Ancestor (LCA) — 3 Variants You Must Know Cold

1. **Standard Binary Tree LCA ($O(N)$):** Post-order DFS. If `root in (None, p, q)`, return `root`. Recurse `left` and `right`. If **both** are non-null, `root` is the split point (LCA)! Otherwise return the non-null side.
   - *Senior Trap:* What if `p` or `q` might **not exist** in the tree? The standard shortcut returns `p` even if `q` is missing! Fix: track a boolean/count of found targets and only return the candidate if `found == 2`.
2. **BST LCA ($O(H)$):** Exploits ordering — move left if both `< root.val`, right if both `> root.val`, else `root` is LCA! Pure **$O(1)$ space** iteratively.
3. **LCA With Parent Pointers ($O(H)$ time, $O(1)$ space):** Identical to **Intersection of Two Linked Lists**! Walk pointer `a` from `p` and `b` from `q`; when one hits `None`, redirect it to the *other* start node. They meet at the exact LCA in at most `h1 + h2` steps!

---

### 2.3 Tries & Radix Trees (Prefix Trees in Real Systems)

```
Trie for ["app", "apple", "api", "bat"]:         Compressed Radix Tree (HTTP Routers / IP Tables):
        (root)                                          (root)
       /      \                                        /      \
      a        b                                    "ap"      "bat"*
      |        |                                   /    \
      p        a                                "p"*    "i"*
     / \       |                                 |
    p*  i*     t*                              "le"*
    |
    l
    |
    e*
```

- **Time:** Insert / Search / Prefix check in **$O(L)$** (length of word — independent of how many millions of words are stored!).
- **Memory Reality Check:** A naive Trie with a 26-pointer array per node wastes ~200+ bytes per character. In production (Go `httprouter`, Linux IP routing, Redis):
  - Use a **Radix Tree (Patricia Trie)** to compress single-child chains (`"b" → "a" → "t"` becomes `"bat"`), slashing node count and pointer-chasing cache misses by 5x–10x!

---

### 2.4 Heaps — The Four Senior Patterns

1. **Top-K Elements ($O(N \log K)$):** Keep a **Min-Heap of size $K$** for the *K largest* elements (evict the smallest whenever size exceeds $K$). Never put all $N$ items in a Max-Heap ($O(N \log N)$ space/time) when $K \ll N$! *(And for offline unsorted arrays, mention **Quickselect** gives $O(N)$ average time!)*
2. **K-Way Merge ($O(N \log K)$):** Merge $K$ sorted lists/files/logs using a size-$K$ Min-Heap (seen in Chapter 5's External Merge Sort and LSM-Tree compaction!).
3. **Two-Heap Running Median ($O(\log N)$ insert, $O(1)$ median):**
   - `low` (**Max-Heap**, negated values in Python): holds the smaller half.
   - `high` (**Min-Heap**): holds the larger half.
   - **Balance Invariant:** `len(low) == len(high)` OR `len(low) == len(high) + 1`, and `max(low) <= min(high)`.
4. **Lazy Deletion Heap ($O(\log N)$ arbitrary delete!):**
   - Standard binary heaps do **not** support $O(\log N)$ removal of an arbitrary element by value.
   - **Fix:** Maintain a HashMap `deleted[val] += 1` (tombstone count) alongside the heap. Whenever you peek/pop the heap top, discard stale entries while `deleted[heap[0]] > 0`! *(Note: track `valid_size` separately from `len(heap)`!)*

---

### 2.5 Fenwick Tree (Binary Indexed Tree) — 15 Lines of Dynamic Range Magic

When an interviewer asks: *"Support `update(index, delta)` AND `range_sum(left, right)` in $O(\log N)$"* — don't panic trying to write a 100-line Segment Tree unless you need range-min/max or lazy range updates. A **Fenwick Tree (1-indexed)** does dynamic prefix sums in 15 lines using `i & -i` (lowest set bit):

```python
class FenwickTree:
    """O(log N) point update and prefix/range sum queries; O(N) space."""
    def __init__(self, n: int) -> None:
        self.n = n
        self.tree = [0] * (n + 1)

    def update(self, idx: int, delta: int) -> None:
        i = idx + 1  # Convert 0-based to 1-based
        while i <= self.n:
            self.tree[i] += delta
            i += i & -i  # Move up to covering parent ranges

    def prefix_sum(self, idx: int) -> int:
        s, i = 0, idx + 1
        while i > 0:
            s += self.tree[i]
            i -= i & -i  # Strip lowest set bit to jump to previous disjoint range
        return s

    def range_sum(self, left: int, right: int) -> int:
        return self.prefix_sum(right) - (self.prefix_sum(left - 1) if left > 0 else 0)
```

---

## 3. Worked Production Examples & Code

### Example 1: Binary Tree Maximum Path Sum (Bottom-Up Post-Order Mastery)

**Problem:** Find the maximum sum of *any* non-empty path between any two nodes (values can be **negative**!).

```python
from typing import Optional

class TreeNode:
    def __init__(self, val: int = 0, left: Optional["TreeNode"] = None, right: Optional["TreeNode"] = None):
        self.val = val
        self.left = left
        self.right = right

def max_path_sum(root: Optional[TreeNode]) -> int:
    if not root:
        return 0

    best = float("-inf")

    def max_gain(node: Optional[TreeNode]) -> int:
        nonlocal best
        if not node:
            return 0

        # Ignore negative subtrees (clamping at 0 means "don't extend into that child")
        left_gain = max(max_gain(node.left), 0)
        right_gain = max(max_gain(node.right), 0)

        # Complete path bending through 'node' (candidate global optimum)
        best = max(best, node.val + left_gain + right_gain)

        # Return best SINGLE downward branch to parent (cannot fork!)
        return node.val + max(left_gain, right_gain)

    max_gain(root)
    return int(best)
```
- **Edge Cases Handled Cleanly:** All-negative tree (`[-3]` returns `-3`, NOT `0` because `best` starts at `-inf` and every node updates `best` with `node.val + 0 + 0`!).

---

### Example 2: Sliding Window Median (Two Heaps + Lazy Deletion — Google / Meta Hard)

Shows **both** the Two-Heap invariant AND Lazy Deletion working together cleanly:

```python
import heapq
from collections import defaultdict

class DualHeapMedian:
    def __init__(self) -> None:
        self.low: list[int] = []   # Max-heap (store negated values)
        self.high: list[int] = []  # Min-heap
        self.delayed: dict[int, int] = defaultdict(int)
        self.low_size = 0          # Count of NON-deleted elements in low
        self.high_size = 0         # Count of NON-deleted elements in high

    def _prune(self, heap: list[int], is_max_heap: bool) -> None:
        while heap:
            val = -heap[0] if is_max_heap else heap[0]
            if self.delayed[val] > 0:
                self.delayed[val] -= 1
                if self.delayed[val] == 0:
                    del self.delayed[val]
                heapq.heappop(heap)
            else:
                break

    def _rebalance(self) -> None:
        if self.low_size > self.high_size + 1:
            val = -heapq.heappop(self.low)
            heapq.heappush(self.high, val)
            self.low_size -= 1
            self.high_size += 1
            self._prune(self.low, True)
        elif self.low_size < self.high_size:
            val = heapq.heappop(self.high)
            heapq.heappush(self.low, -val)
            self.high_size -= 1
            self.low_size += 1
            self._prune(self.high, False)

    def add(self, num: int) -> None:
        if not self.low or num <= -self.low[0]:
            heapq.heappush(self.low, -num)
            self.low_size += 1
        else:
            heapq.heappush(self.high, num)
            self.high_size += 1
        self._rebalance()

    def remove(self, num: int) -> None:
        self.delayed[num] += 1
        if num <= -self.low[0]:
            self.low_size -= 1
            if num == -self.low[0]:
                self._prune(self.low, True)
        else:
            self.high_size -= 1
            if self.high and num == self.high[0]:
                self._prune(self.high, False)
        self._rebalance()

    def median(self) -> float:
        if self.low_size > self.high_size:
            return float(-self.low[0])
        return (-self.low[0] + self.high[0]) / 2.0
```
- **Complexity:** $O(N \log K)$ time, $O(N)$ worst-case space (lazy tombstones are cleaned up as they reach heap tops; in long-running streams, periodically compact if `len(heap) > 2 * valid_size`!).

---

## 4. The Gauntlet (Tier-1 Interview Questions)

### Question 1: Serialize and Deserialize a Binary (or N-ary) Tree
**Prompt (Google / Microsoft / Meta):** *Design an algorithm to serialize an arbitrary binary tree (including negative values and duplicates) into a string and reconstruct the exact original tree.*

- **Model L5 Walkthrough:**
  - **Pre-order DFS With Null Sentinels (`"#"`):** Visit `node` → emit `str(node.val)`, recurse left, recurse right; emit `"#"` for `None`.
  - **Why Pre-order + Nulls works uniquely (without needing both Pre+Inorder!):** Null sentinels explicitly mark every leaf boundary, so during deserialization a single pass over an iterator (`iter(tokens)`) reconstructs the exact tree in **$O(N)$ time and $O(N)$ space** — even with duplicate node values!

```python
from typing import Iterator, Optional

class TreeCodec:
    def serialize(self, root: Optional[TreeNode]) -> str:
        tokens: list[str] = []
        def dfs(node: Optional[TreeNode]) -> None:
            if not node:
                tokens.append("#")
                return
            tokens.append(str(node.val))
            dfs(node.left)
            dfs(node.right)
        dfs(root)
        return ",".join(tokens)

    def deserialize(self, data: str) -> Optional[TreeNode]:
        it: Iterator[str] = iter(data.split(","))
        def build() -> Optional[TreeNode]:
            tok = next(it)
            if tok == "#":
                return None
            node = TreeNode(int(tok))
            node.left = build()
            node.right = build()
            return node
        return build()
```

**Dry-Run Trace (`Tree: 1 -> left:2, right:3(left:4, right:5)`):**
```text
serialize(1)   -> tokens = ["1", "2", "#", "#", "3", "4", "#", "#", "5", "#", "#"]
deserialize():
  tok="1" -> Node(1); build left:
    tok="2" -> Node(2); left="#"->None, right="#"->None -> returns Node(2)
  build right:
    tok="3" -> Node(3); left=Node(4), right=Node(5) -> returns Node(3)
Single linear iterator pass — zero list slicing!
```

- **Follow-up (N-ary Tree & BST):**
  - **N-ary Tree:** Emit `(val, child_count)` (e.g., `"5,3,..."`) or an end-of-children marker `")"` so deserialization knows exactly when a node's children end.
  - **BST Only:** You don't even need null sentinels! Emit just Pre-order values, and deserialize using `(min_bound, max_bound)` — cuts wire size by ~50%!

---

### Question 2: Autocomplete Engine With Top-3 Hot Queries (Trie + Caching)
**Prompt (Google / Atlassian):** *Design an in-memory search autocomplete class supporting `input(char)` returning the top 3 historical queries matching the current prefix (ranked by frequency, tie-broken lexicographically).*

- **Model L5 Walkthrough:**
  - **Naive Trie:** Walk down to the prefix node ($O(L)$), then DFS the entire subtree to collect all sentences and sort ($O(S \log S)$ — way too slow for prefix `"a"` with 100K words!).
  - **Senior Optimization:** Cache a small sorted list (size $\le 3$) of `top3` hot queries **directly on every Trie node** along the word's path!
    - On `input(char)`: maintain a `curr_node` cursor! Moving one character forward is **$O(1)$**, returning `curr_node.top3` is **$O(1)$**!
    - On finishing a query (weight update): walk the $L$ nodes along the path and update each node's 3-element list in **$O(L)$**!

```python
from collections import defaultdict

class _AutoNode:
    __slots__ = ("children", "top3")
    def __init__(self) -> None:
        self.children: dict[str, _AutoNode] = {}
        self.top3: list[str] = []

class AutocompleteSystem:
    def __init__(self, sentences: list[str], times: list[int]) -> None:
        self.root = _AutoNode()
        self.freq: dict[str, int] = defaultdict(int)
        self.buf: list[str] = []
        self.curr: _AutoNode | None = self.root
        for s, t in zip(sentences, times):
            self._add(s, t)

    def _add(self, sentence: str, delta: int) -> None:
        self.freq[sentence] += delta
        node = self.root
        for ch in sentence:
            node = node.children.setdefault(ch, _AutoNode())
            if sentence not in node.top3:
                node.top3.append(sentence)
            # Keep at most 3 items sorted by (-frequency, lexicographical)
            node.top3.sort(key=lambda s: (-self.freq[s], s))
            if len(node.top3) > 3:
                node.top3.pop()

    def input(self, ch: str) -> list[str]:
        if ch == "#":
            self._add("".join(self.buf), 1)
            self.buf.clear()
            self.curr = self.root
            return []
        self.buf.append(ch)
        if self.curr is not None:
            self.curr = self.curr.children.get(ch)
        return list(self.curr.top3) if self.curr else []
```

**Dry-Run Trace (`sentences=["i love", "island", "i love leetcode"], times=[5, 3, 2]`):**
```text
input('i') -> curr=root['i']     -> top3 = ["i love", "island", "i love leetcode"] (O(1)!)
input(' ') -> curr=curr[' ']     -> top3 = ["i love", "i love leetcode"]
input('a') -> curr=None (miss)   -> returns []
input('#') -> inserts "i a" (freq=1), updates top3 on 'i',' ','a', resets curr=root -> []
```

- **Interviewer Curveball:** *"Memory is tight — storing full strings on every Trie node duplicates strings 20x!"*
  - **L5 Answer:** "Store compact integer `sentence_id`s in `top3` referencing a single global `id → (text, freq)` table, and only cache `top3` on hot/high-depth nodes (or cap prefix depth to 20 chars)!"

---

### Question 3: Word Search II (Grid Backtracking + Trie Pruning)
**Prompt (Microsoft / Amazon / Meta):** *Given an $M \times N$ character board and a dictionary of 30,000 words, return all words present on the board.*

- **Model L5 Walkthrough:**
  - Searching each word separately takes $O(W \cdot M \cdot N \cdot 3^L)$ (times out!).
  - **Optimal Approach:** Build a **Trie** from all 30,000 words, then run a single DFS starting from each grid cell, walking the grid and Trie **simultaneously** (prune immediately if `board[r][c]` isn't a child of `trie_node`!).
  - **Two Crucial Senior Pruning Optimizations:**
    1. Clear `node.word = None` once matched to prevent duplicate results without needing a `set`.
    2. **Prune empty Trie branches bottom-up** (`if not child.children: del node.children[ch]`)! Once all words under a prefix are found, future grid traversals skip that dead branch completely — often yielding a **10x real-world speedup**!

```python
class _TrieNode:
    __slots__ = ("children", "word")
    def __init__(self) -> None:
        self.children: dict[str, _TrieNode] = {}
        self.word: str | None = None

def find_words(board: list[list[str]], words: list[str]) -> list[str]:
    root = _TrieNode()
    for w in words:
        node = root
        for ch in w:
            node = node.children.setdefault(ch, _TrieNode())
        node.word = w

    rows, cols = len(board), len(board[0])
    found: list[str] = []

    def dfs(r: int, c: int, parent: _TrieNode) -> None:
        ch = board[r][c]
        node = parent.children.get(ch)
        if node is None:
            return
        if node.word is not None:
            found.append(node.word)
            node.word = None  # Deduplicate without a separate set!

        board[r][c] = "#"  # Mark visited in-place (O(1) extra space)
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and board[nr][nc] in node.children:
                dfs(nr, nc, node)
        board[r][c] = ch   # Backtrack: restore cell

        # Bottom-up Trie pruning: delete exhausted branches immediately!
        if not node.children and node.word is None:
            del parent.children[ch]

    for r in range(rows):
        for c in range(cols):
            if board[r][c] in root.children:
                dfs(r, c, root)
    return found
```

**Dry-Run Trace (`board=[['o','a'], ['e','t']], words=["oath", "eat", "oat"]`):**
```text
(0,0)='o' -> matches root['o'] -> board[0][0]='#'
  -> (0,1)='a' -> matches 'o'->'a' -> board[0][1]='#'
    -> (1,1)='t' -> matches 'o'->'a'->'t' -> node.word="oat" FOUND! node.word=None
      -> no neighbor 'h' -> backtrack (1,1)='t'
      -> 't' still has child 'h', so keep branch; backtrack (0,1)='a', (0,0)='o'
(1,0)='e' -> 'e'->'a' (not adjacent) -> prune instantly!
Result: ["oat"]
```

---

### Question 4: Meeting Rooms / Server Task Assignment With Priority (Two-Heap Simulation)
**Prompt (Google):** *You have `M` servers with weights `servers[i]` and a stream of tasks with durations `tasks[j]` arriving at second `j`. Always assign a task to the free server with the **smallest weight** (tie-break by smallest index). If no server is free, wait until the earliest server finishes.*

- **Model L5 Walkthrough:**
  - Maintain **two Min-Heaps**:
    1. `free_servers`: `(weight, server_idx)`
    2. `busy_servers`: `(free_time, weight, server_idx)`
  - Maintain a monotonically advancing clock `t = max(t, task_arrival_time)`.
  - If `free_servers` is empty, fast-forward clock: `t = max(t, busy_servers[0][0])`!
  - Pop all servers from `busy_servers` with `free_time <= t` and push them onto `free_servers`.
  - Pop the best server from `free_servers`, record assignment, and push `(t + duration, weight, idx)` onto `busy_servers`.
  - **Complexity:** $O((N + M) \log M)$ time, $O(M)$ space. Zero time-step simulation loops (handles $duration = 10^9$ instantaneously!).

```python
import heapq

def assign_tasks(servers: list[int], tasks: list[int]) -> list[int]:
    free: list[tuple[int, int]] = [(w, idx) for idx, w in enumerate(servers)]
    heapq.heapify(free)
    busy: list[tuple[int, int, int]] = []  # (free_time, weight, server_idx)

    ans: list[int] = []
    t = 0
    for j, duration in enumerate(tasks):
        t = max(t, j)
        if not free:
            # Fast-forward clock directly to earliest finishing server!
            t = max(t, busy[0][0])
        while busy and busy[0][0] <= t:
            _, w, idx = heapq.heappop(busy)
            heapq.heappush(free, (w, idx))

        w, idx = heapq.heappop(free)
        ans.append(idx)
        heapq.heappush(busy, (t + duration, w, idx))
    return ans
```

**Dry-Run Trace (`servers = [3, 3, 2], tasks = [1, 2, 3, 2]`):**
```text
Init: free=[(2,2), (3,0), (3,1)], busy=[]
j=0 (dur=1): t=0 -> pop (2,2) -> ans=[2], busy=[(1,2,2)]
j=1 (dur=2): t=1 -> release (1,2,2) -> free=[(2,2),(3,0),(3,1)] -> pop (2,2) -> ans=[2,2], busy=[(3,2,2)]
j=2 (dur=3): t=2 -> busy[0]=3>2 -> pop (3,0) -> ans=[2,2,0], busy=[(3,2,2),(5,3,0)]
j=3 (dur=2): t=3 -> release (3,2,2) -> pop (2,2) -> ans=[2,2,0,2], busy=[(5,2,2),(5,3,0)]
Result: [2, 2, 0, 2]
```

---

### Question 5: Count of Smaller Numbers After Self (Dynamic Order Statistics)
**Prompt (Google Hard):** *Given `nums`, return an array `counts` where `counts[i]` is the number of elements to the right of `i` that are strictly smaller than `nums[i]`.*

- **Model L5 Walkthrough (Two Clean $O(N \log N)$ Solutions):**
  - **Approach A — Coordinate Compression + Fenwick Tree (Cleanest in 20 lines!):** Map distinct values to dense ranks `0..U-1`. Scan `nums` **from right to left**: query `bit.prefix_sum(rank[x] - 1)` for how many smaller elements are already seen to the right, then call `bit.update(rank[x], +1)`.
  - **Approach B — Merge Sort Inversion Counting:** During Merge Sort on `(val, original_idx)` pairs, whenever an element from the left half is placed after `right_count` elements from the right half, add `right_count` to `counts[original_idx]`.

```python
def count_smaller(nums: list[int]) -> list[int]:
    # Coordinate compression handles negatives & huge values (e.g., -10^9..10^9)
    sorted_unique = sorted(set(nums))
    rank = {v: i for i, v in enumerate(sorted_unique)}
    bit = FenwickTree(len(sorted_unique))

    ans = [0] * len(nums)
    for i in range(len(nums) - 1, -1, -1):
        r = rank[nums[i]]
        ans[i] = bit.prefix_sum(r - 1) if r > 0 else 0
        bit.update(r, 1)
    return ans
```

**Dry-Run Trace (`nums = [5, 2, 6, 1]` → `rank = {1:0, 2:1, 5:2, 6:3}`):**
```text
i=3 (val=1, r=0): smaller=0 (r==0)       -> BIT.update(0, +1) -> freq=[1,0,0,0]
i=2 (val=6, r=3): prefix_sum(2) = 1      -> BIT.update(3, +1) -> freq=[1,0,0,1]
i=1 (val=2, r=1): prefix_sum(0) = 1      -> BIT.update(1, +1) -> freq=[1,1,0,1]
i=0 (val=5, r=2): prefix_sum(1) = 2      -> BIT.update(2, +1) -> freq=[1,1,1,1]
Result: [2, 1, 1, 0]
```

---

### Chapter 7 Quick-Reference Checklist
- [ ] In tree recursion, do I explicitly separate "return value to parent" from "global optimum at current node"?
- [ ] Do I know all 3 LCA variants (General Tree + missing-node check, BST $O(1)$ space, Parent-pointer $O(1)$ space)?
- [ ] Can I implement Two-Heap Running Median and Lazy Deletion Heap without $O(N)$ `heap.remove()`?
- [ ] Can I write a 15-line Fenwick Tree (BIT) when dynamic range sums + updates appear?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Tree Recursion Contract:** Separate **value returned to parent** (single non-forking branch) from **global optimum updated at node** (bending path `left → node → right`)!
- **3 LCA Variants:** General Tree post-order (verify both exist if optional!), BST $O(1)$-space walk, and Parent-Pointer 2-pointer intersection ($O(1)$ space).
- **4 Heap Patterns:** Top-K = **Min-Heap size K** ($O(N \log K)$); K-Way Merge; Two-Heap Median (`len(low)` equals `len(high)` or `len(high)+1`); **Lazy Deletion** with tombstone map (`valid_size` tracked separately!).
- **Dynamic Range Sums:** Write a **15-line 1-indexed Fenwick Tree (BIT)** (`i += i & -i` / `i -= i & -i`) for $O(\log N)$ updates + prefix queries.
