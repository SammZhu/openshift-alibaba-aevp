# Lite 多云门户与浏览器验收

## 用户入口

进入对应实例的回环地址，在私有终端获取该实例令牌。标准交付使用 8765。下文独立版使用 28765，旧实例的令牌不通用。在 Node 以创建实例的普通用户读取工程师令牌，仅粘贴到对应本机页面。复核员和观察员分别使用 reviewer、viewer。

```sh
: "${TRIAL_ID:?请填写创建时记录的 12 位试验编号}"
podman exec "aevp-n-$TRIAL_ID-portal" python -c 'import json; print(json.load(open("artifacts/web/sessions.json"))["north"]["engineer"])'
```

1. 登录后显示共享 Hub 的六个样例，四个可用，两个符合模拟决策。按云、集群集、环境、业务线切换。「分组管理」填写组名后按 Tab，再点「按我的分组查看」。分组在退出或重载后清空。切换 Hub 或筛选会重选符合条件的候选。ACM 快照解释离线、过期和策略限制。集群注册中的只读身份单独展示。
2. 首次由复核员在「安装评估」签发 public-lab/lab 和 apsara-lab/lab 演练授权，月预算设为 80000 元。已完成验收的实例直接到执行中心查看，勿重复签发。
3. 工程师在拓扑选择两个候选，点击「配置安装计划」，采集模拟库存。共享 Hub 与网络模式相互独立，默认隔离网络。点击「配置集群」，分别选择 4.20.50 和 Local，检查区域、网络、Worker 和 CSI。复算全部目标，核对费用后冻结送审。
4. 复核员在「安装向导」批准部署演练。工程师重新登录，从侧栏进入「安装向导」，确认范围后启动离线部署。「执行中心」查看两个目标各六步，任务日志进入执行队列。「验收报告」下载签名回执。NOT_TESTED 表示没有现场验证。
5. 「应用交付」沿用 storefront 双侧配置提案与复核，「作业与发布」查看发布演练。此次浏览器验收只检查这两个入口，未实际下发应用。平台管理保留介质、初始化、备份和集成操作。

## 独立部署

仅用于 RHEL 9 AMD64 同机准备的 RH Demo。按[生命周期指南](LITE-LIFECYCLE.md)准备源码、三仓、CLI、数据库镜像与离线工具。使用独立干净检出 ~/aevp-p0-lab/ui，确认 28765 空闲且无其他 -ui 试验。不要执行普通试验的故障注入或服务注册，用户服务的探针使用 8765。以下在 Node 检出根执行，逐步核对结果。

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

保持 SSH 回环隧道。按[双跳操作](RH-DEMO-70G.md)配置转发，将转发两端的 8765 同时改为 28765。浏览器打开 http://127.0.0.1:28765/ 。不得使用公开路由。临时实例不保证整机重启后自动恢复。

## Chrome 验收

在 Mac 检出根激活含 Ansible、Playwright 的环境并安装 Chrome。以下入口要求已核验并可免交互直达工作节点的 SSH 别名 UI_NODE，使用同一 Node 用户。仅有跳板机密码时先配置经过核验的工作节点连接。本轮使用临时双跳会话直接向同一浏览器测试传入会话数据。不要保存令牌或打开命令跟踪。

```sh
: "${UI_NODE:?工作节点 SSH 别名}" "${TRIAL_ID:?工作节点试验编号}"
ansible-playbook -i localhost, verify-fleet.yml -e ui_node="$UI_NODE" -e trial_id="$TRIAL_ID" -e ui_action=simulate -e confirm_trial="$TRIAL_ID"
ansible-playbook -i localhost, verify-fleet.yml -e ui_node="$UI_NODE" -e trial_id="$TRIAL_ID" -e ui_action=recheck
```

simulate 仅限全新试验租户，生成一批双域模拟任务。recheck 只用观察员复核这批记录和零预留，可重复执行。保留原实例及其卷，不清理已有镜像或数据库。
