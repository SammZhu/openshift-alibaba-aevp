# OpenShift 版本与介质中心

从 Portal「版本与介质」选择公有云或 Apsara 及目标架构。先看目录来源、修订号和有效期，再核对工具、安装方式、CAPI、CSI、CCM 组合和介质报告。内置目录可直接演练。下面的可选流程由受信管理员执行，客户管理机只需 Podman。所有验收仍为 NOT_TESTED。

在 [Operator 介质演练](OPERATOR-MEDIA.md) 中还可查看已核验文件、远程清单和计划引用。签名目录的准入规则保持独立。按[载荷同步指南](MEDIA-SYNC.md)复用介质并检查缺口。

## 准备机

在仓库根目录使用项目的 Ansible 环境。以下示例要求 Bash、OpenSSL 支持 Ed25519、独立可写的绝对物理路径和可靠的 UTC 时钟。输入必须是普通文件，不可通过链接读取，避免组或其他用户写入。每次创建一个新工作区，已有输出不会覆盖。源码仓库和交付包都不应保存私钥或令牌。

```sh
umask 077
R="$(mktemp -d)"
R="$(cd "$R" && pwd -P)"
mkdir "$R/runtime" "$R/release-input"
ansible-playbook -i localhost, verify-releases.yml
```

### 联网发现与企业镜像仓库

