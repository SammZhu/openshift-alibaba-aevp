# 积压处置、检查点巡检、双域修复与重复接管

供源码 Standalone 和 Operator 演练使用。默认使用临时测试库、回环服务与合成介质。下文所有命令从仓库根执行。[回归准备](MEDIA-RECOVERY.md#回归入口)列出虚拟环境、Git、Node、PostgreSQL 16 及 AEVP_PG_BIN。以普通用户操作，同一工作副本一次只生成一份测量报告。

## 演练限速与中断

```sh
ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000 \
  -e media_mib=16 -e media_cut=true -e media_rounds=2
```

| 参数 | 语义 |
|---|---|
| media_file_count | 默认 10000，最多 100000，每个文件 4096 字节，约 10% 另建硬链接 |
| media_mib | 每秒 1 至 512 MiB，默认 64。本机按 256 KiB 写入节奏限速。SSH 模式用 SFTP 的 -l 参数限制每次传输，作用于单条传输，不能替代网络总带宽策略 |
| media_cut | 默认 false。本机设为 true 时，每轮在首段写入 8 MiB 并落盘后强制退出传输进程。新进程先比对已写前缀，再继续。发现前缀变化即拒绝 |
| media_rounds | 默认 1，可选 1 至 5。每轮使用同一份冻结备份、新目录和新 PostgreSQL 进程。每轮重新传输、重建、复验、登录、审批并重启 |

每段最大 16 MiB。启动前确认仓库和 /tmp 具备可用空间，各按至少 5 份合成包加临时数据库、文件元数据与 inode 预留。分段和整包都须通过 SHA-256。检查 [SSH 中继前提](MEDIA-RESILIENCE.md#可选-ssh-中继)后，可在已获授权的专用节点运行下列命令。RELAY_INVENTORY 必须包含示例中的 localhost 和 relay1，主机须允许 SFTP。不要覆盖传输方法和限速参数。

```sh
ansible-playbook -i "$RELAY_INVENTORY" verify-operator-media.yml -e media_relay=relay1 \
  -e media_file_count=10000 -e media_mib=16 -e media_rounds=2
```

SSH 模式按顺序发送、取回并复核各段，当前段传输任务失败时最多额外重试两次，已完成的段无需重发。主机不可达可能直接结束流程。此模式不支持 media_cut。两种模式的进度只保留在本次临时演练内，整个 Playbook 退出后需从头执行。持久任务另用[共享卷传输入口](MEDIA-TAKEOVER.md#跨管理机持久续传)。

仅使用本次成功返回后的 artifacts/media-recovery.json。v3 报告保留[旧版字段](MEDIA-RESILIENCE.md#本地全量演练)。rtoSeconds 只测首次中断到恢复可读，rpoSeconds 是同一份备份的探针间隔。rounds 中每轮 rebuildSeconds 从旧库已隔离后开始计时，到新 Portal 两租户可读为止，包含传输和复验。minimum、median、maximum 只统计该时间。resumedBytes 为本机复用的字节数，SSH 记 0。重启另列。结果用于比较同一测试条件下的变化，不据此承诺生产恢复目标。

```sh
export MEASUREMENTS="$(pwd -P)/artifacts/media-recovery.json"
ansible-playbook -i localhost, portal.yml -e "media_measurements=$MEASUREMENTS"
```

进入「版本与介质 → 共享容量与清理」。查看各轮耗时和复用字节数。另开终端在同一工作副本执行停止命令。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

## 告警处置和检查点

按[企业网关和签名清单](MEDIA-ASSURANCE.md#网关与接收端)配置租户。先完成[异地归档及独立批准](MEDIA-RESILIENCE.md#异地检查点保全与丢失恢复)，再按[样例](../backend/media-assurance.example.yml)配置。启动企业模式将向配置的网关实际投递。无现场授权时仅运行上面的隔离回归。

- backlog 可选，三个字段同时设置。ageSeconds 范围 60 至 604800，pending 范围 1 至 100000，attempts 范围 2 至 100。样例采用 3600 秒、100 条和 10 次。不配置时仍按一小时或 100 条预警，沿用原有持续重试。
- 总积压或最老事件达到阈值时产生 Backlog 事件。排除积压通知自身及其恢复事件。队首达到尝试上限或原目标与配置不符时报告阻塞。状态变化才入队，恢复进入 Recovery。网关完全失联时消息仍在同一发件箱内，可由[独立观察机](MEDIA-TAKEOVER.md#独立监控)发现。
- 队首暂停后检查目标、订阅、CA、令牌、接收方去重及原事件是否已消费。目标变化时先恢复原配置。复核员点击「复核并重试」，确认后仅开启当前队首的下一轮有限重试。沿用原幂等键和限速，记录复核身份、事件、订阅与累计次数。不得清空未确认消息或手工伪造回执。按状态刷新，先处理阻塞订阅。
- 配置 checkpoint 后，维护副本约每 30 秒巡检主目录的全部记录，配置 offsite 时逐条核对两个目录。historyDigest 为独立复核方留存的最新归档 sha256，每次签发后同步更新配置。启用检查点后，未巡检、超过 120 秒未更新、序号或历史不符均暂停外部清单回收。状态变更通过 Checkpoint 和 Recovery 主题投递。巡检线程停机时由 Portal 显示过期，需独立监控进程存活。
- 区分主目录故障、异地副本异常和独立摘要不符。保持回收关闭，使用 media-witness.yml 的 inspect 核对独立证据，必要时恢复到新目录，再更新配置、重启并等待健康巡检。诊断或恢复通知本身不会批准回收。

## 双域差异和修复审批

按[双域实物对账](MEDIA-RESILIENCE.md#双域实物对账)生成新报告。v2 的 differences 按 public 和 apsara 分类。missing、corrupt 为对象摘要，extra 为额外摘要，非摘要文件名用 name: 加原始名称字节的 SHA-256 表示，避免展示路径。Portal 每类最多显示 5 个标识，完整差异在受控报告中。

只修复已通过签名检查的交接目录，交接签名损坏时重新办理交接。另备来自同一签名清单、完整且可独立验证的两域备用副本。四个输入目录须彼此独立。公有云只能使用公有云备用对象，Apsara 同理。保留原件，修复后按[切换与故障处理](MEDIA-TAKEOVER.md#切换与故障处理)单独申请。

1. 在执行端按[交接前准备](MEDIA-RECOVERY.md#交接前准备)导出 AEVP_PAYLOAD_REPORT、AEVP_MEDIA_INDEX、AEVP_READINESS_TRUST。将下例保存到私有文件，REMEDY 指向该文件。替换全部示例路径。输入目录只读，输出父目录归运行用户且禁止他人写入。request、approval 和目标目录均须尚不存在，父目录须已存在，并为两套完整副本预留空间。
2. 审批公钥使用专用 Ed25519 PEM，与载荷和交接签名密钥分开，执行端预先固定公钥。私钥只在独立复核机可读，权限 0600。不要放入变量文件、Portal 或交付包。

```yaml
media_tenant: north
public_replica: /srv/aevp/old/public
apsara_replica: /srv/aevp/old/apsara
public_donor: /mnt/validated/public
apsara_donor: /mnt/validated/apsara
handoff_trust: /srv/aevp/trust/handoff.pem
remedy_trust: /srv/aevp/trust/reviewer.pem
remedy_request: /srv/aevp/review/request.json
remedy_approval: /srv/aevp/review/approval.json
remedy_destination: /srv/aevp/new/revision-43
```

```sh
ansible-playbook -i localhost, media-remedy.yml -e "@$REMEDY" -e remedy_action=plan
```

通过独立渠道提交请求、变量清单和预期摘要。复核方比对租户、签名清单指纹、路径范围、缺失、损坏和额外对象。APPROVED_PLAN 为独立核准的计划摘要，不能直接取未复核的申请值。复核端保持相同的路径约定，复制 request.json 时保持 0600 权限。REVIEW_KEY 仅指向复核机上的私钥。

```sh
ansible-playbook -i localhost, media-remedy.yml -e "@$REMEDY" -e remedy_action=approve \
  -e "approved_plan=$APPROVED_PLAN" -e "remedy_signer=$REVIEW_KEY"
```

将 approval.json 以 0600 权限交给执行机。批准有效期 30 分钟，原载荷报告亦须有效。执行端重新对账，复制有效对象，按本域备用图补齐缺失及损坏项，排除额外项。发布前再次核对差异和签名，发布后独立对账。

```sh
ansible-playbook -i localhost, media-remedy.yml -e "@$REMEDY" -e remedy_action=apply
```

仅在命令成功且目标下 verified.json 一致时考虑使用 verified/public 和 verified/apsara。将租户的 reconciliation 配置指向新的报告。失败或结果不明时保留现场，不复用旧目标或旧批准。对已发布目录运行独立对账核实状态。新一轮使用新路径、申请和审批。

## 清理申请或审批返回 409

在「版本与介质 → 共享容量与清理」刷新预览。核对当前摘要、申请人、活动任务和集群引用。文件必须仅有一个硬链接。备份或其他工具增加链接后，即便摘要相同，原审批也可能失效。先查明共享来源，不要删链接、修改权限或自动重试。由申请人撤回失效申请，确认候选重新符合条件后按新预览发起，并由另一身份复核。审批通过后仍须等待宽限期和执行前校验。

回归使用系统临时目录中的独立介质，模拟新增硬链接并断言审批被拒、原文件保留。工作目录和临时目录均应避免并发创建硬链接的备份或同步操作。
