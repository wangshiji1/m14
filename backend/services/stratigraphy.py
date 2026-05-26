import numpy as np
from typing import List, Dict, Optional, Any, Tuple
from collections import defaultdict
import warnings
warnings.filterwarnings('ignore')

from ..models.schemas import SamplingPoint, KrigingConfig, ContourConfig
from ..algorithms.kriging import KrigingInterpolator
from ..algorithms.contour import ContourCalculator
from ..utils.helpers import calculate_point_density


class StratumCalculator:
    def __init__(self, kriging_config: Optional[KrigingConfig] = None,
                 contour_config: Optional[ContourConfig] = None):
        self.kriging_config = kriging_config or KrigingConfig()
        self.contour_config = contour_config or ContourConfig()
        self.kriging_interpolator = KrigingInterpolator(self.kriging_config)
        self.contour_calculator = ContourCalculator(self.contour_config)

    def calculate_thickness(self, points: List[SamplingPoint],
                            strata_names: Optional[List[str]] = None) -> Dict[str, Dict[str, Any]]:
        if not points:
            raise ValueError("No sampling points provided")

        strata_groups = defaultdict(list)
        for point in points:
            stratum = point.stratum or 'default'
            if strata_names is None or stratum in strata_names:
                strata_groups[stratum].append(point)

        valid_strata = {}
        for stratum, stratum_points in strata_groups.items():
            thick_points = [p for p in stratum_points if p.thickness is not None]
            if len(thick_points) >= 3:
                valid_strata[stratum] = {
                    'points': stratum_points,
                    'thickness_points': thick_points,
                    'count': len(stratum_points),
                    'thickness_count': len(thick_points)
                }

        if not valid_strata:
            return {}

        thickness_grids = self.kriging_interpolator.interpolate_thickness(
            points, strata_names
        )

        for stratum, data in valid_strata.items():
            if stratum in thickness_grids:
                thickness_grids[stratum]['point_count'] = data['count']
                thickness_grids[stratum]['thickness_point_count'] = data['thickness_count']
                thickness_grids[stratum]['point_density'] = calculate_point_density(data['points'])

        return thickness_grids

    def calculate_contours(self, thickness_grids: Dict[str, Dict[str, Any]],
                           config: Optional[ContourConfig] = None) -> Dict[str, Dict[str, Any]]:
        cfg = config or self.contour_config
        return self.contour_calculator.calculate_stratum_contours(thickness_grids, cfg)

    def calculate_full_workflow(self, points: List[SamplingPoint],
                                strata_names: Optional[List[str]] = None,
                                calculate_contours: bool = True) -> Dict[str, Any]:
        thickness_grids = self.calculate_thickness(points, strata_names)

        result = {
            'thickness_grids': thickness_grids,
            'contours': {}
        }

        if calculate_contours and thickness_grids:
            result['contours'] = self.calculate_contours(thickness_grids)

        result['statistics'] = self._calculate_statistics(thickness_grids, result['contours'])

        return result

    def _calculate_statistics(self, thickness_grids: Dict[str, Dict[str, Any]],
                              contours: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        stats = {
            'total_strata': len(thickness_grids),
            'strata': {},
            'overall': {}
        }

        all_thickness_values = []

        for stratum, grid_data in thickness_grids.items():
            grid_stats = grid_data.get('statistics', {})
            stratum_stats = {
                'grid_statistics': grid_stats,
                'point_count': grid_data.get('point_count', 0),
                'thickness_point_count': grid_data.get('thickness_point_count', 0),
                'point_density': grid_data.get('point_density', 0),
                'contour_count': len(contours.get(stratum, {}).get('contours', [])),
                'contour_statistics': contours.get(stratum, {}).get('statistics', {})
            }
            stats['strata'][stratum] = stratum_stats

            grid_values = np.array(grid_data.get('grid_values', []))
            valid_values = grid_values[np.isfinite(grid_values)]
            all_thickness_values.extend(valid_values.tolist())

        if all_thickness_values:
            all_values = np.array(all_thickness_values)
            stats['overall'] = {
                'thickness': {
                    'mean': float(np.mean(all_values)),
                    'std': float(np.std(all_values)),
                    'min': float(np.min(all_values)),
                    'max': float(np.max(all_values)),
                    'median': float(np.median(all_values))
                }
            }

        return stats

    def calculate_isopach_map(self, points: List[SamplingPoint],
                              upper_stratum: str, lower_stratum: str,
                              config: Optional[KrigingConfig] = None) -> Dict[str, Any]:
        upper_points = [p for p in points if p.stratum == upper_stratum and p.thickness is not None]
        lower_points = [p for p in points if p.stratum == lower_stratum and p.thickness is not None]

        if len(upper_points) < 3 or len(lower_points) < 3:
            raise ValueError("Both strata need at least 3 points with thickness data")

        kriging = KrigingInterpolator(config or self.kriging_config)

        upper_grid = kriging.interpolate_thickness(upper_points, [upper_stratum])
        lower_grid = kriging.interpolate_thickness(lower_points, [lower_stratum])

        if upper_stratum not in upper_grid or lower_stratum not in lower_grid:
            raise ValueError("Failed to interpolate stratum thickness")

        upper_values = np.array(upper_grid[upper_stratum]['grid_values'])
        lower_values = np.array(lower_grid[lower_stratum]['grid_values'])

        isopach_values = upper_values + lower_values

        isopach_grid = {
            'grid_x': upper_grid[upper_stratum]['grid_x'],
            'grid_y': upper_grid[upper_stratum]['grid_y'],
            'grid_values': isopach_values.tolist(),
            'bounds': upper_grid[upper_stratum]['bounds'],
            'resolution': upper_grid[upper_stratum]['resolution'],
            'statistics': self.kriging_interpolator._calculate_grid_statistics(isopach_values),
            'upper_stratum': upper_stratum,
            'lower_stratum': lower_stratum
        }

        contour_calc = ContourCalculator(self.contour_config)
        grid_x = np.array(isopach_grid['grid_x'])
        grid_y = np.array(isopach_grid['grid_y'])
        contours = contour_calc.calculate_from_grid(grid_x, grid_y, isopach_values)

        return {
            'isopach_grid': isopach_grid,
            'contours': contours,
            'upper_grid': upper_grid[upper_stratum],
            'lower_grid': lower_grid[lower_stratum]
        }
