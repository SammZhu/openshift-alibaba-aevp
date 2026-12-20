# 设计方案 · ACM 驱动的工程评估与验收

[首页](../README.md) · [操作指南](OPERATIONS.md) · [开发路线](ROADMAP.md)

## 交付对象

客户授权一个有期限的测试空间，指定云账号范围、资源预算、专用 Worker 池、测试数据和清理责任人。架构师确认可行性与容量，交付工程师执行受控作业，客户验收人员复核证据。P0 在本机演练这条路径。下表描述目标产品。

| 客户交付 | 需要留存的结果 |
| --- | --- |
| 云环境及部署可行性 | OCP 与组件版本、CPU 架构、镜像可达性、配额、DNS、VPC 和权限缺口，逐项给出可行、有条件或阻塞 |
| 架构设计与资源规划 | 管理域、可用区、控制面及 Worker 规格、磁盘等级、拓扑、容量、成本上限和故障域 |
| 图形化集群部署 | 冻结配置、组合版本、调度位置、阶段回执、集群身份与就绪状态、访问交接记录 |
| 存储、网络、身份验证 | PVC 读写与快照恢复校验、LB 与 DNS 探测、OIDC/LDAP 登录及越权拒绝证据 |
| 自动化与验收报告 | 固定输入、作业 ID、每个目标的状态、重试、脱敏证据摘要、现场复核人和清理结果 |
| 可复用工程 Skill | 版本、适用条件、参数白名单、风险、审批要求、固定 Ansible 入口、证据格式和恢复流程 |
| 后续适配与维护 | 组合版本、适配矩阵、升级和回退演练、凭据期限、组件健康与定期复验计划 |

## 系统职责与数据流

