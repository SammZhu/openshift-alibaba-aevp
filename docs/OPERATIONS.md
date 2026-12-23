# AEVP 操作指南

> 新版 Lite 计划停机或重启前，工程师须在备份页为两个租户开启维护，待任务和预留清零。恢复后核验再退出维护。旧版仅执行原空闲检查。 参见[断点恢复与同机升级回退演练](LITE-RECOVERY.md)。


[多云门户、分组和浏览器验收](FLEET-UI.md)覆盖独立实例的九步向导、分组保存、双域应用发布与回退、用户服务自启。

**先确认部署对象。** 本指南可安装 AEVP 管理服务。使用[集群部署向导](#从界面部署-openshift-集群)演练新建 OpenShift 集群，或通过「安装评估」导入已有计划做预检。两个入口都不会写入云环境。实机交付条件见[开发路线](ROADMAP.md#从-portal-部署-openshift-集群)。

**[Rootless Lite 生命周期](LITE-LIFECYCLE.md)**　同机准备时可用 Ansible 注册用户服务、复核开机恢复并在隔离实例中演练单版本缓存和任务中断。已注册的实例统一通过该入口启停。

**[70 GiB 管理机首次联调](RH-DEMO-70G.md)**　RHEL 9、8 vCPU、16 GB RAM 时，从主机预检和工作站容量复算开始。默认不接云，空缓存可首启。使用跳板预配身份时可走私有套接字转发。先签发首启基线，排空队列，再分别记录退出码和重启后的服务状态。同 Pod 重启和第二台空白机的重建分别记录。运行机不执行下方源码安装或完整介质回归。

新管理机从 [Lite 一体化交付](LITE.md) 开始。镜像就绪后，在交付目录用 `podman kube play aevp-lite.yaml` 启动。运行机无需 Ansible。按[随包说明](../lite/README.md)登录，在「环境就绪中心」检查三仓索引、引擎、基础工具、各版本缓存、租户目录及主机摘要，下载报告后进入「快速开始」。详见[就绪中心验收](LITE.md#环境就绪中心)。

若部署目录显示异常，先暂停提交并等队列空闲。工程师在就绪中心确认修复范围并申请，复核员核对租户和目录操作，可拒绝或批准。原申请人刷新后在申请十分钟内执行，确认「已修复」和当前目录就绪。到期、路径变化或失败时重新检查并申请。遇到归属或链接异常应由管理员核查，禁止递归修改权限。EE 断开时检查引擎和基础镜像。所选 OCP 缺包时只需[导入对应版本](../lite/README.md#按版本导入工具)，校验失败请隔离异常卷并保留证据。不要在运行容器内补装工具。

先看「版本与介质」。准备机使用[按摘要复用的介质库](MEDIA-CACHE.md)，可以先核验已有归档，并按需联网补齐。默认可使用内置演练目录。企业管理员按[签发与交接流程](RELEASES.md)维护版本和介质，Lite 按[随包操作](../lite/README.md#导入已批准的目录)导入。目录被拒绝、过期或缺少所选目标的仓库核验时停止部署。升级后重新生成含发行摘要的镜像和载荷报告，旧计划须重新评估。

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
3. 首次登录选择 engineer，进入「快速开始 → 启用 Lite」。确认三项原生能力、6 个平台对象、零凭据绑定。无需额外配置组件。已有集成的租户改选 Lite 会暂停发布，需经同租户 reviewer 批准，再由工程师执行。可选增强见[集成中心指南](PLATFORM.md)。
4. 以 engineer 进入「应用交付」，将副本调至与当前配置不同的值并生成提案。切换同租户 reviewer，核对两侧差异后批准或驳回。刷新时若版本已变，重新查看差异。可通过「提议回退一版」生成反向变更，仍需复核。
5. 工程师进入「作业与发布」选择公有云或专有云演练。Local 模式先到「执行队列」刷新，等待完成后再查看发布记录。同一计划下重复选择同一提交和目标时检查作业 ID 不变。Lite 应显示手动交付、副本数和 Local，无 GitOps 同步状态。切换 viewer 查看结果，确认没有变更按钮。切换另一租户后检查记录隔离。
6. 工程师在「备份管理」创建备份并申请恢复验证。复核员批准后，在独立数据库中还原并比对指纹。Verified 只代表副本通过检查。原库继续使用。此操作不备份 Git、应用 PVC 或云数据。本租户有活动任务时拒绝创建备份，队列清空后重试。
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
2. **选择环境**　engineer 进入「安装向导」，点击「双云只读采集与询价」，确认库存有效。点击「新建部署」，保留默认隔离双域和两个目标。也可单选，或为另两个 east 槽位签发 lab 授权后选择最多四个。共享网络须使用不重叠的 VPC。每个槽位在活动预留中只能使用一次。
3. **配置集群**　按目标页签分别填写名称，如 new-public 和 new-private。使用 2–24 位小写字母、数字或连字符，以字母起始、字母或数字结尾。公有云可选 Assisted 或 Agent-based，Apsara 固定 Agent-based。核对地域、域名、VPC、可用区、每区 Worker 数量、规格、系统盘、CCM、云盘、NAS 及验证范围。逐个选择 OpenShift 版本和目标架构，确认工具状态。固定三个控制节点和内网镜像。保留 Local 可离线独立执行。若要对照两条路径，将 Apsara 改为 AAP 工作流模拟。
4. **核对与送审**　点击「复算全部目标」，检查 720 小时峰值费用、容量、任务和组件配置。若存在阻断项，退回修正或重新采集后载入配置复算。选择「冻结并送审」。此时可退出浏览器。未复算的草稿仅保存在当前页面。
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

1. 以 engineer 登录「集群注册」。选择 public-lab 或 apsara-lab 并点击「注册或复查」。样例无需真实凭据。可选连接按[只读配置](STANDALONE.md#可选只读连接)预置。只记录别名、来源、版本、UID 和读取时间。无法确认身份时不覆盖旧记录，历史成功时间不代表当前可用。
2. 点击「加入检查队列」。每个请求只执行固定的本地检查。登录身份决定租户，前端不能指定脚本、参数、凭据路径或 API 地址。注册集群只可读取，不会加入原有发布目标。
3. 打开「执行队列」，点击「刷新数据」并展开「执行日志」。每个租户串行执行，最多 20 个活动任务，界面最多显示 60 条。日志只保留 UTC 时间和固定阶段消息。作业的输入、证书、原始标准输出与错误正文不会展示。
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

共用存储时先按[共享池指南](MEDIA-POOL.md)核对两租户配额和安全余量。管理员在生成批次和启动 Portal 时都传入 media_pool。打开「版本与介质 → 共享容量与清理」查看统计，临界水位先排查预留和断点。回收默认关闭，只有经过独立复核、宽限期和最终确认的单个缓存才可删除。故障时停服，核实挂载和备份，再用该页的 media_inventory=rebuild 恢复缺失链接并重验库存。

批量还原优先按[离线批次指南](MEDIA-BATCH.md)在准备机运行 media-batch.yml，启动源码 Portal，依次完成申请、审批和进度核对。基础包与增量包按顺序登记，多目标共享同一内容库，审批前预留估算与审批时的实际预留分开展示。浏览器不处理大文件。批次涉及的卷与 PostgreSQL 须分别保全。

[载荷和增量同步操作](MEDIA-SYNC.md)提供准备机计划、授权导出、签名清单、逐租户导入和全量对账。先在安装向导查看所选版本、架构和域的镜像缺口。签名索引不匹配或过期须重新验签并复算。无索引时容量未知，不能视为齐备。单项 Job 仅渲染，Portal 批次在临时 API 创建挂起的 Job。

[Operator 共享介质指南](OPERATOR-MEDIA.md)说明如何用管理员策略在启动时复用准备机归档或核验只读仓库。未配置时仍可打开「版本与介质」查看库存与冻结计划保护数量。共享卷声明由临时控制面创建，实际内容使用本地模拟目录。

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
5. 「核对全部计划」检查各集群运行参数和[预评估结果](#安装参数与双云预评估)。保持标准实验配额。选择「首个目标模拟失败并重试」，勾选离线演练确认并开始。每个 Hub 分开确认。执行中心支持暂停、单步、推进到确认点、失败重试、模拟阻塞和终止。点击任务查看事件与传参。已生成的快照独立于后续草稿，每次生成后清空本次覆盖。一次仅允许一个未结束的演练。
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

来源为 alibaba-openshift 的试点快照 5170e3de，完整提交号见 src/catalog.json。OCP 版本按目标从演练目录选择。组件组合为 CAPA v0.1.26、CSI Operator v0.1.16。安装源码已升级，正式镜像及其摘要保持原版本。

- 「任务与参数」涵盖 ansible/playbooks 中的 57 个 YAML 文件。对公有云与 Apsara 的公开配置模板，索引分别包含 91 和 83 个顶层字段，去重 94 个。此处只展示键名和静态引用，动态包含和运行中派生值须以实际执行器为准。
- 执行索引覆盖本次从根目录 README、QUICKSTART、docs 下的 Markdown、ansible/README 和 Playbook 文本中提取的 79 个显式 -e 或 --extra-vars 键名，含可识别的单行 JSON 对象。每项可以查询来源和关联任务。该统计包含历史用法，不涵盖任意可重写的内部变量、动态构造的参数、外部清单的所有嵌套属性或通用 CLI 开关。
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

仅在持有可信的 alibaba-openshift 检出目录时执行。将路径改为它的根目录，以下示例假设两个仓库相邻。预期提交为 [5170e3de](https://github.com/SammZhu/alibaba-openshift/tree/5170e3de64aa6037005f40825109091bf72d6267)。版本号或目录内容不同会导致检查失败。该检查不会切换分支或写入上游。

```sh
ansible-playbook -i localhost, verify.yml -e "repository=$PWD/../alibaba-openshift"
```

仅从公开模板和说明提取键名、静态任务名及来源。切换快照前人工核对版本锁、废弃入口、敏感字段与风险确认，更新 src/catalog.json、src/schema.js、向导、测试基线与指南。禁止加入安装目录、真实采集数据、令牌、Secret、kubeconfig、客户域名或未脱敏证据。CI 不依赖上游分支和客户网络。
