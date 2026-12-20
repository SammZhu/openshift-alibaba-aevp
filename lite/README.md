# AEVP Lite 快速启动

在专用的 Linux 测试机使用普通用户和 rootless Podman 5+。推荐 AMD64（x86-64-v3），也支持 ARM64。使用与主机架构相同、来自可信准备机的交付目录。避免与旧双容器实例共用账号、端口和卷。运行机无需安装 Ansible、Python、Node.js 或 Git。

## 加载

确认 8765 未占用，当前用户没有同名 Pod、卷、容器和需要保留的同名开发标签。先从独立可信渠道确认 SHA256SUMS，再在交付目录逐条执行。任一步骤失败即停止。数据库不随包分发，需经授权访问 registry.redhat.io 或事先在同一个 Podman 存储中缓存清单指定的数据库摘要。没有公开镜像回退。

```sh
sha256sum -c SHA256SUMS
podman load -i lite.tar
podman login registry.redhat.io
```

已有授权缓存可跳过登录。准备机已完成本地构建时无需导入，在仓库 lite 目录进行下一步。

## 启动

```sh
podman kube play aevp-lite.yaml
podman ps -a --pod
podman logs --tail 15 aevp-lite-portal
```

等待 Portal 完成租户迁移，日志进入 Serve 阶段后打开 http://127.0.0.1:8765/ 。仅限本机可信单用户，未启用 TLS 和外部路由。首次启动可能需要等待数据库。四个容器都应保持运行。仅在私有终端查看 north 工程师的一小时演练令牌，服务持续运行，到期或重启请重新读取。需要复核时将 engineer 换为 reviewer。不要将令牌写入日志或聊天。

```sh
podman exec aevp-lite-portal python -c 'import json; print(json.load(open("artifacts/web/sessions.json"))["north"]["engineer"])'
```

在同一 Linux 主机上执行可选的最小信息采集，随后进入「环境就绪中心 → 刷新数据」。命令只提交 Linux 标识、架构、CPU 数、内存、rootless 标志和 Podman 版本。拒绝 rootful、架构不符、旧版本和额外字段。操作员提供的数据一小时后过期，不能授权现场操作。

```sh
podman info --format '{{.Host.OS}} {{.Host.Arch}} {{.Host.CPUs}} {{.Host.MemTotal}} {{.Host.Security.Rootless}} {{.Version.Version}}' | podman exec -i aevp-lite-portal python backend/appliance.py
```

核对数据库、工作目录、引擎、执行环境和三仓索引，导出就绪报告。在「快速开始」初始化 Lite。「安装评估」使用模拟授权和库存，在「集群部署」演练 Local。无需 ACM、GitOps 或 AAP。仅执行离线检查，结果为 NOT_TESTED。禁止输入客户凭据或挂载云端工作目录。

## 停止、恢复及移除

停止后可恢复同一 Pod，重新获取令牌并查看历史。先等待队列结束。数据库或引擎故障时查看对应组件日志，核对状态和摘要，禁止通过替换数据库或绕过审批恢复。

```sh
podman logs --tail 15 aevp-lite-pg16
podman logs --tail 15 aevp-lite-engine
podman logs --tail 15 aevp-lite-ee
podman pod stop aevp-lite
podman pod start aevp-lite
```

仅在确认演练结果已导出且可丢弃所有项目、数据库和密钥后，在原目录移除整个临时实例。此操作无法恢复，也不会清理任何外部云资源。

```sh
podman kube down aevp-lite.yaml
```
