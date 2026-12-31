"""granpack: 轻量级颗粒堆积生成引擎（第 1 周主线：重力弹道沉积）。"""

from .deposit import DepositionResult, deposit
from .params import (
    DEFAULT_CANDIDATES,
    METHOD,
    SUPPORTED_SCHEMA,
    DepositionParams,
    ParamError,
    RadiusSpec,
    load_params,
    parse_params,
)

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_CANDIDATES",
    "DepositionParams",
    "DepositionResult",
    "METHOD",
    "ParamError",
    "RadiusSpec",
    "SUPPORTED_SCHEMA",
    "__version__",
    "deposit",
    "load_params",
    "parse_params",
]
