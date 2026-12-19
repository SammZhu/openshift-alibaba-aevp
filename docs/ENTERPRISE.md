# 企业身份、审计和执行器离线验收

[操作指南](OPERATIONS.md) · [Operator 交付](OPERATOR-DELIVERY.md)

使用普通用户，在仓库根目录运行。适用于 Linux amd64 或 macOS arm64，需 Python 3.11–3.13、Node.js 22 或 24、Git、OpenSSL 3、tar 和 PostgreSQL 16 服务端及客户端。首次安装和缓存需联网。请用干净的终端，清除 PGHOSTADDR、PGSERVICE 等外部数据库设置。不要提供客户凭据。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.txt
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, verify-operator.yml -e download_assets=true
ansible-playbook -i localhost, verify-enterprise.yml -e download_assets=true
```

若 pg_config 来自精简客户端，改用包含 initdb、pg_ctl、createdb 和 psql 的绝对目录。第一条 Playbook 准备 Bundle，第二条启动隔离的 PostgreSQL、回环 HTTP 和 envtest。工具与控制面已缓存时可去掉两处 `-e download_assets=true`。无需 Podman 或集群。检查最后的 PASS 列表和 `failed=0`，失败时保留终端报错，勿上传令牌、私钥或原始日志。正常结束会移除临时数据库、原始事件和测试私钥。

## 在 Portal 体验 OIDC

沿用上述虚拟环境和 AEVP_PG_BIN。先停止占用 artifacts/web 的源码服务。两种登录模式共用演练数据，不可同时启动。

```sh
ansible-playbook -i localhost, portal-oidc.yml
```

1. 从终端的 `15-minute synthetic tokens in` 取得本机临时目录。等待服务启动后打开 `http://127.0.0.1:8765/`。可用 `-e portal_port=8877` 更换端口并同步修改浏览器地址。
2. 在本机打开该目录中的 `north-viewer.token`，仅将内容填入登录框。核对 north、只读角色和 OIDC 主体摘要前缀。退出后切换 `south-reviewer.token` 核对租户和角色。该模式不生成或接受 sessions.json。退出仅清除页面身份。
3. 令牌自生成起有效 15 分钟，服务最长一小时。另开终端，在同一仓库执行以下命令，等原终端结束并清理临时目录。再次启动会生成新密钥和令牌。

