# 独立 Operator 构建与离线验收

[操作指南](OPERATIONS.md#独立-operator-与-bundle) · [状态机](OPERATOR.md) · [路线图](ROADMAP.md)

## 交付范围

独立控制器使用 [UBI 10 与 Node.js 22](../packaging/Containerfile)，应用层只复制协调代码、目录快照和合成数据。它不运行 Portal、PostgreSQL 或 Ansible 执行队列。运行状态由 Kubernetes 保存。OLM Classic 的 [CSV 模板](../packaging/csv.yaml.j2) 声明全部 11 类 v1alpha1 CRD。镜像开发版为 0.2.0-dev，通道 alpha。

| 入口 | 适用场景 |
| --- | --- |
| [simulate.yml](../simulate.yml) | 固定样例的模拟审批、成功与失败回放 |
| [portal.yml](../portal.yml) 的 Operator 模式 | 本机 Portal 使用临时控制面核对平台状态 |
| [verify-operator.yml](../verify-operator.yml) | 生成和验证独立控制器 Bundle，按需构建两个本地镜像 |
| [verify-apiserver.yml](../verify-apiserver.yml) 加 test_manager | 通过临时 API Server 验证 CSV 权限和协调结果 |
| [review-operator.yml](../review-operator.yml) | 离线生成审批数据，不访问集群 |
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

Bundle 位于 `artifacts/operator/bundle/`，包含 manifests 下的 CSV、与 config/crd 字节一致的11 份 CRD 及 metadata 下的 annotations.yaml。校验会拒绝额外文件、集群级授权、Secret 读取、特权容器、主机网络及镜像引用漂移。SDK 运行 [bundle validate](https://v1-42-x.sdk.operatorframework.io/docs/cli/operator-sdk_bundle_validate/) 的 operatorframework 套件。若目录有旧文件，请保留旧输出并使用干净工作区重新生成。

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

仅支持 OwnNamespace。控制器每次请求重读本命名空间投射的 ServiceAccount 令牌和 CA。Role 允许对 11 类 CR 执行 list、对 status 执行 update，读取指定审批 ConfigMap，创建 Lease 并读取和更新指定的选主锁。没有 Secret、节点、SCC、CRD 管理或跨命名空间权限。Kubernetes [RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) 无法按名称限制顶层 create，Lease 创建权限覆盖本命名空间。请使用专用命名空间。标签过滤是应用约束，无法限制 list 权限。

[协调器](../operator/manager.cjs) 按 `aevp.sammzhu.github.io/managed=true` 分页读取，仅接受 Simulation。整条引用链都需标记。跳过删除中的资源，状态写回携带 UID 和 resourceVersion，冲突后重新读取。合成 ACM 快照使用演练时间，审批有效期用实际 UTC 时间。

| 资源 | 核对目标 |
| --- | --- |
| Assessment、InstallationPlan、ValidationRun、EvidenceReport | 根据验证任务核对评估和安装计划。批准后先 Running，下一轮重新核对再模拟完成。报告保留原 UID，liveEvidence=false 且 verdict=NOT_TESTED |
| AEVPPlatform、PlatformIntegration、CredentialBinding | 核对 fleet、delivery、automation 的归属、唯一性和凭据引用。只识别 fixture-组件名，不读取 Secret。Native 不要求凭据 |
| PlatformHealthCheck、PlatformInitialization | 核对完整的集成引用、健康对象与 activePlan。CSV 的全零初始化摘要特意演示阻断。以平台 status.activePlan 创建新的初始化对象，独立批准后记录完成的步骤 |
| ApplicationDelivery、ApplicationRelease | 只接受 [storefront](../gitops/storefront.json) 合成输入，发布绑定验证任务 UID。交付与发布对象的 UID 和 spec 参与运行审批摘要。只有已成功且摘要一致的同一任务可模拟 Healthy，不访问 Git、ACM 或 Argo CD |

## 审批与接管

1. 管理员在隔离命名空间预置名为 `aevp-approvals` 的空 ConfigMap。按 [reviewer Role](../packaging/reviewer.yaml) 单独授权指定审核身份。Bundle 不自动授予审核权。避免让资源提交人兼任审批人，限制其他主体对该 ConfigMap 的写权限。拥有命名空间管理权的人仍可改变记录，当前没有不可篡改的审批审计。
2. 审核人核对 ValidationRun.status.planDigest 或 PlatformInitialization.spec.planDigest。用 [示例输入](../tests/review.yml) 练习，再以受信 API 返回的当前目标快照替换 target，填写独立核对的 review_digest 和 review_action。支持 Approve、Reject、Revoke。生成命令只打印一项 data 映射，不更新集群。

```sh
ansible-playbook -i localhost, review-operator.yml -e @tests/review.yml
```

3. 在授权环境由审核人按 resourceVersion 更新 ConfigMap 的单个 data 项，保留其他 UID 的记录。键为目标 UID，值是包含命名空间、kind、UID、计划摘要、决定和 UTC 时间的 JSON 字符串。批准默认有效 10 分钟，控制器最多接受 15 分钟。无记录或审批过期时不会启动。驳回或撤销会关闭对应请求。Running 期间审批丢失、过期、撤销或计划变化会取消模拟任务。终态不因迟来的审批重开。重试需新建对象并重新审核。此机制无外部执行器，无法撤回已完成的外部操作。
4. 两副本 RollingUpdate，使用 [Lease](../operator/election.cjs) aevp-operator 选主，完成一轮后等待 5 秒。竞争者须连续观察同一版本至少 30 秒才可接管，更新采用乐观并发控制。主副本在本地 18 秒写入窗口内每次写入前检查持有者和 Lease UID。遇到同名外来锁时停止协调，不删除或覆盖。测试以真实 API、两个进程和加速单调时钟验证竞争与接管。选主与 CR 状态更新不构成跨资源事务，不能保证外部副作用只发生一次。
5. Pod 不固定 UID，不要求 anyuid 或 privileged。使用 RuntimeDefault、只读根目录、禁止提权并丢弃全部 capabilities。8081 上 /livez 表示进程存活，/readyz 要求 45 秒内成功完成协调或备用轮询，不能用来判断谁是主副本。排障先查 Lease、ServiceAccount、Role、11 份 CRD、ConfigMap 和 API 连通性。

## 认证证据

使用已准备的 SDK 和虚拟环境，从仓库根目录运行下列命令。示例摘要与仓库均为合成输入。将两个参数换成受控仓库的运行镜像和 Bundle 摘要后，可生成对应的准备计划。

```sh
ansible-playbook -i localhost, verify-certification.yml -e operator_image=example.invalid/aevp/manager@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa -e operator_bundle=example.invalid/aevp/bundle@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
```

默认流程校验两个不同的 SHA-256 引用、重新渲染候选 CSV、执行 SDK 与权限检查，生成 `artifacts/operator-candidate/certification-plan.json`。其中包含 11 份 CRD、CSV 和 annotations 的摘要。CI 仅保留合成计划、候选清单和开发检查报告 7 天。它未下载远端 Bundle 或证明远端内容匹配。发行前需要核对仓库清单、签名及 SBOM。

在明确授权的联网准备机上，使用经核验的 preflight 可执行文件和公开可拉取的真实运行镜像时，可在上述命令追加 `-e run_container_preflight=true`。此入口清空继承的凭据环境，使用新目录执行容器检查，不提交结果。CLI_EXIT_0 只记录进程退出状态，须复核结果目录。需要登录的镜像、连接 OpenShift 的 Operator 检查及向 Red Hat 提交均不在本轮自动化范围内。

## 送审前检查

| 检查 | 当前证据或后续要求 |
| --- | --- |
| 软件许可与来源 | 基础镜像锁定摘要，/licenses/rpm 指向 RPM 许可目录。仓库尚无 AEVP 产品许可，需权利人确定文本并纳入运行镜像，复核第三方声明与合作伙伴身份 |
| 镜像与 Bundle | 为发行版确定唯一版本、厂商和支持信息，按架构构建、扫描、签名，保留 SBOM 与注册表摘要。开发标签及 localhost 引用不能送审 |
| 权限 | 临时 API Server 使用 TokenRequest、真实 Role 和 RoleBinding，验证越权 403、冲突 409、重启与报告绑定。它未执行 OpenShift SCC 准入 |
| 现场 | 在获授权且已修补的 OpenShift 上核实 OLM 和 [SCC](https://docs.redhat.com/en/documentation/openshift_container_platform/4.19/html/authentication_and_authorization/managing-pod-security-policies)，确认实际分配 UID、令牌轮换、安装、升级、卸载及数据保留。单独审查 CatalogSource、OperatorGroup 和 InstallPlan |
| 正式检查 | 在授权环境按 [Red Hat 认证指南](https://docs.redhat.com/en/documentation/red_hat_software_certification/2026/) 和 [Preflight](https://github.com/redhat-openshift-ecosystem/openshift-preflight) 检查发行镜像，并运行 Operator 认证流水线。当前无提交、无正式认证结论 |
