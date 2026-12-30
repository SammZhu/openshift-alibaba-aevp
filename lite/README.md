# AEVP Lite 快速启动

平台管理中心 → 介质与双域镜像。选择「正式库存与矩阵」查看原版本与介质页面。教学副本与正式库存分开，安装向导第 06 阶段同时显示两种结果。

> 新版 Lite 计划停机或重启前，工程师须在备份页为两个租户开启维护，待任务和预留清零。恢复后核验再退出维护。旧版仅执行原空闲检查。 参见[断点恢复与同机升级回退演练](../docs/LITE-RECOVERY.md)。


在专用的 Linux 测试机使用普通用户和 rootless Podman 5+。推荐 AMD64（x86-64-v3），也支持 ARM64。使用与主机架构相同、来自可信准备机的交付目录。避免与旧双容器实例共用账号、端口和卷。运行机无需安装 Ansible、Python、Node.js 或 Git。

多集群批次、后台审批和复用在源码工作区按 docs/MEDIA-BATCH.md 操作。源端载荷准备参见 docs/MEDIA-SYNC.md。Lite 包不分发 oc-mirror、发行载荷或工作 Job。未挂接签名索引时安装向导的镜像缺口待核实。

首次 RH Demo 联调若为 RHEL 9、8 vCPU、16 GB RAM、70 GiB 总盘，先由工作站按源码仓库 docs/RH-DEMO-70G.md 复算实际可用容量。空缓存首启先验四服务、登录、主机摘要和同 Pod 重启。需演练部署时再导入一套工具。远程访问用 SSH 转发工作站 127.0.0.1:8765 到运行机 127.0.0.1:8765，不开放公网端口。完整介质与云端规划、独立监控按 docs/PILOT-READINESS.md 执行。准备机按 docs/DEMO-REBUILD.md 复核同版交付包，导入前按 docs/REBUILD-EVIDENCE.md 验证独立来源签章。重建前重新验证数据库镜像可用并保存应保留的证据，新 Pod 不会恢复原数据库或密钥。交付目录不包含这些源码操作入口。运行机仍按下文启动。

## 加载

确认 8765 未占用，当前用户没有同名 Pod、卷、容器和需要保留的同名开发标签。先从独立可信渠道确认 SHA256SUMS，再在交付目录逐条执行。任一步骤失败即停止。数据库不随包分发，需经授权访问 registry.redhat.io 或事先在同一个 Podman 存储中缓存清单指定的数据库摘要。没有公开镜像回退。

```sh
sha256sum -c SHA256SUMS && podman load -i lite.tar
```

已有授权缓存时核实锁定摘要可用。需要联网且已获授权时在私有终端运行 `podman login registry.redhat.io`，按源码仓库 docs/RH-DEMO-70G.md 第三节核对平台和摘要。准备机已完成本地构建时无需导入，在仓库 lite 目录进行下一步。

## 启动

```sh
podman kube play aevp-lite.yaml
podman ps -a --pod
podman logs --tail 15 aevp-lite-portal
```

等待 Portal 完成租户迁移。使用 `curl --noproxy '*' -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/api/v1/workspace` 确认匿名工作区请求返回 401 后打开 http://127.0.0.1:8765/ 。仅限本机可信单用户，未启用 TLS 和外部路由。首次启动可能需要等待数据库。四个容器都应保持运行。仅在私有终端查看 north 工程师的一小时演练令牌，服务持续运行，到期或重启请重新读取。需要复核时将 engineer 换为 reviewer。不要将令牌写入日志或聊天。

```sh
podman exec aevp-lite-portal python -c 'import json; print(json.load(open("artifacts/web/sessions.json"))["north"]["engineer"])'
```

重建验收时在原机和空白机分别采集下列最小信息，进入「环境就绪」刷新并导出 aevp-lite-readiness/v2。报告含临时实例标记、租户代号与构建提交，受控交给验收端，不要随包分发。重启同一 Pod 不能代替空白机重建。

日常使用可在同一 Linux 主机上执行可选的最小信息采集，随后进入「环境就绪 → 刷新数据」。命令只提交 Linux 标识、架构、CPU 数、内存、rootless 标志和 Podman 版本。拒绝 rootful、架构不符、旧版本和额外字段。操作员提供的数据一小时后过期，不能授权现场操作。

```sh
podman info --format '{{.Host.OS}} {{.Host.Arch}} {{.Host.CPUs}} {{.Host.MemTotal}} {{.Host.Security.Rootless}} {{.Version.Version}}' | podman exec -i aevp-lite-portal python backend/appliance.py
```

