# 网关隔离、异地保全、双域对账与全量接管演练

适用于源码 Standalone 和 Operator 演练。默认只访问本机。使用 SSH 中继或挂载异地卷前，另行确认目标和权限。以下示例从仓库根目录执行，先按[回归入口](MEDIA-RECOVERY.md#回归入口)准备 Python 虚拟环境、Ansible、Git、Node 和 PostgreSQL 16 工具，设置 AEVP_PG_BIN。使用普通用户，避免同时在同一工作副本生成两份报告。

[积压治理、检查点巡检与修复审批](MEDIA-OPERATIONS.md)介绍可选重试上限、双域新副本复验、分段限速、续传和多轮测量。v3 将首轮中断测量与每轮重建统计分开。

## 本地全量演练

```sh
ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000
```

默认 10,000 个 4 KiB 文件和 1,000 个硬链接，可设 10,000 至 100,000 个文件。源树、出站包、分段、接收包、恢复树及 SSH 返回分段均需空间。建议在工作目录和 /tmp 各预留至少五份合成包容量以及足够的 inode，并另计临时数据库。先打包，再停库。接收端重建全部文件及硬链接，逐文件复验内容和去重容量。临时树在演练后清除，原有客户介质不参与。仅在命令成功后采用本次 artifacts/media-recovery.json。

| 报告字段 | 测量边界 |
|---|---|
| transferSeconds | 本机复制或 SSH 往返，包含 Ansible 调度和接收侧命令启动 |
| restoreSeconds、rehashSeconds | 全量解包、内容比对与硬链接重建，随后独立遍历、散列并发布临时树 |
| switchSeconds | 新 Portal 开始创建到两租户首次通过认证读取，包含会话和 Git、PVC 状态核对 |
| restartSeconds | 完成一次 Git 审批后关闭、重启、拒绝旧会话，到两租户恢复读取 |
| rtoSeconds | 模拟中断探针至首次恢复可读，含停库、双库及 Git 恢复、全量文件传输重建和首次切换，重启另计 |
| rpoSeconds | 两个租户完成备份前探针到模拟中断的时间差，验证备份后两条探针均未恢复 |

以上各段不宜相加推算总时间。RTO、RPO 为目标，报告值用于对照。仅测试合成文件树和 Ready PVC 样本，未模拟生产 DNS、真实云卷同步或停电后的持久性。旧版 v1 报告仍可展示，未计入全量恢复。

### 可选 SSH 中继

仅在获准测试的 Linux 节点上使用，预先核实 SSH 主机指纹、普通用户和 Python 解释器，保证 /tmp 至少有两份合成包的可用空间。将下例保存为私有 inventory，RELAY_INVENTORY 指向该文件的绝对路径。relay1 替换为已配置的 SSH 别名，命令也同步替换。不要指定现有业务节点。

```yaml
all:
  hosts:
    localhost:
      ansible_connection: local
  children:
    aevp_relays:
      hosts:
        relay1:
          ansible_connection: ssh
```

```sh
ansible-playbook -i "$RELAY_INVENTORY" verify-operator-media.yml -e media_relay=relay1 -e media_file_count=10000
```

仅把合成字节流分段通过 SFTP 用 copy 发送至中继新建的私有临时目录，再用 fetch 取回接收机，与本机保留的摘要比对。管理数据库、Git、签名密钥和应用仍在控制机。transport 为 ssh 只表示经过 SSH，不能证明节点物理独立。离线自测可使用同机 SSH 子进程。失联时检查本次目录是否残留，只处理确认属于本次的临时副本。主机未在 aevp_relays 组或未声明 ssh 时拒绝执行。

## 网关隔离和监控

沿用[企业网关协议](MEDIA-ASSURANCE.md#网关与接收端)和[变量样例](../backend/media-assurance.example.yml)。启用 backlog 后达到上限会暂停，须由复核员确认后继续。每个租户可配置 perSecond，整数 1 至 10，默认 2。它是同一租户全部副本和订阅共享的发起速率上限。每个 Portal 进程为每个已启用网关的租户分配两个投递线程。速率和并发均有上限，慢订阅仍可能影响其他通知，但不占用介质维护锁。目录投递继续走原流程。

在「版本与介质 → 共享容量与清理」刷新查看最多 16 个积压订阅的队首尝试次数、失败类别、在途及最早可重试秒数。网关单次进程期限 8 秒，领取租约 20 秒，失败后按 5、10、20 秒递增，最长 320 秒。较早的未消费事件会阻止同名订阅越序。网关必须按幂等键去重。回执异常核对租户、事件和订阅，连接异常检查网络、CA 和令牌。变更目标或主题前排空旧队列。备份期间暂停领取与落账，已发出但未落账的事件可能重投。

## 异地检查点保全与丢失恢复

按[独立审批](MEDIA-ASSURANCE.md#采集与独立审批)准备 ASSURANCE 和 REVISION。复核机只需配置 feed 和 checkpoint 的信任公钥与目录，无需私钥。OFFSITE 指向独立存储挂载上的新目录，父目录预建、归运行用户且禁止其他人写入。需支持文件锁、原子目录重命名和 fsync。每次签发后使用新路径。完整记录逐条验签，保留归档返回的 revision 和 sha256 到另一受控位置。

```sh
ansible-playbook -i localhost, media-witness.yml -e "@$ASSURANCE" -e media_tenant=north \
  -e witness_action=archive -e "cluster_revision=$REVISION" -e "witness_copy=$OFFSITE"
ansible-playbook -i localhost, media-witness.yml -e "@$ASSURANCE" -e media_tenant=north \
  -e witness_action=inspect -e "cluster_revision=$REVISION" -e "witness_copy=$OFFSITE"
```

独立核对结果后，在接收端将 media_continuity.north.offsite 指向已验签快照的只读挂载。启用后两个目录的最新记录都必须与清单匹配。定期 inspect 并与独立记录比对整套摘要。保留历史版本，签发后同步更新挂载或配置，切换期间暂停回收。软件不提供存储层防删除或故障域证明。

丢失或损坏时，停止派发和回收。使用独立保存的最新 REVISION 与 WITNESS_DIGEST，NEW_WITNESS 指向新的私有恢复目录路径。禁止从待恢复副本现算摘要作为批准依据。

```sh
ansible-playbook -i localhost, media-witness.yml -e "@$ASSURANCE" -e media_tenant=north \
  -e witness_action=recover -e "cluster_revision=$REVISION" -e "witness_copy=$OFFSITE" \
  -e "witness_digest=$WITNESS_DIGEST" -e "witness_restore=$NEW_WITNESS"
```

不会覆盖现有目录。存在更高版本时停止。复核结果后将 checkpoint.directory 切换到恢复副本，保留只读异地校验，核对最新签名清单，必要时重新采集和审批。若独立证据也丢失，不得以旧库为准。保持回收关闭。

## 双域实物对账

按[交接前准备](MEDIA-RECOVERY.md#交接前准备)设置变量并生成双域副本，挂载为只读。COMPARISON 指向副本外新建的报告文件路径，父目录应归当前用户管理。每次选用新文件名。

```sh
export AEVP_PAYLOAD_REPORT="$PAYLOAD_REPORT" AEVP_MEDIA_INDEX="$MEDIA_INDEX" AEVP_READINESS_TRUST="$REPORT_TRUST"
ansible-playbook -i localhost, media-reconcile.yml -e media_tenant=north \
  -e "public_replica=$PUBLIC_COPY" -e "apsara_replica=$APSARA_COPY" \
  -e "handoff_trust=$HANDOFF_TRUST" -e "reconciliation_report=$COMPARISON"
```

公有云和 Apsara 允许有不同的重建镜像及来源证据。按各自签名文件图核对摘要与字节数，再比较共有对象。在报告中查看 missing、extra、corrupt。发现差异时写出摘要，随后任务失败。签名、根目录或租户无效时直接失败。禁止使用异常副本，重新交接后再对账。不会自动删除或修复对象。按[独立审批流程](MEDIA-OPERATIONS.md#双域差异和修复审批)可以另外生成修复副本。对账范围是本次交接文件图，工具缓存和其他版本需另核。

将 media_continuity.north.reconciliation 指向对应报告，权限 0600。按[共享池指南](MEDIA-POOL.md#配置和启动)配置 POOL，准备完整 ASSURANCE 后启动。启用网关会实际投递事件。只看演练测量可省略企业变量，使用[本地启动命令](MEDIA-ASSURANCE.md#先测量)。

```sh
export MEASUREMENTS="$(pwd -P)/artifacts/media-recovery.json"
ansible-playbook -i localhost, portal.yml -e "media_pool=$POOL" -e "@$ASSURANCE" -e "media_measurements=$MEASUREMENTS"
```

Portal 仅展示当前租户一小时以内的对账摘要。报告用于诊断，不授予回收或安装权限。关闭时从同一仓库另开终端执行以下命令。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```
