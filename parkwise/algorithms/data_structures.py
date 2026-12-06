"""Explicit core data structures for ParkWise.

Implements:
- BinaryMinHeap: O(log N) push/pop, O(N) Floyd heapify, O(N) space.
- BoundedMinHeap: Fixed-capacity Top-K priority queue, O(N log K) selection, O(K) space.
- ChainingHashTable: Separate-chaining hash map, O(1) expected lookup/insert/delete.
- AdjacencyListGraph: Weighted multi-floor directed/undirected navigation graph, O(V + E) space.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Generic, Iterator, Optional, TypeVar

T = TypeVar("T")
V = TypeVar("V")


def _default_less(a: T, b: T) -> bool:
    return a < b  # type: ignore[operator]


class BinaryMinHeap(Generic[T]):
    """Array-backed Binary Min-Heap with explicit sift-up and sift-down.

    Representation Invariant:
        For every index i in 1..len(data)-1, parent p = (i - 1) // 2 satisfies
        not less_than(data[i], data[p]).
    """

    def __init__(
        self,
        items: Optional[list[T]] = None,
        less_than: Optional[Callable[[T, T], bool]] = None,
    ) -> None:
        self._less: Callable[[T, T], bool] = less_than or _default_less
        self._data: list[T] = list(items) if items is not None else []
        if len(self._data) > 1:
            self._build_heap()

    def __len__(self) -> int:
        return len(self._data)

    def is_empty(self) -> bool:
        return len(self._data) == 0

    def peek(self) -> T:
        """Return the minimum element in O(1) time without removing it."""
        if not self._data:
            raise IndexError("peek from empty BinaryMinHeap")
        return self._data[0]

    def push(self, item: T) -> None:
        """Insert item and restore heap property in O(log N) time, O(1) extra space."""
        self._data.append(item)
        self._sift_up(len(self._data) - 1)

    def pop(self) -> T:
        """Remove and return the minimum element in O(log N) time, O(1) extra space."""
        if not self._data:
            raise IndexError("pop from empty BinaryMinHeap")
        top = self._data[0]
        last = self._data.pop()
        if self._data:
            self._data[0] = last
            self._sift_down(0)
        return top

    def _build_heap(self) -> None:
        """Floyd's bottom-up heap construction in O(N) time and O(1) auxiliary space."""
        n = len(self._data)
        for idx in range((n // 2) - 1, -1, -1):
            self._sift_down(idx)

    def _sift_up(self, idx: int) -> None:
        """Loop invariant: every node except possibly idx satisfies heap order."""
        data = self._data
        less = self._less
        item = data[idx]
        while idx > 0:
            parent = (idx - 1) >> 1
            if less(item, data[parent]):
                data[idx] = data[parent]
                idx = parent
            else:
                break
        data[idx] = item

    def _sift_down(self, idx: int) -> None:
        """Loop invariant: subtrees rooted at children of idx are valid min-heaps."""
        data = self._data
        less = self._less
        n = len(data)
        item = data[idx]
        while True:
            left = (idx << 1) + 1
            if left >= n:
                break
            smallest = left
            right = left + 1
            if right < n and less(data[right], data[left]):
                smallest = right
            if less(data[smallest], item):
                data[idx] = data[smallest]
                idx = smallest
            else:
                break
        data[idx] = item


class BoundedMinHeap(Generic[T]):
    """Fixed-capacity Min-Heap that retains the best K elements.

    Ordering convention:
        `is_worse(a, b)` returns True iff candidate `a` has strictly lower quality
        than candidate `b`. Because the root `data[0]` is always the *worst* among
        the currently retained Top-K elements, any incoming candidate better than
        `data[0]` replaces the root and sifts down in O(log K).

    Complexity:
        - Insertion of N candidates: O(N log K) worst-case time.
        - Auxiliary space: O(K).
    """

    def __init__(
        self,
        capacity: int,
        is_worse: Callable[[T, T], bool],
    ) -> None:
        if capacity < 0:
            raise ValueError("capacity must be non-negative")
        self.capacity = capacity
        self._is_worse = is_worse
        self._heap: BinaryMinHeap[T] = BinaryMinHeap(less_than=is_worse)

    def __len__(self) -> int:
        return len(self._heap)

    def offer(self, candidate: T) -> None:
        """Consider one candidate in O(log K) time."""
        if self.capacity == 0:
            return
        if len(self._heap) < self.capacity:
            self._heap.push(candidate)
        else:
            worst = self._heap.peek()
            # Replace root only if worst is strictly worse than candidate
            if self._is_worse(worst, candidate):
                self._heap._data[0] = candidate
                self._heap._sift_down(0)

    def extract_best_first(self) -> list[T]:
        """Return retained Top-K items ordered from best to worst in O(K log K) time."""
        ascending_quality: list[T] = []
        temp_heap = BinaryMinHeap(items=list(self._heap._data), less_than=self._is_worse)
        while not temp_heap.is_empty():
            ascending_quality.append(temp_heap.pop())
        # Reverse in-place in O(K) so best candidate comes first
        left = 0
        right = len(ascending_quality) - 1
        while left < right:
            ascending_quality[left], ascending_quality[right] = (
                ascending_quality[right],
                ascending_quality[left],
            )
            left += 1
            right -= 1
        return ascending_quality


class ChainingHashTable(Generic[V]):
    """Explicit Separate-Chaining Hash Table for O(1) expected slot/node lookups.

    Uses FNV-1a style string hashing (or integer modular hashing), power-of-2 bucket
    capacities, and automatic doubling rehash when load factor > 0.75.

    Complexity:
        - get / put / remove: O(1) expected, O(N) worst-case (all keys collide).
        - Space: O(N + M) where M is bucket count.
    """

    _INITIAL_CAPACITY = 16
    _MAX_LOAD_FACTOR = 0.75

    def __init__(self, initial_capacity: int = _INITIAL_CAPACITY) -> None:
        cap = 16
        while cap < initial_capacity:
            cap <<= 1
        self._capacity = cap
        self._buckets: list[list[tuple[str, V]]] = [[] for _ in range(self._capacity)]
        self._size = 0
        self.collisions = 0

    def __len__(self) -> int:
        return self._size

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def load_factor(self) -> float:
        return self._size / self._capacity

    @staticmethod
    def _hash_key(key: str) -> int:
        """FNV-1a 32-bit hash for string keys (deterministic across runs)."""
        h = 2166136261
        for ch in key:
            h ^= ord(ch)
            h = (h * 16777619) & 0xFFFFFFFF
        return h

    def _bucket_index(self, key: str, capacity: int) -> int:
        return self._hash_key(key) & (capacity - 1)

    def put(self, key: str, value: V) -> None:
        """Insert or update key->value in O(1) expected time (amortized across rehashes)."""
        if (self._size + 1) / self._capacity > self._MAX_LOAD_FACTOR:
            self._rehash(self._capacity << 1)
        idx = self._bucket_index(key, self._capacity)
        bucket = self._buckets[idx]
        if bucket:
            self.collisions += 1
        for i, (existing_key, _) in enumerate(bucket):
            if existing_key == key:
                bucket[i] = (key, value)
                return
        bucket.append((key, value))
        self._size += 1

    def get(self, key: str, default: Optional[V] = None) -> Optional[V]:
        """Retrieve value for key in O(1) expected time, O(N) worst-case."""
        idx = self._bucket_index(key, self._capacity)
        bucket = self._buckets[idx]
        for existing_key, value in bucket:
            if existing_key == key:
                return value
        return default

    def contains(self, key: str) -> bool:
        idx = self._bucket_index(key, self._capacity)
        for existing_key, _ in self._buckets[idx]:
            if existing_key == key:
                return True
        return False

    def remove(self, key: str) -> bool:
        """Remove key if present in O(1) expected time. Returns True if removed."""
        idx = self._bucket_index(key, self._capacity)
        bucket = self._buckets[idx]
        for i, (existing_key, _) in enumerate(bucket):
            if existing_key == key:
                bucket[i] = bucket[-1]
                bucket.pop()
                self._size -= 1
                return True
        return False

    def clear(self) -> None:
        self._capacity = self._INITIAL_CAPACITY
        self._buckets = [[] for _ in range(self._capacity)]
        self._size = 0
        self.collisions = 0

    def items(self) -> Iterator[tuple[str, V]]:
        for bucket in self._buckets:
            for k, v in bucket:
                yield k, v

    def values(self) -> Iterator[V]:
        for bucket in self._buckets:
            for _, v in bucket:
                yield v

    def _rehash(self, new_capacity: int) -> None:
        new_buckets: list[list[tuple[str, V]]] = [[] for _ in range(new_capacity)]
        for bucket in self._buckets:
            for key, value in bucket:
                idx = self._bucket_index(key, new_capacity)
                new_buckets[idx].append((key, value))
        self._buckets = new_buckets
        self._capacity = new_capacity


@dataclass(slots=True)
class GraphNode:
    """Vertex in the multi-floor parking facility navigation graph."""

    node_id: str
    floor_id: str
    floor_level: int
    node_type: str  # entrance, intersection, turn, ramp, elevator, slot
    label: str
    x: float
    y: float
    slot_id: Optional[str] = None


@dataclass(slots=True)
class GraphEdge:
    """Directed weighted edge between two navigation nodes."""

    from_node_id: str
    to_node_id: str
    weight: float
    instruction: str = "Proceed straight"
    is_ramp: bool = False


class AdjacencyListGraph:
    """Weighted directed/undirected graph stored as adjacency lists.

    Storage Complexity: O(V + E).
    """

    def __init__(self, floor_height_meters: float = 4.0) -> None:
        self.floor_height_meters = floor_height_meters
        self._nodes: ChainingHashTable[GraphNode] = ChainingHashTable()
        self._adj: ChainingHashTable[list[GraphEdge]] = ChainingHashTable()
        self._edge_count = 0

    @property
    def vertex_count(self) -> int:
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        return self._edge_count

    def add_node(self, node: GraphNode) -> None:
        if not self._nodes.contains(node.node_id):
            self._adj.put(node.node_id, [])
        self._nodes.put(node.node_id, node)

    def get_node(self, node_id: str) -> Optional[GraphNode]:
        return self._nodes.get(node_id)

    def all_nodes(self) -> list[GraphNode]:
        return list(self._nodes.values())

    def add_edge(
        self,
        from_node_id: str,
        to_node_id: str,
        weight: float,
        instruction: str = "Proceed",
        is_ramp: bool = False,
        bidirectional: bool = False,
        reverse_instruction: Optional[str] = None,
    ) -> None:
        if weight < 0:
            raise ValueError("Edge weights must be non-negative for Dijkstra and A*")
        edges = self._adj.get(from_node_id)
        if edges is None:
            raise KeyError(f"Unknown source node: {from_node_id}")
        if not self._nodes.contains(to_node_id):
            raise KeyError(f"Unknown destination node: {to_node_id}")
        edges.append(
            GraphEdge(
                from_node_id=from_node_id,
                to_node_id=to_node_id,
                weight=weight,
                instruction=instruction,
                is_ramp=is_ramp,
            )
        )
        self._edge_count += 1
        if bidirectional:
            rev_edges = self._adj.get(to_node_id)
            assert rev_edges is not None
            rev_edges.append(
                GraphEdge(
                    from_node_id=to_node_id,
                    to_node_id=from_node_id,
                    weight=weight,
                    instruction=reverse_instruction or instruction,
                    is_ramp=is_ramp,
                )
            )
            self._edge_count += 1

    def neighbors(self, node_id: str) -> list[GraphEdge]:
        edges = self._adj.get(node_id)
        return edges if edges is not None else []