核对数据库、工作目录、引擎、执行环境和三仓索引，导出就绪报告。在「快速开始」初始化 Lite。「安装评估」使用模拟授权和库存，在「安装向导」选择版本并按下节准备工具后演练 Local。无需 ACM、GitOps 或 AAP。仅执行离线检查，结果为 NOT_TESTED。禁止输入客户凭据或挂载云端工作目录。

## 导入已批准的目录

仅使用内置目录时跳过。运行机首次启动会创建 aevp-lite-releases 专用卷。Portal 和 EE 只读挂载。请勿复用其他卷。由管理员在交付目录放置 release-input，内含可读的 catalog.json 和经独立渠道核准的 trust.pem。不要放私钥或令牌。首次导入固定公钥，后续使用相同公钥和递增序号。以下命令限专用目录及专用卷，Z 调整输入副本的 SELinux 标签，U 调整专用卷的文件归属。

```sh
podman run --rm --pull=never --read-only --network=none --cap-drop=all \
  --security-opt=no-new-privileges --tmpfs=/tmp:rw,nosuid,nodev,mode=1777 \
  -v aevp-lite-releases:/opt/releases:U -v "$PWD/release-input:/media:ro,Z" \
  --entrypoint=ansible-playbook localhost/aevp-lite:ubi10-dev \
  -i localhost, releases.yml -e release_action=import -e release_home=/opt/releases \
  -e release_packet=/media/catalog.json -e release_trust=/media/trust.pem
```

刷新「介质与双域镜像 → 正式库存与矩阵」，检查已验签、序号、过期时间、目标架构与云环境。导入后重新复算和送审。已禁用或已退役的版本不可选择。若提示拒绝，核对时间、公钥及签名并联系签发方。不要删除卷。未使用外部目录时空卷允许内置演练。镜像清单核验不覆盖所有层，实际交接另需完整载荷及来源证明。

## 按版本导入工具

基础镜像内置 aliyun 3.3.15，空缓存可启动。首次启动 Podman 会使用独立命名卷 aevp-lite-tools。常驻 EE 只读挂载。不要与其他项目共用该卷。在「安装向导 → 新建部署 → 配置集群」为每个目标选择架构和 OpenShift 补丁版本。4.20.49 和 4.20.50 为本批演练目录。根据界面显示的**执行架构**准备工具。目标集群架构另用于核对目标介质，实机交接仅限 AMD64。

准备机管理员可在本地缓存中复用已核验的归档。向运行机移交独立副本，不要直接对准备机缓存或原有硬链接执行 SELinux 重标记。准备机管理员按所选版本提供 ocp/版本/执行架构 目录，内含同版 openshift-client-linux-版本.tar.gz 和 openshift-install-linux-版本.tar.gz。该目录与 lite.tar 同级，单独传输，不在基础包校验清单中。容器内按可信目录校验。确保目录可遍历、归档可读且无其他数据。使用专用副本，挂载选项 Z 会重新标记其 SELinux 标签。

在 Linux 运行机交付目录执行。下例为 4.20.49，替换 OCP 为所选版本。每个版本执行一次。命令调用镜像内的 Ansible，不访问网络或安装宿主机软件。

```sh
OCP=4.20.49
ARCH="$(podman info --format '{{.Host.Arch}}')"
podman run --rm --pull=never --read-only --network=none --cap-drop=all \
  --security-opt=no-new-privileges --tmpfs=/tmp:rw,nosuid,nodev,mode=1777 \
  -e HOME=/tmp -e AEVP_OCP="$OCP" -v aevp-lite-tools:/opt/ocp \
  -v aevp-lite-releases:/opt/releases:ro -e AEVP_RELEASE_HOME=/opt/releases \
  -v "$PWD/ocp/$OCP/$ARCH:/media:ro,Z" \
  --entrypoint=/opt/ee/bin/ansible-playbook localhost/aevp-field-ee:dev \
  -i localhost, /opt/check/cache.yml
```

返回 changed=0 表示相同内容已存在且复核通过。刷新环境就绪，确认所选版本显示「已校验」。未导入、版本不匹配或工具损坏时中止该目标的复算和派单。异常时保留原卷排查，不覆盖已有目录，不从 PATH 回退。缓存与临时 Pod 分开管理，移除 Pod 后核实卷是否保留。缓存不存储租户数据或凭据。

Local 与 AAP 模拟使用同一版本锁。复算、送审及最后确认时逐个核对版本、执行架构、目标架构、kubectl 版本及摘要。工具变更需重新复算和审批。签名报告、完整 Release Payload、真实 AAP 分发和实机安装仍需单独验收。

