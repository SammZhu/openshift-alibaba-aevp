# 云环境管理与注册向导（隔离模拟）

使用全新 Standalone 演练库并应用迁移至 026.sql。工程师从平台管理中心打开云环境管理，复核员从审批与授权打开同名页面。不要输入云密钥。两个账号分别登录，切换身份后刷新工作区。

1. 工程师选择注册云环境、阿里云公有云。
2. 选择 cn-wulanchabu，填写唯一标识和名称，保存草稿。项目跟随登录会话。
3. 复核员查看环境，签发 8 小时模拟只读引用。轮换和撤销使旧检查及注册审批失效。
4. 工程师刷新后选择连接与权限。模拟 VPC 读取被拒时无法同步。切换正常后重新检查。
5. 手动同步所选地域的样例剩余容量和价格。数据来自 fixtures/cloud-read.json，不会覆盖安装库存。
6. 工程师送审，复核员从待我审批打开，驳回或批准。已批准后工程师可预填单集群 Local 安装草稿。绑定随草稿保存，复算时校验环境版本、授权、目标和地域。传统模拟目标仍可独立使用。此绑定不替代安装审批，不提供实机执行权限。

复核员可以暂停，工程师申请注销，复核员批准或保留。保留登记记录和审计历史。没有云端删除操作。

当前仅模拟身份类型、连接和权限结果。未实现真实凭据托管、后台周期同步、实例级资源枚举或真实 EE 云探测。安装引用只用于预填及复算校验，未作为冻结计划的长期授权。

## 只读采集预览

仅 north。使用本地预装 localhost/aevp-install-ee:dev 和 .ansible/build/wheels 中与 EE Python 3.12 及 CPU 匹配的 requirements-native.txt 完整离线依赖（含 typing_extensions）。预览容器名须空闲。在仓库根目录运行：

```sh
ansible-playbook -i localhost, backend/public_read/preview.yml
```

在全新 Standalone 测试库应用至 026，仅测试 Web 进程设置 AEVP_READ_FIXTURE=1，使用独立 Podman 测试用户。预览通过固定 podman exec 转发至容器内套接字，正式 Web 不应获得容器运行时权限。使用本地 49187 端口、PGHOST 指向新建的 /tmp/aevp-cloud-* 实验目录及对应测试会话，安装 Playwright 和 Chrome 后运行：

```sh
python tests/public_read_browser.py
python tests/cloud_registration_browser.py
python tests/refresh_scope_browser.py
```

云环境管理 → EE 离线验证。复核员绑定授权时允许工程师验证身份及读取四类资源首页，工程师检查后申请，独立复核通过后手动同步。最多每类 50 页、每页 10 条。按资源 ID 摘要对账，展示数量、增删、脱敏资源 ID、网络归属、区域和状态。身份或权限失败后重新核验送审，分页失败时可重试。轮换、撤销只影响 Portal，外部凭据由提供方管理。无安装授权，不写模拟注册库存。

正式节点的离线样本容器使用独立私有目录 .wlc-fixture，Web 只连接该目录下的 Unix 套接字。真实通道尚未启用。Web 与 EE 两侧默认关闭，同时选择离线与真实模式时拒绝操作。设计使用专用 Unix 套接字，Web 只挂载 /run/aevp-public，对应 EE /run/read，目录私有且同 UID。EE 单独只读挂载 /run/secrets/wlc-sts.json，属主 1001，0600，字段 version、region、id、secret、sts、expires（Unix 秒）。每次替换必须增加版本并重新授权。预期身份由 EE 运维配置 WLC_OWNER、WLC_ARN 独立指定。禁止将真实材料放入代码、表单或测试。接入前仍须核验身份策略、端点、网络出口、超时和外部凭据轮换。

### 只读采集与网络规划

