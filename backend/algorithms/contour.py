import numpy as np
from scipy.ndimage import gaussian_filter
from typing import List, Dict, Tuple, Optional, Any
import warnings
warnings.filterwarnings('ignore')

try:
    from shapely.geometry import LineString, Polygon, MultiLineString, MultiPolygon
    from shapely.ops import linemerge, unary_union
    HAS_SHAPELY = True
except ImportError:
    HAS_SHAPELY = False
    LineString = None
    Polygon = None

from ..models.schemas import ContourConfig


class ContourCalculator:
    def __init__(self, config: Optional[ContourConfig] = None):
        self.config = config or ContourConfig()

    def calculate_from_grid(self, grid_x: np.ndarray, grid_y: np.ndarray,
                            grid_values: np.ndarray,
                            config: Optional[ContourConfig] = None) -> Dict[str, Any]:
        cfg = config or self.config

        if cfg.smoothing > 0:
            grid_values = gaussian_filter(grid_values, sigma=cfg.smoothing)

        levels = self._determine_levels(grid_values, cfg)

        contour_data = {
            'levels': levels.tolist(),
            'contours': []
        }

        for level in levels:
            contours = self._marching_squares(grid_x, grid_y, grid_values, level)
            for contour_points in contours:
                if len(contour_points) >= cfg.min_points_per_segment:
                    contour_coords = contour_points.tolist()
                    is_closed = False

                    if cfg.close_contours:
                        contour_coords = self._close_contour(
                            contour_coords, grid_x, grid_y, grid_values, level
                        )
                        is_closed = (
                            len(contour_coords) >= 3 and
                            np.allclose(contour_coords[0], contour_coords[-1], atol=1e-6)
                        )

                    length = 0.0
                    for i in range(len(contour_coords) - 1):
                        dx = contour_coords[i + 1][0] - contour_coords[i][0]
                        dy = contour_coords[i + 1][1] - contour_coords[i][1]
                        length += np.sqrt(dx * dx + dy * dy)

                    contour_data['contours'].append({
                        'level': float(level),
                        'coordinates': contour_coords,
                        'length': float(length),
                        'is_closed': is_closed,
                        'num_points': len(contour_coords)
                    })

        contour_data['statistics'] = self._calculate_contour_statistics(
            contour_data['contours'], grid_values
        )

        return contour_data

    def calculate_stratum_contours(self, thickness_grids: Dict[str, Dict[str, Any]],
                                   config: Optional[ContourConfig] = None) -> Dict[str, Dict[str, Any]]:
        results = {}

        for stratum, grid_data in thickness_grids.items():
            grid_x = np.array(grid_data['grid_x'])
            grid_y = np.array(grid_data['grid_y'])
            grid_values = np.array(grid_data['grid_values'])

            contour_data = self.calculate_from_grid(
                grid_x, grid_y, grid_values, config
            )
            results[stratum] = contour_data

        return results

    def calculate_geotech_contours(self, geotech_grids: Dict[str, Dict[str, Dict[str, Any]]],
                                   config: Optional[ContourConfig] = None) -> Dict[str, Dict[str, Dict[str, Any]]]:
        results = {}

        for stratum, params_data in geotech_grids.items():
            stratum_results = {}
            for param, grid_data in params_data.items():
                grid_x = np.array(grid_data['grid_x'])
                grid_y = np.array(grid_data['grid_y'])
                grid_values = np.array(grid_data['grid_values'])

                contour_data = self.calculate_from_grid(
                    grid_x, grid_y, grid_values, config
                )
                stratum_results[param] = contour_data
            results[stratum] = stratum_results

        return results

    def _determine_levels(self, grid_values: np.ndarray,
                          config: ContourConfig) -> np.ndarray:
        if config.levels is not None and len(config.levels) > 0:
            return np.array(sorted(config.levels))

        valid_values = grid_values[np.isfinite(grid_values)]
        vmin = np.min(valid_values)
        vmax = np.max(valid_values)

        n_levels = config.n_levels + 1
        levels = np.linspace(vmin, vmax, n_levels)

        return levels

    def _marching_squares(self, grid_x: np.ndarray, grid_y: np.ndarray,
                          grid_values: np.ndarray, level: float) -> List[np.ndarray]:
        ny, nx = grid_values.shape
        contours = []

        dx = grid_x[0, 1] - grid_x[0, 0] if nx > 1 else 1.0
        dy = grid_y[1, 0] - grid_y[0, 0] if ny > 1 else 1.0

        edge_table = {
            0b0000: [],
            0b0001: [[0, 3]],
            0b0010: [[1, 2]],
            0b0011: [[0, 1]],
            0b0100: [[2, 3]],
            0b0101: [[0, 2], [1, 3]],
            0b0110: [[1, 3]],
            0b0111: [[0, 3]],
            0b1000: [[0, 3]],
            0b1001: [[1, 3]],
            0b1010: [[0, 1], [2, 3]],
            0b1011: [[2, 3]],
            0b1100: [[0, 1]],
            0b1101: [[1, 2]],
            0b1110: [[0, 3]],
            0b1111: []
        }

        for j in range(ny - 1):
            for i in range(nx - 1):
                v0 = grid_values[j, i]
                v1 = grid_values[j, i + 1]
                v2 = grid_values[j + 1, i + 1]
                v3 = grid_values[j + 1, i]

                if not (np.isfinite(v0) and np.isfinite(v1) and
                        np.isfinite(v2) and np.isfinite(v3)):
                    continue

                idx = 0
                if v0 >= level: idx |= 0b1000
                if v1 >= level: idx |= 0b0100
                if v2 >= level: idx |= 0b0010
                if v3 >= level: idx |= 0b0001

                edges = edge_table.get(idx, [])

                for edge_pair in edges:
                    points = []
                    x, y = 0.0, 0.0
                    for edge in edge_pair:
                        if edge == 0:
                            t = (level - v0) / (v1 - v0) if v1 != v0 else 0.5
                            x = grid_x[j, i] + t * dx
                            y = grid_y[j, i]
                        elif edge == 1:
                            t = (level - v1) / (v2 - v1) if v2 != v1 else 0.5
                            x = grid_x[j, i + 1]
                            y = grid_y[j, i] + t * dy
                        elif edge == 2:
                            t = (level - v3) / (v2 - v3) if v2 != v3 else 0.5
                            x = grid_x[j + 1, i] + t * dx
                            y = grid_y[j + 1, i]
                        elif edge == 3:
                            t = (level - v0) / (v3 - v0) if v3 != v0 else 0.5
                            x = grid_x[j, i]
                            y = grid_y[j, i] + t * dy
                        points.append([x, y])

                    if len(points) == 2:
                        contours.append(np.array(points))

        if len(contours) > 1:
            contours = self._join_segments(contours)

        return contours

    def _join_segments(self, segments: List[np.ndarray],
                       tolerance: float = 1e-6) -> List[np.ndarray]:
        if len(segments) <= 1:
            return segments

        if HAS_SHAPELY and LineString is not None:
            lines = [LineString(seg) for seg in segments if len(seg) >= 2]
            if not lines:
                return segments

            try:
                merged = linemerge(lines)
                if isinstance(merged, LineString):
                    result = [np.array(merged.coords)]
                elif isinstance(merged, MultiLineString):
                    result = [np.array(line.coords) for line in merged.geoms]
                else:
                    result = segments
                return result
            except:
                pass

        return self._simple_join_segments(segments, tolerance)

    def _simple_join_segments(self, segments: List[np.ndarray],
                              tolerance: float = 1e-6) -> List[np.ndarray]:
        if len(segments) <= 1:
            return segments

        segments = [seg for seg in segments if len(seg) >= 2]
        if not segments:
            return segments

        used = [False] * len(segments)
        result = []

        for i, seg in enumerate(segments):
            if used[i]:
                continue
            used[i] = True
            current = list(seg)
            changed = True

            while changed:
                changed = False
                for j, other in enumerate(segments):
                    if used[j]:
                        continue
                    if np.allclose(current[-1], other[0], atol=tolerance):
                        current.extend(other[1:])
                        used[j] = True
                        changed = True
                    elif np.allclose(current[-1], other[-1], atol=tolerance):
                        current.extend(reversed(other[:-1]))
                        used[j] = True
                        changed = True
                    elif np.allclose(current[0], other[-1], atol=tolerance):
                        current = list(reversed(other[:-1])) + current
                        used[j] = True
                        changed = True
                    elif np.allclose(current[0], other[0], atol=tolerance):
                        current = list(reversed(other[1:])) + current
                        used[j] = True
                        changed = True

            result.append(np.array(current))

        return result

    def _close_contour(self, coords_list: List[List[float]], grid_x: np.ndarray,
                       grid_y: np.ndarray, grid_values: np.ndarray,
                       level: float) -> List[List[float]]:
        coords = coords_list
        if len(coords) < 3:
            return coords

        first = coords[0]
        last = coords[-1]

        x_min, x_max = grid_x.min(), grid_x.max()
        y_min, y_max = grid_y.min(), grid_y.max()

        first_on_edge = (
            abs(first[0] - x_min) < 1e-6 or abs(first[0] - x_max) < 1e-6 or
            abs(first[1] - y_min) < 1e-6 or abs(first[1] - y_max) < 1e-6
        )
        last_on_edge = (
            abs(last[0] - x_min) < 1e-6 or abs(last[0] - x_max) < 1e-6 or
            abs(last[1] - y_min) < 1e-6 or abs(last[1] - y_max) < 1e-6
        )

        if first_on_edge and last_on_edge:
            edge_points = [first]

            current = first
            target = last

            if abs(current[1] - y_min) < 1e-6 and abs(target[1] - y_min) < 1e-6:
                if current[0] < target[0]:
                    edge_points.append([x_max, y_min])
                    edge_points.append([x_max, y_max])
                    edge_points.append([x_min, y_max])
                    edge_points.append([x_min, y_min])
                edge_points.append(target)
            elif abs(current[1] - y_max) < 1e-6 and abs(target[1] - y_max) < 1e-6:
                if current[0] > target[0]:
                    edge_points.append([x_min, y_max])
                    edge_points.append([x_min, y_min])
                    edge_points.append([x_max, y_min])
                    edge_points.append([x_max, y_max])
                edge_points.append(target)
            elif abs(current[0] - x_min) < 1e-6 and abs(target[0] - x_min) < 1e-6:
                if current[1] > target[1]:
                    edge_points.append([x_min, y_min])
                    edge_points.append([x_max, y_min])
                    edge_points.append([x_max, y_max])
                    edge_points.append([x_min, y_max])
                edge_points.append(target)
            elif abs(current[0] - x_max) < 1e-6 and abs(target[0] - x_max) < 1e-6:
                if current[1] < target[1]:
                    edge_points.append([x_max, y_max])
                    edge_points.append([x_min, y_max])
                    edge_points.append([x_min, y_min])
                    edge_points.append([x_max, y_min])
                edge_points.append(target)
            else:
                edge_points = self._trace_boundary(
                    current, target, x_min, x_max, y_min, y_max
                )
                edge_points.insert(0, current)
                edge_points.append(target)

            full_coords = list(coords) + edge_points[1:]
            return full_coords

        return coords

    def _trace_boundary(self, start, end, x_min, x_max, y_min, y_max) -> List[List[float]]:
        points = []

        corners = [
            [x_min, y_min],
            [x_max, y_min],
            [x_max, y_max],
            [x_min, y_max]
        ]

        def get_edge(point):
            if abs(point[0] - x_min) < 1e-6:
                return 'left'
            elif abs(point[0] - x_max) < 1e-6:
                return 'right'
            elif abs(point[1] - y_min) < 1e-6:
                return 'bottom'
            elif abs(point[1] - y_max) < 1e-6:
                return 'top'
            return 'none'

        start_edge = get_edge(start)
        end_edge = get_edge(end)

        edge_order = ['bottom', 'right', 'top', 'left']
        start_idx = edge_order.index(start_edge)
        end_idx = edge_order.index(end_edge)

        current_idx = start_idx
        while current_idx != end_idx:
            next_idx = (current_idx + 1) % 4
            corner = corners[next_idx]
            points.append(corner)
            current_idx = next_idx

        return points

    def _calculate_contour_statistics(self, contours: List[Dict[str, Any]],
                                      grid_values: np.ndarray) -> Dict[str, Any]:
        valid_values = grid_values[np.isfinite(grid_values)]

        level_stats = {}
        for contour in contours:
            level = contour['level']
            if level not in level_stats:
                level_stats[level] = {
                    'count': 0,
                    'total_length': 0.0,
                    'segments': []
                }
            level_stats[level]['count'] += 1
            level_stats[level]['total_length'] += contour['length']
            level_stats[level]['segments'].append(contour['length'])

        statistics = {
            'num_levels': len(level_stats),
            'total_contours': len(contours),
            'total_length': sum(c['length'] for c in contours),
            'level_statistics': level_stats,
            'grid_statistics': {
                'mean': float(np.mean(valid_values)),
                'std': float(np.std(valid_values)),
                'min': float(np.min(valid_values)),
                'max': float(np.max(valid_values))
            }
        }

        return statistics

    def contours_to_geojson(self, contour_data: Dict[str, Any],
                            stratum: str, value_type: str = 'thickness') -> Dict[str, Any]:
        features = []

        for contour in contour_data.get('contours', []):
            coords = contour['coordinates']
            if len(coords) < 2:
                continue

            geometry_type = 'Polygon' if contour['is_closed'] else 'LineString'
            geometry_coords = [coords] if geometry_type == 'Polygon' else coords

            feature = {
                'type': 'Feature',
                'geometry': {
                    'type': geometry_type,
                    'coordinates': geometry_coords
                },
                'properties': {
                    'stratum': stratum,
                    'value_type': value_type,
                    'level': contour['level'],
                    'length': contour['length'],
                    'is_closed': contour['is_closed'],
                    'num_points': contour['num_points']
                }
            }
            features.append(feature)

        return {
            'type': 'FeatureCollection',
            'features': features
        }

    def fill_contours(self, contour_data: Dict[str, Any]) -> Dict[str, Any]:
        levels = sorted(contour_data.get('levels', []))
        contours_by_level = {}

        for contour in contour_data.get('contours', []):
            level = contour['level']
            if level not in contours_by_level:
                contours_by_level[level] = []
            contours_by_level[level].append(contour)

        filled_polygons = []

        for i in range(len(levels) - 1):
            lower_level = levels[i]
            upper_level = levels[i + 1]

            lower_contours = contours_by_level.get(lower_level, [])
            upper_contours = contours_by_level.get(upper_level, [])

            for lower_contour in lower_contours:
                if not lower_contour['is_closed']:
                    continue

                lower_poly = Polygon(lower_contour['coordinates'])
                min_upper = None

                for upper_contour in upper_contours:
                    if not upper_contour['is_closed']:
                        continue

                    upper_poly = Polygon(upper_contour['coordinates'])

                    if upper_poly.within(lower_poly):
                        if min_upper is None or upper_poly.area < min_upper['poly'].area:
                            min_upper = {'poly': upper_poly, 'contour': upper_contour}

                if min_upper:
                    shell = list(lower_contour['coordinates'])
                    holes = [list(min_upper['contour']['coordinates'])]
                    try:
                        filled_poly = Polygon(shell, holes)
                        filled_polygons.append({
                            'min_level': lower_level,
                            'max_level': upper_level,
                            'coordinates': [
                                list(filled_poly.exterior.coords),
                                [list(h.coords) for h in filled_poly.interiors]
                            ],
                            'area': float(filled_poly.area)
                        })
                    except:
                        pass
                else:
                    try:
                        filled_poly = Polygon(lower_contour['coordinates'])
                        filled_polygons.append({
                            'min_level': lower_level,
                            'max_level': upper_level,
                            'coordinates': [list(filled_poly.exterior.coords)],
                            'area': float(filled_poly.area)
                        })
                    except:
                        pass

        return {
            'levels': levels,
            'filled_polygons': filled_polygons,
            'statistics': {
                'num_polygons': len(filled_polygons),
                'total_area': float(sum(p['area'] for p in filled_polygons))
            }
        }
