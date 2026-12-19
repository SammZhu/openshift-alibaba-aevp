# 管理员签发执行前报告

返回[执行前核对](OPERATIONS.md#执行前核对)。默认演练无需报告。要复现全部检查，先按[项目控制台](OPERATIONS.md#项目控制台)安装依赖，在仓库根目录运行下列命令。回归使用合成镜像和临时 HTTPS 服务，不连接外部 AAP。

```sh
ansible-playbook -i localhost, verify-deployment.yml
```

以下为有受信输入时的管理员操作。签名机使用独立的 Ed25519 密钥。REPORT_KEY 为当前用户所有、0600 的未加密 PKCS#8 PEM 私钥路径。REPORT_TRUST 为接收方独立取得的公钥 PEM 路径。IMAGES_REPORT、AAP_REPORT 分别指向受控目录中尚不存在的输出文件。所有变量均使用无空格、无符号链接的绝对路径，文件不可供组或其他用户写入。令牌和私钥留在签名端，不放入仓库、命令行参数、报告或 Portal。

## 发行镜像与域内重建

IMAGE_MEDIA 指向只读介质，按 `云域/组件/` 分目录。每目录包含 Skopeo dir 的原始 manifest.json、以 64 位十六进制 SHA-256 命名的配置与层文件和可选 version。若批准的是多架构索引摘要，另放原始 index.json，manifest.json 必须是该索引中唯一匹配目标 Linux 架构的子清单。保留原始字节，不能在复制时重写清单。一次核对一个目标架构，与运行 Portal 的宿主架构分开。

IMAGE_POLICY 指向介质之外经独立审核的 JSON。以下为结构示例，替换全部占位符。platform 取 amd64 或 arm64，domains 可包含 public、apsara 或二者。每域必须列出全部六项，版本用下例中的固定值。审核人从可信发行渠道或本域重建记录取得摘要，禁止从待验介质直接生成信任清单。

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

公有云 CAPA、CSI Operator 及 CCM 需匹配三仓锁中的正式摘要。Apsara 三个重建镜像须使用不同于公有云的摘要，配置标签 org.opencontainers.image.revision 须对应锁定的源码提交。两个域同时检查时，ocp、core 与 plugin 须一致。脚本核验索引选择、清单、配置、层大小与内容摘要。版本声明与摘要的对应关系由受信策略提供。未展开完整 release payload，未覆盖全部 sidecar、构建来源证明或供应商签名。摘要或标签资料缺失时应补齐可信记录，不能推断已通过。

```sh
ansible-playbook -i localhost, readiness.yml -e readiness_action=images -e readiness_kind=images -e "readiness_policy=$IMAGE_POLICY" -e "image_media=$IMAGE_MEDIA" -e "readiness_report=$IMAGES_REPORT" -e "readiness_key=$REPORT_KEY" -e "readiness_trust=$REPORT_TRUST"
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

采集成功后自动验签。接收方按实际报告类型独立执行相应命令，核对 Verified、平台、域、时效与摘要。签名只覆盖策略指纹、域、平台、组合锁指纹与签发时间，不包含地址明文、令牌、控制器响应或镜像内容。保持两端时钟同步。失败时检查路径、权限、信任来源、介质和 API 字段，保留旧报告，改用新输出路径重新采集。

```sh
ansible-playbook -i localhost, readiness.yml -e readiness_action=verify -e readiness_kind=images -e "readiness_report=$IMAGES_REPORT" -e "readiness_trust=$REPORT_TRUST"
ansible-playbook -i localhost, readiness.yml -e readiness_action=verify -e readiness_kind=aap -e "readiness_report=$AAP_REPORT" -e "readiness_trust=$REPORT_TRUST"
```

回到[执行前核对](OPERATIONS.md#执行前核对)配置服务。无论报告状态，实机执行仍锁定，演练结果始终为 NOT_TESTED。
