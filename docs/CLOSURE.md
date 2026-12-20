# 授权环境接入向导与首装归档

适用于源码版 Standalone 和 Operator。每个集群、每个授权窗口独立操作。实机启动未开放，代理只验证接入条件，结果始终为 NOT_TESTED。没有现场环境时只执行下一节。

## 离线回归

试点同时按[三仓候选](CONTINUITY.md#三仓候选)设置 CANDIDATE_ROOT。回归使用临时签名密钥恢复工作树，运行受限的 Local 检查，并演练制品、撤权、关闭租约与单独释放预留。

按[源码准备](OPERATIONS.md#项目控制台)、[上游仓库](SITE.md#先跑离线验证)和[企业演练](ENTERPRISE.md)准备虚拟环境、PROJECTS_ROOT、PostgreSQL、Chrome、控制面缓存。从仓库根目录运行。

```sh
python -m pip install -r requirements-native.txt
ansible-playbook -i localhost, verify-deployment.yml -e "projects_root=$PROJECTS_ROOT" -e "candidate_root=$CANDIDATE_ROOT" -e test_sdk=true
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_action=test -e portal_runtime=Operator
```

第一项集成回归包含 verify-site-recovery.yml，使用三个锁定源码、一次性密钥、拦截的 SDK 请求和本机 HTTPS 控制器。后两项使用隔离数据库和浏览器，测试任务单、权限、重复回传和阶段切换。不会向客户 AAP 写入，也不需要云密钥。

[试点候选核验](CONTINUITY.md#三仓候选)需要额外的候选 Git 对象。进入[隔离作业交接](CONTINUITY.md#隔离作业交接)前，Local 先取得有效的 agent 回执。作业记录保持 NOT_TESTED。

## 现场准备

1. 按[现场交接](SITE.md)准备专用账号、网络与预算，完成签名交付、明确中止条件及恢复责任人。原复核员登记首次授权。打开「集群部署 → 实机安装 → 授权环境接入向导」，核对项目、目标与当前授权，下载该目标的代理任务单。Authorized 或 Renewed 有效且进度为 0 时才提供下载。任务单用于匹配目标，不携带执行权限。
2. 按[独立复核授权包](FIELD.md#独立复核授权包)在仓库外建立 FIELD_VARS 指向的 YAML 文件，按[冻结和复核](PILOT.md#冻结和复核)签署并独立检查原件。每次变更后换新目录，私钥由相应人员独立保管。执行机不得持有审批或冻结私钥。
3. 按[按标签自动发现](ACCESS.md#按标签自动发现)准备 discovery_config 和 discovery_output。下列参数按步骤追加至同一目标的 FIELD_VARS。current_grant 和发现配置的 current 指向同一份最新授权摘要文件，由独立同步方维护，撤权或失联立即清空。audit_anchor 另存独立同步并验证过的最新事件摘要，用于只读取证与终态复核。手工静态副本不能感知撤权。输入均使用无符号链接的绝对路径。密钥、令牌、策略和授权摘要文件归当前用户所有且为 0600。输出目录 0700，文件名须未占用。

```yaml
current_grant: /srv/secure/current
agent_ticket: /srv/inbox/ticket-new-public.json
discovery_config: /srv/secure/discovery.json
discovery_output: /srv/audit/found.json
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=inspect
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=discover -e discovery_confirm=READ_AUTHORIZED_SCOPE
```

## 库存对账

由独立资产审核员在现场交叉核对账号、资源栈、标签、CAPI 和账单。按[资产签名清单](PILOT.md#原生只读采集)准备 asset_manifest，在 body **额外增加 discoveryDigest**，取 discover 输出的 digest。先核实原件再签名。captured 不早于发现时间，两个快照均须在 900 秒内且为同一次授权，库存账期取当前 UTC 月。不得通过复制候选集合生成完整性声明。专有云缺少 SLB 端点时，该服务不在发现范围内。

```yaml
asset_manifest: /srv/audit/signed-assets.json
asset_trust: /srv/trust/asset-auditor.pem
diff_file: /srv/audit/diff.json
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=reconcile
```

按 ID 和类型对比最多 10000 项，ECS 必须声明角色。有效输入有差异时先写入受限明细再失败。missing 为库存有而发现缺失，unexpected 为仅发现，conflicting 为类型不同。先独立查证并更换输出路径后重采。匹配只证明两份清单在本范围内一致，空集同样不能证明无残留。计量仍按独立接口及其资产数量限制执行。禁止据此删除资源或释放预算。

## 容量和预算

两个执行器均须先按[现场复算与预留](CONTINUITY.md#复算与预留)执行 price、approve-capacity 和 reserve。代理会在每个阶段重新核对预留。跨作业状态演练见[隔离作业交接](CONTINUITY.md#隔离作业交接)。

## 专用工作流

Local 目标跳至下一节。AAP 先按[安装流程](ACCESS.md#aap-安装流程)准备 install_flow 并执行 flow。已有现场模板可直接配置 controller_policy 并运行 check-flow。以下为自动创建新模板的独立路径，site-workflow.yml 只管理旧的断言模板。

要求独立且无执行权限的控制器配置身份、隔离组织、禁用未授权调度的 RBAC、预置依赖和独占状态目录。执行前独立核验 Project 修订及 playbooks、Inventory 顶层变量和主机组、EE 摘要、凭据、实例组与审批人。需确保配置过程中任何人都不能启动半成品。依据 [Controller 节点接口](https://github.com/ansible/awx/blob/devel/awx/api/urls/workflow_job_template_node.py)编排，具体 AAP 版本兼容性须在现场确认。

在 FIELD_VARS 增加 provision_policy，指向如下 0600 JSON。替换示意值，state 为预建的本机 0700 目录，单操作机独占，不能删除或回滚创建记录。此策略不带 workflow 或 remote。

```json
{"origin":"https://aap.example.net","platform":"gateway","ca":"/srv/trust/aap.pem",
 "token":"/srv/secure/template-writer","domain":"public","organization":19,
 "inventory":21,"project":8,"credential":6,"group":7,"ee":9,
 "image":"example.net/ee@sha256:<64位摘要>","state":"/srv/state/public"}
```

将 discovery_config 中的 current 与 current_grant 设为同一路径。先只读预览。将输出 plan 与冻结任务、依赖和目标一并交独立复核员审批。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=plan-flow
```

在 FIELD_VARS 设置 approved_plan 为带引号的完整 plan 摘要，flow_approval 为独立签名的新文件路径。在受控审批环境使用相同配置标识以及已签批的容量快照，临时将 site_key 指向复核人的审批私钥。approve-flow 复算计划、验证容量签批并签名，无需访问控制器、写令牌或现场账本。创建时仍必须通过共享预留校验。复核人应独立核对只读预览，签批完成后移除私钥访问权限。签名仅对当前目标、授权、配置、冻结图、预留和控制器依赖有效。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=approve-flow
```

在配置机核对签名文件并取得明确的控制器写入授权后才可执行。以下操作会在目标 AAP 中创建工作流、作业模板、凭据和实例组关联、审批节点及成功边。不会创建云资源、修改或启动已有模板。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=create-flow -e create_confirm=CREATE_TEMPLATES_ONLY
```

保存 workflow 编号，撤回配置权限并切换至只读 controller_policy。每个节点审批超时为 1200 秒。同一授权重复执行时回读并核验资源归属。标记为空、返回不明、重名或漂移时停止，隔离模板，保全状态目录和控制器审计记录，由独立管理员清点，禁止删标记重跑。审批人、实际 RBAC、执行目录与秘密解析还需人工核对。使用只读身份执行下列检查。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=check-flow
```

## 单次现场代理

核对任务单和目标，在 FIELD_VARS 增加 site_key 指向 runner 私钥、agent_output 指向新的 JSON 文件。Local 无需控制器。AAP 会先只读检查安装图。运行期间保持授权同步，执行后安全移除签名权限。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=agent
```

操作机重新计算对账结果，在每阶段前检查授权，依次执行仓库内固定域的六次 Ansible 参数断言，签署前重新校验输入。任何失败均停止。不会消费浏览器命令、运行客户 Inventory 或启动上游安装。由原 engineer 在「回传与归档」导入 agent_output。查看匹配数量、库存版本、资源需求、月费差额和有效期。签名结果仅对当前授权有效，重复回传会被拒绝。回执过期时按[续签与恢复](CONTINUITY.md#续签和异常恢复)更新授权、库存、预留和任务单。代理回执不能更新现场阶段或预算。

## 验收归档

仅在[双签验收](ACCESS.md#双签验收)后操作。将 FIELD_VARS 切换到完整事件链及最新 Completed 摘要，保留 job_proof、observation_dir、asset_trust、evidence_dir、previous_usage、portal_ack 和 release_file，增加 acceptance_file 指向 countersign 最终文件，acceptance_pack 指向新的绝对路径，例如 /srv/archive/pilot.tar。无需私钥。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=pack
```

将 SHA-256 从独立渠道交接。复核方使用同一版本的 AEVP、独立取得的可信公钥、签名回执、审核目录、事件原件、作业证明、现场观测和资产签名、前序用量与 Portal 回执、八项证据及索引、双签清零和验收文件，设置 acceptance_pack 为收到的文件路径后运行。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=verify-pack
```

按固定顺序重新生成并逐字节比对 tar，不解压外来文件。v2 归档含事件链、签名作业证明、前序用量、Portal 回执、双签清零、验收记录、八项索引、摘要清单和说明，用于内部交接。保留项目与目标标识，按敏感元数据保管。原始证据、现场密钥、配置及云凭据不打包。另行保管脱敏原件并按企业归档策略留存，复核仍须检查内容真实性和 Portal 最新用量。此入口不上传归档。
