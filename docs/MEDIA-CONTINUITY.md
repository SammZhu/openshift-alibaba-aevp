# 外部集群依赖与离线通知

供源码 Standalone 和 Operator 演练使用。本页为文件模式，输入是受信采集方导出的 JSON 文件，输出是本地订阅目录。ACM 模式、独立检查点、网关投递和恢复测量见[接入指南](MEDIA-ASSURANCE.md)。无需通过浏览器上传介质。尚未连接真实 ACM、企业消息网关或客户集群。Lite 四容器启动方式不变。

## 离线验收

从工程根目录按[回归前提](MEDIA-RECOVERY.md#回归入口)准备环境。以下命令使用合成数据，自动分配独立数据库和临时目录。

```sh
ansible-playbook -i localhost, verify-operator-media.yml
```

- 检查 `artifacts/media-benchmark.json`。自动化向事务内写入 25,000 条对象和对应访问记录，用 1,001 项安装图检查缺失项，读取库存、预览和累计值，随后回滚。四个进程争用同一租户锁，只允许一个当选。200 次并发命中须全部提交，累计值与全表复算一致。CI 留存同名测量文件。seedSeconds 和 readSeconds 供同环境比较，不能推算真实 RWX 的吞吐量。
- 负向用例覆盖重复签发、回放、同序号冲突、缺集群、错误租户、签名篡改、过期和审批后新增引用。投递测试模拟目录缺失、文件写入后数据库回滚、同一状态重复采样和恢复通知。
- [断电与接管演练](MEDIA-RECOVERY.md)另核对半写对象、旧库停机、双租户重建、签名与 Git 历史和重启后的权限。回归结束清理临时工作区。

## 准备来源和订阅

1. 管理员复制[配置示例](../backend/media-continuity.example.yml)到受控位置，将 CONTINUITY 指向该文件的绝对路径。按租户独立配置 feed.path、feed.trust 和 clusters。每个集群使用域名 public 或 apsara 加斜线和稳定的集群标识。精确列出全部集群，最多 4096 个。签发机与接收机可以分别指定本机路径，公钥和集群范围必须匹配。绝对路径不得经过符号链接。
2. 签发机预置租户独立的 Ed25519 PEM 私钥，权限 0600。接收机从独立渠道取得公钥。签发私钥不能交给 Portal。输出目录由签发用户独占，禁止其他用户写入。SOURCE 指向采集方复核过的 UTF-8 JSON，SIGNER 指向私钥文件。序号 REVISION 为该租户单调递增的正整数。签发器无法从摘要判断是否漏采了依赖层，首次接入和变更必须单独核验来源。
3. 每个集群都要列出完整维护和回滚版本、载荷、配套镜像及工具文件的 SHA-256，小写 64 位，不带前缀。未建立回滚基线时保持回收关闭，禁止用空列表替代。以下仅演示结构，摘要无实际意义。

```json
{
  "public/demo": {
    "maintenance": {"version":"4.20.5","digests":["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]},
    "rollback": {"version":"4.20.4","digests":["bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"]}
  },
  "apsara/lab": {
    "maintenance": {"version":"4.20.5","digests":["cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"]},
    "rollback": {"version":"4.20.4","digests":["dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"]}
  }
}
```

## 签发和启动

在受信准备机执行，签发端会先用公钥复验再原子替换 feed.path。签名文件最多 8 MiB，有效期一小时。到期前更新来源、递增序号并重新签发。跨机通过独立受控渠道将签名文件原子发布到接收端 feed.path，接收机无需原始输入或私钥。

```sh
ansible-playbook -i localhost, media-dependencies.yml -e "@$CONTINUITY" -e media_tenant=north \
  -e "cluster_source=$SOURCE" -e "cluster_signer=$SIGNER" -e "cluster_revision=$REVISION"
```

本页样例不配置独立检查点，已导入的摘要会受保护，但清理预览和回收会暂停。需要回收时，在配置中按[独立审批](MEDIA-ASSURANCE.md#采集与独立审批)添加 checkpoint 并由另一签名方批准。每次续签均须同步独立检查点。文件模式仍由采集方核实依赖完整性。

在接收机按[共享池指南](MEDIA-POOL.md#配置和启动)准备 POOL，初次接入保留 cleanup 为 false。预先准备由 Portal 运行用户拥有、权限 0700 的独立目录，将 spool 指向该目录。启动时 Ansible 创建每个订阅的私有子目录。若只接入清单，可同时省略 spool 和 subscriptions。切换前停止旧服务，所有副本使用同一份配置。

```sh
export POOL="$(pwd -P)/backend/media-pool.example.json"
ansible-playbook -i localhost, portal.yml -e "media_pool=$POOL" -e "@$CONTINUITY"
```

进入「版本与介质 → 共享容量与清理」，刷新查看外部清单版本、集群数、有效期和投递计数。每个调度副本约每 30 秒尝试一次采样。新清单通过验签后，外部引用与本地发现、冻结引用、人工清单取并集。超期、撤掉已导入的配置、同序号异文、降版、集群不全或尚未采纳新版均暂停回收，保留最近一次成功记录。仅续签且集群、版本和有序摘要列表均未变化时，采纳新签名后原审批仍有效。依赖变更后须重新申请清理，已入队校验失败也须重新申请。修复后发布更高序号并确认恢复事件。恢复旧库须先与独立签发方核对最新序号。另开终端停止。

```sh
ansible-playbook -i localhost, portal.yml -e portal_action=stop
```

## 投递与恢复

每个租户最多 16 个命名订阅，主题为 Water（水位）、Feed（清单）、Recovery（恢复及回收异常）和 Cleanup（回收完成）。订阅只匹配登记后的新事件。水位回到 Normal、清单由阻断恢复为 Verified 时分别发出 WaterRestored 和 FeedRestored。首次正常采样不发恢复通知。故障消息与恢复消息需按同一订阅接收。

事件写入 `spool/租户/订阅名/内容摘要.json`，包含格式、租户、订阅名、事件编号、类型、状态和时间。消费方只读取已发布的 JSON，保留原文件并按文件名去重。已投递表示本地文件已落盘，不表示外部用户已读。失败时从 5 秒开始退避至 320 秒，同一订阅按编号依次重试，其他订阅可继续。暂停订阅保留未投递项，恢复原名和主题后继续。切勿将原订阅名换给其他接收者。待投递持续增长时核对容量、路径和权限。本地目录模式的数据库事件、已发记录、文件和遗留暂存目录不自动清理，须纳入容量与保留计划。
