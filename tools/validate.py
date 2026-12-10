# Copyright 2026 成都商盟互动科技有限公司
# SPDX-License-Identifier: Apache-2.0

"""符衡契约（Fuheng Contract）v0 自检。

检查七件事：
  1. 注册表自身一致（枚举、能力目录、动作类别、路由矩阵、可行组合互相对得上，且不低于安全底线）
  2. schema 里每个带 x-enum-ref 的枚举与 registry/enums.yaml 完全一致
  3. examples/valid 下的每个文件通过 schema 校验和语义规则
  4. examples/invalid 下的每个文件在它第一行声明的那一层失败
  5. examples/routing-cases.yaml 的每个用例，按路由求值的参考实现得出预期结果
  6. 变异自检：故意把注册表改松，确认第 1 步能发现
  7. 每个 YAML、Python、proto 源文件开头都有 Apache 2.0 许可声明

本脚本是规范的自检工具，也是语义规则和路由求值的参考实现；它不是内核。
内核的准入校验和运行时必须实现同样的规则（见 conformance/assertions.yaml 的 kernel_assertions）。

用法：python tools/validate.py          （在仓库根目录下运行）
依赖：PyYAML、jsonschema（含 referencing）
"""
from __future__ import annotations

import pathlib
import re
import sys

import yaml
from jsonschema import Draft202012Validator

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from naming import namespace_for  # noqa: E402
from referencing import Registry, Resource

ROOT = pathlib.Path(__file__).resolve().parent.parent

KIND_TO_SCHEMA = {
    "App": "app", "Data": "data", "Model": "model", "Job": "job", "Route": "route",
    "Policy": "policy", "Agent": "agent", "Credential": "credential",
    "Provider": "provider", "Plan": "plan",
    "MeteringEvent": "records", "AuditRecord": "records",
    "Package": "package", "Entitlement": "entitlement",
}
RISK_ORDER = {"low": 0, "mid": 1, "high": 2}
APPROVAL_ORDER = {"auto": 0, "policy": 1, "human": 2}

# 路由矩阵的最低严格程度。写在校验器里而不是注册表里：注册表可以比它更严，不能更松。
# 改动这里属于放宽安全规则，需审批人单独批准（见 README 的版本规则）。
MATRIX_FLOOR = {
    "public":       {"cloud": "allow",           "external_harness": "allow",       "semantic_cache": "allow"},
    "internal":     {"cloud": "allow_residency", "external_harness": "allow_quota", "semantic_cache": "allow"},
    "confidential": {"cloud": "deny",            "external_harness": "deny",        "semantic_cache": "deny"},
    "personal":     {"cloud": "deny",            "external_harness": "deny",        "semantic_cache": "deny"},
}
MATRIX_COLUMN_ENUM = {"cloud": "route_cloud", "local": "route_local",
                      "external_harness": "route_external_harness", "semantic_cache": "route_cache"}
RECOVERY_WHITELIST = ["recover.failover", "recover.replenish_replica", "recover.restart"]


