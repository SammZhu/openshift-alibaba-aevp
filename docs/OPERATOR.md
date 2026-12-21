# AEVP Operator · 离线控制器设计

[操作步骤](OPERATIONS.md#operator-离线演练) · [总体架构](DESIGN.md) · [下一阶段](ROADMAP.md)

## 共享介质

[批次调度](MEDIA-BATCH.md)在批准后复核租户 PVC 和挂起的 Job，再由现有本地 Worker 调用 Ansible。没有给 OLM 管理器扩权。数据库配置与对象票据通过独立只读目录投影。

[介质操作与验收](OPERATOR-MEDIA.md)覆盖命名空间独立的 RWX 声明、工作 Pod 准入预检、[独立 Job 离线验证](MEDIA-SYNC.md)、共享 PostgreSQL 租约和冻结计划保护。此功能在源码 Portal 的临时 API 中演练，保持独立 OLM 管理器的权限边界。尚需验证真实 CSI 挂载和跨节点接管。

## 当前边界

[独立 Operator 交付](OPERATOR-DELIVERY.md) 使用 Lease 选主，持续协调全部 11 类模拟资源，另有两类[内部记录](OPERATOR-DELIVERY.md#审批审计与执行回执)保存审批观察结果和可选的外部模拟执行回执。独立控制器要求[具名签名审批](OPERATOR-DELIVERY.md#实名审批与独立归档)，并在临时 API 中验证 [AAP 模拟对账](OPERATOR-DELIVERY.md#aap-离线对账)。[企业控制回归](ENTERPRISE.md)另行验证 Portal 身份、持续审计、PostgreSQL 共享调度与签名计划。运行时按安装命名空间隔离，仅处理显式标记的资源。下文的模拟审批、执行器和 PostgreSQL 恢复只用于对应的源码演练。

单会话模式使用 [Ansible](../simulate.yml) 编排单次回放，依次校验资源、触发事件、启动新控制器进程、保存状态并验证报告。每次演练只有一条资源链和一个模拟作业。两个样例共用 [ACM 读取层](../src/acm.js) 和双 Hub 合成快照。单文件 Portal 仍在浏览器内独立推演任务。[项目控制台](BACKEND.md) 通过本机 API 调用模拟协调，默认 Standalone 不启动 Kubernetes。选择 [Operator 离线形态](OPERATIONS.md#运行形态切换) 后，控制台将平台对象写入临时 API Server 并核对归属和状态。该模式是按请求协调的离线实现，未部署到客户集群。

[11 类 CRD](../config/crd) 使用实验 API 组 `aevp.sammzhu.github.io/v1alpha1`。下表列出 6 类业务资源，命名空间样例为 retail-demo。另有 [5 类平台资源](PLATFORM.md) 使用 north-demo 或 south-demo，模式仅允许 Simulation。每份定义均有 status 子资源、Ready 条件、observedGeneration 及阶段和原因列。下表的 Ref 均为同命名空间名称。

| 资源 | spec 输入 | status 与作用 |
| --- | --- | --- |
| Assessment | tenant、target 中的 hub、name、uid、clusterID | Ready 或 Blocked。要求唯一 Hub，匹配合成集群身份、绑定、可用性、决策、治理与 300 秒时效 |
| InstallationPlan | assessmentRef、catalogRevision、installationMethod、workers | Ready 时生成 planDigest。样例限定 1–30 个 Worker，此范围仅为测试约束 |
| ValidationRun | planRef、cancel | 记录审批等待、阻塞、作业 ID、原计划摘要和结果 |
| EvidenceReport | runRef | Pending 或 Available。绑定 runUID，保留 outcome、可用的作业 ID 和摘要，实机结论固定为 NOT_TESTED，liveEvidence 固定为 false |

[公有云样例](../config/samples/public-lab.yaml)和[专有云样例](../config/samples/apsara-lab.yaml)只包含用户输入。模拟 API 为其补充固定的测试 UID 与初始代数。离线校验禁止样例预填 status、审批和未知 spec 字段。CRD 中的 CEL 更新规则锁定 Assessment、InstallationPlan 和 EvidenceReport 的 spec。ValidationRun 允许 cancel 从 false 变为 true。其他字段修改需要新建资源。临时 Kubernetes API Server 验证准入规则，OpenShift 现场准入仍待验证。

在 [metadata.yml](../metadata.yml) 模式下，ApplicationDelivery 记录应用、项目、仓库与 Placement，ApplicationRelease 固定运行、Git 提交与镜像摘要，并记录模拟同步与健康状态。两者的 spec 创建后固定，更新需生成新对象。

## 状态转换

| 当前状态 | 触发 | 下一状态 |
| --- | --- | --- |
| 未创建状态 | 首次协调 | Pending |
| Pending / Blocked / AwaitingApproval | Hub、身份、决策、治理、目录或引用不符 | Blocked，清除旧审批 |
| Pending / Blocked / AwaitingApproval | 目标及计划有效，缺少匹配审批 | AwaitingApproval |
| AwaitingApproval | 同一运行的审批在有效期内，且复核目标与计划摘要相符 | Running，首次提交创建模拟作业 |
| Running | 进程重启或重复协调 | 查询原作业，保持原 jobID |
| 非终态 | 主动取消、删除运行 | Cancelled，已有模拟作业同步取消 |
| Running | 发现审批撤销、到期、目标失效或计划变化 | Cancelled，不自动重试 |
| Running | 已收到匹配作业的首次终态事件 | Succeeded、Failed 或 Cancelled |
| 任一终态 | 重复协调、迟到回调、迟到取消 | 保留原结果，禁止重新派单 |

Ready=True 在 Assessment 和 InstallationPlan 表示校验完成，在 ValidationRun 表示模拟成功，在 EvidenceReport 仅表示报告已生成。使用 phase 和 conditions[0].reason 定位失败。Ready 值不变时保留 lastTransitionTime。可恢复的阻塞重新满足条件后仍需新审批。终态重试须使用新的运行身份。

## 审批与重启

- [控制器](../operator/controller.cjs) 对排序后的 JSON 计算 SHA-256。摘要包括命名空间、评估和计划 UID、两份 spec 与目标 ACM 投影。持久化模式还包含应用交付与发布配置。投影含数据时间，因此更新样例采集时间也会要求重新批准。
- [事件适配器](../operator/step.cjs) 为演练生成独立模拟审批，绑定命名空间、运行 UID 及计划摘要。时钟固定，审批有效期 60 秒，到期即失效。用户 spec 不能直接声明已获批。
- 以命名空间和运行 UID 生成作业标识。模拟执行记录与资源状态分开保存。故障注入测试在提交后、状态写回前中断，再用序列化记录恢复，核对仅提交一次。缺失既有作业记录或身份冲突时停止并报错。单会话入口只在进程内恢复。另一个 [PostgreSQL 入口](PERSISTENCE.md) 通过事务、行锁和接收记录验证跨进程恢复与并发重试。
- 执行器只接受匹配作业的首次终态回调。作业已结束时优先记录该结果。报告绑定原运行身份，删除报告不会取消执行或回收云资源。报告生成后不随草稿变化。

## 验证范围

[资源校验](../operator/contract.py) 使用随依赖安装的 Kubernetes 1.33 严格 JSON Schema 检查 CRD 外层定义，再从每份 CRD 提取 schema 检查输入和全部回放状态。[回归测试](../tests/operator.test.cjs) 在两套样例上分别检查审批、漂移、撤权、幂等与报告边界。

基础校验不编译 CEL。[临时 API Server 测试](../verify-apiserver.yml) 另行启动 Kubernetes 1.33.0 与 etcd，创建 11 份 CRD，校验真实准入、并发冲突及只读访问。Apsara 样例以 API Server 返回的资源身份进入模拟协调器，通过 /status 写回并回读报告。启用 test_manager 后还会在单独的临时控制面安装 13 份 CRD，验证轮询、审批、执行回执、进程重建与 ServiceAccount 授权。两进程在临时 API 上竞争真实 Lease，使用加速时钟测试超时接管。持续 watch、生产故障切换与现场准入仍待验证。参见 [Kubernetes 自定义资源规则](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/) 与 [Kubebuilder envtest](https://book.kubebuilder.io/reference/envtest.html)。
