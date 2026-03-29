#!/usr/bin/env python3
"""兼容入口：封面报告后处理逻辑已迁至 lib.cover_postprocess。"""
from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from lib.cover_postprocess import waterfall_grade


__all__ = ["waterfall_grade"]
