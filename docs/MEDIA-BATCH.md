# 通过 Portal 审批和还原增量介质

从 AEVP 源码根目录操作。按[操作指南](OPERATIONS.md)准备 Ansible、Python、PostgreSQL 和 Chrome，Operator 演练还需要已缓存的 envtest。管理员配置本地文件，工程师申请，另一名复核员审批。Portal 不接收路径、密钥或归档上传。Lite 四容器快速启动保持原有流程。

## 先运行离线验收

```sh
ansible-playbook -i localhost, verify-operator-media.yml
ansible-playbook -i localhost, verify-apiserver.yml
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_action=test
```

检查两集群共用一组镜像与两份工具，缺少增量时保留已验证文件，补齐后新增需求归零。检查同人审批、过期任务、空间不足、损坏归档、越界路径、链接、旧执行者及过期票据。浏览器分别验证申请、复核、进度和完成结果。使用合成镜像及归档、回环 TLS、临时数据库和无调度器的 Kubernetes API。测试不读取客户集群或写入镜像仓库。

## 管理员准备批次

1. 按[载荷同步指南](MEDIA-SYNC.md)在受信源端准备文件树，签发配对的 PAYLOAD_REPORT、MEDIA_INDEX，并通过独立渠道取得 REPORT_TRUST。Apsara 需要本版签名索引，其中包含三份 provenance 文件摘要。沿用旧索引时请重新签发。每批对应一份报告，报告只有一个目标架构，每个域一个补丁版本。双域可以共用该报告。运行机的工具架构独立指定。
2. 取得按基础包、后续增量排序的普通未压缩 tar 分卷和每卷独立审核的 SHA-256。每个成员须为目录或普通文件，每个数据文件不超过 16 GiB。归档必须包含所需的原始清单、层、配置及来源证明，或租户库存已有对应文件。缺失文件也可作为独立原始文件列入批次，其摘要须出现在签名索引或工具锁中。单独的工具 tar.gz 直接按原始字节入库。
3. 从[工具目录](../backend/ocp-tools.json)或已验签外部目录取 oc 和 openshift-install 的第一个摘要，填写各自原始归档的实际字节数。通过[准备机入口](MEDIA-CACHE.md)取得归档。外部目录需保持 AEVP_RELEASE_HOME 一致。每个目标执行架构涉及的两个工具都须列入 media_tools。
4. 在本机私有目录准备变量文件。以下为结构示例，替换所有路径、摘要和两个工具长度。media_output 须为新文件。归档用绝对物理路径，不能是链接，禁止组及其他用户写入。所需源须在任务完成前保持不变。

```yaml
media_tenant: north
media_output: /srv/media/private/north-01.json
media_capacity: 214748364800
media_reserve: 10737418240
media_targets:
  - {name: prod-a, domain: public, version: "4.20.50", arch: amd64, executionArch: amd64}
  - {name: prod-b, domain: public, version: "4.20.50", arch: amd64, executionArch: amd64}
media_archives:
  - {path: /srv/media/base.tar, sha256: "BASE_SHA256"}
  - {path: /srv/media/delta.tar, sha256: "DELTA_SHA256"}
  - {path: /srv/media/openshift-client-linux-4.20.50.tar.gz, sha256: "CLIENT_SHA256"}
  - {path: /srv/media/openshift-install-linux-4.20.50.tar.gz, sha256: "INSTALL_SHA256"}
media_tools:
  "CLIENT_SHA256": 12345678
  "INSTALL_SHA256": 23456789
```

BATCH_VARS 为上述 YAML 的绝对路径，BATCH_FILE 为 media_output 对应的同一绝对路径。以下使用 north。切换 south 时同步调整租户、输出路径和启动参数 media_batch_south。已有服务先用另一个终端执行 `ansible-playbook -i localhost, portal.yml -e portal_action=stop` 并等待原进程退出。

```sh
unset AEVP_IMAGES_REPORT
export AEVP_MEDIA_INDEX="$MEDIA_INDEX" AEVP_PAYLOAD_REPORT="$PAYLOAD_REPORT" AEVP_READINESS_TRUST="$REPORT_TRUST"
ansible-playbook -i localhost, media-batch.yml -e "@$BATCH_VARS"
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e "media_batch_north=$BATCH_FILE"
```

