# Chapter 9: Dynamic Programming & Greedy Proof Techniques

> *"Dynamic Programming is not black magic — it is simply DAG shortest/longest path over a well-defined state space. And Greedy is never a 'vibe' — if you cannot prove it with a 2-sentence Exchange Argument, assume it's wrong and fall back to DP."*

---

> **30-Second Real-World Hook:** A single 50-character input string sent to a production Node.js regex validator (`(a+)+b`) froze an entire web tier for 45 seconds (**ReDoS catastrophic backtracking**, $O(2^N)$) — whereas a 15-line DP/NFA engine (Google RE2) runs in guaranteed $O(M \cdot N)$. Understanding Backtracking vs. DP vs. Greedy prevents outages and unlocks Google Hard rounds.

## 1. The Interview Signal

DP and Greedy problems are Google's and Microsoft's favorite filter for algorithmic rigor. Many strong engineers freeze on DP because they try to leap straight to a cryptic 2D bottom-up table instead of deriving the state cleanly.

| Topic | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **DP Approach** | Guesses a 2D array from memory; struggles when constraints shift slightly. | Uses the **5-Step Derivation** (Plain-English State → Recurrence → Memoized Top-Down → Bottom-Up Tabulation → Rolling-Array Space Optimization) and reconstructs the actual solution path when asked! |
| **Greedy vs. DP** | Applies Greedy optimistically ("looks like sorting by biggest works") and fails on a hidden counterexample. | Explicitly tests Greedy with a **small adversarial counterexample** first, and when Greedy *does* work, states a crisp **Exchange Argument** proof! |
| **State Explosion** | Doesn't check how many states `dp(i, j, k)` creates before coding. | Multiplies state dimensions upfront (`N × M × K = 10^8` → too big!) and immediately looks for **redundant state variables** or **state-value swapping**! |

---

## 2. Core Mechanics & Mental Models

### 2.1 The 5-Step Senior DP Derivation Framework

Never jump straight to bottom-up `dp[i][j]` loops in an interview unless the recurrence is trivial. Follow this systematic pipeline:

1. **Define the State in One Unambiguous Sentence:**
   - *Bad:* "`dp[i][j]` is the answer for `i` and `j`."
   - *Senior:* "`dp(i, j)` = minimum edit operations to transform prefix `s1[0..i-1]` into `s2[0..j-1]`."
   - **Rule:** Every variable that changes the *future* decisions must be in the state; nothing else!
2. **Write the Recurrence (Choices) & Base Cases:** Enumerate all transitions out of `state`. Verify the transition graph is a **DAG (no cycles!)**.
3. **Compute Complexity Before Coding:** `Time = (# of unique states) × (work per state)`.
4. **Code Clean Top-Down Memoization (`@lru_cache` / memo dict) OR Bottom-Up Tabulation:**
   - Top-down is far less error-prone for complex recurrences (Tree DP, Bitmask DP, Interval DP) and only computes *reachable* states.
   - Bottom-up eliminates recursion stack overhead and unlocks **Step 5**.
5. **Optimize Space (Rolling Array):** If `dp[i]` only depends on `dp[i-1]`, drop the first dimension from $O(N \cdot M)$ down to **$O(M)$** (or even $O(1)$ for 1D state machines!).

---

### 2.2 The 6 Core DP Archetypes (Pattern Recognition Table)

| Archetype | Canonical State | Key Insight / Loop Order | Iconic Problems |
| :--- | :--- | :--- | :--- |
| **1. Linear / State Machine** | `dp[i][state]` (e.g., `HOLD`, `SOLD`, `COOLDOWN`) | Often collapses to **$O(1)$ space** (just 2–3 variables!). | House Robber, Stock Trading w/ Cooldown & Fee, Decode Ways |
| **2. Two-Sequence / Grid** | `dp[i][j]` for prefixes `A[:i], B[:j]` | Compare `A[i-1]` vs `B[j-1]` (match vs. insert/delete/replace). | Edit Distance (Diff), LCS, Regex / Wildcard Matching |
| **3. Knapsack (0/1 vs Unbounded)** | `dp[i][cap]` → rolling `dp[cap]` | **0/1 Knapsack:** iterate `cap` **BACKWARDS** (`W → w`) so each item is used once! **Unbounded:** iterate `cap` **FORWARDS** (`w → W`)! | Partition Equal Subset Sum, Coin Change, Target Sum |
| **4. Interval DP** | `dp[l][r]` = best answer on subarray `nums[l..r]` | Loop by **interval length `len = 2..N`**; try every split point `k` in `[l..r]`. Think about the **LAST** action in `[l..r]`! | Burst Balloons, Matrix Chain Multiplication, Minimum Cost to Cut a Stick |
| **5. Tree DP** | `dfs(u) -> (take_u, skip_u)` | Post-order DFS returning a small tuple of states per node! | House Robber III, Binary Tree Cameras, Tree Re-Rooting |
| **6. Bitmask DP ($N \le 20$)** | `dp[mask][last]` | `mask` is an integer bitset of visited/assigned items ($2^N$ states). | Traveling Salesperson (TSP), Partition to K Equal Subsets, Job Assignment |

