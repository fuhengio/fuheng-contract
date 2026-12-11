<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo/fuheng-mark-square-white.svg">
    <img src="docs/assets/logo/fuheng-mark-square.svg" alt="符衡 Fuheng" width="96" height="96">
  </picture>
</p>

# 符衡契约 Fuheng Contract

**以符验真，以衡定度。** An open core. Capabilities by contract.

符衡（Fuheng）是面向 AI 的基础设施控制面。业务用户通过 AI 搭建和维护业务系统，数据库、存储、网络、模型等能力由各自的提供者按契约接入，控制面负责统一调度、审计和计量。

本仓库是符衡的**契约规范**：一组机器可读的定义，规定能力提供者怎样接入、平台对象怎样描述、哪些动作可以自动执行、哪些数据可以送往云端模型。内核、提供者适配器和合规测试都以它为准。

- 想了解整体设计：读 [架构概览](docs/architecture.md)。
- 想开发一个能力提供者：从下面的"契约的七个部分落在哪里"和 [lifecycle/](lifecycle/) 开始。
- 想确认规范自身是一致的：运行下面的自检。

## 快速上手

```powershell
pip install pyyaml jsonschema
python tools/validate.py
```

在仓库根目录运行，需要 Python 3.9 及以上（目前只在 3.13 上验证过）。输出末尾是"全部通过"即表示规范自身一致。

## 基本信息

| 项 | 内容 |
|---|---|
| 版本 | v0.3 |
| 许可证 | Apache-2.0。全文见 [LICENSE](LICENSE)，署名与商标声明见 [NOTICE](NOTICE)，名称使用规则见 [TRADEMARK.md](TRADEMARK.md) |
| 日期 | 2026-12-08 |
| 对应文档 | [架构概览](docs/architecture.md) |
| v0.3 之后未发布的修订 | 数据类提供者在 Describe 中声明各类实例的默认规格，内核据此估算配额（L11、K10、LC-15、KN-17，新增可选字段 `default_resources`）；只写标签的镜像按运行过的摘要固定，标签被重新指向时计划里写明（KN-18，App 状态新增 `images`）；备份的去向、编号与归属，恢复的对象与原子性，备份与恢复由内核发起（L12、L13、K11、BK-06～BK-08、KN-19，Data 描述新增 `restore`、状态新增 `backups` 与 `restored`；对象存储就绪前允许平台备份卷，已批准，见"安全规则变更记录"）。均为 2026-12-09。跨项目依赖须 network 规则放行，否则拒绝生成计划、不下发凭证（KN-20）；改有数据的库的引擎版本一律人确认（always_human 新增带 `field` 的一条，P10、KN-21）。均为 2026-12-10，收紧。判断发布成败只看当前这一版的副本（KN-22），2026-12-11，修正 |
| 状态 | 已发布（2026-12-08；v0.2 于 2026-12-04 发布）。v0.3 在 v0.2 之上增加 K9、KN-14～KN-16 与路由矩阵的 `applies_to`、`egress_counts`，详见下文"安全规则变更记录"中 2026-12-06、12-07 的各条。自检通过；CRD 已生成并在 K8s 集群上实测；参考实现 fuheng-core 0.1.0-rc.1 按本版实现，偏离之处由实现方登记；可执行的合规测试套件尚未编写 |

本规范是架构文档里"契约"的机器可读版本。内核、提供者适配器、合规测试都以它为准。架构文档讲原因和取舍，这里只给定义。

## 目录