- 复核员从主引用和备用引用中选择。备用挂载为 /run/secrets/wlc-standby.json，权限与格式同主引用。只在 EE 验证外部 STS，不把明文提交给 Portal。引用版本递增，选择备用引用不会自动复制凭据。线上 STS 来源仍需外部安全供应，轮换后核验才知道有效期。
- 工程师核验后展开 API 与授权建议。只检查固定五个接口的实际读取结果，不推断整个 RAM 策略。复核员独立批准，工程师手动同步或保存周期。仅模拟区提供 30 秒周期。页面刷新不触发采集。
- 后台每三秒检查持久任务，取消会丢弃结果，已发出的读取可能继续。超时或不完整结果不替换库存，凭据轮换会使待回写结果失效。快照按地域整体替换，单类上限 500 项。
- 在资源拓扑选择 VPC 和可用交换机，工程师点击「引用到安装向导」。仅保存该环境最近一次只读网络选择，版本、安装方式和 Worker 数为临时查看项。新同步、授权变化、失败或快照超过一小时后重新选择。无法直接执行或送审，也不覆盖已有安装草稿。
- 操作审计展示最近 100 条已记录事件，按角色、操作人摘要、任务和版本核对。请求被鉴权拒绝时不生成成功变更记录。未实现外部审计归档。

### RAM AK/SK 与 STS 双认证（隔离验证）

平台管理中心 → 云环境管理 → EE 离线验证。复核员选择 STS 临时凭据（历史记录默认）或 RAM AK/SK、主备引用，绑定后由工程师核验并申请，复核员批准后才可同步。切换方式需轮换，原审批、计划引用和周期失效。撤销仅停止 Portal 使用，不停用云端密钥。真实云入口仍默认锁定。

真实环境由受控供应方在专用 EE 外部准备密钥，只读挂载到 EE，禁止提交源码或发送到浏览器、Web 服务或日志。沿用上述 STS 约定。直接认证需额外启用 WLC_AK_ENABLED=yes，分别以 WLC_AK_OWNER 和 WLC_AK_ARN 指定独立核对的账号与 RAM 用户 ARN。主备路径为 /run/secrets/wlc-ak.json 和 /run/secrets/wlc-ak-standby.json。仅接受 version、region、id、secret、expires，版本对应本次绑定，地域固定 cn-wulanchabu，expires 是本地使用截止 Unix 秒。文件归 EE 运行 UID 所有，模式 0600。密钥更换必须递增版本并重新核验审批。

AK 不调用 AssumeRole，仍通过 STS GetCallerIdentity 校验身份。核验后 Portal 授权至多一小时，且不得超过文件截止时间。只允许固定查询接口，不能限制原密钥在平台外的权限。优先使用最小权限身份。外部凭据供应及现场验证未执行。

在上文禁网容器启动后运行以下模拟 SDK 验证，不挂载真实密钥。

```sh
podman exec -i aevp-wlc-read-preview /opt/ee/bin/python -B - < tests/public_sdk_stub.py
```

一小时是 AK 模式的只读发现授权上限。网络规划引用不会转为安装权限。真实安装另需独立授权，启动审批窗口和运行凭据有效期应分别核算。对于预计 2–3 小时的安装，执行前要覆盖预估工时和重试余量，或验证可安全续期。当前只读通道不提供安装或自动续期。

### 增强级凭据保护 · 仅合成实验
本节优先于旧的本地明文挂载说明。正式环境保持真实链路关闭，禁止将现有密钥用于实验。受信录入站点、独立 KMS、受信 EE 与输出审计必须由 Portal 节点管理员权限之外的主体控制。录入站点不能从该节点加载脚本、公钥或动态码验证逻辑。由独立服务校验二次认证、签发一次性批准，绑定身份、地域、版本、动作、请求摘要及截止时间。独立执行域仅允许固定只读 API，限制出口并只返回脱敏结果。无外部可信执行域时需验证硬件证明、新鲜挑战、镜像度量与独立发布签名，满足策略才向受证明的工作负载释放密钥。防回滚版本状态应由外部服务维护。管理员仍可中断服务。禁止降级使用旧明文文件。