核对首条 Playbook 的 revision、对象数和目标。生成文件不会覆盖旧版本。源码 Standalone 模式可省略 portal_runtime。相同工作区共享信任配置和报告，只有通过独立租户配置启用的批次可申请。不要为同一演练工作区配置不应相互可见的客户。未配置时不自动创建任务。

成功批次自动登记每个目标的工具和镜像摘要。按集群名和域记录当前与上一版维护依赖。跨管理机迁移见[双域交接](MEDIA-RECOVERY.md)。

## 申请、审批与恢复

打开「版本与介质 → 离线同步任务」。工程师核对目标列表、文件数、归档数、去重节省及峰值后申请。复核员用另一身份核对指纹、审批窗口及预留，批准或驳回。查看者只读。申请人可取消，执行中先进入取消中。每三秒刷新活动任务，可手动刷新。显示最近 12 条，活动任务优先。

按 SHA-256 对所有目标的镜像与工具求并集，扣除一小时内核过且本地长度一致的文件。峰值为缺失字节加一个最大缺失文件的暂存量。可用量取租户容量减库内文件占用和当前文件系统可用量的较小值，再扣安全余量。输入归档、其他程序及文件系统元数据另留余量。演练数据库内每租户一次最多一项活动预留。共用物理卷时请按[共享容量指南](MEDIA-POOL.md)为生成和启动两条命令同时追加 media_pool。启用后仍按更小的可用额度准入，未启用时由管理员预分配互不重叠的额度。

批准后后台执行调度检查、归档校验、还原入库和库存对账。授权窗口为申请起 30 分钟与签名报告剩余时间的较小值，包含排队时间。申请后峰值增加须重新申请。失败、取消、失联接管或过期时释放预留，保留已验证对象。按阶段核对批次来源、缺失分卷、目录权限和空间。失联任务由获得调度锁的新执行者标为失败，原执行者不能再发布。补齐后使用新批次文件，重新启动和审批。不要编辑已批准文件或删除共享内容。

成功后按界面显示的完整任务 ID，在源码工作区 artifacts/web/media/north/restored/任务ID 下读取 public 或 apsara 子目录及 tools。文件与租户内容库使用硬链接，禁止就地修改。IMAGE_MEDIA 指向该任务目录，可按[载荷复核](READINESS.md)重新核验。若使用内置目录中的示例版本和架构，设置 RESTORED 为任务目录，STORE 为独立准备库绝对路径，然后执行下列命令。外部目录按[准备机指南](MEDIA-CACHE.md)补充签名目录参数。

```sh
ansible-playbook -i localhost, ocp-media.yml -e ocp=4.20.50 -e tool_arch=amd64 -e "media_seed=$RESTORED/tools" -e "media_root=$STORE"
```

## 调度与凭据边界

- 源码 Operator 演练先复核 PVC 身份，创建挂起的 Job 并比对 UID、服务账号和参数。临时 API 无调度器，唯一写入者是本地后台 Worker，调用固定 Ansible Playbook。不得解除模拟 Job 的挂起状态。失败时不降级绕行。Standalone 源码直接运行同一受控任务。备份指纹包括批次，活动期间拒绝备份，恢复数据库时卷内容另行对账。
- [独立 Job 配置](MEDIA-SYNC.md)使用只读目录投影轮换数据库凭据和 OSS/S3 票据。每次数据库新连接重读凭据。对象请求遇 401 或 403 时仅在已投影新票据后重试一次，仍校验固定源、路径和完整摘要。旧票据尚未更新则停止，等待新任务。数据库已有会话、OCI 和 CA 轮换另行重建任务。
- 本阶段支持可逐成员读出的普通 tar。不会推送仓库、恢复仓库内部状态或自动解开嵌套压缩层。无法逐字节匹配的 oc-mirror 导出仍需按[官方 disk-to-mirror 流程](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/disconnected_environments/about-installing-oc-mirror-v2)在授权环境还原。完整真实分卷、跨节点 RWX、数据库故障切换、Secret 更新传播和真实 Pod 派发待现场验收。
