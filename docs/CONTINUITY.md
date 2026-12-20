# 现场复算、作业交接与授权续签

无现场环境时只运行[离线回归](CLOSURE.md#离线回归)。verify-deployment.yml 用锁定源码检查 18 组任务、两套现场参数、并发争用与续签。所有结果保持 NOT_TESTED。下列操作供隔离试点准备，不能启动安装。只有[创建模板](CLOSURE.md#专用工作流)会向控制器写配置。

## 三仓候选

[部署锁](../fixtures/deployment-lock.json)使用 [#136](https://github.com/SammZhu/alibaba-openshift/pull/136) 合并后的 main 提交 5170e3de 及原正式镜像。原 a88301c 以[历史锁](../fixtures/release-lock.json)留存。[试点候选](../fixtures/pilot-sources.json)固定试点安装提交与组件开发提交及 Git 树。安装工程同时包含 [#134](https://github.com/SammZhu/alibaba-openshift/pull/134) 的 ACM Worker 加密状态和调度交接、[#135](https://github.com/SammZhu/alibaba-openshift/pull/135) 的选区与峰值预留保护。组件源码对应 [CAPI #39](https://github.com/SammZhu/openshift-capi-alicloud/pull/39) 与 [CSI #44](https://github.com/SammZhu/alibaba-cloud-csi-operator/pull/44)。候选 CSI CRD 摘要有变化，当前只验证已有模板使用的字段。不能用该结果替代镜像签名、升级或兼容性验收。

按[离线准备](CLOSURE.md#离线回归)配置 PROJECTS_ROOT。CANDIDATE_ROOT 是另一个绝对目录，含同名三个仓库，须已取回候选锁列出的提交。若同一本地克隆同时含两套 Git 对象，可设置 `export CANDIDATE_ROOT="$PROJECTS_ROOT"`。在 AEVP 根目录运行

```sh
ansible-playbook -i localhost, verify-deployment.yml -e "projects_root=$PROJECTS_ROOT" -e "candidate_root=$CANDIDATE_ROOT" -e test_sdk=true
```

版本更新时同步调整 CI 的候选 checkout，复核来源、Git 树、安装仓镜像清单和组件 CRD 变化。候选检查在给出 candidate_root 时运行。按[交付指南](OPERATIONS.md#准备与核对源码交付包)打包及恢复。安装源码与试点锁相同，CAPI、CSI 源码与正式镜像版本匹配。旧现场参数须重新生成并签批，旧检查点和预留须先在原版本独立对账，禁止复用或直接清空账本。

## 复算与预留

从[库存对账](CLOSURE.md#库存对账)继续，沿用 FIELD_VARS、签名交付与完整事件链。旧回执缺少 diskTest 或 estimateFen 时重新生成计划和演练回执。每次换事件，独立同步方更新 current_grant，操作人同步 event_chain 和 latest_digest。更换授权或快照后重新报价和签批。若同一授权内重新采集快照，应递增 stock.version。价格变化不修改原冻结计划。

在同一受控操作机为所有租户和两类执行器预建唯一的本地 0700 目录 capacity_root。由管理员固定路径和公钥，不能由租户指定。不得复制为多套账本、放在共享文件系统上或恢复过期副本。签批人使用独立受控环境，签署容量时无需访问账本。将以下项加到各角色的变量文件，所有路径为绝对路径，签名输出使用新文件名。

```yaml
capacity_root: /srv/aevp/admission
capacity_snapshot: /srv/audit/site-quote.json
capacity_approval: /srv/audit/approved-price.json
```

现场资产审核方用 asset_trust 对应的独立 Ed25519 私钥签署快照。沿用[资产清单](PILOT.md#原生只读采集)的 body 和 signature 封装。下例仅示意 body，时间戳为 Unix 秒。subject、grant、config 用任务单或对应已登记的最新事件值替换。有效期最多 900 秒。报价按真实账号、地域和实际磁盘类型提供，公有云与 Apsara 分开。stock 为该账号及地域的统一资源池视图。同版本必须内容一致，变更递增 version。新库存预留成功后，旧版预留仍占额度，必须按新版重新签批才可继续操作。审核方负责保证版本来源及现场真实性。

```json
{
  "format":"aevp-capacity/v1","subject":"<目标摘要>","grant":"<最新事件摘要>","config":"<配置摘要>",
  "captured":0,"expires":0,
  "stock":{
    "version":1,"domain":"public","owner":"123456","region":"cn-wulanchabu","currency":"CNY",
    "diskCategory":"cloud_essd","reserved":["192.168.0.0/16"],"workers":{"zone-a":6,"zone-b":4,"zone-c":2},
    "available":{"ecs":20,"cpu":120,"GiB":500,"diskGiB":5000,"nasGiB":100,"lb":5,"snapshot":5},
    "catalog":{"ecs.g7.xlarge":{"cpu":4,"GiB":16,"hourlyFen":50},"ecs.t6-c1m1.large":{"cpu":2,"GiB":2,"hourlyFen":20}},
    "rates":{"diskGiB":1,"nasGiB":2,"lb":30,"snapshot":20,"other":50},"budgetFen":9000000
  }
}
```

- workers 包含全部现场区名，按冻结顺序检查前 N 区的 Worker 副本，首区多留一台扩缩容测试机。Apsara 单区只输入一个物理区，渲染时复填三个 ROS 槽位，容量只计算一次。公有云需要至少两个 ROS 槽位。实际选区或池顺序变化须重新签批。available 为已扣外部占用、尚未扣本账本预留的额度，reserved 含已用及保留网段。budgetFen 为同口径的月度剩余额度，单位分。禁止将不同账号、区域、账期或重复扣减的库存混用。
- catalog 列出所有实际机型的核数、GiB 和每台每小时分价。按控制面、Worker、启用的镜像机与跳板机计算。公有云空镜像规格采用全新部署规格。只覆盖新装，快照恢复或动态换型须停下重评。控制面按三份系统盘和安装盘、Worker 和镜像机各按 40 GiB 系统盘、公有云跳板按 20 GiB 计入，另加镜像数据盘。现场池和冻结的项目预算须同时满足，跨池可达网络也不能重叠。扩容阶段额外核算一台 Worker 和系统盘，缩回后才做 CSI 验证，云盘按文件系统、块盘、恢复盘各 20 GiB，开启 NAS 冒烟还需 20 GiB nasGiB 及对应单价。按各类资源最大需求预留。为两台负载均衡、一份基准快照及可选测试快照计费。rates 除 other 外均为每单位小时分价，other 汇总其余网络、OSS 等附加小时成本。缺项、未知价格、特殊折扣或无法确定上限时先停下核对。steadyFen 为基线 720 小时估算，peakHourlyFen 取两阶段较高小时增量，monthlyFen 保守预留基线加 720 倍高峰增量，实际收费以独立账单为准。
- 运行 price，逐项核对需求、原估算、月费、差额及版本。复核人把 capacity 摘要写入 approved_capacity（带引号），仅在审批机上将 site_key 设为审批私钥，运行 approve-capacity。执行机只接收签名文件，运行 reserve。共享额度和网段在预留事务中最终判定。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=price
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=approve-capacity
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=reserve
```

同一目标重放相同预留不会重复扣减。过期只阻止新操作，未决占用继续计入。新事件或更高库存版本下须重新签批。代理及模板写入会复核有效预留。Portal 显示代理签名时的现场复算与差额，原演练预算与现场共享账本分开。再按[接入指南](CLOSURE.md#专用工作流)完成 AAP 配置或 Local 检查。

## 隔离作业交接

仅用于本机离线演练。不要运行客户 Playbook。按目标独立提供 state_key，内容为 32 字节随机密钥的单行 Base64，文件属操作账号，0600。加密密钥、runner 私钥、账本和原始现场材料分开备份。丢失或怀疑回滚时停止并人工对账。先执行 recover 查看 nextNode 和 aligned。仅在阶段一致、没有未决作业且独立核实上游审批后，在 FIELD_VARS 填 job_node 和 job_workspace，后者为每次新建的空白 0700 绝对目录。先按[接入指南](CLOSURE.md)执行 agent，Local 首节点使用 agent_output 验签。首节点恢复前若曾续签或重授权，必须用最新事件重做 agent。按 recover 返回填写 previous_checkpoint，首节点填字符串 initial，以后填上次 checkpoint 的摘要。job_approval 使用每节点独立的新绝对文件名。复核机需要已签的 capacity_approval 和当前报价，核对作业、冻结物、前序、配置和容量后才可签批。执行机不能持有审批私钥。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=recover
# 独立复核机，使用审批人 site_key
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=approve-job
# 执行机只接收 job_approval 签名文件
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=restore-job
# 仅 Local，使用 runner 的 site_key
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=local-record
```

restore-job 重建 ansible/inventory.yml、group_vars/all.yml 与 state.yml，保留专有云阶段变量。[v4 契约](../integration/job_contract.py)传递集群、镜像、网络标识和 ownership.stack、ownership.cluster_id、ownership.capa 的 UID、命名空间、池及实例映射。Local 先运行 local-record，在临时工作树用干净配置执行 platform-pilot.yml，版本节点另行执行 platform-versions.yml。只向固定检查传递选定变量。成功后写入签名 record.json，禁止直接运行其中的 argv。AAP 跳过 local-record。

按上游字段准备 state.yml 的交接副本。把文件复制到 job_workspace/handoff，下列字段只接受对应文件的规范绝对路径。iso_path 对应 iso，kubeconfig_path 对应 kubeconfig，kubeadmin_password_path 对应 kubeadmin，mirror_ca_cert_path 对应 mirror_ca，dynamic_manifest_file 对应 manifest。另可交接 worker_image 和 worker_token。只用当前账号的 0600 普通文件，完整保留 objects、artifacts 索引，仅保留本节点实际恢复的前序文件，禁止使用链接、随意路径或自行填写新摘要。检查点会将镜像口令替换为已冻结的租约引用，核对导入、快照和网络回执，在 capacity_root/artifacts 中加密存储文件，恢复时校验绑定与摘要。明文作业目录仍需按现场保密策略保护和清理，勿将其上传到 Portal。

两域在 10 后须审批 create，已有 CAPA 登记时停止。create 和 inspect 均需将本次上游 worker-client-status.json 交到 job_workspace/ansible 下。签发后交接 worker_token，只有 12 登记恢复该令牌。检查声明中的身份和到期时间，真实身份另由 API 核实。登记归属后才允许 inspect。kubeadmin 不再向后续作业恢复。每个阶段最后的 checkpoint 交给[现场进度](SITE.md)，最终运行[作业证明](ACCESS.md#双签验收)。离线演练只用合成材料，未自动向集群申请令牌。未覆盖的上游状态会阻断交接。用 runner 私钥作为 site_key，保持同一工作目录和节点，确认该作业成功后才执行下条命令。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=checkpoint
```

按顺序核对下一作业。跨阶段须先登记对应进度并更新预留。回执中的检查点是离线作业记录，不能单独作为阶段成功证明。真实 EE 文件装载、远端审批人、状态全集与跨主机存储仍需实机验收。

## 续签和异常恢复

1. 原 reviewer 在旧窗口内按[签署事件](SITE.md)操作，将 EVENT 设为 Renewed，COUNT 保持原值，PREVIOUS 指向当前最新事件，EVIDENCE 记录授权依据。须在原截止前完成导入。新期限从签署起一小时，须晚于旧期限。同步当前摘要和完整链，保留原 freeze_file。凭据租约单独续期。
2. 镜像报告临近到期时按[冻结准备](PILOT.md#冻结和复核)重新验证全部介质并签署新 payload_report。仅已续签或故障重授权的链允许换入内容完全相同的更新报告。重新 inspect、核对预留及当前作业。进度为零时更新发现和任务单。保留原 job_approval 和已签名 record.json。仅连续 Renewed 可在原目录用最新授权完成在途节点，旧授权不可提交。已执行的作业不得从头启动。若 Local 领取租约后尚未记录就发生续签，暂停并按失联流程核对。check-flow 与 observe-flow 使用原冻结图和原观察标识。
3. 中断或结果不明先停调度并保留预留。依照[中断与恢复](SITE.md#中断与恢复)登记 Unknown 或 Failed。核对远端作业、账单和资源，确认原执行器已隔离，完成 Reconciled 后保持进度重新 Authorized。若已有未决租约，在重授权前用 audit-job 查看 retryEvidence。失联或撤权时清空 current_grant，由独立同步方将最新已登记事件摘要写入另一份 0600 文件 audit_anchor，并同步 event_chain 和 latest_digest。只读查询需要原始交付回执、复核目录、账本和 state_key，无需执行授权、报价和签名私钥。只有确认该作业未产生副作用、允许重做时，审批人才能在故障重授权中将该值作为 EVIDENCE。重新复算和签批，在新工作目录接管相同节点。无法判断、检查点不匹配、过期未续签时均禁止直接重做。旧工作目录不能提交检查点。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=audit-job
```

4. 仅在 Completed、Abandoned 或 Revoked 且仍有未决租约时，必须先独立确认旧进程已隔离、远端停止并保留资源对账记录。失联或单纯过期不可关闭。将 audit_anchor 指向 0600 的最新终态摘要原件。close_evidence 为外部隔离记录的 SHA-256 小写十六进制摘要，双方需独立检查原件。close_draft 和 close_approval 是新的绝对输出路径。以下三次命令分别使用执行方、复核方和账本所在机的 FIELD_VARS。只有前两次使用各自的 site_key。交换签名文件，在 900 秒内完成，账本会重新核对租约、审批绑定、预留和检查点，保留双签原件。相同证明可幂等重放。关闭租约不会释放容量或删除资源。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=reconcile-job
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=approve-close
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=close-job
```

5. 仅在上述终态，核对现场清理和[用量双签](DISPATCH.md)后，才将 release_file 指向本终态的双签零占用原件。将 previous_usage 指向前序签名用量原件。在 Portal 先导入用量和双签释放证明，从该目标下载 Portal 释放回执，设置 portal_ack 为绝对文件路径。同步终态 audit_anchor，保持执行权限关闭，900 秒内运行以下操作。没有回执、仍有未决作业或账单不明均保留现场预留。相同回执在有效期内可幂等重试，不能据此删除任何云资源。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=release-hold
```
