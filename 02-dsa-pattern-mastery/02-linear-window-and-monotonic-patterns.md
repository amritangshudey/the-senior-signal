# Chapter 6: Linear, Sliding Window & Monotonic Patterns

> *"If you treat every array problem as a brand-new puzzle, you'll spend 30 minutes debugging off-by-one errors. Almost every optimal $O(N)$ or $O(N \log N)$ linear algorithm is an instance of just five invariant-driven patterns."*

---

> **30-Second Real-World Hook:** In a Meta E5 coding round, a candidate wrote a textbook Sliding Window in 6 minutes for 'shortest subarray with sum >= K' — and crashed completely when the interviewer added a single negative number `[-1]`. Knowing **exact pattern preconditions** separates L5 instant pivots from 20-minute debugging spirals.

## 1. The Interview Signal

Linear/array/string problems are the **highest-frequency warm-up and primary coding rounds** across Meta, Google, Microsoft, and Amazon. Interviewers grade you on **invariant clarity**, **handling edge cases (negatives, duplicates, empty inputs)**, and **zero off-by-one bugs**.

| Pattern | Mid-Level Signal (L4) | **Senior Strong-Hire Signal (L5)** |
| :--- | :--- | :--- |
| **Sliding Window** | Blindly applies two pointers to any "subarray" problem — fails silently when negative numbers appear! | Explicitly verifies the **monotonicity precondition** (*expanding increases/worsens metric, shrinking decreases/improves metric*) and immediately switches to **Prefix Sum + HashMap** or **Monotonic Deque** when negatives exist. |
| **Binary Search** | Memorizes `left <= right` vs `left < right` and gets stuck in infinite loops on `mid = (l+r)//2`. | Frames *every* binary search as finding the **first `True` in a monotonic `FFF...TTT` predicate** — works effortlessly for rotated arrays, peaks, and **Binary Search on Answer Space**. |
| **Monotonic Stack/Deque** | Writes an $O(N^2)$ nested scan or gets confused about strict (`<`) vs non-strict (`<=`) pop conditions. | Explicitly states the **stack invariant** (e.g., strictly increasing values/indices), proves $O(N)$ amortized cost (1 push + 1 pop per element), and handles duplicate tie-breaking cleanly. |
| **Intervals & Sweep Line** | Merges intervals with tangled `if/else` chains. | Separates **Sorting by Start** (merging) vs. **Sorting by End** (max non-overlapping greedy) vs. **Event Sweep Line (`+1/-1`)** (peak concurrency / calendar booking). |

---

## 2. Core Mechanics & Mental Models

### 2.1 Decision Tree: Picking the Right Linear Pattern in 15 Seconds

```mermaid
flowchart TD
    Start["Subarray / Array / Range Problem"] --> Q1{"Need contiguous subarray<br/>matching a sum or condition?"}
    Q1 -- "Yes: All non-negative OR<br/>character frequency window" --> SW["Sliding Window<br/>O(N) time, O(1)/O(Σ) space"]
    Q1 -- "Yes: Contains NEGATIVE numbers<br/>and exact sum == K" --> PS["Prefix Sum + HashMap<br/>O(N) time, O(N) space"]
    Q1 -- "Yes: Min/Max inside sliding window<br/>OR Next Greater/Smaller element" --> MS["Monotonic Stack / Deque<br/>O(N) amortized"]
    Q1 -- "No" --> Q2{"Minimize the maximum /<br/>Maximize the minimum<br/>with feasible(x) check?"}
    Q2 -- "Yes" --> BSA["Binary Search on Answer Space<br/>O(N log(Range))"]
    Q2 -- "No: Overlapping ranges<br/>or bulk range updates?" --> INT["Intervals / Sweep Line /<br/>Difference Array O(N log N)"]
```

---

### 2.2 Sliding Window — The Exact Invariant Template

**When it works:** You want the longest/shortest contiguous subarray `[left, right]` satisfying a predicate, **AND** adding an element to the right moves the state monotonically in one direction while removing from the left moves it strictly back.

