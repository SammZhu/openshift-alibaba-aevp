# 独立 Operator 构建与离线验收

[操作指南](OPERATIONS.md#独立-operator-与-bundle) · [状态机](OPERATOR.md) · [路线图](ROADMAP.md)

## 交付范围

独立控制器使用 [UBI 10 与 Node.js 22](../packaging/Containerfile)，应用层只复制协调代码、目录快照和合成数据。它不运行 Portal、PostgreSQL 或 Ansible 执行队列。运行状态由 Kubernetes 保存。OLM Classic 的 [CSV 模板](../packaging/csv.yaml.j2) 只声明四类 v1alpha1 CRD。另七类继续由源码演练覆盖。镜像开发版为 0.1.0-dev，通道 alpha。

| 入口 | 适用场景 |
| --- | --- |
| [simulate.yml](../simulate.yml) | 固定样例的模拟审批、成功与失败回放 |
| [portal.yml](../portal.yml) 的 Operator 模式 | 本机 Portal 使用临时控制面核对平台状态 |
| [verify-operator.yml](../verify-operator.yml) | 生成和验证独立控制器 Bundle，按需构建两个本地镜像 |
| [verify-apiserver.yml](../verify-apiserver.yml) 加 test_manager | 通过临时 API Server 验证 CSV 权限和协调结果 |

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

Bundle 位于 `artifacts/operator/bundle/`，包含 manifests 下的 CSV、与 config/crd 字节一致的四份 CRD 及 metadata 下的 annotations.yaml。校验会拒绝额外文件、集群级授权、Secret 读取、特权容器、主机网络及镜像引用漂移。SDK 运行 [bundle validate](https://v1-42-x.sdk.operatorframework.io/docs/cli/operator-sdk_bundle_validate/) 的 operatorframework 套件。若目录有旧文件，请保留旧输出并使用干净工作区重新生成。

## 构建镜像

准备机需有 rootless Podman、可用的子 UID/GID 和 UBI 10 仓库访问权限。x86 主机需支持 x86-64-v3。首次构建还需下载 RPM，镜像构建不属于断网回归。先完成上方 SDK 准备，随后执行以下命令。

```sh
ansible-playbook -i localhost, verify-operator.yml -e build_images=true
```

- `localhost/aevp-operator:0.1.0-dev` 是运行镜像。默认用户 1001，测试以 UID 45678 和组 0 启动入口自检，禁用网络、可写根目录和额外能力。缺少 ServiceAccount 时常驻入口必须退出。
- `localhost/aevp-operator-bundle:0.1.0-dev` 由 [scratch 清单镜像](../packaging/bundle.Containerfile) 承载元数据，不能作为容器服务运行。开发 CSV 引用 localhost，不能直接用于远端安装。
- `artifacts/operator/readiness.json` 记录最近一次成功构建的两个镜像 ID 和未验收项。它仅证明本地镜像检查，不能替代本次任务的退出状态、注册表摘要或认证结果。

已有受控仓库的运行镜像摘要后，输入完整的 `registry/namespace/name@sha256:…`，在独立目录 `artifacts/operator-candidate/bundle/` 复核 CSV。此操作不拉取、发布或认证候选镜像，不能同时传 build_images。CI 仅使用 example.invalid 的合成值验证替换逻辑。

```sh
read -r AEVP_OPERATOR_IMAGE
ansible-playbook -i localhost, verify-operator.yml -e "operator_image=$AEVP_OPERATOR_IMAGE"
```

## 权限与运行行为

- 唯一支持的安装范围是 OwnNamespace。目标命名空间来自投射的 ServiceAccount 文件，每次请求读取短期令牌与 CA。专用 Role 只允许对四类 CR 执行 list，对四类 status 子资源执行 update。没有 ClusterRole、Secret、节点、SCC 或 CRD 管理权限。CRD 注册仍需安装方授权。标签过滤是控制器行为，RBAC 的 list 权限覆盖整个目标命名空间，应使用专用命名空间。
- [协调进程](../operator/manager.cjs) 每轮结束后等待 10 秒，按标签 `aevp.sammzhu.github.io/managed=true` 分页读取。整条引用链都需标记。只接受 Simulation。跳过删除中的资源，写回带原 UID、resourceVersion 的 status，遇到冲突下一轮重读。单副本采用 Recreate，无选主和高可用承诺。
- 合成 ACM 快照以演练时钟评估，Ready 只代表样例通过。依赖缺失时运行进入 Blocked。有效样例先 Pending，再 AwaitingApproval。控制器没有审批和云端执行入口。设置 spec.cancel 后检查 Cancelled 和报告的 runUID、liveEvidence=false、verdict=NOT_TESTED。已完成报告不改写，待处理报告遇到同名新任务时保留原 UID 并显示 RunReplaced。
- 容器不固定 Pod UID，不申请 anyuid 或 privileged，使用 RuntimeDefault、只读根文件系统、禁止提权并丢弃全部 capabilities。8081 上的 /livez 检查进程，/readyz 需要最近 45 秒内成功完成一轮协调。没有外部 Service 或 Route。连续不就绪时先核对命名空间、令牌、四份 CRD、Role 和 API 连通性。日志仅记录错误类别。

## 送审前检查

| 检查 | 当前证据或后续要求 |
| --- | --- |
| 软件许可与来源 | 基础镜像锁定摘要，/licenses/rpm 指向 RPM 许可目录。仓库尚无 AEVP 产品许可，需权利人确定文本并纳入运行镜像，复核第三方声明与合作伙伴身份 |
| 镜像与 Bundle | 为发行版确定唯一版本、厂商和支持信息，按架构构建、扫描、签名，保留 SBOM 与注册表摘要。开发标签及 localhost 引用不能送审 |
| 权限 | 临时 API Server 使用 TokenRequest、真实 Role 和 RoleBinding，验证越权 403、冲突 409、重启与报告绑定。它未执行 OpenShift SCC 准入 |
| 现场 | 在获授权且已修补的 OpenShift 上核实 OLM 和 [SCC](https://docs.redhat.com/en/documentation/openshift_container_platform/4.19/html/authentication_and_authorization/managing-pod-security-policies)，确认实际分配 UID、令牌轮换、安装、升级、卸载及数据保留。单独审查 CatalogSource、OperatorGroup 和 InstallPlan |
| 正式检查 | 在授权环境按 [Red Hat 认证指南](https://docs.redhat.com/en/documentation/red_hat_software_certification/2026/) 和 [Preflight](https://github.com/redhat-openshift-ecosystem/openshift-preflight) 检查发行镜像，并运行 Operator 认证流水线。当前无提交、无正式认证结论 |
