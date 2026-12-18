# 平台初始化与集成管理

[启动与停止控制台](OPERATIONS.md#项目控制台) · [接口和角色](BACKEND.md) · [测试入口](OPERATIONS.md#平台集成测试)

## 演练范围

AEVP 分别对接多集群管理、应用交付和自动化执行服务，不随 Operator 打包这些产品。P0 只调用本机临时 HTTP Mock Server。无需产品许可、真实凭据、集群或云账号。所有版本、能力、归属和安装结果都是合成数据。即使显示 Complete，实机结论仍为 NOT_TESTED。

## 首次接入

1. 按[操作指南](OPERATIONS.md#项目控制台)从仓库根目录运行 portal.yml，打开本机项目控制台。单文件 index.html 中的安装向导用于 OpenShift 集群安装草稿，平台初始化需登录本机项目控制台。
2. 以 north 的 engineer 登录，选择「平台初始化」。客户没有三款红帽产品时点「社区版」，会选中 OCM、ArgoCD、AWX。也可以只替换其中一项，例如使用 ACM、ArgoCD 和 AWX。预设只改产品，模式需逐项核对。
3. 三项均选「接入已有实例」，模拟环境选「已有客户实例」。点击「发现组件并生成计划」，查看版本、探测路径、能力、资源归属、UID 和限制。展开「平台资源及状态」查看 9 个对象。若已模拟创建其他产品，改用另一空闲租户或沿用库存中的产品。
4. 退出后以同租户 reviewer 登录，核对计划摘要、组件和归属，选择「批准计划」或「驳回」。工程师无法自行审批。不同角色可以在不同浏览器窗口操作，切换窗口后点「刷新数据」。
5. 回到 engineer，点击「执行已批准计划」。上述只读接入不会增加创建计数。点击「复核幂等性」，尝试次数及资源 UID 应保持不变。viewer 可查看状态，没有审批或执行权限。
6. 到「作业与发布」选择公有云或专有云，演练本地 Git 版本。已生成平台计划的租户必须先完成初始化，且多集群管理和应用交付都需接入或模拟安装。后端重查批准时的发现结果与库存，异常时拒绝执行。自动化可停用，Git 演练不下发 AAP / AWX 作业。未生成过计划时保留独立 Git 演练。

## 兼容性判断

下表为[适配器测试样例](../backend/adapters.py)，只对比主次版本号，不代表产品生命周期、实测兼容性或厂商支持范围。每项独立选择，共八种产品组合。

| 职能 | 企业版样例 | 社区版样例 | 必需能力 | 可选能力 |
| --- | --- | --- | --- | --- |
| 多集群管理 | ACM 2.16.0 | OCM 0.16.0 | ManagedCluster、集群集、Placement 和决策 | Policy、Search |
| 应用交付 | OpenShiftGitOps 1.18.0 | ArgoCD 2.14.0 | Application、ApplicationSet、AppProject | GitOpsCluster 桥接 |
| 自动化执行 | AAP 2.6.0 | AWX 24.6.1 | 作业模板、作业、启动接口 | 平台网关 |

社区版样例故意省略可选能力，界面提示限制。现场是否具备扩展需重新发现，不能从产品名推断。缺少桥接时不能假定目标已注册到 Argo CD。缺少治理或搜索也不能视作合规通过。缺少必需接口、健康异常、未验证版本或归属冲突会阻止审批。

多集群与交付适配器分别请求模拟的 `/apis/cluster.open-cluster-management.io` 和 `/apis/argoproj.io/v1alpha1`。AAP 样例走 `/api/controller/v2/`，AWX 走 `/api/v2/`。各入口返回统一的模拟能力摘要，未实现真实 API 响应解析、登录、证书校验或产品部署。原 ACM 放置、Git 交付和自动化样例仍独立模拟。

参考 [OCM Placement](https://open-cluster-management.io/docs/scenarios/distribute-workload-with-placement/)、[ACM 与 GitOps](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.16/html-single/gitops/gitops)、[Argo CD ApplicationSet](https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/Generators-List/)、[AAP 控制器 API](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.6/develop-assembly_controller_api_browsing_api) 和 [AWX API](https://docs.ansible.com/projects/awx/en/latest/rest_api/conventions.html)。

## 接入模式与恢复

| 模式 | 预期动作 |
| --- | --- |
| Existing / External | 只读观察已有或外部模拟实例。找不到实例时阻止审批，不接受外部地址 |
| Install | 空位才模拟创建。已存在时必须同时匹配本租户、提供方和预期 UID，禁止接管客户资源 |
| Mock | 仅预览能力，不创建资源，不满足发布所需的接入条件 |
| Disabled | 跳过此项，不卸载和删除。全部停用时无法审批 |

- **续跑**　用另一空闲租户，三项选择「模拟安装」，模拟环境选「首步后中断」。审批后首次执行为 Failed，已完成项包含 fleet。可正常停止并重启控制台，用新令牌登录同一租户，点击「继续未完成步骤」。应只补齐剩余两项，首次从空库存开始时累计创建 3 个。再次执行不增加计数。
- **保护**　在空库存选择「归属冲突」或让「模拟安装」遇到「已有客户实例」，验证计划阻塞。模拟库存优先于环境样例，已有记录无法借切换环境覆盖。停用、驳回、重新发现均不会删除模拟资源。
- **重新审批**　每个租户只保留最新计划。重新发现会产生新摘要并使旧审批失效。摘要绑定租户、随机值、选项、模拟环境和发现记录。409 时先刷新，核对角色、计划和 UID。若归属或版本发生变化，排查后重新发现并复核。
- **故障范围**　PostgreSQL 按请求事务保存计划及库存，行锁串行化更新。中断样例在提交前记录已完成步骤。未提交的事务会回滚。该测试不保证真实远程调用与本地数据库之间的原子性。

## 资源与 API

[五类平台 CRD](../config/crd) 均使用 v1alpha1、命名空间作用域、Simulation、不可变 spec 和独立 status。每个计划投影到本租户的 north-demo 或 south-demo 命名空间。

| 资源 | 数量 | 内容 |
| --- | --- | --- |
| AEVPPlatform | 1 | 租户、三个集成引用和当前计划摘要 |
| PlatformIntegration | 3 | 职能、提供方、模式、凭据绑定及发现状态 |
| CredentialBinding | 3 | 同命名空间的样例 Secret 名称和访问级别，不读取或存储实际密钥 |
| PlatformHealthCheck | 1 | 汇总必需能力缺失和可选能力限制 |
| PlatformInitialization | 1 | 摘要、审批阶段、尝试次数和完成步骤 |

控制台从 PostgreSQL 生成对象投影。临时 Kubernetes API Server 单独验证准入和状态写回。控制台不会向用户集群提交 CR。

以下为 `POST /api/v1/discover` 的请求体示例。禁止传入地址、凭据或租户字段。

```json
{
  "selection": {
    "fleet": {"provider": "OCM", "strategy": "Existing"},
    "delivery": {"provider": "ArgoCD", "strategy": "Existing"},
    "automation": {"provider": "AWX", "strategy": "Existing"}
  },
  "scenario": "ready"
}
```

环境可选 ready、empty、foreign、missing、unsupported、unhealthy、interrupt。读取 `GET /api/v1/workspace` 返回的 `platform.plan.digest`。同一路径前缀下的 accept-plan、reject-plan 和 initialize 均使用 POST，只提交 digest 字段，必须使用完整摘要。不得把临时登录令牌写入文档、提交记录或测试数据。
