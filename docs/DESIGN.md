# 设计方案 · ACM 驱动的工程评估与验收

[首页](../README.md) · [操作指南](OPERATIONS.md) · [开发路线](ROADMAP.md)

## 交付对象

客户授权一个有期限的测试空间，指定云账号范围、资源预算、专用 Worker 池、测试数据和清理责任人。架构师确认可行性与容量，交付工程师执行受控作业，客户验收人员复核证据。P0 在本机演练这条路径。下表描述目标产品。

| 客户交付 | 需要留存的结果 |
| --- | --- |
| 云环境及部署可行性 | OCP 与组件版本、CPU 架构、镜像可达性、配额、DNS、VPC 和权限缺口，逐项给出可行、有条件或阻塞 |
| 架构设计与资源规划 | 管理域、可用区、控制面及 Worker 规格、磁盘等级、拓扑、容量、成本上限和故障域 |
| 存储、网络、身份验证 | PVC 读写与快照恢复校验、LB 与 DNS 探测、OIDC/LDAP 登录及越权拒绝证据 |
| 自动化与验收报告 | 固定输入、作业 ID、每个目标的状态、重试、脱敏证据摘要、现场复核人和清理结果 |
| 可复用工程 Skill | 版本、适用条件、参数白名单、风险、审批要求、固定 Ansible 入口、证据格式和恢复流程 |
| 后续适配与维护 | 组合版本、适配矩阵、升级和回退演练、凭据期限、组件健康与定期复验计划 |

## 系统职责与数据流

```mermaid
flowchart LR
  U[授权用户] --> P[Portal]
  P --> O[AEVP API 与 Operator]
  H[本域 ACM Hub] -->|只读清单、决策与治理| O
  O --> DB[(PostgreSQL 元数据)]
  O -->|批准的作业模板| A[本域 AAP / Ansible]
  A --> C[OpenShift on Alibaba Cloud]
  H -->|PlacementDecision| G[OpenShift GitOps]
  G -->|ApplicationSet| C
  A --> E[本域证据库]
  G --> E
  E -->|脱敏结论| O
  O --> P
```

上图描述接入企业平台后的目标架构。单文件页面从随包 JSON 构建只读视图，在内存中推演任务。[Operator 模拟器](OPERATOR.md) 独立运行，复用相同的 ACM 投影。[PostgreSQL 演练](PERSISTENCE.md) 保存作业与应用发布，单文件页面可导入其脱敏视图。[项目控制台](BACKEND.md) 直接读取租户库、管理本地 Git 提案和发起恢复验证。

- **ACM** 管理成员、分组、应用放置、治理和观测。Search 补充资源摘要。Observability 后续提供时序数据。注册前的安装草稿只能来自经授权的项目清单，不能假设待装集群已注册。
- **AEVP Operator** 已在离线样例中协调 Assessment、InstallationPlan、ValidationRun、EvidenceReport。用 spec 固化目标引用和目录版本。计划摘要与模拟作业 ID 存于 status，status.conditions 记录状态原因。相同计划与审批只提交一次，重启后按作业 ID 对账。删除报告不得触发资源删除。
- **Ansible / AAP** 复用 alibaba-openshift。按公有云与专有云分开执行。CAPI 控制 Worker，CSI Operator 管理驱动。只允许经复核的变量进入模板，同一资源字段只交给一个控制器修改。
- **GitOps** 在每个域内根据 ACM 放置结果和批准的目标集合分发应用。校验 ApplicationSet 生成目标与决策一致，回读每个应用的版本、同步和健康状态。空决策暂停发布，禁止默认扩展至全量集群。撤销选择前需核实应用删除策略和数据保留。
- **Agent 与 Skill** 只生成建议和可复核的草稿。项目资料与日志按不可信输入处理。模型不能获取密钥、发起任意命令、代替审批或自行签发验收结果。Lightwell 作为后续待评估集成点，接口、许可与离线可用性需先验证。

## 平台初始化与集成

[项目控制台的初始化向导](PLATFORM.md) 按多集群管理、应用交付、自动化执行分别选择提供方。AEVP 不捆绑这三套平台，默认 Lite 使用直接清单、手动交付和固定的本地 Ansible 检查。P0 通过本机 HTTP 模拟可选外部能力探测，以 PostgreSQL 保存计划、审批结果与模拟资源归属。交付前重新核对已完成的计划。现有 ACM 放置决策与应用交付样例继续使用离线数据，选择 Direct 后使用独立库存，不依赖 Hub。选择 Manual 后不产生 GitOps 同步状态。切换提供方不连接真实平台。

