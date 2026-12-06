# ParkWise — Smart Parking Slot Prediction & Navigation System

**Course:** CSC301 — Design and Analysis of Algorithms  
**Institution:** COMSATS University Islamabad  
**Team Members:** Saad Nafees, Eruj Kashif  

---

## 1. Project Overview

**ParkWise** is an algorithm-driven multi-floor smart parking management, slot recommendation, short-term availability prediction, and indoor shortest-path navigation prototype. Rather than treating algorithms as decorative add-ons, every core capability—from Top-$K$ slot selection and multi-floor load balancing to 3D graph navigation and $O(1)$ slot lookup—is powered by explicit, verified data structures and algorithms implemented from first principles.

---

## 2. Problem Statement

Drivers entering multi-floor parking facilities waste time cruising congested aisles while lower-utilization floors remain underused. Naive parking apps either:
1. Sort all $N$ parking slots ($O(N \log N)$ time, $O(N)$ space) even when only $K$ recommendations are needed.
2. Perform $O(N)$ linear scans to retrieve slots by identifier.
3. Recommend the nearest slot without balancing floor congestion or enforcing vehicle-size/EV/accessibility constraints.
4. Lack shortest-path multi-floor navigation across ramps and intersections.

---

## 3. Objectives

- Design and implement explicit DAA algorithms without built-in library sorting/heap/search shortcuts.
- Deliver $O(N \log K)$ Top-$K$ slot recommendations using a **Bounded Min-Heap** in $O(K)$ auxiliary space.
- Compute optimal multi-floor routes using **A\*** with an admissible and consistent 3D Euclidean heuristic, validated against **Dijkstra's algorithm**.
- Distribute parking demand across floors using an $O(F)$ **Greedy Floor Load Balancer**.
- Forecast short-term occupancy in $O(1)$ time using precomputed **time-bucket + EWMA aggregates**.
- Provide synchronized **Driver Mobile Web App** (`/driver`) and **Administrator Web Dashboard & DAA Benchmark Lab** (`/admin`) backed by a single transactional SQLite database.

---

## 4. Functional Requirements

### Driver Application (`/driver`)
- Driver registration, login, and profile/vehicle preference management.
- Parking facility selection and live multi-floor availability monitoring.
- Interactive SVG floor layout with color-coded slots (Green: Available, Red: Occupied, Orange: Reserved, Blue: Recommended).
- Intelligent Top-$K$ slot recommendations with vehicle compatibility and preference scoring.
- Atomic slot reservation, cancellation, and session completion.
- Multi-floor A\* shortest-path route visualization and turn-by-turn driving directions.
- Parking activity history and short-term availability forecasts.

### Administrator Dashboard (`/admin`)
- Role-protected administrator authentication (RBAC).
- Facility, floor (including restriction toggles), and slot CRUD + live status updates.
- Reservation monitoring and administrative force-cancellation.
- Floor-wise utilization and historical hourly occupancy charts.
- Availability prediction analytics with sample-size reliability indicators.
- Interactive **DAA Algorithm Benchmarking Lab** (Sorting, Searching, Top-$K$ vs Full Sort, A\* vs Dijkstra) and JSON/CSV report export.

---

## 5. Non-Functional Requirements

- **Algorithmic Efficiency:** Zero $O(N^2)$ bottlenecks in operational paths; $O(1)$ expected slot ID lookup; $O(K)$ recommendation heap memory.
- **Data Consistency:** Immediate SQLite transactions (`BEGIN IMMEDIATE`) plus a partial unique index prevent double-booking under concurrent requests.
- **Modularity:** Core algorithms (`parkwise/algorithms/`) are 100% decoupled from HTTP routes and UI templates.
- **Responsiveness:** Mobile-first driver view (`/driver`) and tablet/desktop admin dashboard (`/admin`) with zero external CDN dependencies.

---

## 6. System Architecture