实验仅在本机 49187 和一次性测试库启用。使用测试 TOTP、OpenBao 2.7.4 Transit RSA-3072、KV v2、浏览器 AES-GCM 和容器代理内的一次性模拟子进程。仅生成 LAB 样本，不提供真实录入。重启丢失测试密钥。该实验不能抵御同机管理员、被替换的前端或伪造的本机身份，未启用生产密钥托管或机密 EE。

#### 隔离回归入口

仅用于已准备好的一次性本地 Standalone 数据库与测试 Portal。要求 PGHOST 指向 /tmp/aevp-cloud- 开头的新建私有实验目录，Portal 以 AEVP_KEY_LAB=synthetic 启动在 127.0.0.1:49187，日志定向至仓库 .ansible/safe-server.log。需要本地 Chrome、Playwright、Ansible 和预先构建的 localhost/wlc-read:preview。确认 aevp-bao-synthetic Pod 名称未被占用。在仓库根运行以下命令。

```sh
podman pull quay.io/openbao/openbao:2.7.4
ansible-playbook -i localhost, tests/bao/lab.yml -e profile=enhanced
```

默认增强模拟另建 aevp-edge-test 和内部网络 aevp-key-private，需确认名称空闲。客户端通过双向 TLS 1.3 调用安全侧代理，OpenBao HTTP 只监听安全 Pod 回环。Lite 将参数改为 `-e profile=lite`，无网络。两次运行之间先清理实验资源。两种模式均为 tmpfs Raft，3 份分片中 2 份解封，分片由同一测试程序临时保管。浏览器回归包含真实快照、截断拒绝、写入测试版本、同实例还原、重新封印和解封。快照和摘要只在临时进程内，不构成持久备份。服务令牌 45 分钟，初始根令牌撤销。测试故意篡改最后一个合成样本。增强模式先执行 `podman rm -f aevp-edge-test`，然后两种模式均仅对本次创建的临时 Pod 运行 `podman pod rm -f aevp-bao-synthetic`，增强模式最后执行 `podman network rm aevp-key-private`。禁止用于真实数据。该模式要求本地控制进程具有 Podman 管理权限，不得把它作为正式 Web 的运行权限。

### OpenBao 加密录入隔离验证

仅供开发分支验证。正式启用前须核对服务端 TLS、独立身份签发与轮换、存储清理和端到端审批。保持正式通道关闭。不要在测试中使用真实凭据。

在预装 Podman、OpenBao 2.7.4 和含 cryptography 的只读 EE 镜像的隔离机上，从仓库根执行以下命令。默认镜像为 localhost/wlc-read:preview。浏览器用例另需 Chrome、Playwright 和 cryptography。

```sh
ansible-playbook -i localhost, backend/public_read/verify-sealed.yml
python tests/wlc_envelope_browser.py
```

前者只挂载合成测试文件，用断网 Pod 的回环地址测试 KV v2 首写、Transit 解密、错槽拒绝、身份分权和撤销。后者拦截所有请求，核对工程师无法打开表单、复核员取消及密文提交。两者不证明生产 TLS 或真实权限通过。

设计中 Portal 和 EE 分别只挂载各自的 /run/wlc/token 和 ca.pem，由外部受限身份供应。Portal 使用固定的 public.der 和 WLC_SPKI_SHA256。复核员须从独立保管渠道核对指纹。适配器只支持专用 Transit wlc RSA-3072 第一版和独立 KV 挂载 wlc。三个 HCL 是隔离验证用最小能力示例，reader 对该命名空间内所有版本有读取能力。正式使用前需按任务及版本约束访问和失效。Portal 撤销调度不能使已发出的请求或 RAM 密钥失效。同一宿主机特权管理员仍在信任边界内。

### 隔离审批与任务取用