```python
def sliding_window_template(nums: list[int]) -> int:
    left = 0
    best = 0  # or float('inf') for shortest window
    # window_state = ...

    for right, val in enumerate(nums):
        # 1. EXPAND: include nums[right] into window_state

        # 2. SHRINK: while window violates constraint (for longest)
        #            OR while window satisfies constraint (for shortest)
        while window_invalid():
            # remove nums[left] from window_state
            left += 1

        # 3. RECORD: window [left..right] is now guaranteed valid!
        best = max(best, right - left + 1)

    return best
```

> **The Classic Senior Trap:** *"Find the longest subarray with sum $\le K$."*
> - All numbers $\ge 0$? → **Sliding Window** ($O(N)$ time, $O(1)$ space).
> - Numbers can be **negative**? → Sliding Window **BREAKS** because shrinking `left` past a negative number actually *increases* the sum! You need **Prefix Sums + Monotonic Deque** (for shortest subarray with sum $\ge K$ — LeetCode 862, a classic Google Hard!) or **Prefix Sum + HashMap** (for exact sum `== K`).

---

### 2.3 Prefix Sums, Difference Arrays & Sweep Line

1. **Prefix Sum (`P[i] = sum(nums[0..i-1])`):**
   - `sum(nums[l..r]) = P[r + 1] - P[l]` in **$O(1)$**.
   - **Exact Subarray Sum `== K`:** As you scan `prefix_sum`, ask: *"How many earlier prefixes had value `prefix_sum - K`?"* Store counts in a HashMap initialized with `{0: 1}` (handles subarrays starting at index 0!).
2. **Difference Array (Inverse of Prefix Sum!):**
   - Need to apply $M$ range updates `add +val to nums[l..r]` and read the final array?
   - Instead of $O(M \cdot N)$, just do `diff[l] += val` and `diff[r + 1] -= val` in **$O(1)$ per update**, then take a single prefix sum at the end! Total: **$O(M + N)$**.
   - When coordinates are huge (e.g., timestamps `0..10^9`), sort `(timestamp, +delta)` events instead of allocating an array — that's the **Sweep Line Algorithm** ($O(M \log M)$)!

---

### 2.4 Monotonic Stack & Monotonic Deque

**Core Intuition:** Keep only candidates that *still have a chance to be useful in the future*. Whenever a new element dominates an older element (making the older element permanently useless), **pop the older element immediately**.

- **Monotonic Stack (LIFO):** Solves **"Next Greater / Next Smaller Element"** and **"Area / Span"** problems (Daily Temperatures, Largest Rectangle in Histogram, Trapping Rain Water, Sum of Subarray Minimums).
  - *Rule of Thumb:* Store **indices** (not just values!) so you always know both the value `nums[i]` AND the width/distance `right - left - 1`.
- **Monotonic Deque (Double-Ended Queue):** Solves **Sliding Window Maximum / Minimum** in $O(N)$:
  - Maintain indices in **decreasing** order of values.
  - Pop from the **back** while `nums[dq[-1]] <= nums[right]` (smaller older values can never be the max while `right` is in the window!).
  - Pop from the **front** if `dq[0] <= right - k` (expired out of the window!).
  - Front `nums[dq[0]]` is always the $O(1)$ window maximum!

---

### 2.5 Binary Search — One Bug-Free Template to Rule Them All

Stop memorizing 4 different binary search variants. **Every** binary search problem reduces to finding the **boundary** where a monotonic boolean function flips from `False` to `True`:

```
Index / Value:   lo               mid               hi
Predicate(x):  [ F   F   F   F  |  T   T   T   T   T ]
                                   ▲
                        First True (Our Target!)
```

```python
def first_true(lo: int, hi: int, predicate) -> int:
    """
    Returns the smallest x in [lo, hi] where predicate(x) is True.
    Precondition: predicate is monotonic (all False followed by all True).
    If no value in [lo, hi] is True, returns hi + 1.
    """
    left, right = lo, hi + 1  # Half-open invariant: answer is always in [left, right]
    while left < right:
        mid = left + (right - left) // 2  # Overflow-safe in Java/C++/Go!
        if predicate(mid):
            right = mid       # mid might be the first True; search [left, mid]
        else:
            left = mid + 1    # mid is False; discard mid and everything left of it
    return left
```

