# AEVP 操作指南

## Lite 磁盘容量

已启用节点上，工程师进入日常运维中心 → 磁盘容量，复核员进入资源与成本 → 磁盘容量。默认 75% 预警、90% 严重，5 分钟巡检。调整阈值会触发即时检查。暂停容量巡检不会关闭独立的 5 分钟目录统计定时器。告警展示在 Portal 内。恢复策略前先核对当前值。

受管目录位于用户家目录 .local/share/aevp-disk。仅 pool/cache 中受信任的平铺 TAR 参与回收。工程师先分析，另一身份批准后由原工程师执行。重复范围由内核比较共享，回收后核对全文件摘要。历史发行缓存只统计。部署备份按带 before.tar 的 *-pre.* 目录汇总，可能包含缓存。隔离副本仅统计数据库和门户数据卷。三类逻辑容量不可相加计算物理用量。

用户级 aevp-disk-inventory.timer 通过本地受限用户命名空间生成汇总数字，aevp-disk.service 只读挂载该清单。巡检容器无网络，未挂载备份原件、数据库卷或 Podman 套接字。状态存储在 state，专用通信目录为 ipc。巡检服务和 Portal 必须保持单实例。状态过期或校验失败时停止提交并检查服务。现有 Lite 节点的服务模板位于 lite/disk，默认使用本地构建的 Portal 镜像。部署者需匹配实际镜像和 UID，在该目录的安装位置 ~/.local/share/aevp-disk 下提供 sources.json，字段 archive_root 为备份根目录绝对路径，replicas 为每套受保护卷共同名称前缀的数组（不含 -database 和 -portal-data）。仅配置已获授权的目录和前缀。Portal 仅共享 ipc 目录，并设置 AEVP_DISK_IPC 指向容器内通信目录。模板未自动安装，现场切换和备份脚本不随仓库分发。

## 磁盘容量隔离预览

仅开发环境。需要本地 Podman 镜像 `localhost/aevp-lite:ubi10-dev` 及 Ansible。在干净检出的仓库根目录执行 `ansible-playbook -i localhost, tests/disk-preview.yml`。该入口启动断网采样容器并生成一次性样本，未启动 Portal。仅在独立测试 Portal 进程设置 AEVP_DISK_IPC 为该检出目录下 .ansible/ipc 的绝对路径。单进程、单采样器，IPC 目录仅供这两个可信进程使用。测试后执行 `podman stop aevp-disk-preview` 释放样本卷。

工程师从日常运维中心进入磁盘容量，复核员从资源与成本进入。默认 5 分钟巡检，75% 预警，90% 严重。支持暂停、5/15/60 分钟和仅样本可用的 10 秒。监控告警页可跳转。工程师提交 15 分钟有效的计划，其他身份复核，原工程师执行。只处理独立缓存目录顶层单链接 TAR 内相同偏移的对齐 ZIP 数据，内核核对后共享，不删除文件。仅显示最近一次结果及最近 30 条事件。磁盘变化包括卷上其他活动，不能据此推算所有文件的独占容量。

Operator 模式 API 禁止回收。尚未配置自动挂载或 CSI 指标接入。正式适配需单独映射卷、只读保护目录、持久状态与私有 IPC，并验证文件系统能力和采样口径。不可直接挂载宿主机根目录。


平台管理中心 → 介质与双域镜像。选择「正式库存与矩阵」查看原版本与介质页面。教学副本与正式库存分开，安装向导第 06 阶段同时显示两种结果。

## 双域教学与验收

工程师在「签名清单」生成 4.20.50 amd64 教学清单，下载 ZIP，通过独立渠道核对项目公钥指纹后打开独立验签工具，选择 ZIP 检查签名、摘要和有效期。清单一小时到期，重新签发后需重新对账。首次创建的专有域缺 installer，执行双域对账后从「缺口与补齐」预览补齐，确认后复验。教学容量按每域 1024 B 模拟。缺少正式索引时实际缺口未知，教学结果不能代替正式介质。正式材料参阅[载荷同步](MEDIA-SYNC.md)。

「离线演练」每个场景六步，第四步需要确认。自动验收每次新增一轮，人工进度单独保存。按项目数据库及身份隔离，内置演练同角色共享身份。导出「验收报告」签名 ZIP 可含未完成记录，summary.html 在签名包内，单独查看不验证来源。独立验签工具可下载离线使用。向导仅显示匹配 lab 目标的教学结果，保留原有服务端复算和审批条件。不要主动退出有未提交草稿的浏览器标签页。

> 新版 Lite 计划停机或重启前，工程师须在备份页为两个租户开启维护，待任务和预留清零。恢复后核验再退出维护。旧版仅执行原空闲检查。 参见[断点恢复与同机升级回退演练](LITE-RECOVERY.md)。


[多云门户、分组和浏览器验收](FLEET-UI.md)覆盖独立实例的九步向导、分组保存、双域应用发布与回退、用户服务自启。

独立 Portal 的「ACM 管理中心 → 分组与交付范围」按租户读取共享 Hub 样例对应的 PostgreSQL 分组。工程师可批量移动、预览差异并从版本历史恢复。自定义分组仅缩小可见候选范围。离线演练区分自动验收和人工实操，按登录身份统计，使用同一工程师令牌会共享进度。验收报告可下载项目签名 ZIP，在验签工具核对项目指纹和六份摘要。现场状态保持 NOT_TESTED。


