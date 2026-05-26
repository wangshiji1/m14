#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
计算模板管理模块
支持保存、加载、删除和复用计算配置模板
"""
import json
import os
import uuid
from datetime import datetime
from typing import List, Optional, Dict, Any
from dataclasses import asdict

from backend.models.schemas import (
    CalculationTemplate,
    DataCleaningConfig,
    KrigingConfig,
    ContourConfig,
    ErrorAnalysisConfig,
)


class TemplateManager:
    """计算模板管理器"""

    def __init__(self, template_dir: Optional[str] = None):
        if template_dir is None:
            template_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                'data',
                'templates'
            )
        self.template_dir = template_dir
        os.makedirs(self.template_dir, exist_ok=True)

    def create_template(
        self,
        name: str,
        cleaning_config: DataCleaningConfig,
        kriging_config: KrigingConfig,
        contour_config: ContourConfig,
        error_config: Optional[ErrorAnalysisConfig] = None,
        description: Optional[str] = None,
        default_strata: Optional[List[str]] = None,
        default_geotech_params: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
    ) -> CalculationTemplate:
        """
        创建新模板

        Args:
            name: 模板名称
            cleaning_config: 数据清洗配置
            kriging_config: 克里金配置
            contour_config: 等值线配置
            error_config: 误差分析配置（可选）
            description: 模板描述
            default_strata: 默认地层列表
            default_geotech_params: 默认岩土参数列表
            tags: 标签列表

        Returns:
            创建的模板对象
        """
        now = datetime.now().isoformat()
        template = CalculationTemplate(
            template_id=f'tpl_{uuid.uuid4().hex[:12]}',
            name=name,
            description=description,
            created_at=now,
            updated_at=now,
            cleaning_config=cleaning_config,
            kriging_config=kriging_config,
            contour_config=contour_config,
            error_config=error_config,
            default_strata=default_strata or [],
            default_geotech_params=default_geotech_params or [],
            tags=tags or [],
            usage_count=0,
        )

        self._save_template(template)
        return template

    def update_template(
        self,
        template_id: str,
        name: Optional[str] = None,
        cleaning_config: Optional[DataCleaningConfig] = None,
        kriging_config: Optional[KrigingConfig] = None,
        contour_config: Optional[ContourConfig] = None,
        error_config: Optional[ErrorAnalysisConfig] = None,
        description: Optional[str] = None,
        default_strata: Optional[List[str]] = None,
        default_geotech_params: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
    ) -> Optional[CalculationTemplate]:
        """
        更新模板

        Args:
            template_id: 模板ID
            name: 新名称（可选）
            cleaning_config: 新清洗配置（可选）
            kriging_config: 新克里金配置（可选）
            contour_config: 新等值线配置（可选）
            error_config: 新误差分析配置（可选）
            description: 新描述（可选）
            default_strata: 新默认地层（可选）
            default_geotech_params: 新默认岩土参数（可选）
            tags: 新标签（可选）

        Returns:
            更新后的模板，不存在则返回None
        """
        template = self.get_template(template_id)
        if not template:
            return None

        if name is not None:
            template.name = name
        if cleaning_config is not None:
            template.cleaning_config = cleaning_config
        if kriging_config is not None:
            template.kriging_config = kriging_config
        if contour_config is not None:
            template.contour_config = contour_config
        if error_config is not None:
            template.error_config = error_config
        if description is not None:
            template.description = description
        if default_strata is not None:
            template.default_strata = default_strata
        if default_geotech_params is not None:
            template.default_geotech_params = default_geotech_params
        if tags is not None:
            template.tags = tags

        template.updated_at = datetime.now().isoformat()
        self._save_template(template)
        return template

    def get_template(self, template_id: str) -> Optional[CalculationTemplate]:
        """
        获取指定模板

        Args:
            template_id: 模板ID

        Returns:
            模板对象，不存在则返回None
        """
        filepath = self._get_template_path(template_id)
        if not os.path.exists(filepath):
            return None
        return self._load_template(filepath)

    def list_templates(
        self,
        tag: Optional[str] = None,
        search_term: Optional[str] = None,
    ) -> List[CalculationTemplate]:
        """
        列出所有模板

        Args:
            tag: 按标签筛选
            search_term: 按名称/描述搜索

        Returns:
            模板列表
        """
        templates = []
        for filename in os.listdir(self.template_dir):
            if not filename.endswith('.json'):
                continue
            filepath = os.path.join(self.template_dir, filename)
            try:
                template = self._load_template(filepath)
                if tag and tag not in template.tags:
                    continue
                if search_term:
                    search_lower = search_term.lower()
                    name_match = search_lower in template.name.lower()
                    desc_match = template.description and search_lower in template.description.lower()
                    if not (name_match or desc_match):
                        continue
                templates.append(template)
            except Exception as e:
                print(f"Error loading template {filename}: {e}")
                continue

        templates.sort(key=lambda t: t.updated_at, reverse=True)
        return templates

    def delete_template(self, template_id: str) -> bool:
        """
        删除模板

        Args:
            template_id: 模板ID

        Returns:
            是否成功删除
        """
        filepath = self._get_template_path(template_id)
        if os.path.exists(filepath):
            os.remove(filepath)
            return True
        return False

    def increment_usage(self, template_id: str) -> Optional[CalculationTemplate]:
        """
        增加模板使用计数

        Args:
            template_id: 模板ID

        Returns:
            更新后的模板
        """
        template = self.get_template(template_id)
        if not template:
            return None
        template.usage_count += 1
        template.updated_at = datetime.now().isoformat()
        self._save_template(template)
        return template

    def _get_template_path(self, template_id: str) -> str:
        """获取模板文件路径"""
        return os.path.join(self.template_dir, f'{template_id}.json')

    def _save_template(self, template: CalculationTemplate) -> None:
        """保存模板到文件"""
        data = asdict(template)
        filepath = self._get_template_path(template.template_id)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def _load_template(self, filepath: str) -> CalculationTemplate:
        """从文件加载模板"""
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)

        cleaning_config = DataCleaningConfig(**data['cleaning_config'])
        kriging_config = KrigingConfig(**data['kriging_config'])
        contour_config = ContourConfig(**data['contour_config'])

        error_config = None
        if data.get('error_config'):
            error_config = ErrorAnalysisConfig(**data['error_config'])

        return CalculationTemplate(
            template_id=data['template_id'],
            name=data['name'],
            created_at=data['created_at'],
            updated_at=data['updated_at'],
            cleaning_config=cleaning_config,
            kriging_config=kriging_config,
            contour_config=contour_config,
            description=data.get('description'),
            error_config=error_config,
            default_strata=data.get('default_strata', []),
            default_geotech_params=data.get('default_geotech_params', []),
            tags=data.get('tags', []),
            usage_count=data.get('usage_count', 0),
        )

    def apply_template(
        self,
        template_id: str,
    ) -> Optional[Dict[str, Any]]:
        """
        应用模板，返回配置字典

        Args:
            template_id: 模板ID

        Returns:
            配置字典，包含所有配置对象
        """
        template = self.get_template(template_id)
        if not template:
            return None

        self.increment_usage(template_id)

        return {
            'cleaning_config': template.cleaning_config,
            'kriging_config': template.kriging_config,
            'contour_config': template.contour_config,
            'error_config': template.error_config,
            'default_strata': template.default_strata,
            'default_geotech_params': template.default_geotech_params,
        }
