# 安装前最终检查与执行器联调

P0-I 的[首次授权接入](ACCESS.md)增加只读发现、观察接管和验收复核。执行器联调面向源码版项目控制台的 Standalone 和 Operator 演练。浏览器不能指定 URL、路径、模板、额外变量或令牌。联调使用合成凭据，Local 启动本机 Ansible 验证任务，AAP 使用内存工作流服务。两者都不会安装集群、创建或清理云资源。独立的 HTTPS 与上游入口适配器只在隔离测试中调用。所有结果仍为 NOT_TESTED。

## 准备与启动

1. 按[现场指南](SITE.md#先跑离线验证)准备环境，执行四条 Ansible 回归命令。完整回归需要锁定的三个上游 Git 对象。准备两个不同的 Ed25519 公钥、Portal 服务账号拥有的空目录 REVIEW_ROOT（绝对路径、0700、无符号链接）及单独的 PARENT。启动前设置以下变量。保持同一项目、服务、回执密钥和数据目录。

```sh
export AEVP_SITE_REVIEWS="$REVIEW_ROOT" AEVP_SITE_APPROVAL_TRUST="$APPROVAL_TRUST" AEVP_SITE_RUNNER_TRUST="$RUNNER_TRUST"
ansible-playbook -i localhost, portal.yml
```

2. 在另一终端加载同一源码环境，按[设置独立信任](SITE.md#设置独立信任)准备 BUNDLE 到 PLACEMENT 等输入及相同的 REVIEW_ROOT。用下面这条命令替代普通草案生成命令。每个集群执行一次。目录索引只能首次创建，已有目录不会被覆盖。

```sh
ansible-playbook -i localhost, site-handoff.yml -e "bundle_file=$BUNDLE" -e "trust_file=$TRUST" -e "expected_frozen=$FROZEN" -e "expected_execution=$EXECUTION" -e "expected_attempt=$ATTEMPT" -e "target_name=$TARGET" -e "site_inventory=$INVENTORY" -e "site_placement=$PLACEMENT" -e "site_parent=$PARENT" -e "review_root=$REVIEW_ROOT"
```

3. 核对输出的 REVIEW_DIR、CONFIG 和 SUBJECT。按[登记授权和阶段事件](SITE.md#登记授权和阶段事件)复核并签署 Authorized，原 reviewer 导入。服务从 REVIEW_ROOT 下的 SUBJECT 子目录重新读取 request.json、inventory.yml 和 group_vars/all.yml。改动配置后须重新评估、冻结和演练。
4. 原 engineer 在「集群部署 → 实机安装」刷新，展开目标的「安装前最终检查」。核对目标、执行器、授权截止时间、配置摘要和预留金额，选择「确认并启动离线联调」。仅成功的新版演练可用。此入口限进度为零的 Authorized。已推进阶段只允许按[续签与恢复](CONTINUITY.md#续签和异常恢复)复核现场进度。离线联调冻结提交和现场授权各自有一小时窗口，取先到期者。还需原 Git 版本、签名、库存、价格、预算、授权版本和计划复算一致。外部元数据和过期、撤销、重复授权均不能派单。
5. 查看联调进度及阶段日志。页面轮询任务，刷新后仍从数据库读取。日志只记录固定操作名、阶段、时间、状态和工作流编号。原始 stdout、stderr 和凭据不入库。授权事件链的 0/6 到 6/6 仅由现场签名更新。联调通过会释放本次演练预留，不释放已导入的现场占用。

## 中止与对账

「中止联调并保留预算」阻止后续阶段。执行器在检查点发现失权后中断本地进程并请求撤销租约。超时、进程重启或结果不明时保留预留，禁止自动重试或切换到 Local。该操作不证明外部作业已取消。先按远端编号、集群 UID、云资源归属及账单核对现场。按现场指南登记 Failed 或 Unknown，再登记 Reconciled 或 Abandoned。也可由原审批方撤销授权。若需继续原作业，在 Reconciled 后重新授权并保留占用，仍须通过原冻结窗口检查。新试点须独立评估和预留。过期须重新评估。现场已有资源时不得用零值绕过对账。

## 用量和双签释放

优先使用[只读采集与签名](FIELD.md#只读采集与签名)。也可用[原生采集](PILOT.md#原生只读采集)。两者均未接入时，执行方可从受信清单与账单手工生成 OBSERVATION 文件。路径均为绝对路径，私钥为各自独立保管的 0600 Ed25519 PKCS#8 PEM。每次输出使用尚不存在的新路径。CURRENT_EVENT 指向最新已导入的签名事件原件。以下 JSON 只示范字段，须替换采集时间、真实证据 SHA-256、数量和金额。

```json
{"captured":0,"demand":[4,16,64,500,1,0],"workers":[1,1,1],"monthlyFen":720000,"evidence":"替换为64位小写十六进制摘要"}
```

captured 为 UTC Unix 秒，不能早于当前事件或上次采集，导入时距今不足 900 秒。demand 顺序为 ECS、vCPU、内存 GiB、磁盘 GiB、负载均衡和快照。workers 按计划可用区逐项填写，monthlyFen 为人民币分计的月费用。签名确认来源和范围，Portal 不查询云账单。保留原始证据与签名文件。

执行方签署第一份观测，由原 engineer 在「实机安装」选择文件并点击「导入签名用量」。后续每次增加参数 `-e "previous_usage=$PREVIOUS_USAGE"`，指向上一份已导入的完整用量包。运行或排队时先处理联调。

```sh
ansible-playbook -i localhost, site-usage.yml -e usage_action=observe -e "usage_input=$OBSERVATION" -e "current_event=$CURRENT_EVENT" -e "approval_trust=$APPROVAL_TRUST" -e "runner_trust=$RUNNER_TRUST" -e "site_key=$RUNNER_KEY" -e "usage_output=$USAGE"
```

每一维取原计划和本轮历次观测的最大值。超额也记账，阻止新增超限预留。单签零值不会释放。确认资源已清零后，CURRENT_EVENT 必须为 Revoked、Abandoned 或 Completed。Reconciled 仍可重试，继续保留占用。ZERO 为新的清零观测文件，格式同上，数量与费用全部为零。USAGE 为最近已导入的同一终态用量包，至少需要一份。执行方签署 RELEASE 后，审批方在独立签名机核对事件、证据和上次摘要，再签署 APPROVED。最后由原 reviewer 选择「导入双签释放证明」。

```sh
ansible-playbook -i localhost, site-usage.yml -e usage_action=release -e "usage_input=$ZERO" -e "previous_usage=$USAGE" -e "current_event=$CURRENT_EVENT" -e "approval_trust=$APPROVAL_TRUST" -e "runner_trust=$RUNNER_TRUST" -e "site_key=$RUNNER_KEY" -e "usage_output=$RELEASE"
```

```sh
ansible-playbook -i localhost, site-usage.yml -e usage_action=approve -e "usage_input=$RELEASE" -e "current_event=$CURRENT_EVENT" -e "approval_trust=$APPROVAL_TRUST" -e "runner_trust=$RUNNER_TRUST" -e "site_key=$APPROVAL_KEY" -e "usage_output=$APPROVED"
```

Portal 的双签释放只更新项目占用账本。已做现场预留时，须在 Completed、Abandoned 或 Revoked 后下载该目标的 Portal 释放回执，按[现场预留释放](CONTINUITY.md#续签和异常恢复)核对前序、未决租约和双签零值。Reconciled 不能释放现场预留。若签名密钥丢失、信任配置变化或回执无法验签，停止操作并恢复原信任和证据。不可手工清表或重复派单。