```text
+---------------------------+       +----------------------------------+
|   Driver Mobile Web App   |       |   Administrator Web Dashboard    |
|   (/driver, SVG Floor Map)|       |   (/admin, Analytics & Bench Lab)|
+-------------+-------------+       +----------------+-----------------+
              |                                      |
              +------------------+-------------------+
                                 | HTTP / JSON REST
                                 v
+----------------------------------------------------------------------+
|                      FastAPI Application Layer                       |
|        Authentication (PBKDF2-SHA256 + HMAC Tokens) & RBAC           |
+----------------------------------+-----------------------------------+
                                   |
                                   v
+----------------------------------------------------------------------+
|                    ParkingService (Business Logic)                   |
|   Synchronizes SQLite transactions with in-memory DAA structures     |
+--------+-------------------------+--------------------------+--------+
         |                         |                          |
         v                         v                          v
+------------------+   +-----------------------+   +-------------------+
| Core Algorithms  |   | In-Memory Indexes     |   | SQLite Persistence|
| - BoundedMinHeap |   | - ChainingHashTable   |   | - 11 Tables       |
| - A* & Dijkstra  |   | - AdjacencyListGraph  |   | - Partial Unique  |
| - Heap/Merge/Q   |   | - O(1) Predictor      |   |   Index & WAL     |
| - Binary/Linear  |   +-----------------------+   +-------------------+
+------------------+
```

---

## 7. Database Design

