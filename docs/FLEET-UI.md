# Lite 多云门户与浏览器验收

> 新版 Lite 计划停机或重启前，工程师须在备份页为两个租户开启维护，待任务和预留清零。恢复后核验再退出维护。旧版仅执行原空闲检查。 参见[断点恢复与同机升级回退演练](LITE-RECOVERY.md)。


## 用户入口

进入对应实例的回环地址，在私有终端获取该实例令牌。标准交付使用 8765。下文独立版使用 38765，旧实例的令牌不通用。在 Node 以创建实例的普通用户读取工程师令牌，仅粘贴到对应本机页面。复核员和观察员分别使用 reviewer、viewer。

```sh
: "${TRIAL_ID:?请填写创建时记录的 12 位试验编号}"
podman exec "aevp-n-$TRIAL_ID-portal" python -c 'import json; print(json.load(open("artifacts/web/sessions.json"))["north"]["engineer"])'
```

1. 登录后显示共享 Hub 的六个样例，四个可用，两个符合模拟决策。按云、集群集、环境、业务线切换。「分组与交付范围」中，工程师可在「分组总览」点击「＋ 新建分组」，输入名称、预览并保存空组。卡片支持管理成员、重命名和删除。移出最后一个成员后保留空组，仅空组可删除。也可进入「批量管理」，勾选成员，选择目标组或输入新组名，点击「预览变更 →」「确认并保存」，再点「按我的分组查看」。选择未分组可移除关联。更新冲突时先刷新。切换 Hub 或筛选会重选符合条件的候选。ACM 快照解释离线、过期和策略限制。集群注册中的只读身份单独展示。
2. 首次由复核员在「授权与预算」签发 public-lab/lab 和 apsara-lab/lab 演练授权，月预算设为 80000 元。已完成验收的实例直接到部署执行查看，勿重复签发。
3. 工程师在拓扑只勾选一个候选，点击「配置单集群」，采集模拟库存。共享 Hub 与网络模式相互独立，默认隔离网络。点击「配置集群」，分别选择 4.20.50 和 Local，检查区域、网络、Worker 和 CSI。复算当前集群，核对费用后冻结送审。
4. 复核员在「待我审批」核对单集群冻结摘要并批准部署演练。已配置信任材料时，可在「授权与预算 → 现场授权与双签验收」核对签名记录。工程师重新登录，从侧栏进入「安装向导」，确认范围后启动离线部署。「部署执行」查看本集群六步。另一个集群独立重复第 3、4 步，任务日志进入执行队列。「工程验收」下载签名回执。NOT_TESTED 表示没有现场验证。
5. 工程师进入「应用交付 → storefront · 副本管理」，勾选一个或两个目标，分别调整拟议副本，点「预览 Git Diff」再「生成配置提案」。复核员检查实际 Git 差异并批准或驳回。变更后刷新。单目标恢复从「版本恢复」选择目标及上一版，重新送审。双目标可同时填写原副本数。

   默认手动。启用自动同步后，合并时更新在线目标模拟值，并在独立 Lite Local 下尝试入队。到「作业与发布」单独核对提交及结果。失联重连、手动纠正和自愈只改变模拟值，未发布时需另行触发作业。按目标练习扩容漂移、自愈、镜像异常、失联和恢复。重置不撤销 Git 提交。无现场控制器。

九步依次为选择环境、选择版本、集群资源、网络与存储、环境评估、安装介质、冻结与审批、执行安装、验收报告。第二至第四步使用目标标签逐个核对，介质核对后复算。冻结后按角色切换到安装向导继续审批，完成后点击验收报告。

## 独立部署

仅用于 RHEL 9 AMD64 同机准备的 RH Demo。按[生命周期指南](LITE-LIFECYCLE.md)准备源码、三仓、CLI、数据库镜像与离线工具。使用独立干净检出 ~/aevp-p0-lab/ui9，确认 38765 空闲且无其他 -ui9 试验。禁止在此执行普通试验的故障注入。以下在 Node 检出根执行，逐步核对结果。

