# Lite 同机恢复演练

仅适用 RH Demo AMD64、单 Portal、同一 Rootless Podman 用户和同一 PG16 镜像。保持离线。不要对既有实例、生产数据或已注册自启的服务注入故障。保留原 Pod、源码、镜像、私有工作目录和卷。预留四卷归档和两个完整副本空间。禁止并发操作、手动停容器或在备份期间解除维护。强制关机、宿主机丢失、异地恢复及跨 PG 大版本升级均不在范围内。

## 建立源实例

按[九步向导](FLEET-UI.md)准备 PROJECTS_ROOT、SEED、PG16、Chrome、SSH 和端口转发。节点源码放在 ~/aevp-p0-lab/recovery，在此目录运行。将三个不同的全新 12 位小写十六进制 ID 分别设为 SOURCE、NEXT、BACK，跨终端沿用。端口按实例一对一转发到本机回环同端口。

```sh
ansible-playbook -i localhost, lite-build.yml -e "projects_root=$PROJECTS_ROOT" -e lite_trial=true -e lite_ui=true -e recovery_trial=true
ansible-playbook -i localhost, ocp-media.yml -e tool_arch=amd64 -e ocp=4.20.50 -e fetch_tools=false -e "media_seed=$SEED"
for action in create probe cache; do
  ansible-playbook -i localhost, lite-trial.yml -e recovery_trial=true -e lite_ui=true -e trial_id="$SOURCE" -e expected_arch=amd64 -e ocp=4.20.50 -e trial_action="$action" || break
done
ansible-playbook -i localhost, lite-fault.yml -e trial_id="$SOURCE" -e confirm_fault="$SOURCE"
```

最后一条等待首次安装中间阶段。同步在工作站仓库执行下列浏览器测试。先设 TRIAL_ID=$SOURCE、PORT=48765、ACTION=recover。通过后依次改 ACTION 为 delivery 和 maintenance-on 各执行一次。SSH 别名、指纹沿用九步指南，独立配置可追加 -e ui_ssh_config=绝对路径。

```sh
ansible-playbook -i localhost, verify-fleet.yml -e ui_bastion="$UI_BASTION" -e ui_node="$UI_NODE" -e ui_fingerprint="$UI_FINGERPRINT" -e recovery_port="$PORT" -e trial_id="$TRIAL_ID" -e ui_action="$ACTION" -e confirm_trial="$TRIAL_ID"
```

在执行中心核对两目标各六阶段。中断后先核对计划、授权和预留，再显式重试。仅跳过已提交的阶段，未确认的外部副作用须人工对账。应用模拟扩容后回退到两个副本。结果保持 NOT_TESTED。

## 冷备与升级验证

工程师在备份页分别为 north、south 开启维护。新任务被拒，已有任务须完成或取消。待队列、介质校验和同步、现场任务及容量预留清零后执行。旧版无维护字段时仅有旧检查，不用于本演练。

```sh
ansible-playbook -i localhost, lite-snapshot.yml -e source_trial="$SOURCE" -e operation=backup
```

源端按依赖停机，导出 database、portal-data、tools、releases 后尝试恢复服务。确认源健康。将输出摘要独立保存为 DIGEST。私有 .ansible/aevp-n-开头的冷备目录包含敏感数据，限制访问并加密保管，摘要不等于签名。仅导入可信本机备份。更新候选源码并保留 .ansible，重跑上方 lite-build.yml 构建候选镜像。禁止覆盖源卷。

```sh
ansible-playbook -i localhost, lite-trial.yml -e recovery_trial=true -e lite_ui=true -e trial_id="$NEXT" -e expected_arch=amd64 -e trial_action=create -e restore_empty=true -e recovery_port=48766
ansible-playbook -i localhost, lite-snapshot.yml -e operation=restore -e source_trial="$SOURCE" -e target_trial="$NEXT" -e approved_digest="$DIGEST"
```

工作站使用 TRIAL_ID=$NEXT、PORT=48766、ACTION=recheck 重跑浏览器命令。检查分组、安装结果、回执、四条应用作业和预留。通过后仅在选定副本运行 maintenance-off，刷新会话。不要并行写入两个副本。

## 旧镜像回退验证

在独立副本还原升级前时间点。升级后新增数据不会自动合并。故障时保留失败副本排查，禁止清除 restore-once 标记后重复导入。

```sh
ansible-playbook -i localhost, lite-trial.yml -e recovery_trial=true -e lite_ui=true -e trial_id="$BACK" -e expected_arch=amd64 -e trial_action=create -e restore_empty=true -e recovery_port=48767 -e source_trial="$SOURCE"
ansible-playbook -i localhost, lite-snapshot.yml -e operation=restore -e source_trial="$SOURCE" -e target_trial="$BACK" -e approved_digest="$DIGEST"
```

工作站使用 TRIAL_ID=$BACK、PORT=48767、ACTION=recheck。仅验证旧镜像能读回数据，保持维护，未自动切换业务流量。
