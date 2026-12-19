# 独立 Operator 构建与离线验收

[操作指南](OPERATIONS.md#独立-operator-与-bundle) · [状态机](OPERATOR.md) · [路线图](ROADMAP.md)

## 交付范围

Linux 镜像默认推荐 AMD64，同时适配 ARM64。Operator 与 Bundle 按 [AEVP 架构基线](../src/architecture.json)核对 Podman 宿主机与构建结果。Standalone 的[数据库专项验证](STANDALONE.md#双架构专项验证)独立执行。

独立控制器使用 [UBI 10 与 Node.js 22](../packaging/Containerfile)，应用层只复制协调代码、目录快照和合成数据。它不运行 Portal、PostgreSQL 或 Ansible 执行队列。运行状态由 Kubernetes 保存。OLM Classic 的 [CSV 模板](../packaging/csv.yaml.j2) 声明 11 类用户资源及 2 类内部记录，均为 v1alpha1。镜像开发版为 0.2.0-dev，通道 alpha。

| 入口 | 适用场景 |
| --- | --- |
| [simulate.yml](../simulate.yml) | 固定样例的模拟审批、成功与失败回放 |
| [portal.yml](../portal.yml) 的 Operator 模式 | 本机 Portal 使用临时控制面核对平台状态 |
| [verify-operator.yml](../verify-operator.yml) | 生成和验证独立控制器 Bundle，按需构建两个本地镜像 |
| [verify-apiserver.yml](../verify-apiserver.yml) 加 test_manager | 通过临时 API Server 验证 CSV 权限和协调结果 |
| [review-operator.yml](../review-operator.yml) | 离线生成审批数据，不访问集群 |
| [verify-supply-chain.yml](../verify-supply-chain.yml) | 生成并复核本地 OCI 归档签名和 SBOM |
| [verify-enterprise.yml](../verify-enterprise.yml) | [连续采集与应用角色防删除、共享账本、OIDC](ENTERPRISE.md) |
| [archive.yml](../archive.yml) | [独立存储与 OSS WORM 策略模拟](ENTERPRISE.md#独立存储与-oss-worm) |
| [rehearse-release.yml](../rehearse-release.yml) | [手动发行预演及模拟审批](ENTERPRISE.md#发行签名准备) |
| [verify-audit.yml](../verify-audit.yml) | 独立复验脱敏审计快照 |
| [verify-release.yml](../verify-release.yml) | 离线演练 Cosign 清单签名和 SPDX 证明 |
| [verify-certification.yml](../verify-certification.yml) | 根据两个镜像摘要渲染并复验候选清单，生成认证准备记录 |

## 从源码准备

在仓库根目录使用普通用户、Python 3.11–3.13、Node.js 22 或 24 和 OpenSSL。以下首次准备需要访问 Python 包源和 GitHub Releases。完整 API 回归支持 Linux AMD64、Linux ARM64 和 macOS ARM64，使用仓库锁定的 envtest 1.33.0。所有本机探针只用回环地址，测试不读用户 kubeconfig。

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

仅支持 OwnNamespace。控制器每次请求重读本命名空间投射的 ServiceAccount 令牌和 CA。Role 允许对 11 类 CR 执行 list、对 status 执行 update，读取 aevp-approvals 与 aevp-reviewers 两个 ConfigMap，对两类内部记录仅允许 get/create，创建 Lease 并读取和更新指定的选主锁。没有 Secret、节点、SCC、CRD 管理或跨命名空间权限。Kubernetes [RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) 无法按名称限制顶层 create，Lease 创建权限覆盖本命名空间。请使用专用命名空间。标签过滤是应用约束，无法限制 list 权限。

[协调器](../operator/manager.cjs) 按 `aevp.sammzhu.github.io/managed=true` 分页读取，仅接受 Simulation。整条引用链都需标记。跳过删除中的资源，状态写回携带 UID 和 resourceVersion，冲突后重新读取。合成 ACM 快照使用演练时间，审批有效期用实际 UTC 时间。

| 资源 | 核对目标 |
| --- | --- |
| Assessment、InstallationPlan、ValidationRun、EvidenceReport | 根据验证任务核对评估和安装计划。批准后先 Running，默认下一轮重新核对再模拟完成，可选等待外部模拟回执。报告保留原 UID，liveEvidence=false 且 verdict=NOT_TESTED |
| AEVPPlatform、PlatformIntegration、CredentialBinding | 核对 fleet、delivery、automation 的归属、唯一性和凭据引用。只识别 fixture-组件名，不读取 Secret。Native 不要求凭据 |
| PlatformHealthCheck、PlatformInitialization | 核对完整的集成引用、健康对象与 activePlan。CSV 的全零初始化摘要特意演示阻断。以平台 status.activePlan 创建新的初始化对象，独立批准后记录完成的步骤 |
| ApplicationDelivery、ApplicationRelease | 只接受 [storefront](../gitops/storefront.json) 合成输入，发布绑定验证任务 UID。交付与发布对象的 UID 和 spec 参与运行审批摘要。只有已成功且摘要一致的同一任务可模拟 Healthy，不访问 Git、ACM 或 Argo CD |

## 实名审批与独立归档

**升级前先停止发起新作业，完成或取消旧的 Running 任务。** #9 的未签名条目将被判为 Invalid，旧 ExecutionRequest 没有 runName，不能交给本轮适配器。保留历史记录，为需要重试的任务创建新对象并重新核对摘要。不要在新旧控制器混跑期间恢复审批。

1. 管理员在安装命名空间建立独立 ConfigMap `aevp-reviewers`。每个 data 键是审核账号（1–127 位字母、数字、点、下划线、短横线，首字符为字母或数字），值为该账号专属的 RSA 3072 位或更强的 SPKI 公钥 PEM。管理员须通过受信渠道核验人和公钥的对应关系。禁止共享密钥，不给审核人和控制器维护公钥的权限。移除账号或轮换公钥后，旧签名无法继续通过复核。
2. `tests/review.yml` 的 review_demo 为 true，会临时生成密钥并销毁。示例输出未受信。在授权的离线实验中，复制示例到仓库外，改为 review_demo 为 false，设置 reviewer、review_source_uid（当前 aevp-approvals 的 metadata.uid）、review_key（仓库外 0400 或 0600 的无口令实验 RSA 私钥绝对路径）、当前 target、review_digest 和 review_action。不要把密钥正文放进变量。使用以下命令，输入配置文件的绝对路径。

```sh
read -r REVIEW_FILE
ansible-playbook -i localhost, review-operator.yml -e "@$REVIEW_FILE"
```

3. 控制器验签后才使用决定。签名绑定账号、审批源 UID、命名空间、目标类型与 UID、摘要、行动与时间。ApprovalRecord 记录验签账号和公钥指纹，未通过的条目不记为已认证审核人。账号以管理员登记为准，尚未联邦对接企业 IdP。注意审批有效期内相同条目可能被重放，授权人员仍须限制 ConfigMap 更新权限。
4. 运行带 test_manager 的 API 回归会启用仅限 operator-lab 的[合成审计策略](../packaging/audit-policy.yaml)。[Kubernetes 审计](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/)的 RequestResponse 原始日志仅留在临时目录，禁止照搬到客户集群。离线归档从空配置开始，按更新顺序保留审计 ID、调用身份、有效身份、时间和摘要，对每个目标追踪最近一次改变该条目的提交者。sameIdentity 为 false 时复核签名人、代理提交、冒用或无效条目。其他人的无关更新不改变原提交人。缺少关联版本或条目摘要不符时归档失败。
5. 查找 Ansible 输出的 Verified independent offline audit at，复制后面的绝对目录。临时控制面退出后，独立一次性密钥签署脱敏 audit.json，输出 audit.sig 和 archive.pem。用以下命令自检。独立交接时将 trusted_public_key 改为通过可信渠道保存的公钥路径。

```sh
read -r AUDIT_DIR
ansible-playbook -i localhost, verify-audit.yml -e "audit_path=$AUDIT_DIR" -e "trusted_public_key=$AUDIT_DIR/archive.pem"
```

每次回归生成单独目录。CI 仅保留合成审计快照、签名和公钥 7 天。快照可以独立验签。另见[持续归档回归](ENTERPRISE.md#复核持续归档)，覆盖应用角色防删除和重启校验。未提供外部留存锁、企业时间戳或 WORM 存储。原始日志未归档。实际部署需要独立采集端、外部签名密钥、留存与恢复策略。

## AAP 离线对账

[适配器](../executor/aap.py) 通过 [回环模拟器](../integration/aap_mock.py) 验证 `/api/controller/v2/` 下的模板启动、作业分页检索、详情和取消。执行入口为上面的 verify-apiserver.yml 加 test_manager。固定模板 7 只传作业、请求、计划、命名空间和运行标识，不收真实凭据，禁用代理和重定向。接入真实环境前须按 [AAP 模板变量规则](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.5/html-single/using_automation_execution/index) 核对调查问卷或启动变量、权限和实际响应字段。

- 启动前按 runName 回读 ValidationRun，验证目标 UID、托管标签、审批引用、作业键、计划、请求 UID、运行状态及有效期。过期、取消、替换、缺少回写绑定时不启动。模拟执行器角色可按名称读取同命名空间任意 ValidationRun，不可列举或修改它们。
- 默认单机 SQLite 账本按 jobID 占位后才启动。重建适配器仍复用同一文件。响应丢失后只查询，匹配同一模板和完整变量，多个结果或字段漂移阻断。首次查不到时等待下一轮，超过 20 页停止。持续无结果时须人工核对远端作业，禁止通过删除账本强制重发。撤销后请求取消，迟到成功不覆盖撤销。
- 回归覆盖并发、丢响应、暂不可见、歧义、取消、替换和回执写回。测试结束删除实验账本。[PostgreSQL 共享账本](ENTERPRISE.md#aap-共享账本)另测同机多进程竞争、流复制、只读窗口阻断和备用库提升后的丢响应接管。现场仍需 HTTPS、独立令牌、多主机容灾验收、受控重试、定时轮询和 AAP 实机验收。跨系统操作无法由本机账本保证恰好一次。

## 审批与接管

1. 管理员在隔离命名空间预置名为 `aevp-approvals` 的空 ConfigMap，并按[实名审批与独立归档](#实名审批与独立归档)配置公钥。按 [reviewer Role](../packaging/reviewer.yaml) 单独授权指定审核身份。Bundle 不自动授予审核权。避免让资源提交人兼任审批人，限制其他主体对该 ConfigMap 的写权限。审计与审批分开存储，详见[审批审计与执行回执](#审批审计与执行回执)。
2. 审核人核对 ValidationRun.status.planDigest 或 PlatformInitialization.spec.planDigest。用 [示例输入](../tests/review.yml) 练习，实际实验使用上文的个人配置。支持 Approve、Reject、Revoke。生成命令只打印一项 data 映射，不更新集群。

```sh
ansible-playbook -i localhost, review-operator.yml -e @tests/review.yml
```

3. 在授权环境由审核人按 resourceVersion 更新 ConfigMap 的单个 data 项，保留其他 UID 的记录。键为目标 UID，值是包含命名空间、kind、UID、计划摘要、决定、审核人、审批源 UID、签名和 UTC 时间的 JSON 字符串。批准默认有效 10 分钟，控制器最多接受 15 分钟。无记录或审批过期时不会启动。驳回或撤销会关闭对应请求。Running 期间审批丢失、过期、撤销或计划变化会取消模拟任务。终态不因迟来的审批重开。重试需新建对象并重新审核。模拟撤销无法撤回已完成的外部操作。
4. 两副本 RollingUpdate，使用 [Lease](../operator/election.cjs) aevp-operator 选主，完成一轮后等待 5 秒。竞争者须连续观察同一版本至少 30 秒才可接管，更新采用乐观并发控制。主副本在本地 18 秒写入窗口内每次写入前检查持有者和 Lease UID。遇到同名外来锁时停止协调，不删除或覆盖。测试以真实 API、两个进程和加速单调时钟验证竞争与接管。选主与 CR 状态更新不构成跨资源事务，不能保证外部副作用只发生一次。
5. Pod 不固定 UID，不要求 anyuid 或 privileged。使用 RuntimeDefault、只读根目录、禁止提权并丢弃全部 capabilities。8081 上 /livez 表示进程存活，/readyz 要求 45 秒内成功完成协调或备用轮询，不能用来判断谁是主副本。排障先查 Lease、ServiceAccount、Role、13 份 CRD、ConfigMap 和 API 连通性。

## 审批审计与执行回执

在上面的 verify-apiserver.yml 命令加上 `-e test_manager=true` 即可演练。它在临时控制面分别扮演审核人、控制器和模拟执行器，覆盖 403、409、422、重启接管和迟到回执。临时环境退出后清除。独立部署时，这两类资源随 Kubernetes 存储持久化，未写入 Portal 数据库。

- 控制器在使用审批前创建 [ApprovalRecord](../packaging/records/approvalrecords.yaml)。按命名空间、目标 UID 和类型、计划摘要、ConfigMap UID 与版本、条目散列和判定结果生成确定性名称。同一观察重试不加行。记录时间取 API 的 creationTimestamp。无审批时只有运行中丢失审批才记录 Pending。审批过期、无效、拒绝与撤销有独立结果。只保留摘要，不复制原文。写入失败或同名内容冲突时阻断推进。
- 查证时按目标 UID、planDigest 和 sourceVersion 关联审批源及 Kubernetes 审计日志。记录反映控制器在可评估阶段观察到的状态，轮询之间被覆盖的修改可能遗漏。同一 ConfigMap 中其他条目修改也会产生新版本。不能由 ConfigMap 推断真实审核人。请单独保留 API 审计和外部归档，限制内部资源的创建、删除及 status 写权限。集群管理员仍可删除对象。两类记录均不跟随任务删除，没有自动回收，删除命名空间或 CRD 前须另行归档。Portal 备份不包含它们。
- 默认 ValidationRun 在批准后继续内置模拟。独立控制器支持在创建时设置 `spec.executor: ExternalSimulation`，不可中途切换，执行方式参与审批摘要。等待 Running 后，控制器重新检查目标版本、审批和 Lease，再按命名空间与运行 UID 创建唯一 [ExecutionRequest](../packaging/records/executionrequests.yaml)。作业键 jobID 还绑定计划摘要。重启、响应丢失或创建冲突后只接受匹配内容，记录请求 UID 后不自动补建丢失的请求。
- [模拟执行器 Role](../packaging/executor.yaml) 未自动绑定。独立测试身份可读请求、按名称读取 ValidationRun 和写回 ExecutionRequest.status。以 jobID 去重，一次写入 requestUID、jobID 与 outcome（Succeeded 或 Failed），附最新 resourceVersion。回执一旦写入就不能删除或改判。无回执时保持 WaitingForReceipt，过期或撤销后取消，错误身份按失败处理，迟到结果不重开终态。结果仍为 NOT_TESTED。
- [AAP 离线对账](#aap-离线对账)使用真实 HTTP 回环测试与本机持久化，未部署常驻外部执行器。请求并非执行真实变更的授权。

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

## 发行签名演练

完整流程从[发行预演入口](ENTERPRISE.md#发行签名准备)开始。以下是已有构建及供应链证据后的分步复验，需在 Git 工作副本运行。

先给 verify-operator.yml 添加 `-e build_images=true`，完成后再运行 verify-supply-chain.yml。第一次联网下载并核对 [Cosign 3.1.7](https://github.com/sigstore/cosign/releases/tag/v3.1.7)，离线时预置相应平台的可执行文件 `.ansible/cosign-3.1.7` 并省略 download_assets。签名演练支持 Linux amd64、Linux arm64 和 macOS arm64。

```sh
ansible-playbook -i localhost, verify-release.yml -e download_assets=true
```

- [演练入口](../verify-release.yml) 先复核原始签名、归档和 SBOM，提取两个 OCI manifest 的原始字节。使用独立临时 Cosign 密钥执行 sign-blob、attest-blob 和对应验签，检查证明内的 subject、摘要和完整 SPDX 内容，拒绝交叉签名。CI 无发布权限，不请求 OIDC。演练关闭公共透明日志和时间戳服务，降低的验证阈值仅限离线临时密钥。
- 在 `artifacts/operator/release/` 检查两份 manifest、两份镜像配置、镜像与证明及计划的 Sigstore 文件、cosign.pub 和 gate.json。需要按已有摘要验收时，通过额外变量文件传入 expected_digests 映射，必须同时提供 manager 和 bundle 两个 `sha256:…` 值并完全匹配。只接受本次命令成功且 offlineVerification 为 PASS 的结果。releaseAuthorized 和 published 始终为 false，registryContent 为 NOT_VERIFIED。
- [KMS 与工作流 OIDC 签名预演](ENTERPRISE.md#发行签名准备)产生经一次性密钥签名的 signing-plan.json，测试拒绝授权标志被替换及信任策略漂移。
- 正式发布前，受保护的标签流水线需独立审批、重建发行 CSV、逐架构核对远端摘要和 SBOM、由 KMS 或可信 OIDC 身份执行[注册表镜像签名](https://docs.sigstore.dev/cosign/signing/signing_with_containers/)，并按发行信任策略[验签](https://docs.sigstore.dev/cosign/verifying/verify/)和复核证明。离线 blob 证明不等同于注册表签名。演练拒绝 publish、signing_key 和远端目标，仅为后续正式流水线准备证据。

## 多架构索引

常规 CI 和手动预演在 [GitHub 原生运行器](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) 分别运行 Linux amd64 与 arm64 的 rehearse-release.yml。范围限 Operator manager 和 OLM Bundle。单机预演仅生成当前平台的一套证据。工作流汇总作业下载同一提交的 operator-arch-amd64 与 operator-arch-arm64，核对预检签名、镜像配置、架构、清单和 SPDX 摘要，拒绝混用提交、交换架构或替换配置。每套公钥与证据一起传递，只用于离线一致性检查。

在同一提交的 Git 工作副本离线复验时，先将上述两个产物分别解压至 `artifacts/multiarch/operator-arch-amd64/` 和 `artifacts/multiarch/operator-arch-arm64/`。各目录下应直接包含 release 和 supply-chain。需先缓存 Cosign，首次联网准备时可追加 `-e download_assets=true`。PR 工作流使用 GitHub 创建的临时合并提交，普通分支验收请选择 push 产物并核对 HEAD。

```sh
ansible-playbook -i localhost, verify-multiarch.yml
```

查看 artifacts/multiarch 下的 manager.index.json、bundle.index.json 和 index-plan.json。CI 的 operator-indexes 提供相同文件。它们只包含索引和检查计划，未上传镜像层。检查计划使用占位仓库，按架构列出 Preflight 容器检查。发行前需重新渲染正式 CSV、核对注册表中的子清单和索引摘要，并执行正式签名及安装升级验收。

## 认证证据

首次在联网准备机缓存 [Red Hat Preflight 1.23.0](https://github.com/redhat-openshift-ecosystem/openshift-preflight/releases/tag/1.23.0)。每次核对 SHA-256 后仅运行 container、operator 帮助命令及架构参数检查，不提交认证。

```sh
ansible-playbook -i localhost, preflight-tools.yml -e download_assets=true
```

已有工具时去掉 download_assets。下方命令增加 `-e check_preflight_tools=true` 可将工具版本、摘要和 HELP_ONLY 写入计划。未启用时为 NOT_CHECKED。发行演练的 preflight.json 是模拟审批记录，Red Hat CLI 检查状态请看 certification-plan.json。

使用已准备的 SDK 和虚拟环境，从仓库根目录运行下列命令。示例摘要与仓库均为合成输入。将两个参数换成受控仓库的运行镜像和 Bundle 摘要后，可生成对应的准备计划。

```sh
ansible-playbook -i localhost, verify-certification.yml -e operator_image=example.invalid/aevp/manager@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa -e operator_bundle=example.invalid/aevp/bundle@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
```

默认流程校验两个不同的 SHA-256 引用、重新渲染候选 CSV、执行 SDK 与权限检查，生成 `artifacts/operator-candidate/certification-plan.json`。其中包含 13 份 CRD、CSV 和 annotations 的摘要。CI 保留合成计划、候选清单、签名材料、SBOM 和开发检查报告 7 天。它未下载远端 Bundle 或证明远端内容匹配。发行前需要核对仓库清单、签名及 SBOM。

在明确授权的联网准备机上，使用上述缓存的固定版本 Preflight 可执行文件和公开可拉取的真实运行镜像时，可在上述命令追加 `-e run_container_preflight=true`。此入口清空继承的凭据环境，使用新目录执行容器检查，不提交结果。CLI_EXIT_0 只记录进程退出状态，须复核结果目录。需要登录的镜像、连接 OpenShift 的 Operator 检查及向 Red Hat 提交均不在本轮自动化范围内。

## 送审前检查

| 检查 | 当前证据或后续要求 |
| --- | --- |
| 软件许可与来源 | 基础镜像锁定摘要，/licenses/rpm 指向 RPM 许可目录。仓库尚无 AEVP 产品许可，需权利人确定文本并纳入运行镜像，复核第三方声明与合作伙伴身份 |
| 镜像与 Bundle | 为发行版确定唯一版本、厂商和支持信息，按架构构建、扫描、签名，保留 SBOM 与注册表摘要。开发标签及 localhost 引用不能送审 |
| 权限 | 临时 API Server 使用 TokenRequest、真实 Role 和 RoleBinding，验证越权 403、冲突 409、重启与报告绑定。它未执行 OpenShift SCC 准入 |
| 现场 | 在获授权且已修补的 OpenShift 上核实 OLM 和 [SCC](https://docs.redhat.com/en/documentation/openshift_container_platform/4.19/html/authentication_and_authorization/managing-pod-security-policies)，确认实际分配 UID、令牌轮换、安装、升级、卸载及数据保留。单独审查 CatalogSource、OperatorGroup 和 InstallPlan |
| 正式检查 | 在授权环境按 [Red Hat 认证指南](https://docs.redhat.com/en/documentation/red_hat_software_certification/2026/) 和 [Preflight](https://github.com/redhat-openshift-ecosystem/openshift-preflight) 检查发行镜像，并运行 Operator 认证流水线。当前无提交、无正式认证结论 |
