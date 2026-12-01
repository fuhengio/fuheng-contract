# Copyright 2026 成都商盟互动科技有限公司
# SPDX-License-Identifier: Apache-2.0
"""把契约示例映射成 K8s 资源，供 tools/test_crds_k8s.sh 在真实集群上检验 crds/。

用法：python tools/crd_cases.py <输出目录>

输出：
  accept/   应被 CRD 接受：全部正例，以及只能由准入控制拦截的反例（跨对象规则，如 R2、R7、R8）
  reject/   应被 CRD 拒绝：预期为 schema 或已用 CEL 补回的规则
  namespaces.txt
"""
from __future__ import annotations

import pathlib
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from naming import namespace_for  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
KINDS = yaml.safe_load((ROOT / "registry" / "kinds.yaml").read_text(encoding="utf-8"))
# CRD 能拦住的规则：结构校验，加上 gen_crd.py 里用 CEL 补回的规则
CRD_RULES = {"schema", "R1", "R5", "R6", "R10"}


def to_cr(doc: dict) -> dict:
    md = doc["metadata"]
    mapping = KINDS["mapping"]
    if md.get("scope") == "platform":
        ns = mapping["namespace"]["platform_scope"]
        labels: dict = {}
    else:
        ns = namespace_for(KINDS, md["tenant"], md.get("project"), md.get("env") if md.get("project") else None)
        labels = {mapping["labels"]["tenant"]: md["tenant"]}
        if md.get("project"):
            labels[mapping["labels"]["project"]] = md["project"]
            labels[mapping["labels"]["env"]] = md.get("env", "prod")
    labels.update(md.get("labels", {}))
    meta = {"name": md["name"], "namespace": ns, "labels": labels}
    if md.get("aliases"):
        meta["annotations"] = {mapping["annotations"]["aliases"]: ",".join(md["aliases"])}
    return {"apiVersion": doc["apiVersion"], "kind": doc["kind"], "metadata": meta, "spec": doc["spec"]}


def expect_of(text: str) -> str | None:
    for line in text.splitlines():
        if line.startswith("# expect:"):
            return line.split(":", 1)[1].split()[0]
    return None


def main() -> int:
    out = pathlib.Path(sys.argv[1])
    for d in ("accept", "reject"):
        (out / d).mkdir(parents=True, exist_ok=True)
        for old in (out / d).glob("*.yaml"):
            old.unlink()
    namespaces = set()
    counts = {"accept": 0, "reject": 0}
    for sub in ("valid", "invalid"):
        for path in sorted((ROOT / "examples" / sub).glob("*.yaml")):
            text = path.read_text(encoding="utf-8")
            doc = yaml.safe_load(text)
            if not isinstance(doc, dict) or doc.get("kind") not in KINDS["kinds"]:
                continue
            rule = expect_of(text) if sub == "invalid" else None
            target = "reject" if rule in CRD_RULES else "accept"
            cr = to_cr(doc)
            namespaces.add(cr["metadata"]["namespace"])
            header = f"# 来源：examples/{sub}/{path.name}" + (f"  预期：{rule}" if rule else "") + "\n"
            (out / target / path.name).write_text(header + yaml.safe_dump(cr, allow_unicode=True, sort_keys=False),
                                                  encoding="utf-8", newline="\n")
            counts[target] += 1
    (out / "namespaces.txt").write_text("\n".join(sorted(namespaces)) + "\n", encoding="utf-8", newline="\n")
    print(f"应接受 {counts['accept']} 个，应拒绝 {counts['reject']} 个，命名空间 {len(namespaces)} 个")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
