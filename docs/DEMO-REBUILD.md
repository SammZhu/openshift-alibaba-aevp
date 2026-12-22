# RH Demo 管理平台部署与重建准备

目标是让第二台空白 RH Demo 管理机可以从可信交付目录重新部署同一套 Lite。默认 AMD64。独立准备机执行 Ansible，Linux 运行机只需要 rootless Podman 与校验工具。此流程不创建主机，不登录云账号，不连接运行机，也不恢复旧 Pod 的数据。

## 无环境时先做规划

单台 70 GiB 运行机先按[首次联调](RH-DEMO-70G.md)设置工作站虚拟环境与 REPORTS，按实际分区复算。包含完整介质及云端规划时改按[试点准备](PILOT-READINESS.md#离线准备)建立目录并完成容量演练。使用全新的报告名。北区演练租户为 north。架构必须与规划、构建和运行机一致。ARM64 使用 arm64，仅表示 Lite 管理机架构。

```sh
export DEMO_ARCH=amd64
ansible-playbook -i localhost, demo-rebuild.yml -e media_tenant=north -e demo_action=plan -e "demo_arch=$DEMO_ARCH" -e "demo_report=$REPORTS/plan.json"
```

核对输出的候选来源、组合锁、Pod 清单摘要、Red Hat PostgreSQL 16 索引及对应平台摘要。部署前确认仅本地 127.0.0.1:8765、rootless 用户、足够的导入和展开空间、代理策略、Demo 到期时间与接替窗口。没有已批准的真实交付包时停在此处。可在隔离测试目录用 `ansible-playbook -i localhost, verify-deployment.yml` 演练合成归档的接收和损坏拒绝。

## 同版材料暂存

四文件检查仅用于暂存。正式演练在构建后按[来源签发](REBUILD-EVIDENCE.md#交付包签发)执行 attest，在接收端完成本页 verify 后另执行 evidence_action=verify。

按[准备机和 CI](LITE.md#准备机和-ci)构建并导出。保留未额外添加工具目录的 artifacts/lite。KIT 指向该目录，KIT_PARENT 指向独立存储上的空闲私有父目录，二者应为当前用户持有的 0700 物理绝对路径。保证至少一份完整复制空间。KIT_SHA 为复核员从可信准备机独立传递的 SHA256SUMS 文件 SHA-256 小写十六进制摘要。发出前在可信 Linux 准备机用 `sha256sum artifacts/lite/SHA256SUMS` 核对，另存源码提交、摘要、架构及数据库授权准备记录。不可从待验目录自行确定信任值。

```sh
ansible-playbook -i localhost, demo-rebuild.yml -e media_tenant=north -e demo_action=stage -e "demo_arch=$DEMO_ARCH" -e "kit_directory=$KIT" -e "kit_parent=$KIT_PARENT" -e "kit_sha256=$KIT_SHA" -e "demo_report=$REPORTS/staged.json"
```

检查四个文件、清单摘要、同版 README 和 Pod 文件、归档中三组 Linux 镜像标签、配置架构和层引用。仅解析 Docker 归档元数据，整包字节按可信摘要复核。校验器兼容 Podman 生成的包内层链接，不解包或执行文件。CI 两种架构用当次构建摘要检查导出格式，并另用临时签名验证实际镜像层及三仓归档。不会借此验证镜像内三仓构建来源或证明现场容器可运行。成功时记录 staged_directory。失败残留须隔离，不能用来启动。工具、数据库镜像、密钥、审计链、管理库与集群介质单独保管。仅将操作员复核过的成功目录作为重建输入。

## 模拟原管理机不可用

首次移交可在受信复核机核验将移交的副本，运行机另核对独立摘要。模拟重建时在另一台可信准备机取回同一源码、外部摘要和独立留存的四个文件。RESTORED 指向新目录，权限同上，原机和原目录无需可用。重新准备 REPORTS 和 DEMO_ARCH。

```sh
ansible-playbook -i localhost, demo-rebuild.yml -e media_tenant=north -e demo_action=verify -e "demo_arch=$DEMO_ARCH" -e "kit_directory=$RESTORED" -e "kit_sha256=$KIT_SHA" -e "demo_report=$REPORTS/verified.json"
```

在[源码 Portal 配置](PILOT-READINESS.md#离线准备)的 media_continuity.north 中加入 demo 指向本次报告绝对路径。环境就绪中心展示 24 小时内的本地准备记录。该记录未签名，不能用于授权。每次启动前独立复核传输后的文件。

实机试点分两次验收。两次均按[验收记录对比](REBUILD-EVIDENCE.md#首次与重建验收)留存 v2 记录，登记基线和重建后摘要。先在全新 RH Demo 按[随包加载与启动](../lite/README.md#加载)操作，确认数据库索引可解析、四个服务容器运行、就绪中心引擎和 EE 握手、租户隔离和离线任务可用，记录启动耗时和报告摘要。第二次停派并核对未决作业，保留外部证据，隔离原实例，在空白主机用复核后的同一批次材料重做首启，记录重建耗时并与窗口对照。任一失败保留原机与材料，禁止双写或继续接云。不要把临时管理平台销毁当成云资源退出。

如需保留业务状态，另按[源码管理库核验](MEDIA-RECOVERY.md#在新实例核对管理库)验证备份。该流程只恢复到临时实例。未完成真实数据库接管、密钥和存储恢复、独立审计复核前禁止恢复派发。首次云端只读接入和后续变更按[现场分段验收](PILOT-READINESS.md#现场分段验收)分别授权。
