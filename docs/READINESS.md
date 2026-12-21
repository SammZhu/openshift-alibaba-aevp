# 管理员签发执行前报告

返回[执行前核对](OPERATIONS.md#执行前核对)。默认演练无需报告。要复现全部检查，先按[项目控制台](OPERATIONS.md#项目控制台)安装依赖，在仓库根目录运行下列命令。回归使用合成镜像和临时 HTTPS 服务，不连接外部 AAP。

```sh
ansible-playbook -i localhost, verify-deployment.yml
```

以下为有受信输入时的管理员操作。核验 release 文件布局可参考 [OpenShift Cluster Version Operator 的 payload 定义](https://github.com/openshift/cluster-version-operator/blob/main/pkg/payload/payload.go)。签名机使用独立的 Ed25519 密钥。REPORT_KEY 为当前用户所有、0600 的未加密 PKCS#8 PEM 私钥路径。REPORT_TRUST 为接收方独立取得的公钥 PEM 路径。IMAGES_REPORT、AAP_REPORT 分别指向受控目录中尚不存在的输出文件。所有变量均使用无空格、无符号链接的绝对路径，文件不可供组或其他用户写入。令牌和私钥留在签名端，不放入仓库、命令行参数、报告或 Portal。

## 基础六项检查

IMAGE_MEDIA 指向只读介质，按 `云域/组件/` 分目录。每目录包含 Skopeo dir 的原始 manifest.json、以 64 位十六进制 SHA-256 命名的配置与层文件和可选 version。若批准的是多架构索引摘要，另放原始 index.json，manifest.json 必须是该索引中唯一匹配目标 Linux 架构的子清单。保留原始字节，不能在复制时重写清单。一次核对一个目标架构，与运行 Portal 的宿主架构分开。

IMAGE_POLICY 指向介质之外经独立审核的 JSON。以下为结构示例，替换全部占位符。platform 取 amd64 或 arm64，domains 可包含 public、apsara 或二者。每域必须列出全部六项，ocp 取所选发行版本，其他组件使用下例的锁定版本。审核人从可信发行渠道或本域重建记录取得摘要，禁止从待验介质直接生成信任清单。

```json
{
  "platform": "amd64",
  "domains": {
    "apsara": {
      "ocp": {"version":"4.20.50","digest":"sha256:<release>"},
      "core": {"version":"v1.12.7","digest":"sha256:<capi-core>"},
      "plugin": {"version":"v1.35.3","digest":"sha256:<csi-plugin>"},
      "capa": {"version":"v0.1.26","digest":"sha256:<rebuilt-capa>"},
      "csi": {"version":"v0.1.16","digest":"sha256:<rebuilt-operator>"},
      "ccm": {"version":"v2.14.0","digest":"sha256:<rebuilt-ccm>"}
    }
  }
}
```

公有云 CAPA、CSI Operator 及 CCM 需匹配三仓锁中的正式摘要。Apsara 三个重建镜像须使用不同于公有云的摘要，配置标签 org.opencontainers.image.revision 须对应锁定的源码提交。两个域同时检查时，core 与 plugin 须一致，ocp 按目标域独立核对。一个报告中每域仅可绑定一个 OCP 版本。脚本核验索引选择、清单、配置、层大小与内容摘要。版本声明与摘要的对应关系由受信策略提供。基础检查不展开 release payload，不含 sidecar、重建签名或供应商签名。摘要或标签资料缺失时应补齐可信记录，不能推断已通过。

```sh
ansible-playbook -i localhost, readiness.yml -e readiness_action=images -e readiness_kind=images -e "readiness_policy=$IMAGE_POLICY" -e "image_media=$IMAGE_MEDIA" -e "readiness_report=$IMAGES_REPORT" -e "readiness_key=$REPORT_KEY" -e "readiness_trust=$REPORT_TRUST"
```

## 完整发行内容与配套镜像

[多集群批次](MEDIA-BATCH.md)需要同一份报告和配套索引。新签发的 Apsara 索引还包括三份重建证明文件及长度，旧索引可继续单项复核，批次还原前重新签发。需要在向导中估算空间时，按[载荷同步指南](MEDIA-SYNC.md)同时生成并复核独立签名索引。仅使用下列基础报告时先清除 AEVP_MEDIA_INDEX，避免串用历史索引。

选用 payload 时替代基础 images 报告。沿用上方六项 JSON 结构，给每个域的对象再加八项，每项仍为 version 和 digest。bundle 与 catalog 均填 v0.1.16，摘要来自[配套锁](../fixtures/companion-lock.json)。另外填入同一锁的六个 sidecar 名称与版本，以及独立审核的摘要。双域中的八项须一致。每域目录只放这 14 个镜像目录、payload 子目录和专有云独有的 provenance 子目录。

1. 保留所选版本的原始 OCP release 清单及所有层。上例 4.20.50 为演练样例。策略中的版本必须出现在[当前有效目录](RELEASES.md)，外部目录需先导入并设置 AEVP_RELEASE_HOME，并与各域的安装选择、目标平台及签名报告一致。新镜像和载荷报告绑定每个域的发行摘要。旧格式须重新生成。使用企业仓库时还要与已审核的索引或清单摘要一致。检查从 release-manifests/release-metadata 和 image-references 读取版本与 ImageStream，核对所有 spec.tags。每个 tag 对应 `payload/<tag 名>/` 的 Skopeo dir，保留原始摘要。安装介质需只读并在检查期间保持不变。缺失、多余、重复、平台不符、漂移或含外部层地址均拒绝。
2. 支持 Linux amd64 或 arm64 的单个平台，release 层为 tar 或 gzip tar，元数据为 JSON。拒绝重写、删除或链接替换元数据。此处完整性指受信 release 引用的全部镜像及 13 项固定配套镜像。没有验证 Red Hat 发行方签名、未做镜像可启动性测试，不包括可选 OADP 或任意客户扩展。不同介质格式或不可用平台应停止核验。
3. Apsara 的 provenance 目录仅放 capa.json、csi.json、ccm.json。由受信构建系统提供，外层为 `{"body":{...},"signature":"<十六进制 Ed25519 签名>"}`。签名覆盖按键排序、无空格的紧凑 JSON body 字节。以下为 CAPA 示例。其他两项 component 分别为 csi、ccm，repository 分别为 alibaba-cloud-csi-operator、cloud-provider-alibaba-cloud。revision 分别为 40e316a66c682b6e60788f6547e575220d5b0535、2d9b5dc04b7c050e8cb321c698f78464640d9484。version 与 digest 和对应策略一致。签名声明的源码归属还需核实构建系统信任与实际产物。

```json
{"format":"aevp-rebuild/v1","builder":"site-builder","component":"capa","domain":"apsara","repository":"openshift-capi-alicloud","revision":"d7c3e779f02b1e78f9741e9726fb0f810fbdca95","platform":"amd64","version":"v0.1.26","digest":"sha256:<rebuilt-capa>"}
```

使用前文的 IMAGE_POLICY、IMAGE_MEDIA、REPORT_KEY、REPORT_TRUST，指定全新 PAYLOAD_REPORT 路径。BUILD_TRUST 为介质之外的独立构建公钥 PEM，不能与报告签名密钥相同。BUILDER 为经审核的构建身份。仅含 public 时省略最后两个构建参数。接收方执行第二条命令，核对已验证域、架构、引用数量、清单和重建签名者摘要。

```sh
ansible-playbook -i localhost, readiness.yml -e readiness_action=payload -e readiness_kind=payload -e "readiness_policy=$IMAGE_POLICY" -e "image_media=$IMAGE_MEDIA" -e "readiness_report=$PAYLOAD_REPORT" -e "readiness_key=$REPORT_KEY" -e "readiness_trust=$REPORT_TRUST" -e "build_trust=$BUILD_TRUST" -e "build_identity=$BUILDER"
ansible-playbook -i localhost, readiness.yml -e readiness_action=verify -e readiness_kind=payload -e "readiness_report=$PAYLOAD_REPORT" -e "readiness_trust=$REPORT_TRUST"
unset AEVP_IMAGES_REPORT
export AEVP_READINESS_TRUST="$REPORT_TRUST" AEVP_PAYLOAD_REPORT="$PAYLOAD_REPORT"
ansible-playbook -i localhost, portal.yml
```

## 只读调度检查

仅在获授权时连接指定控制器。AAP_POLICY 是由管理方审核、限制写权限的 JSON。AAP_TOKEN_FILE 指向当前用户所有、0600 的只读访问令牌文件，AAP_CA 为受信 CA 的 PEM 路径。核对目标主机和令牌适用范围。示意中的 ID 和地址须替换为现场值。

```json
{
  "origin":"https://controller.example.test",
  "platform":"gateway",
  "domains":{"public":{
    "workflow":41,"job":4,"inventory":5,"credential":6,"group":7,
    "project":8,"ee":9,"image":"registry.example.test/ee@sha256:<digest>","playbook":"site.yml"
  }}
}
```

gateway 使用 /api/controller/v2/，controller 使用 /api/v2/。客户端只发 GET，验证主机名与 TLS，不跟随重定向。仅接受一个审批节点成功后进入一个作业节点的工作流。核对模板库存、单分片、禁止并发与启动提示、无计划任务、固定凭据与实例组、关闭组回退、项目提交与 EE 镜像。双域时工作流、作业模板、库存、凭据、实例组须分离。返回分页、字段缺失或策略不符时不签发通过报告。兼容性以现场 API 为准，权限、节点覆盖参数和完整作业行为仍需独立审查。现场编号不会替换 Portal 模拟器的模板。

```sh
ansible-playbook -i localhost, readiness.yml -e readiness_action=aap -e readiness_kind=aap -e "readiness_policy=$AAP_POLICY" -e "aap_token_file=$AAP_TOKEN_FILE" -e "aap_ca=$AAP_CA" -e "readiness_report=$AAP_REPORT" -e "readiness_key=$REPORT_KEY" -e "readiness_trust=$REPORT_TRUST"
```

## 接收方复验

采集成功后自动验签。接收方按实际报告类型独立执行相应命令，核对 Verified、平台、域、时效与摘要。签名覆盖策略指纹、域、平台、组合锁指纹与签发时间，images 和 payload 报告均绑定各域 OCP 版本，payload 还绑定配套锁和逐域摘要，不包含地址明文、令牌、控制器响应或镜像内容。保持两端时钟同步。失败时检查路径、权限、信任来源、介质和 API 字段，保留旧报告，改用新输出路径重新采集。

```sh
ansible-playbook -i localhost, readiness.yml -e readiness_action=verify -e readiness_kind=images -e "readiness_report=$IMAGES_REPORT" -e "readiness_trust=$REPORT_TRUST"
ansible-playbook -i localhost, readiness.yml -e readiness_action=verify -e readiness_kind=aap -e "readiness_report=$AAP_REPORT" -e "readiness_trust=$REPORT_TRUST"
```

回到[执行前核对](OPERATIONS.md#执行前核对)配置服务。无论报告状态，实机执行仍锁定，演练结果始终为 NOT_TESTED。