```mermaid
flowchart LR
  U[授权用户] --> P[Portal]
  P --> O[AEVP API 与协调器]
  H[本域 ACM Hub] -->|只读清单、决策与治理| O
  O --> DB[(PostgreSQL 元数据)]
  O -->|已选 AAP| T[本域 AAP 工作流与调度]
  O -->|已选 Local| L[本域持久队列与独立执行器]
  T --> A[批准的 Ansible 安装步骤]
  L --> A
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

## 集群部署与调度

[现场交接](SITE.md)从成功演练的租户签名回执中提取允许交付的安装字段。Ansible 核验上游 Inventory，生成隔离的配置草案。现场审批方独立确认实际地域、域名、可用区和规格，配置摘要同时绑定回执范围、Inventory 摘要和变量。模拟计划的预算不代表现场可用额度。

[最终检查与联调](DISPATCH.md)将站点签名链与离线运行分开。服务按项目验签，重新渲染配置并复算计划。预览摘要绑定授权包、身份、目标预留、凭据版本及预算。提交、观测入账和释放使用同一项目容量锁，数据库唯一约束阻止同一授权重复启动。队列执行前和每阶段重新校验。重启接管时将未完成的 Running 标为 Unknown，保留占用。现场用量按范围、事件摘要、递增序号与前一包摘要关联，独立双签确认清零。

[执行适配器](../backend/install_transport.py)按六阶段映射锁定的公有云与 Apsara 入口。受信操作机需单独提供只读完整项目、安装配置、凭据插件及入口哈希。Local 通过私有临时文件传递租约，受限环境运行指定任务。AAP 客户端仅传意图摘要、阶段号和配置摘要，核对工作流模板、Inventory、作业标识和实际变量，启动响应丢失不重发。专用联调工作流允许提交这三个变量，与只读发现所检查的无提示生产模板分开。不能据此放宽生产门禁。

[接入向导](CLOSURE.md)按当前租户、目标和有效事件派生任务单。浏览器不传命令或连接参数。操作机以 Ansible 编排，复算任务单和冻结摘要，比较候选资源与独立签名库存。两端都不能据此认定实际费用或回收资产。执行代理每阶段检查授权锚点，仅运行仓库内固定断言。执行密钥签署结果后，原操作员回传，租户库按授权摘要唯一存储。显示时重验身份、签名及时效。后续阶段与用量变更分别走原有签名事件。

AAP 安装模板的创建权限与日常读取权限分离。专用操作机根据冻结任务、控制器与依赖生成摘要，显式确认后预留本地状态并逐项创建，最后回读核对完整图。任何中断都要求独立复核。该状态目录必须单写，不支持多操作机并发创建。归档只打包固定清单中的签名记录、证据索引和说明，复核方从可信原件逐字节重建，禁止执行或解压外来内容。

[首次接入](ACCESS.md)先验证签名冻结窗口。发现过程按 subject 标签分页，使用独立的只读身份。公有云验证 STS 主体，Apsara 校验域、组织、资源集与受信端点。候选列表独立于安装库存和计费，缺失记录不自动清零。

签名回执携带六阶段任务。安装工作流编译器将任务映射到已签名的上游归档，并按成功边逐节点比对客户 AAP。观察者按冻结摘要登记作业，备用机用同一意图与预期代次获取过期租约，仅能查询远端状态。现阶段只在初次授权窗口提供观察接管，阶段进度仍通过独立签名事件导入。

验收时先将八份证据摘要绑定 Completed 事件。执行人与原审批人再对同一事件和清零回执签署验收包。租户库持久化去重，展示时重新核验签名和最新用量。材料复核不触发安装或释放预算。

[首次安装准备](PILOT.md)把现场凭据和配置留在操作机。Portal 只消费签名摘要与用量。首次冻结由独立身份对已验签源码、镜像报告、环境、目标、事件锚点和验收标准共同签名。原生采集依据独立签名的资源范围逐项查询，公有云匹配实例账单，Apsara 使用域内费用导出。浏览器不能提供 SDK 端点或令牌。

专用 AAP 验证工作流使用 AEVP 项目，按组织、域、依赖和提交派生名称，创建回执记录在操作机。生产发现仍使用上游安装项目。Vault 动态插件支持原租约续期和每次重读 Agent 令牌。共享账本使用数据库时钟与代次拒绝过期写入，接管只能查找已登记的意图。数据库触发器记录执行身份和结果，独立角色导出并另签。此路径限企业执行器演练。Portal 的 Local 与 AAP 联调队列在中断后仍进入人工对账。

[凭据网关](../backend/secret_store.py)定义独立的 mTLS 租约协议，签发时绑定项目、槽位、版本、授权摘要和阶段，校验受众、有效期与撤销状态，结束时请求回收。每份租约上限 300 秒，余期不超过 30 秒时在原授权下重新签发，再撤销旧租约。新旧租约均须通过受众和活跃性校验。Local 原子替换私有文件，AAP 每次请求重新取值。单个任务或工作流最多等待一小时，授权到期不能续延。Portal 只接合成网关、受限 Ansible 验证任务和内存工作流，HTTPS 客户端通过回环测试。日志仅接收固定状态与操作元数据。[独立现场复核与采集](FIELD.md)从锁定模板生成完整参数复核稿，凭据只留引用。签名链和配置通过后，现场 Ansible 可按目标索引向只读网关请求资源及费用。同一快照逐项配对，月内已计费用和模拟峰值分开保留。Portal 只接收签名结果，不能指定采集地址。

[专用工作流](../backend/aap_contract.py)复用审批拓扑与项目锁检查。失联时按当前模板查询作业，拒绝不完整列表、错域和多匹配。取消仅发送一次，接受响应后仍需回读相同作业的 canceled 状态。撤权优先于远端操作，失去身份时须由获授权的其他操作员核查远端作业。

[完整镜像检查](READINESS.md#完整发行内容与配套镜像)从受信 Release 镜像读取 ImageStream，以其中的摘要逐项核对介质。配套清单绑定[六个 sidecar 与 Bundle、Catalog](../fixtures/companion-lock.json)。Apsara 另用独立构建公钥验证三个源码提交与重建摘要。管理员报告只保留数量、平台和指纹，不向 Portal 暴露介质、签名私钥或构建日志。

现场授权、撤销、进度和对账以每目标事件链记录。PostgreSQL 行锁串行导入，签名、序号、前序摘要和阶段迁移共同约束恢复。Portal 信任管理员配置的两个外部签署方，无法独立证明外部任务或证据内容。Failed 或 Unknown 后须经 Reconciled、Authorized 方能报告下一阶段。每次读取重验事件链，不会回写离线作业的状态。

部署演练由三层检查约束。管理员可在 [Ansible 检查](READINESS.md)中核验镜像和工作流，独立信任的报告摘要进入冻结计划。reviewer 审批后，engineer 核对本次变更，五分钟内在同一事务消费确认、登记尝试并预留预算。确认不会授予现场权限。执行器以 PostgreSQL 会话锁排他派单，写回检查点与终态时再比对本轮领取标识。锁丢失后不会自动重放，跨节点仍需一致的版本、签名密钥和项目配置，未实现跨节点工作目录迁移。

Local 默认使用进程，可在 Linux 源码服务选择[独立 UBI 环境](../execution-environment.yml)。固定本地镜像 ID 随计划冻结。容器无网络、只读根文件系统、无宿主挂载，仅用标准输入接收演练参数和任务摘要。AAP 报告记录受限工作流的采集时状态，不改变模拟调度，也不证明模拟路由对应现场资源。

[图形化部署路线](ROADMAP.md#从-portal-部署-openshift-集群)面向新集群。下述设计尚未开放实机执行。首个目标是在一台获授权的 RHEL 管理机上，仅凭 Standalone、PostgreSQL 与本域 Ansible 环境完成安装。待装集群本身不能成为启动执行器的前置依赖。已有管理集群的客户可以使用 Operator 运行 AEVP。

### 当前离线实现

1. [部署向导](../backend/deploy.js)只提交库存摘要和结构化参数。后端按[部署模型](../backend/deploy_plan.py)重新生成计划，绑定每个目标的授权槽位、版本锁、镜像、预算、调度域和执行方式。自定义名称不授予新权限。原有预检和部署使用不同入口，不能相互派单。
2. [部署组合锁](../fixtures/deployment-lock.json)来自 alibaba-openshift 的镜像锁、清单模板与两个控制器的 CRD。使用[离线比对](../verify-deployment.yml)核验固定提交对象。当前只投影机器模板的实例类型与地域、分区副本、CSI 云盘、默认存储类和 NAS 开关。生成的片段用于核对字段和类型，不可直接提交给 API Server。
3. 同一项目队列串行处理目标。审批后一次性预留整批容量和费用。Local 使用隔离临时目录调用[固定 Ansible Playbook](../backend/deploy-local.yml)，逐阶段检查任务顺序和配置，持久化已确认的进度。AAP 使用[回环控制器](../backend/workflow.py)，仅提交模拟标志、意图摘要、冻结摘要、调度约束摘要和库存引用。公有云模板 41、专有云模板 42 均为样例。工作流查询、子作业编号、受理后断链与取消均在本机模拟。无法确认时停止，不切换 Local。
4. [逐目标记录](../backend/deployment.py)与模拟接收记录保存在租户 PostgreSQL。成功目标跳过重试，失败后重新核对冻结内容并预留。成功签名回执绑定工作流摘要和各目标结果。独立验签只证明签名和离线结果匹配，无法证明云上状态。

### 交付与派单的信任边界

```mermaid
flowchart LR
  S[三仓固定提交] --> B[构建源码包]
  B --> K[隔离签名机]
  K --> V[验签与文件树核对]
  P[独立公钥与随版索引] --> V
  V --> F[冻结部署计划]
  T[无材料的 Lite 样例] --> F
  F --> A[独立复核与预留]
  A --> W[集群目录锁]
  W --> L[Local 独立 Ansible 检查]
  W --> C[AAP 模板比对与回环调度]
  L --> R[签名回执 NOT_TESTED]
  C --> R
