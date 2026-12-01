# Copyright 2026 成都商盟互动科技有限公司
# SPDX-License-Identifier: Apache-2.0
"""由契约生成 K8s CRD。

用法：
  python tools/gen_crd.py            生成到 crds/
  python tools/gen_crd.py --check    只检查 crds/ 是否与契约一致（持续集成用），不一致则失败

K8s 的结构化 schema 与 JSON Schema 2020-12 有差别，处理方式（M0 S3 的结论）：
  $ref / $defs              内联展开
  const                     改为只有一个值的 enum
  x-enum-ref 等自定义键      删除
  additionalProperties:false 删除；写入时一律使用严格字段校验来拒绝未声明字段（见 registry/kinds.yaml）
  uniqueItems               标量数组改为 x-kubernetes-list-type: set
  条件约束（allOf、if/then） 删除，改由下方 CEL_RULES 补回
  带结构的 oneOf/anyOf       删除，并让该节点保留未知字段，避免字段被 K8s 静默删除；结构由 CEL 与准入校验负责
"""
from __future__ import annotations

import copy
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "crds"
HEADER = ("# Copyright 2026 成都商盟互动科技有限公司\n# SPDX-License-Identifier: Apache-2.0\n"
          "# 由 tools/gen_crd.py 从契约生成，请勿手改。\n")

KINDS = yaml.safe_load((ROOT / "registry" / "kinds.yaml").read_text(encoding="utf-8"))
ENUMS = yaml.safe_load((ROOT / "registry" / "enums.yaml").read_text(encoding="utf-8"))
ROUTING = yaml.safe_load((ROOT / "registry" / "routing-matrix.yaml").read_text(encoding="utf-8"))
SCHEMAS = {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in (ROOT / "schemas").glob("*.schema.yaml")}
SCHEMA_OF = {"App": "app", "Data": "data", "Job": "job", "Route": "route", "Model": "model",
             "Policy": "policy", "Agent": "agent", "Credential": "credential"}

CLOUD_DENIED = [dc for dc, row in ROUTING["matrix"].items() if row["cloud"] == "deny"]
PROTO_MAP = "{" + ", ".join(f"'{m}': [{', '.join(repr(p) for p in ps)}]" for m, ps in ENUMS["model_protocols"].items()) + "}"


def rule(expr: str, msg: str) -> dict:
    return {"rule": expr, "message": msg}


# 路径 → CEL 规则。路径以 spec 为根，用点分隔。
CEL_RULES = {
    "App": {
        "source": [
            rule("self.type != 'repo' || has(self.repo)", "代码仓库来源必须给出 repo"),
            rule("self.type != 'image' || has(self.image)", "镜像来源必须给出 image"),
            rule("self.type != 'artifact' || (has(self.artifact) && has(self.runtime))", "制品来源必须给出 artifact 和 runtime"),
        ],
        "replicas": [rule("self.min <= self.max", "副本数下限不得大于上限")],
    },
    "Job": {
        "": [
            rule("self.type != 'cron' || (has(self.schedule) && has(self.source))", "定时任务必须给出 schedule 和 source"),
            rule("self.type != 'once' || has(self.source)", "一次性任务必须给出 source"),
            rule("self.type != 'workflow' || has(self.steps)", "工作流必须给出 steps"),
        ],
    },
    "Data": {
        "": [
            rule(f"self.protocol in {PROTO_MAP}[self.model]", "R1：该数据模型不支持此协议"),
            rule("!has(self.engine) || (has(self.instance) && self.instance == 'dedicated')", "R5：指定了引擎版本的对象必须使用独立实例"),
        ],
        "replicas": [rule("self.min <= self.max", "副本数下限不得大于上限")],
    },
    "Route": {
        "": [
            rule("self.type == 'http' || has(self.port)", "四层入口必须指定端口"),
            rule("self.type == 'http' || (!has(self.http) && !has(self.canary))", "四层入口不能带 HTTP 设置或灰度"),
        ],
        "http.tls": [rule("self.mode != 'custom' || has(self.certificate)", "自带证书时必须引用证书")],
    },
    "Model": {
        "": [
            rule("self.location != 'cloud' || (has(self.providers) && has(self.allowedDataClasses) && has(self.residency))",
                 "云端模型必须声明 providers、allowedDataClasses、residency"),
            rule("self.location != 'local' || has(self.local)", "本地模型必须给出 local"),
            rule("self.location != 'cloud' || !self.allowedDataClasses.exists(c, c in " + repr(CLOUD_DENIED) + ")",
                 "R6：云端模型不得接收 " + "、".join(CLOUD_DENIED) + " 分级的数据"),
            rule("self.location != 'cloud' || self.providers.all(p, p.regions.all(r, r in self.residency))",
                 "R10：供应商的地域必须全部在 residency 之内"),
        ],
    },
    "Plan": {
        # Q2：请求提交后不可修改；Q3 的一部分：批准一经写入不可更改
        "": [
            rule("self.requestedBy == oldSelf.requestedBy", "requestedBy 提交后不可修改"),
            rule("has(self.desired) == has(oldSelf.desired) && (!has(self.desired) || self.desired == oldSelf.desired)", "desired 提交后不可修改，请提交新的计划"),
            rule("has(self.delete) == has(oldSelf.delete) && (!has(self.delete) || self.delete == oldSelf.delete)", "delete 提交后不可修改，请提交新的计划"),
            rule("!has(oldSelf.approval) || (has(self.approval) && self.approval == oldSelf.approval)", "批准或驳回一经写入不可更改"),
        ],
    },
    "Policy": {
        "": [
            rule("self.type != 'model_routing' || has(self.default)", "模型路由策略必须给出 default"),
            rule("self.type != 'approval' || has(self.approvals)", "审批策略必须给出 approvals"),
            rule("self.type != 'quota' || has(self.limits)", "配额策略必须给出 limits"),
            rule("self.type != 'network' || has(self.allow)", "网络策略必须给出 allow"),
        ],
    },
}


