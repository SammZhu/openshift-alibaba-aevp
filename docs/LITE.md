# Lite 一体化交付与验收

[运行机快速启动](../lite/README.md) · [用户操作](OPERATIONS.md) · [架构](DESIGN.md#lite-一体化运行边界)

## 管理机

优先使用可信准备机生成的同架构交付目录。当前尚无正式发布镜像。先按[随包说明](../lite/README.md#加载)核对来源、加载三个应用镜像、准备红帽数据库镜像。运行机只需 rootless Podman 和系统校验工具。镜像已就绪时，在交付目录执行以下命令。

```sh
podman kube play aevp-lite.yaml
```

在[随包说明](../lite/README.md#启动)查看如何获得临时令牌、导入管理机摘要、停止和恢复。只在受信任的本机使用。首次启动自动建立私有目录、初始化 PostgreSQL、执行迁移、创建演练租户和启动引擎。再次启动同一 Pod 复用数据。整 Pod 删除按数据丢失处理。交付包不包含数据库镜像、OCP Payload、客户数据或正式签名，完全隔离时须提前经授权准备数据库镜像并验证本机可以按锁定摘要解析。没有该镜像时暂停。

### 环境就绪中心

1. 登录项目控制台，打开「环境就绪中心」，刷新数据。查看 PostgreSQL、工作目录可用空间、自动化引擎与 EE 握手、三仓文件索引、工具清单及未满足条件。可导出脱敏的 aevp-lite-readiness/v1 报告。
2. 主机概要由操作员可选提交，过期后重新采集。工作目录余量来自 Portal 所在文件系统。核验 EE 的四个工具版本与架构，辅助工具只检查路径。必需工具缺失时停止 Lite 部署。KVM、宿主机磁盘与网络须另行核实。
3. 「快速开始」初始化 Lite。在「安装评估」由复核员签发模拟引用、设定预算，工程师采集演练库存。进入「集群部署」，选择公有云或 Apsara 和 Local，复算并送审，切换复核员批准，再由工程师确认及启动。查看每个目标的六阶段结果。只有完整回执才会更新该目标的完成数。
4. EE 或引擎断开时刷新，部署前检查应暂停。检查镜像是否配套以及容器日志，恢复后重新核对计划。工具、版本锁或任务内容发生变化时重新复算、审批。不得依赖旧会话、人工修改状态或自动改走其他执行器。

管理机初始化限于应用目录、租户、数据库和容器化运行环境。上游 00a 工具检查作为比对依据。不会以管理员身份更改宿主机软件、代理、SSH 密钥、设备、仓库信任或执行 00a。只有源码流程提供[单独签名的三仓包复核](OPERATIONS.md#准备与核对源码交付包)。当前实机验收结论统一为 NOT_TESTED。

### 工具链与修复

默认 AMD64，同时支持 ARM64。Lite 使用 localhost/aevp-field-ee:dev，来源为 UBI 10 基础演练 EE。每次升级在可信准备机独立核对[阿里云发布资产](https://github.com/aliyun/aliyun-cli/releases/tag/v3.3.15)、OpenShift [AMD64](https://mirror.openshift.com/pub/openshift-v4/x86_64/clients/ocp/4.20.50/sha256sum.txt) 和 [ARM64](https://mirror.openshift.com/pub/openshift-v4/aarch64/clients/ocp/4.20.50/sha256sum.txt) 清单，复核[锁中各架构的归档与程序 SHA-256](../backend/field-tools.json)，重建并复验两种架构。校验摘要无法替代签名和再分发授权。此包限受权内部演练使用。

| 预置程序 | 校验范围 |
| --- | --- |
| aliyun 3.3.15 | Linux 架构、摘要、版本，不配置账号 |
| oc 和 openshift-install 4.20.50 | 同上，另查安装器 release architecture |
| kubectl v1.33.3 | 客户端包内指向 oc 的硬链接，独立核验版本输出 |
| git、curl、jq、tar、gzip、ssh、rsync、skopeo、ansible-playbook | 可执行路径，引擎另查 ansible-core 2.18.20 |

不挂载 Podman 套接字，不包含 Apsara 专有命令。上游 00a 宿主机准备仍需现场复核。首次自动初始化、目录异常处理、独立暂存区及重启见[随包操作](../lite/README.md#部署目录修复)。部署目录检查和工单仅适用于四容器 Lite。

## 准备机和 CI

使用同架构 Linux、rootless Podman、Git、Python 3.11–3.13、可用的 UBI 软件源和 Python 包源。以下命令在 AEVP 仓库根目录执行。三个同级 Git 仓库须包含[组合锁](../fixtures/deployment-lock.json)指定提交。也可将 PROJECTS_ROOT 指向存放这三个仓库的绝对路径。准备机和 CI 使用 Ansible。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ansible-core==2.18.20
export PROJECTS_ROOT="$(cd .. && pwd)"
ansible-playbook -i localhost, lite-build.yml -e "projects_root=$PROJECTS_ROOT" -e fetch_tools=true -e export_lite=true
(cd artifacts/lite && sha256sum -c SHA256SUMS && podman load -i lite.tar)
```

fetch_tools=true 允许从 GitHub 和 OpenShift 镜像站获取工具。默认省略此参数时只读工具缓存。按架构在 .ansible/o-media/amd64 或 .ansible/o-media/arm64 下预置 aliyun-cli-linux-3.3.15-amd64.tgz（ARM64 改用 aliyun-cli-linux-3.3.15-arm64.tgz）、openshift-client-linux-4.20.50.tar.gz 和 openshift-install-linux-4.20.50.tar.gz。文件名相同的两种架构也不能混用。UBI、RPM、Python 依赖仍需可用源。完全隔离的运行机只导入准备好的包。

构建从固定的 Git 对象取出工程文件并校验索引，将 source.tar 装入引擎镜像。输出目录 artifacts/lite 含三个应用镜像的归档、启动清单、SHA256SUMS 和 README.md。请通过受信渠道移交整个目录及独立校验依据。重复导出前另行保存旧目录，已有目录会阻止导出。仅构建本地镜像时省略 export_lite。准备机本地运行清单前也要准备红帽数据库授权。

### 公开测试

测试使用单独的随机实例和回环端口 18765，按固定摘要使用公开 PG16 测试镜像。AMD64 如下，ARM64 将 expected_arch 改成 arm64。测试不需要红帽登录、云账号和真实凭据。

```sh
ansible-playbook -i localhost, verify-lite.yml -e expected_arch=amd64
```

无 Podman 时可仅执行 `ansible-playbook -i localhost, verify-field.yml`，使用合成介质和临时目录测试拒绝路径。完整验收覆盖工具校验、Linux 本机暂存区、目录漂移和工单拒绝与重放、容器清单、版本锁、只读摘要、数据过期、回执不匹配、Local 双域审批与执行、EE 中断、停启和清理。浏览器回归使用[源码 Portal 测试](OPERATIONS.md#离线维护)。公开测试只证明离线链路，红帽数据库实际镜像、RHEL SELinux、RHDP 重建与云端安装另行验收。