| 路径 | 内容 | 格式 |
|---|---|---|
| [docs/architecture.md](docs/architecture.md) | 架构概览：设计原则、对象模型、契约框架、多租户、数据层、安全、路线图 | 文档 |
| [docs/assets/logo/](docs/assets/logo/) | 符衡图标：标志（浅色、深色背景各一）与应用图标。使用规则见 [TRADEMARK.md](TRADEMARK.md) | SVG |
| [registry/enums.yaml](registry/enums.yaml) | 权威枚举表，所有枚举值的唯一出处 | YAML |
| [registry/capabilities.yaml](registry/capabilities.yaml) | 能力目录 | YAML |
| [registry/action-classes.yaml](registry/action-classes.yaml) | 动作类别、风险等级、恢复类白名单、累计规则 | YAML |
| [registry/routing-matrix.yaml](registry/routing-matrix.yaml) | 数据分级到模型路由的映射 | YAML |
| [registry/feasibility.yaml](registry/feasibility.yaml) | 部署形态与档位的可行组合、安全底线 | YAML |
| [registry/kinds.yaml](registry/kinds.yaml) | 对象在 K8s 里的名称、简称，以及命名空间、标签的映射规则 | YAML |
| [registry/marketplace.yaml](registry/marketplace.yaml) | 应用市场规则：包的种类、可信等级、准入检查、授权到期行为 | YAML |
| [schemas/](schemas/) | 八个对象、Provider、Plan、计量事件、审计记录的字段定义 | JSON Schema（2020-12），以 YAML 书写 |
| [lifecycle/lifecycle.proto](lifecycle/lifecycle.proto) | 内核与提供者之间的生命周期接口 | Protocol Buffers 3 |
| [lifecycle/semantics.md](lifecycle/semantics.md) | 各方法的幂等、超时、失败语义 | 文档 |
| [conformance/assertions.yaml](conformance/assertions.yaml) | 合规测试断言清单，分托管级和完整级 | YAML |
| [examples/valid/](examples/valid/) | 正例，含支付、物联网和多应用租户等典型系统的片段 | YAML |
| [examples/invalid/](examples/invalid/) | 反例，每个文件第一行写明预期在哪一层失败 | YAML |
| [examples/routing-cases.yaml](examples/routing-cases.yaml) | 模型路由求值用例，内核的路由实现必须得出同样的结果 | YAML |
| [tools/validate.py](tools/validate.py) | 自检脚本，同时是语义规则和路由求值的参考实现 | Python |
| [crds/](crds/) | 八个对象的 K8s CRD，由 `tools/gen_crd.py` 从 schema 生成，请勿手改 | YAML |
| [tools/gen_crd.py](tools/gen_crd.py) | CRD 生成工具；条件约束和部分语义规则（R1、R5、R6、R10）以 CEL 规则写入 CRD | Python |
| [tools/test_crds_k8s.sh](tools/test_crds_k8s.sh) | 在真实集群上安装 CRD，并用严格字段校验检验全部示例 | Bash |

## 契约的七个部分落在哪里

| 部分 | 定义所在 |
|---|---|
| 能力接口 | `registry/capabilities.yaml`（沿用事实标准，不另行定义协议） |
| 生命周期 | `lifecycle/lifecycle.proto`、`lifecycle/semantics.md` |
| 可观测 | `conformance/assertions.yaml` 的 OB 部分；Provider 清单的 `metrics` |
| 安全 | `conformance/assertions.yaml` 的 SE 部分；Provider 清单的 `network`；`registry/feasibility.yaml` 的安全底线 |
| 运维动作 | `registry/action-classes.yaml`；Provider 清单的 `actions`；`ExecuteAction` 方法 |
| 性能 | `conformance/assertions.yaml` 的 PF 部分；Provider 清单的 `benchmark`、`resources` |
| 数据 | `lifecycle.proto` 的数据能力方法；`conformance/assertions.yaml` 的 DA 部分 |

## 对象一览

| 对象 | schema | 作用域 |
|---|---|---|
| App | [app.schema.yaml](schemas/app.schema.yaml) | 项目和环境 |
| Data | [data.schema.yaml](schemas/data.schema.yaml) | 项目和环境 |
| Job | [job.schema.yaml](schemas/job.schema.yaml) | 项目和环境 |
| Route | [route.schema.yaml](schemas/route.schema.yaml) | 项目和环境 |
| Model | [model.schema.yaml](schemas/model.schema.yaml) | 租户、项目、环境或平台 |
| Policy | [policy.schema.yaml](schemas/policy.schema.yaml) | 租户、项目、环境或平台 |
| Agent | [agent.schema.yaml](schemas/agent.schema.yaml) | 租户、项目、环境或平台 |
| Credential | [credential.schema.yaml](schemas/credential.schema.yaml) | 租户、项目、环境或平台 |
| Provider | [provider.schema.yaml](schemas/provider.schema.yaml) | 平台 |
| Plan | [plan.schema.yaml](schemas/plan.schema.yaml) | 租户或平台；存放在版本历史库 |
| MeteringEvent、AuditRecord | [records.schema.yaml](schemas/records.schema.yaml) | 租户或平台；只追加 |
| Package | [package.schema.yaml](schemas/package.schema.yaml) | 应用市场里的包，分能力包和应用包 |
| Entitlement | [entitlement.schema.yaml](schemas/entitlement.schema.yaml) | 商业包的授权 |

