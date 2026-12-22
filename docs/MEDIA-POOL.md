# 共享容量、回收和库存恢复

适用于源码 Portal 的 north、south 两个隔离演练库。两库共用同一个 PostgreSQL 实例和 artifacts/web/media。Standalone 与 Operator 演练都可查看和审批，重建入口限源码 Operator。专用 Job、远端仓库、Lite 容器和客户卷不在此回收范围。实机状态为 NOT_TESTED。

## 先验证

按[项目控制台](OPERATIONS.md#项目控制台)准备虚拟环境、普通用户和 PostgreSQL 16，设置 AEVP_PG_BIN。浏览器回归需 Chrome。按 [Operator 共享介质演练](OPERATOR-MEDIA.md)预备临时 API Server 资产。以下各行从工程根目录执行。回归使用独立临时库，只有测试生成的缓存会被删除。

```sh
ansible-playbook -i localhost, verify-operator-media.yml
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```

预期两个租户竞争最后一份峰值时仅一个获批。回归模拟活动租约、引用新增、硬链接、审批撤销、策略变化、库存行丢失、字节损坏和链接丢失。重建任务应报告 Relinked 为 1，Failed 和 Busy 为 0。浏览器检查申请、跨角色审批、宽限期和撤回。

## 配置和启动

先停止同一工作区的旧服务，等待退出。只查看共享池时可直接试用[只读示例](../backend/media-pool.example.json)。

```sh
export POOL="$(pwd -P)/backend/media-pool.example.json"
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e "media_pool=$POOL"
```

在另一终端使用同一虚拟环境和工程根目录停止前台服务。以下启动命令互为其他用法，每次切换前均须停服。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

实际演练将示例复制到管理员私有目录，POOL 改为该文件的绝对物理路径。文件禁止链接及组或其他人写入。由同一管理员控制卷、连接和策略，禁止外部并行写入、原地换文件或多个 Portal 使用不同配置。所有启动和重建命令持续传入同一 media_pool。未配置时只保留原批次限制和本租户统计，无共享配额，回收关闭。配置无法读取时拒绝新批次和回收，先修复存储。

- capacity 为共享池字节上限，reserve 为文件系统安全余量，tenants 中 quota 为各租户上限。示例为 400 GiB、40 GiB、各 250 GiB。按实际磁盘调整，剩余空间小于余量时新增额度为零。共享上限允许小于配额总和。原批次的 capacity 和 reserve 同时生效。
- warning、critical 是百分比，须满足 0 < warning < critical ≤ 100。retentionSeconds 至少 3600，graceSeconds 至少 60。示例保留 30 天，批准后等待 24 小时。
- 每个租户的 maintenance、rollback、audit 分别列出在用集群维护、回滚及审计所需的全部文件摘要，用 64 位小写十六进制，不带前缀。须包含依赖层和工具。本服务自动纳入成功批次的当前和上一版文件图，以及成功安装记录的冻结引用。外部集群可配置[签名清单自动导入](MEDIA-CONTINUITY.md)。已接入外部清单须同时通过[独立检查点核对](MEDIA-ASSURANCE.md)才允许清理。未接入的集群或旧批次缺少记录时仍由管理员补全。任何一项不确定都保持 cleanup 为 false。独立审计库不参与回收。

批量入库先按[批次指南](MEDIA-BATCH.md)准备信任根、报告、索引和变量，新建输出文件。在已设置该页环境变量的终端执行以下两条命令。首条与启动时必须使用相同策略，指纹会随策略变化。south 使用独立变量文件和 media_batch_south。启用共享池后禁止同时使用单文件 media_policy 或 media_inventory=import，新增内容走批次审批。

```sh
ansible-playbook -i localhost, media-batch.yml -e "@$BATCH_VARS" -e "media_pool=$POOL"
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e "media_pool=$POOL" -e "media_batch_north=$BATCH_FILE"
```

## 读数和处置

进入「版本与介质 → 共享容量与清理」，点击「刷新水位」。启用共享池后每个租户默认启动两个本地后台线程，启动命令可追加 `-e media_replicas=2`，范围 1–4。副本通过数据库会话锁竞争，容量快照最多复用 45 秒。审批、还原和回收重新读取实际目录。按小时增量展示近 24 个小时内有记录的时段，页面列出最近八条水位变化、回收及恢复事件。查看[双域副本与管理库恢复](MEDIA-RECOVERY.md)了解回执。仅展示共享汇总与本租户明细。命中率为成功复用次数除以复用及新发布次数之和，零样本单列。节省传输为复用字节累计。重启保留计数，巡检、失败、OCI 清单、独立外部 Worker 及升级前的历史访问不计入。

- 按普通文件长度计费，本租户相同设备与 inode 只算一次，优先归入 sha256。staging、partial、archives、restored 及其他文件都占额度。输入分卷在池外时只影响所在磁盘余量。稀疏文件、压缩、快照及跨租户硬链接可能导致统计与物理占用不同。
- 可新增量受本租户剩余额度、共享池余量和实际磁盘余量共同限制。活动预留和已写入字节同时记账，任务结束后释放预留。水位取租户用量含预留占配额、池用量含预留占扣除安全余量后容量的较大值。可新增量归零也显示危险。预警写入租户事件并在页面提示，暂未推送外部服务，审批按实际峰值和硬额度执行。
- 先核查暂存、断点及排队预留。等待活动任务结束或由申请人取消，复查余量。高水位不会触发自动删除。不要手动清空暂存、冻结引用或还原目录。

## 单项回收

1. 先做卷快照及数据库备份。确认依赖名单完整，隔离其他写入者，仅在专用演练卷把私有策略的 cleanup 改为 true，停服后按同一入口重新启动。核对预览的数量、字节、最久未用的一项摘要及最后使用时间。启用策略不会自动执行。
2. 工程师申请一项，另一身份的复核员审批或驳回。门户只提交预览指纹或申请 ID。申请 24 小时有效。批准后从批准时间开始等待，宽限期内文件保持原位，申请人可撤回。使用可信实名身份才能证明人员独立，本地演练令牌只验证角色分离。
3. 宽限结束后刷新，原申请人须在随后 24 小时内再次确认永久回收。确认后仅提交后台校验，页面显示领取次数和字节进度。等待或校验中可撤回。执行者中断后从头重验，不沿用旧摘要状态。若进入最终提交后失联，接管者只标记库存待复核并记录文件是否缺失，不会再次删除。复核期间新出现的冻结引用、在途执行、未释放现场任务、排队及活动批次、租约、当前配置批次、维护清单、硬链接或文件变化均阻断。撤回旧申请，查明原因后再预览。申请只允许删除一个能证明由本服务发布的普通文件。数据库保留审批和统计，页面显示最近六条并优先显示活动申请。
4. 完成后复核占用及任务状态，关闭 cleanup。回收不可撤销。不会删除还原目录、分卷、未知文件、OCI、OSS 或 S3。恢复已回收内容须重新批准入库。

## 故障恢复

先停服，保全卷和数据库，确认挂载、权限和租户正确。禁止在挂载消失时对空目录执行对账。以下选定 north，替换租户可演练另一库。启动时先执行恢复任务，成功后才启动 Portal。可按需追加同一套批次参数。

```sh
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e "media_pool=$POOL" -e media_tenant=north -e media_inventory=rebuild
```

重建只从本租户成功任务目录重新计算 SHA-256，为库存中缺失的内容链接补链，然后对照登记和磁盘逐项重验。文件还在而对象行丢失时可重新登记，不授予外来文件删除权。只需对账时使用 media_inventory=audit，也会更新数据库。损坏文件不会被覆盖。出现 Failed 或 Busy 时先排查损坏或未结束的租约，恢复可信卷副本或通过审批批次补齐缺件，重新运行。若回收时数据库提交中断，可能只完成文件删除，须先撤回旧申请、对账再恢复。重建无法推断丢失的审批、引用、签名或批次记录。完整数据库丢失时先从独立备份核对并恢复，未确认前禁止回收。
