"""Explicit sorting algorithms for ParkWise (CSC301 DAA).

All algorithms are implemented from first principles without Python's built-in
list.sort() or sorted().

Algorithms included:
1. Heap Sort (In-place):
   - Best/Average/Worst Time: O(N log N)
   - Auxiliary Space: O(1)
   - Stable: No
2. Merge Sort (Bottom-Up Iterative):
   - Best/Average/Worst Time: O(N log N)
   - Auxiliary Space: O(N)
   - Stable: Yes
3. Quick Sort (Iterative Median-of-Three + Smaller-Partition-First Stack):
   - Best/Average Time: O(N log N)
   - Worst Time: O(N^2) (mitigated on sorted/reverse/duplicate inputs via median-of-3 & 3-way split)
   - Auxiliary Stack Space: O(log N) guaranteed by pushing larger partition first
   - Stable: No
"""

from __future__ import annotations

from typing import Any, Callable, Optional, TypeVar

T = TypeVar("T")


def _extract_keys(items: list[T], key: Optional[Callable[[T], Any]]) -> list[Any]:
    if key is None:
        return items
    return [key(x) for x in items]


def is_sorted(
    items: list[T],
    key: Optional[Callable[[T], Any]] = None,
    reverse: bool = False,
) -> bool:
    """Verify sorted order in O(N) time and O(1) auxiliary space."""
    n = len(items)
    if n <= 1:
        return True
    prev_k = key(items[0]) if key is not None else items[0]
    for i in range(1, n):
        curr_k = key(items[i]) if key is not None else items[i]
        if reverse:
            if curr_k > prev_k:
                return False
        else:
            if curr_k < prev_k:
                return False
        prev_k = curr_k
    return True


def _sift_down_range(
    arr: list[T],
    start: int,
    end: int,
    key: Optional[Callable[[T], Any]],
    reverse: bool,
) -> None:
    """Sift down element at `start` within heap boundary [0, end) in O(log N) time, O(1) space.

    For ascending sort (`reverse=False`), maintains a Max-Heap so the largest
    element moves to index 0 and is swapped to `end - 1`.
    For descending sort (`reverse=True`), maintains a Min-Heap.
    """
    root = start
    root_val = arr[root]
    root_k = key(root_val) if key is not None else root_val

    while True:
        child = (root << 1) + 1
        if child >= end:
            break

        best_child = child
        best_k = key(arr[child]) if key is not None else arr[child]

        right = child + 1
        if right < end:
            right_k = key(arr[right]) if key is not None else arr[right]
            if (right_k < best_k) if reverse else (right_k > best_k):
                best_child = right
                best_k = right_k

        if (best_k < root_k) if reverse else (best_k > root_k):
            arr[root] = arr[best_child]
            root = best_child
        else:
            break

    arr[root] = root_val


def heap_sort_inplace(
    arr: list[T],
    key: Optional[Callable[[T], Any]] = None,
    reverse: bool = False,
) -> None:
    """Sort `arr` in-place using Heap Sort.

    Correctness:
        Phase 1 (Build Heap): Loop invariant at iteration i: subtrees rooted at
        indices > i are valid max-heaps (or min-heaps if reverse). Takes O(N).
        Phase 2 (Extract): Loop invariant at boundary `end`: `arr[end:]` is sorted
        and contains the `N - end` largest (or smallest) elements, while `arr[0:end]`
        is a valid heap. Takes O(N log N).

    Complexity:
        - Time: O(N log N) best, average, worst.
        - Auxiliary Space: O(1) strictly in-place.
    """
    n = len(arr)
    if n <= 1:
        return

    # Phase 1: Floyd's bottom-up heapify in O(N)
    for start in range((n >> 1) - 1, -1, -1):
        _sift_down_range(arr, start, n, key, reverse)

    # Phase 2: Repeatedly extract root to sorted suffix
    for end in range(n - 1, 0, -1):
        arr[0], arr[end] = arr[end], arr[0]
        _sift_down_range(arr, 0, end, key, reverse)


def heap_sort(
    items: list[T],
    key: Optional[Callable[[T], Any]] = None,
    reverse: bool = False,
) -> list[T]:
    """Non-mutating wrapper around `heap_sort_inplace`."""
    copy = list(items)
    heap_sort_inplace(copy, key=key, reverse=reverse)
    return copy