> **Why this template NEVER infinite-loops:** Because `left < right` guarantees `left <= mid < right`, so `right = mid` strictly shrinks the range AND `left = mid + 1` strictly shrinks the range! Want the **last `True`** in `TTT...FFF`? Simply find `first_true(lo, hi, lambda x: not predicate(x)) - 1`!

---

### 2.6 Linked Lists & $O(1)$ Composite Data Structures (`RandomizedSet` & `AllOne`)

Pure Linked List manipulation tests **pointer discipline without off-by-one crashes**; **Composite $O(1)$ Data Structures** (combining a HashMap with a Contiguous Array or Doubly Linked List) are among the highest-signal Meta, Google, LinkedIn, and Stripe coding questions because they mirror real caches, schedulers, and load balancers.

#### Linked List Pointer Survival Rules (Zero-Bug Discipline)
1. **Always use a `dummy = ListNode(0, head)` sentinel** whenever the head might change (deletions, partitions, merges, K-group reversal). Eliminates 90% of null-head edge cases.
2. **Fast/Slow Pointers (Floyd's Tortoise & Hare):**
   - **Middle of list:** `while fast and fast.next: slow = slow.next; fast = fast.next.next`. (For *first* middle on even lengths — needed for Merge Sort splitting — start `fast = head.next`!)
   - **Cycle entry proof ($O(1)$ space):** If distance from head to cycle start is $L$, cycle length is $C$, and `slow` meets `fast` at $x$ steps inside the cycle, then $2(L + x) \equiv L + x \pmod C \implies L \equiv C - x \pmod C$. Resetting one pointer to `head` and walking both at speed `1` **mathematically guarantees** they collide at the exact cycle entry!
3. **In-Place Reversal (`prev, curr = None, head`):** Save `nxt = curr.next`, flip `curr.next = prev`, advance `prev, curr = curr, nxt`. Master reversing a sub-range `[left, right]` cleanly in one pass.

#### The Two Canonical $O(1)$ Composite Structures
| Structure | Operations Required in $O(1)$ | Composite Architecture | Key Invariant |
| :--- | :--- | :--- | :--- |
| **`RandomizedSet`** (Meta / Google / Uber) | `insert(val)`, `remove(val)`, `getRandom()` | **Dynamic Array `arr`** + **`dict[val -> idx]`** | Arrays give $O(1)$ random index access, but $O(N)$ middle delete. **Swap-with-Last Trick:** on `remove(val)`, overwrite `arr[idx] = arr[-1]`, update `pos[last] = idx`, and `arr.pop()`! |
| **`AllOne`** (LinkedIn / Meta / Google Hard) | `inc(key)`, `dec(key)`, `getMaxKey()`, `getMinKey()` | **Doubly Linked List of Frequency Buckets** (`count`, `keys: set[str]`) + **`dict[key -> Bucket]`** | Buckets stay strictly sorted by `count` (`head.next` = min, `tail.prev` = max). Incrementing/decrementing only ever moves a key by **±1 adjacent bucket**, avoiding $O(\log N)$ heaps/trees! |

```python
import random

class RandomizedSet:
    """O(1) insert, O(1) swap-delete, O(1) uniform getRandom."""
    def __init__(self) -> None:
        self.arr: list[int] = []
        self.pos: dict[int, int] = {}

    def insert(self, val: int) -> bool:
        if val in self.pos:
            return False
        self.pos[val] = len(self.arr)
        self.arr.append(val)
        return True

    def remove(self, val: int) -> bool:
        if val not in self.pos:
            return False
        idx = self.pos[val]
        last_val = self.arr[-1]
        # Move last element into the hole at idx BEFORE popping (handles idx == last cleanly!)
        self.arr[idx] = last_val
        self.pos[last_val] = idx
        self.arr.pop()
        del self.pos[val]
        return True

    def get_random(self) -> int:
        return random.choice(self.arr)


class _Bucket:
    __slots__ = ("count", "keys", "prev", "next")
    def __init__(self, count: int) -> None:
        self.count: int = count
        self.keys: set[str] = set()
        self.prev: _Bucket | None = None
        self.next: _Bucket | None = None

class AllOne:
    """Strict O(1) inc, dec, getMaxKey, getMinKey via HashMap + DLL of frequency buckets."""
    def __init__(self) -> None:
        self.head = _Bucket(0)  # Sentinel: head.next is always the minimum-count bucket
        self.tail = _Bucket(0)  # Sentinel: tail.prev is always the maximum-count bucket
        self.head.next = self.tail
        self.tail.prev = self.head
        self.key_bucket: dict[str, _Bucket] = {}

    def _insert_after(self, prev_node: _Bucket, new_node: _Bucket) -> None:
        nxt = prev_node.next
        new_node.prev, new_node.next = prev_node, nxt
        prev_node.next = new_node
        assert nxt is not None
        nxt.prev = new_node

    def _remove_if_empty(self, node: _Bucket) -> None:
        if node is not self.head and node is not self.tail and not node.keys:
            assert node.prev is not None and node.next is not None
            node.prev.next = node.next
            node.next.prev = node.prev

    def inc(self, key: str) -> None:
        curr = self.key_bucket.get(key, self.head)
        target_count = curr.count + 1
        nxt = curr.next
        assert nxt is not None
        if nxt is self.tail or nxt.count != target_count:
            new_b = _Bucket(target_count)
            self._insert_after(curr, new_b)
            nxt = new_b
        nxt.keys.add(key)
        self.key_bucket[key] = nxt
        if curr is not self.head:
            curr.keys.remove(key)
            self._remove_if_empty(curr)

    def dec(self, key: str) -> None:
        curr = self.key_bucket.get(key)
        if curr is None:
            return
        curr.keys.remove(key)
        if curr.count == 1:
            del self.key_bucket[key]
        else:
            target_count = curr.count - 1
            prv = curr.prev
            assert prv is not None
            if prv is self.head or prv.count != target_count:
                new_b = _Bucket(target_count)
                self._insert_after(prv, new_b)
                prv = new_b
            prv.keys.add(key)
            self.key_bucket[key] = prv
        self._remove_if_empty(curr)

    def get_max_key(self) -> str:
        assert self.tail.prev is not None
        return "" if self.tail.prev is self.head else next(iter(self.tail.prev.keys))

    def get_min_key(self) -> str:
        assert self.head.next is not None
        return "" if self.head.next is self.tail else next(iter(self.head.next.keys))
```

> **Senior Follow-Up (`RandomizedCollection` with Duplicates):** Change `pos` from `dict[int, int]` to `dict[int, set[int]]`. On `remove(val)`, grab any `idx = pos[val].pop()`, swap with `last_val = arr[-1]`, add `idx` to `pos[last_val]` and discard `len(arr) - 1` from `pos[last_val]` — still strict $O(1)$!

---

## 3. Worked Production Examples & Code

### Example 1: Minimum Window Substring (Google / Meta Classic)

**Problem:** Given strings `s` and `t`, return the shortest substring of `s` containing every character of `t` (with duplicates). Time: $O(|s| + |t|)$.

**Senior Optimization:** Don't compare two full frequency maps inside the `while` loop ($O(|\Sigma|)$ per step). Track a single integer `formed` counting how many *unique* characters currently meet their required count — making validity checks true **$O(1)$**!

```python
from collections import Counter

def min_window(s: str, t: str) -> str:
    if not s or not t or len(t) > len(s):
        return ""

    need = Counter(t)
    required = len(need)  # Unique characters that must reach target count
    window: dict[str, int] = {}
    formed = 0

    best_len = float("inf")
    best_start = 0
    left = 0

    for right, ch in enumerate(s):
        if ch in need:
            window[ch] = window.get(ch, 0) + 1
            if window[ch] == need[ch]:
                formed += 1

        # Shrink as tightly as possible while the window remains valid
        while formed == required:
            if right - left + 1 < best_len:
                best_len = right - left + 1
                best_start = left

            left_ch = s[left]
            if left_ch in need:
                if window[left_ch] == need[left_ch]:
                    formed -= 1
                window[left_ch] -= 1
            left += 1

    return "" if best_len == float("inf") else s[best_start : best_start + best_len]
```

---

### Example 2: Largest Rectangle in Histogram (Monotonic Stack Mastery)

**Problem:** Given bar heights `heights`, find the area of the largest rectangle.
**Mental Model:** For each bar `h`, imagine extending left and right until hitting a strictly shorter bar. Using an **increasing monotonic stack**, the moment a shorter bar `heights[i]` arrives, it defines the **exact right boundary** for every taller bar popped from the stack — and the new stack top defines its **exact left boundary**! Adding a sentinel `0` at the end flushes all remaining bars cleanly with zero duplicate cleanup code!

```python
def largest_rectangle_area(heights: list[int]) -> int:
    stack: list[int] = []  # Monotonically increasing bar indices
    max_area = 0

    # Append sentinel 0 to force-pop every remaining bar at the end
    for i, h in enumerate(heights + [0]):
        while stack and heights[stack[-1]] > h:
            height = heights[stack.pop()]
            # If stack is empty, bar extends all the way back to index 0
            width = i if not stack else (i - stack[-1] - 1)
            max_area = max(max_area, height * width)
        stack.append(i)

    return max_area
```
- **Complexity:** **$O(N)$ time**, **$O(N)$ space**. Each index is pushed once and popped once.
- **Follow-up Connection:** *"Maximal Rectangle of 1s in a 2D Binary Matrix"* reduces directly to calling `largest_rectangle_area` once per row ($O(R \cdot C)$)!

---

## 4. The Gauntlet (Tier-1 Interview Questions)

### Question 1: Shortest Subarray With Sum $\ge K$ (With Negative Numbers!)
**Prompt (Google Hard):** *Given an integer array `nums` (which may contain **negative** integers) and integer `k`, return the length of the shortest non-empty subarray with sum $\ge k$, or `-1`.*

- **What the Interviewer Is Probing:** Recognizing why standard Sliding Window fails on negatives, and combining **Prefix Sums + Monotonic Deque**!
- **Model L5 Walkthrough:**
  1. Compute prefix sums `P[0..N]` where `sum(nums[i..j-1]) = P[j] - P[i]`. We want the smallest `j - i` where `P[j] - P[i] >= k`.
  2. Maintain a **monotonically increasing deque** of candidate starting indices `i`:
     - **Why pop from the FRONT when `P[j] - P[dq[0]] >= k`?** Because any future `j' > j` would only give a *longer* subarray `j' - dq[0] > j - dq[0]`, so `dq[0]` has already achieved its best possible answer and can be discarded!
     - **Why pop from the BACK when `P[j] <= P[dq[-1]]`?** Because `j` is both **further right** (gives shorter subarrays!) AND has a **smaller/equal prefix sum** (easier to achieve `P[future] - P[j] >= k`), so `dq[-1]` is strictly dominated and useless!
  3. **Complexity:** $O(N)$ time, $O(N)$ space.

```python
from collections import deque

def shortest_subarray(nums: list[int], k: int) -> int:
    n = len(nums)
    prefix = [0] * (n + 1)
    for i, x in enumerate(nums):
        prefix[i + 1] = prefix[i] + x

    dq: deque[int] = deque()  # Stores candidate start indices with increasing prefix values
    best = n + 1

    for j in range(n + 1):
        # 1. Try shrinking from the front: any valid match is optimal for dq[0]
        while dq and prefix[j] - prefix[dq[0]] >= k:
            best = min(best, j - dq.popleft())
        # 2. Maintain monotonic increasing prefix sums in dq
        while dq and prefix[j] <= prefix[dq[-1]]:
            dq.pop()
        dq.append(j)

    return best if best <= n else -1
```

**Dry-Run Trace (`nums = [2, -1, 2], k = 3` → `prefix = [0, 2, 1, 3]`):**
```text
j=0 (P=0): dq=[]       -> push 0               -> dq=[0(0)]
j=1 (P=2): 2-0<3; 2>0  -> push 1               -> dq=[0(0), 1(2)]
j=2 (P=1): 1-0<3; 1<=2 -> pop back 1! push 2   -> dq=[0(0), 2(1)]
j=3 (P=3): 3-0>=3!     -> best=min(4, 3-0)=3, pop front 0 -> 3-1<3 -> push 3 -> dq=[2(1), 3(3)]
Result: 3 (full array [2, -1, 2])
```

- **Red Flags:** Trying to patch Sliding Window by shrinking when `curr_sum < 0` (fails on `[84, -37, 32, 40, 95], k = 167`!).

---

### Question 2: Binary Search on Answer — Split Array / Minimize Max Worker Load
**Prompt (Google / Meta / Amazon):** *You have `N` video transcoding jobs with sizes `jobs[i]` that must be processed **contiguously** across `K` workers. Assign contiguous slices to minimize the maximum total load on any single worker.*

- **Model L5 Walkthrough:**
  1. **Recognize the Signature:** *"Minimize the maximum"* + monotonic feasibility! If `K` workers can finish with max load `cap`, they can certainly finish with `cap + 1`.
  2. **Search Space:** `lo = max(jobs)` (every single job must fit on at least one worker), `hi = sum(jobs)` (1 worker takes everything).
  3. **Greedy Feasibility Check `can_split(cap)` in $O(N)$:** Pack jobs sequentially into the current worker until adding the next job exceeds `cap`, then start a new worker. Return `workers_used <= K`.
  4. **Complexity:** **$O(N \log(\sum \text{jobs}))$** time, **$O(1)$** space!

```python
def minimize_max_worker_load(jobs: list[int], k: int) -> int:
    def can_split(cap: int) -> bool:
        workers, curr = 1, 0
        for job in jobs:
            if curr + job > cap:
                workers += 1
                curr = job
                if workers > k:
                    return False
            else:
                curr += job
        return True

    left, right = max(jobs), sum(jobs)
    while left < right:
        mid = left + (right - left) // 2
        if can_split(mid):
            right = mid      # mid is feasible; try smaller max load
        else:
            left = mid + 1   # mid too tight; need larger cap
    return left
```

**Dry-Run Trace (`jobs = [7, 2, 5, 10, 8], k = 2`):**
```text
Init: left = max = 10, right = sum = 32
Iter 1: mid = 21 -> greedy packs [7,2,5]=14, [10,8]=18 -> 2 workers <= 2 (True)  -> right = 21
Iter 2: mid = 15 -> packs [7,2,5]=14, [10]=10, [8]=8  -> 3 workers > 2  (False) -> left  = 16
Iter 3: mid = 18 -> packs [7,2,5]=14, [10,8]=18       -> 2 workers <= 2 (True)  -> right = 18
Iter 4: mid = 17 -> packs [7,2,5]=14, [10]=10, [8]=8  -> 3 workers > 2  (False) -> left  = 18
Converged: left == right == 18!
```

- **Interviewer Curveball:** *"What if jobs don't have to be contiguous?"*
  - **L5 Answer:** "Now it becomes **NP-Complete** (Multiway Number Partitioning)! For small $N \le 12$, use Backtracking with symmetry pruning (sort jobs descending, skip identical worker loads); for large $N$ in production, use the **LPT (Longest Processing Time First) Greedy approximation** with a Min-Heap ($4/3$-approximation)!"

---

### Question 3: Sliding Window Maximum — Real-Time Anomaly Detection
**Prompt (Atlassian / Amazon):** *Given a stream of latency measurements `nums` and window size `k`, output the maximum latency in every sliding window of size `k`.*

- **Model L5 Walkthrough:**
  - Naive heap with lazy deletion works in $O(N \log N)$, which is a great v1 to mention — then immediately optimize to **$O(N)$ time, $O(K)$ space** using a **Monotonic Decreasing Deque** storing indices:
    1. Evict expired front index if `dq[0] <= i - k`.
    2. Pop all back indices whose values are `<= nums[i]` (they will never be max again).
    3. Append `i`. Once `i >= k - 1`, record `nums[dq[0]]`.

```python
from collections import deque

def sliding_window_max(nums: list[int], k: int) -> list[int]:
    if not nums or k <= 0:
        return []
    dq: deque[int] = deque()  # Indices with strictly decreasing nums[idx]
    out: list[int] = []

    for i, x in enumerate(nums):
        if dq and dq[0] <= i - k:
            dq.popleft()  # Out of current window [i-k+1 .. i]
        while dq and nums[dq[-1]] <= x:
            dq.pop()      # Older smaller/equal values can never beat x
        dq.append(i)
        if i >= k - 1:
            out.append(nums[dq[0]])
    return out
```

**Dry-Run Trace (`nums = [1, 3, -1, -3, 5, 3], k = 3`):**
```text
i=0 (1):  dq=[0(1)]
i=1 (3):  pop 0 (1<=3) -> dq=[1(3)]
i=2 (-1): dq=[1(3), 2(-1)]                  -> out=[3]
i=3 (-3): dq=[1(3), 2(-1), 3(-3)]           -> out=[3, 3]
i=4 (5):  evict 1 (1<=4-3); pop 3,2 (<=5) -> dq=[4(5)] -> out=[3, 3, 5]
i=5 (3):  dq=[4(5), 5(3)]                   -> out=[3, 3, 5, 5]
```

- **Interviewer Curveball:** *"What if the input is a distributed stream arriving slightly out-of-order (up to 5 seconds late)?"*
  - **L5 Answer:** "A monotonic deque assumes strict arrival order. For out-of-order event streams, we bucket timestamps into discrete time panes (e.g., 1-second tumbling sub-windows) and combine them with a watermark + segment tree / max-heap across panes!"

---

### Question 4: Peak Concurrent Meetings & Free Time Intervals (Sweep Line)
**Prompt (Google / Microsoft):** *Given schedules of `N` employees (each a list of sorted `[start, end]` busy intervals), find: (a) peak concurrent meetings across the company, and (b) all common free intervals across everyone.*

- **Model L5 Walkthrough:**
  - **(a) Peak Concurrency (Sweep Line):** Convert every `[start, end]` into two events `(start, +1)` and `(end, -1)`. Sort events — **CRITICAL TIE-BREAKER:** if a meeting ends at `t=10` and another starts at `t=10`, process `(10, -1)` **BEFORE** `(10, +1)` so back-to-back meetings don't count as overlapping! Scan and track `max(active)`. **$O(M \log M)$**.
  - **(b) Common Free Time:** Using the exact same Sweep Line: whenever `active` drops to `0` at time `t1` and next rises from `0` to `1` at time `t2` (with `t1 < t2`), `[t1, t2]` is a common free interval! (Or K-way merge the sorted employee schedules with a Min-Heap in $O(M \log N)$ without re-sorting already-sorted schedules!)

```python
def sweep_meetings(schedules: list[list[tuple[int, int]]]) -> tuple[int, list[tuple[int, int]]]:
    events: list[tuple[int, int]] = []
    for emp in schedules:
        for start, end in emp:
            events.append((start, 1))
            events.append((end, -1))
    # Python tuple sort naturally orders (t, -1) BEFORE (t, +1) on ties!
    events.sort()

    active = peak = 0
    free_slots: list[tuple[int, int]] = []
    free_start: int | None = None

    for t, delta in events:
        if active == 0 and delta == 1 and free_start is not None and free_start < t:
            free_slots.append((free_start, t))
            free_start = None
        active += delta
        peak = max(peak, active)
        if active == 0:
            free_start = t

    return peak, free_slots
```

**Dry-Run Trace (`schedules = [[(1, 3), (6, 7)], [(2, 4)], [(2, 5), (9, 12)]]`):**
```text
Sorted events: (1,+1), (2,+1), (2,+1), (3,-1), (4,-1), (5,-1), (6,+1), (7,-1), (9,+1), (12,-1)
t=1..2: active rises 1 -> 2 -> 3 (peak=3)
t=3..5: active drops 2 -> 1 -> 0  => free_start = 5
t=6,+1: active==0 & 5<6           => record free slot (5, 6)! active=1
t=7,-1: active drops to 0         => free_start = 7
t=9,+1: active==0 & 7<9           => record free slot (7, 9)! active=1
Result: peak = 3, common free_slots = [(5, 6), (7, 9)]
```

---

### Question 5: Subarray Sum Divisible by `K` (Modular Prefix Sum)
**Prompt:** *Count the number of contiguous subarrays whose sum is divisible by `k` (array contains negative numbers).*

- **Model L5 Walkthrough:**
  - `(P[j] - P[i]) % k == 0` iff `P[j] % k == P[i] % k`!
  - Track frequency of remainders `rem = prefix_sum % k` (in Java/C++/Go, normalize negative modulo via `((prefix % k) + k) % k` — Python's `%` already returns `[0, k-1]`!).
  - Initialize `counts = {0: 1}`. For each element, `ans += counts[rem]; counts[rem] += 1`.
  - **Complexity:** $O(N)$ time, $O(\min(N, K))$ space.

```python
from collections import defaultdict

def subarrays_div_by_k(nums: list[int], k: int) -> int:
    rem_counts: dict[int, int] = defaultdict(int)
    rem_counts[0] = 1  # Empty prefix has remainder 0
    prefix = 0
    ans = 0

    for x in nums:
        prefix += x
        rem = ((prefix % k) + k) % k  # Explicit normalization safe across all languages
        ans += rem_counts[rem]
        rem_counts[rem] += 1
    return ans
```

**Dry-Run Trace (`nums = [4, 5, 0, -2, -3, 1], k = 5`):**
```text
Init: rem_counts = {0: 1}, ans = 0
x= 4: prefix= 4, rem=4 -> ans += 0 -> rem_counts={0:1, 4:1}
x= 5: prefix= 9, rem=4 -> ans += 1 -> rem_counts={0:1, 4:2}   ([5])
x= 0: prefix= 9, rem=4 -> ans += 2 -> rem_counts={0:1, 4:3}   ([5,0], [0])
x=-2: prefix= 7, rem=2 -> ans += 0 -> rem_counts={0:1, 4:3, 2:1}
x=-3: prefix= 4, rem=4 -> ans += 3 -> rem_counts={0:1, 4:4, 2:1} (+3 subarrays ending here!)
x= 1: prefix= 5, rem=0 -> ans += 1 -> rem_counts={0:2, 4:4, 2:1} (whole prefix [4..1])
Total = 7 subarrays!
```

- **Red Flags:** Forgetting negative modulo behavior in Java/Go (`-1 % 5 == -1`, NOT `4`!). Calling this out proactively is strong Senior signal.

---

### Chapter 6 Quick-Reference Checklist
- [ ] Before applying Sliding Window, did I verify the monotonicity condition (no sneaky negative numbers)?
- [ ] Do I use the single half-open `first_true` binary search template so off-by-one infinite loops are impossible?
- [ ] In Sweep Line interval problems, did I check boundary tie-breaking (`end` before `start` at equal timestamps)?
- [ ] In Monotonic Stack/Deque, am I storing indices, checking strict vs. non-strict comparison for duplicates, and explaining why total work is $O(N)$?
- [ ] Can I implement `RandomizedSet` (swap-with-last) and `AllOne` (HashMap + DLL of frequency buckets) in strict $O(1)$ without bugs?

---

### 60-Second Morning-of-Interview TL;DR Cheat Card

- **Pattern Picker:** Non-negative subarray → **Sliding Window**; exact sum w/ negatives → **Prefix Sum + HashMap `{0:1}`**; shortest sum $\ge K$ w/ negatives → **Prefix Sum + Monotonic Increasing Deque**!
- **Universal Binary Search:** Always search for **first `True` in `FFF...TTT`** with half-open `[left, right)` (`right = mid` vs `left = mid + 1`) — mathematically impossible to infinite-loop!
- **Sweep Line & Monotonic Stack:** Store **indices** in monotonic stacks (add sentinel `0` to flush); sort interval end-events `(t, -1)` **before** start-events `(t, +1)` on ties!
- **O(1) Composite Craft:** `RandomizedSet` = Array + `val→idx` Map (swap-with-last delete); `AllOne` = `key→Bucket` Map + Doubly Linked List of frequency buckets with sentinels.