```sh
source .venv/bin/activate
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

[验证器](../backend/oidc.py) 按 [RFC 9068 访问令牌验证规则](https://www.rfc-editor.org/rfc/rfc9068.html#section-4) 采用受限配置。要适配自建模拟签发者，使用源码 portal.yml 的 `-e oidc_config=/绝对路径/policy.json`，格式参照临时目录中的 policy.json 和[生成器](../enterprise/issuer.py)。只配置本机可信公钥，不从令牌地址下载密钥。

| 配置或声明 | 验收条件 |
| --- | --- |
| issuer、audience、client_id | HTTPS 签发者、单一受众、客户端逐项匹配 |
| jwks.keys | 通过 kid 选取至少 2048 位的 RSA 公钥，只允许 RS256 和访问令牌类型 |
| bindings | 组名映射到租户与角色的二元数组。groups 必须恰好命中一个授权组合。忽略令牌自报的 tenant 和 role |
| sub、jti、iat、exp、scope | 主体和令牌 ID 非空，签发及过期时间有效，寿命不超过 900 秒，包含 aevp 范围 |

登录失败先检查机器时间、key ID 和授权组。令牌无效或授权冲突返回 401，角色无权操作返回 403。这里只验证 API 收到的访问令牌。未接企业 IdP、浏览器授权码与 PKCE、自动轮换或撤权。请勿在 HTTP 演练环境使用真实令牌。Portal 身份不能替代 Operator 审批人的独立签名。

## 复核持续归档

测试期间[采集器](../enterprise/stream.py)持续读取临时 API Server 的审计文件，只归档 operator-lab 中 aevp-approvals ConfigMap 的成功更新。投影含操作者、有效身份、对象版本、时间和内容摘要。按 auditID 去重，拒绝同一 ID 的不同内容。采集端在控制面运行时检查首批记录，结束前重放文件并核对所有更新。数据库重启后复核序号、前序摘要、内容摘要、总数、链头和签名快照。

[数据库权限](../enterprise/schema.sql)将追加函数、表读取和 AAP 作业更新分开。回归要求三个应用角色均无法直接插入、更新、删除、截断或移除审计表。若出现源文件缩短、重放冲突或检查点不一致，停止验收并调查，不要删除记录后重试。

从本次 `Verified independent offline audit at` 复制 `artifacts/audit/stream-...` 的绝对路径，在第一条命令等待输入时粘贴并回车。第二条在数据库和控制面退出后做签名自检。

```sh
read -r AUDIT_DIR
ansible-playbook -i localhost, verify-audit.yml -e "audit_path=$AUDIT_DIR" -e "trusted_public_key=$AUDIT_DIR/archive.pem"
```

独立核验须从可信渠道取得公钥并替换 trusted_public_key。CI 的 operator-audit 分目录保留普通快照和持续采集快照 7 天。应用角色受限，数据库所有者、主机管理员或能整体替换证据包的人仍可破坏证据。临时库只在私有 Unix 套接字使用本机信任认证。生产还需独立认证和管理域、日志轮转补采、外部可信检查点、保留锁定或 WORM 存储及恢复演练。详见 [PostgreSQL 权限模型](https://www.postgresql.org/docs/16/ddl-priv.html)。

## AAP 共享账本

[PostgreSQL 后端](../executor/shared.py)接受独立连接工厂。所有执行器必须共享同一数据库、作业命名空间和目标控制器。按 jobID 取得事务锁，先提交唯一占位，再发起启动请求。替换意图或重复绑定远端 ID 会阻断。收到不确定结果时只查询和对账，持续查不到时由人员查验远端，禁止删行重发。

验收要求两个进程竞争、首个启动丢失响应、后续接管后仍只启动一次，数据库重启后保留成功状态。测试用同机进程、私有套接字和回环模拟 AAP。常规 API Server 演练仍用 SQLite。上线前需现场验证跨主机 TLS、独立凭据、主库切换、网络分区和远端对账。占位提交后若尚未发出请求就宕机，作业可能需要人工恢复。

## 发行签名准备

另需 rootless Podman 和 UBI 软件源。此步骤会重建本地镜像，先另存要保留的演练证据。已有同一批构建和签名证据时可仅执行最后一条。

```sh
ansible-playbook -i localhost, verify-operator.yml -e download_assets=true -e build_images=true
ansible-playbook -i localhost, verify-supply-chain.yml -e download_assets=true
ansible-playbook -i localhost, verify-release.yml -e download_assets=true
```

在 `artifacts/operator/release/` 核对 gate.json 和 signing-plan.json 的 manager、bundle 摘要一致，releaseAuthorized 与 published 在 gate 中均为 false。计划另有一次性密钥生成的 signing-plan.sigstore.json，验收会篡改授权字段确认拒绝。[策略](../packaging/release-policy.yml)限定占位仓库和版本。每条路线各列出两份镜像的签名、验签、SPDX 证明与证明核验参数，**不要直接执行计划**。

- KMS 路线使用示例 Vault 密钥引用。现场需确认密钥版本、访问策略和可信验签材料。
- 工作流 OIDC 路线按 [GitHub OIDC](https://docs.github.com/en/actions/reference/security/oidc) 固定签发者，并要求精确匹配仓库、release.yml 和标签组成的证书身份。v0.0.0 和 release.yml 仅用于预演。当前 CI 只读，不申请 id-token。

正式发布仍需受保护标签、独立环境审批、远端镜像与 SBOM 摘要比对、[注册表签名](https://docs.sigstore.dev/cosign/signing/signing_with_containers/)及[验签](https://docs.sigstore.dev/cosign/verifying/verify/)。仅本地临时密钥的离线演练降低透明日志和时间戳要求。未调用 KMS、企业 IdP 或正式镜像仓库。
