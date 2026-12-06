"""Explicit searching algorithms for ParkWise (CSC301 DAA).

Implements:
1. Hash-Based Lookup (ChainingHashTable):
   - Expected Time: O(1), Worst-Case: O(N)
   - Auxiliary Space: O(N)
2. Binary Search (Iterative on sorted collection):
   - Best Time: O(1), Average/Worst Time: O(log N)
   - Auxiliary Space: O(1)
3. Linear Search (Sequential baseline):
   - Best Time: O(1), Average/Worst Time: O(N)
   - Auxiliary Space: O(1)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Generic, Optional, TypeVar

from parkwise.algorithms.data_structures import ChainingHashTable

T = TypeVar("T")


@dataclass(slots=True)
class SearchResult(Generic[T]):
    found: bool
    index: int
    item: Optional[T]
    comparisons: int


class HashSlotIndex(Generic[T]):
    """Synchronized Hash Index for O(1) expected slot retrieval by unique ID/code."""

    def __init__(self, id_getter: Callable[[T], str]) -> None:
        self._id_getter = id_getter
        self._table: ChainingHashTable[T] = ChainingHashTable()

    def __len__(self) -> int:
        return len(self._table)

    @property
    def load_factor(self) -> float:
        return self._table.load_factor

    @property
    def collisions(self) -> int:
        return self._table.collisions

    def rebuild(self, items: list[T]) -> None:
        """Rebuild entire hash index in O(N) expected time."""
        self._table = ChainingHashTable(initial_capacity=max(16, len(items) * 2))
        for item in items:
            self._table.put(self._id_getter(item), item)

    def upsert(self, item: T) -> None:
        self._table.put(self._id_getter(item), item)

    def remove(self, item_id: str) -> bool:
        return self._table.remove(item_id)

    def lookup(self, item_id: str) -> SearchResult[T]:
        """Retrieve item by ID in O(1) expected time."""
        item = self._table.get(item_id)
        if item is not None:
            return SearchResult(found=True, index=-1, item=item, comparisons=1)
        return SearchResult(found=False, index=-1, item=None, comparisons=1)


def binary_search(
    sorted_items: list[T],
    target_key: Any,
    key: Optional[Callable[[T], Any]] = None,
) -> SearchResult[T]:
    """Iterative Binary Search on a collection sorted in ascending order by `key`.

    Loop Invariant:
        If `target_key` exists in `sorted_items`, its index lies within [lo, hi].

    Complexity:
        - Best: O(1)
        - Average / Worst: O(log N)
        - Auxiliary Space: O(1)
    """
    lo = 0
    hi = len(sorted_items) - 1
    comparisons = 0

    while lo <= hi:
        mid = lo + ((hi - lo) >> 1)
        mid_item = sorted_items[mid]
        mid_key = key(mid_item) if key is not None else mid_item
        comparisons += 1
        if mid_key == target_key:
            return SearchResult(
                found=True, index=mid, item=mid_item, comparisons=comparisons
            )
        comparisons += 1
        if mid_key < target_key:
            lo = mid + 1
        else:
            hi = mid - 1

    return SearchResult(found=False, index=-1, item=None, comparisons=comparisons)


def linear_search(
    items: list[T],
    target_key: Any,
    key: Optional[Callable[[T], Any]] = None,
) -> SearchResult[T]:
    """Sequential Linear Search baseline for unsorted or sorted collections.

    Complexity:
        - Best: O(1)
        - Average / Worst: O(N)
        - Auxiliary Space: O(1)
    """
    comparisons = 0
    for idx, item in enumerate(items):
        item_key = key(item) if key is not None else item
        comparisons += 1
        if item_key == target_key:
            return SearchResult(
                found=True, index=idx, item=item, comparisons=comparisons
            )
    return SearchResult(found=False, index=-1, item=None, comparisons=comparisons)
