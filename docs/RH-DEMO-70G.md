# RHEL 9 小规格管理机首次联调

**目标为一台 RH Demo，8 vCPU、16 GB 标称内存、70 GiB 总盘。** 首轮验收 AEVP Lite 四容器、Portal 登录、数据库、自动化引擎和执行环境（EE）、独立证据导出及同 Pod 重启。先空缓存启动。资源允许时再选一个版本演练 Local。全程不接阿里云，不填 RAM、STS 或客户资料，不运行 OpenShift 安装。

| 责任端 | 本轮准备 |
|---|---|
| Mac 工作站 | 可信 SSH 别名、主机指纹、浏览器、项目源码、Ansible 虚拟环境、私有证据目录。确认 Demo 截止时间和移交窗口 |
| 同架构 Linux 准备机 | 从获批提交构建、签署并验证四文件交付包，保留独立副本。AMD64 运行机不能用 Mac 上已有的 ARM64 导出包 |
| RHEL 9 运行机 | 专用普通用户、可用子 UID/GID、rootless Podman 5+、本地文件系统、Red Hat PostgreSQL 16 授权或已核验的同架构缓存。宿主机无需 Ansible、云 CLI、oc 或独立数据库服务 |

准备机可以是已有的受信构建环境。RH Demo 单机演练也可在额外核算空间后让同一台 AMD64 节点兼任准备机。建独立 0700 工作区，按[准备机要求](LITE.md#准备机和-ci)在私有虚拟环境运行 Ansible，使用不同目录存放源码、四文件包和签章。工作站独立复核，不将构建私钥复制到工作站。该方式不能证明构建主机独立可信。当前没有公开正式 Lite 镜像。若只有一台干净的 RHEL 9 且没有同架构包，先完成预检，具备构建和复核条件后再继续。不能把构建镜像、RPM 缓存与完整 CI 的峰值算进本页运行预算。

## 1. 先检查主机

先核对 RH Demo 控制台的 CPU、标称内存、磁盘和到期时间。获得主机检查授权后按实际拓扑选一条路径。首次连接通过独立渠道核对主机指纹。遇到记录变化或无法核对时暂停。示例只使用本机已配置的 SSH 别名，用户名、入口地址和端口按本次订单设置，密码只在交互提示中输入。

**RH Demo RHEL Base 跳板模式**　Mac 先连接 Bastion，再使用跳板上预配置的 SSH 访问工作节点。下例仅适用于单台工作节点名为 node 的订单。在 Bastion 上只核实 inventory 中的 nodes 分组和目标，避免输出包含变量的完整 inventory。主机检查、Podman 与 Lite 均在 node 上执行，bastions 属于控制端。

```sh
ssh -o ForwardAgent=no rh-demo-bastion
```

在 Bastion 内核对目标。部分订单只有 inventory，未安装 Ansible。对 INI 格式可用下列命令检查目标是否位于 nodes 组，仅输出匹配结果。检查解析地址与该节点的 inventory 一致后再连接。容量复算仍在 Mac 执行。

```sh
awk '/^\[/ {group=($1=="[nodes]")} group && $1=="node" {found=1} END {if (!found) exit 1; print "node in nodes"}' /opt/field-content/inventory
getent ahostsv4 node
```

已有可信节点记录时执行下列命令。

```sh
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ForwardAgent=no node
```

某些临时环境只预置了用户登录密钥，SSH 配置不会保存节点主机密钥。在确认没有旧密钥冲突、已通过可信渠道取得节点 ED25519 指纹时，可在 Bastion 的交互终端用下列一次性连接代替上一步。提示时输入核准的完整 SHA256 指纹，每次重连都要核对。仅允许预配置的公钥认证。若出现指纹变化、无法核实或免密失败，暂停并联系平台。不要将跳板机的指纹用于节点。

```sh
ssh -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=ask -o UserKnownHostsFile=/dev/null \
  -o UpdateHostKeys=no -o ForwardAgent=no -o PreferredAuthentications=publickey node
```

**直连模式**　仅在工作站已有到运行机的可信 SSH 别名时用下列命令。

```sh
export DEMO=rh-demo-aevp
ssh "$DEMO"
```

在 **RHEL 9 普通用户** 会话逐项查看。以下基础查询不创建 Pod 或登录仓库。不要把 SSH 凭据、完整机器清单或原始日志发到聊天。

```sh
id -u
cat /etc/redhat-release
uname -m
nproc
grep -E '^(MemTotal|MemAvailable):' /proc/meminfo
lsblk -o NAME,SIZE,TYPE,MOUNTPOINTS
df -B1 --output=target,avail / "$HOME" /var/tmp
df -i / "$HOME" /var/tmp
getenforce
ss -ltn 'sport = :8765'
command -v podman
rpm -q podman
```

- 确认 RHEL 9、非 root、8 个可用 CPU、没有占用 8765 的监听器。AMD64 要支持 x86-64-v3，运行 `LC_ALL=C /lib64/ld-linux-x86-64.so.2 --help`，检查 x86-64-v3 行有 supported。ARM64 则按 arm64 全套重新配对。保留 SELinux 和防火墙策略。
- 清洁系统可能未安装 Podman。缺包、版本低、子 UID/GID 或用户会话不满足条件时，由环境管理员按 [RHEL 容器指南](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/html/building_running_and_managing_containers/assembly_starting-with-containers_building-running-and-managing-containers) 在获准后准备。不要切换为 root 运行。先核实能从受信渠道取得数据库镜像，禁止移用旧管理机身份。
- 以下进入运行时准备阶段。首次调用 Podman 可能初始化用户存储，须得到相应授权。使用同一个普通用户和本机引擎，排除远程连接、磁盘配额和临时挂载异常。查询命令失败即停。

```sh
podman version
podman info --format '{{.Host.OS}} {{.Host.Arch}} {{.Host.Security.Rootless}} {{.Version.Version}}'
podman pod ps
podman ps -a --pod
podman volume ls
podman images
podman system df
```

确认 linux、架构、rootless 为 true、Podman 主版本至少 5。对照 [Pod 清单](../lite/aevp-lite.yaml)，如有同名 Pod、容器、aevp-lite-tools、aevp-lite-releases 或冲突的应用标签，先确认归属，暂停新装。已有实例走查询和恢复，禁止直接清理或替换。

## 2. 按文件系统复算空间

在**传包前**取数。70 GiB 是整盘容量。系统占用、独立 /home 或 /var、用户配额和其他数据均影响可用量。默认将新交付目录放在 HOME 下。以下五行输出顺序对应 system、kit、graph、volumes、temp。若某个子目录尚未生成，先查已存在的最近父目录，确认没有独立挂载计划，初始化后复核。

```sh
GRAPH="$(podman info --format '{{.Store.GraphRoot}}')"
VOLUMES="$(podman info --format '{{.Store.VolumePath}}')"
TEMP_DIR="${TMPDIR:-/var/tmp}"
stat -Lc '%d %n' /var/log "$HOME" "$GRAPH" "$VOLUMES" "$TEMP_DIR"
df -B1 --output=target,avail /var/log "$HOME" "$GRAPH" "$VOLUMES" "$TEMP_DIR"
df -i /var/log "$HOME" "$GRAPH" "$VOLUMES" "$TEMP_DIR"
```

核对 [Podman 存储信息](https://docs.podman.io/en/stable/markdown/podman-info.1.html) 和 [镜像加载临时路径](https://docs.podman.io/en/stable/markdown/podman-load.1.html)。有自定义镜像存储、临时路径或额外挂载时先查清实际写入位置。文件系统只读、inode 紧张、存储归属不明或共享底层空间无法准确核算时暂停。收集结果只抄数值，保留实际路径在现场。

| 用途 | 传包前的增量预算 |
|---|---|
| system | 系统及日志增长 5 GiB，已安装系统所占空间已从可用量扣除 |
| kit | 四文件包实际字节数向上取整，至少 2 GiB |
| graph | 应用、数据库镜像与可写层 10 GiB |
| volumes | PostgreSQL 与运行数据 5 GiB。选 one-version 时另加 5 GiB 用于一套工具。将工具输入副本也放在该设备，否则单独为输入目录留空间 |
| temp | 镜像导入暂存，取 5 GiB 与包大小向上取整的较大值 |
| 余量 | 每个不同设备另留 5 GiB，只加一次 |

这些是首轮保守估算，未经该机实测。若交付包不超过 2 GiB 且五项在同一设备，空缓存启动建议 **32 GiB 可用**，另带一套工具为 **37 GiB 可用**。例如系统和暂存共盘需 15 GiB，包、镜像和数据共用另一盘需 22 GiB。某一盘不足时不能拿另一盘空闲量抵扣。更大镜像或额外副本须上调预算并重新评审。

在 **Mac 工作站** 仓库根目录启用已有 Ansible 环境。新环境用 Python 3.11–3.13 先执行 `python3 -m venv .venv` 和 `.venv/bin/python -m pip install ansible-core==2.18.20 'PyJWT[crypto]==2.15.1' jsonschema==4.25.1`。创建私有工作表，先演练内置样例。

```sh
source .venv/bin/activate
export REPORTS="$(mktemp -d)"
export REPORTS="$(cd "$REPORTS" && pwd -P)"
export SIZING="$REPORTS/sizing.yml"
cp docs/rh-demo-70g.example.yml "$SIZING"
ansible-playbook -i localhost, demo-lite-sizing.yml -e @docs/rh-demo-70g.example.yml
```

样例的 44 GiB 可用量为假设。在 SIZING 文件中逐项替换 [样例](rh-demo-70g.example.yml)，完成后将 source 改为 observed。填写 nproc、MemTotal 和 MemAvailable 的原始 KiB 数值。kit_bytes 为 Linux 准备机在四文件目录执行 `du -sb .` 得到的第一列。按 stat 的十进制设备号分组，device 用引号，五个角色各出现一次。available_bytes 取同设备 df 可用字节数的最小值与用户配额剩余量的较小值。scope 选择 startup 或 one-version。以下命令只在工作站复算，不 SSH、不落盘修改主机。

```sh
ansible-playbook -i localhost, demo-lite-sizing.yml -e "@$SIZING"
```

成功仅表示本次输入通过容量筛查。演练按 8 个 CPU、MemTotal 至少 14 GiB、MemAvailable 至少 8 GiB 筛查，给 16 GB 标称内存与内核保留量留出差异。低于任一值或任一设备 fits 为 false，先排查负载或扩容。此规则只用于这台 Lite 运行机。[完整试点](PILOT-READINESS.md) 的 16 GiB 规划门槛和样例中的 400 GiB 介质预算保持原样。不要把整盘 70 填入 freeGiB 或缩小完整试点需求以获得通过。

## 3. 首启交接

构建、签发、复核使用同一获批提交的干净检出。若工作区备份工具生成硬链接，使用独立私有物理目录接收普通文件，重新验证清单、来源及签章。不要放宽单链接检查。随包 README 和 Pod 清单均须与该提交一致，不能手工替换旧包中的文件。

1. **准备机** 按[构建和导出](LITE.md#准备机和-ci)取得交付包，按[来源签发](REBUILD-EVIDENCE.md#交付包签发)完成 attest。独立保管提交、架构、SHA256SUMS 文件摘要、来源签章、验收公钥和到期时间。核实空间后再交接。没有 OCP 客户端缓存也可以首启。
2. **复核机** 按[交付复核](DEMO-REBUILD.md#模拟原管理机不可用)及来源指南对将移交的副本分别执行 demo_action=verify 和 evidence_action=verify。先保留原四文件结构。通过受信渠道传输到运行机专属空目录。私钥、原始凭据和其他租户的数据不得随包传输。
3. **运行机** 进入收到的交付目录，执行 `sha256sum SHA256SUMS`，与独立批准值逐字核对后再执行[随包加载](../lite/README.md#加载)。校验失败立即停止。数据库使用 [Red Hat PostgreSQL 16 锁](../standalone/postgresql.yml)，核对索引与对应架构摘要。已经有授权缓存可省略登录和拉取。需要联网时只在授权后登录，在已校验交付目录执行下面的数据库复核。第一行从清单取得带摘要的镜像引用，两个数据库容器必须指向同一值。

```sh
PG_IMAGE="$(awk '$1=="image:" && $2 ~ /^registry[.]redhat[.]io\/rhel9\/postgresql-16@sha256:/ {print $2}' aevp-lite.yaml | sort -u)"
printf '%s\n' "$PG_IMAGE"
```

确认只输出一个值且与锁一致。若无缓存，先用 `id -un` 核对运行 Pod 的节点普通账号。该账号可能与 Bastion 账号不同。仅在运行机私有终端执行 `podman login registry.redhat.io` 和 `podman pull "$PG_IMAGE"`。遇到 unauthorized 暂停，避免换账号、使用 sudo 或从其他机器复制登录文件。

Podman 5.8.2 的 Digest 在本次实测中指向多架构索引。必须检查 Linux 架构和 RepoDigests 中的完整仓库引用，分别匹配锁中的 index 与对应 platforms 摘要。出现缺失或不符时停止。核对通过后用隔离命令验证 16.x。

```sh
podman image inspect --format '{{.Os}} {{.Architecture}} {{.Digest}} {{json .RepoDigests}}' "$PG_IMAGE"
podman run --rm --network=none --pull=never --entrypoint=/usr/bin/postgres "$PG_IMAGE" --version
podman system df
```

4. **运行机** 按[随包启动](../lite/README.md#启动)只启动一次。确认 pg16、ee、engine、portal 四个服务持续运行，初始化容器结束正常，Portal 首页返回 200、匿名工作区请求返回 401。核对 8765 仅绑定本机，检查空闲内存、磁盘和容器占用。记录首启到可登录的耗时。若发现对外监听，立即停止联调并隔离服务。

```sh
ss -ltn 'sport = :8765'
podman stats --no-stream
grep -E '^(MemTotal|MemAvailable):' /proc/meminfo
df -B1 --output=target,avail /var/log "$HOME" "$GRAPH" "$VOLUMES" "$TEMP_DIR"
```

5. **Mac 工作站** 另开终端，按拓扑只建立一条隧道，保持会话。浏览器仅访问 [本地 Portal](http://127.0.0.1:8765/)。Host 和 Origin 必须匹配，若本机端口冲突先核对占用，不要改用公网地址或关闭校验。

跳板模式下，先在已验证的 node 上用 `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` 取得节点指纹。下例假设两端允许 SSH 转发，Mac 可独立认证到 node，且本机 SSH 别名 rh-demo-node 已配置节点用户和 HostName node。首次连接逐跳核对指纹。跳板上的免密登录不会自动传递给 Mac。转发终点为 node 的回环地址，保持 Bastion 的 8080 和 8443 不承载 Portal。

```sh
ssh -J rh-demo-bastion -N -o ForwardAgent=no -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 rh-demo-node
```

**只有 Bastion 可以免密到达 node 时**，使用两段 SSH 和私有 Unix 套接字。先在 Bastion 终端执行下列命令，记下打印的套接字绝对路径。核实节点主机指纹，保持终端打开。若没有预存密钥，在提示中输入已核准的节点完整指纹。

```sh
SOCK_DIR="$(mktemp -d /tmp/aevp-portal.XXXXXXXX)" && test -n "$SOCK_DIR" && (
  printf '%s\n' "$SOCK_DIR/port"
  ssh -N -o ForwardAgent=no -o StrictHostKeyChecking=ask -o HostKeyAlgorithms=ssh-ed25519 \
    -o PreferredAuthentications=publickey -o ExitOnForwardFailure=yes \
    -L "$SOCK_DIR/port:127.0.0.1:8765" node
)
```

在 Mac 另开终端，按提示粘贴上述路径，保持会话。以下在 Bash 中逐条执行，先运行 `read` 并输入路径，再执行 `case` 块。两段都只在本次验收期间使用。断开时先关 Mac 转发，再关 Bastion 到节点的转发。不要将 SSH 代理或凭据转发给跳板机。

```sh
printf '%s' '粘贴 Bastion 上的套接字绝对路径并按回车 > '
read -r SOCKET_PATH
case "$SOCKET_PATH" in
  /tmp/aevp-portal.????????/port) ssh -N -o ForwardAgent=no -o ExitOnForwardFailure=yes -L "127.0.0.1:8765:$SOCKET_PATH" rh-demo-bastion ;;
  *) echo '路径格式不正确，未启动隧道' ;;
esac
```

直连模式下使用运行机别名。

```sh
export DEMO=rh-demo-aevp
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 "$DEMO"
```

打开 [Portal](http://127.0.0.1:8765/)，按[运行机登录说明](../lite/README.md#启动)读取当前短期令牌。Mac 另开终端可先验证首页返回 200、匿名工作区返回 401。登录后检查就绪中心并导出报告。

```sh
curl --noproxy '*' -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/
curl --noproxy '*' -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/api/v1/workspace
```

## 4. 现场验收单

每项记录时间、通过或阻断、复核人和证据文件摘要。未执行写“未测试”。证据存放在管理机之外，禁止将令牌、私钥、原始日志、账号或客户网络写入仓库。

| 顺序 | 操作与通过条件 | 需要保留的记录 |
|---|---|---|
| A 首启 | 同一用户完成加载，四服务稳定，使用随包说明的临时 north 令牌登录。完成主机摘要导入，在环境就绪中心刷新 | 版本、Podman、PostgreSQL 16、三仓索引、引擎与 EE、工作目录 Ready、启动耗时及资源余量 |
| B 空缓存 | 初始化 Lite。查看版本与介质以及集群部署向导，缺工具应明确提示，禁止继续派单 | 缺包状态、无实机作业，导出 v2 就绪报告 |
| C 可选单版本 | 仅在预留工具空间后，按[工具导入](../lite/README.md#按版本导入工具)导入所选执行架构的一套版本。按[就绪中心验收](LITE.md#环境就绪中心)用合成库存、单个公有云目标和 Local 完成复算、审批与六阶段演练 | 记录版本、计划摘要、离线回执及任务状态。现场结论仍为 NOT_TESTED |
| D 独立基线 | 重新采集主机摘要并导出 v2 报告，复核端在一小时内按[首次验收](REBUILD-EVIDENCE.md#首次与重建验收)签发 before 并另存 baseline | 报告及其 SHA-256、签章、独立摘要与剩余时间 |
| E 同 Pod 重启 | 排空队列并留存已签材料，按[停止和恢复](../lite/README.md#停止恢复及移除)只执行 stop 和 start。重新登录，复核实例标记、工作目录、已有任务与历史 | 重启耗时、历史是否保持、同一 installation 标记。此项不计换机恢复 |
| F 后续重建 | 另有空白实例且原机已停派时，用同批次材料重复 A 至 C，保持前后工具范围一致。使用新实例标记，签发 after 并 compare | 记录容量和版本差异。Review、Blocked 或证据缺失时禁止接管 |

**同 Pod 重启判定**　先核对当前用户、Pod ID、两个租户的队列和未决任务。记录实际停止时间和四个服务的退出码。若出现 SIGKILL 或 137，标记异常停机并保留记录。重新启动后再采集主机摘要，用新令牌登录，导出另一份报告。逐一对比 installation、revision、pins、数据库、工作目录、Engine 与 EE，确认任务与历史。空队列只能验证空闲恢复。不得将同实例第二份报告用作换机 after。

原版 95506ac 的 PostgreSQL 正常退出，另三个服务曾在 30 秒后被强制终止。后续[隔离演练与开机恢复](LITE-LIFECYCLE.md)中，新镜像四个服务均以 0 退出。一次获准的宿主重启后，两个用户服务均在首次登录前开始启动，原实例数据保留。此次未替换原版镜像。单版本缓存及两条模拟任务另经试验 Pod 重启复核。

**中止和退出**　出现 OOM、重启循环、签名或来源不符、数据目录异常、任一相关文件系统可用空间低于 5 GiB，或剩余时间不足以导出证据时，停止提交任务。核对在途任务，保留现场并将证据移出 Demo。需要停机时只停止本次已确认归属的 Pod。不要执行全局清理、删除卷或直接重装。移除须另行确认数据可丢弃。完整 Payload、镜像仓库、大规模副本、真实数据库接管、ACM、AAP 和 GitOps 留待独立环境。云侧只读发现及变更分别授权。
