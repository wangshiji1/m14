from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Tuple
from enum import Enum
import numpy as np


class TaskStatus(str, Enum):
    PENDING = 'pending'
    RUNNING = 'running'
    COMPLETED = 'completed'
    FAILED = 'failed'


class CalculationType(str, Enum):
    STRATUM_THICKNESS = 'stratum_thickness'
    GEOTECH_PARAMS = 'geotech_params'
    BOTH = 'both'


class ExportFormat(str, Enum):
    GEOJSON = 'geojson'
    SHAPEFILE = 'shapefile'
    CSV = 'csv'
    EXCEL = 'excel'
    VTK = 'vtk'
    BOTH = 'both'


@dataclass
class SamplingPoint:
    id: str
    x: float
    y: float
    z: Optional[float] = None
    stratum: Optional[str] = None
    thickness: Optional[float] = None
    geotech_params: Dict[str, float] = field(default_factory=dict)
    attributes: Dict[str, Any] = field(default_factory=dict)

    def to_array(self, include_z: bool = True) -> np.ndarray:
        if include_z and self.z is not None:
            return np.array([self.x, self.y, self.z])
        return np.array([self.x, self.y])


@dataclass
class DataCleaningConfig:
    remove_duplicates: bool = True
    remove_outliers: bool = True
    outlier_method: str = 'iqr'
    outlier_threshold: float = 1.5
    fill_missing: bool = True
    fill_method: str = 'interpolate'
    coordinate_precision: int = 6
    min_points_per_stratum: int = 3
    validate_spatial_range: bool = True
    x_range: Optional[Tuple[float, float]] = None
    y_range: Optional[Tuple[float, float]] = None


@dataclass
class KrigingConfig:
    variogram_model: str = 'spherical'
    nlags: int = 6
    enable_distance: bool = False
    grid_resolution: Tuple[int, int] = (100, 100)
    buffer_ratio: float = 0.1
    exact_values: bool = True
    pseudo_inv: bool = True
    param: Optional[Dict[str, Any]] = None

    def __post_init__(self):
        if self.param is None:
            self.param = {}


@dataclass
class ContourConfig:
    levels: Optional[List[float]] = None
    n_levels: int = 10
    smoothing: float = 0.0
    min_points_per_segment: int = 2
    simplify_tolerance: float = 0.0
    close_contours: bool = True


@dataclass
class CalculationTask:
    task_id: str
    name: str
    calculation_type: CalculationType
    points: List[SamplingPoint]
    cleaning_config: DataCleaningConfig
    kriging_config: KrigingConfig
    contour_config: ContourConfig
    strata_names: Optional[List[str]] = None
    geotech_param_names: Optional[List[str]] = None
    description: Optional[str] = None
    created_at: Optional[str] = None
    status: TaskStatus = TaskStatus.PENDING


@dataclass
class TaskResult:
    task_id: str
    status: TaskStatus
    cleaned_points: Optional[List[SamplingPoint]] = None
    stratum_thickness_grids: Optional[Dict[str, Dict[str, Any]]] = None
    geotech_param_grids: Optional[Dict[str, Dict[str, Dict[str, Any]]]] = None
    stratum_contours: Optional[Dict[str, Dict[str, Any]]] = None
    geotech_contours: Optional[Dict[str, Dict[str, Dict[str, Any]]]] = None
    statistics: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    output_files: Optional[Dict[str, str]] = None


@dataclass
class ExportConfig:
    format: ExportFormat = ExportFormat.GEOJSON
    output_dir: Optional[str] = None
    filename_prefix: str = 'geological_result'
    include_grid_data: bool = True
    include_contour_data: bool = True
    include_raw_points: bool = True
    crs: str = 'EPSG:4326'


@dataclass
class CrossSectionConfig:
    start_point: Tuple[float, float]
    end_point: Tuple[float, float]
    resolution: int = 50
    max_depth: float = 50.0
    depth_interval: float = 1.0
    include_geotech: bool = True
    smooth_profile: bool = True
    smooth_sigma: float = 1.0


@dataclass
class ProfileLayer:
    stratum: str
    top_depth: float
    bottom_depth: float
    thickness: float
    geotech_params: Dict[str, float] = field(default_factory=dict)


@dataclass
class CrossSectionPoint:
    distance: float
    x: float
    y: float
    layers: List[ProfileLayer]
    ground_elevation: float = 0.0


@dataclass
class CrossSectionResult:
    task_id: str
    config: CrossSectionConfig
    points: List[CrossSectionPoint]
    strata_sequence: List[str]
    statistics: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ErrorAnalysisConfig:
    confidence_level: float = 0.95
    enable_cross_validation: bool = True
    cross_validation_folds: int = 5
    enable_uncertainty_grid: bool = True
    enable_kringing_variance: bool = True


@dataclass
class PointError:
    point_id: str
    estimated_value: float
    actual_value: Optional[float] = None
    absolute_error: Optional[float] = None
    relative_error: Optional[float] = None
    kriging_variance: Optional[float] = None
    confidence_lower: Optional[float] = None
    confidence_upper: Optional[float] = None
    confidence_level: float = 0.95


@dataclass
class ErrorStatistics:
    mean_absolute_error: float
    root_mean_squared_error: float
    mean_relative_error: float
    r_squared: Optional[float] = None
    cross_validation_results: Optional[List[PointError]] = None


@dataclass
class ErrorAnalysisResult:
    task_id: str
    config: ErrorAnalysisConfig
    overall_statistics: ErrorStatistics
    per_stratum_statistics: Dict[str, ErrorStatistics]
    per_point_errors: List[PointError]
    uncertainty_grid: Optional[Dict[str, Any]] = None


@dataclass
class CalculationTemplate:
    template_id: str
    name: str
    created_at: str
    updated_at: str
    cleaning_config: DataCleaningConfig
    kriging_config: KrigingConfig
    contour_config: ContourConfig
    description: Optional[str] = None
    error_config: Optional[ErrorAnalysisConfig] = None
    default_strata: Optional[List[str]] = None
    default_geotech_params: Optional[List[str]] = None
    tags: List[str] = field(default_factory=list)
    usage_count: int = 0