def merge_sort(
    items: list[T],
    key: Optional[Callable[[T], Any]] = None,
    reverse: bool = False,
) -> list[T]:
    """Stable bottom-up iterative Merge Sort.

    Correctness:
        At each pass of width `w` (1, 2, 4, ...), every adjacent pair of sorted
        runs of length <= w is merged into a sorted run of length <= 2w. Ties
        always pick from the left run first (`<=` / `>=`), preserving stability.

    Complexity:
        - Time: O(N log N) best, average, worst.
        - Auxiliary Space: O(N) using a single pre-allocated buffer (and key array if key is given).
    """
    n = len(items)
    if n <= 1:
        return list(items)

    src = list(items)
    dst: list[T] = [src[0]] * n
    src_keys = [key(x) for x in src] if key is not None else src
    dst_keys: list[Any] = [src_keys[0]] * n if key is not None else dst

    width = 1
    while width < n:
        for left in range(0, n, width << 1):
            mid = left + width
            if mid >= n:
                # Copy remaining tail run untouched
                for idx in range(left, n):
                    dst[idx] = src[idx]
                    if key is not None:
                        dst_keys[idx] = src_keys[idx]
                continue
            right = left + (width << 1)
            if right > n:
                right = n

            i = left
            j = mid
            k = left
            while i < mid and j < right:
                take_left = (
                    (src_keys[i] >= src_keys[j])
                    if reverse
                    else (src_keys[i] <= src_keys[j])
                )
                if take_left:
                    dst[k] = src[i]
                    if key is not None:
                        dst_keys[k] = src_keys[i]
                    i += 1
                else:
                    dst[k] = src[j]
                    if key is not None:
                        dst_keys[k] = src_keys[j]
                    j += 1
                k += 1

            while i < mid:
                dst[k] = src[i]
                if key is not None:
                    dst_keys[k] = src_keys[i]
                i += 1
                k += 1

            while j < right:
                dst[k] = src[j]
                if key is not None:
                    dst_keys[k] = src_keys[j]
                j += 1
                k += 1

        src, dst = dst, src
        if key is not None:
            src_keys, dst_keys = dst_keys, src_keys
        else:
            src_keys = src
            dst_keys = dst
        width <<= 1

    return src


def quick_sort_inplace(
    arr: list[T],
    key: Optional[Callable[[T], Any]] = None,
    reverse: bool = False,
) -> None:
    """In-place iterative 3-way Quick Sort with Median-of-Three pivot selection.

    Why 3-way + Median-of-Three + Smaller-Partition-First stack:
        - Median-of-three avoids O(N^2) degeneration on already sorted & reverse-sorted inputs.
        - 3-way partitioning (< pivot, == pivot, > pivot) handles duplicate-heavy datasets in O(N).
        - Explicit stack pushing the larger partition first bounds stack depth to O(log N)
          and eliminates Python recursion-depth limits on 50,000+ records.

    Theoretical Complexity:
        - Best / Average Time: O(N log N)
        - Worst-case Time: O(N^2) (theoretical adversarial pivot sequence)
        - Auxiliary Space: O(log N) explicit stack
        - Stable: No
    """
    n = len(arr)
    if n <= 1:
        return

    keys = [key(x) for x in arr] if key is not None else arr
    stack: list[tuple[int, int]] = [(0, n - 1)]

    while stack:
        lo, hi = stack.pop()
        while lo < hi:
            # Small-subarray insertion sort cutoff (size <= 16) improves cache locality
            if hi - lo <= 16:
                for i in range(lo + 1, hi + 1):
                    item = arr[i]
                    item_k = keys[i] if key is not None else item
                    j = i - 1
                    while j >= lo and (
                        (keys[j] < item_k) if reverse else (keys[j] > item_k)
                    ):
                        arr[j + 1] = arr[j]
                        if key is not None:
                            keys[j + 1] = keys[j]
                        j -= 1
                    arr[j + 1] = item
                    if key is not None:
                        keys[j + 1] = item_k
                break

            # Median-of-three pivot selection among lo, mid, hi
            mid = (lo + hi) >> 1
            k_lo = keys[lo]
            k_mid = keys[mid]
            k_hi = keys[hi]
            if (k_lo <= k_mid <= k_hi) or (k_hi <= k_mid <= k_lo):
                pivot_idx = mid
            elif (k_mid <= k_lo <= k_hi) or (k_hi <= k_lo <= k_mid):
                pivot_idx = lo
            else:
                pivot_idx = hi

            pivot_k = keys[pivot_idx]
            # Swap pivot to lo
            arr[lo], arr[pivot_idx] = arr[pivot_idx], arr[lo]
            if key is not None:
                keys[lo], keys[pivot_idx] = keys[pivot_idx], keys[lo]

            # Dijkstra 3-way partition: [lo..lt-1] before pivot, [lt..gt] == pivot, [gt+1..hi] after pivot
            lt = lo
            gt = hi
            i = lo + 1
            while i <= gt:
                curr_k = keys[i]
                before = (curr_k > pivot_k) if reverse else (curr_k < pivot_k)
                after = (curr_k < pivot_k) if reverse else (curr_k > pivot_k)
                if before:
                    arr[lt], arr[i] = arr[i], arr[lt]
                    if key is not None:
                        keys[lt], keys[i] = keys[i], keys[lt]
                    lt += 1
                    i += 1
                elif after:
                    arr[i], arr[gt] = arr[gt], arr[i]
                    if key is not None:
                        keys[i], keys[gt] = keys[gt], keys[i]
                    gt -= 1
                else:
                    i += 1

            # Recurse/iterate on smaller side, push larger side to keep stack O(log N)
            left_size = lt - lo
            right_size = hi - gt
            if left_size < right_size:
                if gt + 1 < hi:
                    stack.append((gt + 1, hi))
                hi = lt - 1
            else:
                if lo < lt - 1:
                    stack.append((lo, lt - 1))
                lo = gt + 1


def quick_sort(
    items: list[T],
    key: Optional[Callable[[T], Any]] = None,
    reverse: bool = False,
) -> list[T]:
    """Non-mutating wrapper around `quick_sort_inplace`."""
    copy = list(items)
    quick_sort_inplace(copy, key=key, reverse=reverse)
    return copy
