import numpy as np
from typing import List, Dict, Optional, Any
from collections import defaultdict
import warnings
warnings.filterwarnings('ignore')

from ..models.schemas import SamplingPoint, KrigingConfig, ContourConfig
from ..algorithms.kriging import KrigingInterpolator
from ..algorithms.contour import ContourCalculator
from ..utils.helpers import calculate_point_density


class GeotechCalculator:
    def __init__(self, kriging_config: Optional[KrigingConfig] = None,
                 contour_config: Optional[ContourConfig] = None):
        self.kriging_config = kriging_config or KrigingConfig()
        self.contour_config = contour_config or ContourConfig()
        self.kriging_interpolator = KrigingInterpolator(self.kriging_config)
        self.contour_calculator = ContourCalculator(self.contour_config)

    def calculate_params(self, points: List[SamplingPoint],
                         param_names: Optional[List[str]] = None,
                         strata_names: Optional[List[str]] = None) -> Dict[str, Dict[str, Dict[str, Any]]]:
        if not points:
            raise ValueError("No sampling points provided")

        param_grids = self.kriging_interpolator.interpolate_geotech_params(
            points, param_names, strata_names
        )

        for stratum, params_data in param_grids.items():
            stratum_points = [p for p in points if (p.stratum or 'default') == stratum]
            point_density = calculate_point_density(stratum_points)

            for param, grid_data in params_data.items():
                valid_points = [
                    p for p in stratum_points
                    if p.geotech_params.get(param) is not None
                ]
                grid_data['point_count'] = len(stratum_points)
                grid_data['valid_point_count'] = len(valid_points)
                grid_data['point_density'] = point_density

        return param_grids

    def calculate_contours(self, param_grids: Dict[str, Dict[str, Dict[str, Any]]],
                           config: Optional[ContourConfig] = None) -> Dict[str, Dict[str, Dict[str, Any]]]:
        cfg = config or self.contour_config
        return self.contour_calculator.calculate_geotech_contours(param_grids, cfg)

    def calculate_full_workflow(self, points: List[SamplingPoint],
                                param_names: Optional[List[str]] = None,
                                strata_names: Optional[List[str]] = None,
                                calculate_contours: bool = True) -> Dict[str, Any]:
        param_grids = self.calculate_params(points, param_names, strata_names)

        result = {
            'param_grids': param_grids,
            'contours': {}
        }

        if calculate_contours and param_grids:
            result['contours'] = self.calculate_contours(param_grids)

        result['statistics'] = self._calculate_statistics(param_grids, result['contours'])

        return result

    def _calculate_statistics(self, param_grids: Dict[str, Dict[str, Dict[str, Any]]],
                              contours: Dict[str, Dict[str, Dict[str, Any]]]) -> Dict[str, Any]:
        stats = {
            'total_strata': len(param_grids),
            'total_params': 0,
            'strata': {},
            'overall': {}
        }

        all_param_values = defaultdict(list)

        for stratum, params_data in param_grids.items():
            stats['total_params'] += len(params_data)
            stratum_stats = {
                'params': {},
                'point_count': None,
                'point_density': None
            }

            for param, grid_data in params_data.items():
                grid_stats = grid_data.get('statistics', {})
                param_stats = {
                    'grid_statistics': grid_stats,
                    'point_count': grid_data.get('point_count', 0),
                    'valid_point_count': grid_data.get('valid_point_count', 0),
                    'point_density': grid_data.get('point_density', 0),
                    'contour_count': len(
                        contours.get(stratum, {}).get(param, {}).get('contours', [])
                    ),
                    'contour_statistics': contours.get(stratum, {}).get(param, {}).get('statistics', {})
                }
                stratum_stats['params'][param] = param_stats

                if stratum_stats['point_count'] is None:
                    stratum_stats['point_count'] = grid_data.get('point_count', 0)
                    stratum_stats['point_density'] = grid_data.get('point_density', 0)

                grid_values = np.array(grid_data.get('grid_values', []))
                valid_values = grid_values[np.isfinite(grid_values)]
                all_param_values[param].extend(valid_values.tolist())

            stats['strata'][stratum] = stratum_stats

        stats['overall']['params'] = {}
        for param, values in all_param_values.items():
            if values:
                arr = np.array(values)
                stats['overall']['params'][param] = {
                    'mean': float(np.mean(arr)),
                    'std': float(np.std(arr)),
                    'min': float(np.min(arr)),
                    'max': float(np.max(arr)),
                    'median': float(np.median(arr))
                }

        return stats

    def calculate_soil_classification(self, points: List[SamplingPoint],
                                       classification_rules: Optional[Dict[str, Any]] = None) -> List[SamplingPoint]:
        if classification_rules is None:
            classification_rules = self._default_classification_rules()

        classified_points = []
        for point in points:
            point = self._classify_point(point, classification_rules)
            classified_points.append(point)

        return classified_points

    def _default_classification_rules(self) -> Dict[str, Any]:
        return {
            'uscs': {
                'coarse_grained': {
                    'gravel': {
                        'criteria': {
                            'gravel_content': ('>', 50),
                            'fines_content': ('<', 12)
                        },
                        'subtypes': {
                            'GW': {
                                'criteria': {
                                    'cu': ('>=', 4),
                                    'cc': ('>=', 1, '<=', 3)
                                }
                            },
                            'GP': {
                                'criteria': {
                                    'cu': ('<', 4)
                                }
                            }
                        }
                    },
                    'sand': {
                        'criteria': {
                            'sand_content': ('>', 50),
                            'fines_content': ('<', 12)
                        },
                        'subtypes': {
                            'SW': {
                                'criteria': {
                                    'cu': ('>=', 6),
                                    'cc': ('>=', 1, '<=', 3)
                                }
                            },
                            'SP': {
                                'criteria': {
                                    'cu': ('<', 6)
                                }
                            }
                        }
                    }
                },
                'fine_grained': {
                    'silt': {
                        'criteria': {
                            'fines_content': ('>=', 50),
                            'liquid_limit': ('<', 50)
                        }
                    },
                    'clay': {
                        'criteria': {
                            'fines_content': ('>=', 50),
                            'liquid_limit': ('>=', 50)
                        }
                    }
                }
            }
        }

    def _classify_point(self, point: SamplingPoint,
                        rules: Dict[str, Any]) -> SamplingPoint:
        classification = {}
        params = point.geotech_params

        if 'liquid_limit' in params and 'plastic_limit' in params:
            ll = params['liquid_limit']
            pl = params['plastic_limit']
            pi = ll - pl

            if ll < 50:
                if pi > 7 and pi > 0.73 * (ll - 20):
                    classification['uscs'] = 'CL'
                elif pi < 4 or pi < 0.73 * (ll - 20):
                    classification['uscs'] = 'ML'
                else:
                    classification['uscs'] = 'CL-ML'
            else:
                if pi > 7 and pi > 0.73 * (ll - 20):
                    classification['uscs'] = 'CH'
                elif pi < 4 or pi < 0.73 * (ll - 20):
                    classification['uscs'] = 'MH'
                else:
                    classification['uscs'] = 'CH-MH'

        if classification:
            point.attributes['classification'] = classification

        return point

    def calculate_bearing_capacity(self, points: List[SamplingPoint],
                                   foundation_width: float = 2.0,
                                   foundation_depth: float = 1.5,
                                   water_table: Optional[float] = None) -> List[SamplingPoint]:
        from scipy.constants import g

        for point in points:
            params = point.geotech_params

            cohesion = params.get('cohesion', params.get('粘聚力_kPa', 0))
            friction_angle = params.get('friction_angle', params.get('内摩擦角_°', 0))
            unit_weight = params.get('unit_weight', params.get('重度_kN_m3', 18))

            if water_table is not None and foundation_depth > water_table:
                effective_unit_weight = unit_weight - 10
            else:
                effective_unit_weight = unit_weight

            phi_rad = np.radians(friction_angle)

            Nq = np.exp(np.pi * np.tan(phi_rad)) * np.tan(np.radians(45 + friction_angle / 2)) ** 2
            Nc = (Nq - 1) / np.tan(phi_rad) if friction_angle > 0 else 5.7
            Ngamma = 2 * (Nq + 1) * np.tan(phi_rad)

            sc = 1 + (Nq / Nc) * (foundation_width / foundation_depth) if foundation_depth > 0 else 1
            sq = 1 + (foundation_width / foundation_depth) * np.tan(phi_rad) if foundation_depth > 0 else 1
            sgamma = 1 - 0.4 * (foundation_width / foundation_depth) if foundation_depth > 0 else 1

            if friction_angle == 0:
                sc = 1.3
                sq = 1.0
                sgamma = 1.0

            qult = (cohesion * Nc * sc +
                    effective_unit_weight * foundation_depth * Nq * sq +
                    0.5 * effective_unit_weight * foundation_width * Ngamma * sgamma)

            qallow = qult / 3.0

            point.geotech_params['bearing_capacity_ultimate'] = float(qult)
            point.geotech_params['bearing_capacity_allowable'] = float(qallow)
            point.geotech_params['Nc'] = float(Nc)
            point.geotech_params['Nq'] = float(Nq)
            point.geotech_params['Ngamma'] = float(Ngamma)

        return points

    def calculate_settlement(self, points: List[SamplingPoint],
                             applied_stress: float = 100,
                             layer_thickness: float = 3.0) -> List[SamplingPoint]:
        for point in points:
            params = point.geotech_params

            modulus = params.get('compression_modulus',
                               params.get('压缩模量_MPa',
                                         params.get('modulus', 10)))

            modulus_pa = modulus * 1e6
            stress_pa = applied_stress * 1000

            settlement = (stress_pa * layer_thickness) / modulus_pa
            settlement_mm = settlement * 1000

            point.geotech_params['settlement_mm'] = float(settlement_mm)
            point.geotech_params['applied_stress_kPa'] = float(applied_stress)
            point.geotech_params['layer_thickness_m'] = float(layer_thickness)

        return points