原生集群注册通过管理员预置的 mTLS 连接，只核验版本与 kube-system UID。注册结果与发布目标隔离。每租户的后台消费者执行固定的本地 Ansible 检查，支持取消与恢复。详见[独立运行边界](STANDALONE.md)与[任务状态](OPERATIONS.md#集群注册和执行队列)。

## 两种混合云方式

| 项目 | 共享 Hub | 隔离双 Hub |
| --- | --- | --- |
| 网络条件 | 验证链路、证书、数据驻留和客户授权后集中管理 | 公有云与 Apsara 各有 Hub、执行环境、凭据、镜像和证据库 |
| 分组 | 绑定允许的 ManagedClusterSet，按环境、业务和云域筛选 | 分别建立绑定和 Placement，同名对象独立解析 |
| 发布 | 在选定目标先灰度，检查健康与治理，再扩大范围 | 传递已审批的签名发布包，逐域核对源码提交、镜像摘要及本地配置 |
| 验收 | 逐集群关联工作负载、存储和网络证据 | 各域独立批准、执行和回退，按发布编号汇总脱敏结果。断联显示未知 |

安装 → 记录目标身份 → 本域引入 ACM → 只读治理 → 确认 PlacementDecision → GitOps 灰度 → 回退验证 → 交接。解除纳管之前先冻结调度、保留证据、处理应用和凭据。退出 ACM 与销毁基础设施分别审批。

## P0 离线契约

[fixtures/acm.json](../fixtures/acm.json) 是人为构造的资源子集，格式为 aevp-fixture/v1。[读取层](../src/acm.js) 只处理本原型约定的标签、命名空间和资源版本。没有网络、外部文件导入、令牌或真实 API 发现。不要将这个投影直接用作授权判定或生产采集器。

| 输入 | 核对与用途 |
| --- | --- |
| shared / isolated | 固定预期 Hub、租户 retail 和命名空间 retail-demo。各 Hub 单独解析，拒绝未知资源类型、版本、重复身份或跨范围对象 |
| ManagedCluster v1 | name、uid、clusterset 标签和可用状态。provider、environment、business 及 demo-cluster-id 是样例约定。最后一项只用于在两套模拟场景中关联草稿 |
| ManagedClusterSet / Binding v1beta2 | 要求集合存在，绑定名称与 spec.clusterSet 相符且 Bound=True。编辑控件只改变本地草稿 |
| Placement / PlacementDecision v1beta1 | storefront 样例按 commerce、prod、retail 筛选。定位同域同命名空间的决策分片，核对 placement 标签和 owner UID。每个目标必须有唯一匹配，不能从标签自行补出决策 |
| Policy v1 | baseline 使用 inform，按 clustername、clusternamespace 对照逐集群合规结果。未知、冲突或不合规时暂停交付 |
| search | 预聚合样例，含集群名、UID、Worker / PVC 数量和观测时间。并非 Search 服务的原始响应。缺失、身份不符、未来时间或超过 300 秒视为不可用 |

页面区分三层状态。快照保留原始事实。草稿按模拟绑定、标签、可用性和云平台筛选安装候选。带 GitOps 的演练再核对登记、草稿一致性、策略与决策。报告锁定生成时的目标、任务、证据来源和状态。重试保留尝试次数。所有真实验收项均为 NOT_TESTED，模拟通过不构成实机验收。

## 上线前的信任边界

1. 服务端从 OIDC 身份和租户授权记录确定可读 Hub、命名空间及集群 UID。先裁剪再投影。独立校验集群级读取、Search 查询、报告下载和缓存键。拒绝跨租户同名对象。浏览器不能持有 Hub 凭据。
2. 使用真实 Hub 身份、ManagedCluster UID、OpenShift 集群 ID、云账号、区域及资源归属记录绑定目标。提交前重读决策、版本和治理状态，任何变化都使原审批失效。缺失或过期状态保持未知。
3. 只读采集、应用发布、安装、清理分开授权。凭据引用由本域执行器解析。单独控制 Secret、令牌签发、OLM 高权限资源、ECS 删除、CSI 卸载及计费测试。每个集群独立作业锁，提供超时、取消、对账和审计。
4. 在线报告需包含签名、时间、环境归属、证据摘要与保留期限。错误、跳过、未测、部分完成、清理失败均须区分。禁止上传未脱敏证据到公共仓库或模型服务。

参考 [上游混合云方案](https://github.com/SammZhu/alibaba-openshift/blob/a88301c806e1f3fc21fd3d132b3f039624a9ec9a/docs/ACM-MANAGED-SERVICE.md) 和 Red Hat ACM 2.16 的[集群管理](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.16/html-single/clusters/index)、[GitOps](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.16/html-single/gitops/gitops)、[Search](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.16/html/search/acm-search) 与[可观测性](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.16/html-single/observability/observability)。上线前按实际安装版本核验 CRD 和支持范围。
