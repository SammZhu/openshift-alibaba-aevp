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