**先确认部署对象。** 本指南可安装 AEVP 管理服务。使用[集群部署向导](#从界面部署-openshift-集群)演练新建 OpenShift 集群，或通过「安装评估」导入已有计划做预检。两个入口都不会写入云环境。实机交付条件见[开发路线](ROADMAP.md#从-portal-部署-openshift-集群)。

**[Rootless Lite 生命周期](LITE-LIFECYCLE.md)**　同机准备时可用 Ansible 注册用户服务、复核开机恢复并在隔离实例中演练单版本缓存和任务中断。已注册的实例统一通过该入口启停。

**[70 GiB 管理机首次联调](RH-DEMO-70G.md)**　RHEL 9、8 vCPU、16 GB RAM 时，从主机预检和工作站容量复算开始。默认不接云，空缓存可首启。使用跳板预配身份时可走私有套接字转发。先签发首启基线，排空队列，再分别记录退出码和重启后的服务状态。同 Pod 重启和第二台空白机的重建分别记录。运行机不执行下方源码安装或完整介质回归。

新管理机从 [Lite 一体化交付](LITE.md) 开始。镜像就绪后，在交付目录用 `podman kube play aevp-lite.yaml` 启动。运行机无需 Ansible。按[随包说明](../lite/README.md)登录，在「环境就绪」检查三仓索引、引擎、基础工具、各版本缓存、租户目录及主机摘要，下载报告后进入「快速开始」。详见[环境就绪验收](LITE.md#环境就绪)。

若部署目录显示异常，先暂停提交并等队列空闲。工程师在「环境就绪」确认修复范围并申请，复核员核对租户和目录操作，可拒绝或批准。原申请人刷新后在申请十分钟内执行，确认「已修复」和当前目录就绪。到期、路径变化或失败时重新检查并申请。遇到归属或链接异常应由管理员核查，禁止递归修改权限。EE 断开时检查引擎和基础镜像。所选 OCP 缺包时只需[导入对应版本](../lite/README.md#按版本导入工具)，校验失败请隔离异常卷并保留证据。不要在运行容器内补装工具。

先看「介质与双域镜像 → 正式库存与矩阵」。准备机使用[按摘要复用的介质库](MEDIA-CACHE.md)，可以先核验已有归档，并按需联网补齐。默认可使用内置演练目录。企业管理员按[签发与交接流程](RELEASES.md)维护版本和介质，Lite 按[随包操作](../lite/README.md#导入已批准的目录)导入。目录被拒绝、过期或缺少所选目标的仓库核验时停止部署。升级后重新生成含发行摘要的镜像和载荷报告，旧计划须重新评估。

在「安装向导 → 新建部署 → 配置集群」逐一选择目标架构和 OpenShift 补丁版本。查看执行架构和缓存状态。按[准备机指南](LITE.md#准备机和-ci)取得相应介质，在运行机导入后刷新。复算、冻结和最终确认均核对每个目标的版本、执行架构和工具摘要。Local 和 AAP 共用该选择。更改选择、工具锁或签名报告后须重新复算并送审。已有旧计划可载入后重新选择。实机路径仅支持 AMD64 交接，当前仍禁止实机派单。

可选的[管理机暂存区](../lite/README.md#管理机暂存区)由管理员在运行机上启动隔离的 Ansible 容器，按初始化、预览、确认及复查操作。Portal 无权修复此目录。准备机与 CI 按[工具锁和双架构回归](LITE.md#准备机和-ci)执行。

从源码运行 Lite 请按下一节操作。若只体验单文件安装原型，解压后打开仓库根目录的 [index.html](../index.html) 即可使用。页面自带脚本、样式和目录快照，无需服务器、网络、账号或安装依赖。请用支持 JavaScript 的浏览器打开。刷新会重置样例与历史，保留记录请先导出 JSON 或打印。

管理机推荐 AMD64（x86_64），同时适配 ARM64（aarch64）。项目控制台「快速开始」展示 Portal 服务端架构，单文件安装向导只展示规划建议。Standalone 的数据库由 Podman 按宿主机自动选择，详见[双架构专项验证](STANDALONE.md#双架构专项验证)。下文临时 API Server 的工具缓存支持范围单独列出。

仅在旧版双容器专项验证中，隔离交付时先按[镜像导入步骤](STANDALONE.md#隔离环境交付)执行 `standalone_action=verify-transfer`，通过后再导入。无实机时在仓库根目录运行下列离线检查，覆盖官方目录快照、合成镜像包损坏与双架构报告的错误组合。需要 ansible-core 2.18.20 和 Python 3.11–3.13，无需 Podman、云账号或 Red Hat 凭据。实际验收按[双架构报告汇总](STANDALONE.md#双架构报告汇总)区分公开测试与官方结果。

```sh
ansible-playbook -i localhost, verify-postgresql.yml
```

## 项目控制台

项目控制台提供部署向导、平台初始化、后端查询、发布演练和备份复核。拓扑、合成快照和完整参数目录可在根目录 index.html 单独浏览。单文件原型仅通过导出文件接入[安装评估](#安装评估与凭据授权)。

从仓库根目录以普通用户运行。准备 Python 3.11–3.13、Node.js 22 或 24、Git、PostgreSQL 16 完整工具。首次安装依赖需包源。若 pg_config 不在 PATH 中，将 AEVP_PG_BIN 设置为 PostgreSQL bin 的绝对路径。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.txt
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, portal.yml
```

如需浏览器登录，先按下方步骤停服，再执行 [SSO 演练](ENTERPRISE.md#浏览器-sso)，使用合成身份源验证授权码和退出。

```sh
ansible-playbook -i localhost, portal.yml -e sso_lab=true
```

[HTTPS 与共享会话](ENTERPRISE.md#https-与共享会话)可通过企业回归验证，交互启动时同时设置 `-e sso_lab=true -e https_lab=true`，仅信任本次演练证书。

如需验证企业访问令牌，先停止本地服务，再按 [OIDC 登录](ENTERPRISE.md#在-portal-体验-oidc)使用 portal-oidc.yml。该模式在终端提示的临时目录中生成 15 分钟合成令牌。下列 sessions.json 步骤仅适用默认模式。

1. 等待终端显示连接说明并出现 artifacts/web/sessions.json。打开 `http://127.0.0.1:8765/`。如端口占用，可在启动命令末尾追加 `-e portal_port=8877` 并同步更改浏览器地址。
2. 仅在本机查看 sessions.json。选择 north 或 south 下的一个令牌。每个令牌固定绑定一个角色和租户，最长一小时有效。不要粘贴到聊天、命令行或地址栏。
   登录页可选择工程师（配置与送审）或复核员（授权与审批）。选错身份时请重新取得对应令牌。自动识别支持其他角色。角色选择仅用于核对，权限取决于服务端验证的身份。教学快捷方式只打开角色书签，不获取令牌。
3. 首次登录选择 engineer，进入「快速开始 → 启用 Lite」。确认三项原生能力、6 个平台对象、零凭据绑定。无需额外配置组件。已有集成的租户改选 Lite 会暂停发布，需经同租户 reviewer 批准，再由工程师执行。可选增强见[平台集成指南](PLATFORM.md)。
   多应用场景另见[应用交付 操作与权限](FLEET-UI.md#应用交付standalone-离线)。下列步骤用于矩阵内的 storefront 副本视图。

4. 工程师进入「应用交付 → storefront · 副本管理」，勾选一个或两个目标，分别调整拟议副本，点「预览 Git Diff」再「生成配置提案」。复核员检查实际 Git 差异并批准或驳回。变更后刷新。单目标恢复从「版本恢复」选择目标及上一版，重新送审。双目标可同时填写原副本数。

   默认手动。启用自动同步后，合并时更新在线目标模拟值，并在独立 Lite Local 下尝试入队。到「作业与发布」单独核对提交及结果。失联重连、手动纠正和自愈只改变模拟值，未发布时需另行触发作业。按目标练习扩容漂移、自愈、镜像异常、失联和恢复。重置不撤销 Git 提交。无现场控制器。
5. 工程师进入「作业与发布」选择公有云或专有云演练。Local 模式先到「任务与执行」刷新，等待完成后再查看发布记录。同一计划下重复选择同一提交和目标时检查作业 ID 不变。Lite 应显示手动交付、副本数和 Local，无 GitOps 同步状态。切换 viewer 查看结果，确认没有变更按钮。切换另一租户后检查记录隔离。
6. 工程师在「备份与恢复」创建备份并申请恢复验证。复核员批准后，在独立数据库中还原并比对指纹。Verified 只代表副本通过检查。原库继续使用。此操作不备份 Git、应用 PVC 或云数据。本租户有活动任务时拒绝创建备份，队列清空后重试。
7. 退出登录清除当前页面身份。服务端令牌到期或服务停止后失效。另开终端，从仓库根目录执行以下命令正常关闭，等待原终端出现回顾摘要。

```sh
source .venv/bin/activate
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

数据库、Git 和备份保存在 artifacts/web，服务正常停止时移除临时令牌文件。若意外中断，先检查 postgres.log 和进程归属。请勿将端口转发给其他用户。详细权限和错误码见[接口说明](BACKEND.md)。

## 从界面部署 OpenShift 集群

**[授权环境接入向导与首装归档](CLOSURE.md)**　从项目控制台打开「安装向导 → 实机安装」，逐目标使用「授权环境接入向导」。请先核验签名和现场授权。使用 site-field.yml 的 reconcile 对账，按[操作机指南](CONTINUITY.md)执行 price、approve-capacity、reserve。AAP 先用 flow、plan-flow 核验依赖，独立签署 approve-flow 后才可获准执行 create-flow。用 recover 查看作业进度。agent 仅做六阶段离线检查。由原工程师导入代理回执，验收双签后执行 pack 和 verify-pack。无实机时按[专项回归](CLOSURE.md#离线回归)验证。

**[首次授权接入与验收](ACCESS.md)**　签名冻结后用 site-field.yml 的 discover 只读发现候选资源。AAP 目标使用 flow 和 check-flow 复核真实任务，observe-flow 只接管观察。第 5 阶段之后先生成证据摘要，再登记第 6 阶段，清零双签后由原复核人导入验收记录。无环境时仅运行[离线回归](ACCESS.md#离线验证)。

**[首次实机验收准备](PILOT.md)**　在「实机安装」逐目标查看验收范围。准备签名源码包和完整镜像报告后再生成计划。独立复核员使用 site-field.yml 冻结或检查交付材料。site-workflow.yml 仅初始化[隔离验证项目](PILOT.md#aap-专用工作流)。上游安装模板使用[独立配置入口](CLOSURE.md#专用工作流)。

**P0-N 验收复核**　无现场时按[离线回归](CLOSURE.md#离线回归)验证两域。隔离试点按[双签验收](ACCESS.md#双签验收)准备现场证明。界面区分作业进度、清零和验收。核对作业数与末检查点，禁止用离线结果作实机结论。

**P0-M 试点准备**　先按[三仓候选](CONTINUITY.md#三仓候选)核对两个版本集合。现场向导显示峰值与基线价格。每个节点使用独立审批和工作目录，Local 使用 [local-record](CONTINUITY.md#隔离作业交接)。结果不明时清空执行授权，使用 audit-job 核对租约。用量双签后下载 Portal 释放回执，再按[释放步骤](CONTINUITY.md#续签和异常恢复)操作。旧现场目录和 v1 检查点不能直接复用。

**离线演练**　先查看[安装交付包与执行门禁](#安装交付包与执行门禁)。　按[项目控制台](#项目控制台)前 3 步启用 Lite，保持服务运行。使用同一租户的 engineer 和 reviewer 分别登录。无需已注册集群、AAP、ACM 或 GitOps。使用内置样例授权，外部授权元数据模式仅可估算。以下流程与单文件原型的 JSON 导入相互独立。

1. **准备授权和预算**　reviewer 打开「安装评估」，为 public-lab/lab 和 apsara-lab/lab 签发授权，已有有效授权可复用。将项目并发预算设为 80000 元用于此样例。保存预算会更新版本，已冻结计划须重新核对。不要在演练中途重新采集库存或更改授权。
2. **选择环境**　engineer 进入「安装向导」，点击「双云只读采集与询价」，确认库存有效。点击「新建部署」，选择一个已授权槽位。第二个集群另建独立计划，分别复算、审批和执行。共享网络须使用不重叠的 VPC。每个槽位在活动预留中只能使用一次。
3. **配置集群**　填写本次集群名称，如 new-public 和 new-private。使用 2–24 位小写字母、数字或连字符，以字母起始、字母或数字结尾。公有云可选 Assisted 或 Agent-based，Apsara 固定 Agent-based。核对地域、域名、VPC、可用区、每区 Worker 数量、规格、系统盘、CCM、云盘、NAS 及验证范围。逐个选择 OpenShift 版本和目标架构，确认工具状态。固定三个控制节点和内网镜像。保留 Local 可离线独立执行。若要对照两条路径，将 Apsara 改为 AAP 工作流模拟。
4. **核对与送审**　点击「复算当前集群」，检查 720 小时峰值费用、容量、任务和组件配置。若存在阻断项，退回修正或重新采集后载入配置复算。选择「冻结并送审」。此时可退出浏览器。未复算的草稿仅保存在当前页面。
5. **执行与验收**　reviewer 在「安装向导」核对摘要、版本、每个目标的调度位置与授权后点击「批准部署演练」。engineer 查看变更预览中的目标、云域、执行器、VPC、Worker、存储和预算，确认实机写入为零，点击「确认变更范围 · 仅演练」，五分钟内用同一身份点击「启动离线部署」。超时后刷新重新确认。从「部署批次」查看每个目标的六阶段进度、模拟工作流编号及子作业，展开执行记录查看摘要。刷新或重新登录可回到原作业。只有全部目标完成才可下载签名回执。结果始终为 NOT_TESTED。
6. **取消和恢复**　「取消部署」停止后续调度，保留成功目标。重启时遗留的运行中任务转为失败，取消中任务转为已取消。回到「安装向导」，确认原审批仍有效，重新点击「确认变更范围 · 仅演练」，再点「从检查点重试」。Local 从已记录阶段继续，AAP 先核对已有工作流，已取消的模拟工作流使用新请求重新启动。若授权、库存、组合或预算已变化，重新复算并审批。每次离线尝试结束释放预留，不涉及云资源清理。

**现场验证与恢复**　[专项指南](FIELD.md)覆盖新参数格式、独立授权包校验、双云只读采集和签名导入。没有现场网关也可以执行以下故障演练，使用本机临时证书和合成身份。

```sh
ansible-playbook -i localhost, verify-site-recovery.yml
```

**执行器联调**　如需从界面启动离线检查，在启动服务前按[最终检查与用量操作指南](DISPATCH.md)配置审核根目录和独立公钥。按目标生成审核目录、登记授权并确认启动。不要上传原始日志或凭据。异常保留额度，使用 site-usage.yml 签署用量及双签释放证明。

**现场交接**　完成新版演练后，切换到「实机安装」。按[现场操作指南](SITE.md)生成限定参数和上游 Inventory 草案，导入签名授权、进度或对账结果。进度从 0/6 独立起算，离线演练不能替代现场操作。实机启动按钮保持禁用。

**独立复核**　把下载的部署回执绝对路径赋给 BUNDLE。按[独立验签](#关联回执与独立验签)准备同租户独立保管的 TRUST 公钥。从可信执行记录取得 FROZEN、EXECUTION 和 ATTEMPT，分别为冻结摘要、作业 ID 和本次尝试序号。不要从待验文件提取信任依据。此处只核验部署回执，不接受单文件向导的 v3 报告。

```sh
ansible-playbook -i localhost, verify-linked.yml -e artifact_type=deployment -e "bundle_file=$BUNDLE" -e "trust_file=$TRUST" -e "expected_frozen=$FROZEN" -e "expected_execution=$EXECUTION" -e "expected_attempt=$ATTEMPT"
```

**自动化回归**　从已安装源码依赖的仓库根目录执行。第一条验证随包版本、六阶段、双执行方式和非法输入。随后按[项目控制台测试](#项目控制台测试)分别运行两种形态，覆盖浏览器送审、断链对账、取消、失败恢复和验签。

```sh
ansible-playbook -i localhost, verify-deployment.yml
```

具备三个本地 Git 仓库时，另设 PROJECTS_ROOT 为其共同父目录的绝对路径。子目录必须分别名为 alibaba-openshift、openshift-capi-alicloud、alibaba-cloud-csi-operator，且含[组合锁](../fixtures/deployment-lock.json)对应的提交对象。以下命令只读 Git 对象并比较镜像锁、模板和 CRD，另使用 OpenSSL 临时测试密钥验证源码交付包，不切分支、不联网。缺对象或内容漂移时失败。

```sh
ansible-playbook -i localhost, verify-deployment.yml -e "projects_root=$PROJECTS_ROOT"
```

## 安装交付包与执行门禁

**先选验证范围。** 日常 Lite 演练不需要外部材料。打开「安装向导 → 部署前检查」查看来源、Local 环境与未满足条件。实机执行始终锁定，没有启用参数。以下交付包包含三个仓库的实际源码，不含 OpenShift 发行镜像、域内重建镜像、客户配置、凭据或安装状态。验证不会解包运行代码，也不向云平台写入。

| 显示 | 含义与处理 |
| --- | --- |
| 随包样例（Fixture） | 三个交付变量均未设置。只可使用合成库存、身份和模拟回执 |
| 已验签（Verified） | 独立公钥已验证签名，源码目录及组合锁与本版 AEVP 一致。结果仍为 NOT_TESTED |
| 安装包校验失败（Rejected） | 变量缺失、空值、权限不符、文件变化或签名错误。停止部署演练，修复后重新复算和送审，不自动切回样例 |
| Local 独立环境不可用 | 检查管理机架构与源码依赖，确认使用当前虚拟环境的 ansible-core 2.18.20。运行期文件校验失败也会阻止启动 |

### 准备与核对源码交付包

以普通用户按[源码准备步骤](#项目控制台)安装依赖，从仓库根目录执行。先将 PROJECTS_ROOT 设为三个已具备指定 Git 对象的本地仓库的共同父目录，目录名见[向导回归](#从界面部署-openshift-集群)。只需验证流程时直接执行下列命令，需要 OpenSSL 支持 Ed25519。它会在私有临时目录生成一次性测试密钥，按下面相同入口打包、签名、验签、恢复并运行两域版本检查后清理临时材料。

```sh
ansible-playbook -i localhost, verify-deployment.yml -e "projects_root=$PROJECTS_ROOT"
```

需要留存材料时，按下表在相应机器设置变量，使用规范绝对路径，避免符号链接、空格和组或其他用户可写文件。构建和签名输出的父目录需已存在且由当前用户控制。输出文件已存在时拒绝覆盖。

| 变量 | 文件与信任来源 |
| --- | --- |
| DELIVERY | 构建机输出的未压缩 tar，接收机使用同一份原始字节 |
| SIG | 签名机输出的 64 字节 Ed25519 分离签名 |
| SIGNING_KEY | 仅在签名机使用的未加密 Ed25519 PKCS#8 PEM 私钥文件，当前用户所有且权限 0600。只传路径，勿把私钥放入仓库、Portal 或包内 |
| TRUST | 接收方从独立可信渠道取得的 Ed25519 公钥 PEM。不能使用交付方随包提供的未知公钥，也不要混用预检回执公钥 |

1. 在准备机上按[锁定版本](../fixtures/deployment-lock.json)构建。只读取固定 Git 对象，不读本地未提交配置。

```sh
ansible-playbook -i localhost, delivery.yml -e delivery_action=build -e "projects_root=$PROJECTS_ROOT" -e "delivery_tar=$DELIVERY"
```

2. 在隔离签名机上使用相同 AEVP 版本与源码索引核对后签名。转移原始 tar 和签名到接收机，私钥留在签名机。

```sh
ansible-playbook -i localhost, delivery.yml -e delivery_action=sign -e "delivery_tar=$DELIVERY" -e "delivery_key=$SIGNING_KEY" -e "delivery_sig=$SIG"
```

3. 接收方独立验签。检查输出中的文件数、源码树、组合锁、包与公钥摘要。任一检查失败均不得继续。

```sh
ansible-playbook -i localhost, delivery.yml -e "delivery_tar=$DELIVERY" -e "delivery_sig=$SIG" -e "delivery_trust=$TRUST"
```

4. 在接收机选择不存在的绝对目录 RESTORED。父目录须属于当前操作账号，权限 0700，路径不可含符号链接。使用同版 AEVP、Git、Ansible 和独立信任，恢复三仓浅层工作树并分别执行公有云和 Apsara 的 platform-versions.yml。失败时保留目录供排查，重新验证须使用新目录。仅恢复源码，介质与运行依赖按[冻结准备](PILOT.md)另行核验。

```sh
ansible-playbook -i localhost, delivery.yml -e delivery_action=restore -e "delivery_root=$RESTORED" -e "delivery_tar=$DELIVERY" -e "delivery_sig=$SIG" -e "delivery_trust=$TRUST"
```

5. 按[项目控制台](#项目控制台)说明停掉已有源码服务。在接收方启动终端设置以下三个路径后启动，进入「安装向导」确认显示「已验签」与「实机执行已锁定」。不要把变量写入浏览器或上传材料。更换材料或变更执行环境后，原审批无法继续使用。停服并执行 `unset AEVP_DELIVERY_TAR AEVP_DELIVERY_SIG AEVP_DELIVERY_TRUST` 后可另行启动样例演练。

```sh
export AEVP_DELIVERY_TAR="$DELIVERY" AEVP_DELIVERY_SIG="$SIG" AEVP_DELIVERY_TRUST="$TRUST"
ansible-playbook -i localhost, portal.yml
```

### 执行前核对

默认双云演练直接按上面的[部署步骤](#从界面部署-openshift-集群)操作。以下为管理方可选检查，限源码服务。使用已安装项目依赖的虚拟环境，从仓库根目录执行。预构建的 Standalone 容器没有嵌套 Podman 或宿主套接字。不要授予它宿主特权。

**独立执行环境**　在支持资源限制的 Linux AMD64 或 ARM64 主机使用 Podman。构建时需能访问 UBI 仓库和 Python 软件源。构建任务同时运行双云烟测。将输出中 NOT_TESTED 后的完整 sha256 镜像 ID 记为 EE_IMAGE，仅使用本机审核过的构建产物。已有镜像可从第二行开始。停掉旧服务后再启动。

```sh
ansible-playbook -i localhost, execution-environment.yml -e ee_action=build
ansible-playbook -i localhost, execution-environment.yml -e "ee_image=$EE_IMAGE"
export AEVP_EE_IMAGE="$EE_IMAGE"
ansible-playbook -i localhost, portal.yml
```

部署前检查应显示 UBI 容器。镜像缺失、架构或入口不匹配会阻断演练。容器只在六阶段全部通过后一次回传进度，中断后从上次持久化位置重新演练。停服后取消变量 `unset AEVP_EE_IMAGE` 可恢复默认独立进程，需重新复算。

**可选报告**　管理方在独立受控环境按[报告操作说明](READINESS.md)生成并验签。仅将选用的报告和受信公钥送到服务端。报告签发一小时内有效。使用规范绝对路径，单项时省略另一项的 export。下方 IMAGES_REPORT 为基础六项检查。如需完整核验，改按[完整发行内容与配套镜像](READINESS.md#完整发行内容与配套镜像)设置 AEVP_PAYLOAD_REPORT，不要同时提供两种镜像报告。报告必须覆盖计划的相关云域，镜像检查适用于全部目标，AAP 检查只约束 AAP 目标。只做默认演练时跳过整个代码块。

```sh
export AEVP_READINESS_TRUST="$REPORT_TRUST"
export AEVP_IMAGES_REPORT="$IMAGES_REPORT"
export AEVP_AAP_REPORT="$AAP_REPORT"
ansible-playbook -i localhost, portal.yml
```

「安装向导」核对报告平台、云域和过期时间，展开详情查看摘要。配置后验签失败或过期时停止派单，不能靠省略参数继续原审批。停服后更新报告或用 `unset AEVP_READINESS_TRUST AEVP_IMAGES_REPORT AEVP_PAYLOAD_REPORT AEVP_AAP_REPORT` 回到样例，重新复算、送审和确认。报告是管理员在采集时刻的检查记录，不能证明现场持续可用。Portal 不接收 AAP 令牌，不向控制器发起安装。

### 作业隔离与故障处理

- Local 使用专用临时目录、独立导入路径和固定 Ansible 入口。集群目录位于源码服务的 `artifacts/web/<租户>/deployments/<摘要>/`，目录 0700，归属文件 owner.json 为 0600。锁冲突时先确认原任务状态。目录缺失归属、权限不符或被链接替换时停止并由管理员核对，禁止手工伪造归属或复用其他集群目录。
- 同一租户、云域和名称共用一把本机互斥锁。每次执行新建工作目录，正常或受控退出时清理。异常断电后先隔离残留目录并核实来源。PostgreSQL 保留演练检查点，不备份工作目录。
- AAP 在「核对与送审」展示模板、库存与实例组。模拟控制器核验项目提交、凭据引用、执行环境和调度选项。受理后漂移会中止演练，检查模板与冻结内容后再重试。禁止切换执行器绕过原审批。
- 同一项目数据库的执行器通过 PostgreSQL 会话锁串行取作业。连接丢失后由下一执行器标记中断，原执行器失去写入资格。先确认旧进程退出，核对作业编号、检查点、归属与回执再手动重试。不要跨节点复制作业目录。离线测试只模拟第二工作目录，未覆盖多机断网或外部写入。
- 升级前应等旧批次结束。旧版部署冻结计划需重新复算并审批。P0-B 已有签名回执仍可复核。旧冻结计划缺少当前门禁，需重新载入配置、复算和送审。无论审批或验签是否成功，都不能据此认定已安装集群。

## 集群注册和执行队列

「ACM 管理中心 → 集群注册与身份」展示当前项目登记及最近 200 条 Review。已登记目标可直接选择检查。身份核验比对当前登记和最近入队身份。ACM 关联基于共享 Hub 固定样例，名称相同仍需核实跨系统身份。offline 表示版本未实测。

「注册总览」和「身份核验」在有同名成功模拟交付回执时显示最近批次、完成时间及最近检查入队时间。只有入队晚于交付完成、任务成功且 UID 和来源与当前登记一致，才显示「交付后检查通过」。若提示「需在交付后复查」，核对连接来源后点击「加入检查队列 →」，完成后刷新。名称和时间只供对照，不能证明交付目标、登记与 ManagedCluster 为同一实体。

「导出追溯 JSON」包含近期队列最多 60 条，分列 releaseTasks、reviewTasks 和 installationTasks，附现有任务演练，不受页面筛选影响。「验收报告 → 下载签名验收包」使用项目密钥签署登记、身份历史、关联、演练、元数据和 HTML 六份文件的摘要。点击「打开验签工具」，另行核对项目公钥指纹。NOT_TESTED 仅表示现场未实测。

「离线演练」使用独立 public-lab 样例，八个场景分别保存进度。依次注入、查看诊断、核对影响、勾选确认、恢复、重新核验、验证。刷新后可继续。服务端状态冲突时先刷新检查。演练不变更注册或执行队列。


1. 以 engineer 登录「集群注册与身份」。选择 public-lab 或 apsara-lab 并点击「注册或复查」。样例无需真实凭据。可选连接按[只读配置](STANDALONE.md#可选只读连接)预置。只记录别名、来源、版本、UID 和读取时间。无法确认身份时不覆盖旧记录，历史成功时间不代表当前可用。
2. 点击「加入检查队列」。每个请求只执行固定的本地检查。登录身份决定租户，前端不能指定脚本、参数、凭据路径或 API 地址。注册集群只可读取，不会加入原有发布目标。
3. 提交后自动定位「任务与执行 → 执行任务」中的 Review ID，点击「刷新数据」并展开「执行日志 · 原文」。每个租户串行执行，最多 20 个活动任务，界面最多显示 60 条。日志只保留 UTC 时间和固定阶段消息。作业的输入、证书、原始标准输出与错误正文不会展示。
4. 工程师可取消排队中或执行中的任务。执行中先显示正在取消，停止本地进程组后进入已取消。已完成任务不接受取消。失败或取消后可显式重试，累计达到 40 条日志后拒绝继续重试。重新复核前不得绕过身份或版本变化。
5. 每次本地 Playbook 限时 60 秒。重启后排队任务继续，遗留 Running 标记 Failed，Cancelling 标记 Cancelled。受控停止会尝试终止正在执行的检查。若任务阻塞，核对连接证书、权限、UID、Git 版本和当前平台计划。viewer 与 reviewer 只能查看。

### 运行形态切换

以下切换仅适用于源码实验室。部署配置和运行形态可独立选择。Standalone 是默认值，直接运行本机进程，用 PostgreSQL 保存状态，不启动 Kubernetes。Operator 复用同一服务并在本机启动临时 etcd 与 kube-apiserver，按请求协调平台 CR 和 status。临时实例不连接用户集群。Podman 使用 [UBI 10 Portal 与 Red Hat PostgreSQL 16 双容器部署及离线检查](STANDALONE.md#镜像基线与认证准备)。另有[独立常驻控制器](OPERATOR-DELIVERY.md)，处理 11 类模拟资源，使用独立审批和 Lease 选主。生产部署和自动迁移仍待交付。

先按上节停止服务，确认原终端已结束。使用相同的 Python 环境和 AEVP_PG_BIN。按[临时 Kubernetes API Server](#临时-kubernetes-api-server)准备固定版本的 envtest 包、OpenSSL 3 和 tar。已缓存时不用联网。以下命令只选一种运行，切换前正常停止。

```sh
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator
```

首次试点从[RH Demo 准备与离线复算](PILOT-READINESS.md)开始，建立私有报告目录后运行 `ansible-playbook -i localhost, pilot-readiness.yml -e @config/pilot.example.yml -e "pilot_output=$REPORTS/pilot.json"`。按指南预览观察机定时器、通知保留，换机前核验共享卷。大包按阶段签发激活批准，独立保留审计摘要。试点报告不开放云端操作。

按[来源与重建验收](REBUILD-EVIDENCE.md)核对源码提交、独立公钥及交付清单，运行 demo-evidence.yml 的 attest 和 verify。首次和重建后分别导出 v2 就绪报告，由独立验收端执行 before、after 和 compare。版本或容量变化需暂停复核。轮换和中断恢复按[外部台账指南](PILOT-READINESS.md#密钥轮换与台账断写)先 preview，逐条登记。按[管理平台部署与重建](DEMO-REBUILD.md)依次执行 demo-rebuild.yml 的 plan、stage 和 verify。启用跨机接管前完成[回执签名](PILOT-READINESS.md#跨节点共享卷预检)，设置[独立巡检](PILOT-READINESS.md#观察机失联演练)，并在每次切换后[异地保全](PILOT-READINESS.md#异地保全与复核)。

[独立监控、持久续传与副本切换](MEDIA-TAKEOVER.md)给出三个可选的源码 Ansible 入口。先按下文运行隔离回归。现场用 media-watch.yml 定期检查，media-transfer.yml 分批续传，media-cutover.yml 独立签批和复验。只有选择 media_route 的 media-handoff.yml 消费者才跟随切换。操作前核对故障域、共享卷锁、回退副本和审批权限。不要将私钥传到 Portal。

[积压、巡检、修复和多轮接管](MEDIA-OPERATIONS.md)说明网关队首复核、独立历史摘要、双域修复的申请与签名批准、传输限速和续传。按[回归前提](MEDIA-RECOVERY.md#回归入口)准备后运行 `ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000 -e media_mib=16 -e media_cut=true -e media_rounds=2`。先核对每轮复用字节和重建耗时，再按需接入已授权的 SSH 中继。

[全量接管与库存对账](MEDIA-RESILIENCE.md)提供网关限流与重试监控、异地检查点保全和恢复、双域副本对账及可选 SSH 中继。先按[回归前提](MEDIA-RECOVERY.md#回归入口)准备工具，在仓库根执行 `ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000`。查看 artifacts/media-recovery.json 中的传输、重建、复验和 Portal 切换分段。只有使用获准中继才传输合成包到指定节点。

[ACM 接入与接管测量](MEDIA-ASSURANCE.md)提供只读采集、签名图复算、独立检查点、告警网关及保留策略。先用 `ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000` 运行隔离回归。配置企业模式时先在受信端采集，再用另一把密钥通过 `media-checkpoint.yml` 独立批准，最后在接收端核对 Portal 状态。来源或检查点异常时禁止回收。网关重试先核对消费回执和订阅目标。

文件模式的外部集群依赖由[受信签发和通知指南](MEDIA-CONTINUITY.md)中的 `media-dependencies.yml` 发布。启动源码 Portal 时加载同一租户的导入和订阅配置。遇到外部清单阻断，保留已有保护并暂停回收。出现投递重试时检查私有目录和空间。运行[离线回归](MEDIA-RECOVERY.md#回归入口)可在新建临时环境演练双租户管理平台接管。

管理机重建先按[双域交接指南](MEDIA-RECOVERY.md)在准备机导出两份签名副本，接收端分别核验并重建目录。新临时 PostgreSQL 实例验证管理库备份，原服务和未确认任务不自动接管。在新工作区启动时同时传入双域位置和独立公钥，复核 Portal 的验签时间和两域指纹。每租户默认两个本机校验线程，回收确认后查看进度及恢复事件。

共用存储时先按[共享池指南](MEDIA-POOL.md)核对两租户配额和安全余量。管理员在生成批次和启动 Portal 时都传入 media_pool。打开「介质与双域镜像 → 正式库存与矩阵 → 共享容量与清理」查看统计，临界水位先排查预留和断点。回收默认关闭，只有经过独立复核、宽限期和最终确认的单个缓存才可删除。故障时停服，核实挂载和备份，再用该页的 media_inventory=rebuild 恢复缺失链接并重验库存。

批量还原优先按[离线批次指南](MEDIA-BATCH.md)在准备机运行 media-batch.yml，启动源码 Portal，依次完成申请、审批和进度核对。基础包与增量包按顺序登记，多目标共享同一内容库，审批前预留估算与审批时的实际预留分开展示。浏览器不处理大文件。批次涉及的卷与 PostgreSQL 须分别保全。

[载荷和增量同步操作](MEDIA-SYNC.md)提供准备机计划、授权导出、签名清单、逐租户导入和全量对账。先在安装向导查看所选版本、架构和域的镜像缺口。签名索引不匹配或过期须重新验签并复算。无索引时容量未知，不能视为齐备。单项 Job 仅渲染，Portal 批次在临时 API 创建挂起的 Job。

[Operator 共享介质指南](OPERATOR-MEDIA.md)说明如何用管理员策略在启动时复用准备机归档或核验只读仓库。未配置时仍可打开「介质与双域镜像 → 正式库存与矩阵」查看库存与冻结计划保护数量。共享卷声明由临时控制面创建，实际内容使用本地模拟目录。

返回默认形态时运行以下命令。

```sh
ansible-playbook -i localhost, portal.yml -e portal_runtime=Standalone
```

通过同一地址用新令牌登录，核对页头运行形态、计划摘要、作业和模拟创建计数。两种形态共用 artifacts/web，不允许并行操作该目录。Operator 停止后临时控制面销毁，重启时从 PostgreSQL 重建投影，Kubernetes UID 会更新。运行形态由启动命令固定，API 不接受客户端选择形态或上传 kubeconfig。

### 平台集成测试

激活上面的虚拟环境后运行以下命令，仅需已安装的 Python 依赖和本机回环端口。预期 27 种组合通过，归属冲突、缺失能力和未验证版本均按预期阻断。详见[模拟版本范围与失败处理](PLATFORM.md)。

```sh
ansible-playbook -i localhost, verify-platform.yml
```

### 项目控制台测试

沿用已配置 AEVP_PG_BIN 的终端，另需安装 Google Chrome。每次在 artifacts 下分配独立的 web-test-standalone-* 或 web-test-operator-* 目录，停库后只清理本次目录。旧目录不会被复用。第二条命令要求先按下节准备控制面缓存。测试不会向用户的 GitHub 仓库发布变更。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```

## 临时 Kubernetes API Server

在已激活的虚拟环境中准备 Node.js、OpenSSL 3 和 tar。预置支持 macOS ARM64、Linux AMD64。首条命令从 Kubernetes SIG controller-tools 下载固定的 1.33.0 发行包，第二条命令只使用已缓存的包。

```sh
ansible-playbook -i localhost, verify-apiserver.yml -e download_assets=true
ansible-playbook -i localhost, verify-apiserver.yml
```

断网环境可提前将对应的 envtest-v1.33.0-linux-amd64.tar.gz、envtest-v1.33.0-linux-arm64.tar.gz 或 envtest-v1.33.0-darwin-arm64.tar.gz 放到 .ansible/envtest/，只执行第二条。每次先核对 SHA-512。临时 etcd 和 API Server 仅监听本机随机回环端口，使用独立证书和临时目录，不读取现有 kubeconfig。验证 11 类 CRD、状态子资源、CEL、取消方向、资源版本冲突、跨命名空间 RBAC 以及 Apsara 模拟协调。成功时 Ansible 报告 failed=0。测试结束后关闭临时进程。

## 建议演示路径

1. 进入「多云拓扑」。初始为共享 Hub，选中 public-lab 和 apsara-lab，各两个 Worker。可切换双 Hub、按集群集或标签查看。六个集群均为样例。AWS 仅供纳管展示。
2. 进入「分组管理」。新建集群集后，按管理域勾选 retail-demo 的模拟绑定。通过「修改归属」设置集群集、业务线、环境和可用性。未绑定、离线、过期和不匹配项不能进入安装向导。回到拓扑复核选中范围。
3. 进入「安装向导」。按集群分别编辑，默认使用公有云 Assisted、专有云 Agent-based。两个目标都要在「设置安装范围」中选择「示例 · 隔离实验身份」。依次配置安装范围、镜像、网络、组件、Worker 和平台验证。点击「接入 Worker」，将公有云每区副本临时覆盖为 3，核对目标变为 6 台，专有云保持 2 台。「技术详情」展示本步已核对的结构化参数和环境配置片段，现场占位不能执行。
4. 「验证平台」默认采用只读回归。可以额外选择云盘快照、负载均衡测试，以及隔离环境实机回归的演练分支。关闭驱动时排除依赖项。真实回归需要隔离授权、现场身份、Kubernetes 权限、镜像摘要、费用与清理确认。此原型不接受密钥。
5. 「核对全部计划」检查各集群运行参数和[预评估结果](#安装参数与双云预评估)。保持标准实验配额。选择「首个目标模拟失败并重试」，勾选离线演练确认并开始。每个 Hub 分开确认。部署执行支持暂停、单步、推进到确认点、失败重试、模拟阻塞和终止。点击任务查看事件与传参。已生成的快照独立于后续草稿，每次生成后清空本次覆盖。一次仅允许一个未结束的演练。
6. 「验收报告」按集群展示阶段与验收项，列出所需现场证据。可切换本次页面内的演练、打印或导出脱敏 JSON。打印保留集群及 ACM 信息，仅供内部查看。所有导出均保留 simulation、liveEvidence=false 和 NOT_TESTED。未选择的测试显示未安排。无法据此登记实机验收。

## 安装参数与双云预评估

[版本化规则](../src/installation.json)限定六阶段的任务、Apsara 分段范围、字段取值和风险。[向导](../src/installer.js)提供环境默认值和运行覆盖选项，[校验逻辑](../src/assessment.js)逐项核对原始类型、必填字段、平台、互斥组合及派生参数。新增目录键不会自动获准使用。审批仅绑定当前目标、配置、配额场景和任务快照，修改后重新确认。

| 阶段 | 默认值及约束 |
| --- | --- |
| 设置安装范围 | 默认全流程，凭据引用必选。续跑终点不得早于起点。Apsara 固定 Agent-based |
| 准备镜像 | 优先恢复匹配快照，预置包与强制重建互斥 |
| 创建集群 | 3 台控制节点，VPC 从样例列表选择。系统盘须容纳安装盘 |
| 配置云组件 | 默认启用云控制器和两种 CSI，OADP 另需模拟审批 |
| 接入 Worker | 公有云默认两区各一台，专有云默认单区两台。续期窗口小于预警窗口，伸缩范围及容量提示须匹配 |
| 验证平台 | 默认只读回归。额外云盘、负载均衡和实机回归分支均只模拟，需隔离实验身份 |

每个目标只选择预设的 `fixture://retail/retail-demo/<平台>/<目标>/<角色>` 引用，不输入令牌、私钥或路径。只读示例请选择「仅验证现有集群」并关闭计费分支。页面不解析引用或下发命令。服务端队列独立限制为 Review 和 Release 两项固定本机检查，拒绝额外变量、未知动作和错误身份。没有新增任何云端执行权限。

**容量口径**　仅用于演练。即使只验证部分阶段也估算完整规划容量，未扣除已有资源。同云同地域所有目标共用配额，按区序号合并 Worker 峰值。启用伸缩时按上限计，否则采用本次覆盖或默认值。控制面与镜像机合计 4 台、16 核、64 GiB，公有云另计跳板机 2 核、4 GiB。公有云 Worker 按 4 核 16 GiB 或 8 核 32 GiB，专有云按 8 核 16 GiB。隔离回归增加一台临时 Worker。磁盘计入所有系统盘、镜像数据盘、三份安装盘和每块 20 GiB 的附加测试盘。基础负载均衡计两个，附加测试计一个，快照按镜像快照、回归和云盘测试分别计数。

| 合成地域配额 | 可用区 / 每区 Worker | ECS / vCPU / 内存 GiB | 磁盘 GiB / 负载均衡 / 快照 | 保留网段 |
| --- | --- | --- | --- | --- |
| 公有云 | 3 / 8 | 24 / 160 / 512 | 4800 / 6 / 8 | 10.14.128.0/17 |
| Apsara | 2 / 5 | 16 / 112 / 320 | 3000 / 4 / 5 | 10.15.0.0/18 |

低配额将六项地域限额减半取整。达到 80% 提示，超额、未知配额、可用区不足、子网越界或重叠、固定 IP 冲突、保留网段冲突都阻止启动。共享 Hub 内的 VPC 重叠会阻止启动，双 Hub 按隔离网络假设给出互联预警。可把两个目标都设为 10.1.0.0/16 对比，再恢复默认。实际互联关系与已有库存仍需现场核对。

## 安装评估与凭据授权

1. 在单文件向导选择 public-lab、apsara-lab 中的一个或两个。选标准配额和隔离实验身份，核对全部计划，解决阻塞后点击「导出复算输入」。保存 `aevp-plan.json`，也可直接使用[双云样例](../fixtures/plan.json)。此文件含集群名和配置，不作为脱敏报告交付。
2. 按[项目控制台](#项目控制台)启动默认令牌模式。用同一租户 reviewer 登录「安装评估」，在 public-lab/lab 与 apsara-lab/lab 点击「签发授权」。已有有效授权时可跳过。inspect 仅可用于不涉及资源变更的验证路径。每个引用绑定项目、目标、用途和版本，有效期 8 小时。轮换或撤销须匹配当前版本。
3. 注销并使用同租户 engineer 登录，进入「安装评估」，点击「生成当前样例库存」。手工导入时复制[模板](../fixtures/inventory.json)，将 account 设为当前项目，用真实采集时刻替换过期示例时间（UTC，形如 `2026-01-01T12:00:00Z`），在库存栏选择文件并点击「导入库存」。限合成演练，不能给过期库存改时间冒充新采集。拒绝未来、满 24 小时、时间回退或同一时刻不同内容。相同快照重放不新增记录。
4. 在复算栏选择步骤 1 的文件，点击「复算并保存」。双云样例的 Worker 峰值分别为 6 和 2。检查六项需求、每小时成本、合计及提示，重复相同输入检查摘要不变。用 reviewer 撤销任一对应授权，刷新后旧计划显示「需重新复算」。恢复授权后由工程师重新提交。只读 viewer 可查历史。服务重启后仍可查看最近 20 条，刷新会复查时效。身份无效、缺少目标地域或库存已变时拒绝保存。超额或网段冲突保存为阻塞。
5. 在公有云 cn-wulanchabu、cn-hangzhou 或专有云 apsara-lab 分池填写 `available` 与 `fenPerHour`。两者顺序均为 ECS 台数、vCPU 核、内存 GiB、磁盘 GiB、负载均衡个数、快照个数。费率为非负整数人民币分/单位小时，使用可相加的分项费率，避免重复计费。每个目标按需求乘费率求和，合计按 720 小时峰值展示，包含短时测试资源，不含折扣、流量、许可和税费。数据无来源签名，结果仅供方案比较。`workersByZone` 按区填写剩余台数，`reserved` 为附加 IPv4 保留网段。复算支持最多四个指定目标。入队时才[预留容量](#多集群并发预留)。

## 冻结审批与安装预检

按[项目控制台](#项目控制台)启动默认模式，使用同一租户的不同角色。以下示例不需要云账号。本例使用两个默认演练目标。先完成[凭据授权](#安装评估与凭据授权)步骤 1、2，再按下面的顺序操作。

1. reviewer 在「安装评估 → 项目并发预算（720 小时）」填写 40000 元并保存。默认没有预算，禁止送审。每次设置都增加版本，包括金额不变的情况。预算以分保存，按所有活动计划的 720 小时峰值估算合计设限，不按月累计扣减。
2. engineer 点击「双云只读采集与询价」。核对来源为「受控离线采集」，展开每小时单价核对六项费率。公有云用配额减已用量，按小时人民币单价换算为分。Apsara 读取剩余量及每小时分价。三地域的可用区、保留地址和价格来自[离线只读数据源](../fixtures/cloud-read.json)，都必须成功，采用最早的采集时刻。仅接受 CNY 小时费率。旧版库存、手工导入及「生成当前样例库存」均只供估算。
3. 在复算栏选择 [fixtures/plan.json](../fixtures/plan.json)，点击「复算并保存」。预期为 31,183.20 元。把上限改为 31,183.19 元会阻止送审。恢复预算后刷新，点击「冻结并送审」。清单包含输入、任务、策略和目录版本、目标 UID、本地 Git 提交、库存摘要、预算、授权版本及预检文件摘要。演练冻结时间为一小时，自提交开始。
4. 同租户 reviewer 展开「核对冻结清单与任务」，确认后批准或驳回。提交人与复核人必须不同。默认令牌仅区分模拟角色，不能证明两个自然人独立。批准后 engineer 点击「加入安装预检队列」。队列显示「安装预检」，刷新查看结果。重复入队不会新建作业。
5. 审批、入队、显式重试、Worker 启动和完成前都复查冻结版本及库存。可在批准后且尚未入队时调整预算、轮换授权或采集新库存，确认旧审批停止生效。被驳回、已过期或需重新发起时，重新采集、复算并送审。同一摘要重复提交不能刷新期限。
6. Worker 每次启动通过[凭据适配器](../backend/secret_store.py)按项目、目标及用途读取当前版本，核验一次性样例值后丢弃。拒绝错误版本、错误身份、异常响应和获取失败。密钥不进入请求参数、环境变量、数据库或执行日志。这个导入入口只运行[安装预检](../backend/installation-check.yml)，不执行部署、不创建云资源、不生成实机通过结论。

回归使用已准备的源码环境。第二条还需按[临时控制面指南](#临时-kubernetes-api-server)准备缓存。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```

### 外部授权元数据

源码服务可在停服后切换只读模式。在仓库外由受信管理员提供权限受控的独立目录，示例为 `$HOME/aevp-reference/north/public-lab/lab.json`。路径依次为项目、目标、用途。使用规范绝对路径和普通文件，禁止符号链接和组或其他用户可写文件。下例刻意已过期，部署方须用有效的合成授权信息替换，并为另一目标单独准备。轮换时单调增加版本。禁止写入实际 Secret、访问密钥和令牌。

```json
{"account":"north","target":"public-lab","purpose":"lab","version":1,"expires":"2026-01-01T00:00:00Z","revoked":false}
```

```sh
export AEVP_REFERENCE_ROOT="$HOME/aevp-reference"
ansible-playbook -i localhost, portal.yml
```

此时项目控制台隐藏本地签发操作，文件缺失、过期、越域或撤销时禁止复算。该模式只读授权元数据，仅用于估算，禁止冻结和执行预检。独立来源的真实性、防回滚及实际企业密钥服务仍需现场验证。停服后执行 `unset AEVP_REFERENCE_ROOT` 再启动恢复样例模式。回归使用样例模式，请在未设置该变量的终端运行。

## 多集群并发预留

[四集群样例](../fixtures/plan-multi.json)在公有云和 Apsara 各放两个目标。reviewer 为 public-lab、public-east、apsara-lab、apsara-east 分别签发 lab 引用并设置 80000 元上限。engineer 采集后上传样例，核对四行需求与两组地域配额，再按上节送审。也可把样例的 targets 拆为两份，分别保留两个 lab 或两个 east 目标，其余字段不变。不要在两次送审之间更改预算或重新采集。新增 east 名称仅用于安装演练，集群注册与应用发布仍使用原有目标。

- 评估和审批不占额度。入队按租户合并所有活动计划，同地域六项需求和各区 Worker 峰值分别相加。相同目标不能重复占用。同云或者共享 Hub 的 VPC 重叠会阻止入队，跨云且双方均使用独立 Hub 时按隔离假设处理。
- 在「安装评估」点击「刷新数据」，查看「项目并发预留」中的已占金额、余量、目标与各区使用量。预检很短，可能在刷新前已释放。单租户一个消费者，多个计划可同时预留，实际预检顺序执行。不同租户不共享样例库存。
- 排队、运行、取消中均计入预留，期间不能改预算或换库存。取消排队任务立即释放。运行中的任务等退出后释放，失败、超时或成功均保留回执。服务重启会将中断的运行标为失败，取消中标为已取消，保留排队预留。显式重试重新校验并申请额度，尝试序号递增。
- 冲突时刷新核对在途计划。等资源释放后可用仍有效的审批重试入队。变更预算、库存或计划后需重新核对并送审。控制台测试通过两个独立数据库连接复现差一分钱、恰好满额、同区超额和取消恢复。

## 关联回执与独立验签

1. 按[建议演示路径](#建议演示路径)完成双 Hub 选取和公有云每区 3 台的覆盖，在「核对安装计划」导出复算输入后保留页面。按[冻结审批与安装预检](#冻结审批与安装预检)跑完这一份输入。回到项目控制台「安装评估」，刷新后在「预检回执与关联证据」记下冻结摘要、作业 ID 和尝试序号。仅 Succeeded 可下载成功回执。页面显示最近 40 次结束记录，以及仍有联调或现场用量预留的历史记录。
2. 在原向导「关联成功预检回执」选择文件。确认出现「已匹配预检」，再勾选确认并启动。输入或目标顺序不匹配时重新核对，未关联时导出仍为 v2。演练通过后到「工程验收报告」导出脱敏 JSON，确认格式为 aevp-evidence/v3。
3. 同项目 reviewer 在对应作业行选择 v3 文件（最多 250000 字节），点击「复核并签名」。复核身份不能是提交人或执行人。成功后下载签名证据包。复核同一份文件可幂等返回，已有包不能替换。失败和取消的尝试不能关联。
4. 在装好 requirements-ci.txt 的源码环境，使用独立渠道确认的公钥和第 1 步记录。将下面五个变量替换为真实值，两个文件用绝对路径。不要从待验文件自行提取可信参数。

```sh
BUNDLE=/absolute/path/bundle.json
TRUST=/absolute/path/preflight.pem
FROZEN=替换为64位冻结摘要
EXECUTION=替换为24位作业ID
ATTEMPT=1
ansible-playbook -i localhost, verify-linked.yml -e "bundle_file=$BUNDLE" -e "trust_file=$TRUST" -e "expected_frozen=$FROZEN" -e "expected_execution=$EXECUTION" -e "expected_attempt=$ATTEMPT"
```

[独立复核](../verify-linked.yml)不连接数据库，校验回执和外层签名、预期身份标识、审批分离、输入摘要、任务顺序、容量和报告状态。成功显示 NOT_TESTED 与包内容摘要。浏览器只做输入匹配，复核依赖服务端账本与可信公钥。报告为用户提交的模拟结果，签名无法证明浏览器实际执行过任务，也不代表云端验收。

源码服务首次在 `artifacts/web/<租户>/` 生成 preflight.key（0600）和 preflight.pem。Podman 对应 `~/.local/share/aevp-lite/web/<租户>/`。私钥需独立受控备份，复核人仅接收已核实的公钥。缺一文件或密钥不配对时停止服务并恢复原配对。数据库中有成功签名时启动会复验最近一条，丢失两者或替换密钥也会拒绝启动。本地双签名使用同一租户密钥，尚无外部 KMS 托管。evidence.yml 和 verify-kms.yml 单独处理报告时不核验关联关系。

## 工程证据签名与归档

在仓库根目录使用普通用户、Python 3.11–3.13、ansible-core 2.18.20 与 OpenSSL 3。先在「验收报告」选择「导出脱敏 JSON」。E0 表示未安排或等待中，E1 表示过程记录（包括失败、取消或阻塞），E2 表示对应任务模拟通过。身份集成和清理确认没有现场证据，保持未实测。导出保留目标序号、云类型、样例 Hub、资源估计、任务类别、状态与尝试次数，移除集群名、IP、引用、传参、事件原文及 ACM 明细。

新版 v2 绑定安装策略文件的 SHA-256。复核器也接受 #16 的 v1、aevp-install/v1 与目录 a88301c8 组合，按原始字节验签，不重写旧报告。未知格式或策略不匹配会失败。离线复现使用已安装 requirements-ci.txt 依赖的环境、Node.js 和本机 Chrome。下列验证创建临时身份及独立目录，不使用持久签名密钥。

```sh
ansible-playbook -i localhost, verify.yml -e browser_test=true
```

首次在本机创建独立的实验签名身份，已有身份时跳过。私钥位于忽略目录 `.ansible/evidence-keys/signer.key`，权限须为 0600 或 0400。单独保管公钥 `signer.pem`，不要分发私钥。

```sh
ansible-playbook -i localhost, evidence.yml -e evidence_action=init
```

将下载的报告保存在无空格的绝对路径，例如下例。按实际文件名调整，使用与生成页面相同版本的仓库。轮换后相同摘要应改用原公钥复核，不能以新密钥重复封存。签名前核对文件来源，工具只检查限定结构和内部一致性。

```sh
REPORT="$HOME/Downloads/LAB-001-simulated.json"
ansible-playbook -i localhost, evidence.yml -e evidence_action=seal -e "evidence_file=$REPORT"
```

记录输出中的 64 位 `evidence_digest`，独立保存。归档路径是 `artifacts/evidence/<摘要>/sealed/`，内有原始脱敏文件 `report.json` 和独立签名 `report.sig`。同代密钥下同一报告再次提交会复核原件，不覆盖。校验失败或归档不完整时保留目录排查。普通本地目录没有 WORM 防删除能力。

复核机按同样相对路径放置归档，使用独立取得的可信公钥。执行 `read` 后粘贴摘要，按实际公钥绝对路径调整变量。无需私钥。

```sh
read -r DIGEST
PUBLIC_KEY="$HOME/aevp-trust/signer.pem"
ansible-playbook -i localhost, evidence.yml -e evidence_action=verify -e "evidence_digest=$DIGEST" -e "trusted_public_key=$PUBLIC_KEY"
```

### 轮换与外部归档

记录签名时输出的公钥文件摘要与证据摘要。首次轮换前确认已留存第一代公钥。以下命令仅在当前为第一代时成功，后续按实际代号设置 expected_generation。签发与轮换串行操作。

```sh
ansible-playbook -i localhost, evidence.yml -e evidence_action=rotate -e expected_generation=1
```

第二代默认使用 `.ansible/evidence-keys/v2/signer.pem` 及配套私钥，旧报告验签仍用原代可信公钥。轮换不重签同一摘要，不销毁旧密钥。请按组织策略离线保管旧私钥。当前代号由本机 active 文件维护，受信管理员需防止整个目录回滚。此实验不提供 KMS 或泄露撤销服务。

将上文 DIGEST 与 PUBLIC_KEY 设为已签署原件对应值，公钥放在归档目录之外。选用仓库外新建的专用目录，保留策略样例为 Locked、AEVP-LAB、365 天。首次准备可执行以下命令。已存在的目录应独立核验策略，禁止覆盖。

```sh
VAULT="$HOME/aevp-evidence-lab"
mkdir -m 700 "$VAULT" && cp enterprise/locked.xml "$VAULT/locked.xml"
ansible-playbook -i localhost, evidence-vault.yml -e vault_action=store -e "vault_root=$VAULT" -e "evidence_digest=$DIGEST" -e "trusted_public_key=$PUBLIC_KEY"
ansible-playbook -i localhost, evidence-vault.yml -e vault_action=restore -e "vault_root=$VAULT" -e "evidence_digest=$DIGEST" -e "trusted_public_key=$PUBLIC_KEY" -e "restore_dir=$HOME/review-$DIGEST"
```

使用无路径别名的绝对路径。源文件来自本地 sealed 目录，外部对象用摘要命名。适配器要求防覆盖，写后比对内容，前后复查保留策略。恢复使用独立摘要和公钥验证后才创建新目录，拒绝覆盖。普通文件系统无法阻止管理员删除。该入口只演练外部 WORM 接口约束，未连接真实 OSS。

使用独立签名进程和 OSS SDK 的场景见[工程证据独立复核](ENTERPRISE.md#工程证据独立复核)。

成功只表示归档内容与可信签名一致。浏览器数据为样例，不能证明现场操作、外部审批或真实库存。此入口与 Operator 审计流的 `archive.yml` 分开。

## 参数范围

来源为 alibaba-openshift 的试点快照 187170a3，完整提交号见 src/catalog.json。OCP 版本按目标从演练目录选择。组件组合为 CAPA v0.1.26、CSI Operator v0.1.16。安装源码已升级，正式镜像及其摘要保持原版本。

- 「任务与参数」涵盖 ansible/playbooks 中的 57 个 YAML 文件。对公有云与 Apsara 的公开配置模板，索引分别包含 91 和 83 个顶层字段，去重 94 个。此处只展示键名和静态引用，动态包含和运行中派生值须以实际执行器为准。
- 执行索引覆盖本次从根目录 README、QUICKSTART、docs 下的 Markdown、ansible/README 和 Playbook 文本中提取的 79 个显式 -e 或 --extra-vars 键名，含可识别的单行 JSON 对象。排除仅用于隔离验证的 STS-OFFLINE.md，避免将测试参数作为安装输入。每项可以查询来源和关联任务。该统计包含历史用法，不涵盖任意可重写的内部变量、动态构造的参数、外部清单的所有嵌套属性或通用 CLI 开关。
- 安装向导的常用选项影响演练。维护、恢复、版本提案、回收等参数在独立沙盘查看，选项不写入安装计划。集群 ID、Secret UID、路径、摘要、审批等按现场引用或只读占位处理。旧单栈和已停用的 11 禁止运行。用于查看的模板参数不等于已被真实环境接受。
- 共享与隔离拓扑使用随包合成的 ACM 快照，应用交付另核对决策及策略。无 ACM、AAP、GitOps、云端 API 或凭据接入。选中集群表示模拟安装或演练的目标，未核实其真实部署状态。在线产品还需独立验证租户、权限、目标 UID 与 PlacementDecision。阶段、任务、错误、事件及审批均为本地模拟，不执行 Ansible 作业或更改资源。

## 分组与应用交付的区别

从「ACM 快照」展开任意行。共享视图有一个 Hub，双域视图将 Apsara 交给 hub-private。两套绑定草稿独立，集群属性草稿跨视图保留。示例固定在 2026-10-20 10:00 UTC 回放，按 300 秒窗口计算，不使用浏览器当前时间。详细字段见[数据契约](DESIGN.md)。

| 练习 | 预期行为 |
| --- | --- |
| 在双 Hub 模式取消 hub-private 的 commerce 绑定 | 仅移除 apsara-lab，原始快照不变。恢复勾选后点「为 2 个候选配置计划」 |
| 查看 apsara-dev、aws-retail | 前者 Search 数据过期，后者不可用，均不可直接选中 |
| 从刷新后的页面将 public-lab 业务线改为支付，保留全部业务线筛选 | 仍能演练安装。验证平台阶段包含 GitOps 时复核提示草稿不一致，无法启动。改回零售或选「仅核对纳管」 |
| 新增集群并完成分组和模拟绑定 | 仅有本地草稿，缺少 ACM 登记的集群无法通过应用交付检查 |
| 修改目标后查看上一份报告 | 页面保留原计划快照，导出仅保留脱敏投影。刷新前导出 |

若安装范围在验证平台前结束，计划不含交付任务。演练中的「仅核对纳管」会移除 GitOps 任务，报告中该项应为未安排。演练确认不会创建审批记录或授予任何权限。遇到空白页请确认已解压、脚本允许执行、使用的是仓库页面文件而非 GitHub 源码预览。

## 独立 Operator 与 Bundle

使用 [独立交付指南](OPERATOR-DELIVERY.md) 准备依赖和 SDK。首次联网运行以下命令，第二条使用第一条生成的 CRD 和 CSV 权限。两条命令均在仓库根目录运行，沿用已激活的源码虚拟环境。

```sh
ansible-playbook -i localhost, verify-operator.yml -e download_assets=true -e build_images=true
ansible-playbook -i localhost, verify-apiserver.yml -e download_assets=true -e test_manager=true
```

无 Podman 时去掉 build_images。断网复验需预置工具并省略 download_assets 与 build_images。核对 SDK 成功、API 权限拒绝、重启与报告 UID 检查。首次使用前阅读[权限与运行行为](OPERATOR-DELIVERY.md#权限与运行行为)，不要把 localhost 开发标签用于远端安装。

按上文生成 Bundle 后，可复现公开 CI 的审批及认证准备检查。以下参数只用于离线演练。

```sh
ansible-playbook -i localhost, review-operator.yml -e @tests/review.yml
ansible-playbook -i localhost, verify-certification.yml -e operator_image=example.invalid/aevp/manager@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa -e operator_bundle=example.invalid/aevp/bundle@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
```

示例使用一次性私钥，不能直接授权。切换到本版前按[实名审批与独立归档](OPERATOR-DELIVERY.md#实名审批与独立归档)登记独立公钥，清理在途任务并重新审批。确认输出只包含模拟目标的审批条目，检查 `artifacts/operator-candidate/certification-plan.json` 中 15 份文件摘要及 NOT_SUBMITTED。审批人通过独立 Role 更新配置，控制器不能代签。见[审批与接管](OPERATOR-DELIVERY.md#审批与接管)及[认证证据](OPERATOR-DELIVERY.md#认证证据)。

临时控制面先检查 11 类用户 CRD，再单独安装含 2 类内部记录的 Bundle 清单。核对签名、脱敏归档、[AAP 模拟启动和对账](OPERATOR-DELIVERY.md#aap-离线对账)、并发去重、撤销与迟到回执。按[审批审计与执行回执](OPERATOR-DELIVERY.md#审批审计与执行回执)区分默认模拟和可选 ExternalSimulation。

已按上面步骤生成 Bundle 并缓存临时控制面后，可在配置 PostgreSQL 16（含 pg_basebackup）及 Google Chrome 的虚拟环境中继续运行[企业控制回归](ENTERPRISE.md)。测试会启动独立临时库，验证 OIDC 授权、审批更新持续采集、应用角色防删除、Chrome SSO 与撤权、HTTPS 共享会话、OSS SDK 跨账号模拟、AAP 异常作业复核、复制延迟和同机主备切换。终端应报告 Local audit digest，按[独立存储与 OSS WORM](ENTERPRISE.md#独立存储与-oss-worm)恢复到新目录。

```sh
python -m pip install -r requirements-enterprise.txt
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, verify-enterprise.yml
```

从 Verified independent offline audit at 复制输出目录的绝对路径，输入下方第一条命令的提示中。第二条用随包公钥自检。独立验收须将 trusted_public_key 改为另行取得的公钥路径。

```sh
read -r AUDIT_DIR
ansible-playbook -i localhost, verify-audit.yml -e "audit_path=$AUDIT_DIR" -e "trusted_public_key=$AUDIT_DIR/archive.pem"
```

在 Git 工作副本用 rootless Podman、UBI 软件源、OpenSSL 3 和 tar 运行[完整发行预演](ENTERPRISE.md#发行签名准备)。预演重建镜像，核对 preflight.json 处于 OFFLINE_FIXTURE 并保持发布关闭。

```sh
ansible-playbook -i localhost, rehearse-release.yml -e download_assets=true
```

原生双架构证据按[多架构索引指南](OPERATOR-DELIVERY.md#多架构索引)复验。要记录 Red Hat Preflight 工具核验结果，先按[认证证据](OPERATOR-DELIVERY.md#认证证据)准备固定版本 CLI。

**分步复验**。完成带 build_images 的构建后，用 OpenSSL 3 和 tar 验证两份 OCI 归档。首次联网下载 Syft 与 Cosign，预置后省略 download_assets。下方公钥只用于自检，独立复核须换用另行保管的可信公钥。第三条演练 Cosign 验签和 SPDX 证明，核对 artifacts/operator/release/gate.json 的 releaseAuthorized 为 false，并检查[签名计划](ENTERPRISE.md#发行签名准备)的两条预演路线。详见[发行签名演练](OPERATOR-DELIVERY.md#发行签名演练)及[镜像签名与 SBOM](OPERATOR-DELIVERY.md#镜像签名与-sbom)。

```sh
ansible-playbook -i localhost, verify-supply-chain.yml -e download_assets=true
ansible-playbook -i localhost, verify-supply-chain.yml -e verify_only=true -e "trusted_public_key=$PWD/artifacts/operator/supply-chain/public.pem"
ansible-playbook -i localhost, verify-release.yml -e download_assets=true
```

## Operator 离线演练

以下操作从仓库根目录执行。使用 Python 3.11–3.13、Node.js 22 或 24，首次准备依赖时需可访问包源。macOS / Linux 的 bash 或 zsh 可用以下命令。已有虚拟环境也请同步更新依赖，以安装离线校验库。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.txt
```

任选一条命令演练。每次调用创建独立的模拟会话，内置固定时钟、合成输入和模拟审批。Ansible 负责按顺序调用各次协调，每一步使用新进程，状态通过标准输入传递。页面中的编辑不会改变这些样例。

```sh
ansible-playbook -i localhost, simulate.yml
ansible-playbook -i localhost, simulate.yml -e operator_scenario=failure
ansible-playbook -i localhost, simulate.yml -e operator_sample=apsara-lab -e operator_scenario=cancel
ansible-playbook -i localhost, simulate.yml -e operator_sample=apsara-lab -e operator_scenario=expire
```

| 参数 | 可选值与预期 |
| --- | --- |
| operator_sample | public-lab 默认使用 hub-main 与 Assisted，apsara-lab 使用 hub-private 与 Agent-based。均为 retail-demo 命名空间，两个 Worker |
| operator_scenario | success 默认模拟成功。failure 模拟执行失败。cancel 提交单向取消请求。expire 将时钟推进至审批到期点 |

观察每次输出的 phase / reason。正常路径从 Pending 到 AwaitingApproval，再进入 Running。重启后状态仍为 Running。末尾 EvidenceReport.status.outcome 依次应为 Succeeded、Failed、Cancelled、Cancelled。后两种的运行原因分别为 CancellationRequested、ApprovalRevoked。报告 Available 表示已生成，实机判定固定为 NOT_TESTED。预期失败场景的 Ansible 摘要应为 failed=0。

- **找不到校验库**　确认已激活上面的虚拟环境并重新安装 requirements-ci.txt。Ansible 使用自身 Python 环境。
- **Blocked**　按 [控制器说明](OPERATOR.md) 核对 Hub、UID、目录提交、集合绑定、PlacementDecision 与治理状态。模拟器只接受随包两套样例，不能导入生产对象。
- **AwaitingApproval 或 Cancelled**　审批只适用于同一运行和同一计划摘要。撤销或过期后不要复用旧审批。重新执行演练会创建全新会话。
- **作业记录不一致**　控制器拒绝重新派单，优先核对作业 ID 和原计划摘要。simulate.yml 的状态仅在本次 Playbook 进程内传递，没有持久化作业或云资源需要清理。

不要把在线凭据作为额外参数传入。这里无需部署 Operator，也不执行安装、删除或真实 AAP 作业。样例中的自动批准只用于固定的离线回放。

## 持久化与恢复

沿用前面的虚拟环境，更新 requirements-ci.txt。以下命令以 macOS 或 Linux 普通用户运行，使用本机 PostgreSQL 16 的数据库服务端、客户端及备份工具。确认 pg_config 来自同一个安装。不要启用 PGSERVICE 或 PGHOSTADDR。本地演练仅使用受限 Unix 套接字，禁止 TCP 监听，不依赖现有数据库服务。

```sh
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, metadata.yml
ansible-playbook -i localhost, metadata.yml -e metadata_action=resume
ansible-playbook -i localhost, metadata.yml -e metadata_action=inspect
```

若 pg_config 不在 PATH 中，将 AEVP_PG_BIN 设置为含 initdb、pg_ctl、psql、createdb、pg_dump 和 pg_restore 的绝对目录。每次调用只运行一个 Playbook，结束时停库，元数据保存在 artifacts/demo/data。首次 prepare 模拟作业已接收、确认丢失。检查 artifacts/demo/ledger.json 中的 Running 与 Pending。resume 重新启动数据库，复核审批与目标后重试，成功时同一 ID 显示 Succeeded 与 Sent。inspect 读取现状。重复同一请求不会重新创建已完成的作业。新演练请更换 request_key。

### Apsara 版本漂移

```sh
ansible-playbook -i localhost, metadata.yml -e operator_sample=apsara-lab -e request_key=private-one
ansible-playbook -i localhost, metadata.yml -e operator_sample=apsara-lab -e request_key=private-one -e metadata_action=resume -e observation=drift
ansible-playbook -i localhost, metadata.yml -e operator_sample=apsara-lab -e request_key=private-one -e metadata_action=resume
```

中间一次预期 OutOfSync 并保持 Running，最后一次 healthy 结束运行。可另起新请求，在恢复时使用 observation=degraded 演练 Failed。单个请求的终态不允许覆盖。固定时钟只用于模拟，不代表在线审批会无限有效。

### 备份和恢复副本

```sh
ansible-playbook -i localhost, metadata.yml -e metadata_action=backup -e request_key=checkpoint-one
ansible-playbook -i localhost, metadata.yml -e metadata_action=restore -e request_key=checkpoint-one
```

此处 request_key 是备份名称，覆盖同一实验目录中的全部请求。已存在同名归档时拒绝覆盖。备份输出 artifacts/demo/checkpoint-one.dump 和 .dump.json 清单。只恢复本人在受控目录中生成的可信备份。校验失败时停止，不能通过改写清单绕过检查。恢复将创建并保留新的 aevp_ 前缀数据库，核对表数据指纹，输出 artifacts/demo/restored.json。后续任务仍使用原库。不要将备份、数据目录或敏感输入提交到 Git。

在 Portal「作业与恢复」分别选择 ledger.json、restored.json，对照请求键和作业 ID。仅接收本演练域的 JSON 投影，最多 2 MB 或 1000 个作业，刷新后需重新导入。「应用交付」展示当前页面目标的模拟清单与版本、健康场景。它不修改已导入的历史记录，也不访问真实仓库。

### 数据库自动化测试

```sh
ansible-playbook -i localhost, verify-metadata.yml
```

独立使用 artifacts/regression，依次重启服务，验证迁移、事务回滚、并发抢占、接收记录去重、重复恢复、独立库还原及损坏归档拒绝。恢复库和备份默认保留便于检查。可在服务停止后归档整个实验目录。测试目录只使用合成数据，每次运行增加少量演练记录和备份。如数据库未正常停止，先检查对应目录的 postgres.log 与进程归属，避免重复启动。详见[数据设计与恢复边界](PERSISTENCE.md)。

## 离线维护

所有命令均从本仓库根目录执行。完成上面的虚拟环境准备后，使用统一入口执行两套 Operator 演练、状态机故障注入、CRD 及 Portal 测试。

```sh
ansible-playbook -i localhost, verify.yml
```

要复现浏览器 CI，请先安装 Node.js 22、OpenSSL 3 和 Google Chrome 稳定版。沿用已安装依赖的终端，浏览器测试使用隔离的离线会话。

```sh
ansible-playbook -i localhost, verify.yml -e browser_test=true
git diff --exit-code -- index.html
```

成功时摘要显示 failed=0。基础测试检查 360 种计划组合、模拟审批和重试、报告隔离与 ACM 异常样例。浏览器测试还会切换绑定、验证身份与配额阻止路径、调整 Worker、对比后端的 360 组任务顺序和资源需求，并用临时身份验证 v1/v2 复核、签名轮换、篡改拒绝、外部保留及恢复。最后一条命令在未改动的 Git 工作树内应无差异。若有差异请先审阅生成页与源码变更，再一并提交。仅下载 ZIP 时可跳过 Git 检查。

### 可选的上游漂移检查

仅在持有可信的 alibaba-openshift 检出目录时执行。将路径改为它的根目录，以下示例假设两个仓库相邻。预期提交为 [187170a3](https://github.com/SammZhu/alibaba-openshift/tree/187170a3142721c47e6c1a3d5d39e0377871f6b6)。版本号或目录内容不同会导致检查失败。该检查不会切换分支或写入上游。

```sh
ansible-playbook -i localhost, verify.yml -e "repository=$PWD/../alibaba-openshift"
```

仅从公开模板和说明提取键名、静态任务名及来源。切换快照前人工核对版本锁、废弃入口、敏感字段与风险确认，更新 src/catalog.json、src/schema.js、向导、测试基线与指南。禁止加入安装目录、真实采集数据、令牌、Secret、kubeconfig、客户域名或未脱敏证据。CI 不依赖上游分支和客户网络。

### 离线安装草稿恢复

工程师在同一浏览器标签页编辑时自动保存最近一份向导输入。会话失效或刷新后，24 小时内使用原项目和身份重新登录。演练令牌按项目和角色识别，勿共用浏览器。凭据、审批、执行状态不写入草稿。恢复最多到第 06 步，核对最新授权、库存、预算和介质后再复算。返回安装向导可继续草稿，主动退出、放弃草稿或关闭标签页可能清除记录。浏览器禁用存储时留意未保存提示。静态课程样例可从登录页 URL 末尾追加 `#public-lab-42050` 打开，已有草稿优先。

在项目虚拟环境中使用 Chrome 回归时，通过私有进程环境提供 COURSE_PORT、COURSE_ENGINEER 和 COURSE_REVIEWER，运行 `ansible-playbook -i localhost, verify-draft-session.yml`。仅适用于提供 4.20.50 课程样例的本机 Lite 离线实例。

## 离线交付验签

在工程验收，或应用交付的「交付验收」，点击「打开验签工具」或「下载离线工具」。独立核对项目指纹后拖入归档。工程包和应用包均签署六份文件的摘要清单。历史工程包只验证回执签名。详见[验签指南](../tools/VERIFY.md)。

## 备份与恢复

平台管理中心 → 备份与恢复。工程师或复核员选择已验证的租户备份，检查当前源库与独立验证库的逐表结果。源库后续写入可能造成差异，先核实恢复库指纹与备份清单。时间线缺失的时间显示未记录。导出时重新检查，使用最新[统一验签工具](../tools/VERIFY.md)验证后打开 summary.html。

新验证登记目标数据库。旧记录需要运维提供同租户同编号的 .candidate 文件，指纹匹配后只读展示，禁止申请清理。默认长期保留，工程师可设置从保存时起 1、7、30 天的复核期。到期且没有其他连接时可申请复核。复核员批准转交运维或驳回。不会自动删除数据库。恢复验证与报告均不执行源库切换。

## 平台灾备演练

指定教学节点 north 工程师从「备份与恢复 → 平台级备份」操作。协调所有租户暂停写入，确认无活动任务后选择整机备份并隔离恢复。原服务短暂停止，必要时重新登录。独立用户服务 aevp-dr 调度 ansible/dr/job.yml，依赖节点既有 unit、source 和本地镜像。仅管理最近批次。回收副本前核对批次，失败时先检查节点任务记录及原服务。范围不含操作系统、外部业务卷和镜像本体，异机接管未验证。

### 独立预检

教学节点的 north 工程师可通过平台级备份操作。仅用于已验证的最新批次，按备份时的四个镜像 ID 生成 OCI 归档。实时检查会刷新状态，已存在的签名包禁止覆盖。临时下载副本丢失时先核对原包和服务缓存。原始备份不变。
节点工作目录 ~/aevp-archive/dr-center 下 exports/批次/portable.zip 和 passphrase 必须分别异地保管，另存可信公钥指纹。保护口令，禁止将其写入日志或交付包。
在受控空目录解压，先按照 [验签说明](../tools/VERIFY.md) 检查签名与完整性，再使用可信工程的 EE 入口。新旧包都不要直接运行包内脚本。从工程根目录导出 AEVP_PROBE_IMAGE（完整预载镜像 ID），替换路径和独立获取的指纹，运行 `python3 ansible/dr/ee.py preflight /解压目录 指纹 /安全目录/passphrase`。宿主机提供 Podman、Python 3、tar、OpenSSL 3 和 GnuPG。仅验证归档和本地环境，不导入镜像、不恢复卷、不切换业务。外部业务数据及宿主环境另行准备。

### 恢复密钥管理
已签名批次可展开核对指纹及口令路径、执行三项会话自查并下载独立 HTML。口令不经 Portal 获取，按保管制度通过独立可信渠道取回。异地副本须独立于节点与恢复包，完成取回复测后再据实登记双人复核。具体操作见 [离线图形预检](../tools/VERIFY.md#离线图形预检)。

### 灾备保管复核
在「备份与恢复 → 保管与复核」导入当前已签名批次的原始自查 JSON。真实记录与勾选“演练副本”的记录独立保存。自查仅为声明。独立保管人应按地点登记表选择不同地点代号，录入凭据编号，并选择不含秘密的凭据文件。浏览器仅提交文件摘要，原件需另行保管与交接。提交后由另一身份核对原件、权限与批次，批准或退回。退回后重新送审会保留历史版本。审批后可导出签名 JSON。教学角色令牌仅演示职责分离，不证明两名自然人或物理异地存储。
登记文件 custody-v1.json 随 Portal 数据卷保存，租户数据库单独备份不覆盖此文件。请留存独立报告及凭据原件。

在「双人复核」填写退回原因，工程师在「分存拓扑与补证」重选地点、提供新凭据及补证说明，原因与说明至少三个文字或数字，最多 200 字，禁止写入秘密。演练可从 DR-07 改选 DR-08。服务端拒绝同记录复用历史凭据摘要，改名或只改说明无效。通过「版本差异」检查各版地点、编号和摘要，通过「保管证据」在本地比对原件。批准后在总览下载签名报告，在浏览器下载列表确认。

### 灾备准备度评估

适用已部署 dr-center 的 RHEL 9 教学节点。north 平台工程师打开「备份与恢复 → 平台级备份」。在「版本与数据 → 需处理 → 查看比对依据」核对备份与运行端。在「恢复目标 → 评估策略」试算 RPO、RTO、有效期及提前量。默认 60 分钟、30 分钟、24 小时、2 小时，仅本页生效。临期和过期仅在页面提醒。备份年龄从归档开始保守计时，按所选批次估计数据丢失窗口，不计作真实损失。异机中断到业务验收尚无采集源，RTO 显示待实测。同机恢复至检查结束单列。

### 节点巡检与观察 EE

隔离预览适用于现有 RHEL 9 教学节点。使用节点服务账户，从保留 ansible 目录结构的项目根运行。先设置 AEVP_PROBE_IMAGE 为本机预载的完整 64 位镜像 ID。镜像内须有 /opt/venv/bin/ansible-playbook。以下只读预览不写入 Portal，units 应使用专用暂存目录。

```sh
export AEVP_PROBE_IMAGE
mkdir -p -m700 units
podman run --rm --network none --pull=never --userns=keep-id:uid=1001,gid=1001 --cap-drop=ALL --security-opt=no-new-privileges -e HOME=/tmp -v "$PWD/ansible/node-ee/units.yml:/job/units.yml:ro,z" -v "$PWD/ansible/operations/performance.yml:/job/performance.yml:ro,z" -v "$PWD/ansible/operations/performance.py:/job/performance.py:ro,z" -v "$PWD/units:/units:rw,Z" --entrypoint /opt/venv/bin/ansible-playbook "$AEVP_PROBE_IMAGE" -i localhost, /job/units.yml /job/performance.yml -e "probe_root=$PWD" -e "probe_image=$AEVP_PROBE_IMAGE"
systemd-analyze --user verify "$PWD"/units/*.service "$PWD"/units/*.timer
python3 ansible/node-ee/runner.py inspect
python3 ansible/node-ee/runner.py observe
```

容器只挂载 Playbook、请求客户端及本轮私有交换目录。EE 逐项请求只读采样，节点适配器限制探测名、批次、实例和端口，不向 EE 开放 Podman 套接字或原始归档。预览强制巡检一次。正常发布模式由 EE 检查 5、15、60 分钟策略及手动申请，观察先验摘要再比对，异常保留上次结果。检查 host、主实例和三副本，确认 13 项检查及三个数据库的比对结果。差异不代表探测失败。

正式切换须另外批准。归档原 service、timer、dispatch.py 和界面资源，重新渲染时追加 -e probe_publish=true，检查服务含 --publish。同批切换调度器、巡检和观察两对单元、隔离 C 标签，再查结果时间推进。回退须一起恢复旧文件。将 ansible/dr 下调度器、EE 适配器、阶段模块、Playbook 与包说明同步至已有 ~/aevp-archive/dr-center，保持原 unit、source、目录数据和密钥不变。将 node-ee/probe.py 同步到 ~/aevp-archive/node-ee/，units/dr-ee.conf 作为 aevp-dr.service.d/ee.conf。确认用户服务可启动 aevp-observe.service。仅在无活动任务时切换。现场保留原 Ansible 供回退。副本启动及恢复使用 systemd-run --user --scope 隔离 Podman 辅助进程。升级旧调度器前记录各副本电源状态，切换后核对原 Pod ID 和端口。仅在当前批次已验证时，可从节点用 `python3 ~/aevp-archive/dr-center/dispatch.py post-verify` 重放观察与缓存回调。核对 dr-observed.json 时间、错误数及三库，不重复创建备份批次。旧版本还在任务后直接调用 observe.yml，不能单独替换该文件。

依赖既有 source、state.json、用户级 systemd 和 Podman。节点每 5 分钟比对，刷新评估读取最近结果，超过 10 分钟按待核验处理。若记录时间不再推进，请检查 aevp-observe.service 及归档校验。数据库逐库只读快照对比本批保留副本，覆盖 public 表行内容，不含表结构、序列或跨库原子一致性。Git 仅比对 main 引用，代码版本取 backend 的 JS、Python、HTML、CSS 清单摘要。保管记录单独比对。镜像 ID 一致不保证容器内代码相同。无需为评估回收副本或重新打包。

### 多批次整机保护

适用已初始化 catalog.json 的教学节点。与前文单批次模式不同，历史批次无需回收。north 工程师在「平台级备份 → 备份批次」核对容量与活动任务，协调维护窗口并暂停各租户写入，再点「新建整机备份并隔离恢复」。预估按历史规模计算，15 GiB 为该教学环境磁盘保护阈值，执行前仍需核对真实峰值和临时内存盘。源服务短停后重新登录。失败时保留现场，核对源服务、任务状态及批次身份，不手改状态或删除卷。

节点按批次创建独立 Pod 和回环端口。备份已验证后，在当前批次的异机恢复准备度区域选择「归档镜像并签名」，完成后在「加密恢复包」按批次下载。每批单独保管口令，核对独立可信指纹后按包内 README 离线预检。签名包不覆盖。历史批次使用自己的下载入口，最近批次承担签名报告与新自查导入。保留策略仅筛选候选。固定保护只约束本模块，不等同于存储不可变策略。

「版本与数据差异」比较两个批次，数据库指纹取各隔离副本首次采集，其他四类取归档。「仅看差异」只列已确认的差异，待采集项请切回「显示全部」检查。「准备度趋势」逐批对照运行端，按服务端返回时间检查 10 分钟采集窗口。五类匹配度不能代替异机 RTO 测试。保留策略列出同时生效的保护条件。宿主系统、节点任务服务、批次目录、恢复口令和外部业务卷需另行保护。现有节点升级保留了原 unit 工具，运行依赖预置教学环境；不可直接在空白节点运行 batches.py 初始化或覆盖现有目录。

### 异地备份仓库

节点归档。Windows、Linux 和 macOS 桌面仅需浏览器。RHEL 9 Node 的用户级 timer 启动 rootless Podman，容器以 UID 1001、无网络、无额外能力执行 vault.yml。Python 启动器仅负责锁、挂载准入与容器边界。浏览器和 EE 都不能配置任意服务地址。归档只传签名密文，保留策略仅提示，不自动删除。

节点管理员准备独立工作目录，放入 ansible/dr 的 vault-ee.py、vault.py、vault.yml、vault-install.yml、catalog.json 和按 vault-config.example.json 填好的 vault-config.json。先经独立渠道核对项目公钥 DER 指纹。目录 exports/<批次>/portable.zip、清单和任务代码须允许容器只读。lab、state 和 spool 必须是专用目录，按节点用户命名空间给容器 UID 1001 写权限，并预先配置 SELinux 标签。默认将 spool 与 Portal 的 /opt/aevp/artifacts/web/vault-exchange 共享，也可在 Portal 显式设置 AEVP_VAULT_DIR。已有命名卷部署可在节点服务指定 AEVP_PORTAL_VOLUME 指向 Portal 数据卷，EE 只绑定 web/vault-exchange。AEVP_ARCHIVE_SOURCE 可指定现有源目录，启动器按映射 UID 赋予目录清单和批次 ZIP 只读 ACL，并设置容器共享标签。每份 ZIP 单独挂载，禁止挂载上级目录。不得把 Podman socket、主目录或恢复口令挂入 EE。

管理员按需配置 mounts/nas（NFS、CIFS）、mounts/linux（SSHFS）或 mounts/usb（ext4、xfs、exfat）。按 findmnt -M 登记 SOURCE，移动盘登记 UUID。缺失或身份不符时不传入该挂载。lab 是同机演练。正式切换前停止旧调度并保存旧 vault-state.json、vault-lab 和 Mac 留存证据，核对迁移目标，不覆盖已有文件。现有 Mac 调度须在确认迁移后单独停用。

在准备好的 RHEL 隔离工作目录执行。AEVP_VAULT_IMAGE 取本机受信 EE 的完整镜像 ID，镜像内须提供 OpenSSL 与 /opt/venv/bin/ansible-playbook。以下只渲染服务文件并运行一轮，未安装永久定时器。

```sh
: "${AEVP_VAULT_IMAGE:?请先设置本地 EE 完整镜像 ID}"
export AEVP_VAULT_IMAGE
mkdir -m 700 units
podman run --rm --pull=never --network none --userns=keep-id --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD/vault-install.yml:/job/install.yml:ro" -v "$PWD/units:/units:rw" \
  --entrypoint /opt/venv/bin/ansible-playbook "$AEVP_VAULT_IMAGE" -i localhost, /job/install.yml \
  -e "vault_home=$PWD" -e "vault_image=$AEVP_VAULT_IMAGE"
python3 vault-ee.py
```

审批后才将渲染的 service 和 timer 安装到节点服务用户的 systemd 用户目录。生产启用前确认用户服务不依赖操作员在线。新仓库默认手动，可在仓库保留策略开启自动归档。按 4 MiB 比对后回读整包并检查公钥、签名、四项摘要和批次。异机恢复须另验。

未来 AAP 可用相同 EE、挂载契约与 vault.yml，调度入口只能启用一个。Portal 通过 spool/vault-request 投递 protocol=1、id、store、op 和批次或策略字段，EE 原子领取并发布 vault.json。禁止从表单传入路径、凭据和命令。当前未连接 AAP。

### 全局下载任务

顶部「下载与副本」选择仓库，点击「归档并验签」。面板暂停或停止只影响界面，归档任务可在关窗后继续。浏览器另存仅保存到桌面，关窗会中断。历史 Mac 回报只作证据，不计为当前异地副本。

## 教学节点日常运维

58769 教学实例的 north 工程师从「日常运维中心 → 性能分析」进入。从「历史回放 · Ansible · Mac」进入后在 15 分钟视图确认采样时间推进，检查 Podman 主实例与在线的 A、B、C 副本、主 PostgreSQL 和批次 B 上次回报。选择 Ansible 事件查看邻近主机指标，缺样时不要推断因果。性能对比前两项为固定的历史巡检参照，后续项来自当前窗口。导出 JSON 包含当前窗口和最多 200 条近期事件。

仅限已有教学节点。按「节点巡检与观察 EE」生成暂存文件。经批准后将 performance.py 放入 ~/aevp-performance，aevp-performance.service 放入用户单元目录，重载并启用服务。服务 aevp-performance 独立于浏览器，每 15 秒尝试采样，SQLite 位于 ~/aevp-performance/performance.sqlite。15 秒、1 分钟、5 分钟、1 小时分别保留 1、7、30、180 天，事件保留 180 天。长窗口缓存最多约 5 分钟后刷新。每天至少 20 个小时桶，至少 6 对相邻有效日才依据可用空间日中位数变化预测，手动增长率仅用于试算。节点容器重建需重新核对 Portal 文件及服务。

当前 58769 教学实例由 north 工程师在「平台健康 → Ansible 巡检」选择周期（5、15 或 60 分钟），或申请立即巡检。每分钟检查调度，采集完成后刷新，确认节点采样时间晚于申请时间。周期保存在容器临时目录，容器重建后回到 15 分钟。过期标识按刷新时刻判断。界面显示最近一次快照，不保留时序曲线。

新版入口见「节点巡检与观察 EE」，旧 schedule.yml 和 observe-install.yml 仅导入单元渲染 Playbook。该目录的实例名、数据库布局、副本和解释器路径绑定当前实验环境，不能作为通用客户安装入口。一次性迁移脚本不随源码分发。新装 Lite 未配置采集端时无主机快照。Git 检查只读本机对象，不连接远端。验证库仅核表数。

任务页可展开中文时间线与原文，工程师可切换本地时间及 UTC。工作线程轮询与 Engine → EE 探针分开显示，均不代表成功发布。任务与执行 的「发布追溯」按目标、提交、作业或任务 ID 过滤近期发布校验，导出 JSON 包含匹配任务和当前项目可见的模拟历史。通过「执行任务」查看其他任务并执行真实取消或重试。工程师在「异常演练」按顺序注入、诊断、核对影响、模拟修复、确认复查或重试、验证恢复。每个项目的 task-drills-v2.json 每类保留最近 25 轮，退出后可以继续，冲突时刷新核对。模拟不修改队列。排队超过 300 秒、取消超过 60 秒、发布无更新超过 75 秒和其他执行无更新超过 300 秒提示排查，不自动取消或重试。重启中断先确认目标状态。


### 集群健康离线巡检

使用工程师身份，在「集群注册与身份」复查 public-lab 或 apsara-lab。进入「日常运维中心 → 集群健康」，选择已登记的样例或全部集群，点击「立即巡检」。两个样例分别检查版本、Operator、节点、Pod、PVC、DNS、只读权限和身份。租户 PostgreSQL 提供登记 UID 与来源，组件、授权及故障采用教学输入，不访问云端。缺少身份或 UID 不符时其余项不计通过。不可据此作现场授权或生产验收结论。

「Ansible 巡检」点击周期即保存当前范围，首次立即调度，随后每 5、15 或 60 分钟运行。独立于平台健康的主机采集。服务端使用本地 ansible-playbook 执行 backend/cluster_scan.yml，无需保持页面打开。单租户巡检串行，维护时暂停领取，关闭自动巡检不会终止已领取任务。依赖 Portal 运行环境已安装 Ansible。策略和结果在租户目录 cluster-scans.json 原子替换，保留独立基线、最近身份及最多 200 条记录。任务页最多展示最近 40 条巡检，另列原有执行队列。

「故障演练」选择目标后点击情景。待任务完成再导出 JSON。「恢复基线」退出回放，保留演练历史。历史演练在「任务与执行 → 自动巡检 → 需检查」展开后可回放。报告按当前范围导出，基线和演练以 fault 与 scenario 区分，时间戳为 Unix 秒，generated 为 UTC。报告未签名。

### 性能分析

确认 ~/aevp-archive/dr-center/source 和 catalog.json 已由教学节点创建，前三条 rows 按 A、B、C 排列，副本端口为 61269 至 61271。性能采集读取三批，新版基础巡检按目录覆盖三批。首次初始化旧批次目录需独立核对首包摘要并存为同目录 initial.sha256，已有目录无需初始化。安装或更新见「节点巡检与观察 EE」。前端依赖同步版本的 backend/performance.js。north 工程师打开性能分析，默认近一小时，原有窗口和回放从「历史回放 · Ansible · Mac」进入。

每约 15 秒同时读取主机和容器约 1 秒的 CPU 增量。单核 100%，除以教学节点的 8 核得到整机占比。新旧容器 CPU 统计口径不同，V2 同期归因仅使用新数据。内存分列匿名、共享、其他文件和内核。分库增量包含监控活动，缺样或计数回退时不推算。原始明细随 15 秒样本保留一天，长期聚合只保留摘要。

峰值、对比、缓存、规划页默认暂停界面刷新，服务端继续采集。缓存清单只试算释放量，不删除文件。此教学节点按 A、B、C 三批统计 /tmp 恢复包，旧版无标签样本仅覆盖 B、A。预检目录单列为磁盘占用。单批缓存试算使用非空包均值，全空时回退至 1.06 GiB。历史 Mac 曲线只跟踪 B，三批验签请看全局下载任务。规划按磁盘、可用内存、tmpfs 分别计算上限，流式选项只改变假设。预留不足时不能按理论批数直接执行备份。

### 监控告警

58769 教学主实例的本地登录令牌每小时轮换。登录后浏览器使用单独的内存会话，鼠标和键盘等操作会续期，后台采样不会续期。空闲 30 分钟或登录满 8 小时需要重新认证，提前约 5 分钟提醒。原标签页超时后使用同一项目和角色登录可返回原告警页。手动退出、整页重新加载或服务重启后请使用当前令牌。不要把令牌写入课程记录。

会话倒计时使用浏览器单调时钟。网络恢复、切回标签页或遇到单次认证拒绝时，工作区和告警页会核对服务端会话。失联时本地倒计时结束会隐藏工作区，认证恢复后再显示。若会话接口连续确认失效，需重新登录。工作区写入不会因认证拒绝自动重放。演练时间线使用虚拟时间，排查时请记录实际系统时间、所处页面与提示文字，避免分享令牌或请求头。

告警页用最新性能采样判定超过 60 秒的延迟。告警操作断线后会先读取服务端版本，版本相同时最多再提交一次。若仍无法确认，先点「刷新数据」并查看时间线和合并次数，避免连续点击。静默与维护独立生效，演练中结束维护后还要检查该指标是否仍在静默。

适用于既有 58769 Lite 教学主实例与性能 V2 采集器。north 工程师登录后，选择「日常运维中心 → 监控告警」。服务端每 15 秒检查性能数据、采样延迟及最新 Ansible 结果。接口与容器按不同巡检时间戳累计，短于巡检周期的持续时间也需要等下一次巡检确认。性能采样间隔超过 45 秒时重置未触发的观察期。检查采样过期提示，不能把旧快照当作当前状态。

实时监控和演练记录各有独立策略。触发使用大于等于，恢复使用小于等于，按连续观察时间判定。已确认仍需指标恢复才关闭。同一范围内每个指标合并为一条活动记录，接口及容器按全平台异常数汇总。静默 30 分钟或维护窗口抑制站内通知，保留事件，不补发。全局通知分实时与演练，可追溯事件，未配置外部通知。

选择「离线演练」后使用虚拟时钟，依次注入、持续、重复、恢复。在「演练记录」范围可调整演练策略和维护窗口。历史追溯支持按当前范围导出 JSON。两套记录由主 Portal 写入持久卷 web/north/ops-alerts-v1.json，每套保留最近 2000 条时间线与 500 条通知。容器重建需保留相应挂载和新版代码。

性能分析 可跳转阈值趋势。容量规划剩余预算不足 3 GiB 时提示余量偏低。容量和缓存模拟不会提交实时告警或执行清理。

## ACM 离线评审

在已登录的 Portal 进入「ACM 管理中心 → 多云拓扑」选择共享或独立 Hub，再打开「快照与诊断」。点击集群名查看观测和身份，点击追溯核对绑定、集群集、标签、PlacementDecision。原始样例保持固定回放时间。资源及安全未评估。

工程师在「离线演练」选择场景，逐步推进并在恢复前核对影响。每个项目、管理模式独立保存进度和快照，保存在项目目录 acm-review-v2-*.json。刷新后重新选择相同管理模式与演练页。遇到并发冲突先刷新，不重复提交。总览展示基线，演练中的诊断、调度及对比展示模拟结果。共享 Hub 失联时两个候选均受影响，独立模式下 hub-private 保留。完成后检查快照历史与候选恢复。

「评审报告 → 下载签名评审包」导出六份文件及 Ed25519 签名清单。打开验签工具，独立核对项目公钥指纹，选择 ZIP，检查来源可信、清单有效、6/6 一致。单独下载的 JSON 和 HTML 未签名。报告为离线模拟，NOT_TESTED 表示现场未实测。浏览器预览历史不自动导入。

开发维护时，若修改 fixtures/acm.json 或 src/acm.js，在仓库根使用 Node 和 Ansible 重建离线判定表。同步更新应用文件和样例前先备份项目目录，样例摘要变化时须单独评审旧历史的迁移，禁止覆盖旧记录。

```bash
ansible-playbook -i localhost, backend/acm_cases.yml
```

### FreeOTP 离线教学登录

仅主教学实例（AEVP_APPLIANCE=1，端口 58769，本地登录模式）的 north 工程师、复核员支持。其他项目、角色和 SSO/OIDC 沿用原入口。动态码单独登录属于单因素演练，同一人绑定两个角色无法证明独立审批。

1. 先到「应急令牌」，用对应身份的临时令牌登录。进入「平台管理中心 → 身份安全」，点「生成绑定二维码」。二维码仅在原会话有效 5 分钟。用手机 FreeOTP 添加账号，核对 north-engineer 或 north-reviewer，输入 6 位码并确认。勿保存或分享二维码。
2. 退出后等下一组动态码，在「FreeOTP 动态码」选择同一角色再登录。使用设备自动校时。每 30 秒更新，容许相邻时间步，已使用的时间步不可再次使用。连续失败 5 次会暂停本角色动态码验证 5 分钟。应急令牌仍可使用。
3. 更换或遗失手机时用应急令牌进入「身份安全」。新绑定核验通过前旧绑定有效。解绑或成功换绑会注销当前角色其他浏览器会话。不同角色分别操作。可查看本角色最近 20 条安全记录。
4. 绑定及记录只保存在该教学实例的私有运行目录 .login，密文与本机密钥同机存放。仅允许实例属主访问，禁止随源码、演示副本、截图或普通交付包分发。整机备份须按敏感材料管理，恢复旧快照后重新绑定。只允许可信本地回环或已验证的 SSH 隧道使用。不得用于生产身份认证。

隔离测试在已具备本项目测试依赖、PostgreSQL、Chrome 的环境中，额外安装测试库 pyotp、zxing-cpp、Pillow。设置 AEVP_PG_BIN 指向本地 PostgreSQL 工具目录。新建临时实验库，使用绝对路径保存已遮盖绑定内容的预览。

```sh
AEVP_OTP_TEST="$PWD/.ansible/otp-preview" ansible-playbook -i localhost, portal.yml -e portal_action=test
```

二维码生成使用随源码附带的 Project Nayuki qrcodegen 1.8.0，MIT 许可见 backend/qrcodegen.py。运行时不访问外部二维码服务。

现有教学节点的 ansible/dr/job.yml 在生成新批次时要求归档命令排除 ./web/sessions.json 和 ./web/.login。若节点模板不匹配，先检查模板，禁止跳过断言。业务归档不恢复手机绑定，重建实例请通过本机应急身份重新绑定。历史副本不随主实例升级。

### 复核员管理工作台

使用原登录入口。工程师进入运维总览，复核员进入管理总览。待我审批汇总有效安装计划、平台计划、应用副本、批量发布及租户恢复验证。介质、环境、保管与退役仍从对应入口复核，单独计数。监控只展示主实例已触发的严重、紧急告警摘要。离线样例、监控未接入或过期均有标记。

点「复核」检查目标、摘要、影响和可用的技术明细。批准安装计划后仍须工程师确认。副本审批会合并 Git 变更，批准恢复验证会启动隔离验证。可填 200 字以内单行意见，勿填凭据。关闭不提交。审批历史显示项目本机最近 100 条工作台决策，不补录升级前的历史，专项流程以原记录为准。决策与索引分步写入，如响应异常先刷新核对原记录，不要直接重试。

按本章 FreeOTP 隔离测试说明准备 PostgreSQL、Chrome 和项目测试依赖。仅使用独立测试库，避免与其他测试共用截图目录。

```sh
AEVP_DESK_TEST="$PWD/.ansible/preview" ansible-playbook -i localhost, portal.yml -e portal_action=test
```

## 全局搜索与数据列表

工程师、复核员登录后，从页头进入「数据列表」查看当前模块，或用「全局搜索」及 Ctrl/⌘ K 搜索授权范围内的摘要。空格分隔多个关键词，需全部命中。点击表头排序，可选每页 10、20、50、100 条并输入页码。云域、地域、集群、命名空间、应用、状态逐级缩小选项。部分记录没有地域或命名空间，筛选后会排除这些记录。时间按 UTC 显示。

点击对象查看编号与说明，按同一集群或编号下钻，再返回原查询。当前网页内按模块记忆最近成功查询，重置可清除当前条件。退出、重载浏览器后清空。翻页保留勾选，切换范围或刷新会清空选择。勾选最多 500 条批量核对或导出 JSON，未选时只导出本页。导出仅含列表摘要，不含原始日志、凭据或签名证据。工程师可在集群分组中预览并提交批量调整，沿用原有版本冲突检查。复核员可从匹配当前待办编号的详情进入逐项复核。

任务、作业、执行、巡检、待办、审批历史和风险页直接显示列表。应用、备份、注册、分组、介质、评估、容量和环境管理页默认显示「业务总览」，在「数据列表」页签查看记录。向导、拓扑、图表、身份、工程验收及总览通过「关联记录」全屏查看，退出后回到原有操作区。

业务列表默认按视口与当前行高自动分页，也可手动选择 10、20、50、100。固定条数按整页展开，表头随页面吸顶。选择紧凑、标准或舒适调整行高。「全屏」暂时隐藏其他区域，Esc 先关闭详情，再退出列表全屏。分页、密度、隐藏列按浏览器、项目、角色与页面保存在本机，不保存查询文字、勾选内容或凭据。禁用本机存储时偏好可能无法跨登录保留。小屏会省略部分列，详情可查看其余字段。全局搜索弹窗仍使用独立分页。

页内表头支持排序和显示列选择。点击状态卡片切换筛选，点击名称从详情进入同集群记录。全局检索结果点「进入页面」定位到有权限的业务页，点「返回上页」恢复来源条件、滚动和勾选。选择状态后变更云域会保留状态，清空结果时可重置。翻页发生数据变化时请刷新核对。

复核员待办、风险和历史使用现有授权工作台快照，审批逐项执行。工程师在分组页可执行批量调整。跨页导出为 JSON。任务、发布作业和执行事件的页内查询由 PostgreSQL 筛选、聚合和分页，其他摘要、全局查询和跨页导出沿用内存处理。查询记忆仅在当前登录页生命周期内生效。业务页保留原有专用编辑器、图表和操作区。巡检使用最近 40 条，监控摘要仅在启用监控的主实例展示。参照 FreeOTP 隔离测试准备 Chrome、PostgreSQL 及测试依赖，仅在临时测试环境执行。

```sh
AEVP_LIST_TEST="$PWD/.ansible/preview" ansible-playbook -i localhost, portal.yml -e portal_action=test
```

### 下载任务与实时通知

north 工程师可在「下载与副本」检查节点归档。桌面另存文件由用户自行管理，历史 Mac 文件不会被远程删除。

顶部铃铛按实时和演练分别显示通知。点击「标为已读」后可删除单条，点击「去确认」进入相应活动告警。实时待办在「监控告警」菜单提示。已读和删除沿用项目告警共享范围，不代替确认。确认成功清除该事件通知，告警仍持续监测。恢复后清除触发提醒，按通知策略保留恢复消息和历史记录。复核员沿用管理视图，无工程师告警操作权限。

按本文 AEVP_DESK_TEST 入口在临时环境验证。仓库回报与趋势样本使用测试数据，通知走隔离服务端。

### 安装状态与自动化集成

参见[双执行器操作和验证指南](AUTOMATION.md)。调试只使用计划副本，正式安装仍按原有冻结与审批入口办理。

### 局部刷新与操作现场

工程师和复核员可在页面标题下选择 5、10、15、30、60 或 300 秒，已有自定义间隔仍可沿用。浏览器按项目、角色、可用的身份摘要和页面保存模式及间隔。在共用浏览器上，同一项目、同一角色且没有身份摘要的登录会共用这项偏好。偏好不含登录令牌。

- 「暂停」保留当前显示，「继续」立即读取一次。在间隔菜单选择「关闭自动刷新」，重新进入仍保持关闭。重新选择秒数即可开启。「立即刷新」只读取一次，保留原模式。进入菜单时仍加载初始内容。
- 下载浮层和通知弹窗有各自的控制栏。监控告警页的通知和告警使用同一数据源，共用页面控制。调整显示不会暂停传输、停止 Ansible、改变采集周期或延长登录期限。图表锁定和历史回放独立控制。
- 编辑安装草稿、打开审批弹窗、勾选行或展开列表详情时，页面可能提示保留现场。结束操作后可点「立即刷新」。切到其他浏览器标签页时暂停定时读取，回到页面时按到期状态恢复。失败时延长重试间隔。
- 配置页只提供手动刷新。云环境管理中的数据刷新仅读取已保存的 Portal 记录。只有显式执行同步才启动资源采集。

在具备本地测试依赖的隔离工作树中依次运行下列验证。使用临时数据库及测试身份，性能图表使用合成采样。截图和耗时写入各自目录。

```sh
AEVP_LIST_TEST="$PWD/.ansible/live" ansible-playbook -i localhost, portal.yml -e portal_action=test
AEVP_DESK_TEST="$PWD/.ansible/desk" ansible-playbook -i localhost, portal.yml -e portal_action=test
```

## 桌面访问与节点归档

已有教学隧道的浏览器可分别打开 http://127.0.0.1:58769/#engineer 和 http://127.0.0.1:58769/#reviewer 。片段只预选角色，权限由服务端判定。请分别用独立标签页打开。127.0.0.1 指当前操作设备，其他电脑不能直接沿用教学 Mac 的转发。

有节点 SSH 访问权限的客户端可用系统 OpenSSH。先由管理员配置受信任的 aevp-node 主机别名、必要的跳板路径与已核对的主机密钥，再在 Windows、Linux 或 macOS 上运行以下命令。端口已被本机教学隧道占用时无需重复启动。

    ssh -N -o ExitOnForwardFailure=yes -o StrictHostKeyChecking=yes -L 127.0.0.1:58769:127.0.0.1:58769 aevp-node

仅浏览器访问需要内网 DNS、可信证书和到节点的受控入口。网关应限定 Host 并检查来源，拒绝跨域请求，按后端回环地址转发。安装前校验 DNS、证书、来源限制、上传限额、长连接和两角色登录。不要直接开放 58769。节点归档和巡检不经过用户隧道。旧 Mac 代理不应重新安装，历史快照仅供追溯。

### 通用 HTTPS 接入评估

优先复用客户内网负载均衡或 Ingress，以独立域名的 443 端口接入，使用客户可信证书。现有教学节点只监听回环，异机网关须经受控的同机代理或受限私网 TLS 后端，不能把远端的 127.0.0.1 当作节点。无企业入口时可选同机反向代理，仅在批准的内网地址监听。保留管理隧道作为回退。未确定域名、证书轮换和访问范围时不开放监听。

上线前按精确域名校验 Host 与 Origin，拒绝外站写请求，再适配后端固定回环 Host 与 Origin。清除外部伪造的转发头，保留鉴权、Range、内容长度和安全响应头。禁止缓存身份及业务响应，日志排除凭据。验证双角色 FreeOTP、会话续期、越权拒绝、大包续传、签名回执、证书续期和代理断开后的后台任务。现有 Mac SSH 只负责访问。此方案未部署。

[云环境管理与只读认证操作](CLOUD-REGISTRATION.md)支持选择外部 RAM AK/SK 或 STS 引用。真实密钥只挂载至专用 EE。

增强级模式保持真实连接关闭，不使用同机明文密钥挂载。参见 [隔离实验限制](CLOUD-REGISTRATION.md)。

### OpenBao 双模式演练

入口见 [云环境管理 · 隔离回归](CLOUD-REGISTRATION.md#隔离回归入口)。Lite 在同一 Pod 内使用本地套接字。增强演练中，Portal 侧客户端与安全服务分属两个网络命名空间。独立批准仅通过安全侧本地接口发出，测试用第二套 TOTP，限定 north、乌兰察布、主引用、当前版本、KV 修订、一次模拟核验、90 秒。控制机掌握两侧容器管理权限，不能抵御该管理员。生产前还需要独立录入及授权终端、独立分片保管、持久化 Raft、异地加密备份、恢复后以外部状态阻止回滚，以及独立运维和发布权限。禁止用实验令牌、分片和 CA 作为正式初始化材料。

[保管席位、撤销、异地卷恢复及双节点前置条件](CUSTODY.md)包含隔离演练和 B 节点封存启动步骤，尚未切换正式服务。

[Lite 单机首次封存启动](CUSTODY.md#lite-单机首次封存启动)仅覆盖 OpenBao 存储层。

[三席位首次初始化与重启测试](CUSTODY.md#首次初始化图形演练)不得对正式存储执行。

[公钥登记与 FreeOTP 审批](CUSTODY.md#openpgp-接收人与审批)

已有 Podman Lite 升级参见[只读归档池](ARCHIVE-UPGRADE.md)。历史实例保留原缓存直到单独复核。

<a id="podman-runtime"></a>
### Podman 运行状态与停机登记

沿用「节点巡检与观察 EE」的 performance.yml 和 performance.py，仅针对 RHEL 教学节点。采样服务每轮读取 Podman 状态，主实例与三个验证副本分别按 portal、engine、ee、pg16 精确匹配。平台健康和监控告警保留 Podman 的原始值。业务正常仅表示容器检查通过，HTTP、数据库及主机告警独立判断。旧采样器未发布过运行快照时仍按旧巡检判断。

切换前由节点维护人依据升级记录和预演记录，使用 podman pod ps --no-trunc --format json 对照 Pod 名、Id、Containers 下的完整 Id。将以下占位值替换后在采样器同目录以服务用户所有、0600 权限原子放置 runtime-intent.json。仅登记已确认主动停机的旧容器、已停预演业务容器，不填 InfraId。无对应项时使用空对象。不得按名称自动登记，重建、清退或切换时重新核对并更新登记。

```json
{
  "rollback": {"主实例Pod名称":{"pod":"完整PodID","containers":["旧容器完整ID"]}},
  "preview": {"预演Pod名称":{"pod":"完整PodID","containers":["预演业务容器完整ID"]}}
}
```

登记仅覆盖正常停止或已确认的 SIGTERM 退出（0、143），不覆盖核心组件、OOM、运行错误、健康检查失败或意外重启。预演基础设施可保持运行。未登记的其他 Pod 不在监控范围。默认容器异常持续 30 秒触发、连续正常 30 秒恢复。快照超过 45 秒转待核实，联动采样延迟，不能据此清除已触发告警。Portal 本身不可用时需依赖外部可用性探测。本机制没有启动、停止和删除权限入口。