```

- **交付包**　[构建与验证](../delivery.yml)读取部署、CAPI 与 CSI 固定提交的 Git 归档。随版[索引](../fixtures/delivery-index.json)绑定文件名、模式、内容摘要及部署锁。接收端先验证完整 tar 的 Ed25519 分离签名，再在内存中逐项核对。公钥和索引由管理方控制，禁止随请求替换。源码一致性不证明发行镜像可用、制品未撤销或现场已授权。
- **执行环境**　[部署门禁](../backend/install_guard.py)记录主机架构、Python、Ansible、启动代码和依赖安装记录摘要。每次 Local 派单核对执行文件与依赖内容，在专用目录运行隔离解释器。宿主解释器、安装记录和 AEVP 文件属于可信基线。进程仍共享操作系统用户、内核和网络，不接收不可信脚本。外部安装包永远不会进入执行搜索路径。
- **归属**　租户、云域、集群名组成稳定目录标识。目录归属文件与本地排他锁阻止误用，同一次重试只复用数据库确认的进度。此机制不提供跨主机互斥、云上身份绑定或真实安装状态备份。
- **调度**　[模板清单](../config/install-scheduling.json)与请求独立，冻结时生成允许值，派单前及每次推进工作流前比对模板、项目提交、执行环境、库存、凭据引用、实例组、审批、并发、切片、定时和提示参数。出现差异时作业失败，清理仍活动的模拟工作流。实际 AAP 的实例组、工作流节点及权限仍需独立联调。
- **实机门禁**　执行队列只接受 Simulation。「实机安装」可导入现场记录并启动本地联调，无法通过签名事件解锁派单。现场云身份、真实操作权限与发行方信任尚待验证。计划冻结、审批、派单、检查点与重试重新核对当前材料，签名回执保留当时的检查记录。[操作指南](OPERATIONS.md#安装交付包与执行门禁)说明各状态与恢复方式。

以下表格和实机步骤是授权接入目标。当前没有运行上游安装任务、向集群提交 CR、连接外部 AAP 或签发实机报告。

### 复用现有三个工程

| 工程 | AEVP 负责的衔接 | 执行与验收 |
| --- | --- | --- |
| [alibaba-openshift](https://github.com/SammZhu/alibaba-openshift/tree/a88301c806e1f3fc21fd3d132b3f039624a9ec9a) | 将向导参数映射到该版本的 inventory、配置样例和受控变量。冻结部署仓库提交、[组合版本锁](https://github.com/SammZhu/alibaba-openshift/blob/a88301c806e1f3fc21fd3d132b3f039624a9ec9a/ansible/vars/images.yml)及目标域镜像摘要 | Ansible 编排镜像、网络与基础设施、OpenShift 安装、CCM、CAPI、CSI 和平台回归。保留原有归属登记、安全审计与清理流程 |
| [openshift-capi-alicloud](https://github.com/SammZhu/openshift-capi-alicloud) | 向导收集 Worker 池、实例规格、可用区、副本与伸缩范围 | 由上游 Ansible 创建 MachineDeployment，CAPI 管理 Worker 和 ECS 生命周期。回读期望与就绪副本、节点、实例及归属，禁止 Portal 绕过控制器直接删机 |
| [alibaba-cloud-csi-operator](https://github.com/SammZhu/alibaba-cloud-csi-operator) | 配置云盘、NAS、StorageClass 和快照验证范围 | 通过上游部署流程配置 AlibabaCloudCSIDriver，复核驱动状态和实际卷读写，按授权验证快照恢复。停用和卸载独立审批，保留消费者及资源归属保护 |

版本以部署工程锁定的源码和镜像为准。公有云核对发布摘要，Apsara 核对对应源码及域内重建摘要。AEVP 管理机架构与 OpenShift 目标平台、组件镜像架构分别校验。目录快照用于展示，实际派单只接受与审批版本一致的签名交付物和固定入口。

- **公有云**　按[安装指南](https://github.com/SammZhu/alibaba-openshift/blob/a88301c806e1f3fc21fd3d132b3f039624a9ec9a/QUICKSTART.md)选择 Assisted 的 `site.yml` 或 Agent-based 的 `site-agent.yml`。首次安装按[安全指南](https://github.com/SammZhu/alibaba-openshift/blob/a88301c806e1f3fc21fd3d132b3f039624a9ec9a/docs/PLATFORM-SECURITY.md)分步核验 07 后的集群身份、OLM 基线、08a、08、10、专用 Worker 客户端与 12。首次安装不直接一键重跑 `site-post.yml`。
- **Apsara**　按[专有云指南](https://github.com/SammZhu/alibaba-openshift/blob/a88301c806e1f3fc21fd3d132b3f039624a9ec9a/docs/apsara/QUICKSTART.md)在域内执行 `site-apsara.yml`，使用受控的阶段范围。需要 OADP 时在 07 后等待订阅审批。至 10 后核验安全基线并创建专用 Worker 客户端，再进入 12。后续计费测试单独授权，禁止包装入口与分步任务重复执行。

### 两种执行方式

AEVP 的运行形态（Standalone 或 Operator）和每个目标的执行方式（Local 或 AAP）独立选择。Portal 提交同一份结构化部署计划。后端校验权限、冻结输入、预留资源、分域派单并汇总结果。调度方及其绑定写入每个目标的审批摘要。

| 执行方式 | 谁负责调度 | 必须验证 |
| --- | --- | --- |
| Local，默认 | 本域持久队列负责排队、锁、并发上限与恢复。独立执行器在受控 Ansible 环境中运行批准的 Playbook 和 Role | 无 AAP、ACM、GitOps 及其社区版本也能完成安装、状态查询、取消、恢复和证据交接。浏览器退出后作业继续 |
| AAP，可选 | AAP 负责工作流依赖、审批节点、作业模板、Inventory、Credential、执行环境、实例组、队列并发和定时调度。AEVP 仅提交已批准的工作流并跟踪其子作业和事件 | 模板、项目提交、环境摘要和调度域与计划一致。回传工作流及子作业 ID。等待调度后在实际写入前重新校验授权和预算。独立定时触发也要经过同样的校验 |

- **新建身份**　安装前锁定租户、云账号、域、地域、集群名与目标 ID。首次安装后核验资源栈归属、API 和 clusterID，建立不可静默替换的身份绑定，再开放后续操作。ACM 可在安装完成后接管多集群纳管与治理。
- **状态与凭据**　沿用原工程每集群唯一的持久安装目录。AAP 作业在不同节点运行时须访问同一受控状态或固定到原操作机。工作区、凭据、镜像和证据留在授权域内。执行时解析短期引用，浏览器不能传入任意命令、额外变量、跳过任务或原始密钥。
- **调度与故障**　每个目标同时只有一个调度方。按部署 ID、目标、冻结版本和阶段记录幂等键。对于 AAP 受理后超时、本地进程失联等情况，保持占用并显示「待对账」。先按作业 ID 与资源归属确认执行结果，禁止自动切换到另一执行器重发。切换需排空原调度、核对状态、重新冻结并审批。Worker 续期另按[原工程的交接流程](https://github.com/SammZhu/alibaba-openshift/blob/a88301c806e1f3fc21fd3d132b3f039624a9ec9a/docs/ACM-OFFLINE.md)办理。
- **取消与成本**　取消请求先停止新阶段，确认在途任务及已创建资源。将已创建的资源转为实际占用，未核实部分保留预留，只释放已确认未使用的额度。销毁另行预览、审批和归属核验。实机路径不得沿用离线预检结束即释放全部额度的规则。
- **证据**　执行器回传阶段回执，验收方通过目标 API 和上游验收结果独立核对。记录部署版本、集群身份、作业、检查项及实测结论。模拟回执和预检签名不得作为实机成功依据。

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
