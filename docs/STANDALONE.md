# Standalone · RHEL 与 rootless Podman

[项目控制台](OPERATIONS.md#项目控制台) · [集群与任务](OPERATIONS.md#集群注册和执行队列) · [API 与角色](BACKEND.md)

## 部署范围

目标主机是独立 RHEL 9 管理机。P0 使用一个非 root 容器，包含 Portal、PostgreSQL 16、Git、Node.js 22、Python 虚拟环境和内置 Ansible Playbook。不依赖 OpenShift、ACM、GitOps 或 AAP。构建及运行均使用 Red Hat UBI 9。CI 使用 Linux Podman，尚未完成 RHEL 实机、SELinux enforcing、断电恢复和生产验收。

仅供可信单用户机器短期使用。每次服务会话最长一小时，结束后需手动 start。容器不配置开机自启、外部路由或 TLS 登录。临时令牌可访问本机演练数据，不要共享、转发端口或上传数据目录。

## 准备

- 使用普通用户及该用户专属的本地 rootless Podman 5 或更高版本，支持 keep-id 的 uid 和 gid 映射。管理员预置子 UID/GID、容器网络和独立的用户主目录。持久化目录需支持 SELinux 私有重标记。不要使用共享目录或已有数据库目录。
- 目标机预置 Python 3.11–3.13 和 ansible-core 2.18.20。无需在主机安装数据库和 Node。使用对应架构的可信镜像，在仓库根目录运行命令。下述构建需联网，已备妥归档的隔离主机可跳过构建，直接导入。
- 有软件源的准备机可用以下命令准备控制端。隔离机使用预置的相同环境并激活虚拟环境。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ansible-core==2.18.20
ansible-playbook -i localhost, standalone.yml -e standalone_action=build
```

构建读取 [Containerfile](../Containerfile) 中的基础镜像及软件仓库，生成本地标签 `localhost/aevp-lite:ubi9-dev`。只在可信源码目录构建。不要将凭据放入源码或镜像。运行时使用单独的临时目录和只读根文件系统。

## 镜像基线与认证准备

[Containerfile](../Containerfile) 按多架构清单的 SHA-256 固定公开的 `registry.access.redhat.com/ubi9/ubi`。RPM 仅从 UBI 9 仓库安装。Node.js 22、Python 3.12 和 Git 使用 RPM。独立 UBI 阶段下载并校验 [PostgreSQL 16.16 源码](https://ftp.postgresql.org/pub/source/v16.16/)，编译到 `/opt/pgsql`。最终镜像不带 GCC。Python 依赖需要可用的 wheel 源。构建机需能访问这些软件源，首次构建需留出编译时间。

构建后自动检查，隔离机在导入后、部署前也请执行以下检查。仅对可信镜像运行。

```sh
ansible-playbook -i localhost, standalone.yml -e standalone_action=verify
```

Ansible 比对源码阶段、镜像基础摘要标签、产品标签及默认用户，再以只读根目录、禁用网络、不挂载用户数据的容器检查 RHEL 9 系统标识、UID/GID 1001、运行工具与许可证样本。部署通过 keep-id 映射到主机普通用户。旧实例不会被新镜像替换，试用时另选实例名和端口。更新基线时核对 Red Hat 多架构清单摘要，同步修改 FROM 与基础摘要标签，复核 PostgreSQL 版本与上游校验值，重新构建并执行回归。固定摘要不会自动吸收安全更新。

该检查不能证明镜像来源或替代 [Red Hat 认证检查](https://docs.redhat.com/en/documentation/red_hat_software_certification/2026/html-single/red_hat_openshift_software_certification_policy_guide/index)。`/licenses` 收录 PostgreSQL、Python 包随附许可证并链接 RPM 许可目录。发布前仍需确定 AEVP 自身许可并补入镜像，复核第三方许可清单、伙伴身份与唯一版本标签。常驻 Operator 镜像、Bundle、OpenShift 任意 UID 验证和正式 Preflight 尚未交付。

## 隔离环境交付

同一主机已构建时直接进入启动步骤。跨主机时在准备机运行以下命令，导出到 `artifacts/standalone.oci`。已有同名归档时先另行归档，Playbook 拒绝覆盖。

```sh
ansible-playbook -i localhost, standalone.yml -e standalone_action=export
```

将相同提交的源码和该归档传给目标机。在目标仓库根目录按同一路径放置文件。通过可信独立渠道取得导出时的 SHA-256，输入到下列命令。禁止使用未经核验的归档，导入可能更新同名本地标签。SHA-256 校验无法替代来源签名。

```sh
read -r AEVP_SHA256
ansible-playbook -i localhost, standalone.yml -e standalone_action=import -e "standalone_sha256=$AEVP_SHA256"
ansible-playbook -i localhost, standalone.yml -e standalone_action=verify
```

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

停止前等待任务结束。重启会重建登录令牌，保留项目、数据库、配置仓库与备份。备份功能只覆盖 PostgreSQL 元数据。升级前先停止并备份整个实例目录，单独保护连接配置。P0 不自动替换容器、清库或迁移旧实例。遇到同名资源冲突时核对归属或使用新的实例名。若启动失败，检查容器退出状态、数据目录权限、私有标记和端口，手动诊断可参考 `podman logs --tail 30 aevp-lite`。不要公开原始日志。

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

## 回归

先准备本地镜像，再运行以下命令。使用 aevp-check-ubi9、18769 和 .ansible/aevp-check-ubi9，测试后保留已停止的实验容器及数据。重建镜像后如有旧的同名实验实例，请使用独立干净的测试机或 Podman 用户环境。

```sh
ansible-playbook -i localhost, verify-standalone.yml
```

验证重复部署、未登录拒绝、只读注册、容器内 Ansible 执行、优雅停机与重启后的同一份任务记录。真实云端安装、可用性和 RHEL 支持状态仍未验收。