从工程根目录运行 `ansible-playbook -i localhost, tests/wlc-flow.yml`。仅限隔离开发机，预装 Podman、Chrome、Python Playwright、psycopg、cryptography、OpenBao 2.7.4、本地 PostgreSQL 和 localhost/wlc-read:preview。测试启动临时数据库及启用 TLS 的开发保管库，只映射到回环。使用合成身份和浏览器路由替身，调用实际审批状态机和 PostgreSQL。断网容器执行 inspect.yml，替换云 SDK 返回数据，用测试管道桥接 Mac 与容器的 Unix 套接字。截图保存在 .ansible/screens。测试完成自动回收临时容器。

正式部署尚待确认。签发系统应分别投递 writer、reader、cleaner 短期令牌，先核验新令牌再撤销旧令牌。每次请求重新读取挂载文件。reader 权限仅给代理，EE 只挂载 grant.sock。代理依据已提交的任务 ID、审批身份、版本、槽、引用和时限检查请求，禁止将 reader 令牌交给 EE。独立清理进程在队列空闲时执行 grants.cleanup，删除对应 KV 元数据和全部版本。撤销不回收已交付内存的明文。生产证书、身份供应、进程调度与正式登录回归需另验。

### Lite 单独录入模式

启用 AEVP_WLC_INTAKE=yes，保持 AEVP_WLC_READ 关闭。复核员用 FreeOTP 登录，在「审批与授权 → 云环境管理 → 真实云 · 只读」选择「加密录入 RAM AK/SK」。核对独立交付的公钥 SHA-256 后再填写。仅在受信设备和已核对的本地隧道或 HTTPS 访问。有效窗口一小时，提前 30 秒进入清理，撤销后异步删除活跃 KV 元数据。备份副本及 RAM 原密钥不受此操作影响。分权 AppRole 每次操作新换单次令牌，签发材料有效期 30 天，须在到期前由保管方轮换。切勿重新执行首次初始化。单机特权管理员仍在信任边界内。

上述为现有 RHEL 9 Lite 现场配置，尚未提供通用客户部署入口。常规镜像默认不开通。未启用云 API、实际 AAP 或 EE 云端发现。

### Lite 常驻断网核验服务

现场 aevp-wlc-offline 用户服务按任务启动断网 EE，固定使用隔离审批队列 wlc_offline、专用测试引用和合成身份。服务仅接受已进入运行态的任务，按任务生成一次性记录，在读取、解密和返回前复核授权。复核员绑定，工程师核验与送审，独立复核员批准后才能由工程师发起同步。任务结束后撤销并检查清理。现场演练由私有 Ansible 入口调用 Portal 业务逻辑，未开放真实库存派发。测试桥和模拟云适配器仅供隔离核验，不用于生产云访问。重放记录需要保留至任务失效。正式保管自动清理仍由 Portal 工作线程负责。

核验时分别检查用户服务状态、Portal 操作事件、OpenBao 对应对象的删除响应和删除后的缺失状态。不要为检查到期而修改时钟、缩短正式授权或手动删除凭据。

### 独立 EE 历史快照

在「云环境管理」选择「真实采集快照」。该入口仅对 north 工程师、复核员展示，要求项目运行目录内存在有效的 ee-history-v1.json。该文件由可信运维人员单独交付，禁止提交或打入镜像。仅做结构校验，不提供来源验签。缺失或无效时隐藏入口。快照只作参考，不触发云查询、不变更审批或安装库存。可用规格种类不代表可购买数量。查询成功返回零、未同步和权限不足分别展示。

开发回归仅使用 tests/ee_history_fixture.json 的合成样例。一次性隔离 Portal 在回环端口 49382 启动后，以 PGHOST 指向 /tmp/aevp-cloud- 开头的全新实验目录，确认没有真实数据或凭据，再运行以下命令。测试拒绝覆盖已有快照。

```sh
ansible-playbook -i localhost, tests/ee-history.yml
```
