# 安装状态与自动化集成（隔离测试）

工程师从「工程交付中心 → 部署执行 → Pipeline 与状态」查看最近批次，或从「平台管理中心 → 自动化集成」进入版本对比。复核员在「审计与报告」查看安装状态、自动化审计，服务端禁止发起调试。未建立安装计划时先在向导复算目标。

## 单集群操作

每次在安装向导选择一个环境和一个集群。历史多目标配置可选取一个目标另建草稿，历史回执继续保留。旧多目标估算仅作比较，不允许冻结或重试。只读库存与多云应用仍可跨域。

在「安装状态 → Pipeline」切换批次，点阶段、Playbook、查看参数。工程师可从 public-lab 或 apsara-lab 打开该目标的单集群巡检。巡检仅检查教学样例，其他集群没有虚构的巡检入口。

在「参数表单与调试」选择独立计划。锁定集群名、OpenShift 版本与架构。backend/pipeline_fields.py 提供 13 个受控字段，取值为课程子集。对照上游 ansible/group_vars/all.yml.example 和 all.yml.apsara.example，Portal.network 和 Portal.verify 为编排选项。12-capa-machinedeployment 按 worker_zone_count 与 replicas_per_zone 计算规模。专有云仅选 Agent-based，site-apsara 按阶段生成 apsara_from、apsara_to 与 apsara_skip。禁用云盘会清除烟测。修改仅用于隔离检查，正式变更须回向导重新计算和审批。

state.yml 页选择快照和比较基准，导出当前脱敏 YAML。上游 tasks/load_state.yml 和 save_state.yml 操作工作目录内的状态，预览只生成独立教学状态，禁止覆盖现场 ID。检查点恢复仅适用于模拟故障，参数改变后需另起检查。

## 证据和权限

- 安装作业沿用原有冻结、独立审批、确认、预算、取消、重试及回执流程。Local 和模拟 AAP 共用执行入口。只有本机直接执行 deploy-local.yml 时采集固定脚本的 Task 名称、状态和耗时。EE、Appliance 和旧批次未产生的事件不补造。真实云安装始终锁定。
- 执行树把阶段、上游计划和实际回报分开。目录通过表示固定检查脚本逐项核对了文件名和阶段约束。点击计划项后查看参数。只展示安装计划的允许字段及编排器覆盖值，不读取主机凭据或原始 stdout。此处不解析任意 Inventory、Vault 或运行时动态变量。
- AAP 模拟器仅在回环地址接收固定模板。工作流授权仍由 Portal 管理。按意图查询已提交的作业，避免首次响应丢失导致重复启动。模拟回报粒度为阶段，复用现有模板和作业编号。无外部 URL、凭据、调度器或二次审批入口。
- 调试仅校验安装计划副本，不提交安装。在参数表单调整每区 1 至 3 台 Worker 和当前环境允许的可用区数量。Local 可选择模拟镜像域冲突，在第 2 阶段查看失败并从 R1 续检。续检要求同一发起身份、计划、版本、目标、参数、节点和匹配的检查点。原记录保留。运行记录展示最近 24 份调试和最多 20 批安装。记录与脱敏事件保存在租户目录 automation-checks 和 automation-events。特殊备份策略纳入这些目录前请单独核实。
- Local 隔离检查通过临时目录的 probe.yml 生成教学 state.yml。快照按初始状态和每个通过的阶段保存，摘要取规范化数据，按版本查看差异。模拟 AAP 显示阶段回报投影。两者均不读写现场资源 ID 或跨域共享文件。没有现场状态修复或云端续装入口。

## 更新离线版本对比

从仓库根目录运行。两个 Git 仓库和指定提交须已在本机备妥，路径按本机布局调整。候选库可以是 bare Git 仓库。本例为课程隔离目录，默认用同一提交校验零差异，比较新候选时指定其完整提交。

```sh
ansible-playbook -i localhost, automation-catalog.yml \
  -e baseline_repo=../alibaba-p1-maintenance/alibaba-openshift \
  -e candidate_repo=.ansible/candidate.git \
  -e candidate_sha=187170a3142721c47e6c1a3d5d39e0377871f6b6
```