完全离线可跳过本节。联网需明确指定 allow_network，先确认管理员批准的目的主机、CA 和出站策略。以下为只读获取 [OpenShift 更新图](https://access.redhat.com/solutions/4641971) 的示例，接受 stable、fast、eus、candidate 通道名，实际可用性取决于服务端。可指定 graph_origin 和 source_ca 访问兼容 HTTPS 服务。每个通道与架构用独立文件，同一版本和架构只保留一条。只提取本次版本系列的正式补丁号和摘要，不解析升级边或推荐升级路径。

```sh
ansible-playbook -i localhost, releases.yml -e release_action=graph -e allow_network=true \
  -e channel=stable-4.20 -e target_arch=amd64 -e "release_output=$R/graph.json"
```

在 $R/registry.json 写入经独立审核的来源，替换示例主机、仓库和完整 SHA-256。公有云核对发行来源，Apsara 重建包另按[签名来源证明](READINESS.md)审核。不得将发现结果直接视为批准。只接收主机及可选端口，无前缀路径、URL 凭据、查询参数或重定向。

```json
{"origin":"https://registry.example.com","repository":"ocp/release","domain":"public","version":"4.20.50","arch":"amd64","digest":"sha256:<64位小写十六进制>"}
```

准备 PEM 格式的 ca.pem 和仅含短期只读 Bearer 的 token 文件，令牌权限 0600 且归当前账号。系统信任或匿名仓库可分别省略对应参数。[OCI Distribution](https://github.com/opencontainers/distribution-spec/blob/main/spec.md) 适配仅 GET 摘要指定的清单、唯一 Linux 平台子清单及配置 blob，校验摘要、引用大小、平台和已有版本标签。未标版本时版本取自审批输入。没有动态换取令牌、跟随对象存储重定向或拉取层的能力。镜像层、Payload 和来源证明仍须走 readiness.yml。

```sh
ansible-playbook -i localhost, releases.yml -e release_action=registry -e allow_network=true \
  -e "registry_policy=$R/registry.json" -e "source_ca=$R/ca.pem" -e "bearer_file=$R/token" \
  -e "release_output=$R/mirror.json"
```

## 审核和签发

管理员按[策略](../backend/release-policy.json)与[工具锁](../backend/ocp-tools.json)维护两个 JSON 副本。新增版本时两者键必须一致，保留在用版本，核对每个架构的 oc 与 openshift-install 归档、程序 SHA-256 以及随包 kubectl 实际版本。新增版本须独立验证工具和上游适配，不能复制其他版本摘要。使用 `-e "compatibility=$R/policy.json" -e "tool_catalog=$R/tools.json"` 指定副本。最多 32 个版本，策略锁绑定当前三仓组合文件的字节摘要，变更组合须重新评审并构建。默认策略仅供离线模拟，未声明厂商支持周期。

| 配置 | 准入行为 |
| --- | --- |
| Active、Deprecated | 允许演练，后者提示即将退役 |
| Blocked、Retired | 禁止新计划及原计划继续派发，不自动删除缓存 |
| warnAt、retireAt | Unix 秒，均为 0 表示无自动期限。否则须依次递增，到点预警和退役 |
| targets、domains | amd64 或 arm64，public 或 apsara。公有云支持 Agent-based 和 Assisted，Apsara 仅 Agent-based。真实交接只支持 AMD64 |
| mirrors | 为空时不要求仓库核验。一旦提供，须覆盖每个选用的版本、目标架构和域，并与已有签名报告一致 |

以下示例完全离线。若前两步均成功，可在 assemble 命令末尾追加 `-e "{\"graphs\":[\"$R/graph.json\"],\"mirrors\":[\"$R/mirror.json\"]}"`。发行候选只展示，不自动扩展工具锁。默认目录有效期七天，可用 validity_seconds 调整，最长三十天。sequence 按发布递增。

```sh
ansible-playbook -i localhost, releases.yml -e release_action=assemble -e sequence=1 \
  -e "release_output=$R/draft.json"
python3 -m json.tool "$R/draft.json"
```

复核草案后由签发方操作。下面的临时密钥仅供首次隔离演练使用。正式维护须使用原有受保护密钥，通过独立渠道确认公钥及指纹。不要从未验证的介质直接建立信任。

```sh
openssl genpkey -algorithm ED25519 -out "$R/sign.key"
openssl pkey -in "$R/sign.key" -pubout -out "$R/release-input/trust.pem"
ansible-playbook -i localhost, releases.yml -e release_action=sign -e "release_draft=$R/draft.json" \
  -e "signing_key=$R/sign.key" -e "release_output=$R/release-input/catalog.json"
chmod 755 "$R/release-input"
chmod 644 "$R/release-input/"*
ansible-playbook -i localhost, releases.yml -e release_action=verify \
  -e "release_packet=$R/release-input/catalog.json" -e "release_trust=$R/release-input/trust.pem"
```

## 离线交接与恢复

仅传递已核对的 release-input 目录和所选归档。按**执行机架构**选择工具。下例如需联网下载，在 ocp-media.yml 命令末尾追加 `-e fetch_tools=true`，否则只使用已有 artifacts/ocp/4.20.50/amd64 文件或本地已核验的对象。首次导入会写入[准备机缓存](MEDIA-CACHE.md)，介质集引用须在两份归档均核验后建立。此步骤不会下载完整发行载荷。

```sh
ansible-playbook -i localhost, ocp-media.yml -e ocp=4.20.50 -e tool_arch=amd64 \
  -e "release_packet=$R/release-input/catalog.json" -e "release_trust=$R/release-input/trust.pem"
```

Lite 按[随包指南](../lite/README.md#导入已批准的目录)先导入目录、再导入工具。源码运行、准备机验收和现场复核须使用同一份签名目录，在启动 Portal 或执行 readiness.yml、现场冻结前设置以下环境。单独指定 AEVP_EE_IMAGE 的无挂载沙盒仅支持内置目录。AAP 当前验证模拟工作流，暂无远端同步。

```sh
ansible-playbook -i localhost, releases.yml -e release_action=import -e "release_home=$R/runtime" \
  -e "release_packet=$R/release-input/catalog.json" -e "release_trust=$R/release-input/trust.pem"
export AEVP_RELEASE_HOME="$R/runtime" AEVP_RELEASE_REQUIRED=1
```

首次导入固定信任公钥。相同内容重复导入不改变状态，拒绝同号不同内容、旧序号和更早签发时间。请保全目录卷和信任记录，空卷默认启用内置目录，要求外部策略时在 Portal 和 EE 同时设置 AEVP_RELEASE_REQUIRED=1。验签失败或过期时暂停部署。过期后可用原公钥和更高序号续签。损坏时停用服务，从受信备份恢复最新目录和公钥，核对独立发布记录后重新启动。回退策略也要以更高序号重新审核签发。版本更新或阶段切换后刷新、复算并重新审批。不可通过清空卷绕过策略。自动密钥轮换、防管理员回滚以及实机生命周期验收尚待实施。
