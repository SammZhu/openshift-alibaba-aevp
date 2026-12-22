# 独立监控、持久续传与修复副本切换

适用于源码 Standalone 和 Operator。三个入口独立启用，默认关闭。Lite 快速启动方式不变。所有命令从仓库根目录以普通用户运行。没有授权环境时只运行第一节。

## 离线回归

按[回归前提](MEDIA-RECOVERY.md#回归入口)准备虚拟环境、本机工具和临时库。一次只运行一组测量。

```sh
ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000 -e media_mib=16 -e media_cut=true -e media_rounds=2
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```

回环 HTTPS 拒绝错误回执后重用事件键。不同进程模拟两台管理机，检查租约、旧进程拒写、前缀损坏和尾部撕裂。签名副本演练用合成文件，验证重建后启用、拒绝旧批准和失败回退。多轮计时仍使用[临时传输演练](MEDIA-OPERATIONS.md#演练限速与中断)，不计入持久卷接管或真实应用恢复耗时。

## 独立监控

在不同故障域运行观察机。以下各节均用专用绝对物理路径，禁止链接、空格、共享写权限和多用途目录。预建归运行用户的 0700 目录。跨机同一 UID，校准时钟。服务只写心跳，观察机只读挂载心跳、独占可写通知目录，Portal 只读挂载观察结果。通知目录不可随数据库回滚。

在[服务配置](../backend/media-assurance.example.yml)相应租户内添加 heartbeat 和 watch，其值分别对应观察机所见的两个目录。可选 transfer 指向下节单个任务目录，route 指向切换目录。沿用[接收端配置](MEDIA-ASSURANCE.md#网关与接收端)的 POOL 和 ASSURANCE，生产订阅会真实投递。只演练心跳时可仅保留 media_continuity.north 下的 heartbeat 和 watch，并使用隔离的池配置。

```sh
ansible-playbook -i localhost, portal.yml -e "media_pool=$POOL" -e "@$ASSURANCE"
```

在服务端需要停止 Portal 时，从同一工作目录另开终端运行。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

将下例保存到 WATCH 指向的私有变量文件。按需移除注释并替换为经授权的备用 HTTPS 服务，其地址、令牌和故障域须独立于主网关。令牌是 0600 文件。观察机无需访问业务库。按[观察机调度](PILOT-READINESS.md#独立观察机调度)部署用户定时器或由外部调度器定期执行一次，禁止重叠，另监控失联和挂载超时。

```yaml
media_tenant: north
heartbeat: /srv/heartbeat
watch_directory: /srv/observer
# watch_gateway:
#   origin: https://backup-alerts.example.invalid
#   ca: /srv/observer-secrets/ca.pem
#   token: /srv/observer-secrets/token
```

```sh
ansible-playbook -i localhost, media-watch.yml -e "@$WATCH"
```

心跳约 30 秒更新。超 120 秒、缺失、未来时间、错租户、格式异常及采样到的积压、检查点、清单、水位问题都会令检查失败。状态变化才写入 租户-序号.event，恢复写 Recovery。默认投递到独立本地目录，sent 表示已写入。HTTPS 模式每次按序最多发 8 条，第一条失败即留待重试。有欠账时检查也失败。遵循[消费回执](MEDIA-ASSURANCE.md#网关与接收端)，订阅 watch，kind 为 Incident 或 Recovery，detail 为故障代码数组。接收方按 Idempotency-Key 持久去重。按[独立通知保留](PILOT-READINESS.md#独立通知保留)预览和复核。不要手工删除游标和事件或直接切换目标，先排空并归档，再为新目标使用独立目录。

在「版本与介质 → 共享容量与清理 → 介质接管」刷新查看本租户摘要。观察记录超过 120 秒即不可用。Portal 停机时依靠外部调度结果和通知目录。此监控只能反映采样状态，不能证明空闲网关可达。

## 跨管理机持久续传

用于已获批准、冻结的单个文件。先从可信清单独立取得字节数和 SHA-256。两台控制机以相同路径挂载只读源和独立可写目标，确认目标有足够容量并支持跨节点目录 flock、fsync 和同目录原子重命名。不支持这些语义时停用接管。不要把 SSH 临时中继、对象存储桶或不可靠的网络挂载当作此共享卷。

将下例保存到 TRANSFER 指向的文件。替换示例大小和摘要。transfer_id 和主机标识用 1 至 48 位小写字母、数字及连字符，首位为字母或数字。每台主机固定唯一标识，限制执行用户。先按[跨节点共享卷预检](PILOT-READINESS.md#跨节点共享卷预检)生成 SHARE，独立签发并验证 SIGNED_SHARE，设置 PEER_TRUST。仅单机且从未启用共享模式的任务可同时省略 share_receipt 和 share_trust，切换主机时必须提供新鲜回执。

```yaml
media_tenant: north
transfer_id: pilot
transfer_root: /srv/transfers
transfer_source: /mnt/frozen/pack.tar
transfer_bytes: 2147483648
transfer_sha256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
transfer_chunks: 128
media_mib: 64
```

```sh
ansible-playbook -i localhost, media-transfer.yml -e "@$TRANSFER" -e transfer_host=manager-a -e "share_receipt=$SIGNED_SHARE" -e "share_trust=$PEER_TRUST"
```

每段最多 8 MiB，每次 1 至 1024 段，默认 128 段。每秒 1 至 512 MiB，默认 64。查看 /srv/transfers/north-pilot 的进度摘要，Paused 说明本批已落盘，继续同一命令直至 Complete。仅 Complete 时可使用 pack。不要公开 progress，其中含写入令牌的摘要。运行中每段续租 120 秒。暂停后换机或进程异常退出时，先核对现场写入者，确认暂停或租约已过期，从 Portal 取得当前任期 EPOCH，在第二台管理机运行。原机崩溃后重入也需同样指定任期。

```sh
ansible-playbook -i localhost, media-transfer.yml -e "@$TRANSFER" -e transfer_host=manager-b -e "transfer_epoch=$EPOCH" -e "share_receipt=$SIGNED_SHARE" -e "share_trust=$PEER_TRUST"
```

仍在持锁或租约有效时拒绝接管。每次接管复读已确认前缀，成本与已传字节数成正比。断电残尾重新写入。摘要不符时隔离现场，重新取得可信源和新任务 ID。禁止编辑进度或手工改名。最终校验只证明与冻结摘要一致，介质入库仍需验签。

## 切换与故障处理

先按[修复审批](MEDIA-OPERATIONS.md#双域差异和修复审批)生成 verified 和 verified.json。执行端保留 AEVP_PAYLOAD_REPORT、AEVP_MEDIA_INDEX、AEVP_READINESS_TRUST。以下 SWITCH 指向单独的变量文件。第一次必须给出两份健康的同库存回退副本，例如已核验的备用副本。以后回退对须等于当前路由。禁止使用损坏的原件。四个副本物理隔离，所有目录和验签材料执行期间保持不可变。为完整双域重建另留空间。预建专用路由目录和申请、批准、复验输出的父目录，后三个输出路径必须是新的。

```yaml
media_tenant: north
media_route: /srv/routes/north
handoff_trust: /srv/trust/handoff.pem
switch_trust: /srv/trust/reviewer.pem
fallback_public: /srv/backup/public
fallback_apsara: /srv/backup/apsara
remedy_destination: /srv/healed
switch_request: /srv/review/switch-1.json
switch_approval: /srv/review/approval-1.json
switch_probe: /srv/trial/tree-1
```

执行端生成申请。复核员在独立主机核实路径、库存、代次及申请摘要，使用独立 Ed25519 私钥 REVIEW_KEY，禁止使用交接或报告密钥。通过受控渠道传递申请与批准，路径保持一致。DIGEST 为独立确认的本次申请 digest。单步 switch 需在批准后 30 分钟内完成复验。大包改按[分阶段续签与审计](PILOT-READINESS.md#大包审批续签与审计)执行，先实测耗时。

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=plan
```

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=approve -e "approved_plan=$DIGEST" -e "switch_signer=$REVIEW_KEY"
```

执行端先暂停新消费并排空已获取旧路径的任务。切换阶段进入 Testing，拒绝新的路由读取。调用管理机实际重建入口，在新路径重建两域并复核硬链接、目录、权限、文件图、整包对象和回退副本，成功后原子更新为 Active。显式设置 ROUTE 和 HANDOFF_TRUST 为以上目录及交接公钥，再用路由验证。verify 或 rebuild 选用 media_route 时禁止手填两个副本路径。

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=switch -e "approved_plan=$DIGEST"
ansible-playbook -i localhost, media-handoff.yml -e handoff_action=verify -e media_tenant=north -e "media_route=$ROUTE" -e "handoff_trust=$HANDOFF_TRUST"
```

复验失败自动核验并恢复回退对，显示 Reverted，命令仍报失败。若中途断电停在 Testing，先隔离执行器，再在执行端使用 recover。若已 Active 但下游复验异常，使用 rollback。二者只允许恢复同一代预定回退对，值班员须核对原申请摘要，使用原配置，保留证据。停在 Testing 时执行以下命令。

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=recover -e "approved_plan=$DIGEST"
```

仅在 Active 状态且确定要撤回时执行以下命令。

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=rollback -e "approved_plan=$DIGEST"
```

回退副本异常时停止消费，保留路由和现场，不删除或还原旧状态文件。排障后重新验证路由再恢复消费。新一轮重新申请。批准约束启用新副本，恢复旧副本允许批准过期后进行。路由只影响使用 media_route 的交接消费者，静态路径不会自动迁移。现场仍需另验真实 OpenShift 安装、应用读写、DNS、流量和生产存储故障切换。