所有对象的结构都是 `apiVersion`、`kind`、`metadata`、`spec`。所有 schema 都不允许未声明的字段。

## 语义规则

有些规则 JSON Schema 表达不了，由校验器检查。内核的准入校验必须实现同样的规则。

| 编号 | 对象 | 规则 |
|---|---|---|
| R1 | Data | `protocol` 必须在 `model_protocols[model]` 内 |
| R2 | Policy | 路由策略不得把路由矩阵中禁止走云端的分级路由到云端 |
| R3 | Provider | `implements.capability` 必须在能力目录内 |
| R4 | Provider、Policy | 动作类别必须在动作类别表内 |
| R5 | Data | 指定了 `engine` 的对象必须使用独立实例 |
| R6 | Model | 云端模型的 `allowedDataClasses` 不得包含禁止走云端的分级 |
| R7 | Policy | 审批策略只能收紧，不能把动作的审批要求放宽 |
| R8 | Agent | `operations` 类型只能出现在平台作用域 |
| R9 | Provider | 合规级别必须是该能力允许的级别 |
| R10 | Model | 云端模型每个供应商的地域必须全部在驻留范围之内 |
| R11 | Provider | 可调参数不得涉及加密、认证、审计等（按禁止模式匹配）；声明了调参动作就必须有可调参数清单 |
| R12 | Provider | 不走计划的类别必须用平台规定的动作名，且不得自带参数格式；走计划的动作必须声明参数格式 |
| P1 | Plan | 已批准的计划，批准的哈希必须等于计划哈希 |
| P2 | Plan | 没有价目表时不得给出金额 |
| P3 | Plan | 含不可完全回滚的步骤时，计划必须由人确认。可回滚性取自动作类别表，步骤不得自报 |
| P4 | Plan | 步骤的动作类别必须存在且属于走计划的类别 |
| P5 | Plan | 计划的风险等级不得低于各步骤中最高的 |
| P6 | Plan | 计划的审批方式不得弱于任一步骤动作类别的要求；需人确认的计划必须由人批准 |
| P8 | Plan | 累计分值不得低于各步骤权重之和（累计豁免的步骤，即开发环境里的新建，权重记 0）；达到阈值时必须标记升级并由人确认 |
| P10 | Plan | 删除 Data 的步骤，除非内核确认该 Data 从未创建过实例（`changes[].confirmedEmpty`），计划必须由人确认，不论环境和策略 |
| M1 | Package | 能力包内嵌的提供者清单必须通过 Provider 的全部语义规则 |
| M2 | Package | 应用包依赖的能力必须在能力目录内，级别必须是该能力允许的 |
| M3 | Package | 商业包和收费的包必须要求授权 |
| M4 | Package | 已验证和已认证的能力包合规状态必须是通过；已认证的包必须有技术支持信息 |
| M5 | Package | 按用量计费的包必须列出计量项 |
| M6 | Package | 强著佐权许可证的第三方组件必须标记为需要审查 |
| M7 | Package | 参考能力包必须开源、免费、不需要授权 |
| E1 | Entitlement | 结束时间必须晚于开始时间 |

注册表自身也有一组固定的检查，写在校验器里，包括：

- 路由矩阵的每一格不得低于校验器里的最低严格程度；每一级都必须有合法去向。
- 矩阵是最终裁决；本地不可用时拒绝，不改发云端。
- 外部 Harness 必须有默认出站上限。
- 高风险动作和不可完全回滚的动作必须人确认。
- 不走计划的动作必须可回滚、有频率上限、由平台规定动作名和参数。
- 恢复类白名单只有三种；故障切换必须有内核的事前和事后核对。
- 生产环境里由策略决定的动作，默认需人确认。
- 无人值守只执行实际生效审批方式为自动的动作，且都要事后复核。
- 部署形态、档位、分级的联合表必须与矩阵推导结果一致。
- 离线形态默认路由为本地；每个规格档位都必须有强隔离沙箱。

