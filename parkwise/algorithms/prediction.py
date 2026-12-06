"""Historical Availability Prediction Engine for ParkWise (CSC301 DAA).

Methodology:
- Explainable time-bucket frequency + Exponentially Weighted Moving Average (EWMA).
- Precomputed aggregates indexed by (facility_id, floor_id, day_of_week, hour_bucket)
  in a ChainingHashTable.

Complexity:
- Aggregate update per new observation: O(1) expected time, O(1) space.
- Prediction lookup: O(1) expected time, O(1) space (no full-history scan).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from parkwise.algorithms.data_structures import ChainingHashTable


@dataclass(slots=True)
class BucketAggregate:
    key: str
    facility_id: str
    floor_id: str
    day_of_week: int  # 0 (Mon) .. 6 (Sun)
    hour_bucket: int  # 0 .. 23
    sample_count: int = 0
    occupancy_rate_sum: float = 0.0
    ewma_rate: float = 0.0
    last_observed_rate: float = 0.0

    @property
    def historical_mean_rate(self) -> float:
        if self.sample_count <= 0:
            return 0.0
        return self.occupancy_rate_sum / self.sample_count


@dataclass(slots=True)
class AvailabilityPrediction:
    facility_id: str
    floor_id: str
    day_of_week: int
    hour_bucket: int
    total_capacity: int
    predicted_occupancy_pct: float
    predicted_available_slots: int
    historical_mean_pct: float
    ewma_pct: float
    sample_count: int
    reliability_label: str  # High, Medium, Low, No History
    confidence_score: float  # 0.0 .. 1.0
    is_prediction: bool = True
    methodology: str = "Time-Bucket Historical Mean + EWMA (O(1) precomputed lookup)"


class AvailabilityPredictor:
    """O(1) incremental aggregate updater & availability predictor."""

    def __init__(self, ewma_alpha: float = 0.35) -> None:
        if not 0.0 < ewma_alpha <= 1.0:
            raise ValueError("ewma_alpha must be in (0, 1]")
        self._alpha = ewma_alpha
        self._buckets: ChainingHashTable[BucketAggregate] = ChainingHashTable()
        self._floor_totals: ChainingHashTable[BucketAggregate] = ChainingHashTable()

    @staticmethod
    def _make_key(
        facility_id: str, floor_id: str, day_of_week: int, hour_bucket: int
    ) -> str:
        return f"{facility_id}|{floor_id}|{day_of_week}|{hour_bucket}"

    @staticmethod
    def _make_floor_key(facility_id: str, floor_id: str) -> str:
        return f"{facility_id}|{floor_id}"

    def clear(self) -> None:
        self._buckets.clear()
        self._floor_totals.clear()

    def record_observation(
        self,
        facility_id: str,
        floor_id: str,
        day_of_week: int,
        hour_bucket: int,
        occupied_count: int,
        total_capacity: int,
    ) -> BucketAggregate:
        """Update precomputed bucket aggregate in O(1) expected time."""
        if total_capacity <= 0:
            rate = 0.0
        else:
            rate = min(1.0, max(0.0, occupied_count / total_capacity))

        key = self._make_key(facility_id, floor_id, day_of_week, hour_bucket)
        agg = self._buckets.get(key)
        if agg is None:
            agg = BucketAggregate(
                key=key,
                facility_id=facility_id,
                floor_id=floor_id,
                day_of_week=day_of_week,
                hour_bucket=hour_bucket,
                sample_count=1,
                occupancy_rate_sum=rate,
                ewma_rate=rate,
                last_observed_rate=rate,
            )
            self._buckets.put(key, agg)
        else:
            agg.sample_count += 1
            agg.occupancy_rate_sum += rate
            agg.ewma_rate = self._alpha * rate + (1.0 - self._alpha) * agg.ewma_rate
            agg.last_observed_rate = rate

        # Also maintain O(1) floor-wide fallback aggregate
        fkey = self._make_floor_key(facility_id, floor_id)
        fagg = self._floor_totals.get(fkey)
        if fagg is None:
            fagg = BucketAggregate(
                key=fkey,
                facility_id=facility_id,
                floor_id=floor_id,
                day_of_week=-1,
                hour_bucket=-1,
                sample_count=1,
                occupancy_rate_sum=rate,
                ewma_rate=rate,
                last_observed_rate=rate,
            )
            self._floor_totals.put(fkey, fagg)
        else:
            fagg.sample_count += 1
            fagg.occupancy_rate_sum += rate
            fagg.ewma_rate = self._alpha * rate + (1.0 - self._alpha) * fagg.ewma_rate
            fagg.last_observed_rate = rate

        return agg

    def load_aggregate(self, agg: BucketAggregate) -> None:
        """Load a precomputed aggregate directly from persistent storage in O(1)."""
        self._buckets.put(agg.key, agg)
        fkey = self._make_floor_key(agg.facility_id, agg.floor_id)
        fagg = self._floor_totals.get(fkey)
        if fagg is None:
            self._floor_totals.put(
                fkey,
                BucketAggregate(
                    key=fkey,
                    facility_id=agg.facility_id,
                    floor_id=agg.floor_id,
                    day_of_week=-1,
                    hour_bucket=-1,
                    sample_count=agg.sample_count,
                    occupancy_rate_sum=agg.occupancy_rate_sum,
                    ewma_rate=agg.ewma_rate,
                    last_observed_rate=agg.last_observed_rate,
                ),
            )
        else:
            fagg.sample_count += agg.sample_count
            fagg.occupancy_rate_sum += agg.occupancy_rate_sum
            fagg.ewma_rate = (fagg.ewma_rate + agg.ewma_rate) / 2.0
            fagg.last_observed_rate = agg.last_observed_rate

    def predict(
        self,
        facility_id: str,
        floor_id: str,
        day_of_week: int,
        hour_bucket: int,
        total_capacity: int,
        current_occupied: Optional[int] = None,
    ) -> AvailabilityPrediction:
        """Predict occupancy and available capacity in O(1) expected time."""
        key = self._make_key(facility_id, floor_id, day_of_week, hour_bucket)
        agg = self._buckets.get(key)

        if agg is not None and agg.sample_count > 0:
            mean_rate = agg.historical_mean_rate
            ewma_rate = agg.ewma_rate
            samples = agg.sample_count
            # Blend historical time-bucket mean (60%) with recent EWMA (40%)
            blended_rate = 0.60 * mean_rate + 0.40 * ewma_rate
        else:
            # O(1) fallback to floor-level aggregate if exact hour bucket has no history
            fagg = self._floor_totals.get(self._make_floor_key(facility_id, floor_id))
            if fagg is not None and fagg.sample_count > 0:
                mean_rate = fagg.historical_mean_rate
                ewma_rate = fagg.ewma_rate
                samples = fagg.sample_count
                blended_rate = 0.60 * mean_rate + 0.40 * ewma_rate
            else:
                # No historical data at all
                fallback_rate = (
                    (current_occupied / total_capacity)
                    if (current_occupied is not None and total_capacity > 0)
                    else 0.0
                )
                avail = max(0, total_capacity - round(fallback_rate * total_capacity))
                return AvailabilityPrediction(
                    facility_id=facility_id,
                    floor_id=floor_id,
                    day_of_week=day_of_week,
                    hour_bucket=hour_bucket,
                    total_capacity=total_capacity,
                    predicted_occupancy_pct=round(fallback_rate * 100.0, 1),
                    predicted_available_slots=avail,
                    historical_mean_pct=0.0,
                    ewma_pct=0.0,
                    sample_count=0,
                    reliability_label="No History",
                    confidence_score=0.0,
                )

        blended_rate = min(1.0, max(0.0, blended_rate))
        pred_occ = round(blended_rate * total_capacity)
        pred_avail = max(0, total_capacity - pred_occ)

        if samples >= 20:
            reliability = "High"
            confidence = min(0.98, 0.75 + (samples - 20) * 0.005)
        elif samples >= 5:
            reliability = "Medium"
            confidence = 0.45 + (samples - 5) * 0.02
        else:
            reliability = "Low"
            confidence = 0.15 + samples * 0.06

        return AvailabilityPrediction(
            facility_id=facility_id,
            floor_id=floor_id,
            day_of_week=day_of_week,
            hour_bucket=hour_bucket,
            total_capacity=total_capacity,
            predicted_occupancy_pct=round(blended_rate * 100.0, 1),
            predicted_available_slots=pred_avail,
            historical_mean_pct=round(mean_rate * 100.0, 1),
            ewma_pct=round(ewma_rate * 100.0, 1),
            sample_count=samples,
            reliability_label=reliability,
            confidence_score=round(confidence, 2),
        )
