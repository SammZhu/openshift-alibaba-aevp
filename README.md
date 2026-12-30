# OpenShift on Alibaba Cloud · AEVP

[Lite 磁盘容量](docs/OPERATIONS.md#lite-磁盘容量) · [隔离预览](docs/OPERATIONS.md#磁盘容量隔离预览) · 双角色复核与缓存块共享，默认关闭。


[断网验证审批、OpenBao 换票、传输撤销与 EE 重建续传](docs/CUSTODY.md#oss-resume)（仅模拟云端）。

[节点巡检与观察 EE](docs/OPERATIONS.md#节点巡检与观察-ee) · 隔离预览及剩余宿主机依赖。

[桌面访问与节点归档](docs/OPERATIONS.md#桌面访问与节点归档) · FreeOTP 角色书签、教学转发与内网访问前提。

[单集群安装 Pipeline 与参数调试](docs/AUTOMATION.md) · 一次选择一个云环境和一个集群。应用交付可保留多个目标。

[全局搜索与数据列表](docs/OPERATIONS.md#全局搜索与数据列表) · 按业务类型打开列表，支持自适应分页、密度、全屏与双角色检索。

[复核员管理工作台与隔离验收](docs/OPERATIONS.md#复核员管理工作台) · 工程师沿用运维总览。

[FreeOTP 离线教学登录与应急恢复](docs/OPERATIONS.md#freeotp-离线教学登录) · 仅适用于主教学实例的 north 工程师和复核员。


平台管理中心 → 介质与双域镜像。选择「正式库存与矩阵」查看原版本与介质页面。教学副本与正式库存分开，安装向导第 06 阶段同时显示两种结果。

「日常运维中心」的入口为「运维总览」「平台健康」「集群健康」「性能分析」「监控告警」与「任务与执行」。[教学节点巡检范围与操作](docs/OPERATIONS.md#教学节点日常运维)。

> 新版 Lite 计划停机或重启前，工程师须在备份页为两个租户开启维护，待任务和预留清零。恢复后核验再退出维护。旧版仅执行原空闲检查。 参见[断点恢复与同机升级回退演练](docs/LITE-RECOVERY.md)。


[![Portal CI](https://github.com/SammZhu/openshift-alibaba-aevp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SammZhu/openshift-alibaba-aevp/actions/workflows/ci.yml)

**Agentic Engineering Assessment & Validation Portal** 面向架构师、交付工程师和客户验收人员。通过一个安装向导，核对阿里云公有云与 Apsara 专有云的目标、参数、变更风险和所需证据。默认使用 Lite，公有云与 Apsara 的本地演练无需 ACM、GitOps、AAP 或它们的社区版本。

## Lite 快速启动

[Chrome 验收入口](docs/FLEET-UI.md#chrome-验收)提供临时数据库全流程回归及已部署实例的双跳只读复核。已有验收数据的实例使用 recheck。

[多云门户与独立浏览器验收](docs/FLEET-UI.md) · 登录后从「多云拓扑」选择模拟环境，通过「安装向导」送审，在「部署执行」跟踪进度，在「工程验收」下载回执。标准版使用 8765，九步向导独立版使用 38765。分组按租户保存，「应用交付 → storefront · 副本管理」支持单目标或双目标独立提案、复核、离线自动同步和故障恢复演练。

独立 Portal 的「ACM 管理中心 → 分组与交付范围」按租户读取共享 Hub 样例对应的 PostgreSQL 分组。工程师可批量移动、预览差异并从版本历史恢复。自定义分组仅缩小可见候选范围。离线演练区分自动验收和人工实操，按登录身份统计，使用同一工程师令牌会共享进度。验收报告可下载项目签名 ZIP，在验签工具核对项目指纹和六份摘要。现场状态保持 NOT_TESTED。

[应用交付](docs/FLEET-UI.md#应用交付standalone-离线) 提供独立本地 Git、分级审批、批量离线演练、按批次回放、版本比对与离线签名交付归档。

工程验收和应用交付的「交付验收」均可打开或下载项目版。工程、应用和恢复新包统一签署六份文件的清单，历史工程包仅验证回执签名。源码提供[独立离线验签工具](backend/verify.html) · [公钥管理及验签指南](tools/VERIFY.md)

**[RH Demo 首次联调 · RHEL 9 / 8 vCPU / 16 GB / 70 GiB](docs/RH-DEMO-70G.md)**　先在工作站用 `demo-lite-sizing.yml` 复算运行机各分区余量，再做空缓存首启、基线签发和同 Pod 重启。跳板访问与停机异常处理见[现场验收单](docs/RH-DEMO-70G.md#4-现场验收单)。按需增加一套工具。完整云端规划、换机恢复与实机安装另验。

同机准备的 RH Demo 可选用[用户服务和隔离演练](docs/LITE-LIFECYCLE.md)，验证注销与开机恢复、单版本缓存、执行环境中断和重试。普通交付包无需这些源码工具。

新管理机优先使用[四容器交付包](docs/LITE.md)。在可信准备机[构建和导出](docs/LITE.md#准备机和-ci)，在运行机按[随包说明](lite/README.md)加载三个应用镜像并准备已授权的红帽 PostgreSQL 16 镜像。暂未发布正式镜像。运行机无需预装 Ansible。进入交付目录执行以下命令。

```sh
podman kube play aevp-lite.yaml
```

使用[临时令牌](lite/README.md#启动)登录本机项目控制台，先打开「环境就绪」，查看应用初始化、主机概要、现场工具版本、工作目录状态和三仓内容，再进入「快速开始」。仅限临时演练，删除 Pod 视为丢弃全部数据。

**[从界面部署 OpenShift 集群](docs/OPERATIONS.md#从界面部署-openshift-集群)**　启动 Lite 项目控制台，进入「安装向导」。选择公有云、Apsara 或混合批次，按目标配置网络、Worker 和存储，复算、独立审批、确认本次变更后跟踪六阶段进度。默认 Local 使用独立 Ansible，AAP 选项使用本机工作流模拟器。可下载签名回执并独立验签。当前只演练部署，结果为 NOT_TESTED，不创建云资源。

[架构与执行边界](docs/DESIGN.md#集群部署与调度) · [开发路线](docs/ROADMAP.md#从-portal-部署-openshift-集群) · [组合锁](fixtures/deployment-lock.json) · [试点候选源码](fixtures/pilot-sources.json)

[候选核验](docs/CONTINUITY.md#三仓候选)独立比较三个固定提交、Git 树和 CRD，检查 ACM Worker 状态隔离与峰值预留。正式镜像维持 CAPI v0.1.26 与 CSI v0.1.16。Local 仅执行受控离线检查，验收状态保持 NOT_TESTED。

**[完整介质与乌兰察布试点准备](docs/PILOT-READINESS.md)**　准备机按指南创建私有 REPORTS 目录，运行 `ansible-playbook -i localhost, pilot-readiness.yml -e @config/pilot.example.yml -e "pilot_output=$REPORTS/pilot.json"`。源码 Portal 在环境就绪复算合成报告。独立观察机支持定时检查和确认后保留策略，换机续传先探测共享卷，大包重建可单独续签并核对切换记录。首次现场只读发现和变更分别授权。

**[交付来源与重建验收](docs/REBUILD-EVIDENCE.md)**　准备机用 `demo-evidence.yml` 签发和验证真实 Lite 包，复核员对比两次独立实例的 v2 就绪报告。按[保管轮换与台账恢复](docs/PILOT-READINESS.md#密钥轮换与台账断写)执行双签轮换和中断恢复。源码 Portal 显示来源、验收差异及台账状态。第一阶段可准备独立 RH Demo 实例进行不接云联调。

[管理平台部署与重建](docs/DEMO-REBUILD.md)提供准备机 Ansible 入口 `demo-rebuild.yml`，支持离线规划、暂存与断开源端后复核。Lite 运行机仍使用 Podman。跨机续传需独立签署双节点回执，观察机失联由第二处巡检，切换审计按[保全流程](docs/PILOT-READINESS.md#异地保全与复核)在独立目录验签。

**[独立监控、持久续传与副本切换](docs/MEDIA-TAKEOVER.md)**　源码管理端可用 Ansible 在独立主机检查心跳、投递备用通知，在支持跨机锁的共享卷上恢复冻结文件传输。双域修复后另行签批，通过管理机介质重建复验再启用。Portal 只展示本租户摘要。下方介质回归包含合成故障测试。

**[积压处置、巡检与修复审批](docs/MEDIA-OPERATIONS.md)**　按[回归前提](docs/MEDIA-RECOVERY.md#回归入口)准备后运行 `ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000 -e media_mib=16 -e media_cut=true -e media_rounds=2`。在源码 Portal 查看暂停的订阅、检查点历史、双域差异和各轮重建时间。独立签名批准后可在新目录重建副本，原目录保持不变。

**[全量恢复与跨域对账](docs/MEDIA-RESILIENCE.md)**　按[回归前提](docs/MEDIA-RECOVERY.md#回归入口)准备后运行 `ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000`，查看传输、全量重建、复验和双租户切换耗时。默认本机执行，SSH 中继需显式配置。指南还覆盖告警投递隔离和租户限速、独立检查点异地保全与恢复、公有云和 Apsara 签名副本只读对账。

**[ACM 只读采集与接管测量](docs/MEDIA-ASSURANCE.md)**　源码 Portal 可按集群绑定核对维护和回滚文件图，结合数据库外独立签名检查点阻断旧清单。可选 HTTPS 告警网关支持消费确认和保留策略。按[回归前提](docs/MEDIA-RECOVERY.md#回归入口)准备后，执行 `ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000`，查看真实文件统计及 RTO、RPO 对照测量。回归使用回环服务和合成数据。

**[外部集群依赖和通知](docs/MEDIA-CONTINUITY.md)**　源码 Portal 可自动导入管理员签名的公有云和 Apsara 维护、回滚清单，并向本地订阅目录投递告警和恢复通知。外部清单异常会暂停清理。按[回归前提](docs/MEDIA-RECOVERY.md#回归入口)准备后，执行 `ansible-playbook -i localhost, verify-operator-media.yml`，验证 25,000 条合成库存、四进程竞争、接收端中断恢复和双租户管理平台离线接管。该演练不连接客户集群或企业消息系统。

**[双域交接与管理平台重建演练](docs/MEDIA-RECOVERY.md)**　准备机用 `media-handoff.yml` 分别签发公有云和 Apsara 副本，接收端离线验签并重建介质目录。用 `management-rebuild.yml` 在新临时数据库验证管理备份。Portal 展示交接回执、维护和回滚依赖、小时增量及告警。启用共享池后，本机校验副本竞争领取回收任务，提交中断只对账。跨节点调度和生产切换待现场验证。

**[共享容量与清理](docs/MEDIA-POOL.md)**　源码 Portal 在「介质与双域镜像 → 正式库存与矩阵」查看租户配额、池水位、峰值预留和复用率。先按[控制台指南](docs/OPERATIONS.md#项目控制台)准备 PostgreSQL，再运行 `ansible-playbook -i localhost, verify-operator-media.yml`。通过 `media_pool` 启用两租户共享配额，示例只读。回收须独立审批、等待宽限期并由原申请人复核执行。故障演练覆盖库存重建和缺失链接恢复。

**[多集群离线同步与审批](docs/MEDIA-BATCH.md)**　管理员用 `media-batch.yml` 核对基础包、增量分卷、配套证明和工具，启动源码 Portal 后进入「介质与双域镜像 → 正式库存与矩阵 → 离线同步任务」。工程师申请，复核员审批。后台按摘要去重、预留峰值、复核增量并重建目录，支持取消和失败后补齐。Operator 演练只创建挂起的 Job，由本地 Worker 执行。真实 oc-mirror 分卷和跨节点调度待验证。

**[载荷同步与缺口预估](docs/MEDIA-SYNC.md)**　准备机通过 Ansible 生成 oc-mirror v2 计划，经授权后按租户、域和架构复用缓存。完整发行载荷和 13 项配套镜像验签后，安装向导按目标预估缺失文件与空间。先执行 `ansible-playbook -i localhost, verify-operator-media.yml`。独立 Job 只渲染和验证准入，真实镜像导出及挂载尚待现场验证。

**[Operator 共享介质演练](docs/OPERATOR-MEDIA.md)**　打开「介质与双域镜像 → 正式库存与矩阵 → 介质库存与引用」查看按租户汇总的文件、OCI 清单、OSS/S3 对象和冻结计划保护情况。运行 `ansible-playbook -i localhost, verify-operator-media.yml` 可在 PostgreSQL 实验环境验证并发领取、接管和旧任务拒写。临时 API 验证 RWX 声明和 Pod 准入，未调度真实 Pod。

**[准备机介质缓存](docs/MEDIA-CACHE.md)**　通过 ocp-media.yml 先核对现有归档，只下载缺失内容。以 SHA-256 复用客户端和安装器，支持并发去重、引用保护与容量检查。运行 `ansible-playbook -i localhost, ocp-media.yml -e media_action=inventory` 可核对已初始化的默认库。当前范围为单机准备阶段。

**[OpenShift 介质与双域镜像](docs/RELEASES.md)**　在 Portal 按云环境和目标架构查阅本地兼容矩阵、生命周期、候选版本及工具状态。准备机通过 releases.yml 按需查询发行图、核对企业仓库清单并签发目录。Lite 运行机按[随包指南](lite/README.md#导入已批准的目录)断网导入，宿主机无需 Ansible。运行 `ansible-playbook -i localhost, verify-releases.yml` 可用本地 HTTPS 模拟服务验证全流程。候选版本不会自动放行，组合锁和正式镜像保持不变。

**P0-O · [现场工具与受控修复](docs/LITE.md#工具链与修复)**　Lite 基础执行镜像预置阿里云 CLI 3.3.15，空工具缓存即可启动。向导按集群选择 OpenShift 版本和目标架构，按[随包指南](lite/README.md#按版本导入工具)导入对应的 oc、kubectl 和 openshift-install。Local 与 AAP 模拟调度使用相同的版本锁。首次启动自动准备租户部署目录。目录异常时暂停部署，由工程师申请、复核员批准后原申请人执行。可选的[管理机暂存区](lite/README.md#管理机暂存区)通过单独的容器化 Ansible 管理。现场凭据、安装介质和实机权限仍需单独准备。

**P0-N · [首装验收](docs/ACCESS.md#双签验收)**　两域离线演练覆盖阶段交接、只读集群健康检查、上游回归报告、资产审核签名和验收复核。无现场时运行[离线回归](docs/CLOSURE.md#离线回归)。状态契约升级至 v4，存量账本按原版对账。未启动安装或实机验证。

**P0-M · [试点交付包](docs/OPERATIONS.md#准备与核对源码交付包)**　从源码包恢复三仓 Git 工作树，复核正式镜像锁。公有云使用跳板机，Apsara 选择已有 VPC 与 Helper 或新建 VPC 对等连接。Worker 经审批首次签发，12 注册后检查。按[作业交接](docs/CONTINUITY.md#隔离作业交接)传递加密制品，按项目与现场库存双重预算预留。异常终态先确认原作业隔离，再双签关闭租约，单独释放预留。当前无实机派单权限。

**P0-L · [授权环境接入向导](docs/CLOSURE.md)**　在源码版「安装向导 → 实机安装」按目标下载任务单。Local 与 AAP 从同一冻结任务编译。按[现场复算与恢复](docs/CONTINUITY.md)执行容量核价、独立签批和共享预留，核对 Portal 的临时 Worker、CSI 容量、稳态月估和预留上限。审批后在隔离目录记录 Local 调用，失联后只读取证。支持隔离作业交接、续签及故障对账演练。创建模板会写入获授权的控制器，默认演练只访问回环服务。无现场环境时仅运行[离线回归](docs/CLOSURE.md#离线回归)。安装与云端写入仍锁定。

**P0-I · [首次授权接入与验收](docs/ACCESS.md)**　在「安装向导 → 实机安装」查看首次授权清单和双签复核状态。支持按标签发现候选资源、Vault AliCloud 短期凭据、上游安装工作流编译与只读检查、共享账本观察接管。实机启动仍锁定。无环境时按[离线验证](docs/ACCESS.md#离线验证)运行测试。

**P0-H · [首次安装前的离线准备](docs/PILOT.md)**　从「安装向导 → 实机安装」按目标核对验收项。支持独立冻结和复核交付清单、阿里云 SDK 与 Apsara RPC 只读核验、Vault 租约和 AAP 验证模板。公开测试使用本机服务，未安装客户集群。按[源码环境](docs/OPERATIONS.md#项目控制台)准备依赖后，可先运行下方离线演练。SDK 请求检查和主备切换另见指南。

**P0-G · [现场授权包、双云计量与故障演练](docs/FIELD.md)**　从「安装向导 → 实机安装」核对参数、租约轮换、失联对账和保留预算。先跑离线故障演练。配置独立信任后可复核授权包。默认计量使用只读 HTTPS 网关，也可按 P0-H 选择原生采集，当前仅用本机合成数据验证，未接客户计费系统。

```sh
ansible-playbook -i localhost, verify-site-recovery.yml
```

**P0-F · [安装前最终检查与执行器联调](docs/DISPATCH.md)**　源码版在「实机安装」按目标复核冻结计划、授权、凭据和预算。原执行人可启动或中止离线联调，查看阶段日志，导入签名用量。故障保留额度，零占用需双签释放。Local 运行验证任务，AAP 使用模拟服务。实机写入仍锁定。

**P0-E · [实机安装模式与现场交接](docs/SITE.md)**　进入「安装向导 → 实机安装」，按目标下载新版演练回执，用 Ansible 生成受控 Inventory 和参数草案，登记独立签署的现场授权、阶段进度和故障对账。可选[完整发行内容与配套镜像核验](docs/READINESS.md#完整发行内容与配套镜像)。现场记录与离线演练分开，启动实机安装仍锁定。

**P0-D · [执行前核对](docs/OPERATIONS.md#执行前核对)**　工程师查看目标、范围和预算后确认，五分钟内可启动一次演练，重试须重新确认。源码服务可选用独立 UBI 容器，并读取管理员签发的镜像完整性和 AAP 只读发现报告。默认无需提供报告。离线回归覆盖同一数据库上两个工作目录的互斥与恢复。

**P0-C · [安装交付包与执行门禁](docs/OPERATIONS.md#安装交付包与执行门禁)**　默认无需下载上游仓库。源码服务可独立验签三个工程的源码包。部署页显示来源、运行环境及实机阻断原因。Local 按集群隔离作业目录与依赖，AAP 在派单及等待期间复查模板。任何签名或调度约束不符均停止演练。实机路径保持关闭。

## Standalone 双容器开发与数据库专项验证

**管理机默认推荐 AMD64（x86_64，需 x86-64-v3），同时适配 ARM64（aarch64）。** [架构基线](src/architecture.json)适用于 Linux Standalone、Operator 和 Bundle。Podman 根据引擎所在主机选择原生镜像，ARM64 无需切换参数。红帽目录页面可能展示其他架构，部署以[双架构锁](standalone/postgresql.yml)为准。

旧版双容器入口保留给开发和数据库专项验证。Portal 采用 UBI 10 和 PostgreSQL 16 客户端，数据库使用 [Red Hat 官方 PostgreSQL 16](https://catalog.redhat.com/en/software/containers/rhel9/postgresql-16/657b03866783e1b1fb87e142) 独立镜像，按架构锁定摘要。该开发镜像用于[认证前准备](docs/STANDALONE.md#镜像基线与认证准备)，尚未获得 Operator 认证。

双容器测试可用 [rootless Podman 部署指南](docs/STANDALONE.md)。普通用户准备好 Podman 和 Ansible 后，从仓库根目录执行以下命令。联网准备机需有 Red Hat 仓库访问权限。隔离主机先按[隔离环境交付](docs/STANDALONE.md#隔离环境交付)用 `verify-transfer` 只读检查两份镜像，导入后从 `verify` 开始。

```sh
podman login registry.redhat.io
ansible-playbook -i localhost, standalone.yml -e standalone_action=pull-db
ansible-playbook -i localhost, standalone.yml -e standalone_action=build
ansible-playbook -i localhost, standalone.yml -e standalone_action=verify
ansible-playbook -i localhost, standalone.yml
```

打开 `http://127.0.0.1:8765/`。容器方式临时登录令牌位于 `~/.local/share/aevp-lite/web/sessions.json`。使用 engineer 登录「集群注册与身份」，选择样例并点击「注册或复查」，再选中对应记录并点击「加入检查队列 →」。从「任务与执行 → 执行任务」查看日志、取消和重试。可选的 Kubernetes 只读连接由管理员预置。详见[操作与权限](docs/OPERATIONS.md#集群注册和执行队列)。

**PostgreSQL 16 双架构验证**　有 Ansible 即可离线核对官方目录快照，并用合成数据检查损坏的镜像层、跨批次报告和异常停机。加 `-e refresh_catalog=true` 可联网复核红帽的 [AMD64](https://catalog.redhat.com/api/containers/v1/images/id/6b24485ac708d9fb949dc6b5) 和 [ARM64](https://catalog.redhat.com/api/containers/v1/images/id/6b244864ca013ceb99a37717) 记录。

```sh
ansible-playbook -i localhost, verify-postgresql.yml
```

公开 CI 在两种原生架构上使用隔离的 PostgreSQL 16 测试镜像验证重启和恢复。官方镜像实跑另按[授权验收步骤](docs/STANDALONE.md#双架构专项验证)执行，由 `verify-postgresql-pair.yml` 核对两份报告来自同一源码提交、同一验收批次和同一版本锁。公开 CI 的汇总始终保留 `official_runtime: NOT_RUN`。

## 源码入口 · Lite 项目控制台

需要平台初始化、服务端状态、Git 变更复核和备份与恢复时，使用 [Portal API](docs/BACKEND.md)。本地服务提供 north、south 两个演练租户，每个租户有独立 PostgreSQL 数据库、Git 仓库和备份目录。它与单文件安装向导分开运行，可通过[安装评估](docs/OPERATIONS.md#安装评估与凭据授权)导入计划。只供可信的单机开发环境使用。

使用普通用户和 Python 3.11–3.13、Node.js 22 或 24、Git 及完整的 PostgreSQL 16 工具。首次准备依赖需要包源，pg_config 应来自含 initdb 的安装。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.txt
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, portal.yml
```

在本机浏览器打开 `http://127.0.0.1:8765/`，从本机 `artifacts/web/sessions.json` 选择演练租户和角色的临时令牌登录。请勿共享该文件。服务最长运行一小时。在另一个终端从仓库根目录停止服务。

```sh
source .venv/bin/activate
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

原服务停止后，可用以下入口体验[浏览器 SSO](docs/ENTERPRISE.md#浏览器-sso)。打开同一地址，点击「企业 SSO 登录演练」后核对 north 工程师身份。此模式使用合成身份源，不需要输入令牌。停止方式同上。

```sh
ansible-playbook -i localhost, portal.yml -e sso_lab=true
```

[HTTPS 与共享会话](docs/ENTERPRISE.md#https-与共享会话)另用临时证书、OIDC 发现和 PostgreSQL 加密会话。推荐通过下方企业回归验证，无需修改系统信任。

也可在原服务停止后用以下命令体验[OIDC 登录](docs/ENTERPRISE.md#在-portal-体验-oidc)。此模式只接受本机生成的短时访问令牌，从终端提示目录中的 `north-viewer.token` 开始，停止方式同上。

```sh
ansible-playbook -i localhost, portal-oidc.yml
```

首次以 engineer 登录，点击「快速开始 → 启用 Lite」，再到「作业与发布」选择公有云或专有云。Lite 使用固定的直接集群清单、手动交付和本地 Ansible 校验。Git 提案仍需复核。默认样例不连接云或集群，Local 发布通过队列异步执行，验收结论始终为 NOT_TESTED。

「平台集成」可按需选择 ACM / OCM、OpenShift GitOps / Argo CD、AAP / AWX，或逐项保留原生能力。已有计划变更必须重新审批。探测失败将暂停发布，不能自动切回 Lite。详见[接入、能力与限制](docs/PLATFORM.md)。

默认运行形态为 Standalone，无需 Kubernetes。也可在停止前一实例后，按[运行形态切换](docs/OPERATIONS.md#运行形态切换)使用 Operator 离线模式。两者共用项目数据，Operator 额外启动临时 API Server 并协调平台 CR。Standalone 提供独立开发镜像构建，未发布生产镜像。

[角色分工、应用提案与恢复操作](docs/OPERATIONS.md#项目控制台) · [API Server 集成测试](docs/OPERATIONS.md#临时-kubernetes-api-server)

在项目控制台进入「ACM 管理中心 → 快照与诊断」可复核离线决策、推进七类模拟故障并下载签名 ZIP。详见[演练和验签](docs/OPERATIONS.md#ACM-离线评审)。

## 单文件安装原型

**单文件原型**　下载[整个仓库](https://github.com/SammZhu/openshift-alibaba-aevp/archive/refs/heads/main.zip)后解压，直接在浏览器打开根目录的 [index.html](index.html)。页面可单独复制，刷新会重置。默认使用内置样例，也可导入脱敏的本地演练记录，无需登录。请勿提供凭据或客户资料。另提供独立的 Operator 离线模拟器。页面与模拟器共享 ACM 解析逻辑，均不连接真实 Hub、作业执行器或云 API。演练报告始终保留实机结论 `NOT_TESTED`。

### 五分钟体验

1. 在「多云拓扑」切换到双 Hub，按云平台、集群集、环境或业务线查看六个集群。AWS 仅供展示。
2. 打开「ACM 快照」，展开 public-lab 与 apsara-lab，查看各自的 PlacementDecision、Policy 和 Search 摘要。两个目标可演练应用交付。
3. 在「分组管理」撤销 hub-private 的 commerce 绑定，观察目标被移除。恢复绑定后重新选择候选。
4. 在「安装向导」逐个选择目标，在「设置安装范围」中把凭据引用设为「示例 · 隔离实验身份」。调整 Worker、存储和回归选项。只读身份仅允许不含计费操作的验证路径。
5. 点击「核对全部计划」，对比两域的 Worker 峰值、ECS、vCPU、内存、磁盘、负载均衡与快照配额。先切换到未知配额查看阻止原因，再恢复标准配额。如需复算，先点击「导出复算输入」。按域确认演练，从「验收报告」导出脱敏 JSON。
6. 需要保存计划时，使用复算输入文件或[双云样例](fixtures/plan.json)。回到同一项目的「安装评估」，由 reviewer 为两个目标签发 lab 授权并设置项目并发预算。engineer 点击「双云只读采集与询价」，选择计划文件并点击「复算并保存」。按[操作指南](docs/OPERATIONS.md#安装评估与凭据授权)核对费用、过期提示和历史版本。

7. 选择「冻结并送审」，换同租户 reviewer 核对冻结清单并批准，最后由 engineer 加入安装预检队列。查看[预算与审批演练](docs/OPERATIONS.md#冻结审批与安装预检)和[并发预留与四集群样例](docs/OPERATIONS.md#多集群并发预留)。
8. 下载成功回执，回到原向导关联后完成演练。由 reviewer 上传脱敏 v3 报告并签名。使用 [verify-linked.yml](verify-linked.yml) 和独立取得的公钥、冻结摘要、作业 ID、尝试序号[复核证据包](docs/OPERATIONS.md#关联回执与独立验签)。

[安装参数与预评估](docs/OPERATIONS.md#安装参数与双云预评估)使用合成库存和配额。后端重新生成六阶段任务清单、校验授权并计算需求和样例费用，保存到租户 PostgreSQL。Secret Store 在安装预检时动态获取一次性模拟凭据。外部只读元数据只用于估算。由单文件输入冻结的计划只可触发固定的本地 Ansible 预检。未关联时导出的 `aevp-evidence/v2` 用 E0、E1、E2 标识无结果、过程记录与模拟完成。按[签名与归档指南](docs/OPERATIONS.md#工程证据签名与归档)使用 `evidence.yml` 在浏览器外签名、轮换和复核 v1/v2，使用 [evidence-vault.yml](evidence-vault.yml) 演练外部归档和恢复。[verify-kms.yml](verify-kms.yml) 使用临时 KMS 替身及 OSS SDK 回环服务验证签名、防覆盖与只读恢复。现场结论保持 `NOT_TESTED`，签名不授予现场验收资格。

[操作与排错](docs/OPERATIONS.md) · [设计和 ACM 数据契约](docs/DESIGN.md) · [开发路线与验收标准](docs/ROADMAP.md)

## 独立 Operator 与 Bundle

从仓库根目录使用 Python 3.11–3.13、Node.js 22 或 24、OpenSSL。首次下载校验工具和临时控制面需要网络，构建镜像另需 rootless Podman 与 UBI 软件源。以下命令适用于 Linux AMD64、Linux ARM64 或 macOS ARM64。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.txt
ansible-playbook -i localhost, verify-operator.yml -e download_assets=true -e build_images=true
ansible-playbook -i localhost, verify-apiserver.yml -e download_assets=true -e test_manager=true
```

[独立 UBI 控制器与 OLM Bundle](docs/OPERATOR-DELIVERY.md) 覆盖全部 11 类标记的模拟资源。两个副本通过 Lease 选主，审核人通过登记公钥签名同意、驳回或撤销。**从 #9 升级须先配置 aevp-reviewers 并重新审批，未签名条目失效。**另有两类内部 CRD 保存审批观察记录与外部模拟执行请求。可选的 ExternalSimulation 模式要求匹配的回执才能成功。结果仅代表合成演练，不触发云端操作。输出在 `artifacts/operator/`。没有 Podman 时省略 build_images 仍可验证 Bundle。正式镜像、OpenShift 现场验收与 Red Hat 认证尚未完成。

带 test_manager 的回归包含 [AAP 回环对账](docs/OPERATOR-DELIVERY.md#aap-离线对账)和[实名审批与独立归档](docs/OPERATOR-DELIVERY.md#实名审批与独立归档)。归档可在控制面退出后单独验签，审批人、API 提交人和归档密钥分开核对。未接入企业身份源或真实 AAP。

在准备好 Bundle 后，另用完整 PostgreSQL 16（含 pg_basebackup）、Google Chrome 和 Git 运行[企业控制离线验收](docs/ENTERPRISE.md)，检查 Portal 访问令牌与租户授权、持续采集审批事件、应用角色防删除、签名检查点和 AAP 共享账本。同时演练 HTTPS、共享会话、浏览器 SSO 与撤权、[OSS SDK 跨账号模拟](docs/ENTERPRISE.md#oss-sdk-跨账号回归)、[独立审计存储和 OSS WORM 策略](docs/ENTERPRISE.md#独立存储与-oss-worm)、同机 PostgreSQL 复制延迟、主备切换及异常作业复核关闭。生产身份源、WORM 保留及真实多机故障切换仍待验收。

```sh
python -m pip install -r requirements-enterprise.txt
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, verify-enterprise.yml -e download_assets=true
```

从 Git 工作副本完整[演练发行流程](docs/ENTERPRISE.md#发行签名准备)可用以下命令。它会重建两个本地镜像，使用合成标签、审批、注册表内容和临时签名密钥，不发布镜像。需要 rootless Podman、UBI 软件源、OpenSSL 3 和 tar。

```sh
ansible-playbook -i localhost, rehearse-release.yml -e download_assets=true
```

CI 在 Linux AMD64 和 ARM64 上分别构建 Operator 与 Bundle，生成[多架构索引](docs/OPERATOR-DELIVERY.md#多架构索引)。[Red Hat Preflight 工具检查](docs/OPERATOR-DELIVERY.md#认证证据)仅验证 CLI 与架构参数，未提交认证。

**分步复验**。已构建两个镜像时，可用 OpenSSL 3 和 tar 生成[本地 OCI 分离签名和 SBOM](docs/OPERATOR-DELIVERY.md#镜像签名与-sbom)。首次下载 Syft 和 Cosign 需要网络，默认使用一次性密钥。第二条使用随包公钥自检，正式复核需独立取得可信公钥。

```sh
ansible-playbook -i localhost, verify-supply-chain.yml -e download_assets=true
ansible-playbook -i localhost, verify-supply-chain.yml -e verify_only=true -e "trusted_public_key=$PWD/artifacts/operator/supply-chain/public.pem"
ansible-playbook -i localhost, verify-release.yml -e download_assets=true
```

第三条[演练发行签名](docs/OPERATOR-DELIVERY.md#发行签名演练)，核对两份 OCI 清单和 SPDX 证明，并签名校验 [KMS 与工作流 OIDC 预演计划](docs/ENTERPRISE.md#发行签名准备)。注册表发布保持关闭。

首次准备完成后，还可以用不受信的一次性密钥生成模拟审批条目并检查认证证据。以下使用占位摘要，默认不连接镜像仓库、不提交认证。

```sh
ansible-playbook -i localhost, review-operator.yml -e @tests/review.yml
ansible-playbook -i localhost, verify-certification.yml -e operator_image=example.invalid/aevp/manager@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa -e operator_bundle=example.invalid/aevp/bundle@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
```

详见[审批审计与执行回执](docs/OPERATOR-DELIVERY.md#审批审计与执行回执)、[审批与接管](docs/OPERATOR-DELIVERY.md#审批与接管)及[认证证据](docs/OPERATOR-DELIVERY.md#认证证据)。

## Operator 离线演练

[11 类 v1alpha1 CRD](config/crd) 中，5 类描述平台、集成、凭据引用、健康检查和初始化，6 类用于业务流程，包括 Assessment → InstallationPlan → ValidationRun → EvidenceReport，以及 ApplicationDelivery 和 ApplicationRelease。控制器按 ACM 目标与治理状态复核计划，用模拟审批和执行记录验证作业幂等、撤销及重启恢复。单文件页面不直接调用模拟器。本机项目控制台通过 API 调用模拟协调器。

在仓库根目录使用 Python 3.11–3.13 和 Node.js 22 或 24。首次安装依赖需要包源，准备好后可离线运行。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.txt
ansible-playbook -i localhost, simulate.yml
ansible-playbook -i localhost, simulate.yml -e operator_sample=apsara-lab -e operator_scenario=expire
```

前一场演练应产生 Succeeded，后一场因审批过期产生 Cancelled。两份模拟报告的 verdict 都是 NOT_TESTED。详见[模拟操作和排错](docs/OPERATIONS.md#operator-离线演练)与[状态机设计](docs/OPERATOR.md)。本阶段无需安装 CRD，也不需要 kubeconfig。

## PostgreSQL 与 GitOps 离线演练

在「应用交付」中按 ACM 选定目标预览 ApplicationSet，对比版本漂移和健康检查失败。「作业与恢复」可读取真实 PostgreSQL 测试库导出的演练快照。详情见[操作指南](docs/OPERATIONS.md#持久化与恢复)和[元数据与 GitOps 设计](docs/PERSISTENCE.md)。

沿用上面的虚拟环境。另需本机 PostgreSQL 16 全套工具，使用普通用户。确认 pg_config 指向含 initdb 的安装。

```sh
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, metadata.yml
ansible-playbook -i localhost, metadata.yml -e metadata_action=resume
ansible-playbook -i localhost, verify-metadata.yml
```

每次调用独立启动、关闭本地私有 PostgreSQL。前两条 Playbook 命令使用相同请求键，观察同一作业恢复。将 `artifacts/demo/ledger.json` 导入 Portal。第三条使用独立回归目录验证并发、备份与恢复。没有 PostgreSQL 时仍可运行上面的单会话模拟器和下方的基础测试。

## 工程分工

| 工程 | 职责 |
| --- | --- |
| 本仓库 | ACM 数据投影、集群部署向导、审批、模拟调度和可验签回执 |
| [alibaba-openshift](https://github.com/SammZhu/alibaba-openshift) | Ansible 安装、运维、验证和组合版本管理 |
| [openshift-capi-alicloud](https://github.com/SammZhu/openshift-capi-alicloud) | Worker 生命周期与 ECS 归属保护 |
| [alibaba-cloud-csi-operator](https://github.com/SammZhu/alibaba-cloud-csi-operator) | CSI 驱动生命周期与存储保护 |

目录取自 [alibaba-openshift 合并 #138 后的 main 提交](https://github.com/SammZhu/alibaba-openshift/tree/187170a3142721c47e6c1a3d5d39e0377871f6b6)，含 57 个 Playbook 文件、79 个文档执行键（排除独立测试文档 STS-OFFLINE.md）、94 个模板顶层键。常用安装参数可以编辑，其余参数在「任务与参数」查阅。具体范围见[操作指南](docs/OPERATIONS.md#参数范围)。演练目录提供 OCP 4.20.49 和 4.20.50，组件基线为 CAPA v0.1.26、CSI Operator v0.1.16。正式版本由上游管理。

## 开发与验证

按上方源码入口准备依赖后，运行双云部署、交付签名、工作目录隔离和调度约束检查。三个上游仓库的 Git 对象比对、浏览器和恢复测试见[回归步骤](docs/OPERATIONS.md#从界面部署-openshift-集群)。

```sh
ansible-playbook -i localhost, verify-deployment.yml
```

完成上述依赖准备并激活虚拟环境后，在仓库根目录运行以下命令。无需云账号、相邻仓库或网络。

```sh
ansible-playbook -i localhost, verify.yml
ansible-playbook -i localhost, verify-platform.yml
```

前者运行两套 Operator 样例及故障注入测试。后者验证 27 种组合、权限边界和重试保护，仅外部组件样例使用回环 Mock Server，无需安装 PostgreSQL 服务。修改 `src/`、`fixtures/` 后重新运行并一并提交生成的 `index.html`。CI 在基础验证之前还运行 verify-metadata.yml，随后使用 Chrome 验证交互和下载，并用临时独立身份测试报告签名、归档、篡改拒绝、轮换、外部保留策略及页面重建一致性。详见[依赖准备、CI 复现和参数漂移检查](docs/OPERATIONS.md#离线维护)。

## 增量回归

激活虚拟环境，准备 PostgreSQL 工具路径和 Google Chrome，安装 OpenSSL 3 与 tar。Kubernetes 测试还需首次下载并校验预编译组件，之后可离线重放。

```sh
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, verify-apiserver.yml -e download_assets=true
ansible-playbook -i localhost, verify-apiserver.yml
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```

CI 分别验证临时 Kubernetes API Server，以及租户服务、数据库重启、备份恢复、Operator、单文件页面和 Chrome。所有云端验收仍为 NOT_TESTED。

## 平台灾备演练

教学节点的「备份与恢复」提供租户级与平台级视图。节点灾备、巡检、观察和独立预检使用预载容器 EE。见 [节点暂存与切换](docs/OPERATIONS.md#节点巡检与观察-ee) 和 [预检](docs/OPERATIONS.md#独立预检)。

### 教学节点异机灾备
在备份与恢复选择平台级备份，执行实时检查和归档镜像并签名。参阅 [独立预检](docs/OPERATIONS.md#独立预检)。仅覆盖已部署专用节点，不代表通用安装包已配置此服务。

### 恢复密钥与离线验证
平台级备份 → 恢复密钥管理 → 下载独立灾备验签与解密工具。使用方法见 [离线图形预检](tools/VERIFY.md#离线图形预检)。已签名批次由教学节点 north 工程师访问。

### 灾备材料保管与复核
教学节点 north 的工程师和复核员可从「备份与恢复 → 保管与复核」进入。参阅 [操作指南](docs/OPERATIONS.md#灾备保管复核) 与 [独立验签](tools/VERIFY.md#保管报告)。

已批准记录在「保管总览」可直接下载签名报告 JSON。页面底部下载统一离线工具，支持五类报告。退回后须提交新凭据和说明。

教学节点 north 工程师在「备份与恢复 → 平台级备份 → 灾备准备度」查看最近批次的版本、数据和恢复目标。见[评估口径与操作](docs/OPERATIONS.md#灾备准备度评估)。

RHEL 9 教学节点已支持[多批次整机保护](docs/OPERATIONS.md#多批次整机保护)，入口为「备份与恢复 → 平台级备份」。以批次号区分下载件。原批次固定保护，保留策略不自动清理。

### 平台级备份与传输
教学 Node 的 north 工程师进入「备份与恢复 → 平台级备份 → 异地备份仓库」。[操作与限制](docs/OPERATIONS.md#异地备份仓库)。同机验证目录不计入异地保护。

[节点归档](docs/OPERATIONS.md#异地备份仓库) 由 RHEL 9 的容器化 EE 执行。桌面端仅需浏览器。

[全局下载任务](docs/OPERATIONS.md#全局下载任务) 将浏览器另存与后台归档分开管理。

### 教学节点性能分析

现有 58769 教学环境的 north 工程师可从「日常运维中心 → 性能分析」查看主机与容器同步采样。见[操作说明](docs/OPERATIONS.md#性能分析)。仅适用于已配置的本地教学实例。

### 监控告警

现有 RHEL 9 教学节点的 north 工程师从「日常运维中心 → 监控告警」进入。实时规则与离线演练独立保存。参阅[告警操作与范围](docs/OPERATIONS.md#监控告警)。

### Offline Portal source checks

With Node.js 22, Python 3.12 and Git available, run from a clean checkout in an activated virtual environment.

```sh
python -m pip install -r requirements-ci.txt
ansible-playbook -i localhost, verify-offline-portal.yml
ansible-playbook -i localhost, verify.yml
```

The first playbook rebuilds the standalone page, checks the embedded offline recovery tool against its source, and runs isolated regression tests. The second includes both simulated Operator lifecycles. For the UBI runtime use the standalone build instructions above. Existing teaching-node monitoring and recovery services require separate local configuration described in [Operations](docs/OPERATIONS.md#性能分析). Never copy live credentials or backup archives into the build context.

工程师可从顶部「下载与副本」查看仓库、归档及回读结果，或从实时通知定位待办。详见[下载任务与实时通知](docs/OPERATIONS.md#下载任务与实时通知)。

[安装状态与自动化集成](docs/AUTOMATION.md)提供离线执行树、受控参数、教学状态快照、双版本比较及回环 AAP 检查。

双角色控制台支持按页设置局部刷新，下载和通知可单独控制。操作与隔离测试见[局部刷新与操作现场](docs/OPERATIONS.md#局部刷新与操作现场)。

### 云环境管理（离线模拟）

[双角色注册与安装草稿联动](docs/CLOUD-REGISTRATION.md) · 从工程师工作台的平台管理中心进入。

[乌兰察布异步采集、资源拓扑与只读安装规划](docs/CLOUD-REGISTRATION.md#只读采集预览) · 独立禁网 EE，真实访问默认关闭。

[乌兰察布只读发现 · RAM AK/SK 与 STS 双认证](docs/CLOUD-REGISTRATION.md#ram-aksk-与-sts-双认证隔离验证)（隔离验证，默认关闭真实通道）

增强级凭据保护仅提供[合成实验与信任边界说明](docs/CLOUD-REGISTRATION.md)。请勿启用明文 AK 文件接入。

[OpenBao 双模式演练](docs/CLOUD-REGISTRATION.md#隔离回归入口)支持 Lite 同机及增强双节点模拟。仅合成数据，不用于生产凭据。

[Portal 内置安全保管与双节点部署设计](docs/CUSTODY.md)提供隔离回归、三域预检与 B 节点首次封存启动说明，尚未完成生产联调。

[Lite 单机首次封存启动](docs/CUSTODY.md#lite-单机首次封存启动)仅覆盖 OpenBao 存储层。

[图形化首次初始化演练](docs/CUSTODY.md#首次初始化图形演练)仅支持一次性隔离环境。

[OpenPGP 公钥核对及双角色送审](docs/CUSTODY.md#openpgp-接收人与审批)仅核对接收人，不自动初始化。

[双席断网演练](docs/CUSTODY.md#双席断网演练)覆盖临时密钥恢复、审计、单次 EE 核验与容器重新解封，仅用于隔离测试。

[Lite 独立签发与离线核验](docs/CUSTODY.md#lite-独立签发及长任务离线核验)说明受限票据、安装任务关联及审计保护的范围。

[Lite 安装内授权确认](docs/CUSTODY.md#lite-安装内授权确认)说明断网 EE 取用证明、续发、身份轮换和现场补丁边界。

[已有 Lite 节点镜像升级和离线 STS 测试](docs/CUSTODY.md#已有-lite-节点的离线-sts-镜像升级)

[sts2 节点部署补充](docs/CUSTODY.md#sts2-已有节点部署补充)包含上游 CLI 与 OSS 离线验证。

### 安全保管工作台与离线凭据验收

从 Portal 内进入安全保管，保管席仍需独立核验。已有 Lite 节点升级前请核对[部署前提、套接字权限与回归范围](docs/CUSTODY.md)。在满足文档依赖的隔离准备机上执行以下验证。

```sh
ansible-playbook -i localhost, tests/bao/integrated.yml
ansible-playbook -i localhost, tests/sts/run.yml
ansible-playbook -i localhost, tests/bao/lifecycle.yml
```

以上使用合成业务记录和模拟票据，不访问真实云或 AAP，不执行正式初始化。

上游安装可独立运行。参见[独立运行兼容性检查](docs/AUTOMATION.md#独立运行兼容性)。

[OpenBao 加密录入隔离验证](docs/CLOUD-REGISTRATION.md#openbao-加密录入隔离验证)（开发验证，真实通道默认关闭）

[断网 EE 与双角色审批隔离验证](docs/CLOUD-REGISTRATION.md#隔离审批与任务取用)

[独立 EE 历史快照与合成测试](docs/CLOUD-REGISTRATION.md#独立-ee-历史快照)

现有 Linux Podman Lite 实例升级见[共享归档与回滚验证](docs/ARCHIVE-UPGRADE.md)。离线镜像导入、首次启动和已有节点升级分别操作。

### Podman 运行状态

现有 RHEL 教学节点的 north 工程师可在「日常运维中心 → 平台健康」查看 Pod 原始状态和核心组件，在「监控告警」跟踪异常。启用新版采样前先核对[停机登记与告警边界](docs/OPERATIONS.md#podman-runtime)。
