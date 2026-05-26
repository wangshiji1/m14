import numpy as np
import pandas as pd
from scipy import stats
from scipy.spatial import cKDTree
from typing import List, Dict, Tuple, Optional, Any
from collections import defaultdict
import warnings
warnings.filterwarnings('ignore')

from ..models.schemas import SamplingPoint, DataCleaningConfig
from ..utils.helpers import validate_coordinates


class DataCleaner:
    def __init__(self, config: Optional[DataCleaningConfig] = None):
        self.config = config or DataCleaningConfig()
        self._cleaning_stats = defaultdict(int)

    def clean(self, points: List[SamplingPoint]) -> Tuple[List[SamplingPoint], Dict[str, Any]]:
        self._reset_stats()
        self._cleaning_stats['original_count'] = len(points)

        cleaned_points = points.copy()

        if self.config.remove_duplicates:
            cleaned_points = self._remove_duplicates(cleaned_points)

        cleaned_points = self._validate_coordinates(cleaned_points)

        if self.config.validate_spatial_range:
            cleaned_points = self._filter_by_spatial_range(cleaned_points)

        if self.config.remove_outliers:
            cleaned_points = self._remove_outliers(cleaned_points)

        if self.config.fill_missing:
            cleaned_points = self._fill_missing_values(cleaned_points)

        cleaned_points = self._round_coordinates(cleaned_points)
        cleaned_points = self._filter_insufficient_strata(cleaned_points)

        self._cleaning_stats['final_count'] = len(cleaned_points)
        self._cleaning_stats['removed_count'] = (
            self._cleaning_stats['original_count'] - self._cleaning_stats['final_count']
        )

        return cleaned_points, dict(self._cleaning_stats)

    def _reset_stats(self):
        self._cleaning_stats = defaultdict(int)

    def _remove_duplicates(self, points: List[SamplingPoint]) -> List[SamplingPoint]:
        seen = set()
        unique_points = []
        for point in points:
            key = (
                round(point.x, self.config.coordinate_precision),
                round(point.y, self.config.coordinate_precision),
                point.stratum or ''
            )
            if key not in seen:
                seen.add(key)
                unique_points.append(point)
            else:
                self._cleaning_stats['duplicates_removed'] += 1
        return unique_points

    def _validate_coordinates(self, points: List[SamplingPoint]) -> List[SamplingPoint]:
        valid_points = []
        for point in points:
            if validate_coordinates(
                point.x, point.y,
                self.config.x_range,
                self.config.y_range
            ):
                valid_points.append(point)
            else:
                self._cleaning_stats['invalid_coordinates'] += 1
        return valid_points

    def _filter_by_spatial_range(self, points: List[SamplingPoint]) -> List[SamplingPoint]:
        if not points:
            return points

        coords = np.array([[p.x, p.y] for p in points])
        x_min, y_min = np.min(coords, axis=0)
        x_max, y_max = np.max(coords, axis=0)

        valid_points = []
        for point in points:
            if (x_min <= point.x <= x_max) and (y_min <= point.y <= y_max):
                valid_points.append(point)
            else:
                self._cleaning_stats['out_of_range'] += 1
        return valid_points

    def _remove_outliers(self, points: List[SamplingPoint]) -> List[SamplingPoint]:
        if len(points) < 4:
            return points

        coords = np.array([[p.x, p.y] for p in points])
        thickness_values = np.array([
            p.thickness for p in points if p.thickness is not None
        ])

        valid_mask = np.ones(len(points), dtype=bool)

        if self.config.outlier_method == 'iqr':
            valid_mask &= self._iqr_outlier_detection(coords)
            if len(thickness_values) > 0:
                thick_mask = self._iqr_value_outlier_detection(
                    np.array([p.thickness if p.thickness is not None else np.nan for p in points])
                )
                valid_mask &= thick_mask

        elif self.config.outlier_method == 'zscore':
            valid_mask &= self._zscore_outlier_detection(coords)
            if len(thickness_values) > 0:
                thick_mask = self._zscore_value_outlier_detection(
                    np.array([p.thickness if p.thickness is not None else np.nan for p in points])
                )
                valid_mask &= thick_mask

        elif self.config.outlier_method == 'spatial':
            valid_mask &= self._spatial_outlier_detection(coords)

        self._cleaning_stats['outliers_removed'] = int(np.sum(~valid_mask))

        return [p for p, keep in zip(points, valid_mask) if keep]

    def _iqr_outlier_detection(self, coords: np.ndarray) -> np.ndarray:
        valid_mask = np.ones(len(coords), dtype=bool)
        for dim in range(coords.shape[1]):
            col = coords[:, dim]
            q1, q3 = np.percentile(col, [25, 75])
            iqr = q3 - q1
            lower_bound = q1 - self.config.outlier_threshold * iqr
            upper_bound = q3 + self.config.outlier_threshold * iqr
            valid_mask &= (col >= lower_bound) & (col <= upper_bound)
        return valid_mask

    def _iqr_value_outlier_detection(self, values: np.ndarray) -> np.ndarray:
        valid_mask = np.ones(len(values), dtype=bool)
        finite_mask = np.isfinite(values)
        if np.sum(finite_mask) > 0:
            finite_values = values[finite_mask]
            q1, q3 = np.percentile(finite_values, [25, 75])
            iqr = q3 - q1
            lower_bound = q1 - self.config.outlier_threshold * iqr
            upper_bound = q3 + self.config.outlier_threshold * iqr
            value_mask = (values >= lower_bound) & (values <= upper_bound)
            valid_mask = finite_mask & value_mask
        return valid_mask

    def _zscore_outlier_detection(self, coords: np.ndarray) -> np.ndarray:
        valid_mask = np.ones(len(coords), dtype=bool)
        z_scores = np.abs(stats.zscore(coords, axis=0, nan_policy='omit'))
        valid_mask = np.all(z_scores < self.config.outlier_threshold, axis=1)
        return valid_mask

    def _zscore_value_outlier_detection(self, values: np.ndarray) -> np.ndarray:
        valid_mask = np.ones(len(values), dtype=bool)
        finite_mask = np.isfinite(values)
        if np.sum(finite_mask) > 1:
            finite_values = values[finite_mask]
            z_scores = np.abs(stats.zscore(finite_values, nan_policy='omit'))
            finite_valid = z_scores < self.config.outlier_threshold
            valid_mask[finite_mask] = finite_valid
        return valid_mask

    def _spatial_outlier_detection(self, coords: np.ndarray, k: int = 5) -> np.ndarray:
        valid_mask = np.ones(len(coords), dtype=bool)
        tree = cKDTree(coords)
        distances, _ = tree.query(coords, k=k + 1)
        mean_distances = np.mean(distances[:, 1:], axis=1)
        threshold = np.mean(mean_distances) + self.config.outlier_threshold * np.std(mean_distances)
        valid_mask = mean_distances < threshold
        return valid_mask

    def _fill_missing_values(self, points: List[SamplingPoint]) -> List[SamplingPoint]:
        if len(points) < 3:
            return points

        strata_groups = defaultdict(list)
        for point in points:
            strata_groups[point.stratum or 'default'].append(point)

        filled_points = []
        for stratum, stratum_points in strata_groups.items():
            if len(stratum_points) < 3:
                filled_points.extend(stratum_points)
                continue

            coords = np.array([[p.x, p.y] for p in stratum_points])
            thickness_values = np.array([
                p.thickness if p.thickness is not None else np.nan
                for p in stratum_points
            ])

            if np.any(np.isnan(thickness_values)):
                tree = cKDTree(coords)
                for i, point in enumerate(stratum_points):
                    if point.thickness is None:
                        distances, indices = tree.query(coords[i], k=min(6, len(stratum_points)))
                        valid_indices = indices[1:]
                        valid_thicknesses = [
                            stratum_points[j].thickness
                            for j in valid_indices
                            if stratum_points[j].thickness is not None
                        ]
                        if valid_thicknesses:
                            if self.config.fill_method == 'mean':
                                point.thickness = float(np.mean(valid_thicknesses))
                            elif self.config.fill_method == 'median':
                                point.thickness = float(np.median(valid_thicknesses))
                            elif self.config.fill_method == 'idw':
                                weights = 1.0 / (distances[1:len(valid_thicknesses) + 1] + 1e-10)
                                weights = weights / np.sum(weights)
                                point.thickness = float(np.sum(np.array(valid_thicknesses) * weights))
                            self._cleaning_stats['missing_values_filled'] += 1

            filled_points.extend(stratum_points)

        return filled_points

    def _round_coordinates(self, points: List[SamplingPoint]) -> List[SamplingPoint]:
        for point in points:
            point.x = round(point.x, self.config.coordinate_precision)
            point.y = round(point.y, self.config.coordinate_precision)
            if point.z is not None:
                point.z = round(point.z, self.config.coordinate_precision)
        return points

    def _filter_insufficient_strata(self, points: List[SamplingPoint]) -> List[SamplingPoint]:
        strata_counts = defaultdict(int)
        for point in points:
            strata_counts[point.stratum or 'default'] += 1

        valid_points = []
        for point in points:
            stratum = point.stratum or 'default'
            if strata_counts[stratum] >= self.config.min_points_per_stratum:
                valid_points.append(point)
            else:
                self._cleaning_stats['insufficient_strata_removed'] += 1
        return valid_points

    def get_data_statistics(self, points: List[SamplingPoint]) -> Dict[str, Any]:
        if not points:
            return {}

        coords = np.array([[p.x, p.y] for p in points])
        thickness_values = np.array([
            p.thickness for p in points if p.thickness is not None
        ])

        stats = {
            'total_points': len(points),
            'x_range': [float(np.min(coords[:, 0])), float(np.max(coords[:, 0]))],
            'y_range': [float(np.min(coords[:, 1])), float(np.max(coords[:, 1]))],
            'strata': {},
        }

        strata_groups = defaultdict(list)
        for point in points:
            strata_groups[point.stratum or 'default'].append(point)

        for stratum, stratum_points in strata_groups.items():
            stratum_thickness = np.array([
                p.thickness for p in stratum_points if p.thickness is not None
            ])
            strata_stats = {
                'count': len(stratum_points),
                'thickness': {
                    'mean': float(np.mean(stratum_thickness)) if len(stratum_thickness) > 0 else None,
                    'std': float(np.std(stratum_thickness)) if len(stratum_thickness) > 1 else None,
                    'min': float(np.min(stratum_thickness)) if len(stratum_thickness) > 0 else None,
                    'max': float(np.max(stratum_thickness)) if len(stratum_thickness) > 0 else None,
                }
            }
            stats['strata'][stratum] = strata_stats

        if len(thickness_values) > 0:
            stats['overall_thickness'] = {
                'mean': float(np.mean(thickness_values)),
                'std': float(np.std(thickness_values)),
                'min': float(np.min(thickness_values)),
                'max': float(np.max(thickness_values)),
            }

        return stats
