#!/usr/bin/env bash
# Copyright 2026 成都商盟互动科技有限公司
# SPDX-License-Identifier: Apache-2.0
#
# 在真实集群上检验 crds/：安装全部 CRD，再把契约示例以严格字段校验做服务端试运行（不真正写入）。
# 应接受的必须接受且无告警，应拒绝的必须拒绝。
# 用法：bash tools/test_crds_k8s.sh        需要 kubectl 和 python3（含 pyyaml），KUBECONFIG 指向测试集群
set -uo pipefail
cd "$(dirname "$0")/.."
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

python3 tools/crd_cases.py "$WORK" || exit 1

kubectl apply --server-side --force-conflicts --field-manager=fuheng-contract-test -f crds/ >/dev/null || exit 1
for f in crds/*.yaml; do
  name=$(basename "$f" .yaml)
  kubectl wait --for=condition=Established "crd/$name" --timeout=60s >/dev/null || { echo "CRD 未就绪：$name"; exit 1; }
done

while read -r ns; do
  [ -n "$ns" ] && kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
done < "$WORK/namespaces.txt"

fail=0; total=0
for want in accept reject; do
  for f in "$WORK"/$want/*.yaml; do
    total=$((total + 1))
    out=$(kubectl apply --dry-run=server --validate=strict -f "$f" 2>&1)
    rc=$?
    if [ "$want" = accept ]; then
      if [ $rc -ne 0 ] || grep -qi warning <<<"$out"; then
        fail=$((fail + 1)); echo "应接受却被拒绝或告警：$(basename "$f")"; echo "  $out" | head -3
      fi
    else
      if [ $rc -eq 0 ]; then
        fail=$((fail + 1)); echo "应拒绝却被接受：$(basename "$f")"
      fi
    fi
  done
done

if [ $fail -ne 0 ]; then
  echo "失败 $fail / $total"
  exit 1
fi
echo "通过 $total / $total"
