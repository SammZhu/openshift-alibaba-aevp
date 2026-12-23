# 首次授权接入与验收

适用于 AEVP 源码版 Standalone 和 Operator。无客户环境时只运行下方离线验证。后文列出现场接入合同，不提供实机启动开关。禁止直接执行审核目录里的占位变量。

按[接入向导](CLOSURE.md)串联本页步骤。现场接入请逐段阅读，create-flow 会创建控制器资源，不能在未授权环境运行。

## 离线验证

在仓库根目录以普通用户运行。按[首次准备](PILOT.md)安装 requirements-native.txt、准备三个上游仓库和 PROJECTS_ROOT。按[企业演练](ENTERPRISE.md)准备 PostgreSQL、Chrome、Bundle 与控制面缓存。

```sh
ansible-playbook -i localhost, verify-site-recovery.yml -e test_sdk=true
ansible-playbook -i localhost, verify-deployment.yml -e "projects_root=$PROJECTS_ROOT" -e test_sdk=true
ansible-playbook -i localhost, verify-enterprise.yml
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_action=test -e portal_runtime=Operator
```

第一条验证请求签名、凭据换发、分页与工作流拒绝条件。第二条包含第一条，另验证三仓归档、双域入口、真实任务映射、回环 AAP 和验收双签。第三条使用临时数据库主备及独立操作进程。最后两条检查 Portal 权限、验收记录和恢复。不会触达客户云或启动安装。

首次公有云试点可先按[RH Demo 离线准备](PILOT-READINESS.md)复算合成需求。通过后仍须完成下列现场授权。

## 准备授权

