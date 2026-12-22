# 双域介质交接和管理平台重建演练

适用于源码 Portal 的离线准备机和隔离恢复机。公有云和 Apsara 各有独立文件副本，共用同一份受信双域索引。先演练重建并核对证据，结果为 NOT_TESTED。不会部署生产数据库、连接客户集群、切换服务地址或启动历史作业。

[多轮演练和修复指南](MEDIA-OPERATIONS.md)覆盖合成包限速、注入中断和多轮数据对比，生产存储与真实流量切换仍需现场验收。

静态双域路径适用于首次交接。已有批准的修复副本时，可按[受控路由](MEDIA-TAKEOVER.md#切换与故障处理)执行复验、接管与回退。静态路径不会跟随路由。

## 回归入口

从工程根目录按[操作指南](OPERATIONS.md#项目控制台)准备普通用户、虚拟环境、PostgreSQL 16 全套工具和 AEVP_PG_BIN。浏览器需 Chrome。企业回归还需 requirements-enterprise.txt、[Operator 验证](OPERATOR.md)使用的本地工具和已缓存的 envtest 资产。先生成本次代码对应的 Bundle。

```sh
ansible-playbook -i localhost, verify-operator.yml
ansible-playbook -i localhost, verify-enterprise.yml
ansible-playbook -i localhost, verify-operator-media.yml
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```

企业回归在两个独立 PostgreSQL 进程间暂停与恢复 WAL 回放，确认复制追平后停止旧主库，再提升备库。断言只读备库不能接任务、新执行者接管后旧代次无效、提交结果不明时不重复删除。介质专项使用临时目录和合成签名，断开源目录并移除交接私钥后恢复两个域。覆盖错租户、错域、错误公钥、损坏文件、覆盖拒绝、回执隔离及管理库指纹验证。

介质专项还会执行[签名依赖、通知与库存压力测试](MEDIA-CONTINUITY.md)，并在源测试库停机后从两个独立归档恢复到新的私有 PostgreSQL 实例。演练核对两租户行指纹、独立 Git 历史、测试签名身份和全部 Ready PVC 文件，清除原卷所有权、旧采样并使旧的远程就绪记录过期。新实例遇到未决执行或清理任务时拒绝启动。用回环 Portal 验证查看者不能提交、工程师提案、复核员批准、租户隔离、服务重启和旧会话失效。成功时输出 `PASS: source fenced`。全部使用合成数据，不继承企业 SSO、审计存储、客户密钥、生产流量或历史派发权。单租户手动备份验证仍用下方管理库入口。

恢复测试会先回放一对历史数据库和签名清单，独立目录保留更高序号。确认阻断后，恢复对应的新清单并复核新旧记录。管理平台重启时移除来源配置也必须继续阻断清理。按[测量说明](MEDIA-ASSURANCE.md#先测量)解读真实文件统计、可读恢复时间和恢复点间隔。正式接管前须从独立复核方确认检查点未随数据库回滚，检查发件箱和网关消费记录，保持旧服务隔离。

[全量恢复与故障演练](MEDIA-RESILIENCE.md)说明额外空间、可选 SSH 中继、检查点保全和双域只读对账。默认本地回归覆盖全量合成树及 Ready PVC 样本。

## 交接前准备

1. 按[载荷指南](MEDIA-SYNC.md)生成同架构且同时含 public、apsara 的双域文件树和签名报告、索引。Apsara 必须包含重建来源证明。设置 IMAGE_MEDIA 为该树的绝对物理路径。也可选用已成功还原两域的[批次目录](MEDIA-BATCH.md)。工具包、企业目录和安装凭据另行保全。
2. 通过独立渠道取得 REPORT_TRUST 和 HANDOFF_TRUST 两份不同的 Ed25519 公钥。管理员仅在源端配置对应交接私钥 HANDOFF_KEY，权限 0600，保存在介质树外。报告签名私钥不参与交接。禁止把私钥、会话、kubeconfig 或密钥材料放进副本或变量文件。
3. 在各端设置 PAYLOAD_REPORT、MEDIA_INDEX 和 REPORT_TRUST 为对应绝对路径，设置 PUBLIC_COPY 和 APSARA_COPY 为两个独立的新目录路径。父目录须已存在、归当前用户管理、禁止链接及组或其他人写入，建议分属不同存储故障域。不可使用正在运行的缓存目录。变量不得含空白。源端和接收端的路径可以不同。

```sh
export AEVP_PAYLOAD_REPORT="$PAYLOAD_REPORT" AEVP_MEDIA_INDEX="$MEDIA_INDEX" AEVP_READINESS_TRUST="$REPORT_TRUST"
ansible-playbook -i localhost, media-handoff.yml -e handoff_action=export -e media_tenant=north \
  -e "image_media=$IMAGE_MEDIA" -e "public_replica=$PUBLIC_COPY" -e "apsara_replica=$APSARA_COPY" \
  -e "handoff_trust=$HANDOFF_TRUST" -e "handoff_key=$HANDOFF_KEY"
```

每个副本仅包含 objects 摘要目录和 transfer.json 签名回执。回执绑定租户、域、平台、发行摘要、版本、双域索引指纹、对象数和字节数。操作员比对两份结果的 inventory。导出按域独立发布，第二份失败时第一份可能已存在，不能据此判定整批交接成功。改用新的两个输出位置再试，不覆盖旧副本。

## 断网接收和重建

在隔离接收机安装同版源码和依赖，独立复核公钥来源，复制两份副本、报告及索引。重新设置上述接收端路径。报告有效期一小时，超期须对相同内容重新签发配对的报告和索引，再比对 inventory。缺少签名、任一域不完整、索引变化或目标已存在时停止。将 RESTORED 指向私有父目录下尚不存在的路径，预留两个域各自去重后的字节总和及额外文件系统开销。

```sh
export AEVP_PAYLOAD_REPORT="$PAYLOAD_REPORT" AEVP_MEDIA_INDEX="$MEDIA_INDEX" AEVP_READINESS_TRUST="$REPORT_TRUST"
ansible-playbook -i localhost, media-handoff.yml -e handoff_action=verify -e media_tenant=north \
  -e "public_replica=$PUBLIC_COPY" -e "apsara_replica=$APSARA_COPY" -e "handoff_trust=$HANDOFF_TRUST"
ansible-playbook -i localhost, media-handoff.yml -e handoff_action=rebuild -e media_tenant=north \
  -e "public_replica=$PUBLIC_COPY" -e "apsara_replica=$APSARA_COPY" -e "handoff_trust=$HANDOFF_TRUST" \
  -e "handoff_destination=$RESTORED"
```

若接收中断且目标尚未发布，以同一租户、同一目录和同一 inventory 重跑上面的 rebuild。父目录须由当前用户独占，支持目录锁、硬链接、目录同步和原子改名。接收端重验副本及暂存目录中的已完成文件，重新复制半写对象。任何多余路径、链接异常或文件损坏都会阻止发布。保留异常暂存目录供复核，改用全新目标，核实空间后再试。若目标已存在，先核对结果，禁止覆盖。验收模拟进程突然退出和半写文件，真实存储掉电仍需现场验证。

只按签名图指定的路径重建。两个域在同级暂存目录内核实后一起发布。将 IMAGE_MEDIA 指向 RESTORED，按[载荷核验](READINESS.md)再次确认上游来源和版本锁。若要纳入受管内容库，沿用[批次审批](MEDIA-BATCH.md)，按原文件或分卷登记，工具归档独立核对。重建不会直接向缓存、仓库或数据库写入就绪状态。

## 在新实例核对管理库

从源码 Portal 的「备份管理」创建本版 north 租户备份，管理员另行保管 artifacts/web/north 下同一编号的 .dump 和 .dump.json。切换租户时统一改用 south。备份只允许由受信管理员从本项目生成。将 DUMP 指向受控副本，MANIFEST_SHA256 为发送方另行批准并独立传递的 .dump.json 摘要，不能以接收端现算的值替代。旧版无 database 字段的备份需按[原恢复流程](PERSISTENCE.md)复核并重新备份。

```sh
ansible-playbook -i localhost, management-rebuild.yml -e media_tenant=north \
  -e "recovery_archive=$DUMP" -e "recovery_manifest_sha256=$MANIFEST_SHA256"
```

该命令新建仅监听私有 Unix 套接字的 PostgreSQL 实例，复核清单、租户、归档和恢复后的行指纹，验证迁移，再显示交接回执、未解决任务和冻结引用数量。无论成功与否都会尝试停止并清理临时实例。它不会接管原管理库。pending 非零时禁止恢复派发，先核对上一任执行者、卷快照及作业回执。Git、身份密钥、独立审计归档、卷与策略需分别恢复。正式切换、恢复历史授权或提升生产备库均需现场演练。

## 在新源码 Portal 登记

先停用旧服务，确保新工作区独立。按[共享池指南](MEDIA-POOL.md)设置 POOL，初次登记保持 cleanup 为 false。保持双域报告及索引环境变量。

```sh
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e media_replicas=2 \
  -e "media_pool=$POOL" -e media_tenant=north -e "public_replica=$PUBLIC_COPY" \
  -e "apsara_replica=$APSARA_COPY" -e "handoff_trust=$HANDOFF_TRUST"
```

服务启动前重新验证两个域和签名，任一失败即退出。进入「版本与介质 → 共享容量与清理 → 双域交接回执」，比较两域的版本、架构、指纹前缀、对象数和字节数。回执仅记录上次成功时间。实时可用性、安装授权和集群状态必须另外核对。停止服务使用另一个终端。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```
