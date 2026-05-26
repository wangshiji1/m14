#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
新功能综合测试
1. 地层剖面自动剖切计算
2. 误差分析模块
3. 计算模板管理
"""
import sys
sys.path.insert(0, '.')

import os
import json
import numpy as np
from typing import List

from backend.models.schemas import (
    SamplingPoint,
    KrigingConfig,
    CrossSectionConfig,
    ErrorAnalysisConfig,
    DataCleaningConfig,
    ContourConfig,
)
from backend.algorithms.kriging import KrigingInterpolator
from backend.algorithms.cross_section import CrossSectionAnalyzer
from backend.algorithms.error_analysis import ErrorAnalyzer
from backend.algorithms.template_manager import TemplateManager


def generate_test_points(n_points: int = 20) -> List[SamplingPoint]:
    """生成测试采样点数据"""
    np.random.seed(42)
    points = []

    strata = ['粉质黏土', '粉土', '细砂']
    base_coords = [116.397, 39.908]

    for i in range(n_points):
        x = base_coords[0] + np.random.uniform(0, 0.02)
        y = base_coords[1] + np.random.uniform(0, 0.02)
        stratum = strata[i % 3]

        thickness = {
            '粉质黏土': np.random.normal(2.5, 0.5),
            '粉土': np.random.normal(1.8, 0.4),
            '细砂': np.random.normal(3.2, 0.6),
        }[stratum]

        point = SamplingPoint(
            id=f'TEST{i:03d}',
            x=float(x),
            y=float(y),
            z=float(45.0 + np.random.normal(0, 0.5)),
            stratum=stratum,
            thickness=float(thickness),
            geotech_params={
                'z_carry_kPa': float(180 + np.random.normal(0, 20)),
                'compression_modulus_MPa': float(12 + np.random.normal(0, 2)),
            },
            attributes={'remark': f'测试点{i}'}
        )
        points.append(point)

    return points


def test_cross_section():
    """测试地层剖面剖切计算"""
    print("=" * 60)
    print("测试1: 地层剖面自动剖切计算")
    print("=" * 60)

    points = generate_test_points(30)
    kriging = KrigingInterpolator()

    thickness_grids = kriging.interpolate_thickness(points)

    print(f"✓ 生成 {len(thickness_grids)} 个地层的插值网格")
    for stratum in thickness_grids:
        gv = np.array(thickness_grids[stratum]['grid_values'])
        print(f"  - {stratum}: {gv.shape[0]}x{gv.shape[1]} 网格")

    x_coords = np.array(thickness_grids[list(thickness_grids.keys())[0]]['grid_x'])
    y_coords = np.array(thickness_grids[list(thickness_grids.keys())[0]]['grid_y'])

    config = CrossSectionConfig(
        start_point=(x_coords.min(), y_coords.min()),
        end_point=(x_coords.max(), y_coords.max()),
        resolution=50,
        max_depth=20.0,
        smooth_profile=True,
        include_geotech=False,
    )

    analyzer = CrossSectionAnalyzer()
    result = analyzer.generate_cross_section(
        config=config,
        stratum_thickness_grids=thickness_grids,
        task_id='test_cross_section',
    )

    print(f"\n✓ 剖面生成完成，共 {len(result.points)} 个剖面点")
    print(f"  地层顺序: {result.strata_sequence}")
    print(f"  剖面长度: {result.points[-1].distance:.4f}")
    print(f"  最大深度: {result.statistics['total_depth_max']:.2f}m")

    if result.points:
        mid_point = result.points[len(result.points) // 2]
        print(f"\n中点剖面 (距离 {mid_point.distance:.4f}):")
        for layer in mid_point.layers:
            print(f"  {layer.stratum}: {layer.top_depth:.2f}m - {layer.bottom_depth:.2f}m (厚{layer.thickness:.2f}m)")

    export_dict = analyzer.export_to_dict(result)
    print(f"\n✓ 剖面数据可导出，包含 {len(export_dict['points'])} 个点的数据")

    return True


def test_error_analysis():
    """测试误差分析模块"""
    print("\n" + "=" * 60)
    print("测试2: 误差分析模块（置信度与误差区间）")
    print("=" * 60)

    points = generate_test_points(20)
    kriging = KrigingInterpolator()
    thickness_grids = kriging.interpolate_thickness(points)

    config = ErrorAnalysisConfig(
        confidence_level=0.95,
        enable_cross_validation=True,
        enable_uncertainty_grid=True,
        enable_kringing_variance=True,
    )

    analyzer = ErrorAnalyzer(config=config)
    kriging_config = KrigingConfig()

    result = analyzer.analyze(
        points=points,
        kriging_config=kriging_config,
        stratum_thickness_grids=thickness_grids,
        task_id='test_error_analysis',
    )

    print(f"✓ 误差分析完成，共分析 {len(result.per_point_errors)} 个采样点")
    print(f"\n总体统计:")
    print(f"  平均绝对误差: {result.overall_statistics.mean_absolute_error:.4f}")
    print(f"  均方根误差: {result.overall_statistics.root_mean_squared_error:.4f}")
    print(f"  平均相对误差: {result.overall_statistics.mean_relative_error:.4f}")
    if result.overall_statistics.r_squared is not None:
        print(f"  R²: {result.overall_statistics.r_squared:.4f}")

    print(f"\n各地层统计:")
    for stratum, stats in result.per_stratum_statistics.items():
        print(f"  {stratum}:")
        print(f"    MAE: {stats.mean_absolute_error:.4f}, RMSE: {stats.root_mean_squared_error:.4f}")

    if result.per_point_errors:
        pe = result.per_point_errors[0]
        print(f"\n首个采样点详细误差:")
        print(f"  点ID: {pe.point_id}")
        print(f"  估计值: {pe.estimated_value:.4f}, 实际值: {pe.actual_value:.4f}")
        print(f"  绝对误差: {pe.absolute_error:.4f}, 相对误差: {pe.relative_error:.4f}")
        print(f"  克里金方差: {pe.kriging_variance:.6f}")
        print(f"  95%置信区间: [{pe.confidence_lower:.4f}, {pe.confidence_upper:.4f}]")

    return True


def test_template_manager():
    """测试计算模板管理"""
    print("\n" + "=" * 60)
    print("测试3: 计算模板管理")
    print("=" * 60)

    template_dir = os.path.join(os.path.dirname(__file__), 'data', 'test_templates')
    manager = TemplateManager(template_dir=template_dir)

    cleaning_config = DataCleaningConfig(
        remove_duplicates=True,
        remove_outliers=True,
        min_points_per_stratum=5,
    )
    kriging_config = KrigingConfig(
        variogram_model='spherical',
        grid_resolution=(80, 80),
    )
    contour_config = ContourConfig(
        n_levels=12,
        smoothing=0.5,
    )
    error_config = ErrorAnalysisConfig(
        confidence_level=0.95,
        enable_cross_validation=True,
    )

    template = manager.create_template(
        name='标准土层分析模板',
        description='适用于北京地区一般建筑场地的土层分析配置',
        cleaning_config=cleaning_config,
        kriging_config=kriging_config,
        contour_config=contour_config,
        error_config=error_config,
        default_strata=['粉质黏土', '粉土', '细砂', '卵石'],
        default_geotech_params=['z_carry_kPa', 'compression_modulus_MPa', 'friction_angle_deg'],
        tags=['建筑场地', '北京地区', '标准配置'],
    )

    print(f"✓ 模板创建成功: {template.name} (ID: {template.template_id})")
    print(f"  创建时间: {template.created_at}")
    print(f"  标签: {template.tags}")
    print(f"  默认地层: {template.default_strata}")

    template2 = manager.create_template(
        name='高精度勘察模板',
        description='适用于详细勘察阶段的高精度参数配置',
        cleaning_config=DataCleaningConfig(min_points_per_stratum=8),
        kriging_config=KrigingConfig(grid_resolution=(150, 150)),
        contour_config=ContourConfig(n_levels=20),
        error_config=ErrorAnalysisConfig(confidence_level=0.99),
        tags=['高精度', '详细勘察'],
    )
    print(f"✓ 第二个模板创建成功: {template2.name}")

    templates = manager.list_templates()
    print(f"\n✓ 模板列表查询成功，共 {len(templates)} 个模板")
    for tpl in templates:
        print(f"  - {tpl.name} (使用次数: {tpl.usage_count})")

    templates_tagged = manager.list_templates(tag='建筑场地')
    print(f"\n✓ 按标签筛选'建筑场地'，找到 {len(templates_tagged)} 个模板")

    applied = manager.apply_template(template.template_id)
    if applied:
        print(f"\n✓ 模板应用成功")
        print(f"  克里金网格分辨率: {applied['kriging_config'].grid_resolution}")
        print(f"  置信水平: {applied['error_config'].confidence_level}")
        print(f"  使用次数已更新")

    retrieved = manager.get_template(template.template_id)
    if retrieved:
        print(f"\n✓ 模板查询成功，使用次数: {retrieved.usage_count}")

    updated = manager.update_template(
        template_id=template.template_id,
        name='标准土层分析模板-v2',
        description='更新后的标准配置',
        tags=['建筑场地', '北京地区', '标准配置', 'v2'],
    )
    if updated:
        print(f"✓ 模板更新成功: {updated.name}")

    deleted = manager.delete_template(template2.template_id)
    print(f"\n✓ 模板删除成功: {deleted}")

    remaining = manager.list_templates()
    print(f"删除后剩余模板数: {len(remaining)}")

    return True


def test_integration():
    """测试模块间集成"""
    print("\n" + "=" * 60)
    print("测试4: 模块间集成测试")
    print("=" * 60)

    points = generate_test_points(25)

    kriging = KrigingInterpolator()
    thickness_grids = kriging.interpolate_thickness(points)
    print(f"✓ 克里金插值完成，{len(thickness_grids)} 个地层")

    x_coords = np.array(thickness_grids[list(thickness_grids.keys())[0]]['grid_x'])
    y_coords = np.array(thickness_grids[list(thickness_grids.keys())[0]]['grid_y'])

    cs_config = CrossSectionConfig(
        start_point=(x_coords.mean(), y_coords.min()),
        end_point=(x_coords.mean(), y_coords.max()),
        resolution=30,
        max_depth=15.0,
    )
    cs_analyzer = CrossSectionAnalyzer()
    cs_result = cs_analyzer.generate_cross_section(
        config=cs_config,
        stratum_thickness_grids=thickness_grids,
        task_id='integration_test',
    )
    print(f"✓ 剖面剖切完成，{len(cs_result.points)} 个剖面点")

    error_config = ErrorAnalysisConfig(
        confidence_level=0.95,
        enable_cross_validation=False,
    )
    error_analyzer = ErrorAnalyzer(config=error_config)
    error_result = error_analyzer.analyze(
        points=points,
        kriging_config=KrigingConfig(),
        stratum_thickness_grids=thickness_grids,
        task_id='integration_error',
    )
    print(f"✓ 误差分析完成，总体 RMSE: {error_result.overall_statistics.root_mean_squared_error:.4f}")

    template_dir = os.path.join(os.path.dirname(__file__), 'data', 'test_templates')
    template_manager = TemplateManager(template_dir=template_dir)
    template = template_manager.create_template(
        name='集成测试模板',
        cleaning_config=DataCleaningConfig(),
        kriging_config=KrigingConfig(),
        contour_config=ContourConfig(),
        tags=['测试'],
    )
    print(f"✓ 模板保存成功: {template.name}")

    applied = template_manager.apply_template(template.template_id)
    print(f"✓ 模板复用成功，可直接用于新任务")

    return True


def test_parallel_tasks():
    """测试并行任务集成"""
    print("\n" + "=" * 60)
    print("测试5: 并行任务集成")
    print("=" * 60)

    from backend.parallel.tasks import calculate_cross_section, analyze_errors

    points = generate_test_points(15)

    kriging = KrigingInterpolator()
    thickness_grids = kriging.interpolate_thickness(points)

    x_coords = np.array(thickness_grids[list(thickness_grids.keys())[0]]['grid_x'])
    y_coords = np.array(thickness_grids[list(thickness_grids.keys())[0]]['grid_y'])

    cs_config = {
        'start_point': [x_coords.min(), y_coords.min()],
        'end_point': [x_coords.max(), y_coords.max()],
        'resolution': 30,
        'max_depth': 15.0,
    }

    result = calculate_cross_section(thickness_grids, cs_config, task_id_prefix='parallel_test')
    print(f"✓ 并行剖面任务完成，状态: {result['status']}")
    if 'cross_section' in result:
        print(f"  剖面点数: {len(result['cross_section']['points'])}")

    cleaned_points = [p.__dict__ for p in points]
    kriging_result = {'thickness_grids': thickness_grids}
    error_config = {'confidence_level': 0.95}

    error_result = analyze_errors(cleaned_points, kriging_result, error_config, task_id_prefix='parallel_test')
    print(f"✓ 并行误差分析任务完成，状态: {error_result['status']}")
    if 'overall_statistics' in error_result:
        stats = error_result['overall_statistics']
        print(f"  RMSE: {stats['root_mean_squared_error']:.4f}")

    return True


def cleanup_test_templates():
    """清理测试模板"""
    template_dir = os.path.join(os.path.dirname(__file__), 'data', 'test_templates')
    if os.path.exists(template_dir):
        import shutil
        shutil.rmtree(template_dir)
        print(f"\n✓ 测试模板目录已清理")


if __name__ == '__main__':
    print("\n" + "=" * 60)
    print("新功能综合测试")
    print("=" * 60)

    all_passed = True
    test_results = {}

    try:
        test_results['cross_section'] = test_cross_section()
    except Exception as e:
        print(f"❌ 剖面测试失败: {e}")
        import traceback
        traceback.print_exc()
        test_results['cross_section'] = False

    try:
        test_results['error_analysis'] = test_error_analysis()
    except Exception as e:
        print(f"❌ 误差分析测试失败: {e}")
        import traceback
        traceback.print_exc()
        test_results['error_analysis'] = False

    try:
        test_results['template_manager'] = test_template_manager()
    except Exception as e:
        print(f"❌ 模板管理测试失败: {e}")
        import traceback
        traceback.print_exc()
        test_results['template_manager'] = False

    try:
        test_results['integration'] = test_integration()
    except Exception as e:
        print(f"❌ 集成测试失败: {e}")
        import traceback
        traceback.print_exc()
        test_results['integration'] = False

    try:
        test_results['parallel'] = test_parallel_tasks()
    except Exception as e:
        print(f"❌ 并行任务测试失败: {e}")
        import traceback
        traceback.print_exc()
        test_results['parallel'] = False

    cleanup_test_templates()

    print("\n" + "=" * 60)
    print("测试结果汇总")
    print("=" * 60)
    for test_name, passed in test_results.items():
        status = "✓ 通过" if passed else "❌ 失败"
        print(f"  {test_name}: {status}")

    all_passed = all(test_results.values())

    print("\n" + "=" * 60)
    if all_passed:
        print("✓ 所有新功能测试通过！")
    else:
        print("⚠️  部分测试失败")
    print("=" * 60)

    sys.exit(0 if all_passed else 1)
