# 现场复算、作业交接与授权续签

无现场环境时只运行[离线回归](CLOSURE.md#离线回归)。verify-deployment.yml 用锁定源码检查 18 组任务、两套现场参数、并发争用与续签。所有结果保持 NOT_TESTED。下列操作供隔离试点准备，不能启动安装。只有[创建模板](CLOSURE.md#专用工作流)会向控制器写配置。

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
    "available":{"ecs":20,"cpu":120,"GiB":500,"diskGiB":5000,"lb":5,"snapshot":5},
    "catalog":{"ecs.g7.xlarge":{"cpu":4,"GiB":16,"hourlyFen":50}},
    "rates":{"diskGiB":1,"lb":30,"snapshot":20,"other":50},"budgetFen":9000000
  }
}
```

- workers 包含全部现场区名，按冻结顺序检查前 N 区的 Worker 副本。available 为已扣外部占用、尚未扣本账本预留的额度，reserved 含已用及保留网段。budgetFen 为同口径的月度剩余额度，单位分。禁止将不同账号、区域、账期或重复扣减的库存混用。
- catalog 列出所有实际机型的核数、GiB 和每台每小时分价。按控制面、Worker、启用的镜像机与跳板机计算。公有云空镜像规格采用全新部署规格。只覆盖新装，快照恢复或动态换型须停下重评。磁盘按每主机系统盘、镜像数据盘、三份安装盘和可选 20 GiB 测试盘保守估计。为两台负载均衡、一份基准快照及可选测试快照计费。rates 前三项为每单位小时分价，other 为经审核的 NAS、网络、OSS 等附加小时成本合计。缺项、未知价格、特殊折扣或无法确定上限时先停下核对。月费按 720 小时估算，实际收费以独立账单为准。
- 运行 price，逐项核对需求、原估算、月费、差额及版本。复核人把 capacity 摘要写入 approved_capacity（带引号），仅在审批机上将 site_key 设为审批私钥，运行 approve-capacity。执行机只接收签名文件，运行 reserve。共享额度和网段在预留事务中最终判定。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=price
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=approve-capacity
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=reserve
```

同一目标重放相同预留不会重复扣减。过期只阻止新操作，未决占用继续计入。新事件或更高库存版本下须重新签批。代理及模板写入会复核有效预留。Portal 显示代理签名时的现场复算与差额，原演练预算与现场共享账本分开。再按[接入指南](CLOSURE.md#专用工作流)完成 AAP 配置或 Local 检查。

## 隔离作业交接

仅用于本机离线演练。不要运行客户 Playbook。按目标独立提供 state_key，内容为 32 字节随机密钥的单行 Base64，文件属操作账号，0600。加密密钥、runner 私钥、账本和原始现场材料分开备份。丢失或怀疑回滚时停止并人工对账。先执行 recover 查看 nextNode 和 aligned。仅在阶段一致、没有未决作业且独立核实上游审批后，在 FIELD_VARS 填 job_node 和 job_workspace，后者为每次新建的空白 0700 绝对目录。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=recover
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=restore-job
```

restore-job 重建 ansible/inventory.yml、group_vars/all.yml 与 state.yml，保留专有云阶段变量。核对集群与节点，在隔离演练中只写合成状态。可传递的键限 cluster_id、infra_env_id、ecs_image_id、ros_stack_id、mirror_stack_id、cluster_stack_id、worker_sg、mirror_node_ram_role、jump_host_ip、mirror_private_ip。只接受标识或地址字符串。禁止传递凭据、路径、模板或任意变量。未覆盖的上游状态会阻断交接。用 runner 私钥作为 site_key，保持同一工作目录和节点，确认该作业成功后才执行下条命令。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=checkpoint
```

按顺序核对下一作业。跨阶段须先登记对应进度并更新预留。回执中的检查点是离线作业记录，不能单独作为阶段成功证明。真实 EE 文件装载、远端审批人、状态全集与跨主机存储仍需实机验收。

## 续签和异常恢复

1. 原 reviewer 在旧窗口内按[签署事件](SITE.md)操作，将 EVENT 设为 Renewed，COUNT 保持原值，PREVIOUS 指向当前最新事件，EVIDENCE 记录授权依据。须在原截止前完成导入。新期限从签署起一小时，须晚于旧期限。同步当前摘要和完整链，保留原 freeze_file。凭据租约单独续期。
2. 镜像报告临近到期时按[冻结准备](PILOT.md#冻结和复核)重新验证全部介质并签署新 payload_report。仅已续签或故障重授权的链允许换入内容完全相同的更新报告。重新 inspect、核对预留及当前作业。进度为零时更新发现和任务单。仅连续 Renewed 可在原目录用最新授权完成在途节点，旧授权不可提交。已执行的作业不得从头启动。check-flow 与 observe-flow 使用原冻结图和原观察标识。
3. 中断或结果不明先停调度并保留预留。依照[中断与恢复](SITE.md#中断与恢复)登记 Unknown 或 Failed。核对远端作业、账单和资源，确认原执行器已隔离，完成 Reconciled 后保持进度重新 Authorized。若已有未决租约，先在有效窗口用 recover 查看 retryEvidence。只有确认该作业未产生副作用、允许重做时，审批人才能在故障重授权中将该值作为 EVIDENCE。重新复算和签批，在新工作目录接管相同节点。无法判断、检查点不匹配、过期未续签时均禁止直接重做。旧工作目录不能提交检查点。
4. 仅在 Completed、Abandoned 或 Revoked，核对现场清理和[用量双签](DISPATCH.md)后，才将 release_file 指向本终态的双签零占用原件。同步最新事件摘要，900 秒内执行下条命令。现场预留与 Portal 用量账本分别释放，不能据此删除任何云资源。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=release-hold
```
