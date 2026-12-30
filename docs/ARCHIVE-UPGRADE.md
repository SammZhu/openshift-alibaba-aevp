# 已有 Lite 节点的共享归档

仅用于已按 CUSTODY.md 准备恢复点与维护窗口的 rootless Linux Podman 节点。新建实例请按 lite/README.md 操作。不要用新 Pod 覆盖已有数据库。

## 隔离复验

在源码根目录使用本地兼容 Lite 镜像，设置 PREVIEW_IMAGE 为已核对的镜像名。需要 Ansible、Python 3、Podman。测试用的 A 镜像包含归档读取适配，B 镜像包含本次后端。只调用真实下载函数，响应由内存接收。保留测试镜像及 .ansible 下的随机测试目录供复核。

```sh
mkdir -p .ansible
python3 tests/archive_integrity.py
ansible-playbook -i localhost, deploy/archive/test.yml -e "preview_image=${PREVIEW_IMAGE:?}"
```

## 已有节点维护窗口

沿用 CUSTODY.md 私有 inventory 的 lite 组，增加 archive_parent（预建的 0700 私有绝对目录，可位于单独磁盘）、archive_exports（原 DR 的 exports 绝对路径）、archive_manifest（独立核对的 JSON 文件绝对路径，键为完整批次名，值为整包 SHA-256 小写十六进制）。rollback_keep 默认 2，范围 1 至 20。archive_reserve 默认 2147483648 字节。发布前预留所有首次复制量，另计镜像、备份与写入增量。禁止挂载整个 exports。

停止调度并备份后，先同步同版 ansible/dr 下 archive_pool.py、batches.py、dispatch.py、portable.py 到 exports 的上级工作目录，更新巡检的 ansible/operations/performance.py。保留原服务属主和权限。如现场脚本与源码有差异，应先审核并保留现场约束，完成版本对齐后再执行通用入口。核准 release 源清单需包含新版 backend/server.py、disk_api.py 和 performance.js 及升级助手。current.tar 不含 ZIP，旧 cache.tar 仍保留用于旧版回退。设置 INVENTORY 为私有清单路径。

```sh
ansible-playbook -i "${INVENTORY:?}" deploy/archive/site.yml
ansible-playbook -i "${INVENTORY:?}" deploy/sts/site.yml -e maintenance_drained=true
```

同机首次发布会增加一份归档占用。第一条只发布已核准归档。第二条在维护窗口切换容器，必须使用新标签。核对只读挂载、批次摘要和下载后恢复调度。原始来源和备份不会删除。首次切换前的旧容器仍读自己的 /tmp，后续兼容版本共享 published。失败时切换助手尝试恢复原容器。成功时按同一时间戳保留三组件，最近 N 组受保护，其余仅列为复核候选，不自动删除。容量预测只涵盖共享归档盘，不能替代主机总体预检。
