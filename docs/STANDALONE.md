# Standalone · RHEL 与 rootless Podman

[项目控制台](OPERATIONS.md#项目控制台) · [集群与任务](OPERATIONS.md#集群注册和执行队列) · [API 与角色](BACKEND.md)

## 双容器开发与专项验证范围

新管理机请优先使用 [Lite 一体化交付包](LITE.md)。本页其余内容专用于旧版双容器开发和 PostgreSQL 授权验证。两种入口的卷、令牌与生命周期不同，请勿混用。

启动管理服务后可进入[集群部署向导](OPERATIONS.md#从界面部署-openshift-集群)。容器内 Local 只在本地运行六阶段 Ansible 检查，AAP 仅模拟调度。请勿挂载云密钥或真实安装工作目录。当前 Podman 入口使用随包样例，不挂载外部交付物。若需验证实际源码包，请遵循[源码模式交付指南](OPERATIONS.md#安装交付包与执行门禁)。

目标主机是独立 RHEL 9 管理机。[架构基线](../src/architecture.json)默认推荐 AMD64（x86_64），同时适配 ARM64（aarch64）。Podman 依据引擎所在的 Linux 主机自动选择原生镜像。浏览器和目标集群的架构不参与选择。构建、拉取、导入、启动和部署遇到不支持的架构时停止，已有实例仍可查询状态和停机。上游目录中的 s390x 和 ppc64le 不在本项目适配范围。P0 使用相互独立的非 root Portal 和 PostgreSQL 16 容器，不依赖 OpenShift、ACM、GitOps 或 AAP。Portal 采用 UBI 10，x86_64 主机需支持 x86-64-v3。数据库使用 [Red Hat 官方 RHEL 9 PostgreSQL 16](https://catalog.redhat.com/en/software/containers/rhel9/postgresql-16/657b03866783e1b1fb87e142)。CI 使用 Linux Podman，尚未完成 RHEL 实机、SELinux enforcing、断电恢复和生产验收。

仅供可信单用户机器短期使用。每次服务会话最长一小时，结束后需手动 start。容器不配置开机自启、外部路由或 TLS 登录。临时令牌可访问本机演练数据，不要共享、转发端口或上传数据目录。

## 准备

- 使用普通用户及该用户专属的本地 rootless Podman 5 或更高版本，支持 keep-id 的 uid 和 gid 映射。管理员预置子 UID/GID、容器网络和独立的用户主目录。持久化目录需支持 SELinux 私有重标记。不要使用共享目录或已有数据库目录。
- 若要生成或汇总双架构报告，准备机、运行机和汇总机均需 Git 及相同提交的干净工作副本，产物放入 `artifacts/`。构建会记录提交 SHA，源码压缩包或有改动的工作区只能生成未标记版本的实验镜像，不能用于成对验收。
- 目标机预置 Python 3.11–3.13 和 ansible-core 2.18.20。无需在主机安装数据库和 Node。使用对应架构的可信镜像，在仓库根目录运行命令。下述构建需联网，已备妥归档的隔离主机可跳过构建，直接导入。
- 准备机需有 Red Hat 仓库授权，遵循订阅和镜像使用条款。交互登录使用当前用户，无需把凭据交给 Playbook。两端如需离线传输，请预装 Skopeo 并使用本机 Podman 存储。
- 有软件源的准备机可用以下命令准备控制端。隔离机使用预置的相同环境并激活虚拟环境。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ansible-core==2.18.20
podman login registry.redhat.io
ansible-playbook -i localhost, standalone.yml -e standalone_action=pull-db
ansible-playbook -i localhost, standalone.yml -e standalone_action=build
```

构建读取 [Containerfile](../Containerfile) 中的基础镜像及软件仓库，生成本地标签 `localhost/aevp-lite:ubi10-dev`。只在可信源码目录构建。不要将凭据放入源码或镜像。运行时使用单独的临时目录和只读根文件系统。

## 镜像基线与认证准备

[Containerfile](../Containerfile) 以 SHA-256 固定公开的 UBI 10 多架构镜像，使用 UBI RPM 安装 Node.js 22、Python 3.12、Git 与 PostgreSQL 16 客户端。仅 Portal 需要构建。服务端直接使用 `registry.redhat.io/rhel9/postgresql-16`，[锁文件](../standalone/postgresql.yml) 记录官方清单和平台摘要。pull-db 按 Podman 主机架构获取并标记指定镜像。授权不足、摘要不符或缺少本地镜像时停止，没有社区镜像自动回退。

构建后自动检查 Portal，两份镜像就绪后运行完整检查。隔离机在导入后、部署前也请执行以下检查。仅对可信镜像运行。

```sh
ansible-playbook -i localhost, standalone.yml -e standalone_action=verify
```

Ansible 检查 Portal 的 UBI 10 标识、标签、UID/GID 1001、工具和许可证样本，确认数据库服务端未内嵌。独立数据库检查平台摘要、产品标签和 postgres 版本。部署使用原镜像的 initdb 与 postgres 入口，按 UID 26 启动，禁用网络和 TCP，不走默认口令初始化脚本。只允许通过专用卷上的 Unix 套接字访问，Portal 只读挂载套接字卷，不挂载数据库目录。两个容器通过 keep-id 映射到同一宿主普通用户。套接字使用本地 trust，Portal 的实验角色具备库管理权限，仅供可信的单机实验。

更新时从 Red Hat 目录核对同一清单的各平台摘要，更新锁文件，重新 pull-db、verify，并在新实例回归。固定摘要不会自动更新。开发检查不能替代 [Red Hat 认证](https://docs.redhat.com/en/documentation/red_hat_software_certification/2026/html-single/red_hat_openshift_software_certification_policy_guide/index)。Portal 的 /licenses 收录 Python 依赖许可并链接 RPM 许可目录，发布前仍需明确项目许可、伙伴信息、唯一标签，按[独立 Operator 指南](OPERATOR-DELIVERY.md)准备发行镜像、Bundle 和 Preflight。

## 隔离环境交付

同一主机已构建时直接进入启动步骤。跨主机时在有授权的同架构准备机执行下列命令。Portal 导出到 `artifacts/standalone.oci`。数据库由 Skopeo 从官方仓库按固定摘要复制到 `artifacts/postgresql-16.dir/`，保持上游清单不变。仅限获授权环境内传输，不要公开分发。已有同名归档时先另行归档，Playbook 拒绝覆盖。

```sh
ansible-playbook -i localhost, standalone.yml -e standalone_action=export
```

将相同提交的源码、Portal 归档及完整数据库镜像目录传给目标机。数据库清单由锁文件验证，Skopeo 按原始摘要导入。在目标仓库根目录按同一路径放置文件。通过可信独立渠道取得 Portal 归档导出时的 SHA-256，输入到下列命令。禁止使用未经核验的归档，导入可能更新同名本地标签。SHA-256 校验无法替代来源签名。

```sh
read -r AEVP_SHA256
ansible-playbook -i localhost, standalone.yml -e standalone_action=verify-transfer -e "standalone_sha256=$AEVP_SHA256"
ansible-playbook -i localhost, standalone.yml -e standalone_action=import -e "standalone_sha256=$AEVP_SHA256"
ansible-playbook -i localhost, standalone.yml -e standalone_action=verify
```

运行 `read` 时粘贴独立取得的 64 位十六进制摘要。逐行执行，失败即停止。只读检查使用当前 rootless Podman 引擎确定目标架构，无需登录。它核对 Portal OCI 的单镜像引用、标签、非 root 用户与 UBI 基线，检查 Skopeo 目录内的官方清单、产品与版本，并对两个镜像的配置和每个引用层核对大小和摘要。无需解包或运行镜像。导出和导入都会自动执行内容检查，导入先验完两套内容才写镜像存储。请在受控目录中操作，检查和导入期间禁止并发修改。两个写入操作没有事务回滚，若磁盘或引擎中断，需复查本地标签后重试。

## 启动与维护

```sh
ansible-playbook -i localhost, standalone.yml
ansible-playbook -i localhost, standalone.yml -e standalone_action=status
```

部署只用本地镜像，禁止自动拉取。打开 `http://127.0.0.1:8765/`，从 `~/.local/share/aevp-lite/web/sessions.json` 选择临时身份。按[控制台操作](OPERATIONS.md#集群注册和执行队列)体验。容器网络内监听应用端口，宿主机只发布到 IPv4 回环地址。PostgreSQL 只监听容器私有 Unix socket。保留默认的隔离容器网络，不要连接不可信容器。

重复部署复用同一实例。变更实例名或端口时，在所有管理命令末尾保持相同参数，例如 `-e standalone_name=aevp-lab -e standalone_port=8877`。正常实例数据目录为 `~/.local/share/<实例名>`，前缀 aevp-check- 保留给仓库 .ansible 下的隔离测试。实例标签、挂载路径、端口或部署镜像不符时停止处理。status 仅报告容器状态，deploy 和 start 还检查 HTTP 就绪。

```sh
ansible-playbook -i localhost, standalone.yml -e standalone_action=stop
ansible-playbook -i localhost, standalone.yml -e standalone_action=start
```

停止前等待任务结束。重启会重建登录令牌，保留项目、数据库、配置仓库与备份。备份功能只覆盖 PostgreSQL 元数据。升级前先用 stop 停止两个容器，将 `~/.local/share/aevp-lite/` 和 `~/.local/share/aevp-lite.pg16/` 成对备份，单独保护连接配置。禁止直接复用旧单容器的 `web/data`。会话自然到期后数据库可能仍在运行，使用 status 检查两者，stop 会停止剩余数据库。P0 不自动替换容器、清库或迁移旧实例。遇到同名资源冲突时核对归属或使用新的实例名。若启动失败，检查容器退出状态、数据目录权限、私有标记和端口，手动诊断可参考 `podman logs --tail 30 aevp-lite`。不要公开原始日志。

## 可选只读连接

默认仅有 public-lab 与 apsara-lab 两个无网络样例。对授权环境，管理员可在部署后为每个租户预置独立目录，例如容器宿主机的 `~/.local/share/aevp-lite/profiles/north/edge-one/`。源码方式使用仓库根目录下已忽略的 `secrets/north/edge-one/`。只允许受信任管理员维护。别名限小写字母开头、字母数字与短横线，总长至多 40。不要使用保留的样例名。

| 文件 | 要求 |
| --- | --- |
| server | 一行 HTTPS 地址，必须有明确端口，如 `https://api.example.invalid:6443`，无路径和用户信息 |
| ca.pem | 此连接的 CA |
| client.pem | 专用的短期只读客户端证书 |
| client.key | 配套的非交互私钥，文件权限 0600，目录权限 0700 |

请通过受控凭据交付流程预置文件，不接受浏览器上传。容器目录须对运行用户可读并有正确的 SELinux 标签。只需允许 GET /version 和 GET /api/v1/namespaces/kube-system。下列为供集群管理员复核的最小规则示例，应用不会创建角色或绑定。

```yaml
rules:
  - apiGroups: [""]
    resources: ["namespaces"]
    resourceNames: ["kube-system"]
    verbs: ["get"]
  - nonResourceURLs: ["/version"]
    verbs: ["get"]
```

[只读适配器](../backend/registration.py) 使用 mTLS，拒绝跳转和环境代理。注册时记录 kube-system UID、版本和读取时间，别名或 UID 冲突时拒绝覆盖。不读取用户 kubeconfig。无实际环境时不要配置任何外部连接。

## 双架构专项验证

在仓库根目录使用前述 Ansible 环境。第一条离线读取[快照](../fixtures/postgresql-16.json)、锁文件和工作流，同时运行合成的 OCI、Skopeo 目录与报告反例测试，无需 Podman 或登录。第二条还会访问 Red Hat 目录的 [AMD64 记录](https://catalog.redhat.com/api/containers/v1/images/id/6b24485ac708d9fb949dc6b5)和 [ARM64 记录](https://catalog.redhat.com/api/containers/v1/images/id/6b244864ca013ceb99a37717)，联网失败即终止。目录中登记的 registry.access.redhat.com 仅用于核对产品信息，拉取使用 registry.redhat.io。

```sh
ansible-playbook -i localhost, verify-postgresql.yml
ansible-playbook -i localhost, verify-postgresql.yml -e refresh_catalog=true
```

核对已发布状态、共同索引、两个独立平台摘要、组件标签及版本。报告位于 `artifacts/postgresql/snapshot.json` 和 `live.json`，均标记 `runtime: NOT_RUN`。升级时从上述 API 按新记录 ID 取回对应字段，保留快照现有结构，同步更新锁、快照和文档链接，再运行这两条命令。请按本次退出状态和产物时间判断结果，旧报告不能证明新一次执行成功。

**授权实跑**　在 AMD64 和 ARM64 各准备一台干净的原生 Linux 主机，使用同一提交。每台先按“准备”拉取并构建，或按“隔离环境交付”导入同架构镜像。在两端设置同一个全新批次名，替换下方示例值后在各自仓库根目录运行。批次以英文字母开头，只含字母、数字、下划线和短横线，最长 64 位。可加 `-e expected_arch=amd64` 或 `-e expected_arch=arm64` 校验主机，参数不会改变镜像选择。

```sh
PG_BATCH=siteA-001
ansible-playbook -i localhost, verify-postgresql-runtime.yml -e "pg_batch=$PG_BATCH"
```

入口会检查锁、已准备的 UBI 和官方镜像，然后执行下节回归。禁止传入公开测试镜像。报告采用 `aevp-pg16/v2`，记录批次、构建提交、锁文件摘要、镜像标识、版本和检查结果。省略批次得到 `unpaired`，仅供单机复查。

也可在合并后手动运行 [Red Hat PostgreSQL 16 native acceptance](../.github/workflows/postgresql.yml)。管理员先确认服务账号获准在 GitHub 托管运行器使用，创建仅限 main、要求审批的 `postgresql-acceptance` 环境，设置环境机密 `RH_REGISTRY_USER` 和 `RH_REGISTRY_TOKEN`。在 Actions 选择该工作流并从 main 运行，检查两个原生任务和汇总任务，归档 `pg16-redhat-*` 与 `pg16-pair-redhat` 产物。Ansible 只在拉取时写临时登录文件，完成或失败后清除。此流程会联网复核目录，不发布镜像。没有授权时不要运行。

## 双架构报告汇总

在同一提交的干净 Git 工作副本内，将可信的 `redhat-amd64.json` 和 `redhat-arm64.json` 放入 `artifacts/postgresql/`。设置与实跑时相同的批次名并运行。只需 Git 与 Ansible，无需镜像、凭据或 Podman。

```sh
PG_BATCH=siteA-001
ansible-playbook -i localhost, verify-postgresql-pair.yml -e "pg_batch=$PG_BATCH"
```

仅在本次命令成功时读取 `artifacts/postgresql/pair-redhat-<批次>.json`。两份报告须来自当前 HEAD、同一批次和锁文件，分别匹配原生摘要，补丁版本相同，镜像 ID 各自独立。任务身份、备份恢复与正常停机都须通过。缺失、旧格式、额外字段、不同来源或出现失败即阻止汇总。输出包含原报告摘要，保留原始产物和可信来源记录。报告本身没有签名，只能核对一致性，不能证明来源、现场验收或认证状态。不要复用批次或沿用先前成功产物。

GitHub Actions 自动采用 `gh-<运行 ID>-<尝试次数>`，重试请重跑全部任务。公开 CI 的汇总仅使用 `fixture-amd64.json` 和 `fixture-arm64.json`。离线复核时使用对应 push 提交和批次，在上述汇总命令后加 `-e pg_source=fixture`，读取 `pair-fixture-<批次>.json`。PR 产物对应临时合并提交。测试镜像汇总的 `official_runtime` 始终为 `NOT_RUN`。

## 回归

专项入口已包含本节官方镜像测试。如需单独复查，先准备本地镜像，再运行以下命令。使用 aevp-check-redhat、18769 和 .ansible/aevp-check-redhat 及相邻 .pg16 目录，测试后保留已停止的实验容器及数据。重建镜像后如有旧的同名实验实例，请使用独立干净的测试机或 Podman 用户环境。

```sh
ansible-playbook -i localhost, verify-standalone.yml
```

验证重复部署、未登录拒绝、只读注册、容器内 Ansible 执行、租户备份和独立库恢复、优雅停机与重启后的同一份任务记录。真实云端安装、可用性和 RHEL 支持状态仍未验收。

公开 CI 在 AMD64、ARM64 运行快照核验和下列测试，分别保留 `pg16-fixture-*` 产物，`official_runtime` 为 `NOT_RUN`。未登录的开发机可在构建 Portal 后使用下列隔离测试。它只允许在 aevp-check-pg16 和 18769 上使用锁定的公开 PostgreSQL 16 替身，需访问 Docker Hub，不能据此认定 Red Hat 镜像已验收。两种测试不能同时占用该端口。

```sh
ansible-playbook -i localhost, verify-standalone.yml -e standalone_test_fixture=true
```
