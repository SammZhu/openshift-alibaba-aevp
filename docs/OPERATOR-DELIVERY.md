# 独立 Operator 构建与离线验收

[操作指南](OPERATIONS.md#独立-operator-与-bundle) · [状态机](OPERATOR.md) · [路线图](ROADMAP.md)

## 交付范围

独立控制器使用 [UBI 10 与 Node.js 22](../packaging/Containerfile)，应用层只复制协调代码、目录快照和合成数据。它不运行 Portal、PostgreSQL 或 Ansible 执行队列。运行状态由 Kubernetes 保存。OLM Classic 的 [CSV 模板](../packaging/csv.yaml.j2) 声明 11 类用户资源及 2 类内部记录，均为 v1alpha1。镜像开发版为 0.2.0-dev，通道 alpha。

| 入口 | 适用场景 |
| --- | --- |
| [simulate.yml](../simulate.yml) | 固定样例的模拟审批、成功与失败回放 |
| [portal.yml](../portal.yml) 的 Operator 模式 | 本机 Portal 使用临时控制面核对平台状态 |
| [verify-operator.yml](../verify-operator.yml) | 生成和验证独立控制器 Bundle，按需构建两个本地镜像 |
| [verify-apiserver.yml](../verify-apiserver.yml) 加 test_manager | 通过临时 API Server 验证 CSV 权限和协调结果 |
| [review-operator.yml](../review-operator.yml) | 离线生成审批数据，不访问集群 |
| [verify-supply-chain.yml](../verify-supply-chain.yml) | 生成并复核本地 OCI 归档签名和 SBOM |
| [verify-certification.yml](../verify-certification.yml) | 根据两个镜像摘要渲染并复验候选清单，生成认证准备记录 |

## 从源码准备

在仓库根目录使用普通用户、Python 3.11–3.13、Node.js 22 或 24 和 OpenSSL。以下首次准备需要访问 Python 包源和 GitHub Releases。完整 API 回归支持 Linux amd64 和 macOS arm64，使用仓库锁定的 envtest 1.33.0。所有本机探针只用回环地址，测试不读用户 kubeconfig。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.txt
ansible-playbook -i localhost, verify-operator.yml -e download_assets=true
ansible-playbook -i localhost, verify-apiserver.yml -e download_assets=true -e test_manager=true
```

[Operator SDK 1.42.3](../packaging/sdk.yml) 按平台校验 SHA-256。离线机可预置同架构的 `.ansible/operator-sdk-1.42.3`、`.ansible/envtest/envtest-v1.33.0-<系统>-<架构>.tar.gz` 及依赖，SDK 文件需可执行。按顺序复验，第一条生成第二条需要的 Bundle。

```sh
ansible-playbook -i localhost, verify-operator.yml
ansible-playbook -i localhost, verify-apiserver.yml -e test_manager=true
```

Bundle 位于 `artifacts/operator/bundle/`，包含 manifests 下的 CSV、来自 config/crd 与 packaging/records 的 13 份 CRD 及 metadata 下的 annotations.yaml。校验会拒绝额外文件、集群级授权、Secret 读取、特权容器、主机网络及镜像引用漂移。SDK 运行 [bundle validate](https://v1-42-x.sdk.operatorframework.io/docs/cli/operator-sdk_bundle_validate/) 的 operatorframework 套件。SDK 会提示两类内部记录没有用户示例，CSV 将其标为内部资源，避免用户自行创建。若目录有旧文件，请保留旧输出并使用干净工作区重新生成。

## 构建镜像

准备机需有 rootless Podman、可用的子 UID/GID 和 UBI 10 仓库访问权限。x86 主机需支持 x86-64-v3。首次构建还需下载 RPM，镜像构建不属于断网回归。先完成上方 SDK 准备，随后执行以下命令。

```sh
ansible-playbook -i localhost, verify-operator.yml -e build_images=true
```

- `localhost/aevp-operator:0.2.0-dev` 是运行镜像。默认用户 1001，测试以 UID 45678 和组 0 启动入口自检，禁用网络、可写根目录和额外能力。缺少 ServiceAccount 时常驻入口必须退出。
- `localhost/aevp-operator-bundle:0.2.0-dev` 由 [scratch 清单镜像](../packaging/bundle.Containerfile) 承载元数据，不能作为容器服务运行。开发 CSV 引用 localhost，不能直接用于远端安装。
- `artifacts/operator/readiness.json` 记录最近一次成功构建的两个镜像 ID 和未验收项。它仅证明本地镜像检查，不能替代本次任务的退出状态、注册表摘要或认证结果。

已有受控仓库的运行镜像摘要后，输入完整的 `registry/namespace/name@sha256:…`，在独立目录 `artifacts/operator-candidate/bundle/` 复核 CSV。此操作不拉取、发布或认证候选镜像，不能同时传 build_images。CI 仅使用 example.invalid 的合成值验证替换逻辑。

```sh
read -r AEVP_OPERATOR_IMAGE
ansible-playbook -i localhost, verify-operator.yml -e "operator_image=$AEVP_OPERATOR_IMAGE"
```

## 权限与运行行为

仅支持 OwnNamespace。控制器每次请求重读本命名空间投射的 ServiceAccount 令牌和 CA。Role 允许对 11 类 CR 执行 list、对 status 执行 update，读取指定审批 ConfigMap，对两类内部记录仅允许 get/create，创建 Lease 并读取和更新指定的选主锁。没有 Secret、节点、SCC、CRD 管理或跨命名空间权限。Kubernetes [RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) 无法按名称限制顶层 create，Lease 创建权限覆盖本命名空间。请使用专用命名空间。标签过滤是应用约束，无法限制 list 权限。

[协调器](../operator/manager.cjs) 按 `aevp.sammzhu.github.io/managed=true` 分页读取，仅接受 Simulation。整条引用链都需标记。跳过删除中的资源，状态写回携带 UID 和 resourceVersion，冲突后重新读取。合成 ACM 快照使用演练时间，审批有效期用实际 UTC 时间。

| 资源 | 核对目标 |
| --- | --- |
| Assessment、InstallationPlan、ValidationRun、EvidenceReport | 根据验证任务核对评估和安装计划。批准后先 Running，默认下一轮重新核对再模拟完成，可选等待外部模拟回执。报告保留原 UID，liveEvidence=false 且 verdict=NOT_TESTED |
| AEVPPlatform、PlatformIntegration、CredentialBinding | 核对 fleet、delivery、automation 的归属、唯一性和凭据引用。只识别 fixture-组件名，不读取 Secret。Native 不要求凭据 |
| PlatformHealthCheck、PlatformInitialization | 核对完整的集成引用、健康对象与 activePlan。CSV 的全零初始化摘要特意演示阻断。以平台 status.activePlan 创建新的初始化对象，独立批准后记录完成的步骤 |
| ApplicationDelivery、ApplicationRelease | 只接受 [storefront](../gitops/storefront.json) 合成输入，发布绑定验证任务 UID。交付与发布对象的 UID 和 spec 参与运行审批摘要。只有已成功且摘要一致的同一任务可模拟 Healthy，不访问 Git、ACM 或 Argo CD |

## 审批与接管

1. 管理员在隔离命名空间预置名为 `aevp-approvals` 的空 ConfigMap。按 [reviewer Role](../packaging/reviewer.yaml) 单独授权指定审核身份。Bundle 不自动授予审核权。避免让资源提交人兼任审批人，限制其他主体对该 ConfigMap 的写权限。审计与审批分开存储，详见[审批审计与执行回执](#审批审计与执行回执)。
2. 审核人核对 ValidationRun.status.planDigest 或 PlatformInitialization.spec.planDigest。用 [示例输入](../tests/review.yml) 练习，再以受信 API 返回的当前目标快照替换 target，填写独立核对的 review_digest 和 review_action。支持 Approve、Reject、Revoke。生成命令只打印一项 data 映射，不更新集群。

```sh
ansible-playbook -i localhost, review-operator.yml -e @tests/review.yml
```

3. 在授权环境由审核人按 resourceVersion 更新 ConfigMap 的单个 data 项，保留其他 UID 的记录。键为目标 UID，值是包含命名空间、kind、UID、计划摘要、决定和 UTC 时间的 JSON 字符串。批准默认有效 10 分钟，控制器最多接受 15 分钟。无记录或审批过期时不会启动。驳回或撤销会关闭对应请求。Running 期间审批丢失、过期、撤销或计划变化会取消模拟任务。终态不因迟来的审批重开。重试需新建对象并重新审核。模拟撤销无法撤回已完成的外部操作。
4. 两副本 RollingUpdate，使用 [Lease](../operator/election.cjs) aevp-operator 选主，完成一轮后等待 5 秒。竞争者须连续观察同一版本至少 30 秒才可接管，更新采用乐观并发控制。主副本在本地 18 秒写入窗口内每次写入前检查持有者和 Lease UID。遇到同名外来锁时停止协调，不删除或覆盖。测试以真实 API、两个进程和加速单调时钟验证竞争与接管。选主与 CR 状态更新不构成跨资源事务，不能保证外部副作用只发生一次。
5. Pod 不固定 UID，不要求 anyuid 或 privileged。使用 RuntimeDefault、只读根目录、禁止提权并丢弃全部 capabilities。8081 上 /livez 表示进程存活，/readyz 要求 45 秒内成功完成协调或备用轮询，不能用来判断谁是主副本。排障先查 Lease、ServiceAccount、Role、13 份 CRD、ConfigMap 和 API 连通性。

## 审批审计与执行回执

在上面的 verify-apiserver.yml 命令加上 `-e test_manager=true` 即可演练。它在临时控制面分别扮演审核人、控制器和模拟执行器，覆盖 403、409、422、重启接管和迟到回执。临时环境退出后清除。独立部署时，这两类资源随 Kubernetes 存储持久化，未写入 Portal 数据库。

- 控制器在使用审批前创建 [ApprovalRecord](../packaging/records/approvalrecords.yaml)。按命名空间、目标 UID 和类型、计划摘要、ConfigMap UID 与版本、条目散列和判定结果生成确定性名称。同一观察重试不加行。记录时间取 API 的 creationTimestamp。无审批时只有运行中丢失审批才记录 Pending。审批过期、无效、拒绝与撤销有独立结果。只保留摘要，不复制原文。写入失败或同名内容冲突时阻断推进。
- 查证时按目标 UID、planDigest 和 sourceVersion 关联审批源及 Kubernetes 审计日志。记录反映控制器在可评估阶段观察到的状态，轮询之间被覆盖的修改可能遗漏。同一 ConfigMap 中其他条目修改也会产生新版本。不能由 ConfigMap 推断真实审核人。请单独保留 API 审计和外部归档，限制内部资源的创建、删除及 status 写权限。集群管理员仍可删除对象。两类记录均不跟随任务删除，没有自动回收，删除命名空间或 CRD 前须另行归档。Portal 备份不包含它们。
- 默认 ValidationRun 在批准后继续内置模拟。独立控制器支持在创建时设置 `spec.executor: ExternalSimulation`，不可中途切换，执行方式参与审批摘要。等待 Running 后，控制器重新检查目标版本、审批和 Lease，再按命名空间与运行 UID 创建唯一 [ExecutionRequest](../packaging/records/executionrequests.yaml)。作业键 jobID 还绑定计划摘要。重启、响应丢失或创建冲突后只接受匹配内容，记录请求 UID 后不自动补建丢失的请求。
- [模拟执行器 Role](../packaging/executor.yaml) 未自动绑定。独立测试身份只能读请求和写回 status。以 jobID 去重，一次写入 requestUID、jobID 与 outcome（Succeeded 或 Failed），附最新 resourceVersion。回执一旦写入就不能删除或改判。无回执时保持 WaitingForReceipt，过期或撤销后取消，错误身份按失败处理，迟到结果不重开终态。结果仍为 NOT_TESTED。
- 仅提供模拟协议和测试应答端，未部署常驻外部执行器。请求并非执行真实变更的授权。接入 AAP 等系统前还要实现接收端持久去重、撤销传播、超时和实际状态对账，不能从请求唯一性推导外部操作恰好执行一次。

## 镜像签名与 SBOM

先按“构建镜像”完成本地构建。准备 OpenSSL 3、tar 和 rootless Podman。第一次从 [Syft 1.58.0](https://github.com/anchore/syft/releases/tag/v1.58.0) 下载工具，按平台核对 SHA-256。断网时预置相应的 `.ansible/syft_1.58.0_<系统>_<架构>.tar.gz`，例如 linux_amd64 或 darwin_arm64，省略 download_assets。

```sh
ansible-playbook -i localhost, verify-supply-chain.yml -e download_assets=true
ansible-playbook -i localhost, verify-supply-chain.yml -e verify_only=true -e "trusted_public_key=$PWD/artifacts/operator/supply-chain/public.pem"
```

1. 第一条按 readiness.json 的本地镜像 ID 导出两个 OCI 归档到 artifacts/operator/archives。用 [Syft](https://oss.anchore.com/docs/guides/sbom/scan-targets/) 扫描各自的归档，在 artifacts/operator/supply-chain 生成 SPDX 和 CycloneDX JSON，核对根镜像摘要及运行镜像的 nodejs 包。scratch Bundle 可能只有镜像条目。此处不做漏洞扫描。
2. 独立复算清单、配置、各层和归档摘要。每个镜像的 JSON 声明绑定角色、配置、manifest、归档和两个 SBOM 的 SHA-256。使用 [OpenSSL](https://docs.openssl.org/3.0/man1/openssl-dgst/) 对声明作分离签名，默认临时 RSA 3072 测试密钥，结束清理私钥。自动拒绝签名互换、错误公钥、归档或 SBOM 被修改。重复生成会覆盖上次输出，先保存要复核的整套文件。
3. 第二条在原目录只复验，无需 Podman 或 Syft。随包公钥仅用于自检。独立验收时从可信渠道取得公钥，将 trusted_public_key 换成它的绝对路径。需要稳定的离线测试密钥时，生成命令可追加 `-e signing_key=/绝对路径/测试私钥`，只允许仓库外权限 0400 或 0600 的普通文件，使用无口令测试 RSA PEM，不能传入密钥内容。不要在 PR 中使用发行密钥。
4. CI 仅上传签名声明、签名、SBOM、公钥及原有检查材料，不含归档或私钥。完整复验还需原始 tar 和 readiness.json。此流程只验证本地导出物，推送后的摘要可能变化。正式发布须单独在受控仓库按实际摘要签名、验证和归档。

## 认证证据

使用已准备的 SDK 和虚拟环境，从仓库根目录运行下列命令。示例摘要与仓库均为合成输入。将两个参数换成受控仓库的运行镜像和 Bundle 摘要后，可生成对应的准备计划。

```sh
ansible-playbook -i localhost, verify-certification.yml -e operator_image=example.invalid/aevp/manager@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa -e operator_bundle=example.invalid/aevp/bundle@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
```

默认流程校验两个不同的 SHA-256 引用、重新渲染候选 CSV、执行 SDK 与权限检查，生成 `artifacts/operator-candidate/certification-plan.json`。其中包含 13 份 CRD、CSV 和 annotations 的摘要。CI 保留合成计划、候选清单、签名材料、SBOM 和开发检查报告 7 天。它未下载远端 Bundle 或证明远端内容匹配。发行前需要核对仓库清单、签名及 SBOM。

在明确授权的联网准备机上，使用经核验的 preflight 可执行文件和公开可拉取的真实运行镜像时，可在上述命令追加 `-e run_container_preflight=true`。此入口清空继承的凭据环境，使用新目录执行容器检查，不提交结果。CLI_EXIT_0 只记录进程退出状态，须复核结果目录。需要登录的镜像、连接 OpenShift 的 Operator 检查及向 Red Hat 提交均不在本轮自动化范围内。

## 送审前检查

| 检查 | 当前证据或后续要求 |
| --- | --- |
| 软件许可与来源 | 基础镜像锁定摘要，/licenses/rpm 指向 RPM 许可目录。仓库尚无 AEVP 产品许可，需权利人确定文本并纳入运行镜像，复核第三方声明与合作伙伴身份 |
| 镜像与 Bundle | 为发行版确定唯一版本、厂商和支持信息，按架构构建、扫描、签名，保留 SBOM 与注册表摘要。开发标签及 localhost 引用不能送审 |
| 权限 | 临时 API Server 使用 TokenRequest、真实 Role 和 RoleBinding，验证越权 403、冲突 409、重启与报告绑定。它未执行 OpenShift SCC 准入 |
| 现场 | 在获授权且已修补的 OpenShift 上核实 OLM 和 [SCC](https://docs.redhat.com/en/documentation/openshift_container_platform/4.19/html/authentication_and_authorization/managing-pod-security-policies)，确认实际分配 UID、令牌轮换、安装、升级、卸载及数据保留。单独审查 CatalogSource、OperatorGroup 和 InstallPlan |
| 正式检查 | 在授权环境按 [Red Hat 认证指南](https://docs.redhat.com/en/documentation/red_hat_software_certification/2026/) 和 [Preflight](https://github.com/redhat-openshift-ecosystem/openshift-preflight) 检查发行镜像，并运行 Operator 认证流水线。当前无提交、无正式认证结论 |
