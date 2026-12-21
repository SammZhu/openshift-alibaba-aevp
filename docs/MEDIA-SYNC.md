# 从发行载荷到安装向导

使用[共享容量策略](MEDIA-POOL.md)时，入库走受控批次，不能同时使用下文的直接 import。重建或对账须携带对应的 media_pool。独立远端工作 Pod 不参与本机共享池。

适用于源码工作区和隔离的 Operator 演练。按[操作指南](OPERATIONS.md)准备 Python 环境，从仓库根运行。Lite 运行机仍使用随包入口。浏览器只读摘要，无需上传镜像。

## 先验收离线路径

```sh
ansible-playbook -i localhost, verify-operator-media.yml
ansible-playbook -i localhost, verify-deployment.yml
ansible-playbook -i localhost, verify-apiserver.yml
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```

依赖 PostgreSQL、本地 envtest 资产及 Chrome，首次下载依赖需单独准备。预期两次模拟导出命中同一缓存，合成清单入库后缺口归零，移走一个文件后对账发现一项，再导入恢复。测试使用临时 PostgreSQL、回环 HTTPS、模拟 oc-mirror 和无调度器的 API。没有联网拉取发行镜像、向客户集群派单或签发安装授权。

## 准备机生成同步计划

使用管理员独占的工作目录 SYNC_ROOT，绝对物理路径不含空格，已建好且模式为 0700。IMAGE_POLICY 按[完整载荷策略](READINESS.md)准备，包括目标架构、域、ocp 和 13 个配套项。REPOSITORIES 为独立审核的 JSON 文件绝对路径。键为 core、plugin、capa、csi、ccm、bundle、catalog 和[配套锁](../fixtures/companion-lock.json)的六个 sidecars 名称。值用完整仓库路径，如 registry.example.test/platform/capa，省略协议、标签和摘要。策略与映射均使用禁止组及其他用户写入的普通文件。不要在这些文件内放凭据。

```sh
ansible-playbook -i localhost, media-sync.yml -e sync_action=plan -e media_tenant=north -e media_domain=public -e "sync_root=$SYNC_ROOT" -e "readiness_policy=$IMAGE_POLICY" -e "media_repositories=$REPOSITORIES"
```

检查输出目录中的 imageset.yaml。目标为当前允许的单一补丁版本与架构，配套镜像固定摘要。域为 apsara 时使用相应的已审核重建仓库和策略。平台部分按 stable 频道选择版本，最终发行摘要还须在导入前独立核对。上游不再提供该版本时停止并复核目录。

### 仅限另行批准的联网准备机

使用经过审核的 Linux oc-mirror v2，MIRROR_BINARY 为可执行文件绝对路径，MIRROR_SHA256 为独立确认的 64 位小写十六进制值。先在受控主机配置工具需要的仓库认证、信任和出口限制，保持输入和程序只读。确认有足够空间保存缓存和本轮输出，再使用同一份输入执行。

```sh
ansible-playbook -i localhost, media-sync.yml -e sync_action=mirror -e media_tenant=north -e media_domain=public -e "sync_root=$SYNC_ROOT" -e "readiness_policy=$IMAGE_POLICY" -e "media_repositories=$REPOSITORIES" -e media_network=true -e "mirror_binary=$MIRROR_BINARY" -e "mirror_sha256=$MIRROR_SHA256"
```

按 [Red Hat oc-mirror v2 指南](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/disconnected_environments/about-installing-oc-mirror-v2)使用 mirror-to-disk 的 --cache-dir。每轮在新目录 export 输出。相同租户、域和架构沿用缓存，版本升级也可复用未变内容。保留此前归档及顺序，单次增量可能依赖已有介质。并发写入遇 .writer 就停止，异常中断后先确认没有活跃进程，再由管理员检查并解除遗留空锁目录。无自动清理、仓库推送或缓存命中率保证。

**交接边界**　普通 tar 分卷和配套签名索引可按[批次指南](MEDIA-BATCH.md)恢复，入口为 media-batch.yml 和源码 Portal。不要直接把 tar 当成 IMAGE_MEDIA。未提供独立签名文件图或不能按字节匹配时，先按企业离线流程还原到隔离仓库，再按[目录规范](READINESS.md)准备 Skopeo dir 文件树和 Apsara 来源证明。不自动写入仓库。

## 验签、导入和对账

沿用 READINESS 的变量。MEDIA_INDEX 与 PAYLOAD_REPORT 使用介质树之外两个不存在的绝对路径。签名密钥仅保留在审核机。下例为 public，若策略含 apsara，首条命令追加 `-e "build_trust=$BUILD_TRUST" -e "build_identity=$BUILDER"`。接收方从第二条开始。

