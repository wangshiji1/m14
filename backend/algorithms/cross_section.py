#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
地层剖面自动剖切计算模块
根据指定的剖面起止点，从克里金插值结果中提取纵向地质剖面数据
"""
import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from scipy.interpolate import RegularGridInterpolator
from scipy.ndimage import gaussian_filter1d

from backend.models.schemas import (
    CrossSectionConfig,
    CrossSectionResult,
    CrossSectionPoint,
    ProfileLayer,
    SamplingPoint,
)


class CrossSectionAnalyzer:
    """地层剖面分析仪"""

    def __init__(self):
        self._interpolators = {}

    def generate_cross_section(
        self,
        config: CrossSectionConfig,
        stratum_thickness_grids: Dict[str, Dict[str, Any]],
        geotech_param_grids: Optional[Dict[str, Dict[str, Dict[str, Any]]]] = None,
        ground_elevation_grid: Optional[Dict[str, Any]] = None,
        task_id: str = 'cross_section_task',
    ) -> CrossSectionResult:
        start = np.array(config.start_point)
        end = np.array(config.end_point)

        section_length = np.linalg.norm(end - start)
        direction = (end - start) / section_length if section_length > 0 else np.array([0, 0])

        distances = np.linspace(0, section_length, config.resolution)
        profile_points = start + np.outer(distances, direction)

        strata_sequence = sorted(stratum_thickness_grids.keys())

        thickness_interpolators = {}
        for stratum, grid_data in stratum_thickness_grids.items():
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
            thickness_values = np.array(grid_data['grid_values'])
            if thickness_values.shape != (len(y_coords), len(x_coords)):
                thickness_values = thickness_values.reshape(len(y_coords), len(x_coords))
            thickness_interpolators[stratum] = RegularGridInterpolator(
                (x_coords, y_coords),
                thickness_values.T,
                bounds_error=False,
                fill_value=np.nan,
            )

        geotech_interpolators = {}
        if geotech_param_grids and config.include_geotech:
            for param_name, strata_data in geotech_param_grids.items():
                geotech_interpolators[param_name] = {}
                for stratum, grid_data in strata_data.items():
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
                    param_values = np.array(grid_data['grid_values'])
                    if param_values.shape != (len(y_coords), len(x_coords)):
                        param_values = param_values.reshape(len(y_coords), len(x_coords))
                    geotech_interpolators[param_name][stratum] = RegularGridInterpolator(
                        (x_coords, y_coords),
                        param_values.T,
                        bounds_error=False,
                        fill_value=np.nan,
                    )

        ground_interp = None
        if ground_elevation_grid:
            grid_x = np.array(ground_elevation_grid['grid_x'])
            grid_y = np.array(ground_elevation_grid['grid_y'])
            if grid_x.ndim == 2:
                x_coords = grid_x[0, :]
                y_coords = grid_y[:, 0]
            else:
                x_coords = grid_x
                y_coords = grid_y
            x_coords = np.sort(np.unique(x_coords))
            y_coords = np.sort(np.unique(y_coords))
            elev_values = np.array(ground_elevation_grid['grid_values'])
            if elev_values.shape != (len(y_coords), len(x_coords)):
                elev_values = elev_values.reshape(len(y_coords), len(x_coords))
            ground_interp = RegularGridInterpolator(
                (x_coords, y_coords),
                elev_values.T,
                bounds_error=False,
                fill_value=0.0,
            )

        cross_section_points = []
        for i, (dist, point) in enumerate(zip(distances, profile_points)):
            x, y = float(point[0]), float(point[1])

            ground_elev = 0.0
            if ground_interp:
                try:
                    ground_elev = float(ground_interp([x, y])[0])
                except:
                    ground_elev = 0.0

            current_depth = 0.0
            layers = []

            for stratum in strata_sequence:
                interp = thickness_interpolators[stratum]
                try:
                    thickness = float(interp([x, y])[0])
                except:
                    thickness = np.nan

                if not np.isfinite(thickness) or thickness <= 0:
                    continue

                top_depth = current_depth
                bottom_depth = current_depth + thickness

                geotech_params = {}
                if config.include_geotech and geotech_param_grids:
                    for param_name, strata_interps in geotech_interpolators.items():
                        if stratum in strata_interps:
                            try:
                                param_val = float(strata_interps[stratum]([x, y])[0])
                                if np.isfinite(param_val):
                                    geotech_params[param_name] = param_val
                            except:
                                pass

                layers.append(ProfileLayer(
                    stratum=stratum,
                    top_depth=top_depth,
                    bottom_depth=bottom_depth,
                    thickness=thickness,
                    geotech_params=geotech_params,
                ))

                current_depth = bottom_depth
                if current_depth >= config.max_depth:
                    break

            cs_point = CrossSectionPoint(
                distance=float(dist),
                x=x,
                y=y,
                layers=layers,
                ground_elevation=ground_elev,
            )
            cross_section_points.append(cs_point)

        if config.smooth_profile:
            cross_section_points = self._smooth_profile(cross_section_points, strata_sequence, config.smooth_sigma)

        statistics = self._calculate_statistics(cross_section_points, strata_sequence)

        return CrossSectionResult(
            task_id=task_id,
            config=config,
            points=cross_section_points,
            strata_sequence=strata_sequence,
            statistics=statistics,
        )

    def _smooth_profile(
        self,
        points: List[CrossSectionPoint],
        strata_sequence: List[str],
        sigma: float = 1.0,
    ) -> List[CrossSectionPoint]:
        if len(points) < 3 or sigma <= 0:
            return points

        n_points = len(points)
        strata_thickness = {s: np.zeros(n_points) for s in strata_sequence}

        for i, point in enumerate(points):
            for layer in point.layers:
                if layer.stratum in strata_thickness:
                    strata_thickness[layer.stratum][i] = layer.thickness

        smoothed_thickness = {}
        for stratum, thicknesses in strata_thickness.items():
            if np.any(thicknesses > 0):
                valid_idx = thicknesses > 0
                if np.sum(valid_idx) >= 2:
                    x = np.arange(n_points)
                    y = thicknesses.copy()
                    y[~valid_idx] = np.interp(x[~valid_idx], x[valid_idx], y[valid_idx])
                    smoothed = gaussian_filter1d(y, sigma=sigma)
                    smoothed[smoothed < 0.05] = 0
                    smoothed_thickness[stratum] = smoothed
                else:
                    smoothed_thickness[stratum] = thicknesses
            else:
                smoothed_thickness[stratum] = thicknesses

        smoothed_points = []
        for i, point in enumerate(points):
            current_depth = 0.0
            layers = []
            for stratum in strata_sequence:
                thick = float(smoothed_thickness[stratum][i])
                if thick <= 0:
                    continue

                layers.append(ProfileLayer(
                    stratum=stratum,
                    top_depth=current_depth,
                    bottom_depth=current_depth + thick,
                    thickness=thick,
                    geotech_params=point.layers[min(len(point.layers)-1, len(layers))].geotech_params if point.layers else {},
                ))
                current_depth += thick

            smoothed_points.append(CrossSectionPoint(
                distance=point.distance,
                x=point.x,
                y=point.y,
                layers=layers,
                ground_elevation=point.ground_elevation,
            ))

        return smoothed_points

    def _calculate_statistics(
        self,
        points: List[CrossSectionPoint],
        strata_sequence: List[str],
    ) -> Dict[str, Any]:
        stats = {
            'total_points': len(points),
            'strata_counts': {s: 0 for s in strata_sequence},
            'average_thickness': {},
            'max_thickness': {},
            'min_thickness': {},
            'total_depth_max': 0.0,
            'total_depth_min': float('inf'),
        }

        thickness_data = {s: [] for s in strata_sequence}

        for point in points:
            total_depth = 0.0
            for layer in point.layers:
                thickness_data[layer.stratum].append(layer.thickness)
                total_depth = max(total_depth, layer.bottom_depth)

            stats['total_depth_max'] = max(stats['total_depth_max'], total_depth)
            stats['total_depth_min'] = min(stats['total_depth_min'], total_depth)

        for stratum in strata_sequence:
            thicknesses = thickness_data[stratum]
            stats['strata_counts'][stratum] = len(thicknesses)
            if thicknesses:
                stats['average_thickness'][stratum] = float(np.mean(thicknesses))
                stats['max_thickness'][stratum] = float(np.max(thicknesses))
                stats['min_thickness'][stratum] = float(np.min(thicknesses))
            else:
                stats['average_thickness'][stratum] = 0.0
                stats['max_thickness'][stratum] = 0.0
                stats['min_thickness'][stratum] = 0.0

        if stats['total_depth_min'] == float('inf'):
            stats['total_depth_min'] = 0.0

        return stats

    def export_to_dict(self, result: CrossSectionResult) -> Dict[str, Any]:
        points_data = []
        for point in result.points:
            layers_data = []
            for layer in point.layers:
                layers_data.append({
                    'stratum': layer.stratum,
                    'top_depth': layer.top_depth,
                    'bottom_depth': layer.bottom_depth,
                    'thickness': layer.thickness,
                    'geotech_params': layer.geotech_params,
                })
            points_data.append({
                'distance': point.distance,
                'x': point.x,
                'y': point.y,
                'ground_elevation': point.ground_elevation,
                'layers': layers_data,
            })

        return {
            'task_id': result.task_id,
            'config': {
                'start_point': list(result.config.start_point),
                'end_point': list(result.config.end_point),
                'resolution': result.config.resolution,
                'max_depth': result.config.max_depth,
            },
            'strata_sequence': result.strata_sequence,
            'points': points_data,
            'statistics': result.statistics,
        }
