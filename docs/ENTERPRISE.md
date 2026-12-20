# 企业身份、审计和执行器离线验收

[操作指南](OPERATIONS.md) · [Operator 交付](OPERATOR-DELIVERY.md)

使用普通用户，在仓库根目录运行。适用于 Linux amd64 或 macOS arm64，需 Python 3.11–3.13、Node.js 22 或 24、Git、Google Chrome、OpenSSL 3、tar 和 PostgreSQL 16 服务端及客户端。首次安装和缓存需联网。请用干净的终端，清除 PGHOSTADDR、PGSERVICE 等外部数据库设置。不要提供客户凭据。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-enterprise.txt
export AEVP_PG_BIN="$(pg_config --bindir)"
ansible-playbook -i localhost, verify-operator.yml -e download_assets=true
ansible-playbook -i localhost, verify-enterprise.yml -e download_assets=true
```

若 pg_config 来自精简客户端，改用包含 initdb、pg_ctl、createdb、pg_basebackup 和 psql 的绝对目录。第一条 Playbook 准备 Bundle，第二条启动隔离的 PostgreSQL、回环 HTTP 和 envtest。工具与控制面已缓存时可去掉两处 `-e download_assets=true`。无需 Podman 或集群。检查最后的 PASS 列表和 `failed=0`，失败时保留终端报错，勿上传令牌、私钥或原始日志。正常结束会移除临时数据库、原始事件和测试私钥。

[接管与验收记录](PILOT.md#接管与验收记录)说明逻辑双主机的代次检查、旧写入拒绝和独立签名目录。

接管演练使用新进程读取前一代的未决意图，只允许查询模拟控制器。另测[观察账本接管](ACCESS.md#跨主机接管)的重复作业、活跃租约和旧代次拒绝。

## 浏览器 SSO

沿用上述虚拟环境及 AEVP_PG_BIN。源码服务共用 artifacts/web，切换模式前先停止原服务，在普通用户的隔离终端运行。

```sh
ansible-playbook -i localhost, portal.yml -e sso_lab=true
```

打开 `http://127.0.0.1:8765/`，点击「企业 SSO 登录演练」。[合成身份源](../enterprise/provider.py) 在另一个随机回环端口自动同意演练请求。核对 north、工程师、SSO 和主体摘要。刷新后身份应保留。点击退出后再次刷新，应回到登录界面。另开终端从仓库根目录停止服务。

```sh
source .venv/bin/activate
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

[Portal 后端](../backend/sso.py)按 [OIDC Core](https://openid.net/specs/openid-connect-core-1_0.html) 和 [OAuth 安全最佳实践](https://www.rfc-editor.org/rfc/rfc9700.html#section-2.1.1)演练授权码、PKCE S256、一次性 state、浏览器绑定、nonce、固定回调和 ID 令牌与访问令牌的主体一致性。授权请求 60 秒内完成。浏览器用 HttpOnly Cookie 保存临时绑定和会话标识，访问令牌留在服务进程内。写入和退出要求同源 Origin。会话最长 5 分钟，退出即在服务端失效。

每次访问工作区时从固定模拟服务重读 JWKS 并查询本地撤权状态。verify-enterprise.yml 使用 Chrome 自动验证旧密钥撤下、撤权、重复回调、错误 nonce 和错误 PKCE。若回调失败，请从首页重新开始。此模式不接受 bearer 令牌，不支持容器部署或外部 IdP。模拟服务自动确认身份，限可信单机使用。以下 HTTPS 模式另行验证共享会话。生产仍需客户 IdP、受信证书、密钥托管、真实撤权接口和多副本联调。

## HTTPS 与共享会话

推荐先运行本页顶部的 verify-enterprise.yml。它使用临时证书测试 Portal 和独立模拟 IdP 两个 HTTPS 服务，客户端仅信任本次证书，验证未知证书、签发者不符、端点越界、降级 HTTP 和不支持 S256 时被拒绝。浏览器 SSO 仍另测 HTTP 回环模式。

如需手工检查服务，先停掉现有源码 Portal，再运行以下命令。

```sh
ansible-playbook -i localhost, portal.yml -e sso_lab=true -e https_lab=true
```

在另一终端输入第一条命令，粘贴 `Loopback certificate for this session only` 后的公钥证书路径，再依次运行其余命令。预期返回 sso 为 true。请勿关闭证书校验、导入系统信任或复制临时目录中的密钥。

```sh
read -r TLS_CERT
curl --noproxy '*' --cacert "$TLS_CERT" https://127.0.0.1:8765/auth-mode
source .venv/bin/activate
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