## 部署目录修复

首次启动由容器内的 Ansible 创建私有租户目录。环境就绪分别显示基础工具与各版缓存。引擎或三仓内容不符时停止部署，联系准备机重新核对同一批次镜像。辅助工具仅检查可执行路径。无需在宿主机补装云 CLI。

目录漂移会暂停部署。工程师核对当前项目的 deployments 目录操作并申请，切换复核员批准或拒绝，原申请人在申请后十分钟内刷新、等待队列空闲并执行。只允许创建缺失的部署目录或收紧目录权限到 0700。操作完成后确认目录就绪和工单已修复。过期或目录变化后重新申请。归属不符、链接或其他阻断须人工核实。演练令牌仅用于验证角色分离。导出的就绪报告不含工单或确认码。

## 管理机暂存区

可选。仅在本机 Linux rootless Podman 上单独运行。此目录不与 Portal 共享，删除 Pod 不会移除它。仅使用新建的私有空目录，确保没有其他进程使用。不要挂载家目录、旧工程、链接、共享目录或客户数据。:Z 会让 Podman 重新标记整个挂载树的 SELinux 标签。首次只运行一次 mkdir，失败即停止，禁止接管旧目录。

```sh
mkdir -m 0700 "$HOME/aevp-stage"
```

在终端定义下列容器入口，初始化和日常管理均由镜像内的 Ansible Playbook 执行。重新登录只需重新定义函数。

```sh
aevp_manage_space() {
  podman run --rm --network=none --pull=never --read-only --cap-drop=all \
    --security-opt=no-new-privileges --userns=keep-id:uid=1001,gid=1001 --user=1001:1001 \
    --tmpfs=/tmp:rw,nosuid,nodev,mode=1777 -v "$HOME/aevp-stage:/mnt/aevp:Z" \
    -e AEVP_SPACE="$1" -e AEVP_APPROVAL="${2:-}" --entrypoint=ansible-playbook \
    localhost/aevp-lite:ubi10-dev -i localhost, backend/host-space.yml
}
aevp_manage_space initialize
aevp_manage_space plan
```

初始化创建归属标记和 media、cache、work 三个 0700 子目录。重复初始化不会修复漂移。正常时 changes 为空。日常检查仅运行 `aevp_manage_space plan`，核对缺失目录或过宽权限。标记异常、出现额外顶层文件、所有者不符或发现链接时停止人工复核。检查和修复不递归处理子目录内容。

仅在确认变更范围后执行下列命令，在提示后粘贴本次 plan 输出中 approval= 后的完整值。确认码十分钟内有效，只用于本机管理员确认，无法替代企业审批。失败时重新检查。禁止粘贴账号或密钥。

```sh
printf '输入本次确认码 '
read -r approval
aevp_manage_space repair "$approval"
unset approval
aevp_manage_space plan
```

## 停止、恢复及移除

已配置用户服务时，按源码仓库 docs/LITE-LIFECYCLE.md 使用 lite-service.yml 管理启停，不执行下方命令。以下仅供没有用户服务的独立交付包手动操作。

停止后可恢复同一 Pod，重新获取令牌并查看历史。先等待队列结束。数据库或引擎故障时查看对应组件日志，核对状态和摘要，禁止通过替换数据库或绕过审批恢复。

```sh
podman logs --tail 15 aevp-lite-pg16
podman logs --tail 15 aevp-lite-engine
podman logs --tail 15 aevp-lite-ee
podman stop -t 110 aevp-lite-portal
podman stop -t 110 aevp-lite-engine
podman stop -t 110 aevp-lite-ee
podman stop -t 110 aevp-lite-pg16
podman pod stop -t 30 aevp-lite
podman ps -a --pod --filter pod=aevp-lite
podman pod start aevp-lite
```

逐条执行并记录停止后的退出码。出现 SIGKILL 或 137 时记录异常停机，复核数据库退出、剩余任务和证据后再恢复。重新登录并核对历史。服务恢复与优雅退出分别判定。

仅在确认演练结果已导出且可丢弃所有项目、数据库和密钥后，在原目录移除整个临时实例。此操作无法恢复，也不会清理任何外部云资源。

```sh
podman kube down aevp-lite.yaml
```

已有实例请保留原卷，使用匹配源码仓库 docs/ARCHIVE-UPGRADE.md 的 Ansible 升级流程。共享归档测试入口不随 Lite 镜像分发。常规容器启动无需 Mac GPG Keychain。
