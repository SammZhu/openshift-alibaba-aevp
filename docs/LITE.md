# Lite 一体化交付与验收

> 新版 Lite 计划停机或重启前，工程师须在备份页为两个租户开启维护，待任务和预留清零。恢复后核验再退出维护。旧版仅执行原空闲检查。 参见[断点恢复与同机升级回退演练](LITE-RECOVERY.md)。


[运行机快速启动](../lite/README.md) · [用户操作](OPERATIONS.md) · [架构](DESIGN.md#lite-一体化运行边界)

在兼作准备机的 RH Demo 上，可按[开机恢复和单版本演练](LITE-LIFECYCLE.md)管理现有 Pod。故障注入只用于独立测试实例。

## 管理机

优先使用可信准备机生成的同架构交付目录。当前尚无正式发布镜像。先按[随包说明](../lite/README.md#加载)核对来源、加载三个应用镜像、准备红帽数据库镜像。运行机只需 rootless Podman 和系统校验工具。镜像已就绪时，在交付目录执行以下命令。

```sh
podman kube play aevp-lite.yaml
```

在[随包说明](../lite/README.md#启动)查看如何获得临时令牌、导入管理机摘要、停止和恢复。只在受信任的本机使用。首次启动自动建立私有目录、初始化 PostgreSQL、执行迁移、创建演练租户和启动引擎。再次启动同一 Pod 复用数据。整 Pod 删除按数据丢失处理。交付包不包含数据库镜像、OCP Payload、客户数据或正式签名，完全隔离时须提前经授权准备数据库镜像并验证本机可以按锁定摘要解析。没有该镜像时暂停。

首次 RH Demo 按[70 GiB 运行机指南](RH-DEMO-70G.md)在工作站复算分区和内存，完整介质与公有云规划另按[试点准备](PILOT-READINESS.md)生成离线报告。两种场景均按[部署与重建准备](DEMO-REBUILD.md)复核未添加可选工具目录的四文件交付包。观察机调度、跨机预检与续签同样在外部操作端执行，无需在 Lite 运行机安装 Ansible。

### 环境就绪中心

1. 登录项目控制台，打开「环境就绪中心」，刷新数据。查看 PostgreSQL、工作目录可用空间、自动化引擎与 EE 握手、三仓文件索引、工具清单及未满足条件。可导出脱敏的 aevp-lite-readiness/v2 报告。按[验收流程](REBUILD-EVIDENCE.md)先提交主机摘要再导出。报告含租户代号、临时实例标记和 AEVP 构建提交，按内部证据保管。
2. 主机概要由操作员可选提交，过期后重新采集。工作目录余量来自 Portal 所在文件系统。核验 EE 的基础工具和独立的 OCP 缓存。辅助工具只检查路径。未导入 OCP 工具时可以启动和配置，所选版本缺失会阻止该部署。KVM、宿主机磁盘与网络须另行核实。
3. 「快速开始」初始化 Lite。在「安装评估」由复核员签发模拟引用、设定预算，工程师采集演练库存。进入「安装向导」，选择公有云或 Apsara、目标架构、OCP 版本和 Local 或 AAP 模拟调度，按[随包指南](../lite/README.md#按版本导入工具)导入所选版本，刷新后复算并送审，切换复核员批准，再由工程师确认及启动。查看每个目标的六阶段结果。只有完整回执才会更新该目标的完成数。
4. EE 或引擎断开时刷新，部署前检查应暂停。检查镜像是否配套以及容器日志，恢复后重新核对计划。工具、版本锁或任务内容发生变化时重新复算、审批。不得依赖旧会话、人工修改状态或自动改走其他执行器。

管理机初始化限于应用目录、租户、数据库和容器化运行环境。上游 00a 工具检查作为比对依据。不会以管理员身份更改宿主机软件、代理、SSH 密钥、设备、仓库信任或执行 00a。只有源码流程提供[单独签名的三仓包复核](OPERATIONS.md#准备与核对源码交付包)。当前实机验收结论统一为 NOT_TESTED。

### 工具链与修复

默认推荐 AMD64，同时支持 ARM64 执行环境。localhost/aevp-field-ee:dev 仅内置[基础工具](../backend/field-tools.json)与[可选版本目录](../backend/ocp-tools.json)。每次目录升级在可信准备机独立核对[阿里云发布资产](https://github.com/aliyun/aliyun-cli/releases/tag/v3.3.15)和 OpenShift 镜像站对应版本的 SHA-256 清单，复核归档和二进制摘要。摘要无法替代签名和再分发授权。此包限受权内部演练使用。

| 工具 | 生命周期 |
| --- | --- |
| aliyun 3.3.15 | 基础 EE 校验架构、摘要及版本，不配置账号 |
| git、curl、jq、tar、gzip、ssh、rsync、skopeo、ansible-playbook | 基础 EE 检查路径，引擎另查 ansible-core 2.18.20 |
| oc 和 openshift-install | 每个集群按版本锁定。安装器另查发行架构 |
| kubectl | 取自同版客户端包，按该包实际 Kubernetes 版本核对 |

目录内 4.20.49 和 4.20.50 为离线演练样本，未认证其云端适配性。维护相同格式的新版本按[版本与介质中心](RELEASES.md)审核双架构工具锁、矩阵和版本策略，签发后按[随包步骤](../lite/README.md#导入已批准的目录)先导入目录，再导入归档。向导读取当前有效目录。目录内切换无需重建 AEVP。工具架构使用执行机架构，目标架构用来检查目标介质。首装实机交接只支持 AMD64。源码演练只验证目录，真实 AAP 节点仍需单独准备。

不挂载 Podman 套接字，不包含 Apsara 专有命令。上游 00a 宿主机准备仍需现场复核。首次自动初始化、目录异常处理、独立暂存区及重启见[随包操作](../lite/README.md#部署目录修复)。部署目录检查和工单仅适用于四容器 Lite。

## 准备机和 CI

使用同架构 Linux、rootless Podman、Git、Python 3.11–3.13、可用的 UBI 软件源和 Python 包源。以下命令在已批准且干净的 AEVP Git 检出根目录执行。交付前按[来源签发](REBUILD-EVIDENCE.md#交付包签发)生成独立证明，在运行机导入前复核。三个同级 Git 仓库须包含[组合锁](../fixtures/deployment-lock.json)指定提交。也可将 PROJECTS_ROOT 指向存放这三个仓库的绝对路径。准备机和 CI 使用 Ansible。用 0700 私有父目录隔离准备区。仅检出公开源码及执行构建的子 Shell 用 `umask 022`，确保 `COPY` 进镜像的目录和脚本可由容器中的 1001 读取。若检出时使用了 077，单独修改后续构建的 umask 无法改变已有文件模式。应在私有父目录下重新检出同一提交，保留私钥和证据目录的严格权限。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ansible-core==2.18.20 'PyJWT[crypto]==2.15.1' jsonschema==4.25.1
export PROJECTS_ROOT="$(cd .. && pwd)"
ansible-playbook -i localhost, lite-build.yml -e "projects_root=$PROJECTS_ROOT" -e fetch_tools=true -e export_lite=true
(cd artifacts/lite && sha256sum -c SHA256SUMS)
```

导出后先按[来源签发与复核](REBUILD-EVIDENCE.md#交付包签发)交接。构建成功的本地镜像无需在准备机再次导入。此处 fetch_tools=true 只允许获取阿里云 CLI。省略时按架构在 .ansible/o-media/amd64 或 .ansible/o-media/arm64 预置 aliyun-cli-linux-3.3.15-amd64.tgz 或 aliyun-cli-linux-3.3.15-arm64.tgz。UBI、RPM、Python 依赖仍需可用源。隔离运行机只导入准备好的包。

选定目标版本后在准备机另行获取工具。下例使用 AMD64 执行环境，ARM64 将 tool_arch 改为 arm64。日常仅准备所选版本，完整回归需两套。省略 fetch_tools 时仅使用本机文件，首次导入会写入[准备机缓存](MEDIA-CACHE.md)。命中后重新校验并复用。来源为 [Red Hat OpenShift 镜像站](https://mirror.openshift.com/pub/openshift-v4/)，选择 x86_64 或 aarch64 下 clients/ocp 对应版本目录。输出到 artifacts/ocp/版本/执行架构。按原结构将 ocp 目录复制到运行机交付目录，再按[随包命令](../lite/README.md#按版本导入工具)导入。工具归档不包含完整 Release Payload。

```sh
ansible-playbook -i localhost, ocp-media.yml -e ocp=4.20.49 -e tool_arch=amd64 -e fetch_tools=true
ansible-playbook -i localhost, ocp-media.yml -e ocp=4.20.50 -e tool_arch=amd64 -e fetch_tools=true
```

构建从固定的 Git 对象取出工程文件并校验索引，将 source.tar 装入引擎镜像。输出目录 artifacts/lite 含三个应用镜像的归档、启动清单、SHA256SUMS 和 README.md。请通过受信渠道移交整个目录及独立校验依据。重复导出前另行保存旧目录，已有目录会阻止导出。仅构建本地镜像时省略 export_lite。准备机本地运行清单前也要准备红帽数据库授权。

### 公开测试

测试使用单独的随机实例和回环端口 18765，按固定摘要使用公开 PG16 测试镜像。AMD64 如下，ARM64 将 expected_arch 改成 arm64。测试不需要红帽登录、云账号和真实凭据。

```sh
ansible-playbook -i localhost, verify-lite.yml -e expected_arch=amd64
```

无 Podman 时可仅执行 `ansible-playbook -i localhost, verify-field.yml`，使用合成介质和临时目录测试拒绝路径。完整验收覆盖 Linux 签名目录热导入、空缓存启动、两版共存、重复导入、审批后缓存漂移拦截、工具校验、Linux 本机暂存区、目录漂移和工单拒绝与重放、容器清单、版本锁、只读摘要、数据过期、回执不匹配、Local 双域审批与执行、EE 中断、停启和清理。浏览器回归使用[源码 Portal 测试](OPERATIONS.md#离线维护)。公开测试只证明离线链路，红帽数据库实际镜像、RHEL SELinux、RHDP 重建与云端安装另行验收。
