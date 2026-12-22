# ACM 依赖核对、消费确认与恢复测量

本页用于源码 Standalone 与 Operator 演练。以下回归仅用回环 HTTPS 服务、私有 PostgreSQL 和临时文件。后面的接入命令需要管理员授权的 Hub、独立检查点和企业网关。普通文件导入及目录投递继续使用[离线指南](MEDIA-CONTINUITY.md)。Lite 容器没有自动接入企业服务。

## 先测量

从仓库根目录按[恢复指南](MEDIA-RECOVERY.md#回归入口)准备虚拟环境、Git、Node、PostgreSQL 16 和 AEVP_PG_BIN。使用普通用户。默认创建 10,000 个真实文件，可设 10,000 至 100,000。每项 4096 字节，另有约 10% 的硬链接，预留文件系统元数据及临时库空间。同一源码目录只运行一次测量，防止覆盖报告。

```sh
ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000
```

- `artifacts/media-benchmark.json` 是 SQL 样本与多进程计数。另一个文件 `artifacts/media-recovery.json` 记录实际文件写入、按 inode 去重的扫描、逐文件 SHA-256 校验及双租户接管测量。只采用本次任务成功后的报告。CI 将两者保存在 media-inventory-benchmark 制品中。
- rtoSeconds 从写完最后一个停机探针开始，包含停库、隔离重建、双租户恢复、身份和介质核验，直到两个租户通过首轮认证读取。后续 Git 审批及二次重启也须通过才输出报告。
- rpoSeconds 为最后一组已恢复探针至模拟中断的时间差。备份后另写两条探针并确认未被恢复，lostCanaries 为 2。两个时间都使用同机单调时钟。v2 报告已包含全量合成文件树恢复和独立 Ready PVC 样本，默认在本机传输。详见[分段测量和 SSH 中继](MEDIA-RESILIENCE.md)。生产 DNS 与真实流量切换另行验证。

只查看报告时执行下面的命令。打开「版本与介质 → 共享容量与清理 → 离线接管演练」。报告是演练数据，不参与审批。

```sh
export MEASUREMENTS="$(pwd -P)/artifacts/media-recovery.json"
ansible-playbook -i localhost, portal.yml -e "media_measurements=$MEASUREMENTS"
```

切换启动方式前，从同一工程根目录另开终端停止实例并等待退出。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

## 准备双域绑定

将 [配置样例](../backend/media-assurance.example.yml) 复制到私有目录，ASSURANCE 指向修改后的绝对路径。采集端、独立复核端与 Portal 分别使用本机路径，三方对齐租户、集群范围、UID、架构和公钥。每个集群都需配置当前维护与回滚的[签名载荷报告及文件索引](MEDIA-SYNC.md)，样例使用两组双域报告。按发布版本与架构准备相同的[受信工具目录](RELEASES.md)。报告有效期一小时，过期须重新生成。缺少回滚证据时暂停签发。所有输入使用绝对物理路径，禁止组或其他用户写入。私钥和 token 文件由各自操作用户持有，权限 0600。

仅采集机加载 [Hub 连接样例](../backend/acm-reader.example.yml) 对应的 READER 文件。授权只需在 `cluster.open-cluster-management.io` 组针对指定 resourceNames 的 managedclusters 执行 get。使用 Hub API HTTPS 根地址、受信 CA 和短期令牌文件。只访问 `/apis/cluster.open-cluster-management.io/v1/managedclusters/<名称>`，不列举整个平台、不读取 Secret、不修改集群。

使用 [ManagedCluster v1](https://github.com/open-cluster-management-io/api/blob/main/cluster/v1/types.go) 的 UID、hubAcceptsClient、Joined 和 Available 条件。当前 OCP 版本取自 [version.openshift.io 集群声明](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.12/html/clusters/cluster_mce_overview)。下列字段是 AEVP 约定，由可信管理员预置，须限制写权限。

| 位置 | 字段和内容 |
|---|---|
| labels | `aevp.sammzhu.github.io/tenant` 为 north 或 south，`aevp.sammzhu.github.io/domain` 为 public 或 apsara，`aevp.sammzhu.github.io/arch` 为 amd64 或 arm64 |
| annotations | `aevp.sammzhu.github.io/maintenance-release` 和 `aevp.sammzhu.github.io/rollback-release` 分别为已核实的两组 sha256: 摘要 |

回滚版本由管理员绑定，无法从当前集群版本推断历史。生产者、复核者和接收端按签名图重算文件集合，包含载荷、配套镜像、Apsara 来源证明和版本匹配的 oc、安装器归档。集合完整性以受信索引为准，不能证明文件此刻仍在卷上。

## 采集与独立审批

在采集端预建 feed.path 的私有父目录。SIGNER 指向采集方 Ed25519 PEM 私钥，REVISION 为该租户递增的正整数。每次执行读取一次，重复采集可由 AAP 定时调度。Portal 不需要 Hub 访问令牌。

```sh
ansible-playbook -i localhost, media-dependencies.yml -e "@$ASSURANCE" -e "@$READER" \
  -e media_tenant=north -e "cluster_signer=$SIGNER" -e "cluster_revision=$REVISION"
```

通过受控渠道把候选清单与报告、索引传给复核方。复核方确认租户、来源和序号，APPROVED 为独立批准的候选文件 SHA-256，禁止从待恢复的旧库推导。WITNESS 指向另一把 Ed25519 PEM 私钥，禁止复用采集方密钥。checkpoint.directory 使用该租户独占的 0700 目录。首次登记需独立确认最新序号，以后只追加。保留目录中的全部记录。

```sh
ansible-playbook -i localhost, media-checkpoint.yml -e "@$ASSURANCE" -e media_tenant=north \
  -e "checkpoint_signer=$WITNESS" -e "cluster_revision=$REVISION" -e "approved_sha256=$APPROVED"
```

将独立检查点和已批准清单分别发布到接收端。检查点须使用独立故障域，Portal 只读挂载且映射到运行用户，保留私有文件权限。最新签名记录必须与清单的租户、序号和正文摘要一致。更新期间若文件不一致则暂停清理。不得将检查点目录随 PostgreSQL 一起回滚。若两者同时回退，系统无法独立发现。目录缺失、记录损坏或序号不明时停用回收，从复核方恢复最新可信记录。禁止重新初始化空目录绕过历史。

## 网关与接收端

[异地检查点与告警隔离](MEDIA-RESILIENCE.md)说明可选 offsite、reconciliation、perSecond 设置、只读对账和故障处置。

按[共享池指南](MEDIA-POOL.md#配置和启动)设置 POOL，初次接入保持 cleanup 为 false。网关与目录订阅二选一。配置 gateway.origin 为 HTTPS 根地址，ca 指向独立 CA，token 指向短期令牌文件。接收端使用与采集方相同的版本目录，不配置任何私钥。启动后会自动投递新事件，须预先确认网关授权。无可用网关时可同时移除 gateway、retentionDays、perSecond 和 backlog，按目录示例设置 spool。

```sh
ansible-playbook -i localhost, portal.yml -e "media_pool=$POOL" -e "@$ASSURANCE"
```

另可配置[独立观察机](MEDIA-TAKEOVER.md#独立监控)，在主服务或网关不可用时保留告警和恢复事件。

Portal 显示检查点、投递、待重试及已确认数。异常时核对独立来源、网关身份与订阅，勿清空队列。

- 每次请求重新读凭据，以 HTTPS POST 发送到固定路径 `/v1/media-events`。JSON 包含 format、tenant、subscription、id、kind、detail、created。Idempotency-Key 是规范化事件 JSON 的 SHA-256，消费方须持久化去重。仅 HTTP 200、application/json 且返回下列精确结构才视为已消费。event 必须原样回传该键，租户与订阅必须一致。

```json
{"status":"Consumed","tenant":"north","subscription":"oncall","event":"<Idempotency-Key>"}
```

- 失败和回执丢失会重试。配置 backlog 后会按上限暂停，处置和历史巡检见[操作说明](MEDIA-OPERATIONS.md)。更换目标不会把历史队列转发给新地址，先排空旧目标。同名订阅顺序投递，接收方须容忍重复。已确认表示网关履行约定，不保证最终用户已阅读。
- retentionDays 可选，范围 1 到 3650 天，不配置时不自动清理。仅清理所有订阅均已由网关确认且全部超过保留期的事件和发件箱记录，每次最多 200 条，保留各类型最后一条。未确认、未订阅、目录模式及独立审计归档均不清理。Portal 计数为现存记录。
