# Lite 交付来源与重建验收

只有一台 RH Demo 时按[70 GiB 联调单](RH-DEMO-70G.md)推进至 before，保留独立基线。待另有空白实例再签发 after 并 compare。

先按[重建准备](DEMO-REBUILD.md)规划。下列流程在可信的准备机和复核机上用 Ansible 执行，运行机仍然只需要 Podman。没有实机时可运行文末离线回归。不要将 CI 临时密钥或合成记录带到现场。

## 交付包签发

按[准备机和 CI](LITE.md#准备机和-ci)从同一份干净 Git 检出构建并导出。审批记录要包含 AEVP 的完整提交、目标架构和 SHA256SUMS 的文件摘要。核对清单后确认本次构建日志、受信源码和工作站归属。只在批准的提交上执行本流程。实机使用独立分发的 Ed25519 PEM 公钥，构建与验收使用不同密钥。私钥只在各自签名机使用，禁止写进 YAML、交付目录或仓库。

EVIDENCE 指向 0600 的变量文件，示例如下。使用当前用户持有的 0700 物理目录，报告和签章均为 0600 文件。新输出不得已存在。签章放在四文件交付目录之外。路径均为绝对路径，交接后按本机位置调整，公钥与批准值通过独立渠道核验。

```yaml
media_tenant: north
evidence:
  arch: amd64
  revision: "替换为获批的40位AEVP提交"
  kit: "替换为独立确认的64位SHA256SUMS文件摘要"
  proof: /srv/reports/origin.json
  builder: /srv/trust/builder.pem
  witness: /srv/trust/assessor.pem
  before: /srv/reports/before.json
  after: /srv/reports/after.json
  # baseline: "首次签发后填写独立留存的baseline值"
  # observation: "重建签发后填写独立留存的observation值"
```

KIT 指向原始交付目录，BUILD_KEY 指向构建签名私钥。签发前会重算清单和三镜像各层摘要、复核版本标记、引擎与 Portal 的层关系，并从引擎最后一层只读校验 source.tar 中的文件、模式和三仓索引。证明绑定的是 deployment-lock.json 中的三仓提交，试点候选清单与正式交付锁分开。旧包缺少版本标记须重新构建。

```sh
ansible-playbook -i localhost, demo-evidence.yml -e "@$EVIDENCE" -e evidence_action=attest -e "kit_directory=$KIT" -e "evidence_signer=$BUILD_KEY"
```

在首次部署和换机部署前都执行下一步。RESTORED 指向实际接收的四文件目录，签章独立传递。先按[重建准备](DEMO-REBUILD.md#模拟原管理机不可用)检查文件，再执行来源复核。失败时暂停导入。签章代表受信构建方对本次输出的确认，无法证明构建宿主机或基础镜像供应链没有被篡改。

```sh
ansible-playbook -i localhost, demo-evidence.yml -e "@$EVIDENCE" -e evidence_action=verify -e "kit_directory=$RESTORED"
```

## 首次与重建验收

1. 按[随包说明](../lite/README.md#启动)启动，执行其中的最小主机摘要导入。在「环境就绪中心」刷新并导出 aevp-lite-readiness/v2。原 Pod 重启复用实例标记，独立空白实例生成新标记。开发模式、缺失主机概要和旧版报告无法建立基线。
2. 复核员现场确认实际镜像、租户、数据库、工作目录、引擎与 EE 状态，独立保管导出文件的 SHA-256。将文件通过受控渠道传到复核机，签发前确认其权限和原始字节未变。报告须在采集后一小时内签署。BEFORE、BEFORE_SHA 分别为报告路径和独立摘要，ASSESSOR_KEY 指向验收私钥。

```sh
ansible-playbook -i localhost, demo-evidence.yml -e "@$EVIDENCE" -e evidence_action=before -e "readiness_report=$BEFORE" -e "approved_report=$BEFORE_SHA" -e "evidence_signer=$ASSESSOR_KEY"
```

将返回的 baseline 另行保管并写入 evidence.baseline。按[重建准备](DEMO-REBUILD.md#模拟原管理机不可用)停派、保留旧实例和备份，换到隔离的空白实例，以同一交付批次完成来源复核、启动和再次采集。AFTER、AFTER_SHA 使用新报告和本次独立摘要。

```sh
ansible-playbook -i localhost, demo-evidence.yml -e "@$EVIDENCE" -e evidence_action=after -e "readiness_report=$AFTER" -e "approved_report=$AFTER_SHA" -e "evidence_signer=$ASSESSOR_KEY"
```

独立保存输出的 observation，写入 evidence.observation。即使比较不通过也保留已签发的异常记录。若未输出摘要，先调查输入、签名与时间，切勿覆盖已有记录。仅使用公钥在另一台可信工作站重放比较。

```sh
ansible-playbook -i localhost, demo-evidence.yml -e "@$EVIDENCE" -e evidence_action=compare
```

| 结果 | 处理 |
|---|---|
| Consistent | 记录一致。仍需人工验收应用、租户隔离、备份和数据库接管 |
| Review | CPU、内存或可用空间下降，或 PostgreSQL、Podman 版本变化。保留差异并暂停 |
| Blocked | 提交、架构、三仓锁、数据库主版本、工作目录、引擎或工具链异常。停止接管 |

将完整 evidence 映射放入[源码 Portal 租户配置](PILOT-READINESS.md#离线准备)的 media_continuity.north.evidence，路径指向只读证据副本，参考[示例](../backend/media-assurance.example.yml)。仅展示来源时只填 arch、revision、kit、proof、builder。基线阶段再加 witness、before、baseline。最后加 after、observation。签名记录保留用于历史复核，两次采集间隔不能当作恢复耗时。运行机摘要由操作员提供，实例标记不证明物理机独立性。任何结果都不会恢复作业、解锁安装或授予云端权限。

## 离线回归

先按[回归入口](MEDIA-RECOVERY.md#回归入口)准备依赖。串行执行，使用隔离工作区。部署测试在临时 Git 仓库验证替换源码、错误公钥、跨租户、重启冒充重建、容量下降、引擎故障及记录篡改。介质测试覆盖[保管轮换与台账断写](PILOT-READINESS.md#密钥轮换与台账断写)。

```sh
ansible-playbook -i localhost, verify-deployment.yml
ansible-playbook -i localhost, verify-operator-media.yml -e media_file_count=10000 -e media_rounds=2 -e media_cut=true -e media_mib=16
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```
