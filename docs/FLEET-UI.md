# Lite 多云门户与浏览器验收

> 新版 Lite 计划停机或重启前，工程师须在备份页为两个租户开启维护，待任务和预留清零。恢复后核验再退出维护。旧版仅执行原空闲检查。 参见[断点恢复与同机升级回退演练](LITE-RECOVERY.md)。


## 用户入口

进入对应实例的回环地址，在私有终端获取该实例令牌。标准交付使用 8765。下文独立版使用 38765，旧实例的令牌不通用。在 Node 以创建实例的普通用户读取工程师令牌，仅粘贴到对应本机页面。复核员和观察员分别使用 reviewer、viewer。

```sh
: "${TRIAL_ID:?请填写创建时记录的 12 位试验编号}"
podman exec "aevp-n-$TRIAL_ID-portal" python -c 'import json; print(json.load(open("artifacts/web/sessions.json"))["north"]["engineer"])'
```

1. 登录后显示共享 Hub 的六个样例，四个可用，两个符合模拟决策。按云、集群集、环境、业务线切换。「分组管理」由工程师填写组名并逐行点击「保存分组」，再点「按我的分组查看」。分组按租户保存，清空后保存即可移除。更新冲突时先刷新。切换 Hub 或筛选会重选符合条件的候选。ACM 快照解释离线、过期和策略限制。集群注册中的只读身份单独展示。
2. 首次由复核员在「安装评估」签发 public-lab/lab 和 apsara-lab/lab 演练授权，月预算设为 80000 元。已完成验收的实例直接到执行中心查看，勿重复签发。
3. 工程师在拓扑选择两个候选，点击「配置安装计划」，采集模拟库存。共享 Hub 与网络模式相互独立，默认隔离网络。点击「配置集群」，分别选择 4.20.50 和 Local，检查区域、网络、Worker 和 CSI。复算全部目标，核对费用后冻结送审。
4. 复核员在「安装向导」批准部署演练。工程师重新登录，从侧栏进入「安装向导」，确认范围后启动离线部署。「执行中心」查看两个目标各六步，任务日志进入执行队列。「验收报告」下载签名回执。NOT_TESTED 表示没有现场验证。
5. 「应用交付」沿用 storefront 双侧配置提案与复核，「作业与发布」查看发布演练。工程师将副本从 2 调为 4 并提案，复核员批准，工程师分别触发两域演练。在发布页刷新，核对 Git 版本与成功状态。回到应用交付提议回退，再次审批并在两域发布，核对各恢复 2 副本。平台管理保留介质、初始化、备份和集成操作。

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