```sh
: "${PROJECTS_ROOT:?三仓父目录}" "${SEED:?工具缓存目录}"
TRIAL_ID="$(openssl rand -hex 6)"
echo "$TRIAL_ID"
ansible-playbook -i localhost, lite-build.yml -e "projects_root=$PROJECTS_ROOT" -e lite_trial=true -e lite_ui=true
ansible-playbook -i localhost, ocp-media.yml -e tool_arch=amd64 -e ocp=4.20.50 -e fetch_tools=false -e "media_seed=$SEED"
for act in create probe cache; do
  ansible-playbook -i localhost, lite-trial.yml -e lite_ui=true -e trial_id="$TRIAL_ID" -e expected_arch=amd64 -e ocp=4.20.50 -e trial_action="$act" || break
done
```

保持 SSH 回环隧道。按[双跳操作](RH-DEMO-70G.md)配置转发，将转发两端的 8765 同时改为 38765。浏览器打开 http://127.0.0.1:38765/ 。不得使用公开路由。SSH 转发在重新连接后另建。

## 自启与服务检查

仅在 Node 同一账号获准启用 linger 后执行，先核对完整 ID 与创建记录一致。仅用户服务随系统启动，首次注册时可能需要 sudo。安装不会重建 Pod。日常按生命周期指南检查双租户空闲后用 restart 验证服务恢复，整机重启另行授权。

```sh
INSTANCE="aevp-n-$TRIAL_ID"
POD_ID="$(cat ".ansible/$INSTANCE/id")"
podman pod inspect --format '{{.Id}} {{.Name}}' "$INSTANCE"
ansible-playbook -i localhost, lite-service.yml -e lite_name="$INSTANCE" -e lite_id="$POD_ID" -e enable_linger=true -e lite_action=install
systemctl --user is-enabled "$INSTANCE.service"
systemctl --user is-active "$INSTANCE.service"
loginctl show-user "$(id -un)" -p Linger
```

## Chrome 验收