1. 为单个目标选择专用账号、隔离网络和预算。确认域名、VPC、路由与混合云互联不冲突。首次建议公有云 Local，AAP 另开一份专用计划。每次试点指定停止条件、恢复负责人和资源归属复核人。
2. 按[冻结和复核](PILOT.md#冻结和复核)准备签名源码、同架构完整 Payload、Portal 回执、现场授权链和独立 freeze_file。保留 FIELD_VARS，指向受控 YAML 文件。接收方移除 freeze_key。旧版缺少 stages、diskTest 或 estimateFen 的回执不能编译安装工作流，须重新规划、审批、演练及冻结。
3. 在「安装向导 → 实机安装」查看目标、subject、config 和 latestDigest。独立授权同步方将当前有效的 latestDigest 放入本机 current 文件，撤销、同步失效或断联时清空。绝对路径、非符号链接，密钥、令牌、外部配置及 current 文件均为操作用户持有的 0600。不要把凭据、原始账单、证据正文或数据库连接参数上传到 Portal。
4. 所有入口重验原件。discover、flow 仅用于进度 0。check-flow 需另设 current_grant，指向上述 current 文件。check-flow 和 observe-flow 支持有效的 Authorized、Running、Renewed。镜像报告和授权以较早失效时间为准。进入 Running 后按[进度交接](SITE.md)维护事件链。不同项目、环境和授权窗口的材料不可混用。

## 按标签自动发现

在 FIELD_VARS 追加 discovery_config 和 discovery_output 两个绝对路径。输出须为新文件。下例为 discovery_config 的结构，profile、region 与审核目录保持一致，所有占位符须替换。

```json
{
  "provider":"ProjectedSTS","subject":"<subject>","grant":"<latestDigest>",
  "current":"/srv/private/current","profile":{"owner":"<账号 ID>"},
  "region":"cn-hangzhou","arn":"<准确的 STS 调用者 ARN>","file":"/srv/private/sts.json"
}
```

- ProjectedSTS 从[原生采集](PILOT.md#原生只读采集)约定的 sts_file 读取短期凭据，每页重新加载。公有云同时检查 GetCallerIdentity 返回的账号和精确 ARN。Apsara 的 profile 还须包含 organization、group 和 endpoints。Apsara 通过已审核的 HTTPS 地址、组织和资源集发起请求，身份标记为 ScopedRPC，未独立核对厂商账号。内部 CA 通过 STS 文件的 ca 指定。
- 公有云还可选 [Vault AliCloud](https://developer.hashicorp.com/vault/api-docs/secret/alicloud)。provider 改为 VaultAliCloud，移除 file，增加 role、origin、ca、client_key、client_cert、token。后五项按[短租约配置](PILOT.md#vault-短租约)准备。role 必须是只读 RAM 角色的 STS 配置。插件使用 alicloud/creds 下的固定角色路径、租约查询与同步回收。Vault 令牌由现场 Agent 维护。剩余不超过 60 秒时重新申请，并复核新凭据的 ARN。仅支持可预先确定 ARN 的角色。回收 Vault 租约不保证已签发的云端 STS 立即失效。
- 现场管理员预先确认标签策略。仅查询 aevp-subject 等于当前 subject 的资源。此入口不创建标签。[ECS](https://www.alibabacloud.com/help/en/ecs/developer-reference/api-ecs-2014-05-26-listtagresources) 发现实例、云盘和快照，[SLB](https://www.alibabacloud.com/help/en/slb/classic-load-balancer/developer-reference/api-slb-2014-05-15-listtagresources) 发现经典负载均衡。专有云未配置 SLB 时从 coverage 排除。每种最多 64 页、合计最多 10000 项。重复游标、重复 ID、错标签、过期、撤权或超过十分钟均阻断。

以下命令访问获授权的只读 API，使用 Vault 时还会申请并回收动态租约。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=discover -e discovery_confirm=READ_AUTHORIZED_SCOPE
```

输出仅为候选清单，complete 始终为 false。空结果可能源于未打标签或范围不足。不得直接改为 true。资产复核人须另行与控制台、资源栈、CAPI 归属及账单交叉核实，补齐角色和漏列资源，再按[计量合同](PILOT.md#原生只读采集)独立签名。超过 60 个资产或计费系统不支持逐 ID 核对时使用[现场网关](FIELD.md#网关接口)。发现结果不授予删除或预算释放权限。

## AAP 安装流程

仅适用于演练回执中 executor 为 AAP 的目标。P0-H 的 site-workflow.yml 仍仅初始化断言任务。以下入口使用 alibaba-openshift 固定提交中的安装任务。编译在本地完成，检查通过只读 API 对照客户已配置的工作流。工作流可按[自动配置](CLOSURE.md#专用工作流)创建，也可对照清单手动配置。现场负责执行目录、Inventory 主机及组、凭据解析、RBAC 和批准人，不可将生成清单直接交给 launch。

在 FIELD_VARS 增加 install_flow 指向新文件，再执行第一条。使用[自动配置](CLOSURE.md#专用工作流)或按节点 identifier 顺序手动配置控制器。之后增加 controller_policy 指向 0600 JSON，执行第二条。示例中的 ID、地址与摘要都要替换。

```json
{"origin":"https://aap.example.net","platform":"gateway","ca":"/srv/trust/aap.pem","token":"/srv/private/reader",
 "domain":"apsara","organization":19,"workflow":42,"inventory":21,"project":8,"credential":6,"group":7,
 "ee":9,"image":"example.net/ee@sha256:<digest>","remote":123}
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=flow
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=check-flow
```

- 按 install_flow 中的 source 固定 Project，关闭自动更新。Inventory 顶层变量只有 aevp_domain、aevp_config 和 aevp_seal，分别取清单的 domain、config、seal。主机和组内配置还须现场独立核验。控制器路径支持 gateway 和 controller。
- 每阶段先审批，成功边只连接下一节点。审批模板名称为 identifier、短横线及 reason，超时 1–1800 秒。作业模板的 extra_vars 使用 variables 对应的 JSON 对象，节点 extra_data 为空。禁用提示、调查、计划、并发、分片和实例组回退。只允许固定的一个凭据与实例组，检查源提交及 EE 摘要。检查不验证实际 RBAC、审批人身份和运行时环境。
- 专有云拆分 10 和 12。两域都在阶段 10 后单独准备 Worker 管理身份，经 worker-identity 审批后，在尚无 CAPA 注册时用 platform-worker-client 的 create 首次签发，交接 worker_token，进入 12 登记 UID 与命名空间，随后 inspect。已有注册禁止重复 create。当前六阶段任务不调度 ACM、GitOps 或 live 回归，额外步骤须独立核验，不得插入冻结图。缺少节点、额外分支、越权参数、未完整分页均拒绝。

## 跨主机接管

仅在隔离试点且远端已有独立授权的 AAP 作业时使用。两台操作机须持有相同冻结材料、controller_policy 和独立身份。remote 填已确认的唯一工作流运行号。由管理员在专用空库部署[企业演练 schema](../enterprise/schema.sql)，为 aap_worker 配置客户端证书、主备 TLS 及单写隔离。此库和 Portal 租户库分开。先检查复制追平与旧主隔离。程序不会提升客户数据库。

FIELD_VARS 追加 observer_config 指向 0600 JSON。hosts 是两个不同的数据库主机名。worker 为当前操作机的唯一小写标识。首次登记使用 epoch 为 0。只有获准写入该观察账本时执行。

```json
{"hosts":["primary.example.net","standby.example.net"],"worker":"host-a","epoch":0,
 "current":"/srv/private/current","tls":{"sslrootcert":"/srv/trust/db.pem","sslcert":"/srv/private/db.crt","sslkey":"/srv/private/db.key"}}
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=observe-flow -e observer_confirm=RECORD_ONLY
```

记录返回的 job、epoch、remote、status 和 verifiedNodes。成功时核对已执行节点数与冻结图一致，逐个核验成功路径、审批时效、项目版本、执行环境、实例组和模板。字段缺失会拒绝登记成功，首次接入时先核对客户控制器的响应。此命令执行一次只读观察并写共享账本。若状态非终态，旧租约满 60 秒后，备用机填自己的 worker 和上次 epoch 执行同一命令。要求同一冻结摘要、同一控制器及作业、唯一匹配、未结束的意图与准确代次。分页、撤权、未过期或已结束均停止。阶段变更、续签或故障重授权后按[连续性指南](CONTINUITY.md)更新材料，保留原图、冻结摘要和观察标识，再核对唯一作业。此入口不重启安装、不取消远端任务、不自动更新 Portal 现场事件。共享账本演练验证进程隔离，物理双主机、网络分区和外部审计留存仍须现场验证。

## 双签验收

只适用于可彻底清理的隔离试点。生产集群不能使用清零证明。没有实机时只做[离线回归](CLOSURE.md#离线回归)。以下从 AEVP 根目录运行。各方分别保管自己的 FIELD_VARS，路径用绝对路径，每次变更授权后重新取得事件链、latest_digest 和 current_grant。旧检查点及旧版验收文件按原版本独立审计，不混用。

### 完成六阶段交接

计划启用 CSI 云盘和云盘快照测试，预留 60 GiB。按[作业交接](CONTINUITY.md#隔离作业交接)完成每个节点。前五次 Running 的 evidence_digest 必须是该阶段最后的 checkpoint。完成第六阶段所有节点后停在 5/6，确认为 Running 或 Renewed，无未决作业。保留有效冻结包、当前容量签批与现场账本。设置 state_key、runner 的 site_key 和新输出 job_proof。创建 0700 的 observation_dir，evidence_dir 指向尚不存在的独立目录。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=prove-jobs
```

作业证明签出后，另行取得隔离集群变更与清理授权，在锁定的 alibaba-openshift 工作树按 [PLATFORM-REGRESSION.md](https://github.com/SammZhu/alibaba-openshift/blob/5170e3de64aa6037005f40825109091bf72d6267/docs/PLATFORM-REGRESSION.md) 执行对应域的 live 回归，保留原报告为 observation_dir/regression.json。AEVP 编译的作业只允许 inspect，不能代替这一步。仅接受相同集群、安装指纹、版本和镜像摘要，Apsara 首批限 linux/amd64 和未转换的镜像。核实测试 Worker 与两块卷、快照、驱动保护、恢复及清理记录。

### 采集和独立复核

在受信操作机将 cluster_profile 指向 0700 目录，内放 ca.pem、client.pem 与 0600 的 client.key。使用单独签发的只读客户端证书。仅允许对 api.<集群名>.<基础域>:6443 读取 ClusterVersion/version、列举 ClusterOperator 和 Node、读取 capa-system/caworkers-client 服务账号。核对三台控制平面、全部目标 Worker 的实例标识、版本、集群与服务账号 UID。禁止使用管理员或 Worker 私钥。输出 health.json。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=cluster-health
```

资产审核员独立验证原始探测、账单、受保护 ECS 前后快照和恢复数据。在签名机取得 job_proof、原始报告、健康结果、当前授权及上文的审核材料。asset_trust 为签署库存的公钥，site_key 指向对应独立私钥，measurements_input 指向仅含下表字段的 JSON。禁止用样例值作证。签署后将 measurements.json 连同原件交给复核双方，不交出私钥。

| 字段 | 现场来源 |
| --- | --- |
| captured | 回归和健康检查之后的 UTC 整数秒，两份观测与签署均须符合 900 秒时效 |
| dns、ingress、identity | 实际域名解析、入口和身份登录验证的布尔结果，均须成功 |
| foreignBefore、foreignAfter | 受保护 ECS 相同字段集合在试验前后的 SHA-256，须一致 |
| sourceChecksum、changedChecksum、restoredChecksum | 快照时、改写后和恢复后的数据 SHA-256，恢复值只与快照时一致 |
| billing、inventory | 账单和资源清单原件的 SHA-256，所有摘要均为 64 位小写十六进制 |
| residuals、monthlyFen | 测试残留列表须为空，与终态账单同口径的费用为非负整数分，须与清零前最近一次终态观测一致 |

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=sign-measurements
```

执行机用已批准的容量、冻结包和 asset_trust 生成八项索引并复算。失败或授权变更后重新核实时间与绑定，在新目录重新采集签署。健康文件及评估结果只是受签名约束的现场声明，独立复核仍须查验原件。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=index-evidence
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=evidence
```

### 登记和归档

按[现场进度](SITE.md)设置 EVENT 为 Completed、COUNT 为 6、EVIDENCE 为刚返回的 evidence 摘要，运行 site-event.yml 并导入 Portal。更新事件链，按[用量和双签释放](DISPATCH.md#用量和双签释放)录入对应终态的现场用量。核实完整清理后再签署清零证明。取得 Portal 释放回执，按[释放预留](CONTINUITY.md)处理现场占用。

将 previous_usage、release_file、portal_ack 指向清零前的签名用量、双签清零文件和 Portal 回执。执行人用 site_key 指向 runner 私钥，acceptance_output 为新草稿路径。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=attest
```

原 reviewer 在独立主机取得同一批原件，设置 acceptance_draft 指向该草稿，site_key 改为审批私钥，acceptance_output 改为新文件。

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=countersign
```

原 reviewer 在「安装向导 → 实机安装」点击「导入双签验收记录」，核对九项摘要、作业数和末检查点。按[验收归档](CLOSURE.md#验收归档)传递和复核。验收只表示签名材料一致，离线结果保持 NOT_TESTED。