[发现客户端](../backend/idp.py)对照 [OIDC Discovery](https://openid.net/specs/openid-connect-discovery-1_0.html) 校验固定签发者，要求授权、令牌、JWKS 和令牌自省端点均在同一 HTTPS 站点。模拟 IdP 支持公开客户端和 PKCE。真实企业端点、机密客户端认证及企业组织映射仍待适配。默认不接受外部身份源地址。

HTTPS 模式使用 Secure、HttpOnly Cookie 和[独立 PostgreSQL 角色](../enterprise/sessions.sql)。授权请求通过原子删除消费，会话标识散列存放，令牌与 PKCE 数据加密。测试让两个会话处理实例轮换操作同一 Portal，覆盖回调重放、退出和撤权。演练密钥随临时目录清理，重启后需重新登录。请勿将该结果视为两台 Portal 主机的端到端验收。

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

登录失败先检查机器时间、key ID 和授权组。令牌无效或授权冲突返回 401，角色无权操作返回 403。此模式只验证 API 收到的访问令牌。授权码和轮换测试见[浏览器 SSO](#浏览器-sso)。请勿在 HTTP 演练环境使用真实令牌。Portal 身份不能替代 Operator 审批人的独立签名。

## 复核持续归档

测试期间[采集器](../enterprise/stream.py)持续读取临时 API Server 的审计文件，只归档 operator-lab 中 aevp-approvals ConfigMap 的成功更新。投影含操作者、有效身份、对象版本、时间和内容摘要。按 auditID 去重，拒绝同一 ID 的不同内容。采集端在控制面运行时检查首批记录，结束前重放文件并核对所有更新。数据库重启后复核序号、前序摘要、内容摘要、总数、链头和签名快照。

[数据库权限](../enterprise/schema.sql)将追加函数、表读取和 AAP 作业更新分开。回归要求三个应用角色均无法直接插入、更新、删除、截断或移除审计表。若出现源文件缩短、重放冲突或检查点不一致，停止验收并调查，不要删除记录后重试。

从本次 `Verified independent offline audit at` 复制 `artifacts/audit/stream-...` 的绝对路径，在第一条命令等待输入时粘贴并回车。第二条在数据库和控制面退出后做签名自检。

```sh
read -r AUDIT_DIR
ansible-playbook -i localhost, verify-audit.yml -e "audit_path=$AUDIT_DIR" -e "trusted_public_key=$AUDIT_DIR/archive.pem"
```

独立核验须从可信渠道取得公钥并替换 trusted_public_key。CI 的 operator-audit 分目录保留普通快照和持续采集快照 7 天。应用角色受限，数据库所有者、主机管理员或能整体替换证据包的人仍可破坏证据。临时库只在私有 Unix 套接字使用本机信任认证。生产还需独立认证和管理域、日志轮转补采、外部可信检查点、保留锁定或 WORM 存储及恢复演练。详见 [PostgreSQL 权限模型](https://www.postgresql.org/docs/16/ddl-priv.html)。

## 独立存储与 OSS WORM

verify-enterprise.yml 在临时库退出后调用 [archive.yml](../archive.yml) 归档到 `artifacts/audit-vault/`。每份对象按 audit.json 的 SHA-256 命名，包含原始签名快照、分离签名和公钥。保留单独的可信公钥和对象摘要。上节已设置 AUDIT_DIR 时，可重复归档，并从 `Local audit digest` 复制 64 位摘要，在 read 等待时输入。下面用原目录公钥自检，独立恢复时替换为另行保管的公钥路径。

```sh
ansible-playbook -i localhost, archive.yml -e archive_action=store -e "audit_path=$AUDIT_DIR" -e "trusted_public_key=$AUDIT_DIR/archive.pem"
read -r AUDIT_DIGEST
RESTORE_DIR="$PWD/artifacts/recovered-$AUDIT_DIGEST"
ansible-playbook -i localhost, archive.yml -e archive_action=restore -e "archive_digest=$AUDIT_DIGEST" -e "audit_path=$RESTORE_DIR" -e "trusted_public_key=$AUDIT_DIR/archive.pem"
ansible-playbook -i localhost, verify-audit.yml -e "audit_path=$RESTORE_DIR" -e "trusted_public_key=$AUDIT_DIR/archive.pem"
```

恢复会核对对象摘要、公钥、签名和更新摘要链，拒绝已有目标目录。重复演练请改用新的 RESTORE_DIR。写入前后检查[模拟策略](../enterprise/locked.xml)的 WormId、Locked 状态和最少保留天数，默认 365 天。同名对象只允许内容完全一致的重放。遇到冲突或未锁定时应停止并核对策略和可信证据，不能以覆盖对象的方式修复。

[存储适配器](../enterprise/vault.py)模拟 [GetBucketWorm](https://www.alibabacloud.com/help/en/oss/developer-reference/getbucketworm) 和 [PutObject](https://www.alibabacloud.com/help/en/oss/developer-reference/putobject) 的禁止覆盖请求与回读。仅模拟未启用版本控制的存储桶，版本控制开启或暂停时不能依赖 x-oss-forbid-overwrite。本地 archive.yml 不访问 OSS。独立目录仍可被主机管理员删除，不具备生产 WORM 效力。接入前需验证独立账号、真实凭据签发、留存锁、生命周期和异地恢复。

## OSS SDK 跨账号回归

企业依赖中固定了 alibabacloud-oss-v2 1.4.2。verify-enterprise.yml 使用[SDK 适配器](../enterprise/oss.py)与回环 HTTP 测试服务，验证真实 SDK 请求签名、响应解析、私有桶所有者、版本状态、保留锁、仅创建写入、冲突回读及恢复。默认目录归档依然独立运行，SDK 测试对象只保存在内存。

按[跨账号 RAM 角色](https://www.alibabacloud.com/help/en/oss/user-guide/cross-account-access-by-ram-role)和 [AssumeRole 响应](https://www.alibabacloud.com/help/en/ram/developer-reference/api-sts-2015-04-01-assumerole)构造临时授权。源与目标账号必须不同，目标角色为 aevp-archive，会话名为 aevp-audit。错误授权、剩余时间不超过 60 秒、所有者偏差或已启用或暂停版本控制均应阻断。测试不读取云上密钥，不向 STS 申请真实令牌，不设置保留策略。

## AAP 共享账本

[PostgreSQL 后端](../executor/shared.py)接受独立连接工厂。所有执行器必须共享同一数据库、作业命名空间和目标控制器。按 jobID 取得事务锁，先提交唯一占位，再发起启动请求。替换意图或重复绑定远端 ID 会阻断。收到不确定结果时只查询和对账，持续查不到时由人员查验远端，禁止删行重发。

验收要求两个进程竞争、首个启动丢失响应、后续接管后仍只启动一次，数据库重启后保留成功状态。测试用同机进程、私有套接字和回环模拟 AAP。常规 API Server 演练仍用 SQLite。

[主备切换演练](../enterprise/failover.yml)使用 pg_basebackup 建立同机流复制备用库。暂停 WAL 重放，模拟启动响应丢失，确认落后副本不符合提升条件。恢复重放并检查 WAL 位置及占位后，停止旧主库并核对停机状态，在只读窗口拒绝执行，然后提升备用库。检查 `replicated claim` 及 `single AAP launch`。若未重放占位，演练必须停止。此流程验证[受控切换](https://www.postgresql.org/docs/16/warm-standby-failover.html)，不覆盖自动仲裁、异步复制丢失或双主。连接工厂提供双端点和 [read-write 选择](https://www.postgresql.org/docs/16/libpq-connect.html)，非实验分支要求校验主机名和客户端证书。上线前需现场验证跨主机 TLS、独立凭据、主库切换、网络分区和远端对账。占位提交后若尚未发出请求就宕机，作业可能需要人工恢复。

### 异常作业处理

1. 停止并隔离旧执行器，保留 jobID、请求 UID 和意图摘要。先核对真实远端状态。不能确认时维持待对账，禁止删行、重发或强制成功。
2. 确认未启动后先取消运行。独立复核人核对工单、旧执行器隔离和远端不存在的证据。本次仅由合成数据演练人工确认。
3. verify-enterprise.yml 调用[受限关闭接口](../executor/recovery.py)，只允许复核角色关闭已取消、无远端绑定且意图匹配的待处理项，事务内记入 recovery_log 并将结果置为 Failed。验证错误角色、意图漂移、证据不足和重复复核被拒绝。新执行必须重新申请审批。未提供生产强制重试入口。

## 发行签名准备

另需 Git、rootless Podman 和 UBI 软件源。此步骤会重建本地镜像，先另存要保留的演练证据。使用 Git 工作副本。以下入口按顺序调用构建、供应链检查和发行签名演练。

```sh
ansible-playbook -i localhost, rehearse-release.yml -e download_assets=true
```

[手动工作流](../.github/workflows/release.yml)进入默认分支后，在 Actions 中选择 Operator release rehearsal，选择 main 再点击 Run workflow。只允许原仓库 main 手动触发，contents 只读，保留公开预演证据 7 天。常规 CI 运行相同的 Ansible 入口。两套工作流均从原生 AMD64、ARM64 构建生成[多架构索引与 Preflight 检查计划](OPERATOR-DELIVERY.md#多架构索引)。已有同批本地构建和签名证据时，可按[分步复验](OPERATOR-DELIVERY.md#发行签名演练)单独运行 verify-release.yml。

preflight.json 绑定本次演练的 Git 提交、签名计划、两份清单和 SPDX 摘要，preflight.sigstore.json 是一次性签名。检查 environment 为 OFFLINE_FIXTURE。以样例事件模拟受保护标签、独立审批和注册表回读，拒绝自批、错误版本和内容漂移。审批和远端内容均为合成数据，提交标识仅标记演练时的 HEAD，不能证明历史构建的来源。正式启用前还需配置 [GitHub 环境审批和禁止自批](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)并取得真实证据。

在 `artifacts/operator/release/` 核对 gate.json 和 signing-plan.json 的 manager、bundle 摘要一致，releaseAuthorized 与 published 在 gate 中均为 false。计划另有一次性密钥生成的 signing-plan.sigstore.json，验收会篡改授权字段确认拒绝。[策略](../packaging/release-policy.yml)限定占位仓库和版本。每条路线各列出两份镜像的签名、验签、SPDX 证明与证明核验参数，**不要直接执行计划**。

- KMS 路线使用示例 Vault 密钥引用。现场需确认密钥版本、访问策略和可信验签材料。
- 工作流 OIDC 路线按 [GitHub OIDC](https://docs.github.com/en/actions/reference/security/oidc) 固定签发者，并要求精确匹配仓库、release.yml 和标签组成的证书身份。v0.0.0 和 release.yml 仅用于预演。当前 CI 只读，不申请 id-token。

正式发布仍需受保护标签、独立环境审批、远端镜像与 SBOM 摘要比对、[注册表签名](https://docs.sigstore.dev/cosign/signing/signing_with_containers/)及[验签](https://docs.sigstore.dev/cosign/verifying/verify/)。仅本地临时密钥的离线演练降低透明日志和时间戳要求。未调用 KMS、企业 IdP 或正式镜像仓库。

## 工程证据独立复核

在根目录使用本页开头的虚拟环境，安装 requirements-enterprise.txt 和 OpenSSL 3。该专项只打开本机回环端点，无需集群或云账号。第一条使用随仓库的 v1 报告。第二条可选，先在[验收报告](OPERATIONS.md#工程证据签名与归档)下载 v2，按实际文件名修改绝对路径。

```sh
ansible-playbook -i localhost, verify-kms.yml
REPORT="$HOME/Downloads/LAB-001-simulated.json"
ansible-playbook -i localhost, verify-kms.yml -e "evidence_file=$REPORT"
```

1. [签名适配器](../enterprise/kms.py)按 [AsymmetricSign 接口](https://www.alibabacloud.com/help/en/kms/key-management-service/developer-reference/api-kms-2016-01-20-asymmetricsign)对离线替身请求指定版本的 RSA_PKCS1_SHA_256 签名，只发送 SHA-256 摘要和签名参数。复查返回的密钥标识、版本及签名。临时私钥留在签名进程内。
2. 独立进程通过 OSS SDK V2 访问回环服务，写入 engineering/ 前缀，与 audit/ 分开。检查跨账号授权、归属、私有 ACL、版本状态、Locked 保留策略、365 天最低期限及防覆盖。重复写入须与原件一致。
3. 另一个进程以只读演练身份恢复，用独立传递的公钥与期望摘要验签。再由 Ansible 调用 OpenSSL 验证原始字节，输出摘要与 NOT_TESTED。错误密钥版本、错误签名、归属不符、对象被替换及复核身份尝试写入应被拒绝。

该入口会清理实验对象和密钥。独立身份、时间和存储隔离在同一台机器上模拟，未验证真实独立复核人、实际 KMS 权限或云端不可删除性。需留存报告时使用[本地签名和外部归档](OPERATIONS.md#轮换与外部归档)。这里的 KMS 演练只复核报告本身。需要绑定冻结版本和作业时走[关联回执与独立验签](OPERATIONS.md#关联回执与独立验签)，该路径使用租户本地 Ed25519 密钥，尚未接入企业 KMS 与 OSS。

## 动态凭据接口

安装预检使用 [GetSecretValue 接口](https://www.alibabacloud.com/help/en/kms/key-management-service/developer-reference/getsecretvalue-2)的通用文本凭据字段，按目标和用途构造名称，核验 ACSCurrent、版本、类型及身份探测结果。实验将授权代号格式化为 32 位十进制版本号。模拟网关在进程内签发随机一次性值，仅限一次身份探测，不使用真实企业密钥。管理员挂载的只读元数据不能启用模拟取值。客户接入还需真实版本映射、身份授权、传输安全、撤销与独立审计。