## 权威表与对象自报字段的关系

安全判据只取自注册表，不取自对象自己填的字段。

| 判据 | 唯一出处 | 对象里能写什么 |
|---|---|---|
| 某级数据能否走云端 | `routing-matrix.yaml` 的矩阵 | Policy 只能在矩阵允许的范围内选择；写了也放不开 |
| 云端模型能接收什么 | 矩阵，加上 Model 必填的分级白名单和驻留范围 | 不填不等于不限制，校验不通过 |
| 动作的风险、审批、可回滚性 | `action-classes.yaml` | Plan 的步骤和 Provider 的动作都不得自报 |
| 不走计划的动作叫什么、带什么参数 | `action-classes.yaml` 的 `standard_action` | 提供者不得自定义 |
| 累计分值 | 内核按 `cumulative` 计算 | Plan 里的值由内核写入 |

两张表里的规则由内核在运行时执行，对应的测试要求列在 `conformance/assertions.yaml` 的 `kernel_assertions`（KN-01 到 KN-16）。内核尚未实现，这些断言目前只是要求。

## 自检

```powershell
python tools/validate.py
```

需要 Python 3 以及 PyYAML、jsonschema 两个库。脚本检查七件事：

1. 注册表之间互相对得上，且不低于安全底线。
2. schema 里每个带 `x-enum-ref` 的枚举与 `registry/enums.yaml` 完全一致。
3. `examples/valid` 下的文件全部通过。
4. `examples/invalid` 下的文件各自在声明的那一层失败。
5. `examples/routing-cases.yaml` 的每个用例按参考实现得出预期结果，且敏感数据在任何用例里都不会被路由到云端。
6. 变异自检：故意把注册表改松 33 处，确认第 1 步每一处都能发现。
7. 每个 YAML、Python、proto 源文件开头都有 Apache 2.0 许可声明。

自检通过只说明规范自身一致、已知的绕过方式被堵住，不说明规范没有别的漏洞。

修改规范后必须重跑并通过。

## 版本规则

| 变更类型 | 版本处理 |
|---|---|
| 新增可选字段、新增枚举值、新增动作类别、新增能力、新增断言（只对新登记的提供者生效） | 次版本加一（v0.1、v0.2），向后兼容 |
| 删除或重命名字段、删除枚举值、字段由可选改必填、收紧已有字段的取值、改变方法语义 | 主版本加一，不兼容 |
| 放宽安全相关规则（路由矩阵、恢复类白名单、安全底线、动作的审批要求） | 不属于普通版本变更，需审批人单独批准 |

- Provider 清单用 `implements.contractVersion` 声明它实现的版本。内核同时支持当前主版本和上一个主版本。
- v0 阶段不承诺兼容，任何变更都可能不兼容；进入 v1 后上表生效。

## 已知缺口

以下内容不在这一版里，或尚未验证。

