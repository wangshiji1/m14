import uuid
import datetime
import os
import numpy as np
from collections import OrderedDict
from typing import List, Dict, Any, Tuple, Optional
from ..models.schemas import SamplingPoint


def generate_task_id() -> str:
    return f"task_{uuid.uuid4().hex[:16]}"


def get_current_timestamp() -> str:
    return datetime.datetime.now().isoformat()


def ensure_directory(path: str) -> str:
    abs_path = os.path.abspath(path)
    os.makedirs(abs_path, exist_ok=True)
    return abs_path


def calculate_point_density(points: List[SamplingPoint]) -> float:
    if len(points) < 2:
        return 0.0
    coords = np.array([[p.x, p.y] for p in points])
    x_range = np.max(coords[:, 0]) - np.min(coords[:, 0])
    y_range = np.max(coords[:, 1]) - np.min(coords[:, 1])
    area = x_range * y_range
    if area <= 0:
        return 0.0
    return len(points) / area


def create_grid_bounds(points: List[SamplingPoint],
                       buffer_ratio: float = 0.1) -> Tuple[float, float, float, float]:
    coords = np.array([[p.x, p.y] for p in points])
    x_min, y_min = np.min(coords, axis=0)
    x_max, y_max = np.max(coords, axis=0)
    x_buffer = (x_max - x_min) * buffer_ratio
    y_buffer = (y_max - y_min) * buffer_ratio
    return (
        x_min - x_buffer,
        x_max + x_buffer,
        y_min - y_buffer,
        y_max + y_buffer
    )


def generate_grid_coords(bounds: Tuple[float, float, float, float],
                         resolution: Tuple[int, int]) -> Tuple[np.ndarray, np.ndarray]:
    x_min, x_max, y_min, y_max = bounds
    nx, ny = resolution
    x = np.linspace(x_min, x_max, nx)
    y = np.linspace(y_min, y_max, ny)
    xx, yy = np.meshgrid(x, y)
    return xx, yy


def validate_coordinates(x: float, y: float,
                         x_range: Optional[Tuple[float, float]] = None,
                         y_range: Optional[Tuple[float, float]] = None) -> bool:
    if not (np.isfinite(x) and np.isfinite(y)):
        return False
    if x_range is not None:
        if not (x_range[0] <= x <= x_range[1]):
            return False
    if y_range is not None:
        if not (y_range[0] <= y <= y_range[1]):
            return False
    return True


def haversine_distance(lon1: float, lat1: float,
                       lon2: float, lat2: float) -> float:
    R = 6371.0
    lon1_rad = np.radians(lon1)
    lat1_rad = np.radians(lat1)
    lon2_rad = np.radians(lon2)
    lat2_rad = np.radians(lat2)
    dlon = lon2_rad - lon1_rad
    dlat = lat2_rad - lat1_rad
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1_rad) * np.cos(lat2_rad) * np.sin(dlon / 2) ** 2
    c = 2 * np.arcsin(np.sqrt(a))
    return R * c


def points_to_geojson(points: List[SamplingPoint],
                      properties: Optional[List[str]] = None) -> Dict[str, Any]:
    features = []
    for point in points:
        props = OrderedDict()
        props['id'] = point.id
        props['stratum'] = point.stratum
        props['thickness'] = point.thickness
        if point.geotech_params:
            for key in sorted(point.geotech_params.keys()):
                props[key] = point.geotech_params[key]
        if point.attributes:
            for key in sorted(point.attributes.keys()):
                props[key] = point.attributes[key]
        if properties:
            props = OrderedDict([(k, v) for k, v in props.items() if k in properties])
        coords = [point.x, point.y]
        if point.z is not None:
            coords.append(point.z)
        feature = OrderedDict([
            ('type', 'Feature'),
            ('geometry', OrderedDict([
                ('type', 'Point'),
                ('coordinates', coords)
            ])),
            ('properties', props)
        ])
        features.append(feature)
    return OrderedDict([
        ('type', 'FeatureCollection'),
        ('features', features)
    ])


def array_to_points(coords: np.ndarray, values: Optional[np.ndarray] = None,
                    value_name: str = 'value', stratum: Optional[str] = None) -> List[SamplingPoint]:
    points = []
    for i in range(len(coords)):
        point = SamplingPoint(
            id=f"grid_{i}",
            x=float(coords[i, 0]),
            y=float(coords[i, 1]),
            stratum=stratum
        )
        if values is not None:
            if values.ndim == 1:
                point.geotech_params[value_name] = float(values[i])
            else:
                for j in range(values.shape[1]):
                    point.geotech_params[f"{value_name}_{j}"] = float(values[i, j])
        points.append(point)
    return points