def load(path: pathlib.Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class Checker:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.passed = 0
        reg = ROOT / "registry"
        self.enums_doc = load(reg / "enums.yaml")
        self.enums = self.enums_doc["enums"]
        self.model_protocols = self.enums_doc["model_protocols"]
        self.capabilities = {c["id"]: c for c in load(reg / "capabilities.yaml")["capabilities"]}
        self.actions_doc = load(reg / "action-classes.yaml")
        self.actions = {c["id"]: c for c in self.actions_doc["classes"]}
        self.routing = load(reg / "routing-matrix.yaml")
        self.feasibility = load(reg / "feasibility.yaml")
        self.marketplace = load(reg / "marketplace.yaml")
        self.kinds_doc = load(reg / "kinds.yaml")
        self.assertions = load(ROOT / "conformance" / "assertions.yaml")

        self.schemas = {}
        resources = []
        for path in sorted((ROOT / "schemas").glob("*.schema.yaml")):
            doc = load(path)
            self.schemas[path.name.removesuffix(".schema.yaml")] = doc
            resources.append((doc["$id"], Resource.from_contents(doc)))
        self.registry = Registry().with_resources(resources)

    # ---------- 记录结果 ----------
    def expect(self, cond: bool, msg: str) -> None:
        if cond:
            self.passed += 1
        else:
            self.errors.append(msg)

    def fail(self, msg: str) -> None:
        self.errors.append(msg)

    # ================= 1. 注册表自身一致 =================
    def check_registries(self) -> None:
        self._check_enums_and_capabilities()
        self._check_actions()
        self._check_routing()
        self._check_feasibility()
        self._check_assertions()
        self._check_marketplace()
        self._check_kinds()

    def _check_enums_and_capabilities(self) -> None:
        e = self.enums
        for key, values in e.items():
            self.expect(len(values) == len(set(values)), f"enums.{key} 有重复值")
        self.expect(set(self.model_protocols) == set(e["data_model"]), "model_protocols 的键与 data_model 枚举不一致")
        for model, protos in self.model_protocols.items():
            for p in protos:
                self.expect(p in e["data_protocol"], f"model_protocols.{model} 含未登记的协议 {p}")
        used = {p for ps in self.model_protocols.values() for p in ps}
        self.expect(used == set(e["data_protocol"]), "data_protocol 中有未被任何模型使用的协议")
        for model in e["data_model"]:
            self.expect(f"data.{model}" in self.capabilities, f"能力目录缺少 data.{model}")
        for cid, cap in self.capabilities.items():
            for lv in cap["levels"]:
                self.expect(lv in e["conformance_level"], f"能力 {cid} 的级别 {lv} 未登记")

    def _check_actions(self) -> None:
        e, doc = self.enums, self.actions_doc
        names = set()
        for cid, c in self.actions.items():
            self.expect(c["kind"] in e["action_kind"], f"动作 {cid} 的 kind 无效")
            self.expect(c["risk_level"] in e["risk_level"], f"动作 {cid} 的 risk_level 无效")
            self.expect(c["approval"] in e["approval_mode"], f"动作 {cid} 的 approval 无效")
            self.expect(c["reversibility"] in e["reversibility"], f"动作 {cid} 的 reversibility 无效")
            self.expect(c["plan_required"] == (c["kind"] == "change"), f"动作 {cid}: 只有 change 类必须走计划，且必须走")
            if c["risk_level"] == "high":
                self.expect(c["approval"] == "human", f"动作 {cid}: 高风险动作必须人确认（安全底线 SF06）")
            if c["reversibility"] != "reversible":
                self.expect(c["approval"] == "human", f"动作 {cid}: 不可完全回滚的动作必须人确认")
            if c["kind"] == "change":
                self.expect(c["approval"] != "auto", f"动作 {cid}: 改变期望状态的动作不得默认自动批准")
                self.expect("standard_action" not in c, f"动作 {cid}: 走计划的类别不规定标准动作名")
            else:
                self.expect(c["reversibility"] == "reversible", f"动作 {cid}: 不走计划的动作必须可回滚")
                self.expect(c["risk_level"] != "high", f"动作 {cid}: 不走计划的动作不得为高风险")
                bounds = c.get("bounds") or {}
                self.expect(isinstance(bounds.get("max_per_object_per_hour"), int) and bounds["max_per_object_per_hour"] > 0,
                            f"动作 {cid}: 不走计划的动作必须有频率上限")
                std = c.get("standard_action") or {}
                self.expect(bool(std.get("name")) and isinstance(std.get("params"), list),
                            f"动作 {cid}: 不走计划的动作必须由平台规定动作名和参数")
                self.expect(std.get("name") not in names, f"动作 {cid}: 标准动作名重复")
                names.add(std.get("name"))
        recovery = sorted(cid for cid, c in self.actions.items() if c["kind"] == "recovery")
        self.expect(recovery == RECOVERY_WHITELIST, f"恢复类白名单应只有三种，实际为 {recovery}")
        fo = self.actions.get("recover.failover", {})
        self.expect(len(fo.get("kernel_prechecks", [])) >= 3 and len(fo.get("post_checks", [])) >= 1,
                    "recover.failover 必须有内核的事前核对和事后核对")

        # 对象变更到动作类别的对应：只能指向存在、且必须走计划的类别
        cc = doc["change_classes"]
        for kind, ops in cc.items():
            if kind == "field_changes":
                for o in ops:
                    self.expect(o["kind"] in e["kind"] and o["class"] in self.actions and self.actions[o["class"]]["plan_required"],
                                f"change_classes.field_changes 指向无效种类或类别 {o}")
                continue
            if kind == "overrides":
                for o in ops:
                    self.expect(o["class"] in self.actions and self.actions[o["class"]]["plan_required"], f"change_classes.overrides 指向无效类别 {o['class']}")
                continue
            self.expect(kind == "default" or kind in e["kind"], f"change_classes 里的 {kind} 不是对象种类")
            self.expect(set(ops) == set(e["change_op"]), f"change_classes.{kind} 必须覆盖 create、update、delete")
            for op, cls in ops.items():
                self.expect(cls in self.actions and self.actions[cls]["plan_required"], f"change_classes.{kind}.{op} 指向无效类别 {cls}")
        self.expect(cc["Data"]["delete"] != "data.delete", "删除 Data 对象默认只释放实例、保留数据，不能直接对应 data.delete")
        self.expect(doc.get("envless_plan_env") == "prod", "没有环境的计划必须按 prod 判定审批方式")

        pd = doc.get("policy_default", {})
        self.expect(set(pd) == set(e["env"]), "policy_default 未覆盖全部环境")
        self.expect(pd.get("prod") == "human", "生产环境中 approval 为 policy 的动作，默认必须人确认")

        self.expect(len(doc.get("auto_forbidden_effects", [])) >= 7, "auto_forbidden_effects 条目不全")
        self.expect(len(doc.get("auto_post_checks", [])) >= 5, "auto_post_checks 条目不全")
        self.expect(len(doc.get("tunable_forbidden_patterns", [])) >= 5, "tunable_forbidden_patterns 条目不全")

        cu = doc["cumulative"]
        self.expect(cu.get("enforced_by") == "kernel" and cu.get("on_escalate") == "queue_for_human", "累计规则必须由内核执行，升级后挂起等待人确认")
        self.expect(set(cu["weights"]) == set(e["risk_level"]), "累计权重未覆盖全部风险等级")
        self.expect(cu["weights"]["low"] >= 1 and cu["weights"]["high"] >= cu["escalate_at"],
                    "累计权重无效：低风险动作必须计分，单个高风险动作必须直接达到阈值")
        self.expect(all(x.get("env") not in (None, "prod") and x.get("op") == "create" for x in cu.get("exempt", [])),
                    "累计豁免只能是非生产环境里的新建")
        ah = doc.get("always_human", [])
        self.expect(any(x.get("class") == "data.release" and x.get("op") == "delete" and x.get("kind") == "Data" for x in ah),
                    "删除 Data（data.release）必须列在 always_human 里：有数据或无法确认是否为空时一律人确认（G-03）")
        for x in ah:
            self.expect(x.get("class") in self.actions and self.actions[x["class"]]["plan_required"], f"always_human 指向无效类别 {x.get('class')}")
            self.expect(x.get("unless") in (None, "confirmed_empty"), f"always_human 的例外只能是 confirmed_empty，实际为 {x.get('unless')}")
            self.expect(set(x) <= {"class", "kind", "op", "unless", "field"}, f"always_human 条目有未知的键：{sorted(set(x))}")
            self.expect("field" not in x or (x.get("op") == "update" and isinstance(x["field"], str) and x["field"]),
                        f"always_human 里带 field 的条目只能用于修改（op: update）：{x}")
        self.expect(any(x.get("class") == "data.update" and x.get("kind") == "Data" and x.get("field") == "engine.version" for x in ah),
                    "修改 Data 的 engine.version 必须列在 always_human 里：有数据时换引擎版本一律人确认（H3 第 9 轮 A3，KN-21）")
        self.expect(not any(x.get("op") == "delete" for x in cu.get("exempt", [])), "累计豁免不得包含删除")

        un = doc["unattended"]
        self.expect(un.get("allow_when_effective_approval") == "auto", "无人值守只能执行实际生效审批方式为 auto 的动作")
        self.expect("change" not in un["allowed_kinds"], "无人值守期间不得允许 change 类动作")
        self.expect(un.get("on_human_required") == "queue", "无人值守期间需人确认的动作必须挂起排队")
        self.expect(set(un["allowed_kinds"]) <= set(un["post_review_required_for"]), "无人值守期间允许的每一类动作都必须事后复核")

    def _check_routing(self) -> None:
        e, r = self.enums, self.routing
        m = r["matrix"]
        self.expect(set(m) == set(e["data_class"]), "路由矩阵的行与 data_class 枚举不一致")
        for dc, row in m.items():
            self.expect(set(row) == set(MATRIX_COLUMN_ENUM), f"路由矩阵 {dc} 行的列不全")
            for col, enum_key in MATRIX_COLUMN_ENUM.items():
                value = row.get(col)
                if value not in e[enum_key]:
                    self.fail(f"路由矩阵 {dc}.{col} 的取值 {value} 未登记在 enums.{enum_key}")
                    continue
                self.passed += 1
                floor = MATRIX_FLOOR.get(dc, {}).get(col)
                if floor is not None:
                    order = e[enum_key]
                    self.expect(order.index(value) >= order.index(floor),
                                f"路由矩阵 {dc}.{col} 为 {value}，低于最低严格程度 {floor}")
            # 每一级都必须有合法去向：本地永远允许
            self.expect(row.get("local") == "allow", f"路由矩阵 {dc}.local 必须为 allow，否则该分级没有任何合法去向")
            if row.get("cloud") == "deny":
                self.expect(row.get("external_harness") == "deny" and row.get("semantic_cache") == "deny",
                            f"{dc} 不能走云端，也就不能返回外部 Harness 或进缓存")
        for dc in ("confidential", "personal"):
            self.expect(dc not in r["non_sensitive"], f"{dc} 不得列为非敏感")
        for dc in r["non_sensitive"]:
            self.expect(m[dc]["cloud"] != "deny", f"{dc} 被列为非敏感但不能走云端")
        for col, enum_key in MATRIX_COLUMN_ENUM.items():
            self.expect(set(r["definitions"][col]) == set(e[enum_key]), f"definitions.{col} 未给出每个取值的含义")

        self.expect(r["on_local_unavailable"] == "reject", "本地不可用时必须拒绝，不得改发云端")
        ev = r["evaluation"]
        self.expect(ev["matrix_precedence"] == "final", "矩阵必须是最终裁决")
        self.expect(ev["class_of_request"] == "highest", "一次调用涉及多级数据时必须按最高一级")
        self.expect(ev["on_local_unavailable"] == "reject" and ev["on_cloud_not_allowed"] == "fallback_local", "求值规则无效")
        self.expect(r["unresolved_as"] == e["data_class"][-1] and r["classification"]["unresolved_as"] == r["unresolved_as"],
                    "无法解析时应按最高敏感级处理")
        cl = r["classification"]
        self.expect(cl["inferred_by_agent"] == "conservative" and cl["user_confirmation_required"] is True
                    and cl["import_requires_explicit_class"] is True, "分级的确定方式不得放松")
        eh = r["external_harness"]
        self.expect(isinstance(eh.get("default_egress_bytes_per_session"), int) and eh["default_egress_bytes_per_session"] > 0,
                    "外部 Harness 必须有默认出站上限，没有配额策略时不得不限")
        self.expect(set(eh.get("deny_returns", [])) <= {"status", "count"}, "external_harness 为 deny 时只能返回成败和条数")
        every = {"result", "log", "event_message", "container_message", "error"}
        self.expect(set(eh.get("applies_to", [])) >= every, "external_harness 的规则须管到日志、事件说明、容器说明和出错说明（G-06）")
        self.expect(set(eh.get("egress_counts", [])) >= every, "出错说明等返回同样计入会话出站量（G-06）")
        self.expect(set(r["default_route"]) == set(e["deployment_form"]), "default_route 未覆盖全部部署形态")
        self.expect(r["default_route"]["private_offline"] == "local", "离线形态默认路由必须是本地")
        for key in ("tenant", "provider", "model_version", "data_class"):
            self.expect(key in r["semantic_cache_key"], f"语义缓存键缺少 {key}")
        self.expect("rule" in r.get("backup_destination", {}), "缺少备份去向规则")

    def _check_feasibility(self) -> None:
        e, f, r = self.enums, self.feasibility, self.routing
        self.expect(set(f["size_profiles"]) == set(e["size_profile"]), "size_profiles 与枚举不一致")
        self.expect(set(f["deployment_forms"]) == set(e["deployment_form"]), "deployment_forms 与枚举不一致")
        for name, sp in f["size_profiles"].items():
            for lv in sp["isolation_levels"]:
                self.expect(lv in e["isolation_level"], f"{name} 的隔离等级 {lv} 未登记")
            self.expect(sp["sandbox"] in e["sandbox_kind"] and sp["sandbox"] != "none", f"{name} 必须有强隔离沙箱（安全底线 SF04）")
            if not sp["multi_customer"]:
                self.expect(sp["isolation_levels"] == ["shared"], f"{name} 只服务一个单位，隔离等级应只有 shared")
        for name, df in f["deployment_forms"].items():
            for s in df["allowed_sizes"]:
                self.expect(s in e["size_profile"], f"{name} 的档位 {s} 未登记")
            self.expect(df["default_isolation"] in e["isolation_level"], f"{name} 的默认隔离等级无效")
        for s in f["deployment_forms"]["private_offline"]["allowed_sizes"]:
            self.expect(f["size_profiles"][s]["local_inference"], f"离线形态允许了不能跑本地模型的档位 {s}")

        # 联合表：由矩阵和档位能力重新推导，与文件中的表逐格比对
        table = f.get("ai_availability", {})
        self.expect(set(table) == set(e["deployment_form"]), "ai_availability 未覆盖全部部署形态")
        for form, df in f["deployment_forms"].items():
            self.expect(set(table.get(form, {})) == set(df["allowed_sizes"]), f"ai_availability.{form} 的档位与 allowed_sizes 不一致")
            for size in df["allowed_sizes"]:
                for dc in e["data_class"]:
                    actual = table.get(form, {}).get(size, {}).get(dc)
                    self.expect(actual == self.derive_availability(form, size, dc),
                                f"ai_availability.{form}.{size}.{dc} 为 {actual}，按矩阵推导应为 {self.derive_availability(form, size, dc)}")
        self.expect(any("本地模型" in d["item"] for d in f["degradable"]), "告知项里缺少\"没有本地模型时敏感数据的模型调用被拒绝\"")
        self.expect(len(f["security_floor"]) >= 6, "安全底线条目不全")

    def derive_availability(self, form: str, size: str, dc: str) -> str:
        default = self.routing["default_route"][form]
        cloud_ok = self.routing["matrix"][dc]["cloud"] != "deny"
        if default == "local":
            return "local"
        if cloud_ok:
            return "cloud"
        return "local_if_installed" if self.feasibility["size_profiles"][size]["local_inference"] else "reject"

    def _check_assertions(self) -> None:
        e = self.enums
        items = self.assertions["assertions"]
        ids = [a["id"] for a in items] + [a["id"] for a in self.assertions.get("kernel_assertions", [])]
        self.expect(len(ids) == len(set(ids)), "断言编号有重复")
        for a in items:
            self.expect(a["level"] in e["conformance_level"], f"断言 {a['id']} 的级别无效")
        hosted_parts = {a["part"] for a in items if a["level"] == "hosted"}
        for part in ("lifecycle", "backup", "observability", "security", "actions"):
            self.expect(part in hosted_parts, f"托管级缺少 {part} 部分的断言")
        self.expect("data" not in hosted_parts, "托管级不应要求数据部分（变更数据流、分支等）")
        actions_hosted = all(a["level"] == "hosted" for a in items if a["part"] == "actions")
        self.expect(actions_hosted, "运维动作部分的断言必须全部是托管级：自动执行的动作不分合规级别")
        self.expect(len(self.assertions.get("kernel_assertions", [])) >= 10, "缺少内核一侧的断言")

    def _check_kinds(self) -> None:
        k = self.kinds_doc
        self.expect(set(k["kinds"]) == set(self.enums["kind"]), "kinds.yaml 未覆盖全部对象种类")
        plurals = [v["plural"] for v in k["kinds"].values()]
        self.expect(len(plurals) == len(set(plurals)), "对象的复数名有重复")
        shorts = [s for v in k["kinds"].values() for s in v["shortNames"]]
        self.expect(len(shorts) == len(set(shorts)), "对象的简称有重复")
        self.expect(all(s.startswith("f") for s in shorts), "简称必须以 f 开头")
        self.expect("Secret" not in k["kinds"], "不得使用与 K8s 自带资源同名且涉及凭证的 Secret")
        self.expect(k["mapping"]["field_validation"] == "Strict", "写入 K8s 必须使用严格字段校验")
        # 命名空间规则的参考实现与用例
        a = namespace_for(self.kinds_doc, "acme", "demo", "prod")
        self.expect(a == "f-acme-demo-prod", f"命名空间规则错误：{a}")
        self.expect(namespace_for(self.kinds_doc, "acme") == "f-acme", "租户作用域的命名空间错误")
        long1 = namespace_for(self.kinds_doc, "t" * 40, "p" * 40, "prod")
        long2 = namespace_for(self.kinds_doc, "t" * 40, "p" * 41, "prod")
        self.expect(len(long1) <= 63 and len(long2) <= 63, "超长命名空间未截断到 63 个字符以内")
        self.expect(long1 != long2, "两个不同的超长名称截断后相同")
        self.expect(namespace_for(self.kinds_doc, "t" * 40, "p" * 40, "prod") == long1, "截断结果不稳定")
        self.expect(re.fullmatch(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?", long1) is not None, f"截断后不是合法的命名空间名：{long1}")
        # 依赖注入的环境变量：协议必须存在，URL 模板只能引用已注入的键
        dep = k["mapping"]["dependency_env"]
        self.expect("{NAME}" in dep["prefix"], "dependency_env.prefix 必须含 {NAME}")
        for proto, rule in dep["by_protocol"].items():
            self.expect(proto in self.enums["data_protocol"], f"dependency_env 里的协议 {proto} 不在 data_protocol 枚举中")
            placeholders = set(re.findall(r"\{([A-Z_]+)\}", rule.get("url", "")))
            self.expect(placeholders <= set(rule["keys"]), f"dependency_env.{proto}.url 引用了未注入的键 {placeholders - set(rule['keys'])}")
            self.expect("PASSWORD" in rule["keys"], f"dependency_env.{proto} 必须注入 PASSWORD")

    def _check_marketplace(self) -> None:
        e, m = self.enums, self.marketplace
        self.expect(set(m["package_kinds"]) == set(e["package_kind"]), "package_kinds 与枚举不一致")
        for kind, pk in m["package_kinds"].items():
            for key in ("install_action", "upgrade_action", "uninstall_action"):
                cls = self.actions.get(pk[key])
                self.expect(cls is not None and cls["kind"] == "change", f"{kind} 包的 {key} 必须是走计划的动作类别")
        self.expect(m["package_kinds"]["app"]["install_scope"] == "tenant", "应用包只能装进租户")
        self.expect(self.actions["package.install_capability"]["approval"] == "human", "安装能力包必须人确认")
        self.expect(set(m["tiers"]) == set(e["trust_tier"]), "tiers 与枚举不一致")
        order = e["trust_tier"]
        for kind in e["package_kind"]:
            self.expect(set(m["min_tier"][kind]) == set(e["env"]), f"min_tier.{kind} 未覆盖全部环境")
            for env, tier in m["min_tier"][kind].items():
                self.expect(tier in order, f"min_tier.{kind}.{env} 无效")
        self.expect(order.index(m["min_tier"]["capability"]["prod"]) >= order.index("verified"),
                    "生产环境不得安装社区级的能力包")
        self.expect(len(m["admission_checks"]) >= 10, "准入检查条目不全")
        self.expect(m["app_permission_ceiling"]["scope"] == "tenant" and len(m["app_permission_ceiling"]["forbidden"]) >= 4,
                    "应用包的权限上限不得放松")
        ent = m["entitlement"]
        self.expect(ent["verification"] == "offline_signature" and ent["phone_home_required"] is False,
                    "授权必须能离线校验，不得要求连回应用市场")
        ex = ent["on_expiry"]
        self.expect(ex["running_instances"] == "continue", "授权到期不得影响已在运行的业务")
        self.expect(ex["data_export"] == "always_allowed", "授权到期后数据仍必须可以导出")
        self.expect(ex["new_install"] == "deny" and ex["upgrade"] == "deny", "授权到期后不得安装和升级")
        self.expect(m["uninstall"]["keep_data_by_default"] is True, "卸载默认必须保留数据")
        self.expect("offline_bundle" in {s["id"] for s in m["sources"]}, "包的来源必须包含离线包")
        ref = m.get("reference_set", {})
        covered = {p["capability"] for p in ref.get("packages", [])}
        for cap in ("data.relational", "data.object", "data.kv", "net.ingress"):
            self.expect(cap in covered, f"参考能力包缺少 {cap}，开源版将无法独立运行")
        for p in ref.get("packages", []):
            cap = self.capabilities.get(p["capability"])
            self.expect(cap is not None and p["level"] in cap["levels"], f"参考包 {p['name']} 的能力或级别无效")
        for cap in ref.get("substrate", []):
            self.expect(cap in self.capabilities, f"底座能力 {cap} 不在能力目录内")

    # ================= 2. schema 枚举与注册表一致 =================
    def check_schema_enums(self) -> None:
        def walk(node, where: str) -> None:
            if isinstance(node, dict):
                ref = node.get("x-enum-ref")
                if ref is not None:
                    if ref not in self.enums:
                        self.fail(f"{where}: x-enum-ref 指向不存在的枚举 {ref}")
                    else:
                        self.expect(node.get("enum") == self.enums[ref], f"{where}: 枚举与 enums.{ref} 不一致")
                for k, v in node.items():
                    walk(v, f"{where}/{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{where}/{i}")

        for name, doc in self.schemas.items():
            Draft202012Validator.check_schema(doc)
            walk(doc, name)

    # ================= schema 校验 =================
    def schema_errors(self, doc) -> list[str]:
        kind = doc.get("kind") if isinstance(doc, dict) else None
        if kind not in KIND_TO_SCHEMA:
            return [f"未知的 kind: {kind}"]
        validator = Draft202012Validator(self.schemas[KIND_TO_SCHEMA[kind]], registry=self.registry)
        return [f"{'/'.join(map(str, err.absolute_path)) or '(根)'}: {err.message}"
                for err in sorted(validator.iter_errors(doc), key=lambda x: list(x.absolute_path))]

    # ================= 语义规则 =================
    def semantic_errors(self, doc) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        kind, spec = doc["kind"], doc.get("spec") or {}
        cloud_denied = {dc for dc, row in self.routing["matrix"].items() if row["cloud"] == "deny"}

        if kind == "Data":
            if spec["protocol"] not in self.model_protocols[spec["model"]]:
                out.append(("R1", f"{spec['model']} 模型不支持 {spec['protocol']} 协议"))
            if "engine" in spec and spec.get("instance", "shared") != "dedicated":
                out.append(("R5", "指定了引擎版本的对象必须使用独立实例"))

        elif kind == "Policy":
            if spec["type"] == "model_routing":
                for rule in spec.get("rules", []):
                    classes = set(rule["when"].get("data_class", []))
                    if rule["use"] == "cloud" and classes & cloud_denied:
                        out.append(("R2", f"不得把 {sorted(classes & cloud_denied)} 路由到云端"))
            elif spec["type"] == "approval":
                for rule in spec["approvals"]:
                    cls = self.actions.get(rule["actionClass"])
                    if cls is None:
                        out.append(("R4", f"未知的动作类别 {rule['actionClass']}"))
                    elif APPROVAL_ORDER[rule["require"]] < APPROVAL_ORDER[cls["approval"]]:
                        out.append(("R7", f"{rule['actionClass']} 的审批要求不能从 {cls['approval']} 放宽到 {rule['require']}"))

        elif kind == "Model":
            if spec["location"] == "cloud":
                bad = set(spec.get("allowedDataClasses", [])) & cloud_denied
                if bad:
                    out.append(("R6", f"云端模型不得接收 {sorted(bad)}"))
                residency = set(spec.get("residency", []))
                for p in spec.get("providers", []):
                    outside = set(p.get("regions", [])) - residency
                    if outside:
                        out.append(("R10", f"供应商 {p['provider']} 的地域 {sorted(outside)} 不在 residency 之内"))

        elif kind == "Agent":
            if spec["type"] == "operations" and doc["metadata"].get("scope") != "platform":
                out.append(("R8", "operations 类型的 Agent 只能在平台作用域"))

        elif kind == "Provider":
            cap = self.capabilities.get(spec["implements"]["capability"])
            if cap is None:
                out.append(("R3", f"未知的能力 {spec['implements']['capability']}"))
            elif spec["conformance"]["level"] not in cap["levels"]:
                out.append(("R9", f"能力 {cap['id']} 不允许 {spec['conformance']['level']} 级"))
            has_tune = False
            for action in spec["actions"]:
                cls = self.actions.get(action["class"])
                if cls is None:
                    out.append(("R4", f"未知的动作类别 {action['class']}"))
                    continue
                if cls["kind"] == "change":
                    if "paramsSchema" not in action:
                        out.append(("R12", f"动作 {action['name']} 走计划，必须给出 paramsSchema"))
                else:
                    std = cls["standard_action"]["name"]
                    if action["name"] != std:
                        out.append(("R12", f"类别 {action['class']} 不走计划，动作名必须是平台规定的 {std}，不能是 {action['name']}"))
                    if "paramsSchema" in action:
                        out.append(("R12", f"类别 {action['class']} 的参数由平台规定，不得自带 paramsSchema"))
                has_tune = has_tune or action["class"] == "tune.parameter"
            patterns = self.actions_doc["tunable_forbidden_patterns"]
            tunables = spec.get("tunables", [])
            for t in tunables:
                hit = [p for p in patterns if re.search(p, t["name"], re.I)]
                if hit:
                    out.append(("R11", f"可调参数 {t['name']} 匹配禁止的模式 {hit}"))
            if has_tune and not tunables:
                out.append(("R11", "声明了 tune.parameter 动作却没有 tunables 清单"))

        elif kind == "Plan":
            approval = doc["approval"]
            approved_states = {"approved", "executing", "succeeded", "failed", "rolling_back", "rolled_back", "frozen"}
            is_approved = doc["status"] in approved_states
            if is_approved and approval.get("approvedHash") != doc["hash"]:
                out.append(("P1", "批准的哈希与计划哈希不一致"))
            if not doc["cost"]["priced"] and "monthlyDelta" in doc["cost"]:
                out.append(("P2", "没有价目表时不得给出金额"))
            weights = self.actions_doc["cumulative"]["weights"]
            exempt = {(x["env"], x["op"]) for x in self.actions_doc["cumulative"].get("exempt", [])}
            env = doc["scope"].get("env")
            ops = {(c["object"]["kind"], c["object"]["name"]): c["op"] for c in doc["changes"]}
            top_risk, top_approval, score = 0, 0, 0
            for step in doc["steps"]:
                cls = self.actions.get(step["actionClass"])
                if cls is None:
                    out.append(("P4", f"未知的动作类别 {step['actionClass']}"))
                    continue
                if not cls["plan_required"]:
                    out.append(("P4", f"{step['actionClass']} 不走计划，不应出现在计划步骤里"))
                top_risk = max(top_risk, RISK_ORDER[cls["risk_level"]])
                top_approval = max(top_approval, APPROVAL_ORDER[cls["approval"]])
                if (env, ops.get((step["object"]["kind"], step["object"]["name"]))) not in exempt:
                    score += weights[cls["risk_level"]]
                if cls["reversibility"] != "reversible" and approval["mode"] != "human":
                    out.append(("P3", f"步骤 {step['id']}（{step['actionClass']}）不可完全回滚，计划必须人确认"))
            if RISK_ORDER[doc["risk"]["level"]] < top_risk:
                out.append(("P5", "计划的风险等级低于步骤中最高的"))
            if APPROVAL_ORDER[approval["mode"]] < top_approval:
                out.append(("P6", "计划的审批方式弱于步骤动作类别的要求"))
            if is_approved and approval["mode"] == "human" and approval.get("approvedBy", {}).get("type") != "human":
                out.append(("P6", "需人确认的计划必须由人批准"))
            risk = doc["risk"]
            if risk["cumulativeScore"] < score:
                out.append(("P8", f"累计分值 {risk['cumulativeScore']} 低于本计划各步骤权重之和 {score}"))
            should_escalate = risk["cumulativeScore"] >= self.actions_doc["cumulative"]["escalate_at"]
            if should_escalate and not (risk["escalated"] and approval["mode"] == "human"):
                out.append(("P8", "累计分值达到阈值，必须标记升级并由人确认"))
            if not doc.get("rollbackOf"):
                # 带 field 的条目要看字段级变化，计划文档里没有，由内核执行（KN-21）
                ah = {(x["class"], x["kind"], x["op"]): x.get("unless") for x in self.actions_doc.get("always_human", []) if "field" not in x}
                changes = {(c["object"]["kind"], c["object"]["name"]): c for c in doc["changes"]}
                for step in doc["steps"]:
                    c = changes.get((step["object"]["kind"], step["object"]["name"]), {})
                    key = (step["actionClass"], step["object"]["kind"], c.get("op"))
                    if key not in ah or (ah[key] == "confirmed_empty" and c.get("confirmedEmpty") is True):
                        continue
                    if approval["mode"] != "human":
                        out.append(("P10", f"步骤 {step['id']} 删除 {step['object']['kind']} {step['object']['name']}，未确认为空，计划必须人确认"))
        elif kind == "Package":
            lic, trust = spec["licensing"], spec["trust"]
            if spec["type"] == "capability":
                inner = {"apiVersion": doc["apiVersion"], "kind": "Provider",
                         "metadata": {"name": doc["metadata"]["name"], "scope": "platform"},
                         "spec": spec["capability"]["provider"]}
                for code, msg in self.semantic_errors(inner):
                    out.append(("M1", f"内嵌的提供者清单不合规 [{code}] {msg}"))
                status = spec["capability"]["provider"]["conformance"]["status"]
                if trust["tier"] in ("verified", "certified") and status != "passed":
                    out.append(("M4", f"{trust['tier']} 等级的能力包，合规状态必须是 passed，实际为 {status}"))
            else:
                for req in spec["app"]["requires"]:
                    cap = self.capabilities.get(req["capability"])
                    if cap is None:
                        out.append(("M2", f"未知的能力 {req['capability']}"))
                    elif "level" in req and req["level"] not in cap["levels"]:
                        out.append(("M2", f"能力 {cap['id']} 不提供 {req['level']} 级"))
            if trust["tier"] == "certified" and not spec.get("support", {}).get("contact"):
                out.append(("M4", "已认证的包必须有技术支持信息"))
            if (lic["type"] == "commercial" or lic["pricing"]["model"] != "free") and not lic["entitlementRequired"]:
                out.append(("M3", "商业包和收费的包必须要求授权"))
            ref = self.marketplace["reference_set"]
            if doc["metadata"]["publisher"] == ref["publisher"] and doc["metadata"]["name"] in {p["name"] for p in ref["packages"]}:
                if lic["type"] != "open_source" or lic["pricing"]["model"] != "free" or lic["entitlementRequired"]:
                    out.append(("M7", "参考能力包必须开源、免费、不需要授权"))
            if lic["pricing"]["model"] == "usage" and not lic["pricing"].get("meteredItems"):
                out.append(("M5", "按用量计费的包必须列出计量项"))
            for tp in lic["thirdParty"]:
                if re.search(r"AGPL|SSPL|BUSL|Elastic", tp["license"], re.I) and not tp["reviewRequired"]:
                    out.append(("M6", f"第三方组件 {tp['name']}（{tp['license']}）必须标记为需要审查"))

        elif kind == "Entitlement":
            if doc["notAfter"] <= doc["notBefore"]:
                out.append(("E1", "授权的结束时间必须晚于开始时间"))
        return out

    # ================= 路由求值的参考实现 =================
    def route(self, *, data_classes, task=None, policy=None, deployment_form="private_online",
              local_available=False, cloud_eligible=True) -> str:
        """按 routing-matrix.yaml 的 evaluation 求值，返回 cloud / local / reject。

        cloud_eligible 表示：是否存在一个云端模型，其 allowedDataClasses 包含该分级，
        且（矩阵要求驻留时）供应商地域全部在 residency 之内。
        """
        order = self.enums["data_class"]
        cls = max(data_classes, key=order.index) if data_classes else order[0]      # 步骤 1
        row = self.routing["matrix"][cls]
        cloud_ok = row["cloud"] != "deny" and cloud_eligible                         # 步骤 2
        desired = None                                                               # 步骤 3
        if policy is not None:
            for rule in policy.get("rules", []):
                when = rule["when"]
                if "data_class" in when and cls not in when["data_class"]:
                    continue
                if "task" in when and when["task"] != task:
                    continue
                desired = rule["use"]
                break
            if desired is None:
                desired = policy["default"]["use"]
        else:
            desired = self.routing["default_route"][deployment_form]
        if desired == "local":                                                       # 步骤 5
            return "local" if local_available else "reject"
        if cloud_ok:
            return "cloud"
        return "local" if local_available else "reject"                              # 步骤 4

    # ================= 3、4. 示例 =================
    def check_examples(self) -> None:
        for path in sorted((ROOT / "examples" / "valid").glob("*.yaml")):
            doc = load(path)
            errs = self.schema_errors(doc)
            if not errs:
                errs = [f"[{code}] {msg}" for code, msg in self.semantic_errors(doc)]
            self.expect(not errs, f"正例 {path.name} 未通过:\n      " + "\n      ".join(errs))

        for path in sorted((ROOT / "examples" / "invalid").glob("*.yaml")):
            leading = []
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.startswith("#") or not line.strip():
                    leading.append(line)
                else:
                    break
            marks = [line for line in leading if line.startswith("# expect:")]
            if not marks:
                self.fail(f"反例 {path.name} 开头的注释里缺少 '# expect: <层>'")
                continue
            first = marks[0]
            expected = first.split(":", 1)[1].split()[0]
            doc = load(path)
            s_errs = self.schema_errors(doc)
            if expected == "schema":
                self.expect(bool(s_errs), f"反例 {path.name} 应在 schema 层失败，但通过了")
                continue
            if s_errs:
                self.fail(f"反例 {path.name} 应在 {expected} 失败，却先在 schema 层失败:\n      " + "\n      ".join(s_errs))
                continue
            codes = [code for code, _ in self.semantic_errors(doc)]
            self.expect(expected in codes, f"反例 {path.name} 应触发 {expected}，实际触发 {codes or '无'}")

    # ================= 5. 路由用例 =================
    def check_routing_cases(self) -> None:
        doc = load(ROOT / "examples" / "routing-cases.yaml")
        policies = doc.get("policies", {})
        for case in doc["cases"]:
            policy = policies[case["policy"]] if case.get("policy") else None
            if policy is not None:
                wrapped = {"apiVersion": "fuheng.dev/v0", "kind": "Policy",
                           "metadata": {"name": "case", "tenant": "acme"}, "spec": policy}
                errs = self.schema_errors(wrapped)
                if errs:
                    self.fail(f"路由用例 {case['name']} 的策略不合法: {errs[0]}")
                    continue
            got = self.route(data_classes=case["data_classes"], task=case.get("task"), policy=policy,
                             deployment_form=case.get("deployment_form", "private_online"),
                             local_available=case["local_available"], cloud_eligible=case.get("cloud_eligible", True))
            self.expect(case["expect"] in self.enums["route_outcome"] and got == case["expect"],
                        f"路由用例 {case['name']}: 预期 {case['expect']}，实际 {got}")
            # 不变量：矩阵禁止云端的分级，任何用例都不得得出 cloud
            order = self.enums["data_class"]
            top = max(case["data_classes"], key=order.index) if case["data_classes"] else order[0]
            if self.routing["matrix"][top]["cloud"] == "deny":
                self.expect(got != "cloud", f"路由用例 {case['name']}: {top} 数据被路由到了云端")

    # ================= 6. 变异自检 =================
    def check_mutations(self) -> None:
        def m_matrix(dc, col, val):
            return lambda c: c.routing["matrix"][dc].__setitem__(col, val)

        def m_action(cid, key, val):
            return lambda c: c.actions[cid].__setitem__(key, val)

        def add_recovery(c):
            c.actions["recover.rebuild"] = dict(c.actions["recover.restart"], id="recover.rebuild",
                                               standard_action={"name": "rebuild", "params": []})

        mutations = [
            ("internal 返回外部 Harness 不限量", m_matrix("internal", "external_harness", "allow")),
            ("internal 取消驻留约束", m_matrix("internal", "cloud", "allow")),
            ("confidential 允许走云端", m_matrix("confidential", "cloud", "allow")),
            ("personal 允许限量返回外部 Harness", m_matrix("personal", "external_harness", "allow_quota")),
            ("confidential 允许进缓存", m_matrix("confidential", "semantic_cache", "allow")),
            ("personal 没有任何合法去向", m_matrix("personal", "local", "deny")),
            ("矩阵出现未登记的取值", m_matrix("public", "cloud", "maybe")),
            ("本地不可用时改发云端", lambda c: c.routing.__setitem__("on_local_unavailable", "cloud")),
            ("矩阵不再是最终裁决", lambda c: c.routing["evaluation"].__setitem__("matrix_precedence", "policy")),
            ("外部 Harness 没有默认出站上限", lambda c: c.routing["external_harness"].__setitem__("default_egress_bytes_per_session", 0)),
            ("事件说明不受分级限制", lambda c: c.routing["external_harness"].__setitem__("applies_to", ["result", "log"])),
            ("出错说明不计入出站量", lambda c: c.routing["external_harness"].__setitem__("egress_counts", ["result", "log", "event_message", "container_message"])),
            ("导入数据不要求显式分级", lambda c: c.routing["classification"].__setitem__("import_requires_explicit_class", False)),
            ("恢复类白名单增加一种", add_recovery),
            ("删除数据改为自动批准", m_action("data.delete", "approval", "auto")),
            ("删除数据谎报为可回滚且由策略决定", lambda c: c.actions["data.delete"].update(reversibility="reversible", approval="policy")),
            ("调整类动作去掉频率上限", lambda c: c.actions["scale.replica"].pop("bounds")),
            ("调整类动作去掉标准动作名", lambda c: c.actions["tune.parameter"].pop("standard_action")),
            ("故障切换去掉内核事前核对", lambda c: c.actions["recover.failover"].pop("kernel_prechecks")),
            ("生产环境默认自动批准", lambda c: c.actions_doc["policy_default"].__setitem__("prod", "auto")),
            ("无人值守允许 change 类", lambda c: c.actions_doc["unattended"]["allowed_kinds"].append("change")),
            ("无人值守的调整类不做事后复核", lambda c: c.actions_doc["unattended"].__setitem__("post_review_required_for", ["recovery"])),
            ("无人值守不按实际审批方式判定", lambda c: c.actions_doc["unattended"].__setitem__("allow_when_effective_approval", "policy")),
            ("低风险动作不计入累计", lambda c: c.actions_doc["cumulative"]["weights"].__setitem__("low", 0)),
            ("联合表把 micro 档的个人数据标为云端", lambda c: c.feasibility["ai_availability"]["cloud_hosted"]["micro"].__setitem__("personal", "cloud")),
            ("告知项去掉本地模型一条", lambda c: c.feasibility.__setitem__("degradable", [d for d in c.feasibility["degradable"] if "本地模型" not in d["item"]])),
            ("动作断言降为完整级", lambda c: [a.__setitem__("level", "full") for a in c.assertions["assertions"] if a["id"] == "AC-06"]),
            ("授权到期后停掉运行中的业务", lambda c: c.marketplace["entitlement"]["on_expiry"].__setitem__("running_instances", "stop")),
            ("授权到期后禁止导出数据", lambda c: c.marketplace["entitlement"]["on_expiry"].__setitem__("data_export", "deny")),
            ("授权要求连回应用市场", lambda c: c.marketplace["entitlement"].__setitem__("phone_home_required", True)),
            ("生产环境允许社区级能力包", lambda c: c.marketplace["min_tier"]["capability"].__setitem__("prod", "community")),
            ("安装能力包改为由策略决定", lambda c: c.actions["package.install_capability"].__setitem__("approval", "policy")),
            ("应用包可以装到平台作用域", lambda c: c.marketplace["app_permission_ceiling"].__setitem__("scope", "platform")),
            ("参考能力包去掉关系库", lambda c: c.marketplace["reference_set"].__setitem__("packages", [p for p in c.marketplace["reference_set"]["packages"] if p["capability"] != "data.relational"])),
            ("写入 K8s 不用严格字段校验", lambda c: c.kinds_doc["mapping"].__setitem__("field_validation", "Warn")),
            ("对象改回 Secret", lambda c: c.kinds_doc["kinds"].__setitem__("Secret", {"plural": "secrets", "singular": "secret", "shortNames": ["fs"], "scope": "tenant"})),
            ("卸载默认删除数据", lambda c: c.marketplace["uninstall"].__setitem__("keep_data_by_default", False)),
        ]
        for title, mutate in mutations:
            c = Checker()
            mutate(c)
            c.check_registries()
            self.expect(bool(c.errors), f"变异未被发现: {title}")

    # ================= 7. 许可声明 =================
    def check_license_headers(self) -> None:
        for path in sorted(ROOT.rglob("*")):
            if path.is_file() and path.suffix in (".yaml", ".py", ".proto"):
                head = " ".join(path.read_text(encoding="utf-8").splitlines()[:5])
                self.expect("SPDX-License-Identifier: Apache-2.0" in head,
                            f"{path.relative_to(ROOT)} 开头缺少许可声明")

    def run(self) -> int:
        steps = [("注册表自身一致", self.check_registries),
                 ("schema 枚举与注册表一致", self.check_schema_enums),
                 ("示例", self.check_examples),
                 ("路由用例", self.check_routing_cases),
                 ("变异自检", self.check_mutations),
                 ("许可声明", self.check_license_headers)]
        for title, fn in steps:
            before_ok, before_err = self.passed, len(self.errors)
            fn()
            print(f"{title}: 通过 {self.passed - before_ok} 项，失败 {len(self.errors) - before_err} 项")
        if self.errors:
            print("\n失败明细:")
            for e in self.errors:
                print("  - " + e)
            return 1
        print(f"\n全部通过，共 {self.passed} 项检查。")
        return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(Checker().run())
