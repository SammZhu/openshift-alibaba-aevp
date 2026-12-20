# 现场授权包、双云计量与故障演练

适用于源码版 Standalone 和 Operator 演练。先按[项目控制台](OPERATIONS.md#项目控制台)准备虚拟环境、Chrome 和隔离 PostgreSQL，所有命令从仓库根目录执行。真实安装仍被禁用。默认使用管理员指定的现场网关。可选[原生采集、租约和交付冻结](PILOT.md)。公开 CI 用本机回环服务。

完成授权包复核后按[授权接入与归档](CLOSURE.md)操作。AAP 模板写入另需现场审批，未授权时仅运行离线回归。

## 先验证恢复路径

```sh
ansible-playbook -i localhost, verify-site-recovery.yml
ansible-playbook -i localhost, verify-deployment.yml -e "projects_root=$PROJECTS_ROOT"
ansible-playbook -i localhost, portal.yml -e portal_action=test
ansible-playbook -i localhost, portal.yml -e portal_action=test -e portal_runtime=Operator
```

第一条不依赖现场，测试长任务换租、失权、取消和失联。第二条已包含第一条，另需[三个锁定的上游仓库](SITE.md#先跑离线验证)，会按原始模板核对字段，并用本机 HTTPS 服务演练两域计量和签名。最后两条演练审批、分阶段启动、预算保留、数据库恢复和用量展示。Operator 需按[操作指南](OPERATIONS.md)预备控制面缓存。

## 独立复核授权包

按[受控草案](SITE.md#生成受控草案)生成新版 REVIEW_DIR。需要页面联调时改用[带审核索引的命令](DISPATCH.md#准备与启动)。按现场指南登记授权，将原签名回执、审核目录、各次签名事件原件放在受控目录。通过独立渠道取得项目、审批与执行三个公钥，不接受随包自签的信任根。用原项目控制台「核对范围、事件链和交付摘要」的 latestDigest 作为最新事件锚点，以防只提交历史前缀。审批之后发生撤销或故障时须重新读取。

在仓库外建立 FIELD_VARS 指向的 YAML 文件。以下为结构示意。用[现场交接](SITE.md#设置独立信任)取得的实际值替换全部占位符，摘要及标识用引号保留为字符串。event_chain 从首次授权开始，按顺序列出全部事件原件，最多 256 条。每次更换事件须同时更新 latest_digest。

```yaml
bundle_file: /srv/review/receipt.json
trust_file: /srv/trust/portal.pem
expected_frozen: "<冻结摘要，64位>"
expected_execution: "<作业ID，24位>"
expected_attempt: 1
target_name: new-public
review_dir: /srv/review/new-public-xxxx
expected_config: "<配置摘要，64位>"
approval_trust: /srv/trust/approval.pem
runner_trust: /srv/trust/runner.pem
event_chain:
  - /srv/review/auth.json
latest_digest: "<已登记的最新事件摘要，64位>"
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=verify
```

成功返回目标索引、云域、字段数、事件序号、已完成阶段、授权截止时间、live=false 和 NOT_TESTED。过期、撤销、错签、跳步、关联作业不符、Inventory 或变量漂移应拒绝。独立复核只确认提交的授权包及时间窗口，无法替代原服务对最新撤权、冻结期限、预算和凭据的检查。旧版草案不可用于新版启动。已登记记录仍可按原事件链对账。后续按[现场复算与恢复](CONTINUITY.md)更新报价、预留及授权。

## 只读采集与签名

下列网关方式需提供符合下述接口的 HTTPS 网关和专用只读令牌。未部署网关时可选[原生只读采集](PILOT.md#原生只读采集)、[手工观测与双签释放](DISPATCH.md#用量和双签释放)或上面的离线测试。只有获准访问该网关的执行方可以运行采集。将以下字段追加到同一受控变量文件。令牌、执行私钥仅放在当前用户拥有的 0600 文件内，禁止写入变量值、命令行或 Git。每次使用新的输出路径。首次不填 previous_usage，后续填写上次完整签名用量包的绝对路径。

```yaml
usage_gateway: https://usage.example.net
gateway_ca: /srv/trust/usage-ca.pem
gateway_token_file: /srv/secure/usage.token
site_key: /srv/secure/runner.key
observation_output: /srv/review/observed-01.json
usage_output: /srv/review/signed-01.json
```

```sh
ansible-playbook -i localhost, site-field.yml -e "@$FIELD_VARS" -e field_action=collect
```

这条命令重新核验回执、目录和最新事件，分页读取资源与费用，写出规范化观测，再由执行密钥签署。撤销后仍允许以独立只读身份采集对账证据，不能由此启动安装。原 engineer 在「实机安装 → 导入签名用量」上传 usage_output，核对 UTC 账期、资源数、页数、费用和保留金额。采集和签名不写 Portal 数据库，不触发释放。账单为当前自然月已计金额，与 720 小时预算估计分开展示。原始凭证与逐页响应由现场归档，包内只存汇总及有序页面摘要的 SHA-256。

### 网关接口

这是本项目定义的现场适配协议，需由客户侧接入云资源清单和计费服务。未声明兼容特定 Apsara 版本或原厂计费 API。网关须按云账号、组织、资源集及资源归属标签独立执行只读鉴权。支持下述四类资源的现场清单，其他类型须显式报错。

- GET `/v1/{public|apsara}/resources` 和 `/v1/{public|apsara}/charges`，使用 Bearer，在受信 CA 下校验主机名，不跟随重定向。查询包含 selector 中的所有字段、UTC cycle（YYYY-MM）、cursor（首请求为空）以及首响应后固定的 snapshot。
- selector 包含 subject（目标索引）、account（项目）、region、cluster、domain、owner（现场账号）。Apsara 另含 organization、group。各页必须原样返回 selector，以及 cycle、currency=CNY、snapshot、captured（UTC 秒）、complete=true、total、items、next（末页为 null）。完整性指同一快照包含全部分页。每类最多 64 页、50000 条。观测须在最新事件后且不足 900 秒。
- 每行必须包含 subject、owner、id。资源行另有 kind。ecs 需 cpu、memoryGiB 和 role（master、worker、mirror、jump），worker 另需 zone。disk 需 sizeGiB。loadbalancer 和 snapshot 按个数统计。每个资源必须有且只有一条同 ID 的汇总费用，零费用也要显式列出。公有云 amountCNY 为两位小数字符串，Apsara amountFen 为非负整数分。离场资源、退款、未出账或不支持的项目须另行对账，网关不可把缺失费用补成零。

首次授权后的标签发现、真实 AAP 安装图核对、观察接管和验收回传按[接入与验收](ACCESS.md)操作。

## 失联与恢复

| 现象 | 系统行为 | 现场动作 |
| --- | --- | --- |
| 租约剩余不超过 30 秒 | 同一授权、版本、槽位和阶段下重新签发并回收旧租约。Local 原子替换临时文件，AAP 下次请求读取新令牌 | 现场插件需重新读取租约文件。失权后停止使用旧身份，核查远端遗留任务 |
| 调度响应丢失 | 只查当前模板的工作流。仅当单页完整、意图、配置、阶段、模板、Inventory 唯一匹配时接续 | 无匹配、多匹配或分页时保留预算并人工对账，禁止再次启动 |
| 手动中止 | 排队任务直接停止。运行中写入停止请求。AAP 按已核验的作业编号发送一次取消，再查终态 | 取消已受理不等于已停止。现场撤权后不得继续用旧令牌取消，改由有权管理员确认 |
| 进程退出、撤权或计量不全 | 未知作业保留额度，拒绝把不完整费用记为零 | 核实作业和资源，按[恢复步骤](DISPATCH.md#中止与对账)完成签名对账、必要的清零双签和重新授权 |

联调的两个专用入口为 [public](../ansible/playbooks/aevp-public.yml) 和 [apsara](../ansible/playbooks/aevp-apsara.yml)。仅执行参数断言，库存设置 aevp_domain，工作流仅传 aevp_intent、aevp_stage（0–5）与 aevp_config。需要预先配置受限启动权限、独立审批、固定项目提交、凭据、执行环境与实例组。生产模板的[只读发现](READINESS.md)仍拒绝任何启动提示。可在隔离组织使用[专用初始化入口](PILOT.md#AAP-专用工作流)创建验证模板。
