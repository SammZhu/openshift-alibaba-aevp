# 准备机介质缓存

从[已还原批次](MEDIA-BATCH.md)复用工具时将 media_seed 指向任务下的 tools。完整镜像使用[载荷同步指南](MEDIA-SYNC.md)。本页支持 OpenShift 客户端包和安装器归档。管理员使用 ocp-media.yml，浏览器不传输文件。已有 Lite 导入命令保持不变。[Operator 离线演练](OPERATOR-MEDIA.md)可读取这里的已验证文件。实际跨 Pod 挂载、自动清理、OCI 层和集群使用关系仍待实施。

## 首次准备和复用

按 [Lite 准备机指南](LITE.md#准备机和-ci) 激活 Ansible 环境，从仓库根目录执行。目录须使用绝对物理路径，由同一受信账号管理，不能允许组或其他用户写入。使用支持文件锁、硬链接和目录同步的本机文件系统。每个信任域独立目录，不混用客户私有介质。示例使用内置目录的 ARM64 执行工具。按实际运行机架构替换 tool_arch。默认根目录为仓库下的 artifacts。

首次允许联网时，缺少的归档从发行镜像站下载。后续即使保留 fetch_tools=true，缓存命中也不发出网络请求。去掉此参数后，找不到文件会失败。外部版本按[签名目录指南](RELEASES.md)同时传入 release_packet 和独立确认的 release_trust。

```sh
ansible-playbook -i localhost, ocp-media.yml -e ocp=4.20.50 -e tool_arch=arm64 -e fetch_tools=true
ansible-playbook -i localhost, ocp-media.yml -e ocp=4.20.50 -e tool_arch=arm64
ansible-playbook -i localhost, ocp-media.yml -e media_action=inventory
```

已有离线包时可直接复用。下例假定 artifacts/ocp/4.20.50/arm64 已包含两个官方归档，将它们复制并校验到另一个专用库。media_seed 只读，指向包含各版本子目录的目录。若需长期保留，将 STORE 设为持久化路径。示例限制对象和未完成文件的逻辑字节总量至 8 GiB，并预留 1 GiB 可用空间。

```sh
STORE="$(pwd -P)/artifacts/pilot-store"
ansible-playbook -i localhost, ocp-media.yml -e ocp=4.20.50 -e tool_arch=arm64 \
  -e "media_root=$STORE" -e "media_seed=$(pwd -P)/artifacts/ocp" -e media_ref=lab-a \
  -e media_limit_bytes=8589934592 -e media_reserve_bytes=1073741824
ansible-playbook -i localhost, ocp-media.yml -e media_action=inventory -e "media_root=$STORE" -e media_limit_bytes=8589934592
```

可通过 mirror 指定已获批准的完整 HTTPS 版本目录，通过 media_ca 指定受信 PEM CA 路径。仅访问无内嵌凭据的 HTTPS 地址。禁止在参数中放置令牌。上游重定向也须符合网络出口策略。默认单归档上限为 512 MiB，与 EE 一致。

## 核对和交接

1. 检查每个归档的来源。Downloaded 表示已下载，Imported 表示核验并收入现有文件，CacheHit 表示复用已校验对象。全部通过后才写入完整介质集引用。默认引用为 ocp-4-20-50-arm64 这类版本和执行架构组合。media_ref 可使用小写字母开头的字母、数字及短横线，最长 63 字符。同名引用不能改绑，变更组合需另建引用。版本相同但归档摘要变化时使用新专用库。
2. media-cache/sha256 按摘要存放文件。新建的 ocp/版本/执行架构 导出路径通过硬链接共享内容。首次接管已有导出文件时保留原件，独立写入一份缓存，预留相应磁盘空间。不要对硬链接执行原地修改、chmod 或直接挂载给需调整 SELinux 标签的容器。
3. 仅将 ocp 下需要的版本与架构复制到交付目录，使用独立文件副本。按[随包指南](../lite/README.md#按版本导入工具)在运行机导入。不要复制 media-cache、私钥或临时工作区。
4. inventory 只读复核缓存内容、引用和缺失对象。usedBytes 统计对象逻辑大小，partialBytes 为遗留临时文件，freeBytes 是文件系统剩余空间。unreferencedBytes 仅统计无引用且无其他硬链接的对象，不能当作删除授权或可释放物理空间。已有独立导出副本、文件系统元数据和 EE 解压卷不计入对象限额。
5. 限额和预留参数是单次调用策略，默认 0 表示未设置。所有写入方须采用相同配置。命中已有文件不占用新增下载额度。下载前和流式写入期间检查预算，单机文件锁串行化本库写入。此处未提供跨主机配额、文件系统强制限额或范围续传。

## 故障恢复

任务中断后重新执行原命令。已完成对象可直接复用，缺少的导出链接按摘要重建。不完整归档不得发布。原件、引用或缓存校验不通过时停止使用并核对可信来源，可在新目录重新准备。异常终止留下的 partial-* 文件计入用量。当前不自动释放引用或删除数据，停机核查前请勿操作缓存。不能以删除引用的方式绕过保护。

## 离线回归

```sh
ansible-playbook -i localhost, verify-releases.yml
```

回环 HTTPS 服务与临时目录覆盖签名目录、两个并发请求、跨版本内容复用、导出修复、摘要损坏、引用冲突、空间不足、符号链接与悬空引用。不访问真实仓库。