> **Golden Rule of 0/1 vs. Unbounded Knapsack (1D Space Optimization):**
> - **0/1 (use each item at most once):** `for cap in range(target, weight - 1, -1):` *(Reverse order reads previous row's untouched values!)*
> - **Unbounded (unlimited copies):** `for cap in range(weight, target + 1):` *(Forward order intentionally reuses updated values from the current item!)*
> - **Combinations vs. Permutations (Coin Change 2 vs. Combination Sum IV):**
>   - Outer loop = `coins`, Inner loop = `amount` → counts **unique combinations** (`1+2` same as `2+1`).
>   - Outer loop = `amount`, Inner loop = `coins` → counts **ordered permutations** (`1+2` distinct from `2+1`).

---

### 2.3 Greedy Proofs — The Exchange Argument

Before committing to a Greedy algorithm in an interview, run this 30-second sanity check:

1. **Try to BREAK it first!** Test a tiny 3-element counterexample.
   - *Example (Coin Change):* Coins `[1, 3, 4]`, Target `6`. Greedy picks `4 + 1 + 1` (3 coins), while Optimal is `3 + 3` (2 coins) → **Greedy FAILS → Use DP!**
2. **If you can't break it, prove it via the Exchange Argument:**
   - *"Take any optimal solution `OPT` that differs from my Greedy choice `G`. Show that swapping `OPT`'s decision for `G` produces a valid solution that is **at least as good** as `OPT`."*
   - *Example (Max Non-Overlapping Intervals — Sort by **Earliest End Time**):* Suppose `OPT`'s first interval ends later than Greedy's earliest-ending interval `g_1`. Replacing `OPT`'s first interval with `g_1` keeps the count equal (`1`) and leaves **strictly more (or equal) remaining timeline** for all subsequent intervals! Thus `g_1` is always part of an optimal solution.

---

### 2.4 Backtracking & Constraint-Space Search (When You Must Enumerate All Valid Solutions)

When an interview prompt asks for **"all valid combinations / partitions / permutations / board placements"** (usually with $N \le 15\text{–}20$) rather than a single optimal scalar value, you are in **Backtracking** territory — DFS over an implicit **Decision Tree** with aggressive pruning!

| Paradigm | Goal | Overlapping Subproblems? | Canonical Complexity |
| :--- | :--- | :--- | :--- |
| **Backtracking** | Enumerate **all** valid solutions (or find 1 valid constraint assignment like Sudoku / N-Queens) | No (each leaf is a distinct path) | $O(b^d)$ pruned heavily by constraints |
| **Dynamic Programming** | Count / Min / Max over exponentially many paths | **Yes** (memoization collapses tree into a DAG) | $O(\text{States} \times \text{Transitions})$ |
| **Greedy** | Single optimal choice per step with **no** backtracking | N/A (proven via Exchange Argument) | $O(N \log N)$ or $O(N)$ |

#### The 4 Senior Rules of Bug-Free Backtracking
1. **Choose → Explore → Unchoose (In-Place Mutation):** Mutate `path.append(x)` / `used[i] = True`, recurse, then undo `path.pop()` / `used[i] = False` — avoids $O(N)$ list-copying at every node and only snapshots `path[:]` at valid leaves!
2. **Duplicate Elimination Without a `set`:** Sort the input first! Skip sibling duplicates at the **same tree level** using **`if i > start and nums[i] == nums[i - 1]: continue`** (note: `i > start`, NOT `i > 0`, so you can still pick identical values at *deeper* levels!).
3. **Feasibility & Upper-Bound Pruning:** Break early when `remaining < nums[i]` (since `nums` is sorted!), or use **bitmasks** (`cols`, `diag1`, `diag2`) for $O(1)$ constraint checks instead of scanning rows/columns!
4. **Symmetry Breaking (Bin Packing / K-Subset Partition):** Sort items **descending** (fail fast on large items!) and skip placing an item into two empty/equal-load buckets (`if buckets[b] == buckets[b - 1]: continue`) — often cuts runtime by **1,000x**!

```python
def combination_sum_unique(candidates: list[int], target: int) -> list[list[int]]:
    """All unique combinations summing to target (each element used at most once)."""
    candidates.sort()
    res: list[list[int]] = []
    path: list[int] = []

    def backtrack(start: int, rem: int) -> None:
        if rem == 0:
            res.append(path[:])  # Snapshot ONLY at valid leaves!
            return
        for i in range(start, len(candidates)):
            val = candidates[i]
            if val > rem:
                break  # Sorted pruning: all subsequent candidates are even larger!
            if i > start and candidates[i] == candidates[i - 1]:
                continue  # Skip sibling duplicates at the SAME recursion depth
            path.append(val)
            backtrack(i + 1, rem - val)
            path.pop()

    backtrack(0, target)
    return res

def count_n_queens_bitmask(n: int) -> int:
    """Bitmask-pruned N-Queens: O(1) conflict checks per placement via bit ops."""
    full_mask = (1 << n) - 1

    def dfs(cols: int, d1: int, d2: int) -> int:
        if cols == full_mask:
            return 1
        total = 0
        # Available safe columns in this row (1-bits = valid slots)
        avail = full_mask & ~(cols | d1 | d2)
        while avail:
            bit = avail & -avail      # Pick lowest available column bit in O(1)
            avail ^= bit              # Clear that bit
            total += dfs(cols | bit, (d1 | bit) << 1, (d2 | bit) >> 1)
        return total

    return dfs(0, 0, 0)
```

---

## 3. Worked Production Examples & Code

### Example 1: Edit Distance + Reconstructing the Actual Diff (Space-Optimized vs. Path Reconstruction)

A classic Senior twist: *"Compute the minimum edits to turn `word1` into `word2` — and now **return the actual sequence of operations** (`KEEP`, `INSERT`, `DELETE`, `REPLACE`)!"*

- **Key Senior Trade-Off to Vocalize:** If we only need the *count*, we optimize space to **$O(\min(M, N))$** using a single rolling array. If we need **full diff reconstruction**, we keep the $O(M \cdot N)$ table and backtrack from `(M, N)` to `(0, 0)` (or mention **Hirschberg's Algorithm** for divide-and-conquer linear-space reconstruction in real `git diff` engines!).

```python
def edit_distance_with_ops(a: str, b: str) -> tuple[int, list[str]]:
    m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]

    for i in range(m + 1):
        dp[i][0] = i  # Delete all i chars of a
    for j in range(n + 1):
        dp[0][j] = j  # Insert all j chars of b

    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if a[i - 1] == b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
            else:
                dp[i][j] = 1 + min(
                    dp[i - 1][j],      # Delete a[i-1]
                    dp[i][j - 1],      # Insert b[j-1]
                    dp[i - 1][j - 1],  # Replace a[i-1] -> b[j-1]
                )

    # Backtrack to reconstruct exact edit script
    ops: list[str] = []
    i, j = m, n
    while i > 0 or j > 0:
        if i > 0 and j > 0 and a[i - 1] == b[j - 1]:
            ops.append(f"KEEP '{a[i-1]}'")
            i -= 1
            j -= 1
        elif i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1:
            ops.append(f"REPLACE '{a[i-1]}' -> '{b[j-1]}'")
            i -= 1
            j -= 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            ops.append(f"DELETE '{a[i-1]}'")
            i -= 1
        else:
            ops.append(f"INSERT '{b[j-1]}'")
            j -= 1

    ops.reverse()
    return dp[m][n], ops
```

---

### Example 2: State-Machine DP — Stock Trading With Cooldown ($O(N)$ Time, $O(1)$ Space)

Draw the state machine FIRST — the recurrence practically writes itself!

```mermaid
stateDiagram-v2
    [*] --> REST
    REST --> REST : Do nothing
    REST --> HOLD : Buy (-price)
    HOLD --> HOLD : Keep holding
    HOLD --> SOLD : Sell (+price)
    SOLD --> REST : Mandatory 1-day cooldown
```

```python
def max_profit_with_cooldown(prices: list[int]) -> int:
    if len(prices) < 2:
        return 0

    hold = -prices[0]  # Max profit ending day i holding a stock
    sold = 0           # Max profit ending day i having JUST sold today
    rest = 0           # Max profit ending day i resting (eligible to buy)

    for price in prices[1:]:
        prev_hold, prev_sold, prev_rest = hold, sold, rest
        hold = max(prev_hold, prev_rest - price)
        sold = prev_hold + price
        rest = max(prev_rest, prev_sold)

    return max(sold, rest)
```
- Notice how **every stock variant** (transaction fee, cooldown, at most `K` transactions) is just a minor tweak to this exact state machine!

---

## 4. The Gauntlet (Tier-1 Interview Questions)

### Question 1: Burst Balloons (Interval DP — Thinking in Reverse!)
**Prompt (Google Hard):** *Given `nums[i]` coins on balloon `i`, bursting balloon `i` earns `nums[i-1] * nums[i] * nums[i+1]` coins (out-of-bounds = `1`) and removes `i` so neighbors become adjacent. Find the maximum total coins.*

- **What the Interviewer Is Probing:** Recognizing why thinking about the **FIRST** balloon to burst breaks subproblem independence (neighbors merge across the cut!), whereas thinking about the **LAST** balloon `k` to burst inside open interval `(l, r)` keeps left `(l, k)` and right `(k, r)` **100% independent**!
- **Model L5 Walkthrough:**
  - Pad `vals = [1] + nums + [1]`.
  - Define `dp[l][r]` = max coins from bursting all balloons strictly **between** `l` and `r`.
  - If `k` (`l < k < r`) is the **last** balloon burst in `(l, r)`, then when `k` bursts, all balloons inside `(l, k)` and `(k, r)` are already gone — so `k`'s neighbors are guaranteed to be `vals[l]` and `vals[r]`!
  - Transition: `dp[l][r] = max(dp[l][k] + vals[l]*vals[k]*vals[r] + dp[k][r] for k in range(l + 1, r))`.
  - **Complexity:** $O(N^3)$ time, $O(N^2)$ space.

```python
def max_coins(nums: list[int]) -> int:
    vals = [1] + nums + [1]
    n = len(vals)
    dp = [[0] * n for _ in range(n)]

    # Iterate by gap = r - l from 2 up to n - 1
    for gap in range(2, n):
        for l in range(0, n - gap):
            r = l + gap
            best = 0
            for k in range(l + 1, r):
                coins = dp[l][k] + vals[l] * vals[k] * vals[r] + dp[k][r]
                if coins > best:
                    best = coins
            dp[l][r] = best
    return dp[0][n - 1]
```

**Dry-Run Trace (`nums = [3, 1, 5]` → `vals = [1, 3, 1, 5, 1]`):**
```text
gap=2 (1 balloon inside):
  dp[0][2]=1*3*1=3 | dp[1][3]=3*1*5=15 | dp[2][4]=1*5*1=5
gap=3 (2 balloons inside):
  dp[0][3] (balloons 3,1): k=1 -> 0+1*3*5+15=30; k=2 -> 3+1*1*5+0=8  => 30
  dp[1][4] (balloons 1,5): k=2 -> 0+3*1*1+5=8;  k=3 -> 15+3*5*1+0=30 => 30
gap=4 (all balloons):
  dp[0][4]: k=1 -> 0+1*3*1+30=33; k=2 -> 3+1*1*1+5=9; k=3 -> 30+1*5*1+0=35 => 35!
```

---

### Question 2: Longest Increasing Subsequence (LIS) — From $O(N^2)$ DP to $O(N \log N)$ Patience Sorting
**Prompt (Microsoft / Meta / Google):** *Find the length of the longest strictly increasing subsequence of `nums` ($N \le 10^5$).*

- **Model L5 Walkthrough:**
  - Standard DP `dp[i] = 1 + max(dp[j] for j < i if nums[j] < nums[i])` is $O(N^2)$ — times out at $N = 10^5$!
  - **Greedy + Binary Search ($O(N \log N)$):** Maintain an array `tails`, where `tails[k]` = the **smallest possible ending value** of any increasing subsequence of length `k + 1`.
  - `tails` is guaranteed strictly sorted! For each `x` in `nums`, binary-search (`bisect_left`) the first index `idx` where `tails[idx] >= x`:
    - If `idx == len(tails)`, append `x` (we extended the LIS!).
    - Else replace `tails[idx] = x` (smaller tail makes future extensions strictly easier — classic Exchange Argument!).
  - **Crucial Clarification:** `tails` has the exact **length** of the LIS, though its final contents may not be a valid subsequence itself (to reconstruct the actual LIS, store `parent[i]` pointers alongside `tail_indices`!).

```python
from bisect import bisect_left

def length_of_lis(nums: list[int]) -> int:
    tails: list[int] = []
    for x in nums:
        idx = bisect_left(tails, x)  # Use bisect_right for non-decreasing subsequence
        if idx == len(tails):
            tails.append(x)
        else:
            tails[idx] = x
    return len(tails)
```

**Dry-Run Trace (`nums = [10, 9, 2, 5, 3, 7, 101, 18]`):**
```text
x=10 -> tails=[10]
x= 9 -> idx=0 -> tails=[9]
x= 2 -> idx=0 -> tails=[2]
x= 5 -> idx=1 -> tails=[2, 5]
x= 3 -> idx=1 -> tails=[2, 3]         (better length-2 tail: 3 < 5!)
x= 7 -> idx=2 -> tails=[2, 3, 7]
x=101-> idx=3 -> tails=[2, 3, 7, 101]
x=18 -> idx=3 -> tails=[2, 3, 7, 18]  -> LIS length = 4!
```

---

### Question 3: Task Scheduler With Cooldowns (Greedy Proof + $O(N)$ Math)
**Prompt (Meta / Amazon / Atlassian):** *Given CPU tasks `['A','A','A','B','B','B']` and cooldown `n` between identical tasks, find the minimum CPU intervals required.*

- **Model L5 Walkthrough:**
  - **Method 1 (Simulation via Max-Heap + Cooldown Queue):** Always schedule the remaining task with the **highest frequency** (Exchange Argument: delaying the bottleneck task can only stretch total completion time!). **$O(T \log 26) = O(T)$**.
  - **Method 2 (Closed-Form $O(N)$ Math — Pure Elegance!):**
    - Let `f_max` = highest task frequency, and `count_max` = how many tasks tie for `f_max`.
    - Frame `f_max - 1` chunks of length `(n + 1)` anchored by the most frequent task, plus the final row of `count_max` tied tasks:
      $$\text{min\_slots} = (f_{\max} - 1) \times (n + 1) + \text{count}_{\max}$$
    - If there are so many other tasks that no idle slots are needed, the answer is simply `len(tasks)`.
    - Final Answer: **`max(len(tasks), (f_max - 1) * (n + 1) + count_max)`**!

```python
from collections import Counter

def least_interval(tasks: list[str], n: int) -> int:
    freq = Counter(tasks)
    f_max = max(freq.values())
    count_max = sum(1 for c in freq.values() if c == f_max)
    framed = (f_max - 1) * (n + 1) + count_max
    return max(len(tasks), framed)
```

**Dry-Run Trace (`tasks = ["A","A","A","B","B","B"], n = 2`):**
```text
freq = {'A': 3, 'B': 3} -> f_max = 3, count_max = 2
Frames: [A, B, idle] | [A, B, idle] | [A, B]
framed = (3 - 1) * (2 + 1) + 2 = 2 * 3 + 2 = 8
Result: max(6, 8) = 8 intervals!
```

---

### Question 4: Jump Game II (Implicit BFS / Greedy Frontier in $O(N)$)
**Prompt:** *Given `nums[i]` = max jump length from index `i`, find the minimum number of jumps to reach `N - 1`.*

- **Model L5 Walkthrough:**
  - Don't write $O(N^2)$ DP! Recognize this as **Level-Order BFS on a 1D array** where each "BFS level" is a contiguous range `[curr_start, curr_end]`:
    - Track `farthest = max(farthest, i + nums[i])` as `i` scans through `curr_end`.
    - When `i == curr_end`, increment `jumps += 1` and advance `curr_end = farthest`!
  - **Complexity:** **$O(N)$ time, $O(1)$ space!**

```python
def jump_min_steps(nums: list[int]) -> int:
    jumps = 0
    curr_end = 0
    farthest = 0
    # Stop at len(nums) - 2: once curr_end reaches/passes len(nums) - 1 we're done!
    for i in range(len(nums) - 1):
        farthest = max(farthest, i + nums[i])
        if i == curr_end:
            jumps += 1
            curr_end = farthest
            if curr_end >= len(nums) - 1:
                break
    return jumps
```

**Dry-Run Trace (`nums = [2, 3, 1, 1, 4]`):**
```text
Init: jumps=0, curr_end=0, farthest=0
i=0 (val=2): farthest=max(0, 0+2)=2; i==curr_end(0) -> jumps=1, curr_end=2
i=1 (val=3): farthest=max(2, 1+3)=4; i!=curr_end(2)
i=2 (val=1): farthest=max(4, 2+1)=4; i==curr_end(2) -> jumps=2, curr_end=4 >= 4 -> break!
Result: 2 jumps (index 0 -> 1 -> 4)!
```

---

### Question 5: Regular Expression Matching (`.` and `*`)
**Prompt (Google / Meta / Stripe):** *Implement regex matching supporting `.` (any single char) and `*` (zero or more of the preceding element) matching the entire string.*

- **Model L5 Walkthrough:**
  - State: `dp(i, j)` = does `s[i:]` match `p[j:]`?
  - `first_match = (i < len(s)) and (p[j] in (s[i], '.'))`.
  - **Key Branching When `j + 1 < len(p) and p[j + 1] == '*'`:**
    1. **Zero occurrences:** `dp(i, j + 2)` (skip `x*` entirely!)
    2. **One or more occurrences:** `first_match and dp(i + 1, j)` (consume `s[i]`, keep `x*` active!)
  - Else: `first_match and dp(i + 1, j + 1)`.
  - **Complexity:** $O(M \cdot N)$ time & space (or $O(N)$ space bottom-up).

```python
from functools import lru_cache

def is_regex_match(s: str, p: str) -> bool:
    m, n = len(s), len(p)

    @lru_cache(maxsize=None)
    def dp(i: int, j: int) -> bool:
        if j == n:
            return i == m
        first_match = i < m and p[j] in (s[i], ".")
        if j + 1 < n and p[j + 1] == "*":
            # Branch 1: zero copies of p[j] | Branch 2: consume one s[i] and keep p[j]*
            return dp(i, j + 2) or (first_match and dp(i + 1, j))
        return first_match and dp(i + 1, j + 1)

    return dp(0, 0)
```

**Dry-Run Trace (`s = "aab", p = "c*a*b"`):**
```text
dp(0,0) [s="aab", p="c*a*b"]: p[1]=='*', first_match('a'=='c')=False -> skip c* -> dp(0,2)
dp(0,2) [s="aab", p="a*b"]:   p[3]=='*', first_match('a'=='a')=True  -> try consume -> dp(1,2)
dp(1,2) [s="ab",  p="a*b"]:   first_match('a'=='a')=True             -> consume -> dp(2,2)
dp(2,2) [s="b",   p="a*b"]:   first_match('b'=='a')=False            -> skip a* -> dp(2,4)
dp(2,4) [s="b",   p="b"]:     first_match('b'=='b')=True             -> dp(3,5) == True!
```

- **Follow-Up (Production Security — ReDoS):** Mention **ReDoS (Catastrophic Backtracking)**! Naive backtracking regex engines without memoization (like Python's default `re` or JS `RegExp` on `(a+)+b`) run in **$O(2^N)$** and allow 50-byte inputs to freeze production servers — whereas DP / NFA engines (**Google RE2**, Go `regexp`, Rust `regex`) guarantee linear $O(M \cdot N)$ time!

---

### Chapter 9 Quick-Reference Checklist
- [ ] Do I always define `dp(state)` in one crystal-clear English sentence before writing transitions?
- [ ] Do I know the loop direction difference between 0/1 Knapsack (backwards) and Unbounded Knapsack (forwards)?
- [ ] Before writing Greedy, do I try a 3-element counterexample AND check if an Exchange Argument holds?
- [ ] In Backtracking, do I mutate/unchoose in-place, sort for sibling deduplication (`i > start`), and prune early?
- [ ] Can I optimize space with rolling arrays AND reconstruct the actual solution path when asked?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **5-Step DP Derivation:** 1-sentence state → DAG recurrence + base cases → check `States × Work` → Top-Down memo or Bottom-Up → rolling-array space optimization (or backtrack table for path!).
- **Knapsack Loop Law:** **0/1 Knapsack** iterates `cap` **backwards** (`W → w`); **Unbounded** iterates **forwards** (`w → W`). Outer=`coins` counts combinations; outer=`amount` counts permutations!
- **Interval DP & LIS:** For Burst Balloons, choose the **LAST** action `k` in `(l, r)` so subproblems stay independent; for $O(N \log N)$ LIS, binary-search `tails` with `bisect_left`.
- **Greedy & Backtracking:** Never trust Greedy without a **counterexample check + Exchange Argument**; in Backtracking, mutate/unchoose in-place, sort + skip sibling dupes (`i > start and a[i]==a[i-1]`), and prune with bitmasks.
