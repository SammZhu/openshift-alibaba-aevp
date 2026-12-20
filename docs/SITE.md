# 实机安装模式与现场交接

本页介绍离线生成参数草案、现场签名授权登记与六阶段进度回传。要启用[最终检查、联调及用量对账](DISPATCH.md)，在启动服务前配置审核根目录，并使用带 review_root 的草案生成命令。Portal 没有调用云 API 或启动上游安装的权限。「已报告完成」只表示六个阶段都有签名记录，未独立验收。授权事件不会解锁实机写入，也不能替代客户变更审批。

## 先跑离线验证

按[操作指南](OPERATIONS.md#项目控制台)准备源码环境和 PostgreSQL。从项目根目录执行。试点额外执行[候选锁对照](CONTINUITY.md#三仓候选)。PROJECTS_ROOT 为三个上游仓库的共同父目录，需包含[部署锁](../fixtures/deployment-lock.json)中的 Git 对象。第一条不需要上游仓库，第二条额外生成并解析真实上游 Inventory，检查两域草案和签名命令。后两条以临时公钥验证浏览器导入、数据库记录与失败后的对账流程。

```sh
ansible-playbook -i localhost, verify-deployment.yml
ansible-playbook -i localhost, verify-deployment.yml -e "projects_root=$PROJECTS_ROOT"
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_action=test -e portal_runtime=Operator
```

## 设置独立信任

现场审批方和执行方分别保管独立的 Ed25519 私钥，均不得复用 Portal 回执密钥。变量使用无空格、无符号链接的规范绝对路径，文件禁止组和其他用户写入。私钥为本用户所有的 0600 PKCS#8 PEM，只在相应隔离签名机使用。APPROVAL_TRUST、RUNNER_TRUST 为管理员经独立渠道分发的 PEM 公钥。现场配置含域名和资源规划，目录与回执仅分发给获授权人员。不要上传令牌、私钥、kubeconfig 或原始日志。

在源码服务启动前设置两把公钥。可同时启用[完整 Payload 核验](READINESS.md#完整发行内容与配套镜像)，在冻结前检查对应报告。以下只展示现场事件信任配置。

```sh
export AEVP_SITE_APPROVAL_TRUST="$APPROVAL_TRUST" AEVP_SITE_RUNNER_TRUST="$RUNNER_TRUST"
ansible-playbook -i localhost, portal.yml
```

1. 按[部署向导](OPERATIONS.md#从界面部署-openshift-集群)完成新版演练。切换到「集群部署 → 实机安装」，核对目标和执行器，下载签名交付回执。每个目标从 0/6 开始，未配置公钥时禁用导入。旧回执仍可独立验签，需重新演练才能生成交接材料。
2. 在受控工作机上按[独立复核](OPERATIONS.md#从界面部署-openshift-集群)准备 BUNDLE、TRUST、FROZEN、EXECUTION、ATTEMPT。TRUST 为该项目的回执公钥。TARGET 为一个已签名的集群名。INVENTORY 指向锁定提交 5170e3de64aa6037005f40825109091bf72d6267 的 alibaba-openshift/ansible/inventory.yml。PARENT 必须是当前用户拥有的现存 0700 目录。
3. PLACEMENT 指向下列格式的现场 JSON，每个目标一份。使用客户审核过的可用区名、规格、OSS 桶和本机配置档名称。配置档只允许名称。公有云地域必须与冻结计划一致。专有云将演练槽位 apsara-lab 映射到实际地域。基础域名和现场映射须额外审核，原演练预算和库存未按现场值复算。

新版草案必须填写 profile，owner 为现场云账号标识。Apsara 另填组织、资源集与服务主机名，不带协议和路径。必填 ROS、ECS、VPC、RAM、CLOUDDNS，仅在启用 CCM 时增加 SLB，仅在启用 NAS 时增加 NAS。旧草案仅保留历史对账用途。下例使用 CCM 开启、专有云 NAS 关闭的默认组合。

公有云示例

```json
{"base_domain":"example.net","region":"cn-wulanchabu","zones":["cn-wulanchabu-a","cn-wulanchabu-b","cn-wulanchabu-c"],"oss_bucket":"example-iso","aliyun_profile":"site","control_plane_type":"ecs.g7.xlarge","profile":{"owner":"tenant1"}}
```

公有云固定 jump，预留一台跳板机。Apsara 在向导中选择 helper 时使用下方示例。选择 peering 时删除 existing_vpc_id 和 existing_vswitch_id，改用 apsara_peer_operator_vpc_id 指定操作机 VPC。两种路径互斥，需在现场复核 CIDR、路由和可用区。

```json
{"base_domain":"example.net","region":"private-site","zones":["zone-a","zone-b"],"oss_bucket":"example-private","aliyun_profile":"site","control_plane_type":"ecs.g7.xlarge","mirror_instance_type":"ecs.g7.xlarge","existing_vpc_id":"vpc-helper","existing_vswitch_id":"vsw-mirror","apsara_image_id":"m-example","apsara_oss_endpoint":"oss.example.net","profile":{"owner":"tenant1","organization":"org1","group":"group1","endpoints":{"ROS":"ros.example.net","ECS":"ecs.example.net","VPC":"vpc.example.net","RAM":"ram.example.net","CLOUDDNS":"dns.example.net","SLB":"slb.example.net"}}}
```

## 生成受控草案

```sh
ansible-playbook -i localhost, site-handoff.yml -e "bundle_file=$BUNDLE" -e "trust_file=$TRUST" -e "expected_frozen=$FROZEN" -e "expected_execution=$EXECUTION" -e "expected_attempt=$ATTEMPT" -e "target_name=$TARGET" -e "site_inventory=$INVENTORY" -e "site_placement=$PLACEMENT" -e "site_parent=$PARENT"
```

记录输出中 NOT_TESTED 后的 REVIEW_DIR、CONFIG 和 SUBJECT，分别为新目录路径、配置摘要和目标索引。由独立审查人核对以下内容并从受控记录交接摘要。每次分配新目录，失败时废弃本次未完成目录。

- inventory.yml 逐字节保留上游静态定义、平台默认值和阶段选择规则。跳板机由未来的安装过程动态发现。
- group_vars/all.yml 覆盖两套锁定模板各自的全部顶层字段，包括 OCP 版本、安装方式、三控制节点、镜像参数、子网、VIP、Worker 池、CSI、CCM 及禁用销毁。使用 ansible-inventory 解析 local 主机确认覆盖生效。SSH、拉取凭据和云身份只使用 lease:// 引用。固定工作目录与 CLI 位置是隔离运行约定，现场仍须实现凭据插件、验证依赖和可达性。禁止直接运行安装或覆盖已有 group_vars。
- request.json 包含签名回执范围、配置摘要、上游提交、建议入口和 NOT_TESTED。公有云按 Assisted 或 Agent-based 选择 site.yml 或 site-agent.yml，再接 site-post.yml。专有云对应 site-apsara.yml。以上仅用于核对映射。现场覆盖项、库存和回执范围共同进入摘要。配置变更后不得续用旧授权，应重新评估、冻结、演练并交接。

## 登记授权和阶段事件

审批或执行方分别核对同一份 REVIEW_DIR 和经独立审核取得的 CONFIG。EVIDENCE 是该次变更单、阶段证据或对账记录的 SHA-256 小写十六进制摘要，原件在独立受控存储中保留。OUTPUT 指向尚不存在的绝对文件路径。APPROVAL_KEY 仅在审批机使用。

```sh
ansible-playbook -i localhost, site-event.yml -e "review_dir=$REVIEW_DIR" -e "expected_config=$CONFIG" -e "approval_trust=$APPROVAL_TRUST" -e "runner_trust=$RUNNER_TRUST" -e "site_key=$APPROVAL_KEY" -e site_event=Authorized -e completed=0 -e "evidence_digest=$EVIDENCE" -e "event_output=$OUTPUT"
```

需导入[双签验收记录](ACCESS.md#双签验收)时，前五次 Running 必须使用相应阶段的末检查点摘要。第六阶段最后一次交接后停在 5/6，依次复核作业证明、独立现场回归、只读健康检查、资产签名和索引，使用 evidence 返回的摘要签署 Completed。

由批准原计划的 reviewer 在「实机安装」导入这个 JSON。用[现场授权包复核](FIELD.md#独立复核授权包)独立核对回执、配置和事件链。每次签发起一小时有效。按[续签与恢复](CONTINUITY.md#续签和异常恢复)维护完整链和当前摘要。之后每次以 PREVIOUS 指向上一条已登记的事件原件，对照界面显示的序号和摘要。EVENT、COUNT、SITE_KEY 按表设置，每次更换 OUTPUT 与 EVIDENCE。在对应签名机运行，不能把两把私钥放到同一台操作机。

```sh
ansible-playbook -i localhost, site-event.yml -e "review_dir=$REVIEW_DIR" -e "expected_config=$CONFIG" -e "approval_trust=$APPROVAL_TRUST" -e "runner_trust=$RUNNER_TRUST" -e "site_key=$SITE_KEY" -e "site_event=$EVENT" -e "completed=$COUNT" -e "previous_event=$PREVIOUS" -e "evidence_digest=$EVIDENCE" -e "event_output=$OUTPUT"
```

| EVENT | COUNT 与条件 | 签署及导入 |
| --- | --- | --- |
| Running | 每完成一个阶段增加 1，依次为 1–5 | 执行密钥，原演练执行人 engineer |
| Completed | 仅允许从 5 到 6 | 执行密钥，原执行人 |
| Failed / Unknown | 保持上次已完成数，已失败或无法确认 | 执行密钥，原执行人 |
| Reconciled / Abandoned | 仅在失败或未知后保持原数，确认可继续或终止 | 执行密钥，原执行人 |
| Authorized | 对账后保持原数，重新授权 | 审批密钥，原复核人 |
| Renewed | 旧授权到期前签署并导入，保持原阶段与配置，严格延长有效期 | 审批密钥，原复核人 |
| Revoked | 非终态下保持原数并撤销 | 审批密钥，原复核人 |

每个目标按准备环境、准备镜像、安装控制面、配置云组件、接入 Worker、验证平台依次记录。导入后刷新页面核对状态。终止、撤销、完成均不可继续。签名文件上限 16 KiB。签名只证明指定密钥的声明，证据原件和实际资源须独立核实。事件不自动从现场采集。未接入企业身份时只区分演练角色。

## 中断与恢复

- 先停止外部调度。按租户、冻结摘要、目标、云域、执行器、尝试和配置摘要定位记录，核对远端作业、资源所有者、账单和最近完成阶段。撤销事件不会取消外部任务。
- 超时或结果未知时记录 Unknown，禁止盲目重新派单。只在现场确认无重复写入风险后登记 Reconciled，再由原复核人重新签发 Authorized。无法确认时保留阻断，或经授权后记录 Abandoned。恢复从下一阶段开始。Portal 不会执行续跑、回滚、资源清理或扣减现场额度。
- 保留原事件链和两把公钥。重启后从 PostgreSQL 重验。更换公钥、链断裂或验签失败时显示未验签，先恢复受信材料再核对。页面展示最近 40 条已结束尝试中的新版成功目标，并保留仍有联调或用量预留的历史目标。长期归档、历史密钥轮换及跨站恢复仍待现场接入。