```sh
ansible-playbook -i localhost, readiness.yml -e readiness_action=payload -e readiness_kind=payload -e "readiness_policy=$IMAGE_POLICY" -e "image_media=$IMAGE_MEDIA" -e "readiness_report=$PAYLOAD_REPORT" -e "readiness_key=$REPORT_KEY" -e "readiness_trust=$REPORT_TRUST" -e "media_index=$MEDIA_INDEX"
ansible-playbook -i localhost, readiness.yml -e readiness_action=verify -e readiness_kind=payload -e "readiness_report=$PAYLOAD_REPORT" -e "readiness_trust=$REPORT_TRUST" -e "media_index=$MEDIA_INDEX"
unset AEVP_IMAGES_REPORT
export AEVP_MEDIA_INDEX="$MEDIA_INDEX" AEVP_PAYLOAD_REPORT="$PAYLOAD_REPORT" AEVP_READINESS_TRUST="$REPORT_TRUST"
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e media_tenant=north -e media_inventory=import -e media_domain=public -e "image_media=$IMAGE_MEDIA"
```

期待 Verified 和逐域对象数。签名索引上限 16 MiB，绑定报告、组合锁和配套锁，一小时后重新签发。报告内签入文件图摘要，现场可独立比对。Portal 必须配套载入索引，缺失时拒绝。重新签发后新计划需重新评估，已授权窗口的续签仍须核对内容一致性。用同一环境省略 media_inventory 和 image_media 启动可先预览。切回普通演练时清除三个导出的变量。仅将同一工作区授权给能查看该报告的用户，源文件读权限限定在管理员。

同一实例的每次启动前先按[共享介质指南](OPERATOR-MEDIA.md)停服。下列命令单独运行，逐项核对数据库与租户目录。活跃租约不抢占，丢失或损坏会降级为 Failed，核实孤立文件后可重新登记。Busy 或 Failed 非零时该启动操作返回失败。重新导入可补缺，损坏文件先保全和隔离再重试。无需对账也可省略该参数启动查看库存。

```sh
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e media_tenant=north -e media_inventory=audit
```

在「版本与介质」查看签名状态，再在「集群部署 → 配置集群」选择匹配的目标。只扣除一小时内核验、摘要和大小均匹配的本地文件。预计空间为去重缺失字节加一份最大缺失文件暂存，显示前三个大文件所属镜像。对照的是演练目录文件系统可用空间。工具缓存另列，未计入解包、镜像仓库、其他并行作业及配额。缺清单、域或架构不符显示待核实。结果是单目标预估，不能作为放行依据。

## 独立工作 Pod 与数据库

以下只渲染 Job。WORKER_IMAGE 指向基于本次源码 Containerfile 构建并经审核的 Portal 运行时镜像，使用完整仓库路径和 @sha256 摘要。检查输出 job.yaml，禁止直接复用演练命名空间或未验证的 PVC。

```sh
ansible-playbook -i localhost, media-sync.yml -e sync_action=job -e "sync_root=$SYNC_ROOT" -e media_tenant=north -e worker_namespace=north-demo -e media_worker_id=audit-001 -e worker_action=audit -e "worker_image=$WORKER_IMAGE"
```

- 每租户独立命名空间及 aevp-media RWX PVC。预置 data 和 source 子目录，data 须由工作 UID 持有且禁止组及其他账号写入，source 仅按需只读挂载。需支持同文件系统硬链接、文件锁和 fsync。专用 aevp-media-import 服务账号无需 API 令牌。限定出口到目标数据库和已批准的对象源。单次最长四小时，失败后使用新 Job 名重试。
- 在独立数据库预先应用同版迁移。north 对应 aevp_a1，south 对应 aevp_b2。使用库名加 _media 的专用角色，仅授目标库 CONNECT、public 模式 USAGE 和 media_objects 的 SELECT、INSERT、UPDATE。隔离其他库及默认公共权限。由密钥管理员提供 Secret aevp-media-db-north 或 aevp-media-db-south，含 ca.pem 和 db.json。后者只有 host、整数 port、tenant、password。域名须匹配服务器证书。Worker 强制 verify-full，Portal 演练仍使用本地套接字。未验证真实 HA 切换。
- audit 只需数据库 Secret。import 另需 Job 名加 -input 的 Secret，含 report、trust.pem。签名索引放在 PVC 的 source/index，按 media_domain 和 /media/source 文件树读取。fetch 的 -input 含 policy.json，文件源限定 /media/source。网络源另设 media_network=true，在 -input 中加入 ca.pem，票据放入 Job 名加 -auth 的 Secret，键为 ticket。数据库和票据通过只读目录投影，配置和 CA 更新时重新创建任务。详见[凭据轮换和审批](MEDIA-BATCH.md)。
