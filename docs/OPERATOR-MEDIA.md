# Operator 共享介质离线演练

适用于源码 Portal 的 Operator 模式。实机状态为 NOT_TESTED。Kubernetes 资源在临时 API 中验证，实际文件读写在本机租户目录模拟，独立进程共用同一套临时 PostgreSQL。没有向客户集群提交资源，也没有为 OLM 管理器增加创建 Pod 或 PVC 的权限。

多集群批量提交和失败恢复见[批次操作](MEDIA-BATCH.md)。共享池启用时按[容量和回收指南](MEDIA-POOL.md)操作，新增内容走审批批次。下文单文件操作仅限未启用共享配额的演练。整套镜像、签名索引、库存对账和独立 Job 按[载荷同步指南](MEDIA-SYNC.md)操作。

启用共享池后本机后台副本执行校验与回收。双域签名交接和管理库恢复按[恢复指南](MEDIA-RECOVERY.md)操作。独立 Job 不执行回收。

## 先做离线验收

按[操作指南](OPERATIONS.md#运行形态切换)准备项目 Python 环境、PostgreSQL、Chrome 和固定版本 envtest 资产。从仓库根执行。第一条只需要项目 Python 依赖、Ansible 和 PostgreSQL，第二条开始使用已缓存的 API Server。若首次准备资产需要联网，按操作指南单独授权。

```sh
ansible-playbook -i localhost, verify-operator-media.yml
ansible-playbook -i localhost, verify-apiserver.yml
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator -e portal_action=test
```

- 专项测试使用临时文件、回环 TLS 服务和两个独立进程。检查并发去重、隔离、租约过期接管、旧任务拒写、文件损坏、升级补录和禁止删除。运行完成后销毁临时数据库。
- API 测试创建临时 RWX 声明，对导入和读取 Pod 分别执行 dry-run。另外在无调度器的 API 中创建独立 Job，检查同名冲突、UID 不符、只读挂载和越权。预期没有实际 Pod。
- 浏览器回归检查「版本与介质 → 介质库存与引用」、跨租户隔离与冻结计划。待绑定卷可显示 Pending。库存为 0 时不能据此判断远端仓库是空的。

## 在本地 Portal 中复用准备机文件

先按[准备机指南](MEDIA-CACHE.md)生成已核验的归档。若已有运行中的源码 Portal，按原方式停服。使用同一套代码、相同的租户数据库和独立物理路径。示例使用内置 ARM64 客户端，为 north 演练租户准备一项对象。摘要来自已审核的工具锁，禁止用未知文件自行计算摘要充当信任依据。

执行前在 artifacts/media-local.json 写入下列配置，将 source 改为该归档的绝对物理路径。配置为普通 JSON 文件，禁止组或其他用户写入，不能使用符号链接。执行机不同可按 [工具锁](../backend/ocp-tools.json) 同时替换文件和归档 SHA-256。单文件入口每次启动最多登记一项，省略 media_policy 和 media_inventory 则只查看历史库存。

```json
{"store":"PVC","source":"/absolute/artifacts/ocp/4.20.50/arm64/openshift-client-linux-4.20.50.tar.gz","digest":"5fddc1534f8c4f12a749afe446e8d4d96b33c731ae697816a6c0f3107a40e435"}
```

```sh
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator \
  -e media_tenant=north -e media_worker_id=import-1 \
  -e "media_policy=$(pwd -P)/artifacts/media-local.json"
```

租户只能是 north 或 south。media_worker_id 用 1 至 64 个小写字母、数字或短横线。管理员先核实本地源文件归属，运行账号必须有读取权限。信任边界是管理员、本机进程和独立租户目录。不要把客户私有文件放入其他租户目录。登录对应租户，核对共享文件卷对象数和字节数。按下列命令停服，在原终端退出后重复启动，确认首次 Published，复用 Reused。已完成的文件按摘要复核，复用无需访问上游。不要并发启动多个 Portal 操作同一个数据目录。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

## 可选的只读来源

默认不允许网络访问。仅限管理员在获得出站授权后执行。保持上述启动参数，按表准备单独的策略文件和短期凭据文件。输入中的 digest 均为独立批准的 64 位小写 SHA-256，不带前缀。不要将真实密钥、预签名 URL 或凭据正文放入命令、策略、Portal 或 Git。账户只需对应对象或仓库的读权限。

| 来源 | 策略字段和行为 | media_ticket 文件 |
| --- | --- | --- |
| OCI | store、origin、repository、domain、version、arch、digest。按索引或清单摘要读取，校验唯一 Linux 平台子清单与配置。重复请求重新核对来源。 | 可选，单个只读 Bearer 值 |
| OSS | store、origin、path、digest。用[短期 GET URL](https://help.aliyun.com/zh/oss/user-guide/how-to-obtain-the-url-of-a-single-object-or-the-urls-of-multiple-objects/)获取对象 | 对应完整签名 URL |
| S3 | 同 OSS。兼容[预签名 GET](https://docs.aws.amazon.com/AmazonS3/latest/userguide/download-objects.html)，按实际端点填写桶域名或路径 | 对应完整签名 URL |

```json
{"store":"OCI","origin":"https://registry.example.com","repository":"ocp/release","domain":"public","version":"4.20.50","arch":"amd64","digest":"<批准的索引或清单摘要>"}
```

```json
{"store":"OSS","origin":"https://bucket.example.com","path":"/ocp/client.tar.gz","digest":"<批准的归档摘要>"}
```

origin 只允许 HTTPS 主机与可选端口。对象 path 使用简单 ASCII 键，签名 URL 须精确匹配源和路径。禁止重定向，要求明确 Content-Length。Operator 单文件上限 16 GiB。中断后保留 partial 前缀，使用相同摘要和有效票据重试。只接受与偏移和总长匹配的 206，200 从头读取。完整文件须通过 SHA-256，坏前缀导致校验失败时清空前缀，下次重试全量下载。签名和过期由对象服务验证，客户端复核传输内容。凭据文件由当前账号持有，权限 0600。使用系统信任时省略 media_ca，无需令牌的 OCI 可省略 media_ticket。下例要求预先配置策略、凭据和 CA 的绝对路径变量。

```sh
ansible-playbook -i localhost, portal.yml -e portal_runtime=Operator \
  -e media_tenant=north -e media_worker_id=import-2 -e media_network=true \
  -e "media_policy=$POLICY" -e "media_ticket=$TICKET" -e "media_ca=$CA"
```

OCI 显示 ManifestVerified 只代表清单和平台配置，完整层与来源证明仍按[介质核验](READINESS.md)执行。OSS/S3 记录最近一次实际读取，命中本地文件时不会刷新远端记录。库存按租户、存储类型和摘要计数，同一摘要在不同仓库的结果不能当作每个副本都已核验。远端和本地字节不可相加作为物理占用。Portal 不接收文件、URL 或凭据。

## 保护和恢复

- 每租户独立数据库。按存储类型和摘要原子领取任务。90 秒租约、流式处理每约 20 秒续约。失联后再次执行相同任务，过期接管递增代次，旧持有者不能提交。Busy 时 Ansible 最多重试 50 次，仍繁忙则查看现有任务再重试。无常驻远程调度。
- 文件先写租户卷内 staging，再在锁定任务行时原子硬链接到 sha256。重启可复核未登记的已发布文件。损坏文件禁止覆盖，失败后核对可信源和目录权限。临时卷用于进程临时文件，归档暂存和发布须在同一文件系统。异常退出遗留的暂存文件须单独核查。
- 核验记录超过一小时归入待复核。冻结计划与归档、镜像和载荷摘要在同一数据库事务中记录。旧计划迁移时补录可识别的摘要，不能据此恢复旧授权。审批、派单和执行检查点复核引用。未到达的介质也可先登记保护，引用与可执行性分别判断。
- 备份包含账本与引用，文件须独立保全。恢复后先核对卷归属和每项所需内容。当前无自动删除、引用释放或客户仓库清理。现场仍需验证 StorageClass、SELinux、SCC、跨节点文件一致性、共享数据库访问与故障切换。