def resolve(ref: str, current: str) -> tuple[dict, str]:
    fpart, _, frag = ref.partition("#")
    fname = fpart or current
    node = SCHEMAS[fname]
    for part in [x for x in frag.split("/") if x]:
        node = node[part]
    return node, fname


def convert(node, current: str, depth: int = 0):
    if depth > 40:
        raise RecursionError("schema 嵌套过深")
    if isinstance(node, list):
        return [convert(x, current, depth + 1) for x in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        target, fname = resolve(node["$ref"], current)
        merged = copy.deepcopy(target)
        merged.update({k: v for k, v in node.items() if k != "$ref"})
        return convert(merged, fname, depth + 1)

    out: dict = {}
    structural_union = False
    for k, v in node.items():
        if k in ("$schema", "$id", "$defs", "title") or (k.startswith("x-") and not k.startswith("x-kubernetes-")):
            continue
        if k == "const":
            out["enum"] = [v]
        elif k in ("if", "then", "else", "dependentRequired", "allOf", "not"):
            continue
        elif k in ("oneOf", "anyOf"):
            if all(isinstance(x, dict) and set(x) <= {"required"} for x in v):
                out[k] = copy.deepcopy(v)
                continue
            branches = [convert(x, current, depth + 1) for x in v]
            if all(b.get("type") == "object" and "properties" in b for b in branches):
                # 按类型区分的对象分支：字段取并集，父节点已声明的字段以父节点为准；
                # 各分支的必填约束改由 CEL_RULES 表达。分支间同名字段必须同构，否则报错
                merged_props = out.setdefault("properties", {})
                seen: dict = {}
                for b in branches:
                    for pk, pv in b["properties"].items():
                        if pk in node.get("properties", {}):
                            continue
                        if pk in seen and seen[pk] != pv:
                            raise ValueError(f"{current}：oneOf 分支里的字段 {pk} 同名不同构，K8s 无法表达，请在契约里改名")
                        seen[pk] = pv
                        merged_props.setdefault(pk, pv)
            else:
                structural_union = True
        elif k == "additionalProperties":
            if v is not False:
                out[k] = convert(v, current, depth + 1)
        elif k == "uniqueItems":
            if v:
                out["x-kubernetes-list-type"] = "set"
        elif k == "properties":
            out.setdefault(k, {}).update({pk: convert(pv, current, depth + 1) for pk, pv in v.items()})
        elif k == "items":
            out[k] = convert(v, current, depth + 1)
        else:
            out[k] = v

    if "type" not in out:
        if "properties" in out or structural_union:
            out["type"] = "object"
        elif "enum" in out:
            out["type"] = "integer" if all(isinstance(x, int) for x in out["enum"]) else "string"
        elif "items" in out:
            out["type"] = "array"
    if out.get("type") == "object" and (structural_union or ("properties" not in out and "additionalProperties" not in out)):
        out["x-kubernetes-preserve-unknown-fields"] = True
    if out.get("x-kubernetes-list-type") == "set" and out.get("items", {}).get("type") == "object":
        out["x-kubernetes-list-type"] = "atomic"
    return out


def attach_cel(spec: dict, kind: str) -> None:
    for path, rules in CEL_RULES.get(kind, {}).items():
        node = spec
        for part in [x for x in path.split(".") if x]:
            node = node["properties"][part]
        node["x-kubernetes-validations"] = rules


def status_schema(kind: str) -> dict:
    """状态字段来自 schemas/status.schema.yaml；还没定义的对象保留任意字段"""
    defs = SCHEMAS["status.schema.yaml"]["$defs"]
    key = kind.lower()
    if key not in defs:
        return {"type": "object", "x-kubernetes-preserve-unknown-fields": True}
    return convert(defs[key], "status.schema.yaml")


def plan_status() -> dict:
    """计划的 status：plan.schema.yaml 的计划文档，加上执行进度。字段由内核逐步写入，不设必填"""
    doc = {k: v for k, v in SCHEMAS["plan.schema.yaml"]["properties"].items() if k not in ("apiVersion", "kind")}
    node = convert({"type": "object", "properties": doc}, "plan.schema.yaml")
    extra = convert(SCHEMAS["planrequest.schema.yaml"]["$defs"]["execution"], "planrequest.schema.yaml")
    node["properties"].update(extra["properties"])
    return node


def all_kinds() -> dict:
    return {**KINDS["kinds"], **KINDS.get("system_kinds", {})}


def crd_for(kind: str) -> dict:
    if kind == "Plan":
        root = {k: v for k, v in SCHEMAS["planrequest.schema.yaml"].items() if k not in ("$defs",)}
        spec = convert(root, "planrequest.schema.yaml")
        status = plan_status()
        columns = [
            {"name": "Status", "type": "string", "jsonPath": ".status.status"},
            {"name": "Risk", "type": "string", "jsonPath": ".status.risk.level"},
            {"name": "Approval", "type": "string", "jsonPath": ".status.approval.mode"},
            {"name": "Age", "type": "date", "jsonPath": ".metadata.creationTimestamp"},
        ]
    else:
        fname = f"{SCHEMA_OF[kind]}.schema.yaml"
        spec = convert(SCHEMAS[fname]["properties"]["spec"], fname)
        status = status_schema(kind)
        columns = [
            {"name": "Phase", "type": "string", "jsonPath": ".status.phase"},
            {"name": "Age", "type": "date", "jsonPath": ".metadata.creationTimestamp"},
        ]
    attach_cel(spec, kind)
    names = all_kinds()[kind]
    group = KINDS["group"]
    return {
        "apiVersion": "apiextensions.k8s.io/v1",
        "kind": "CustomResourceDefinition",
        "metadata": {"name": f"{names['plural']}.{group}"},
        "spec": {
            "group": group,
            "names": {"kind": kind, "plural": names["plural"], "singular": names["singular"],
                      "listKind": f"{kind}List", "shortNames": names["shortNames"], "categories": ["fuheng"]},
            "scope": "Namespaced",
            "versions": [{
                "name": KINDS["version"], "served": True, "storage": True,
                "subresources": {"status": {}},
                "additionalPrinterColumns": columns,
                "schema": {"openAPIV3Schema": {
                    "type": "object",
                    "properties": {
                        "apiVersion": {"type": "string"},
                        "kind": {"type": "string"},
                        "metadata": {"type": "object"},
                        "spec": spec,
                        "status": status,
                    },
                    "required": ["spec"],
                }},
            }],
        },
    }


def render(kind: str) -> str:
    return HEADER + yaml.safe_dump(crd_for(kind), allow_unicode=True, sort_keys=False, width=200)


def main() -> int:
    check = "--check" in sys.argv
    OUT.mkdir(exist_ok=True)
    expected = {f"{all_kinds()[k]['plural']}.{KINDS['group']}.yaml": render(k) for k in all_kinds()}
    stale = []
    for name, text in expected.items():
        path = OUT / name
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(name)
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
    extra = sorted(p.name for p in OUT.glob("*.yaml") if p.name not in expected)
    if check:
        if stale or extra:
            print("crds/ 与契约不一致，请运行 python tools/gen_crd.py")
            for n in stale + extra:
                print("  " + n)
            return 1
        print(f"crds/ 与契约一致（{len(expected)} 个 CRD）")
        return 0
    for n in extra:
        (OUT / n).unlink()
    print(f"已生成 {len(expected)} 个 CRD 到 crds/")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
