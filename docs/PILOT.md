# 首次安装前的离线准备

从仓库根目录以普通用户操作。先按[项目控制台](OPERATIONS.md#项目控制台)准备源码虚拟环境和 PostgreSQL，按[锁定上游](SITE.md#先跑离线验证)设置 PROJECTS_ROOT。未获授权时仅执行本节，使用合成身份和本地服务。真实安装入口仍锁定。

```sh
python -m pip install -r requirements-native.txt
ansible-playbook -i localhost, verify-site-recovery.yml -e test_sdk=true
ansible-playbook -i localhost, verify-deployment.yml -e "projects_root=$PROJECTS_ROOT" -e test_sdk=true
```

第一条 Playbook 使用回环 HTTPS 服务测试 Vault、AAP 初始化与故障，签名后的 SDK 请求在发送前被截获。第二条包含第一条，还会读取三仓固定 Git 对象，用一次性签名核对安装交付。无 SDK 时可省略安装及 test_sdk 参数，仅测试数据转换和拒绝条件。联网准备机可预置依赖，隔离操作机使用审核后的包源。

另按[企业演练](ENTERPRISE.md)准备依赖、Bundle 和控制面缓存，再执行下列命令。先验证合成身份和审计，再检查主备切换。此测试会创建和销毁两个临时 PostgreSQL 实例。

```sh
ansible-playbook -i localhost, verify-enterprise.yml
```

冻结后按[接入向导](CLOSURE.md)对账、配置 AAP 安装模板和运行代理，按[首次接入](ACCESS.md)复核签名与双签验收。

## 冻结和复核

建议先选独立公有云账号、单集群、Standalone + Local、专用 Worker 池。Apsara 使用独立项目与域内材料。每个目标分别操作。

1. 按[交付包](OPERATIONS.md#准备与核对源码交付包)验签源码，按[完整发行内容](READINESS.md#完整发行内容与配套镜像)验签 payload。启动 Portal 前同时配置这两类报告所需的环境变量，确认架构和域一致。基础 images 报告不能同时启用。若回执仅绑定 Fixture，重新规划和演练。
2. 在「集群部署 → 实机安装」展开「首次实机验收」，按[授权包](FIELD.md#独立复核授权包)准备 FIELD_VARS。仅初次 Authorized 且已完成阶段为 0 时可冻结。由另一名复核员管理独立 Ed25519 PEM 密钥，私钥文件为 0600。把以下路径追加到该变量文件，替换所有示意值。接收方从独立渠道取得公钥并移除 freeze_key。
3. 签署方执行 freeze，复核方在独立目录使用相同的原件、当前授权锚点与冻结清单执行 inspect。两端核对 freeze 摘要、subject 和 expires。保管原始介质、签名和授权链，单独记录冻结摘要。

```yaml
delivery_tar: /srv/source/source.tar
delivery_sig: /srv/source/source.sig
delivery_trust: /srv/trust/release.pem
payload_report: /srv/source/payload.json
payload_trust: /srv/trust/media.pem
freeze_trust: /srv/trust/reviewer.pem
freeze_key: /srv/secure/reviewer.key
freeze_file: /srv/review/first.json
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=freeze
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=inspect
```

输出为不可覆盖的签名清单，引用三仓源码、组合锁、配套镜像、执行环境、配置、首次授权与[验收基线](../fixtures/first-install.json)。它不复制镜像层或密钥。清单保留初次截止时间。续签和故障重授权后按[续签与恢复](CONTINUITY.md#续签和异常恢复)保留原冻结文件，当前有效期取最新授权与同内容镜像报告中较早者。撤权、配置或交付变更后停止使用。inspect 校验材料在当前窗口内有效，无法离线获知未提交的撤权。核验后仍为 NOT_TESTED。

## 原生只读采集

保留[网关采集](FIELD.md#只读采集与签名)的 site_key、observation_output、usage_output 和可选 previous_usage，删除三个网关参数。在 FIELD_VARS 中追加以下内容。下方操作将访问授权云 API。只允许持有目标域最小只读 STS 权限的采集机运行。

```yaml
collector: native
asset_manifest: /srv/review/assets.json
asset_trust: /srv/trust/asset-auditor.pem
sts_file: /srv/secure/temporary.json
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=collect
```

- 由独立资产审核方签名确认完整边界。文件采用 body 和 signature 两字段，签名为 Ed25519 对 body 的按键排序、紧凑 ASCII JSON 签名后 Base64 编码。asset_trust 为 PEM 公钥，不能复用 Portal、审批或执行密钥。以下为 body 结构示意。subject 来自 verify，anchor 等于最新事件摘要，config 为审核配置摘要。captured 是事件之后、距今不足 900 秒的 UTC 秒数。cycle 为当期 UTC 月。
- sts_file 为当前用户持有的 0600 JSON，含 id、secret、sts、expires（UTC 秒）、subject、region 和 profile。profile 与审核目录中的 aevp_profile 完全一致，含账号 owner。公有云填本账号数字 ID 字符串，专有云附带 organization、group 和已审核的 endpoints。仅信任经过独立核对的域内地址及证书，如需内部 CA，在 sts_file 增加 ca 字段，指向本机受信任 CA 文件绝对路径。SDK 调试模式须关闭。不要上传凭据、签名请求或原始账单。
- 每次只核验 1–60 个已登记资产。逐 ID 查询 DescribeInstances、DescribeDisks、DescribeSnapshots 和 DescribeLoadBalancers。ECS 角色取 master、worker、jump 或 mirror。公有云限中国区，逐 ID 用 [DescribeInstanceBill](https://www.alibabacloud.com/help/en/user-center/developer-reference/api-bssopenapi-2017-12-14-describeinstancebill) 校验本账号、人民币与唯一汇总行，取 PretaxAmount，拒绝含分以下小数的金额和分页。Apsara 通过 HTTPS RPC 携带组织、资源集、地域头，SLB 需审核目录已启用对应端点。每个资产在签名清单中另填 amountFen，来自域内当期费用导出。
- 签名清单为归属和范围的依据。此模式不发现漏列资产，不保证云 API 跨服务事务一致性。账期不一致、费用缺失、资源已删除或需要跨账号计费时，暂停并人工对账。回传签名用量后核对 Portal 的来源、费用和保留金额，未核实清零前不得释放预算。

```json
{"subject":"<subject>","anchor":"<latest_digest>","config":"<expected_config>","captured":0,"cycle":"YYYY-MM","currency":"CNY","complete":true,"assets":[{"kind":"ecs","id":"i-example","role":"worker"},{"kind":"disk","id":"d-example"}]}
```

## Vault 短租约

[VaultBroker](../backend/vault_broker.py) 需要企业部署的动态凭据挂载点 POST /v1/aevp/creds/stage，按 account、slot、version、grant、stage、audience 执行授权并回显 data.account、data.audience、data.token，返回可续的 31–300 秒租约。仅安装 Vault KV 不具备此接口。给专用身份授予限定的[租约查询、续期和同步撤销](https://developer.hashicorp.com/vault/api-docs/system/leases)权限。挂载点必须同步撤销下游凭据，且续租不改变令牌。客户端使用独立 CA 和 mTLS，Agent 可轮换 token 文件。每次检查均重读授权摘要和令牌，余期不超过 30 秒时长任务执行器请求续期。授权截止不延长。失败时停止执行并在发行方核实撤销。Portal 演练仍使用合成凭据。

仅在获授权的隔离环境试签并立即撤销。FIELD_VARS 追加 vault_config 指向 0600 JSON，示例如下。current 为独立授权同步程序维护的 0600 文本，只含当前有效的 latest_digest。失权时应立即移除或清空。不得将该值当作静态常量。此检查会签发一次动态凭据，不启动安装。

```json
{"origin":"https://vault.example.net","ca":"/srv/trust/vault.pem","client_key":"/srv/secure/agent.key","client_cert":"/srv/trust/agent.pem","token":"/srv/secure/agent.token","current":"/srv/secure/current","account":"north","domain":"public","grant":"<latest_digest>","binding":{"slot":"public-lab/lab","state":"Active","version":2}}
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=lease-check -e lease_confirm=PROBE_AND_REVOKE
```

## AAP 专用工作流

只用于独立验证项目。将 AEVP 仓库固定到已审核的 40 位提交，关闭自动更新。按域准备独立 Inventory（变量仅 aevp_domain）、专用低权限 Credential、实例组和固定摘要的 EE。Project 中应能列出对应的 [public](../ansible/playbooks/aevp-public.yml) 或 [apsara](../ansible/playbooks/aevp-apsara.yml) 断言任务。禁用非管理方编辑和启动权限，检查审批人隔离。与[只读生产发现](READINESS.md)分开管理。

WORKFLOW_CONFIG 指向管理员所有的 0600 JSON，token 为 0600 管理令牌文件路径。state 为已创建、专用且持久保存的 0700 目录。platform 选择 gateway 或 controller。所有路径为绝对路径。示意值须替换。

```json
{"origin":"https://aap.example.net","platform":"gateway","domain":"public","organization":19,"revision":"<AEVP commit>","ca":"/srv/trust/aap.pem","token":"/srv/secure/controller.token","state":"/srv/secure/public-state","dependencies":{"project":8,"inventory":21,"credential":6,"group":7,"ee":9,"image":"example.net/ee@sha256:<digest>"}}
```

```sh
ansible-playbook -i localhost, site-workflow.yml -e "workflow_config=$WORKFLOW_CONFIG" -e workflow_action=plan
ansible-playbook -i localhost, site-workflow.yml -e "workflow_config=$WORKFLOW_CONFIG" -e workflow_action=initialize -e workflow_confirm=CREATE_VALIDATION_ONLY
ansible-playbook -i localhost, site-workflow.yml -e "workflow_config=$WORKFLOW_CONFIG" -e workflow_action=verify
```

plan 只读依赖和已有回执。仅在确认可以写入测试组织时运行 initialize，顺序建立作业、绑定、工作流、审批、验证节点及成功边，再读回模板。verify 只读并输出受限策略。重复初始化预期 changed=0。不得并行初始化同一配置。遇到空回执、同名对象、额外边、错误归属或依赖漂移时停止，按控制器审计核对 ID。不要删除回执重试。更改版本或依赖会生成新名称，旧模板需人工退役。本入口不负责授予 RBAC，也不调用 launch。

## 接管与验收记录

在企业演练日志核对 single AAP launch。模拟主机 A 丢失应答后，Ansible 等待备库追平 WAL、关闭旧主、提升备库。主机 B 仅在租约过期后以新代次对账，旧代次写入失败。独立只读角色导出的签名证据位于 artifacts/audit/stream-*/takeover/，单独保管其公钥和摘要。此测试用同机双实例与逻辑主机，未证明跨机网络隔离、独立 WORM 留存或真实工作流接管。Local 中断仍保留额度并人工确认，禁止重放。

首次现场应逐项登记开始与结束时间、目标、版本、执行人、独立复核人、证据摘要与结果。缺少任一必要证据保持 NOT_TESTED。检查节点和 ClusterOperator 就绪、DNS 与入口、企业身份、Worker 扩缩及外部 ECS 保留、CSI 读写与快照恢复校验和、停用和卸载保护、实际费用及残留。撤权、作业未知、归属漂移、账单缺失或预算越限时停止，按[中止与对账](DISPATCH.md#中止与对账)处理。实机变更须另行审批并验证现场恢复方案。
