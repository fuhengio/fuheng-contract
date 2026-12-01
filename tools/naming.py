# Copyright 2026 成都商盟互动科技有限公司
# SPDX-License-Identifier: Apache-2.0
"""契约对象到 K8s 资源的命名规则（参考实现，只依赖标准库）。"""
from __future__ import annotations

import hashlib


def namespace_for(kinds_doc: dict, tenant: str, project: str | None = None, env: str | None = None) -> str:
    """命名空间规则的参考实现，见 registry/kinds.yaml 的 mapping.namespace。"""
    ns_rule = kinds_doc["mapping"]["namespace"]
    if project is None:
        name = ns_rule["tenant_scope"].format(tenant=tenant)
    else:
        name = ns_rule["project_scope"].format(tenant=tenant, project=project, env=env or "prod")
    if len(name) <= ns_rule["max_length"]:
        return name
    ov = ns_rule["on_overflow"]
    digest = hashlib.sha256(name.encode()).hexdigest()[: ov["hash_chars"]]
    return name[: ov["keep"]].rstrip("-") + "-" + digest
