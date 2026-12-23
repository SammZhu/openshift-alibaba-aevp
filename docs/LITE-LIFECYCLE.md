# Lite 开机恢复和单版本故障演练

> 新版 Lite 计划停机或重启前，工程师须在备份页为两个租户开启维护，待任务和预留清零。恢复后核验再退出维护。旧版仅执行原空闲检查。 参见[断点恢复与同机升级回退演练](LITE-RECOVERY.md)。


适用于同一台 RHEL 9 AMD64 兼作准备机和运行机的 RH Demo。用户级服务只管理已经存在的 Rootless Pod，开机无需 Ansible。普通四文件包仍按[随包指南](../lite/README.md)启动。下列可选操作需要源码、Ansible 和有效的 systemd 用户会话。旧交付包不能通过注册服务获得新镜像的信号处理。不要覆盖原包或在原实例上注入故障。

## 准备隔离实例

按[现场验收单](RH-DEMO-70G.md#4-现场验收单)检查可用容量及维护窗口。原 Portal 留在 8765。另需空闲的回环端口 18765，验证期间不要并行运行 verify-lite.yml。使用独立、干净的 AEVP 检出，按[准备机和 CI](LITE.md#准备机和-ci)准备虚拟环境、三个仓库和 PROJECTS_ROOT，预置锁定的 PostgreSQL 镜像及 .ansible/o-media/amd64/aliyun-cli-linux-3.3.15-amd64.tgz。构建阶段仍需可用的软件源或缓存。只运行下列试验构建，不导出或覆盖普通标签。全程在仓库根以同一非 root 账号操作，任一步失败即停止。

```sh
: "${PROJECTS_ROOT:?请设置三仓父目录绝对路径}"
ansible-playbook -i localhost, lite-build.yml -e "projects_root=$PROJECTS_ROOT" -e lite_trial=true
TRIAL_ID="$(openssl rand -hex 6)"
INSTANCE="aevp-n-$TRIAL_ID"
ansible-playbook -i localhost, lite-trial.yml -e trial_id="$TRIAL_ID" -e expected_arch=amd64 -e trial_action=create
ansible-playbook -i localhost, lite-trial.yml -e trial_id="$TRIAL_ID" -e expected_arch=amd64 -e trial_action=probe
POD_ID="$(cat ".ansible/$INSTANCE/id")"
podman pod inspect --format '{{.Id}} {{.Name}}' "$INSTANCE"
```

记录 TRIAL_ID，核对完整 Pod ID 与创建记录相同。保留 .ansible 下的实例目录，后续会绑定同一安装和任务。create 仅用于新实例，probe 只验空缓存。试验容器使用独立的三个 -trial 标签和七个独立挂载。18765 是测试 API 的宿主端口，浏览器沿用原 Portal 的 8765 回环地址。

## 注册与核验

先确认账户级 linger 获得授权。未启用时安装动作需要 sudo 非交互执行 loginctl enable-linger，作用于此账号的全部用户服务。安装前检查同名服务、覆盖配置和四个容器归属。只对本次确认的实例执行。管理已有普通实例时单独设置 INSTANCE 为 aevp-lite，并从独立部署记录取得 POD_ID，核对后仅执行本节。不要将普通实例变量带入演练。

```sh
ansible-playbook -i localhost, lite-service.yml -e lite_name="$INSTANCE" -e lite_id="$POD_ID" -e lite_action=install -e enable_linger=true
ansible-playbook -i localhost, lite-service.yml -e lite_name="$INSTANCE" -e lite_id="$POD_ID" -e lite_action=check
systemctl --user is-enabled "$INSTANCE.service"
systemctl --user is-active "$INSTANCE.service"
loginctl show-user "$(id -un)" -p Linger
```

重复安装应无变更。服务为 oneshot，开机拉起原 Pod，检查两个租户 API、数据库、引擎和工作目录。active 不能证明后续一直健康。容器异常退出后先排查，服务不持续拉起崩溃的进程。维护前暂停提交，检查两个租户队列与预留，备份数据库和工作目录并核对备份。不在本流程内重启整机。若另获授权，记录启动标识，重启后核对新标识、服务日志中首次登录前的启动记录、原 Pod、数据库标识和租户任务。SSH 转发和登录令牌需重新建立。

## 缓存与模拟

在 SEED 指向的可信绝对目录下，预置 4.20.50/amd64/openshift-client-linux-4.20.50.tar.gz 和同目录 openshift-install-linux-4.20.50.tar.gz。只准备该版本，第二次不指定来源。确认两个归档均命中，工具导入自动再执行一次并要求无变更。

```sh
: "${SEED:?请设置离线介质根目录}"
ansible-playbook -i localhost, ocp-media.yml -e tool_arch=amd64 -e ocp=4.20.50 -e fetch_tools=false -e "media_seed=$SEED"
ansible-playbook -i localhost, ocp-media.yml -e tool_arch=amd64 -e ocp=4.20.50 -e fetch_tools=false
ansible-playbook -i localhost, lite-trial.yml -e trial_id="$TRIAL_ID" -e expected_arch=amd64 -e ocp=4.20.50 -e trial_action=cache
ansible-playbook -i localhost, lite-trial.yml -e trial_id="$TRIAL_ID" -e expected_arch=amd64 -e ocp=4.20.50 -e trial_action=run
```

run 仅执行一次。验证工作目录异常与审批修复、合成库存、计划冻结、独立审批和确认，暂移 oc 应拒绝调度且不占用预留。恢复工具后 Local 完成六阶段。全程使用模拟数据，不接云、不创建集群。

## 故障注入与重启

仅在上述独立试验完成后继续。interrupt 会提交第二个计划，在 Running 时强制停止测试 EE，验证失败、预留释放和重试拒绝，恢复同一 EE 后再次确认并重试。若中途异常，保留实例和现场，先核对容器及任务状态，禁止直接重复提交。

```sh
ansible-playbook -i localhost, lite-trial.yml -e trial_id="$TRIAL_ID" -e expected_arch=amd64 -e ocp=4.20.50 -e trial_action=interrupt
ansible-playbook -i localhost, lite-service.yml -e lite_name="$INSTANCE" -e lite_id="$POD_ID" -e lite_action=restart
ansible-playbook -i localhost, lite-trial.yml -e trial_id="$TRIAL_ID" -e expected_arch=amd64 -e ocp=4.20.50 -e trial_action=restart
```

只有 lite_action=restart 会重启服务。先检查双租户空闲，依序停止 Portal、Engine、EE、PG16，再停基础容器。退出码非零或 OOM 判失败，核对日志再处理。trial_action=restart 更新主机摘要并验证缓存、两个成功任务、三份回执和零活动预留。结果应保持 Simulation 和 NOT_TESTED。未覆盖 OCP Payload、安装集群、换机还原或带任务的整机断电。

日常维护使用 lite-service.yml 的同一实例参数，将 lite_action 按需设为 stop、start 或 check。disable 只禁止后续自启，保留服务文件、当前进程、linger 和数据。停用后仍需单独处理已加载服务。不要混用整 Pod 删除命令、清卷或替换同名 Pod。