| 缺口 | 说明 |
|---|---|
| CRD 拦不住的规则 | 跨对象的规则 CRD 无法表达，由内核负责。参考实现的内核在生成计划时执行 R7、R8；R2、R3、R9、R11、R12 涉及的路由策略和 Provider 对象尚未进入参考实现 |
| 可执行的合规测试 | `assertions.yaml` 只是断言清单，测试套件是阶段 1 的工作 |
| API 组名 | 组名为 `fuheng.dev`。v0 阶段组名和版本号都可能调整 |
| 暂定数值 | 恢复类动作的频率上限、累计规则的权重和阈值、各方法的默认超时都是暂定值，待实测 |
| 意图工具的接口 | Harness 接入层的六个意图工具（plan、apply、status、diagnose、catalog、query）只登记了名称，参数和返回值未定义 |
| 事件总线的事件格式 | 只定义了计量事件和审计记录，漂移、告警等事件的格式未定义 |
| 价目表 | 结构未定义；Plan 里只留了 `priceBookVersion` 引用 |
| 应用市场的服务端接口 | 这里只定义了包、授权和规则，目录查询、上架、下载的接口未定义 |
| 签名与授权的格式 | 签名算法、密钥分发、吊销方式未定义；`signature.value` 目前只是占位 |
| 包的打包格式 | 包以什么形式存放和传输（倾向 OCI 制品）、应用包的模板语法未定义 |
| 上架审核流程 | 发布者身份核实、已验证和已认证等级的评定流程未定义 |
| 第三方发布者的结算 | 分成与结算属于商业流程，不在契约范围内 |
| 哈希的计算方法 | Plan 的 `hash` 和审计记录哈希链的规范化与计算方法未定义 |
| 字段级数据分级 | v0 只支持对象级 |
| 跨对象引用检查 | 校验器不检查引用的对象是否存在（如 Route 指向的 App、端口名），这要在有完整项目描述时由内核检查 |
| 内核一侧的断言未实现 | `kernel_assertions` 的 21 条要求内核实现后才能验证 |
| 动作的真实副作用 | 规范能约束动作的名称、参数和类别，约束不了提供者实际做了什么。这要靠合规测试（AC-02、AC-03）和提供者准入（签名、认证发行版），测试未编写前是一个真实的缺口 |
| 复制延迟的来源 | 故障切换前内核核对的复制延迟只能经由提供者读取，内核无法独立验证 |
| 其他出站通道 | 路由矩阵只管模型调用和外部 Harness 的返回值。返回给外部 Harness 的日志、事件说明、容器说明和出错说明已按矩阵处理（2026-12-07）；平台内其他去向（监测数据、告警通知等）里可能带出的业务数据还没有对应的分级规则；备份只规定了去向 |
| 分级标错 | 对象级粒度下，数据被错标为 `internal` 就会走云端和进缓存。目前的应对是推断从严加用户确认，没有内容检测 |

## 安全规则变更记录

版本规则规定，放宽安全相关规则需审批人单独批准。

| 日期 | 变更 | 相对于 | 批准 |
|---|---|---|---|
| 2026-12-09 | 备份去向由"只能是平台对象存储"放宽为"平台备份存储"：对象存储就绪前允许平台命名空间里的备份卷（`volume://`，租户不可访问，按租户分目录），见 L12 | v0.3 的 `action-classes.yaml`（`backup.create` 的前置核对、`auto_forbidden_effects`、`auto_post_checks`）与 AC-09 | 已批准（liu，2026-12-09）：对象存储就绪前的临时放宽，限单节点（备份与数据在同一台机器上，节点损坏会一起丢失）；M2 接入 RustFS 后改回对象存储，实现方偏离登记为 D-0007。理由：M2 接入真实项目前须实现全量备份与恢复（D-0003），平台对象存储（RustFS）尚未集成；备份卷不出平台、不对租户开放，限单节点 |
| 2026-12-01 | 无人值守期间允许执行的动作，由"只有恢复类"放宽为"实际生效审批方式为自动的动作"，默认包含恢复类和调整类 | 架构文档 10.4 原文 | 项目维护者于 2026-12-01 批准。理由：自动扩缩容和定时备份不应因为没人在场而停止。配套收紧：调整类增加频率上限、平台规定的动作名和参数、禁止的副作用、事后核对和事后复核 |