在 Mac 检出根激活含 Ansible、Playwright 的环境并安装 Chrome。按[操作指南](OPERATIONS.md)设置 PostgreSQL 16 的 AEVP_PG_BIN。先在临时数据库做完整模拟，不占用 Node 端口。第一条依次执行九步向导、应用发布与回退、观察员复核。第二条独立覆盖常规 Portal、权限、备份恢复和异常场景。CI 同时运行两条。临时环境使用目录模拟，Node 额外检查实际缓存。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=test -e fleet_test=true
ansible-playbook -i localhost, portal.yml -e portal_action=test
```

### 已有实例只读复核

先确认 Mac 的 38765 隧道指向同一 Node。使用已核验的 SSH 别名 UI_BASTION 和可免交互访问的跳板会话，UI_NODE 为跳板机上的工作节点名。UI_FINGERPRINT 必须来自独立核验的工作节点 ED25519 指纹。可选 ui_ssh_config 指向本机私有 SSH 配置。仅传递观察员令牌，不保存令牌或打开命令跟踪。

```sh
: "${UI_BASTION:?跳板别名}" "${UI_NODE:?节点名}" "${UI_FINGERPRINT:?已核验的节点指纹}" "${TRIAL_ID:?试验编号}"
ansible-playbook -i localhost, verify-fleet.yml -e ui_bastion="$UI_BASTION" -e ui_node="$UI_NODE" -e ui_fingerprint="$UI_FINGERPRINT" -e trial_id="$TRIAL_ID" -e ui_action=recheck
```

### 全新试验专用

以下三条仅用于空白实例和可直达工作节点的 SSH 别名 UI_NODE。已有数据时只运行 recheck。

```sh
: "${UI_NODE:?工作节点 SSH 别名}" "${TRIAL_ID:?工作节点试验编号}"
ansible-playbook -i localhost, verify-fleet.yml -e ui_node="$UI_NODE" -e trial_id="$TRIAL_ID" -e ui_action=simulate -e confirm_trial="$TRIAL_ID"
ansible-playbook -i localhost, verify-fleet.yml -e ui_node="$UI_NODE" -e trial_id="$TRIAL_ID" -e ui_action=delivery -e confirm_trial="$TRIAL_ID"
ansible-playbook -i localhost, verify-fleet.yml -e ui_node="$UI_NODE" -e trial_id="$TRIAL_ID" -e ui_action=recheck
```

simulate 仅限全新试验租户，生成一批双域模拟任务。delivery 仅限没有历史发布和未决提案的演练仓库，执行双域发布与回退。recheck 只用观察员复核这批记录和零预留，可重复执行。保留原实例及其卷，不清理已有镜像或数据库。

### ACM 快照评审（离线）

从「ACM 快照」查看当前 Hub 模式下的全部集群。顶部按集群汇总，表格按候选、排除、仅展示排列。点击「排除」筛选，再展开 apsara-dev 的评审意见，对照 Hub 采集与 Search 观测时间。过期数据下的可用性标为未确认。点击「全部」恢复列表。筛选仅改变本页展示，不修改拓扑目标、Placement 或交付授权。

### 六维对比

在「ACM 快照」选择当前集群和对比集群，或点击下表的集群名。蓝色圆点实线对应当前集群，橙色方点虚线对应对比集群。矩阵首列同步高亮。点选维度查看检查说明，选择「不对比」可单独阅读。矩阵筛选只隐藏表格行。

外圈表示该项检查通过，内圈表示未通过，无证据时留空。可用性取有效观测下的可用状态，策略取 baseline，交付就绪度在此仅检查绑定与 storefront 决策，数据可信度取身份及观测时效。缺少容量与安全审计证据时不推算分值。所有评审意见沿用原候选规则，雷达图不授予执行权限。

## 应用交付（Standalone 离线）

从工程交付中心进入「应用交付」。点击 storefront 版本后选择「副本与发布」进入该目标的副本视图，或从矩阵点「storefront · 副本管理」。版本和副本分别保存，返回交付矩阵可查看批次。各项目使用测试环境和本地 delivery-v2 Git，记录配置来源但不访问远端。注册 catalog 时勾选目标与同集群依赖，点击版本可编辑应用级仓库及分支。请勿填凭据。

1. 工程师在 inventory 专有云格模拟镜像故障。进入批量发布，全选可发布目标，填写不同的三段版本号，模拟构建并送审。
2. 复核员刷新批次并核对目标、版本和来源，批准或驳回。工程师刷新，逐阶段推进。依赖阻塞时其他分支可以继续。在批次点击失败目标恢复镜像，重试至通过。手动策略需在详情同步。
3. 在交付验收点单目标回退，重新复核并推进。导出 JSON 核对项目、版本、批次、依赖与 NOT_TESTED。报告未签名。观察员只读，maintainer 仅操作本项目 storefront/public-lab，不能注册或批准。
4. 提案和动作均校验状态版本。一次仅允许一个未结束批次。最多保留最近 30 个批次和 100 条操作摘要。此仓库不在原数据库备份范围内。

PipelineRun 为模拟构建，ACM PlacementDecision 为固定候选，Direct 显式选择，Argo CD 同步与健康分列，Local 为离线状态模拟。无实际流水线、集群资源、ACM 合规或业务可用性证据。

### 交付验收与归档

在「应用交付 → 交付验收」选择本项目批次，点击时间线或「故障现场」，通过「版本差异」比较送审基线、计划和当时的模拟实际版本。健康与批次进度分别计算。「最终结果」返回所选批次最后记录。历史回放不执行发布。读取最近 256 次提交内可完整重建的批次，历史不足时不生成不完整归档。

工程师和复核员可导出所选批次 ZIP，不受回放位置影响。使用「导出签名交付包」，解压后按 README.txt 使用 OpenSSL 3 核对独立获取的项目公钥指纹、Ed25519 清单签名及六份文件摘要，再用 Chrome 打开 summary.html。页面内验证只覆盖内嵌数据。NOT_TESTED 仅作离线演练。「项目当前快照 JSON」仍导出整个项目当前快照。点击依赖受阻节点可追溯上游；耗时统计含人为等待。

## 离线交付验签

在工程验收，或应用交付的「交付验收」，点击「打开验签工具」或「下载离线工具」。独立核对项目指纹后拖入归档。工程包和应用包均签署六份文件的摘要清单。历史工程包只验证回执签名。详见[验签指南](../tools/VERIFY.md)。
