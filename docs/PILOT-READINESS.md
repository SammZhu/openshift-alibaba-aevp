# RH Demo 管理平台与乌兰察布首次试点

**只有 70 GiB 的 RH Demo 管理机先走[单机首次联调](RH-DEMO-70G.md)。** 该流程只做 Lite 自身的首启与验收。下列完整介质样例按 450 GiB 可用、400 GiB 需求模拟，不能当作小规格主机的现场读数。

首轮只规划一个公有云集群，使用 Standalone、Local 与跳板机，默认两区各一个 Worker。ACM、GitOps 和 AAP 可选，Apsara 另行授权。没有现场条件时运行第一节及[管理平台重建规划](DEMO-REBUILD.md)，按需预览定时器。工作站和独立观察机使用 Ansible，Lite 运行机仍只需 Podman。

## 离线准备

在源码根目录按[操作指南](OPERATIONS.md#项目控制台)准备普通用户、Python 虚拟环境、requirements-ci.txt、Node 与 Git。直接使用示例可生成一次模拟报告。使用新建私有目录，重复执行前给新报告换名。报告包含配置的网络范围，按内部材料保管。

```sh
export REPORTS="$(mktemp -d)"
export REPORTS="$(cd "$REPORTS" && pwd -P)"
ansible-playbook -i localhost, pilot-readiness.yml -e @config/pilot.example.yml -e "pilot_output=$REPORTS/pilot.json"
```

按[样例](../config/pilot.example.yml)复制变量文件再调参。版本来自当次发行目录，支持 amd64、arm64 和公有云 Assisted、Agent-based。不要填写云身份、账号或凭据。样例的 4.20.50、预算及容量均为演练输入，不代表厂商支持期、报价或最低硬件要求。

| 输入 | 解释 |
|---|---|
| cpu、memoryGiB | RH Demo 管理机规划值，本次演练暂按至少 4 vCPU 和 16 GiB 筛查，运行前复核实际负载 |
| freeGiB、requiredGiB | 同一文件系统可用量及操作员测算的空间需求，包含镜像、解包、试验副本、回退副本和临时空间 |
| hours、windowHours | 预计作业小时和环境剩余小时，后者必须更长，另给恢复和移交留余量 |
| networks | 已知保留 IPv4 网段。与默认目标 10.0.0.0/16 重叠时阻断 |
| budgetFen | 720 小时模拟月度上限，单位分。仅使用仓库合成库存、配额和单价，不能用来批准实际费用 |

复用安装向导和容量复算，检查三仓候选锁、交付索引、版本状态、管理机与预算。demand 依次为 ECS 数、vCPU、内存 GiB、磁盘 GiB、负载均衡数及快照数。未通过的规划项列在 blockers 中，报告仍保留，命令失败。格式无效、版本不受支持、材料不配套或目标已存在时停止。即使通过也保持 live=false、NOT_TESTED，不会连接 RH Demo、调用阿里云或授权安装。

在源码 Portal 中展示报告，先按[共享池](MEDIA-POOL.md#配置和启动)设置 POOL 并保持回收关闭。在 REPORT_CONFIG 所指的私有 YAML 中填写报告实际绝对路径。若已有租户配置，在同一节合并，避免覆盖已有项。

```yaml
media_continuity:
  north:
    pilot: /srv/reports/pilot.json
```

```sh
ansible-playbook -i localhost, portal.yml -e "media_pool=$POOL" -e "@$REPORT_CONFIG"
```

「环境就绪中心」只显示本租户规划摘要。报告超过一天、版本目录变化或后端复算不符均需重新生成。报告不构成签名授权。另开终端从同一目录停止开发服务。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

## 现场分段验收

| 阶段 | 放行前须由现场责任人核实 | 停止条件 |
|---|---|---|
| RH Demo | 到期时间、主机架构、rootless Podman、磁盘空间、代理和出站策略、8765 本地访问。按[Lite 加载与启动](../lite/README.md#加载)验证清单和同架构 Red Hat PostgreSQL 16 摘要 | 介质不全、数据库不可解析或无恢复窗口 |
| 可重建管理机 | 在环境就绪中心检查数据库、引擎与 EE。按[恢复指南](MEDIA-RECOVERY.md)在独立存储保留签名材料及审计摘要，演练恢复。RH Demo 销毁视为 Pod 数据丢失 | 不可恢复、无独立保管或未排空作业 |
| 只读接入 | 单独确认中国站测试范围、cn-wulanchabu、独立只读 RAM 角色和短期 STS。按[接入指南](ACCESS.md#准备授权)完成冻结、身份核对及标签发现，对账区域可用区、VPC、交换机、路由、DNS、配额、库存与计价 | 身份、标签或归属不符，网络冲突，库存过期，费用不可核对 |
| 变更前评审 | 重新申请变更范围、预算、时窗、停止责任人和独立审批，确认 CAPI Worker 凭据、CSI 权限、镜像来源、签名及双向连通性 | 离线报告、只读授权或模拟回执不能放行 |
| 实机验收与退出 | 按[首装基线](../fixtures/first-install.json)验证节点和集群 Operator、DNS/Ingress、身份、Worker 扩缩容、外部 ECS 保护、CSI 读写与快照校验、停用和卸载保护、费用及残留对账。另行授权后仅清理明确归属的资源 | 失联、撤权、超预算或归属漂移时保留证据与预留，暂停操作 |

上述条件须另行现场验证。不要用历史管理机镜像中的凭据和安装状态初始化新主机。

## 独立观察机调度

使用[监控变量](MEDIA-TAKEOVER.md#独立监控)设置 WATCH，绝对路径、0600、运行用户持有。变量文件仅包含 media_tenant、heartbeat、watch_directory 和可选 watch_gateway。先在虚拟环境执行 render，只预览定义，不启动或接入任何服务。

```sh
ansible-playbook -i localhost, media-schedule.yml -e schedule_action=render -e media_tenant=north -e "watch_config=$WATCH"
```

正式启用前确认独立 Linux 观察机具有可持续运行的用户级 systemd、可信源码目录、同一虚拟环境、稳定挂载和出口授权。用户退出后仍需调度时，由管理员核验用户服务生命周期。无授权不要执行 enable。定时器第一次触发会实际运行 media-watch.yml，可能发送通知。

```sh
ansible-playbook -i localhost, media-schedule.yml -e schedule_action=enable -e media_tenant=north -e "watch_config=$WATCH"
ansible-playbook -i localhost, media-schedule.yml -e schedule_action=status -e media_tenant=north -e "watch_config=$WATCH"
```

每次结束后 30 秒再运行，单次上限 100 秒。检查计时器 ActiveState、LastTriggerUSec 和上次服务 Result。服务非零可能表示业务告警或未确认通知。另监测主机存活及观察记录 120 秒时效。停止后保留单元文件和事件，已经运行的单次检查可继续到结束。

```sh
ansible-playbook -i localhost, media-schedule.yml -e schedule_action=stop -e media_tenant=north -e "watch_config=$WATCH"
```

### 观察机失联演练

在另一个故障域准备 SENTINEL 变量文件，格式与 WATCH 相同。heartbeat 改指向观察机 watch_directory 的只读挂载，watch_directory 设为另一专用 0700 目录，使用独立的通知通道。两端同 UID，时钟同步。角色通过命令传入，不写入变量文件。只预览时执行第一行。第二行会实际落盘并可能投递，须单独授权。

```sh
ansible-playbook -i localhost, media-schedule.yml -e schedule_action=render -e media_tenant=north -e watch_mode=observer -e "watch_config=$SENTINEL"
ansible-playbook -i localhost, media-watch.yml -e "@$SENTINEL" -e watch_mode=observer
```

启用、查询或停止时沿用上节命令，替换 WATCH 为 SENTINEL 并始终附加 `-e watch_mode=observer`，否则操作的是普通观察机。独立单元 aevp-sentinel-north 使用 sentinel 订阅。超过 120 秒、未来时间、记录缺失或待投递均告警，状态不变不重复写事件。恢复写 Recovery。保留操作沿用下一节并换用 SENTINEL。失联也可能由挂载故障导致，仍须从外部检查两级主机及定时器。源码 Portal 可在同租户配置中添加 sentinel 指向巡检输出目录。

## 独立通知保留

默认不清理。只有 HTTPS 模式成功确认且生成本版 ack 文件的事件可清理。保留最近一条已确认通知及全部未确认通知。离线目录及旧版本缺回执的记录不自动删除。旧回执缺口会阻止继续清理，先独立归档核对。参数 retention_days 为 1 至 3650 天，从消费确认时算起，与业务库 retentionDays 分开。

```sh
ansible-playbook -i localhost, media-notifications.yml -e "@$WATCH" -e retention_days=90 -e notification_action=preview
```

预览每批最多 200 个连续事件。核对目录、租户、保留期、归档与 eligible，按组织流程取得删除授权。将该批 digest 设为 RETENTION。不把此摘要视为身份认证。执行时复核摘要，遇到中断用原命令继续，完成后重新预览。仅在明确授权的目录使用。

```sh
ansible-playbook -i localhost, media-notifications.yml -e "@$WATCH" -e retention_days=90 -e notification_action=prune -e "approved_retention=$RETENTION"
```

## 跨节点共享卷预检

沿用[传输参数](MEDIA-TAKEOVER.md#跨管理机持久续传)设置 TRANSFER。两台已授权管理机同 UID，读写同一专用目标卷，同路径只读源。本机安装 Ansible，另一端需要 Python 3。PEERS 指向 SSH 清单，使用已验证的主机密钥及独立 SSH 别名。SHARE 指向新文件，父目录 0700，同一受信任控制域，两端均能读取。禁止将回执交给不可信写入者。

```yaml
all:
  hosts:
    localhost:
      ansible_connection: local
  children:
    aevp_peers:
      hosts:
        manager-b:
          ansible_connection: ssh
```

```sh
ansible-playbook -i "$PEERS" media-share.yml -e "@$TRANSFER" -e share_peer=manager-b -e "share_receipt=$SHARE"
```

预检会在专用卷写随机探测目录。检查单包空间、源首尾抽样、双向可见性、目录互斥及释放后接管、同目录重命名、fsync、节点标识和时间偏差。失败时保留故障现场，先等持锁进程退出，再核查残留。不能证明存储断电持久性、整个源文件一致或故障域独立。回执有效 1 小时，绑定任务、源、目标、租户、大小和摘要。两端启动与续传均提供同一份经独立签名的回执。旧版未记录节点的未完成任务升级后也须先提供预检回执。旧回执过期时重新预检并改用新路径。

独立复核员确认两端节点、任务作用域及预检现场输出，将独立收到的 digest 设为 PAIR_DIGEST。PEER_KEY 是仅在复核端使用的专用 Ed25519 PEM 私钥，PEER_TRUST 是两端独立配置的对应公钥。使用绝对物理路径，私钥、回执文件 0600，所属目录 0700。SIGNED_SHARE 为新文件。第一行在复核端执行，第二行在各接管端执行，交接期间保持摘要和公钥来源独立。

```sh
ansible-playbook -i localhost, media-custody.yml -e media_tenant=north -e custody_action=sign -e "share_receipt=$SHARE" -e "signed_receipt=$SIGNED_SHARE" -e "custody_expected=$PAIR_DIGEST" -e "custody_trust=$PEER_TRUST" -e "custody_signer=$PEER_KEY"
ansible-playbook -i localhost, media-custody.yml -e media_tenant=north -e custody_action=verify -e "share_receipt=$SIGNED_SHARE" -e "custody_expected=$PAIR_DIGEST" -e "custody_trust=$PEER_TRUST"
```

接着按[跨机续传](MEDIA-TAKEOVER.md#跨管理机持久续传)操作。Portal 的 share 改指向签后文件，并设置 shareTrust 为可信公钥路径。旧版未签名 Pair 不再接受。签名表明复核员认可该摘要，节点身份与测量真实性依赖可信预检环境，不提供硬件证明。

同机调试只允许标记 Simulation，使用另外的新路径。不会访问远端，仍会读源及写探测目录。演练回执不能用于接管。

```sh
ansible-playbook -i localhost, media-share.yml -e "@$TRANSFER" -e share_peer=localhost -e share_mode=Simulation -e "share_receipt=$SIMULATION"
```

## 大包审批续签与审计

沿用[切换申请与审批](MEDIA-TAKEOVER.md#切换与故障处理)的 SWITCH、DIGEST、REVIEW_KEY、信任材料和健康回退对。小包仍可按原文执行 switch。大包在初次批准有效期间改用 stage，保持消费暂停。重建失败时按原流程核验并回退。重建成功后处于 Testing。CHALLENGE、EXTENSION 为新建文件，受控传递到各自执行端。

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=stage -e "approved_plan=$DIGEST"
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=challenge -e "approved_plan=$DIGEST" -e "switch_challenge=$CHALLENGE"
```

复核员核实本次重建目录复验结果、原计划、申请和独立留存的试验记录。确认 challenge 输出的 digest 后设置 CHALLENGE_DIGEST。在独立主机签发仅限这次激活的批准，有效期 1800 至 86400 秒，按两域完整复验时间预留。原批准允许在重建期间到期，续签不会启动第二次重建。

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=renew -e "approved_plan=$DIGEST" -e "switch_challenge=$CHALLENGE" -e "challenge_digest=$CHALLENGE_DIGEST" -e "switch_signer=$REVIEW_KEY" -e extension_seconds=7200 -e "switch_extension=$EXTENSION"
```

执行端重新核对签名、代次、重建目录、候选和回退对，提交前再次验证时效。失败时保持 Testing，禁止恢复消费。确认原因后重新办理续签或使用原申请 recover。激活成功后按原指南执行路由验证，再开放消费。

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=activate -e "approved_plan=$DIGEST" -e "switch_extension=$EXTENSION"
```

路由目录按内容摘要写入 .audit 记录，包含租户、代次、计划与库存摘要、状态、时间、前序摘要和可用的批准摘要。每次状态变化后将最新 head、申请、签名批准及验签公钥独立留存。以独立保管的 HEAD_DIGEST 复核当前链。失败时停止消费并调查，禁止用当前目录自行重置可信摘要。此链只记录已提交的转换，不包含被拒绝的请求，不替代外部防删除归档。

```sh
ansible-playbook -i localhost, media-cutover.yml -e "@$SWITCH" -e switch_action=audit -e "approved_plan=$DIGEST" -e "audit_head=$HEAD_DIGEST"
```

续签窗口为 1800 到 86400 秒，签发时刻可用，到期时刻即失效。复验前后都检查。复验跨过有效期时仍为 Testing，停止消费，确认路由未推进，再用新的文件名重新 challenge、renew 和 activate 或按原申请 recover。不得调整系统时间延长批准。

## 异地保全与复核

独立保管机只读挂载已经核验的 ROUTE 目录和原路由 trust 路径的交接公钥，使用相同 UID，绝对物理路径。SWITCH_TRUST 为切换审批公钥。VAULT 是每租户独用的异地 0700 私有目录，ARCHIVE_KEY 是保管端独用的 0600 Ed25519 PEM 私钥，ARCHIVE_TRUST 为独立分发的公钥。保管、交接、回执、审批分别用不同密钥。HEAD_DIGEST 来自本次已核准的审计输出。首次空库经授权设置 PREVIOUS=first。此后 PREVIOUS 必须来自上一次独立登记的 anchor，禁止用待核验目录内的值替代。

```sh
ansible-playbook -i localhost, media-custody.yml -e media_tenant=north -e custody_action=preserve -e "media_route=$ROUTE" -e "audit_head=$HEAD_DIGEST" -e "switch_trust=$SWITCH_TRUST" -e "custody_root=$VAULT" -e "custody_expected=$PREVIOUS" -e "custody_trust=$ARCHIVE_TRUST" -e "custody_signer=$ARCHIVE_KEY"
```

把新输出的 anchor 登记到另一独立防回退台账，设为 ANCHOR。停止访问原管理机后，保管端仅需归档、公钥和独立摘要即可复核历次签章、全部转换及祖先关系。

```sh
ansible-playbook -i localhost, media-custody.yml -e media_tenant=north -e custody_action=inspect -e "custody_root=$VAULT" -e "custody_expected=$ANCHOR" -e "custody_trust=$ARCHIVE_TRUST"
```

签名保全不能阻止存储层删除。保管端另设不可变存储与备份。摘要异常、孤立签章、传输中断或外部登记失败时停止推进，封存现场并与独立记录核实。不得删除或重置历史。Portal 可按[配置示例](../backend/media-assurance.example.yml)挂载只读副本，custody.anchor 使用独立登记值。页面只验最新签章与路由摘要，完整复核执行 inspect。

## 密钥轮换与台账断写

在独立保管端给每个租户准备单独的 LEDGER，使用外部持久挂载的 0700 物理目录，与 VAULT 分离。需同 UID、原子替换、可靠目录锁和 fsync。先核实挂载和容量，禁止以临时空目录接替丢失的台账。逐条文件登记用于检测缺口和恢复中断，无法提供存储端 WORM 或跨站原子事务。须另行保管获批摘要与公钥。每次只推进一个签章，登记核对后才能继续 preserve 或 rotate。

沿用上节变量。ARCHIVE_TRUST 始终指向目标签章公钥，ANCHOR 为独立复核后的目标摘要。LEDGER_PREVIOUS 从外部上次登记凭证取得。只在首次接入专用空台账且已独立核实整个归档时设为 first。首条采用当前获批快照，之后不能跨过中间签章。

```sh
ansible-playbook -i localhost, media-ledger.yml -e media_tenant=north -e ledger_action=preview -e "custody_root=$VAULT" -e "ledger_root=$LEDGER" -e "custody_trust=$ARCHIVE_TRUST" -e "ledger_previous=$LEDGER_PREVIOUS"
ansible-playbook -i localhost, media-ledger.yml -e media_tenant=north -e ledger_action=register -e "custody_root=$VAULT" -e "ledger_root=$LEDGER" -e "custody_trust=$ARCHIVE_TRUST" -e "ledger_previous=$LEDGER_PREVIOUS" -e "approved_anchor=$ANCHOR"
```

计划轮换前暂停写入。以当前公钥和独立登记的 ANCHOR 完成 inspect，确保台账已匹配。NEW_TRUST 和 NEW_KEY 是新的专用 Ed25519 公私钥，禁止复用任何退役密钥或其他职责的密钥。下例由获授权保管人于同一隔离签名端同时持有两把私钥时执行。新旧签名绑定相同租户、历史链头和前一签章，轮换不增加切换事件。原密钥已丢失或泄露时停止，走独立事故处置流程。

```sh
ansible-playbook -i localhost, media-custody.yml -e media_tenant=north -e custody_action=rotate -e "custody_root=$VAULT" -e "custody_expected=$ANCHOR" -e "custody_trust=$ARCHIVE_TRUST" -e "custody_signer=$ARCHIVE_KEY" -e "next_trust=$NEW_TRUST" -e "next_signer=$NEW_KEY"
```

将原 ANCHOR 作为 LEDGER_PREVIOUS。独立复核新公钥和输出后，更换 ARCHIVE_TRUST、ARCHIVE_KEY 与 ANCHOR，依次 preview、register 和 inspect。用当前公钥可追溯旧签章。验证完成后按机构策略停用旧私钥。下一轮 preserve 使用新 ANCHOR 作为 PREVIOUS。

**断写演练**　在隔离回归执行，不要人为破坏真实台账。观察 preview 的 pointerPending、registered、sequence 和 anchor。若签章落盘后指针未更新、台账未落盘或写入响应丢失，先恢复挂载，保持原 LEDGER_PREVIOUS，核对唯一后继及独立批准摘要，再执行下列命令。不得把预览输出自动当成批准。丢失可信摘要、多分支、缺号、租户不符或旧头回放时停止，保留原件调查。

```sh
ansible-playbook -i localhost, media-ledger.yml -e media_tenant=north -e ledger_action=recover -e "custody_root=$VAULT" -e "ledger_root=$LEDGER" -e "custody_trust=$ARCHIVE_TRUST" -e "ledger_previous=$LEDGER_PREVIOUS" -e "approved_anchor=$ANCHOR"
```

恢复后核对 registered 为真、pointerPending 为假、序号符合预期，重试同一批准不会再次追加。按上节执行 inspect。源码 Portal 的 custody.ledger 指向只读台账目录，独立设置最新 custody.anchor 和 custody.trust。Portal 显示轮换签章、公钥前缀、登记序号或不匹配提示。完整签章链在独立操作端复核。
