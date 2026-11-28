"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, cross_module, tooling_handover

# Register fixed /api/cross and /api/tooling-handovers paths before
# /api/{module}/{entry_id}, so dynamic routes never shadow them.
ROUTERS = [cross_module, tooling_handover, resource]
