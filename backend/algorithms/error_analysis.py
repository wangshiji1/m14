#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
计算结果误差分析模块
提供交叉验证、克里金方差、置信区间计算
"""
import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from scipy import stats
from scipy.spatial.distance import cdist

from backend.models.schemas import (
    ErrorAnalysisConfig,
    ErrorAnalysisResult,
    ErrorStatistics,
    PointError,
    SamplingPoint,
    KrigingConfig,
)
from backend.algorithms.kriging import KrigingInterpolator


class ErrorAnalyzer:
    """误差分析器"""

    def __init__(self, config: Optional[ErrorAnalysisConfig] = None):
        self.config = config or ErrorAnalysisConfig()
        self._kriging = KrigingInterpolator()

    def analyze(
        self,
        points: List[SamplingPoint],
        kriging_config: KrigingConfig,
        stratum_thickness_grids: Dict[str, Dict[str, Any]],
        task_id: str = 'error_analysis_task',
    ) -> ErrorAnalysisResult:
        strata_points = self._group_points_by_stratum(points)

        per_stratum_stats = {}
        per_point_errors = []
        cross_val_results = []

        for stratum, stratum_pts in strata_points.items():
            if len(stratum_pts) < 3:
                continue

            point_errors, stats_result = self._analyze_stratum(
                stratum_pts,
                kriging_config,
                stratum,
            )

            per_stratum_stats[stratum] = stats_result
            per_point_errors.extend(point_errors)

            if self.config.enable_cross_validation and len(stratum_pts) >= 5:
                cv_results = self._cross_leave_one_out(stratum_pts, kriging_config)
                per_stratum_stats[stratum].cross_validation_results = cv_results
                cross_val_results.extend(cv_results)

        overall_stats = self._calculate_overall_stats(per_point_errors)

        uncertainty_grid = None
        if self.config.enable_uncertainty_grid:
            uncertainty_grid = self._calculate_uncertainty_grid(
                points,
                stratum_thickness_grids,
            )

        return ErrorAnalysisResult(
            task_id=task_id,
            config=self.config,
            overall_statistics=overall_stats,
            per_stratum_statistics=per_stratum_stats,
            per_point_errors=per_point_errors,
            uncertainty_grid=uncertainty_grid,
        )

    def _group_points_by_stratum(self, points: List[SamplingPoint]) -> Dict[str, List[SamplingPoint]]:
        strata_points = {}
        for point in points:
            if point.stratum and point.thickness is not None:
                if point.stratum not in strata_points:
                    strata_points[point.stratum] = []
                strata_points[point.stratum].append(point)
        return strata_points

    def _analyze_stratum(
        self,
        points: List[SamplingPoint],
        kriging_config: KrigingConfig,
        stratum_name: str,
    ) -> Tuple[List[PointError], ErrorStatistics]:
        coords = np.array([[p.x, p.y] for p in points])
        values = np.array([p.thickness for p in points])

        point_errors = []
        estimated_values = []
        actual_values = []

        for i, point in enumerate(points):
            if self.config.enable_kringing_variance:
                variance, est_value = self._estimate_with_variance(
                    coords[i], coords, values, kriging_config
                )
            else:
                est_value = values[i]
                variance = None

            abs_error = abs(est_value - values[i]) if variance is not None else None
            rel_error = abs_error / abs(values[i]) if abs_error is not None and values[i] != 0 else None

            z_score = stats.norm.ppf((1 + self.config.confidence_level) / 2)
            conf_lower = est_value - z_score * np.sqrt(variance) if variance is not None else None
            conf_upper = est_value + z_score * np.sqrt(variance) if variance is not None else None

            pe = PointError(
                point_id=point.id,
                estimated_value=float(est_value),
                actual_value=float(values[i]),
                absolute_error=float(abs_error) if abs_error is not None else None,
                relative_error=float(rel_error) if rel_error is not None else None,
                kriging_variance=float(variance) if variance is not None else None,
                confidence_lower=float(conf_lower) if conf_lower is not None else None,
                confidence_upper=float(conf_upper) if conf_upper is not None else None,
                confidence_level=self.config.confidence_level,
            )
            point_errors.append(pe)

            if abs_error is not None:
                estimated_values.append(est_value)
                actual_values.append(values[i])

        if len(estimated_values) == 0:
            estimated_values = values.tolist()
            actual_values = values.tolist()

        est = np.array(estimated_values)
        act = np.array(actual_values)

        mae = float(np.mean(np.abs(est - act)))
        rmse = float(np.sqrt(np.mean((est - act) ** 2)))
        mre = float(np.mean(np.abs((est - act) / np.where(act != 0, act, 1))))

        ss_res = np.sum((act - est) ** 2)
        ss_tot = np.sum((act - np.mean(act)) ** 2)
        r_squared = float(1 - ss_res / ss_tot) if ss_tot > 0 else None

        stats_result = ErrorStatistics(
            mean_absolute_error=mae,
            root_mean_squared_error=rmse,
            mean_relative_error=mre,
            r_squared=r_squared,
        )

        return point_errors, stats_result

    def _estimate_with_variance(
        self,
        target: np.ndarray,
        coords: np.ndarray,
        values: np.ndarray,
        config: KrigingConfig,
    ) -> Tuple[float, float]:
        n = len(coords)
        if n < 2:
            return 0.0, float(np.mean(values))

        distances = cdist(coords, coords)
        target_distances = cdist(target.reshape(1, -1), coords)[0]

        K = self._variogram(distances, config.variogram_model)
        k = self._variogram(target_distances, config.variogram_model)

        reg_param = max(1e-6, np.var(values) * 1e-4)
        K_reg = K + np.eye(n) * reg_param

        K_inv = np.linalg.pinv(K_reg)

        weights = K_inv @ k
        weights = weights / np.sum(weights) if np.sum(weights) != 0 else weights

        estimate = float(weights @ values)

        variance = float(k @ K_inv @ k - k @ weights)
        variance = max(variance, 0.0)

        return variance, estimate

    def _variogram(self, h: np.ndarray, model: str = 'spherical') -> np.ndarray:
        if model == 'spherical':
            a = np.max(h) * 0.8 if np.max(h) > 0 else 1.0
            c = np.var(h) if np.var(h) > 0 else 1.0
            return c * (1.5 * (h / a) - 0.5 * (h / a) ** 3) * (h <= a) + c * (h > a)
        elif model == 'exponential':
            a = np.max(h) * 0.5 if np.max(h) > 0 else 1.0
            c = np.var(h) if np.var(h) > 0 else 1.0
            return c * (1 - np.exp(-h / a))
        else:
            a = np.max(h) * 0.5 if np.max(h) > 0 else 1.0
            c = np.var(h) if np.var(h) > 0 else 1.0
            return c * (1 - np.exp(-(h / a) ** 2))

    def _cross_leave_one_out(
        self,
        points: List[SamplingPoint],
        config: KrigingConfig,
    ) -> List[PointError]:
        results = []

        for i, test_point in enumerate(points):
            train_points = [p for j, p in enumerate(points) if j != i]

            if len(train_points) < 2:
                continue

            train_coords = np.array([[p.x, p.y] for p in train_points])
            train_values = np.array([p.thickness for p in train_points])

            variance, estimate = self._estimate_with_variance(
                np.array([test_point.x, test_point.y]),
                train_coords,
                train_values,
                config,
            )

            actual = test_point.thickness
            abs_error = abs(estimate - actual)
            rel_error = abs_error / abs(actual) if actual != 0 else None

            z_score = stats.norm.ppf((1 + self.config.confidence_level) / 2)
            conf_lower = estimate - z_score * np.sqrt(variance)
            conf_upper = estimate + z_score * np.sqrt(variance)

            results.append(PointError(
                point_id=test_point.id,
                estimated_value=float(estimate),
                actual_value=float(actual),
                absolute_error=float(abs_error),
                relative_error=float(rel_error) if rel_error is not None else None,
                kriging_variance=float(variance),
                confidence_lower=float(conf_lower),
                confidence_upper=float(conf_upper),
                confidence_level=self.config.confidence_level,
            ))

        return results

    def _calculate_overall_stats(self, point_errors: List[PointError]) -> ErrorStatistics:
        abs_errors = [pe.absolute_error for pe in point_errors if pe.absolute_error is not None]
        rel_errors = [pe.relative_error for pe in point_errors if pe.relative_error is not None]

        if not abs_errors:
            return ErrorStatistics(
                mean_absolute_error=0.0,
                root_mean_squared_error=0.0,
                mean_relative_error=0.0,
                r_squared=None,
            )

        mae = float(np.mean(abs_errors))
        rmse = float(np.sqrt(np.mean(np.array(abs_errors) ** 2)))
        mre = float(np.mean(rel_errors)) if rel_errors else 0.0

        estimated = np.array([pe.estimated_value for pe in point_errors if pe.actual_value is not None])
        actual = np.array([pe.actual_value for pe in point_errors if pe.actual_value is not None])

        r_squared = None
        if len(estimated) >= 2:
            ss_res = np.sum((actual - estimated) ** 2)
            ss_tot = np.sum((actual - np.mean(actual)) ** 2)
            r_squared = float(1 - ss_res / ss_tot) if ss_tot > 0 else None

        return ErrorStatistics(
            mean_absolute_error=mae,
            root_mean_squared_error=rmse,
            mean_relative_error=mre,
            r_squared=r_squared,
        )

    def _calculate_uncertainty_grid(
        self,
        points: List[SamplingPoint],
        thickness_grids: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not thickness_grids:
            return {}

        sample_coords = np.array([[p.x, p.y] for p in points])

        uncertainty = {}

        for stratum, grid_data in thickness_grids.items():
            grid_x = np.array(grid_data['grid_x'])
            grid_y = np.array(grid_data['grid_y'])

            if grid_x.ndim == 2:
                x_coords = grid_x[0, :]
                y_coords = grid_y[:, 0]
            else:
                x_coords = grid_x
                y_coords = grid_y

            x_coords = np.sort(np.unique(x_coords))
            y_coords = np.sort(np.unique(y_coords))

            nx = len(x_coords)
            ny = len(y_coords)

            max_grid_points = 10000
            if nx * ny > max_grid_points:
                scale_factor = int(np.ceil(np.sqrt(nx * ny / max_grid_points)))
                step_x = max(1, scale_factor)
                step_y = max(1, scale_factor)
                x_coords = x_coords[::step_x]
                y_coords = y_coords[::step_y]
                nx = len(x_coords)
                ny = len(y_coords)

            X, Y = np.meshgrid(x_coords, y_coords, indexing='ij')
            grid_points = np.column_stack([X.ravel(), Y.ravel()])

            max_points = 10000
            if len(grid_points) > max_points:
                indices = np.linspace(0, len(grid_points) - 1, max_points, dtype=int)
                grid_points = grid_points[indices]
                nx = int(np.sqrt(max_points))
                ny = int(np.sqrt(max_points))

            distances = cdist(grid_points, sample_coords)

            min_distances = np.min(distances, axis=1)
            density = 1.0 / (min_distances + 1e-6)
            density = density / np.max(density) if np.max(density) > 0 else density

            uncertainty[stratum] = {
                'x_coords': x_coords.tolist(),
                'y_coords': y_coords.tolist(),
                'uncertainty': (1.0 - density).reshape(nx, ny).tolist(),
                'min_distance': min_distances.reshape(nx, ny).tolist(),
            }

        return uncertainty
