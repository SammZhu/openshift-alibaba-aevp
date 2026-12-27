# 本机项目控制台与后端 API

[启动与演练](OPERATIONS.md#项目控制台) · [元数据模型](PERSISTENCE.md) · [Operator](OPERATOR.md)

## 数据流与信任边界

源码模式下，[portal.yml](../portal.yml) 复用 PostgreSQL 管理任务，按工作区建库、执行迁移并运行一个只绑定 127.0.0.1 的 HTTP 服务。浏览器通过同源 API 查询作业、发布版本和事件，后端调用相同的 Operator 协调器。原来的单文件页面仍独立运行，可手动导入版本化输入，见[安装评估](OPERATIONS.md#安装评估与凭据授权)。

[Lite 四容器模式](LITE.md) 在已认证的 workspace 响应中提供 management 字段，包含引擎绑定、临时主机概要、数据库版本及工作区余量。主机摘要由本机受限导入，API 不接受任意命令。会话每小时轮换，管理服务持续运行。

[旧版 Podman 双容器部署](STANDALONE.md)通过私有 Unix 套接字访问独立的 Red Hat PostgreSQL 16，Portal 仅保留客户端。数据库不发布端口，宿主机仅在回环地址发布 Portal。

服务为 north、south 两个固定演练租户各创建一个数据库、一个 Git 仓库和独立备份目录。每个租户都在自己的副本内重放 retail / retail-demo 样例。相同的集群名、命名空间或请求键不能用于跨库选择目标。服务端从令牌确定工作区，仅返回本租户明细和可选的共享池总量，禁止客户端指定数据库名、仓库路径、命令、租户或归档位置。HTTP 入口串行处理请求，每租户有一个后台线程执行本地任务。默认无外部访问。管理员可预置[只读 mTLS 连接](STANDALONE.md#可选只读连接)。容器内监听应用端口，仅向主机回环地址发布。

这是单机开发模式。所有演练身份由同一操作系统用户持有，后端数据库连接共用本机实验管理员，租户边界在应用层执行。默认模式的临时访问令牌通过本机 HTTP 使用，保存在页面内存中。退出按钮清空页面内存，已签发的令牌仍可在本次服务有效期内使用。不要暴露端口、转发服务或上传 sessions.json。源码模式可单独启用 [OIDC 访问令牌校验](ENTERPRISE.md#在-portal-体验-oidc)，每次请求验证本地固定公钥和授权映射，禁用默认会话。工作区响应增加 identity.provider 和 identity.subjectHash。上线前需企业 IdP 联调、TLS、独立数据库权限、凭据轮换与撤权、审计、防重放和独立审批人验证。

[SSO 模式](ENTERPRISE.md#浏览器-sso)由源码 Portal 代理授权码交换。浏览器通过 /sso/start 和 /sso/callback 完成登录，只持有短时 HttpOnly 会话 Cookie，写入要求 Origin。POST /api/logout 撤销服务端会话。该模式禁用 Authorization 头及本地令牌，identity.provider 为 SSO。

[HTTPS 模式](ENTERPRISE.md#https-与共享会话)通过 PostgreSQL 共享加密会话和一次性授权请求，使用独立角色 session_broker。浏览器退出时删除服务端记录。HTTP 演练仍使用内存会话。

## 接口

路径均以 `/api/v1/` 开头。非 SSO 请求使用 `Authorization: Bearer <当前模式的访问令牌>`，写请求使用 application/json，默认限制 1024 字节，库存生成、采集、导入和两种计划复算共五个接口限 16384 字节。link-evidence 请求限 262144 字节。拒绝重复 JSON 键。服务拒绝非本机 Host 和异源 Origin。未登录或过期返回 401，越权返回 403，参数不符返回 400，当前租户看不到的归档返回 404，版本冲突、非法状态与恢复校验失败返回 409。

| 方法与路径 | 角色 | 输入及结果 |
| --- | --- | --- |
| GET workspace | 全部 | 当前租户、角色、权限、作业、最近事件、Git 版本、提案差异、备份摘要、platform 计划与状态、planning 评估历史、授权元数据、费率、预算、最近 20 份冻结清单、reserved 活动预留汇总与 receipts 最近 40 次已结束的尝试 |
| POST request-storage | engineer | planning.mediaStorage.pool.preview.item 中的 revision。只申请预览中的一项 |
| POST approve-storage 或 reject-storage | reviewer | id，复核人须与申请人不同 |
| POST cancel-storage 或 release-storage | engineer | id，仅申请人可撤回或在批准宽限期后提交一次后台校验。完成状态查 planning.mediaStorage.pool.service.checks，小时增量、事件和交接回执分别见 windows、alerts、handoff。复核员可 POST redrive-alert，id 使用已暂停队首的 redrive 值，原目标变化、越租户或重复使用时拒绝。continuity.patrol 显示巡检，v2 对账显示每类前 5 个标识，v3 测量显示多轮恢复。见[治理指南](MEDIA-OPERATIONS.md)。continuity 的 dispatch 返回订阅队首、重试与积压，feed.offsite 标记异地校验，reconciliation 提供双域诊断，measurements 支持 v1 和全量恢复 v2。[字段和处置](MEDIA-RESILIENCE.md)。continuity 返回外部清单状态、版本、集群数、过期时间、订阅主题及投递、待投递和重试数。feed.source 和 feed.guard 显示来源与检查点，gateway、acked、retentionDays 显示网关策略与现存消费确认数，measurements 仅供查看合成接管报告，API 不接受路径或签名密钥。过期、文件漂移及引用变化拒绝执行 |
| POST collect-inventory | engineer | 空对象。仅服务端只读采集可生成供送审的双云快照 |
| POST set-budget | reviewer | version 和 monthlyFen。版本从 0 开始，人民币分须为正整数 |
| POST freeze-install | engineer | digest 为评估摘要。验证费用、库存和授权后生成独立冻结摘要 |
| POST approve-install / reject-install | reviewer | digest 为冻结摘要。复核人不能是提交人，每条只允许一次决定 |
| POST plan-deployment | engineer | inventory 为已采集库存摘要，wizard 含 hubMode 与仅一项的 clusters，按 GET workspace 的 planning.wizard.defaults 填写。后端独立生成六阶段、组件字段与固定路由。成功后按评估摘要 freeze-install，再由 reviewer 复核 |
| POST site-authorization | 原 reviewer | 导入 Authorized 或 Revoked 的完整现场签名事件。只追加记录，无派单权限 |
| POST site-check-start / site-check-stop | 原 engineer | 启动只接收 execution、attempt、name、preview，停止只接收 id。仅离线联调，状态及阶段日志见 planning.site.targets[].run，stopRequested 表示已请求停止，Cancelled 日志才表示观察到工作流取消 |
| POST site-usage / site-release | 原 engineer / 原 reviewer | 分别导入执行方签名观测或双签清零证明，16 KiB 上限，自动采集包可含签名的 meter 账期、云域、资源数与页数，见[用量和双签释放](DISPATCH.md#用量和双签释放) |
| POST site-progress | 原 engineer | 导入执行端签署的阶段、故障或对账事件。16 KiB 上限，按回执及每目标事件链校验。planning.site 返回独立进度，详见[授权与恢复](SITE.md) |
| POST confirm-deployment | engineer | 仅提交 digest 和 preview，分别为已批准冻结摘要和 planning.reviews 条目中的 preview.digest。服务端重算并绑定操作身份与尝试序号，五分钟内有效。仅适用于部署演练，启动和每次 retry 均须单独确认 |
| POST run-deployment | engineer | 仅接受 digest，必须对应已批准的部署冻结计划。复用 Installation 原子预留与幂等键，禁止与 run-install 互换。planning.deployments 返回最近 20 批，活动优先。cancel 和 retry 只接收执行 id |
| POST run-install | engineer | digest 为已批准的冻结摘要。复核人不可派单。相同摘要只创建一个 Installation 作业。入队和预留同一事务提交，超出项目并发额度返回 409 |
| POST link-evidence | reviewer | frozen 为冻结摘要，report 为脱敏 v3 对象。复核人须与提交及执行身份分离。相同复核幂等，禁止覆盖。见[独立验签](OPERATIONS.md#关联回执与独立验签) |
| POST sample-inventory / import-inventory | engineer | 空对象生成当前样例，或提交[库存快照](../fixtures/inventory.json)。account 只能匹配已登录项目 |
| POST issue-reference / revoke-reference | reviewer | slot 和当前 version。新签或轮换、撤销生成下一版本，外部只读模式拒绝写入 |
| POST assess-plan | engineer | inventory 为当前库存摘要，plan 为[完整输入](../fixtures/plan.json)。返回 planning 中的最近 20 次复算、授权状态和库存有效期 |
| POST discover | engineer | 单字段 profile 取 Lite 快捷启用，或传入 selection 和 scenario，重新生成[初始化计划](PLATFORM.md) |
| POST accept-plan / reject-plan | reviewer | digest，复核当前租户唯一待审计划 |
| POST initialize | engineer | digest，执行已批准计划、恢复中断或核对已完成结果 |
| POST propose | engineer | head 和 1–10 的整数 replicas。两侧 overlay 一同生成本地 proposal 分支 |
| POST rollback | engineer | head。以前一提交的 overlay 生成新提交，原历史保留 |
| POST approve / reject | reviewer | head 和 proposal 两个完整 SHA。复核通过时快进到主分支，驳回时移除提案 |
| POST register | engineer | name，限定为 registry.profiles 的别名。只读发现并核对现有身份 |
| POST review-cluster | engineer | name、key。key 是 24 位小写十六进制幂等键，重复提交复用任务 |
| POST cancel / retry | engineer | id，限本租户任务。重复取消已取消任务不产生额外操作 |
| POST run | engineer | head 和 sample。无计划时建立 Lite，复查交付条件和资源身份，通过后对 public-lab 或 apsara-lab 执行批准版本的模拟协调。Local 异步入队，返回 workspace 供刷新 |
| POST backup | engineer | 空对象。运行 Ansible 备份本租户的数据库 |
| POST request-restore | engineer | id。可对 Ready 或 Rejected 记录发起恢复申请 |
| POST verify-restore / reject-restore | reviewer | id。只处理 Requested 记录，验证还原或驳回 |

GET workspace 的 planning.wizard.gate 显示 material、environment、reports、rehearsal、live 和 reasons。冻结摘要与新签名回执保留当时的检查值。安装材料由管理员在进程启动前配置，不接受浏览器上传或指定路径。实机派单动作未注册（403），附加 simulation 等字段返回 400，失效的交付或审批返回 409。详见[部署门禁](OPERATIONS.md#安装交付包与执行门禁)。

[集群部署](OPERATIONS.md#从界面部署-openshift-集群)使用固定 Local Playbook 或本机 AAP 模拟器。调度方式由冻结输入决定。下载的部署回执单独核验，link-evidence 仅处理预检回执。

GET workspace 同时返回 registry 和 queue。日志与任务可供三个角色查看。排队、取消、超时和显式重试见[操作说明](OPERATIONS.md#集群注册和执行队列)。

启动本机 Ansible 子进程前，[执行队列](../backend/execution.py)再次校验固定动作和参数。Review 只接受登记别名、UID、来源、版本和 ReadOnly 标记，样例 UID 须与库存一致。Release 仅接受两个样例目标之一、40 位 Git 提交号和 1–10 的整数副本数。Installation 的队列载荷只保存冻结摘要。预检只允许已核对的摘要、提交号、费用上限、估算金额、目标名与阶段序列。见[冻结审批与安装预检](OPERATIONS.md#冻结审批与安装预检)。拒绝多余键、命令、原始凭据与替换入口。单文件向导的凭据引用和[安装白名单](OPERATIONS.md#安装参数与双云预评估)仅用于模拟，不是服务端授权。

[预留管理](../backend/capacity.py)通过每个租户数据库内的事务级咨询锁串行办理入队、重试、库存和预算变更。排队、运行和取消中都占用资源，执行终态与[回执](../backend/receipts.py)在同一事务落库。成功回执由项目本地密钥签名。关联时服务端重新核对已批准的冻结清单、作业载荷、执行身份、预留摘要和任务投影。历史关联不再派单，不需要延长原审批有效期。

## 运行形态与能力

[启动形态](OPERATIONS.md#运行形态切换)固定为 Standalone 或 Operator。workspace 的 platform.architecture 返回 recommended、supported 和服务端进程架构 server（无法识别时为 unsupported）。这三项用于展示，不改变目标集群或镜像选择。platform 另包含 runtime、profile、capabilities、deliveryEnabled 及计划。前端隐藏不可用操作，后端独立校验目标、计划和能力。首次使用纯本地配置不需要平台审批，已有计划变更仍需复核。保留 Git 复核和租户权限。Operator 使用临时控制面的独立命名空间核对平台对象 spec 与 UID，重启后根据数据库重建。Standalone 无控制面依赖。

## Git 和恢复

本地仓库由后端创建，无远程地址。配置变更限定为 storefront 两侧副本数，同时只允许一个提案。差异供复核，发布使用主分支完整 SHA，租户、计划摘要、实际提供方、提交、渲染摘要和目标共同决定作业身份。作业保存 route，手动交付不产生 GitOps 同步状态。镜像、ACM、Argo CD 与仓库 URL 仍使用合成输入。实际修改的是本地 Git 仓库，没有向 GitHub、ACR 或集群发布应用。

备份通过 [作用域检查](../backend/archive.yml) 调用已有的 [备份任务](../persistence/backup.yml)。归档和清单在操作系统受限目录，浏览器没有下载原始归档的端点。恢复创建独立数据库并验证指纹。Verified 表示副本核对通过，不会接管原库。失败保留 Failed 和本地诊断。若服务在 Verifying 中断，需由操作员检查副本并重新申请新的备份。Git、会话、备份索引和业务 PVC 不在 pg_dump 范围内。

## 回归与限制

[集成测试](../integration/portal.py) 独立启动回环端口，覆盖越权、错误租户、陈旧提交、配置回退、重复发布、审批顺序、损坏归档、过期令牌和浏览器角色界面。API Server 集成是另一套隔离测试。它使用实际 etcd 与 kube-apiserver，覆盖 CRD 准入、状态写回及读写授权。没有部署常驻 Operator，也没有配置生产 ACM 或真实客户 IAM。

## Lite 租户部署目录

四容器模式的 GET /api/v1/workspace 返回 management.workspace 当前状态及最近五张工单。只读就绪报告仅保留目录状态。POST /api/v1/ 下的 request-repair 仅收 digest，approve-repair、reject-repair、apply-repair 仅收 ticket。工程师申请和执行，另一复核身份审批。演练令牌代表角色，不能证明两个自然人独立操作。企业身份按主体摘要区分。

迁移 014 在各租户库保存工单和操作主体。申请后十分钟有效，执行前核对指纹、申请人、审批人和活动作业，先提交 Failed 占位以防重放，复查成功后改为 Applied。只允许为本项目创建缺失的 deployments 或收紧到 0700。工单冲突返回 409，角色错误返回 403。恢复备份后先复核工单和目录，租户库历史不具备独立防删除能力。
