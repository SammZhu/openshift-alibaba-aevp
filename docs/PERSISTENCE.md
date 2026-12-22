# PostgreSQL 元数据与 GitOps 交付演练

[操作指南](OPERATIONS.md#持久化与恢复) · [Operator 状态机](OPERATOR.md) · [总体设计](DESIGN.md)

## 命令行入口

[simulate.yml](../simulate.yml) 是无数据库的单会话回放。[metadata.yml](../metadata.yml) 使用本机 PostgreSQL，复用同一控制器、CRD 校验和双 Hub 合成快照。每次 Playbook 调用结束都会停止私有实例，数据留在本地。这两个命令行入口没有常驻 API、云资源操作或生产凭据。

[Standalone 容器部署](STANDALONE.md)由 Ansible 独立维护 Red Hat PostgreSQL 16 服务端，Portal 只通过私有套接字执行迁移及租户备份恢复。容器数据和本机源码实验的数据库互不复用。

## 数据权威与幂等

项目控制台在 runs.snapshot.route 中保存提供方、配置摘要、Git 版本、渲染摘要和副本数。仅 GitOps 交付写入 releases，Manual 结果以作业及回执为准。Local 发布先把已审核的输入写入 executions。工作线程在事务外运行固定校验，提交前再核对计划与版本，最终作业记录和任务完成状态在同一事务内提交。本地 Playbook 只做无副作用的检查，重试可以重复检查。下方分阶段重启流程用于独立的 metadata.yml 回归。

| 表 | 存放内容 | 一致性规则 |
| --- | --- | --- |
| schema_versions | [迁移](../persistence/migrations)名称及 SHA-256 | 事务级咨询锁串行迁移，已应用文件发生变化或出现未知版本时停止 |
| spending_limits | 项目并发预算、版本、复核身份摘要、时间 | 表锁串行更新，旧版本不能覆盖新值 |
| frozen_plans | 计划、提交人与复核人摘要、决定和时间 | 冻结摘要去重，批准或驳回只发生一次，执行凭据不入库 |
| inventories | 按摘要保存库存原件与采集时间 | 拒绝过期、未来、回退和同一时刻不同内容 |
| credential_versions | 租户内目标及用途、版本、到期时间、撤销标记 | 最新版本生效，轮换检查前序版本。外部授权由独立挂载目录维护 |
| assessments | 计划输入、任务顺序、额度判断、金额和授权快照 | 绑定库存外键，按项目、输入及复算结果摘要去重，无执行副作用 |
| registrations | 注册集群的别名、来源、UID、版本和时间 | 别名与 UID 分别唯一，不存连接凭据 |
| installation_attempts | 作业、尝试序号、冻结摘要、预留、执行身份、起止时间、终态回执及成功签名 | 同一作业最多一笔未释放预留，重试追加记录 |
| linked_evidence | 复核身份、签名回执和脱敏报告的签名包 | 每次尝试限一份，关联外键 |
| executions | 检查、安装预检和发布队列、输入摘要、阶段与脱敏日志 | 请求键唯一，行锁领取，每租户一个消费者 |
| bootstrap | 租户的当前集成计划、检查点及库存 | 按行加锁，运行形态切换时保留。Lite 不生成外部绑定 |
| runs | 模拟评估、计划、运行、报告、审批及目标配置 | 以租户、命名空间、样例、请求键去重。重试重新计算计划摘要，冲突时拒绝复用 |
| jobs | 作业 ID、原始计划摘要及作业阶段 | 同一运行只有一份记录。协调之前锁定关联行并复核身份 |
| outbox | 待发送、已确认或已取消 | 与运行和作业在同一事务创建，重试使用同一个 job_id |
| mock_receipts | 模拟执行器的接收凭据 | 主键为 job_id，重复派单不新增接收记录 |
| releases | 交付资源、发布资源、模拟 ApplicationSet 和最新 Application | 绑定作业 ID。逐次状态变化写入 events |
| events | 排队、回执、发布阶段和完成事件 | 终态不再写入。仅记录状态演变，不保留每一版完整清单 |

```mermaid
sequenceDiagram
    participant A as Ansible
    participant C as 模拟控制器
    participant P as PostgreSQL
    participant E as 模拟接收端
    A->>C: prepare
    C->>P: 同一事务写入运行、作业、待发送记录
    C->>E: 提交固定作业 ID
    E->>P: 接收记录落库，模拟丢失确认
    Note over A,P: 停止实例并退出进程
    A->>C: resume
    C->>P: 锁定原作业并复核身份与审批
    C->>E: 同一 ID 重试
    E-->>C: 复用接收记录
    C->>P: 确认派单，更新交付与验收状态
```

模拟接收端和控制器使用同一数据库的不同表。该实验能验证本地事务约束、接收方去重与回执丢失。接入 AAP 后必须具备按幂等键查询外部作业的能力。无法确认结果时应阻塞并人工对账。模拟时钟沿用固定回放时间，真实经过的时间不会自动消耗审批有效期。命令行样例使用 retail / retail-demo。[本机项目控制台](BACKEND.md) 将各租户的同名样例放在不同数据库中，并按会话分配权限。

## GitOps 契约

- ApplicationDelivery 绑定项目、租户、应用、仓库与 Placement。ApplicationRelease 引用运行和交付，固定 Git 提交与镜像摘要。两者进入审批摘要。样例使用 [storefront](../gitops/storefront.json) 和保留域名，不包含真实 Git 凭据。
- [共享适配器](../src/gitops.js) 复核 ACM 读取层给出的决策、治理和身份。按每个通过核验的目标生成单成员 List generator，冻结已批准范围。ApplicationSet 采用 create-update 和 preserveResourcesOnDeletion 作为演练配置。不会向集群应用这些清单，也不创建 Git PR。
- 对照项目、Hub、集群 UID、决策、仓库路径、目的命名空间和期望版本。只有 Synced 且版本相符时才采用健康值。版本漂移保持 Running，允许下一次观测。Degraded 产生失败终态，Healthy 产生模拟成功。现场结论始终是 NOT_TESTED。
- 单文件 Portal 的「应用交付」随当前拓扑选择切换。「作业与恢复」只读导入本地导出文件，独立于页面草稿。导入只检查格式和样例范围，不证明来源真实性，不能授权作业。

## 备份与恢复边界

[迁移 022](../persistence/migrations/022.sql) 新增队首有限重试的基线、复核日志和检查点巡检状态。恢复指纹涵盖新增表。复核记录独立于发件箱保留策略，巡检行不能替代库外证据。详见[积压与巡检](MEDIA-OPERATIONS.md)。

[迁移 021](../persistence/migrations/021.sql) 增加租户投递节流行和发件箱租约。备份覆盖调度状态，领取与确认时使用同一行锁。恢复后过期租约允许重投，仍需网关持久去重。检查点和异地记录独立保全。见[接管指南](MEDIA-RESILIENCE.md)。

[迁移 020](../persistence/migrations/020.sql) 为发件箱添加网关目标摘要、消费确认摘要和保留索引。旧目录记录保持原路由。独立检查点在备份之外，用另一把公钥验签。恢复数据库后先阻断历史清单，再与独立复核方确认最新记录。网关需保留跨恢复幂等键。见[恢复测量和检查点](MEDIA-ASSURANCE.md)。

[迁移 019](../persistence/migrations/019.sql) 增加最后通过验证的外部依赖、通知发件箱与增量累计值，均纳入指纹。恢复旧备份时核对签发方最新序号，不得依赖旧库防止回放。投递目录单独保护，恢复后以事件文件摘要去重。见[订阅及接管](MEDIA-CONTINUITY.md)。

[迁移 018](../persistence/migrations/018.sql) 将校验队列、小时增量、事件、依赖、采样及交接记录纳入指纹。新版备份清单含来源库名，供[新管理库重建演练](MEDIA-RECOVERY.md)校验。旧清单仍可走原隔离验证入口。

迁移 017 的 media_usage 和 media_cleanup 进入数据库备份指纹。卷、管理员策略和分卷另行保护。恢复后停用清理，先按[库存恢复](MEDIA-POOL.md#故障恢复)核实引用和实物，历史审批须撤回并重新核对。

P0-C 的交付状态与执行环境摘要随冻结计划和签名回执保存。文件系统中的每集群归属标记、私有作业目录及签名材料不在数据库备份内。恢复后须核对[执行门禁](OPERATIONS.md#安装交付包与执行门禁)，不要将历史检查记录作为新派单依据。

[备份任务](../persistence/backup.yml) 生成 PostgreSQL 自定义格式逻辑备份。旁边的清单记录归档 SHA-256 和账本所列各表行内容的指纹。[迁移 013](../persistence/migrations/013.sql) 将现场代理签名回执按授权摘要去重并纳入恢复比对。[迁移 012](../persistence/migrations/012.sql) 新增 field_reviews，保存首次验收双签记录，恢复时须重新配置独立信任。[迁移 011](../persistence/migrations/011.sql) 增加 stop_requested 标志，避免把中止请求当成远端取消证明。[迁移 010](../persistence/migrations/010.sql) 新增 site_runs 和 site_usage，保存联调进度、阶段日志、用量包与保留额度。排队或运行期间控制台拒绝备份。审核目录和签名原件另行保管。[迁移 009](../persistence/migrations/009.sql) 新增 site_events，按执行、尝试、集群与序号保存签名事件、导入人和时间。恢复后需原回执信任与独立现场公钥，按[现场交接指南](SITE.md)复核最新状态。[迁移 008](../persistence/migrations/008.sql) 持久化部署确认、队列领取标识和目标执行节点。报告文件、受信公钥及本地镜像不在备份内。恢复前停止所有旧执行器，核对未完成批次和外部状态，避免在两个数据库上重复派单。[迁移 007](../persistence/migrations/007.sql) 增加逐集群检查点 deployment_targets 和模拟 AAP 接收记录 mock_workflows。恢复后保留原请求与远端编号。迁移 006 新增预留回执与签名包。升级时遗留的活动安装作业标记失败，需重新采集并送审，历史记录不补签。预检签名密钥与信任公钥须分开备份，见[关联回执与独立验签](OPERATIONS.md#关联回执与独立验签)。迁移 005 增加预算及冻结计划，区分库存来源并扩展执行队列。旧库存默认不能送审。迁移 004 加入库存、授权版本和评估，外部授权目录、报告及签名密钥须独立保管。迁移 003 增加 registrations 与 executions。迁移 002 新增 bootstrap 表，按项目控制台租户保存最近一次平台计划、进度、模拟库存与累计创建数，更新时使用行锁。校验旧库时按已有的七张、八张、十张或十三张表计算。测试库串行启动，备份与指纹读取期间没有其他写入者。恢复先校验归档，再创建新数据库并在单事务中还原。逐表数据指纹相符后才导出恢复视图。原库仍用于后续演练，恢复库仅供验证，不会自动派单或接管。

只恢复本地自行生成且受控的备份。校验和无法替代签名或加密。此流程不包含全局角色、WAL 时间点恢复、云端对象、应用 PVC 或业务数据库。上线前需要独立备份介质、密钥管理、保留策略、恢复后外部作业对账、权限复核与切换演练。
