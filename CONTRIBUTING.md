# 参与贡献

感谢你愿意参与符衡（Fuheng）契约规范的建设。

## 提交之前

1. 修改规范后，在仓库根目录运行自检，确认全部通过：

   ```powershell
   pip install pyyaml jsonschema
   python tools/validate.py
   ```

2. 新增的 YAML、Python、proto 文件，开头要带许可声明：

   ```
   # Copyright 2026 成都商盟互动科技有限公司
   # SPDX-License-Identifier: Apache-2.0
   ```

   proto 文件用 `//` 注释。自检会检查这一项。

3. 新增规则时，同时补一个正例和一个反例。反例开头的注释里写明预期在哪一层失败，格式是 `# expect: <层>  <说明>`。

## 涉及安全规则的修改

以下修改会放宽安全约束，不按普通变更处理，需要维护者单独审批，并记入 README 的"安全规则变更记录"：

- 路由矩阵（`registry/routing-matrix.yaml`）
- 恢复类白名单和动作的审批要求（`registry/action-classes.yaml`）
- 安全底线（`registry/feasibility.yaml`）
- 校验器里的最低严格程度（`tools/validate.py` 中的 `MATRIX_FLOOR`）

收紧这些规则的修改不受此限。

## 署名确认

本项目采用开发者原创声明（DCO）。每个提交都要带上署名行，表示你有权以本项目的许可证提交这些内容：

```
Signed-off-by: 你的名字 <你的邮箱>
```

提交时加 `-s` 参数即可自动生成：`git commit -s`。

## 许可证与商标

提交的内容按 Apache License 2.0 授权，见 [LICENSE](LICENSE)。

「符衡」与「Fuheng」名称的使用规则见 [TRADEMARK.md](TRADEMARK.md)。基于本项目做的修改版，请使用自己的名称。

## 报告安全问题

安全问题请不要提公开的 Issue，按 [SECURITY.md](SECURITY.md) 的方式报告。
