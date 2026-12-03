import json
import os
from pathlib import Path

from astrbot.api import logger


class ItemMapping:
    """物品ID与名字映射工具类"""

    def __init__(self, mapping_file_path: str = None):
        """初始化物品映射"""
        if mapping_file_path is None:
            self.mapping_file_path = str(
                Path(__file__).resolve().parents[2] / "data" / "item_mapping.json"
            )
        else:
            self.mapping_file_path = mapping_file_path

        self._mapping_data = None
        self._reverse_mapping = None
        self._load_mapping()

    def _load_mapping(self):
        """加载映射数据"""
        try:
            if os.path.exists(self.mapping_file_path):
                with open(self.mapping_file_path, encoding="utf-8") as f:
                    data = json.load(f)
                    self._mapping_data = data.get("items", {})
                    # 创建反向映射（名字 -> ID）
                    self._reverse_mapping = {
                        v: k for k, v in self._mapping_data.items()
                    }
                logger.info(
                    f"成功加载物品映射数据，共 {len(self._mapping_data)} 个物品"
                )
            else:
                logger.warning(f"物品映射文件不存在: {self.mapping_file_path}")
                self._mapping_data = {}
                self._reverse_mapping = {}
        except Exception as e:
            logger.error(f"加载物品映射文件失败: {e}")
            self._mapping_data = {}
            self._reverse_mapping = {}

    def reload_mapping(self):
        """重新加载映射数据"""
        self._load_mapping()

    def get_item_name(self, item_id: str) -> str | None:
        """根据物品ID获取物品名字"""
        return self._mapping_data.get(item_id)

    def get_item_id(self, item_name: str) -> str | None:
        """根据物品名字获取物品ID"""
        return self._reverse_mapping.get(item_name)

    def get_all_items(self) -> dict[str, str]:
        """获取所有物品映射"""
        return self._mapping_data.copy()

    def get_all_item_names(self) -> list:
        """获取所有物品名字列表"""
        return list(self._reverse_mapping.keys())

    def get_all_item_ids(self) -> list:
        """获取所有物品ID列表"""
        return list(self._mapping_data.keys())

    def search_items(self, keyword: str) -> dict[str, str]:
        """搜索包含关键词的物品"""
        keyword = keyword.lower()
        results = {}

        # 搜索ID中包含关键词的物品
        for item_id, item_name in self._mapping_data.items():
            if keyword in item_id.lower() or keyword in item_name.lower():
                results[item_id] = item_name

        return results

    def get_mapping_info(self) -> dict[str, any]:
        """获取映射信息统计"""
        return {
            "total_items": len(self._mapping_data),
            "file_path": self.mapping_file_path,
            "file_exists": os.path.exists(self.mapping_file_path),
            "last_modified": os.path.getmtime(self.mapping_file_path)
            if os.path.exists(self.mapping_file_path)
            else None,
        }


# 全局实例，方便在插件中使用
item_mapping = ItemMapping()
