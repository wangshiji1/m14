import numpy as np
from scipy.spatial.distance import cdist
from typing import List, Dict, Tuple, Optional, Any
from collections import defaultdict
import warnings
warnings.filterwarnings('ignore')

from ..models.schemas import SamplingPoint, KrigingConfig
from ..utils.helpers import create_grid_bounds, generate_grid_coords


class KrigingInterpolator:
    def __init__(self, config: Optional[KrigingConfig] = None):
        self.config = config or KrigingConfig()
        self._fitted_models = {}
        self._variogram_params = {}

    def interpolate_thickness(self, points: List[SamplingPoint],
                              strata_names: Optional[List[str]] = None) -> Dict[str, Dict[str, Any]]:
        results = {}

        strata_groups = defaultdict(list)
        for point in points:
            stratum = point.stratum or 'default'
            if strata_names is None or stratum in strata_names:
                strata_groups[stratum].append(point)

        for stratum, stratum_points in strata_groups.items():
            if len(stratum_points) < 3:
                continue

            coords = np.array([[p.x, p.y] for p in stratum_points])
            values = np.array([p.thickness for p in stratum_points if p.thickness is not None])

            if len(values) < 3:
                continue

            valid_mask = np.array([p.thickness is not None for p in stratum_points])
            coords_valid = coords[valid_mask]
            values_valid = values

            bounds = create_grid_bounds(stratum_points, self.config.buffer_ratio)
            grid_x, grid_y = generate_grid_coords(bounds, self.config.grid_resolution)

            grid_values, grid_std = self._ordinary_kriging(
                coords_valid, values_valid,
                grid_x, grid_y
            )

            results[stratum] = {
                'grid_x': grid_x.tolist(),
                'grid_y': grid_y.tolist(),
                'grid_values': grid_values.tolist(),
                'grid_std': grid_std.tolist(),
                'bounds': list(bounds),
                'resolution': list(self.config.grid_resolution),
                'statistics': self._calculate_grid_statistics(grid_values),
                'variogram': self._variogram_params.get(stratum, {})
            }

        return results

    def interpolate_geotech_params(self, points: List[SamplingPoint],
                                   param_names: Optional[List[str]] = None,
                                   strata_names: Optional[List[str]] = None) -> Dict[str, Dict[str, Dict[str, Any]]]:
        results = {}

        strata_groups = defaultdict(list)
        for point in points:
            stratum = point.stratum or 'default'
            if strata_names is None or stratum in strata_names:
                strata_groups[stratum].append(point)

        for stratum, stratum_points in strata_groups.items():
            if len(stratum_points) < 3:
                continue

            all_params = set()
            for p in stratum_points:
                all_params.update(p.geotech_params.keys())

            if param_names is not None:
                params_to_process = [p for p in param_names if p in all_params]
            else:
                params_to_process = list(all_params)

            if not params_to_process:
                continue

            coords = np.array([[p.x, p.y] for p in stratum_points])
            stratum_result = {}

            for param in params_to_process:
                values = np.array([
                    p.geotech_params.get(param) for p in stratum_points
                    if p.geotech_params.get(param) is not None
                ])

                if len(values) < 3:
                    continue

                valid_mask = np.array([
                    p.geotech_params.get(param) is not None for p in stratum_points
                ])
                coords_valid = coords[valid_mask]
                values_valid = values

                bounds = create_grid_bounds(stratum_points, self.config.buffer_ratio)
                grid_x, grid_y = generate_grid_coords(bounds, self.config.grid_resolution)

                grid_values, grid_std = self._ordinary_kriging(
                    coords_valid, values_valid,
                    grid_x, grid_y,
                    variogram_key=f"{stratum}_{param}"
                )

                stratum_result[param] = {
                    'grid_x': grid_x.tolist(),
                    'grid_y': grid_y.tolist(),
                    'grid_values': grid_values.tolist(),
                    'grid_std': grid_std.tolist(),
                    'bounds': list(bounds),
                    'resolution': list(self.config.grid_resolution),
                    'statistics': self._calculate_grid_statistics(grid_values),
                    'variogram': self._variogram_params.get(f"{stratum}_{param}", {})
                }

            if stratum_result:
                results[stratum] = stratum_result

        return results

    def _ordinary_kriging(self, coords: np.ndarray, values: np.ndarray,
                          grid_x: np.ndarray, grid_y: np.ndarray,
                          variogram_key: Optional[str] = None) -> Tuple[np.ndarray, np.ndarray]:
        n = len(coords)
        if n < 3:
            raise ValueError("At least 3 points are required for kriging interpolation")

        key = variogram_key or 'default'
        self._fit_variogram(coords, values, key)

        dist_matrix = cdist(coords, coords)
        gamma = self._variogram(dist_matrix, key)

        K = np.ones((n + 1, n + 1))
        K[:n, :n] = gamma
        K[n, n] = 0

        reg_param = max(1e-6, np.var(values) * 1e-4)
        if self.config.pseudo_inv:
            try:
                K_reg = K.copy()
                K_reg[:n, :n] += np.eye(n) * reg_param
                K_inv = np.linalg.pinv(K_reg)
            except:
                K += np.eye(n + 1) * reg_param
                K_inv = np.linalg.pinv(K)
        else:
            try:
                K_reg = K.copy()
                K_reg[:n, :n] += np.eye(n) * reg_param
                K_inv = np.linalg.inv(K_reg)
            except:
                K += np.eye(n + 1) * reg_param
                K_inv = np.linalg.inv(K)

        grid_points = np.column_stack([grid_x.ravel(), grid_y.ravel()])
        grid_dist = cdist(grid_points, coords)
        grid_gamma = self._variogram(grid_dist, key)

        m = len(grid_points)
        rhs = np.column_stack([grid_gamma, np.ones(m)])

        weights = rhs @ K_inv[:, :n]
        lagrange = rhs @ K_inv[:, n]

        weight_sum = np.sum(weights, axis=1)
        weight_scale = np.where(np.abs(weight_sum) > 1e-10, 1.0 / weight_sum, 1.0)
        weights = weights * weight_scale[:, np.newaxis]

        max_weight = 2.0 / n
        weights = np.clip(weights, -0.5, max_weight)
        weight_sum = np.sum(weights, axis=1)
        weights = weights / np.where(weight_sum != 0, weight_sum, 1)[:, np.newaxis]

        grid_values = weights @ values

        min_val = np.min(values)
        max_val = np.max(values)
        val_range = max_val - min_val
        extension = val_range * 0.1 if val_range > 0 else 0.1
        grid_values = np.clip(grid_values, min_val - extension, max_val + extension)

        grid_var = np.sum(weights * grid_gamma, axis=1) + lagrange
        grid_var[grid_var < 0] = 0
        grid_std = np.sqrt(grid_var)

        params = self._variogram_params.get(key, {})
        range_val = params.get('range', np.max(dist_matrix) / 3)
        grid_values_2d = grid_values.reshape(grid_x.shape)
        grid_std_2d = grid_std.reshape(grid_x.shape)

        for idx_pt, (x_pt, y_pt) in enumerate(coords):
            dist_to_pt = np.sqrt((grid_x - x_pt) ** 2 + (grid_y - y_pt) ** 2)
            influence_mask = dist_to_pt < (range_val * 0.1)
            if np.any(influence_mask):
                local_std = np.std(values) if len(values) > 1 else 1.0
                weight_local = np.exp(-dist_to_pt[influence_mask] ** 2 / (2 * (range_val * 0.05) ** 2))
                weight_local = weight_local / np.sum(weight_local)
                grid_values_2d[influence_mask] = (
                    weight_local * values[idx_pt] +
                    (1 - weight_local) * grid_values_2d[influence_mask]
                )
                grid_std_2d[influence_mask] = np.minimum(grid_std_2d[influence_mask], local_std * 0.1)

        grid_values = grid_values_2d.ravel()
        grid_std = grid_std_2d.ravel()

        if self.config.exact_values:
            grid_values_2d = grid_values.reshape(grid_x.shape)
            grid_std_2d = grid_std.reshape(grid_x.shape)
            for i, (x, y) in enumerate(coords):
                dx = np.abs(grid_x - x)
                dy = np.abs(grid_y - y)
                idx = np.unravel_index(np.argmin(dx + dy), grid_x.shape)
                grid_values_2d[idx] = values[i]
                grid_std_2d[idx] = 0
            return grid_values_2d, grid_std_2d

        return grid_values.reshape(grid_x.shape), grid_std.reshape(grid_x.shape)

    def _fit_variogram(self, coords: np.ndarray, values: np.ndarray, key: str):
        dist_matrix = cdist(coords, coords)
        gamma_matrix = 0.5 * (values[:, None] - values[None, :]) ** 2

        max_dist = np.max(dist_matrix)
        nlags = min(self.config.nlags, len(coords) // 2)
        lag_edges = np.linspace(0, max_dist, nlags + 1)

        lag_centers = []
        lag_gammas = []

        for i in range(nlags):
            mask = (dist_matrix > lag_edges[i]) & (dist_matrix <= lag_edges[i + 1])
            if np.any(mask):
                lag_centers.append((lag_edges[i] + lag_edges[i + 1]) / 2)
                lag_gammas.append(np.mean(gamma_matrix[mask]))

        lag_centers = np.array(lag_centers)
        lag_gammas = np.array(lag_gammas)

        if len(lag_centers) < 3:
            sill = np.var(values)
            range_val = max_dist / 3
            nugget = 0
        else:
            sill = np.mean(lag_gammas[-3:]) if len(lag_gammas) >= 3 else np.var(values)
            range_val = lag_centers[np.argmin(np.abs(lag_gammas - 0.95 * sill))] if np.any(lag_gammas >= 0.95 * sill) else lag_centers[-1]
            nugget = lag_gammas[0] if len(lag_gammas) > 0 else 0

        self._variogram_params[key] = {
            'model': self.config.variogram_model,
            'nugget': float(nugget),
            'sill': float(sill),
            'range': float(range_val),
            'lags': lag_centers.tolist(),
            'empirical': lag_gammas.tolist()
        }

    def _variogram(self, h: np.ndarray, key: str) -> np.ndarray:
        params = self._variogram_params.get(key, {})
        nugget = params.get('nugget', 0)
        sill = params.get('sill', 1)
        range_val = params.get('range', 1)
        model = params.get('model', self.config.variogram_model)

        h = np.asarray(h, dtype=np.float64)
        h_normalized = h / range_val if range_val > 0 else h

        if model == 'spherical':
            gamma = np.where(
                h <= range_val,
                nugget + (sill - nugget) * (1.5 * h_normalized - 0.5 * h_normalized ** 3),
                sill
            )
        elif model == 'exponential':
            gamma = nugget + (sill - nugget) * (1 - np.exp(-3 * h_normalized))
        elif model == 'gaussian':
            gamma = nugget + (sill - nugget) * (1 - np.exp(-3 * h_normalized ** 2))
        elif model == 'linear':
            gamma = np.where(
                h <= range_val,
                nugget + (sill - nugget) * h_normalized,
                sill
            )
        elif model == 'power':
            gamma = nugget + (sill - nugget) * h_normalized ** 2
        else:
            gamma = np.where(
                h <= range_val,
                nugget + (sill - nugget) * (1.5 * h_normalized - 0.5 * h_normalized ** 3),
                sill
            )

        return gamma

    def _calculate_grid_statistics(self, grid_values: np.ndarray) -> Dict[str, float]:
        valid_values = grid_values[np.isfinite(grid_values)]
        return {
            'mean': float(np.mean(valid_values)),
            'std': float(np.std(valid_values)),
            'min': float(np.min(valid_values)),
            'max': float(np.max(valid_values)),
            'median': float(np.median(valid_values)),
            'q25': float(np.percentile(valid_values, 25)),
            'q75': float(np.percentile(valid_values, 75))
        }

    def cross_validate(self, coords: np.ndarray, values: np.ndarray,
                       n_folds: int = 5) -> Dict[str, float]:
        from sklearn.model_selection import KFold

        kf = KFold(n_splits=n_folds, shuffle=True, random_state=42)
        errors = []
        actuals = []
        predictions = []

        for train_idx, test_idx in kf.split(coords):
            train_coords, test_coords = coords[train_idx], coords[test_idx]
            train_values, test_values = values[train_idx], values[test_idx]

            bounds = (
                np.min(train_coords[:, 0]),
                np.max(train_coords[:, 0]),
                np.min(train_coords[:, 1]),
                np.max(train_coords[:, 1])
            )
            test_x = test_coords[:, 0].reshape(-1, 1)
            test_y = test_coords[:, 1].reshape(1, -1)
            grid_x, grid_y = np.meshgrid(test_coords[:, 0], test_coords[:, 1])

            pred, _ = self._ordinary_kriging(
                train_coords, train_values,
                test_coords[:, 0:1], test_coords[:, 1:2].T,
                variogram_key='cv'
            )

            predictions.extend(pred.flatten())
            actuals.extend(test_values)
            errors.extend(test_values - pred.flatten())

        errors = np.array(errors)
        actuals = np.array(actuals)
        predictions = np.array(predictions)

        return {
            'mae': float(np.mean(np.abs(errors))),
            'rmse': float(np.sqrt(np.mean(errors ** 2))),
            'r2': float(1 - np.sum(errors ** 2) / np.sum((actuals - np.mean(actuals)) ** 2)),
            'me': float(np.mean(errors))
        }