Implemented in [database.py](file:///d:/Park%20Wise%20Project/parkwise/db/database.py) with 11 normalized tables:

1. `users` — Driver & Admin accounts (`email` unique, PBKDF2 password hash, `role`, vehicle & preference defaults).
2. `administrators` — Admin department and access level (`user_id` FK).
3. `parking_facilities` — Facility metadata and primary `entrance_node_id`.
4. `floors` — Multi-floor capacity, entrance distance, restriction flag (`UNIQUE(facility_id, floor_level)`).
5. `parking_slots` — Slot metadata, coordinates `(x, y)`, `node_id`, `slot_type`, `status`.
6. `reservations` — Bookings with partial unique index `idx_active_slot_reservation ON reservations(slot_id) WHERE status = 'ACTIVE'` to guarantee atomic conflict prevention.
7. `parking_history` — Audit trail of driver reservation/completion/cancellation events.
8. `occupancy_history` — Timestamped floor occupancy snapshots.
9. `occupancy_aggregates` — Precomputed `(facility, floor, day_of_week, hour_bucket)` statistics for $O(1)$ prediction updates and queries.
10. `navigation_nodes` — Multi-floor graph vertices (`entrance`, `intersection`, `turn`, `ramp`, `elevator`, `slot`).
11. `navigation_edges` — Weighted navigable connections and inter-floor ramps.

---

## 8. Data Structures

Implemented explicitly in [data_structures.py](file:///d:/Park%20Wise%20Project/parkwise/algorithms/data_structures.py):

| Data Structure | Application in ParkWise | Key Operations & Complexity |
|---|---|---|
| `BinaryMinHeap` | Priority queue for A\* and Dijkstra | `push`: $O(\log V)$, `pop`: $O(\log V)$, Floyd heapify: $O(N)$ |
| `BoundedMinHeap` | Retaining Top-$K$ recommended slots | `offer`: $O(\log K)$, total: $O(N \log K)$, space: $O(K)$ |
| `ChainingHashTable` | Slot ID/code index, graph node map, predictor buckets | `get` / `put` / `remove`: $O(1)$ expected, $O(N)$ worst-case |
| `AdjacencyListGraph` | Sparse multi-floor facility navigation graph | Storage: $O(V + E)$, `neighbors`: $O(\text{deg}(v))$ |
| Dynamic Lists / Sets | Slot inventories, visited/settled sets in graph search | Membership check: $O(1)$ expected |

---

## 9. Algorithms Used

| Module | File | Explicit Algorithms |
|---|---|---|
| Slot Recommendation | [recommendation.py](file:///d:/Park%20Wise%20Project/parkwise/algorithms/recommendation.py) | Bounded Min-Heap Top-$K$, Greedy Floor Load Balancing, Full Heap Sort baseline |
| Navigation | [pathfinding.py](file:///d:/Park%20Wise%20Project/parkwise/algorithms/pathfinding.py) | A\* Search (3D Euclidean heuristic), Dijkstra's Algorithm |
| Sorting | [sorting.py](file:///d:/Park%20Wise%20Project/parkwise/algorithms/sorting.py) | In-place Heap Sort, Bottom-Up Iterative Merge Sort, Iterative 3-Way Median-of-3 Quick Sort |
| Searching | [searching.py](file:///d:/Park%20Wise%20Project/parkwise/algorithms/searching.py) | Separate-Chaining Hash Lookup, Iterative Binary Search, Linear Search |
| Prediction | [prediction.py](file:///d:/Park%20Wise%20Project/parkwise/algorithms/prediction.py) | Time-Bucket Historical Mean + Exponentially Weighted Moving Average (EWMA) |

---

## 10. Algorithm Pseudocode

### A. Bounded Min-Heap Top-$K$ Slot Recommendation
```text
RECOMMEND-TOP-K(slots, K, vehicle_type, preference):
  eligible_count <- 0, max_dist <- 1.0
  for s in slots:                                   // Pass 1: O(N), O(1) space
    if IS-COMPATIBLE(s, vehicle_type):
      eligible_count <- eligible_count + 1
      max_dist <- max(max_dist, s.distance)
  H <- empty BoundedMinHeap(capacity = K)           // Root holds worst of best K
  for s in slots:                                   // Pass 2: O(N log K)
    if IS-COMPATIBLE(s, vehicle_type):
      scored <- COMPUTE-SCORE(s, max_dist, preference)
      if |H| < K:
        H.PUSH(scored)                              // O(log K)
      else if IS-WORSE(H.PEEK(), scored):
        H.REPLACE-ROOT(scored)                      // O(log K)
  return H.EXTRACT-BEST-FIRST()                     // O(K log K), O(K) space
```

### B. A\* Shortest-Path Navigation
```text
ASTAR-PATH(G, source, target):
  g[source] <- 0, closed <- empty set
  PQ <- BinaryMinHeap()
  PQ.PUSH((H-3D(source, target), 0, source))
  while PQ not empty:
    (f, curr_g, u) <- PQ.POP()                      // O(log V)
    if u in closed: continue
    closed.ADD(u)
    if u == target: return RECONSTRUCT-PATH(pred, target)
    for edge (u, v, w) in G.neighbors(u):
      if v in closed: continue
      if curr_g + w < g.get(v, inf):
        g[v] <- curr_g + w
        pred[v] <- u
        PQ.PUSH((g[v] + H-3D(v, target), g[v], v))  // O(log V)
  return UNREACHABLE
```

### C. In-Place Heap Sort
```text
HEAP-SORT(A):
  n <- len(A)
  for i <- floor(n/2) - 1 downto 0:                  // Floyd heapify: O(N)
    SIFT-DOWN(A, i, n)
  for end <- n - 1 downto 1:                        // Extract max: O(N log N)
    SWAP(A[0], A[end])
    SIFT-DOWN(A, 0, end)
```

---

## 11 & 12. Time & Auxiliary Space Complexity Comparison

| Algorithm | Best Time | Average Time | Worst Time | Auxiliary Space |
|---|---|---|---|---|
| Bounded Min-Heap Top-$K$ | $O(N)$ | $O(N \log K)$ | $O(N \log K)$ | $O(K)$ |
| Full Sort Top-$K$ (Baseline) | $O(N \log N)$ | $O(N \log N)$ | $O(N \log N)$ | $O(N)$ |
| A\* Shortest Path | $O(E)$ | $O((V+E)\log V)$ | $O((V+E)\log V)$ | $O(V)$ |
| Dijkstra Shortest Path | $O((V+E)\log V)$ | $O((V+E)\log V)$ | $O((V+E)\log V)$ | $O(V)$ |
| Heap Sort (In-Place) | $O(N \log N)$ | $O(N \log N)$ | $O(N \log N)$ | $O(1)$ |
| Merge Sort (Bottom-Up) | $O(N \log N)$ | $O(N \log N)$ | $O(N \log N)$ | $O(N)$ |
| Quick Sort (3-Way Median-of-3) | $O(N \log N)$ | $O(N \log N)$ | $O(N^2)$ | $O(\log N)$ |
| Hash Table Lookup | $O(1)$ | $O(1)$ | $O(N)$ | $O(N)$ |
| Binary Search (Sorted) | $O(1)$ | $O(\log N)$ | $O(\log N)$ | $O(1)$ |
| Linear Search | $O(1)$ | $O(N)$ | $O(N)$ | $O(1)$ |
| Greedy Floor Load Balancing | $O(F)$ | $O(F)$ | $O(F)$ | $O(1)$ |
| Time-Bucket + EWMA Prediction | $O(1)$ | $O(1)$ | $O(1)$ | $O(B)$ |

---

## 13. Sorting Comparison (Measured Results)

Measured via `python run_benchmarks.py` on identical random datasets (`repeats=2`, `repeats=1` at $N=50{,}000$, all verified with `is_sorted()`):

| Input Size ($N$) | Heap Sort ($O(1)$ space) | Merge Sort ($O(N)$ space) | Quick Sort 3-Way ($O(\log N)$ stack) |
|---:|---:|---:|---:|
| 100 | 0.086 ms | 0.065 ms | 0.059 ms |
| 1,000 | 1.260 ms | 1.131 ms | 0.989 ms |
| 10,000 | 17.850 ms | 13.957 ms | 14.316 ms |
| 50,000 | 109.794 ms | 79.617 ms | 82.071 ms |

**Theory vs. Practice:** Although all three achieve $O(N \log N)$ average time, Heap Sort is ~35% slower at $N=50{,}000$ because parent-to-child array jumps (`2*i + 1`) exhibit poorer CPU cache locality than sequential merges in bottom-up Merge Sort or localized partition scans in Quick Sort. Heap Sort remains the best choice when strict $O(1)$ auxiliary memory is required.

---

## 14. Searching Comparison (Measured Results)

Measured across 170 queries (150 hits + 20 misses) per dataset size:

| Input Size ($N$) | Hash Table Lookup ($\mu$s/query) | Binary Search ($\mu$s/query) | Linear Search ($\mu$s/query) |
|---:|---:|---:|---:|
| 100 | 2.097 $\mu$s | 1.138 $\mu$s | 2.780 $\mu$s |
| 1,000 | 3.679 $\mu$s | 2.811 $\mu$s | 44.962 $\mu$s |
| 10,000 | 2.439 $\mu$s | 2.334 $\mu$s | 253.603 $\mu$s |
| 50,000 | 2.625 $\mu$s | 3.339 $\mu$s | 1365.428 $\mu$s |

At $N=50{,}000$, Hash Lookup ($O(1)$) and Binary Search ($O(\log N)$) remain in the ~2.6–3.3 $\mu$s range while Linear Search ($O(N)$) degrades over 500$\times$ to 1.37 ms per query.

### Top-$K$ Bounded Min-Heap vs. Full Heap Sort ($K=5$)

| Input Size ($N$) | Bounded Min-Heap Top-5 ($O(N \log K)$) | Full Heap Sort Top-5 ($O(N \log N)$) | Output Match |
|---:|---:|---:|---|
| 100 | 0.327 ms | 0.354 ms | Verified |
| 1,000 | 2.448 ms | 4.190 ms | Verified |
| 10,000 | 25.329 ms | 53.370 ms | Verified |
| 50,000 | 128.578 ms | 358.869 ms | Verified |

---

## 15 & 16. Graph Representation & Shortest-Path Navigation

- **Storage:** Sparse weighted multi-floor graph stored as `AdjacencyListGraph` ($O(V + E)$ space).
- **Heuristic:** $h(u, \text{goal}) = \sqrt{(x_u - x_g)^2 + (y_u - y_g)^2 + ((f_u - f_g) \cdot H_{\text{floor}})^2}$. Because every facility edge weight is $\ge$ the 3D Euclidean separation of its endpoints, $h$ is **admissible** (never overestimates) and **consistent** (satisfies the triangle inequality), guaranteeing A\* returns the exact optimal path cost.
- **Measured A\* vs. Dijkstra Verification:**

| Scenario | $V$ | $E$ | A\* Nodes Explored | Dijkstra Nodes Explored | Distance | Cost Match |
|---|---:|---:|---:|---:|---:|---|
| Facility Graph $\to$ `cui-f1-s-a04` | 176 | 398 | 11 (0.1829 ms) | 22 (0.1291 ms) | 41.5 m | Yes |
| Facility Graph $\to$ `cui-f2-s-b08` | 176 | 398 | 80 (0.5770 ms) | 114 (0.4714 ms) | 150.5 m | Yes |
| Facility Graph $\to$ `cui-f3-s-a10` | 176 | 398 | 80 (0.6044 ms) | 95 (0.4263 ms) | 139.5 m | Yes |
| Synthetic 3-Floor Grid (`12x12x3`) | 432 | 1,588 | 177 (1.0965 ms) | 311 (1.2364 ms) | 244.0 m | Yes |

Notice that on smaller graphs ($V=176$), computing `math.sqrt` heuristic per relaxation adds slight constant overhead compared to Dijkstra despite exploring fewer nodes; on the larger 432-node 3D grid, A\* explores 43% fewer nodes **and** finishes faster in wall-clock time.

---

## 17. Floor Load Balancing

`balance_floors_greedy()` evaluates each non-restricted floor with `available_capacity > 0` in $O(F)$ time:
$$\text{score}(f) = 0.55 \cdot (1 - \text{utilization}(f)) + 0.45 \cdot \left(1 - \frac{\text{distance}(f)}{d_{\max}}\right) - \text{congestion\_penalty}(f)$$
where $\text{congestion\_penalty}(f) = 0.20$ when utilization $\ge 85\%$.  
**Limitation:** Greedy selection optimizes immediate balance per arrival without lookahead over future bulk arrivals.

---

## 18. Prediction Methodology

`AvailabilityPredictor` maintains precomputed aggregates keyed by `(facility_id, floor_id, day_of_week, hour_bucket)` inside a `ChainingHashTable`:
- **Incremental Update ($O(1)$):** Updates `sample_count`, `occupancy_rate_sum`, and EWMA ($\alpha = 0.35$).
- **Forecast Lookup ($O(1)$):** Blends historical bucket mean ($60\%$) and recent EWMA ($40\%$), returning predicted available capacity plus confidence/reliability (`High` $\ge 20$ samples, `Medium` $\ge 5$, `Low` $< 5$, `No History` $= 0$). Predictions are strictly separated from live availability and never used to confirm reservations.

---

## 19. Correctness Testing

Run all 19 automated tests in [test_algorithms.py](file:///d:/Park%20Wise%20Project/tests/test_algorithms.py) and [test_database_and_api.py](file:///d:/Park%20Wise%20Project/tests/test_database_and_api.py):

```bash
python -m pytest -v
```

Covers: Binary Min-Heap & Bounded Min-Heap invariants, Heap/Merge/Quick Sort across random/sorted/reverse/duplicate datasets, Merge Sort stability, Hash/Binary/Linear Search, all 12 edge cases (empty facility, no available slots, 1 slot, duplicate distances, equal scores, multi-floor, disconnected graph, unreachable target, full floors, missing history, invalid preferences/vehicle types), A\* vs. Dijkstra equivalence, RBAC enforcement, and multi-threaded concurrent reservation conflict prevention (`[201, 409]`).

---

## 20. Benchmarking Methodology

1. Identical deterministic datasets (`random.Random(301 + N)`) are passed to each compared algorithm.
2. Algorithm execution is measured in isolation (`time.perf_counter()`) excluding UI rendering or DB queries.
3. Outputs are verified (`is_sorted`, `hits_verified`, `matches_full_sort`, `cost_match`) after every timed run.

---

## 21 & 22. Installation & Execution Instructions

**Prerequisites:** Python 3.10+ (tested on Python 3.14.6) with `fastapi`, `uvicorn`, `pydantic`, `httpx`, `pytest`.

```bash
# 1. Start the ParkWise server (initializes & seeds parkwise.db automatically)
python run_server.py

# 2. Open in browser:
#    Landing Portal:      http://127.0.0.1:8000/
#    Driver Mobile App:   http://127.0.0.1:8000/driver
#    Admin Dashboard:     http://127.0.0.1:8000/admin

# 3. Run standalone CLI DAA benchmarks:
python run_benchmarks.py

# 4. Run full automated test suite:
python -m pytest -v
```

### Simulated Demo Credentials
- **Driver (Sedan):** `saad.nafees@comsats.edu.pk` / `Driver@123`
- **Driver (EV):** `eruj.kashif@comsats.edu.pk` / `Driver@123`
- **Administrator:** `admin@parkwise.edu.pk` / `Admin@123`

---

## 23. User Interface Walkthrough

- **Landing Portal (`/`):** Live facility occupancy overview and quick-launch links to Driver and Admin interfaces.
- **Driver Mobile App (`/driver`):** Bottom-nav mobile SPA with Facility Dashboard, Top-$K$ Recommender, Interactive SVG Multi-Floor Map (Green/Red/Orange/Blue slots + A\* route overlay), Turn-by-Turn Directions, Reservation Management, History, and Profile.
- **Administrator Dashboard (`/admin`):** Sidebar desktop/tablet console with KPI overview, Floor/Slot/Reservation management, Live Search Comparison Lab (`Hash` vs `Binary` vs `Linear`), Occupancy & Prediction charts, Live DAA Benchmark Runner (up to 50,000 records), and JSON/CSV report exports.

---

## 24. Team Information

- **Saad Nafees** — CSC301 Design and Analysis of Algorithms, COMSATS University Islamabad
- **Eruj Kashif** — CSC301 Design and Analysis of Algorithms, COMSATS University Islamabad