该入口只读 Git 对象，更新 backend/automation/versions.json。比较目录、文件路径及两份模板顶层字段的行级变化，复杂多行值仍需人工检查。经审查后再重新加载服务。候选有 Ansible 文件变化时禁止直接套用旧编排。仅当目录相同且计划项全部存在时可选候选做 Local 对照检查，不执行候选代码。实际升级仍走工程 Git 审查、重新生成目录、版本锁及新计划，不允许热替换。

## 浏览器验证

按主操作指南准备隔离 PostgreSQL、Chrome、Playwright、Ansible 2.18.20 等依赖，在仓库根目录执行。

```sh
AEVP_DESK_TEST="$PWD/.ansible/preview" ansible-playbook -i localhost, portal.yml -e portal_action=test
```

检查 auto-*.png。覆盖两角色、候选对比、故障与续检、模拟模板 42、阶段事件、跨租户隔离、两次独立审批后分域执行和模拟响应丢失对账。测试依赖模拟器，不据此声明 AAP 或云端实测通过。

### 运行边界

Local 直连、独立 EE 和 Lite Appliance 均使用 pipeline-check-v1。独立 EE 通过标准输入收包，Lite 由引擎经本地套接字转交 EE。升级时同步更新三端代码与 automation 下的 probe.yml、events.py、versions.json。协议对比文件摘要，仅接受模拟请求与白名单操作。摘要用于检查版本一致性，不能证明发行身份。缺少匹配的执行端时检查失败，禁止回退宿主机。调试状态不会回填安装批次。模拟 AAP 使用项目自己的 mock_workflows 表，教学目标引用已复算的计划，不更新安装预算与审批。运行中断后保留最后一份已写入快照。只允许针对指定模拟故障创建续检副本。

浏览器回放文件只从隔离测试中产生，内嵌教学记录，不保存令牌或真实访问地址。可切换记录、角色视图、阶段、参数及快照。写入及重试入口在回放模式中不发起请求。

公有云模板中 ccm_enabled 是注释示例，worker_instance_type 的覆盖顺序见 playbooks/12-capa-machinedeployment.yml。表单展示 Portal 选定值，不推断现场默认值。上游若新增输入，需重新核对变量及约束后扩展白名单。

### 单集群维护

工程师在运行记录选取本人隔离检查，在 state.yml 查看 R0–R6，再到单集群维护选择来源快照。可调整 worker_target（1–9）和 ccm 开关，保存为独立副本。检查需要通过的 R6。platform-health 只读，platform-worker-client 的 worker_client_action 支持 inspect、create、renew、rotate，platform-regression 的 regression_mode 支持 inspect、live、recover。即使选择 live，也只用固定 Local 探针检查输入，不执行上游变更。复核员只读，安装批次和原快照保留。历史列表最多显示最近 24 条。

### 独立运行兼容性

alibaba-openshift 可按[上游原生指南](https://github.com/SammZhu/alibaba-openshift/blob/187170a3142721c47e6c1a3d5d39e0377871f6b6/docs/NATIVE.md)直接执行安装与维护。操作机上的 aliyun oss 需支持 --profile，并使用 aliyun_profile 指定的身份。远端实例角色及 Apsara 客户端仍独立选择凭据。独立终端不设置 AEVP_LEASE_BINDING 或 aevp_read_lease，不选 offline-lease 标签。已绑定作业缺失授权时应停止，禁止回退到操作员凭据。不要把隔离测试选项写入安装参数。

在 Portal 根目录执行兼容性检查。projects_root 指向包含干净的 alibaba-openshift 检出的绝对目录，使用组合锁指定的提交。仅检查 00、02、10 阶段的语法、默认任务选择和两个平台的凭据入口，不执行云操作。

```sh
ansible-playbook -i localhost, verify-independent.yml -e "projects_root=$PWD/.ansible/projects"
```