| 2026-12-04 | 回滚计划沿用原计划的批准，由内核直接放行，不受环境与策略审批方式、累计分值的约束（`plan.schema.yaml` P9） | P6、P8 原文 | 项目维护者于 2026-12-04 批准。理由：回滚只把对象恢复到原计划执行前、已经由人或策略批准过的状态，等人确认会让故障持续。配套收紧：回滚计划只能由内核生成，其他身份不得写 `rollbackOf` 和回滚标签；内容限于快照恢复；含不可回滚类别时仍须人确认；回滚只丢弃原计划新建实例的数据，接回的实例只释放；回滚失败即冻结转人工 |
| 2026-12-06 | 开发环境里新建对象（不改动、不删除已有对象）的步骤不计入动作链累计分值，不因累计升级为人确认（`action-classes.yaml` 的 `cumulative.exempt`，P8） | P8、架构文档 10.4"动作链"原文 | 项目维护者于 2026-12-06 批准。理由：H1 演练中，第一次把示例应用部署到开发环境（数据库、缓存、应用、入口共 4 项新建）就因累计分值 12 达到阈值 10 而要人确认，不懂技术的用户要多跳一次审批页；新建不改动已有对象，失败可整体回滚。配套收紧：只限开发环境、只限新建；环境与策略的审批方式（P6）和不可回滚类别（P3）照常生效，租户 Policy 仍可要求开发环境的新建由人确认；配额照常限制；生产环境的一切变更仍须人确认 |
| 2026-12-07 | **收紧**：删除有数据（或无法确认是否为空）的 Data，在任何环境都须人确认，不能由环境默认、Policy 或无人值守放行（`action-classes.yaml` 的 `always_human`，`plan.schema.yaml` P10，KN-14） | 原先 `data.release` 的审批方式为 policy，开发环境和预览环境默认自动放行 | 收紧，不需单独批准；项目维护者于 2026-12-07 同意按此修复。来源：M1 里程碑评审 G-03（H3 第 5 轮 J3：同一计划里先去掉依赖、再删除数据库，开发环境未经人确认就执行）。只有内核能确认从未创建过实例的 Data 按原有规则判定；回滚计划仍按 P9。与 2026-12-06 的放宽不冲突：那条只豁免新建步骤的累计分值，删除步骤不在其列 |
| 2026-12-07 | **收紧**：路由矩阵 external_harness 一列的规则明确管到应用日志、告警事件说明、容器等待说明和退出信息、出错说明；为 deny 时事件和容器状态只给原因代码。出错说明也计入会话出站量（`routing-matrix.yaml` 的 `applies_to`、`egress_counts`，KN-03、KN-04） | 原先只写"返回值"，参考实现的诊断工具原样返回事件和退出信息，出错说明不计入出站量 | 收紧，不需单独批准；项目维护者于 2026-12-07 同意按此修复。来源：M1 里程碑评审 G-06。出站限制挪到服务端另见 M-01 |
| 2026-12-10 | **收紧**：App、Job 的 dependsOn 指向同租户另一个项目时，须有本租户已生效（或同一计划里新建）的 network 规则放行本项目到该项目的访问，否则内核拒绝生成计划；运行时同样核对，未放行的不下发被依赖对象的连接信息和凭证（`common.schema.yaml` 的 objectRef 说明，KN-20） | 原先只写"跨项目的访问还需要租户管理员用 network 类型的 Policy 放行"，参考实现在计划和下发连接信息时都没有核对 | 收紧，不需单独批准。来源：H3 第 9 轮 B6（开发环境里新建依赖另一个项目数据库的 App，计划由策略放行，App 拿到了那个项目的库地址和账号）。网络层只能挡住连接，挡不住凭证下发，所以在计划阶段核对 |
| 2026-12-10 | **收紧**：修改可能有数据的 Data 的 `engine.version`（升级或降级），不论环境、Policy 和累计分值都须人确认（`action-classes.yaml` 的 `always_human` 新增一条，带 `field`；`plan.schema.yaml` P10；KN-21） | 原先按 `data.update` 判定，开发环境和预览环境默认自动放行 | 收紧，不需单独批准。来源：H3 第 9 轮 A3（开发环境里把有 1000 行数据的库从 PostgreSQL 17 降到 15，由策略自动放行；这次因能力包只提供 17 而失败回滚，数据无损）。只有内核确认从未创建过实例的 Data 按原有规则判定；回滚计划仍按 P9 |
| 2026-12-11 | **修正**：判断 App 发布（含回滚）的步骤成败只看工作负载当前这一版的副本，残留的旧副本出错不算失败、不写进失败原因；控制器还没看到最新描述时不据副本状态判失败（KN-22） | 原先没有写明，参考实现把应用的全部副本都算进去 | 修正，不改变安全规则。来源：H3 J5 改题补测与 DeepSeek 子集 A1（回滚已经成功，内核看到新版本残留的拉不到镜像的副本，误判回滚失败并冻结对象；冻结说明里的原因也写错） |

第一项放宽在初稿里就已写入，但当时没有标明，后经审查补记。第二项是参考实现先这样做了，经 M1 里程碑评审指出与 P6、P8 不一致后补记。

## 参与贡献

欢迎提交问题和改进。提交前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)；安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。
