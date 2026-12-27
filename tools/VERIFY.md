# 独立离线验签

在支持 Ed25519 Web Crypto 和 DecompressionStream 的 Chrome 中直接打开 verify.html。通用版初始信任列表为空。通过独立渠道取得项目公钥的 DER SPKI SHA-256 指纹，点击「添加」，输入名称和指纹。可另选 PEM 交叉核对。信任列表按当前工具路径存放在浏览器本地，清除数据或更换路径后请重新核对。请从可信位置打开工具。

拖入一份 AEVP 应用交付签名 ZIP，核对签名来源、清单签名、文件完整性和项目名称。展开异常行查看预期和实际摘要。切换 HTML 或 JSON 后导出记录。未信任、签名无效或文件异常时，先联系交付方核对来源。工具不执行包内 HTML。签名有效不代表现场测试通过。导出的验签记录本身未签名。

支持 Portal 生成的平面 ZIP，最多 32 MiB、解压总计 64 MiB。不支持加密、目录、分卷或通用 ZIP 格式扩展。README.txt 为未签名说明，签名清单覆盖报告与五份 JSON。工具不提供在线吊销查询。

## 随 Portal 交付的项目版

工程验收或应用交付 → 交付验收，选择「打开验签工具」或「下载离线工具」。独立保存 AEVP-Verify.html，断网打开后拖入 ZIP。两处下载同一项目的相同文件，内置当前项目公钥，不含登录信息。请从独立渠道比对指纹，公钥轮换后复查信任列表。信任变更保存在浏览器中，不会改写 HTML。源码通用版见 backend/verify.html。

历史工程六文件 ZIP 需可信 PEM 和指纹。仅 receipt.json 的回执正文有签名。核对摘要、批次、尝试次数、结论、目标执行记录和冻结摘要字段，不能证明冻结清单原文完整。comparison.json 和 checks.json 仅检查数组格式。五份附件均未签名。无签名预览包不能通过。NOT_TESTED 表示现场未实测。

## 工程包 v2

重新下载新版工具。工程包保留 summary.json、comparison.json、checks.json、execution.json、frozen.json 和 receipt.json。与应用包共用 SHA256SUMS、manifest.sig、public.pem 和说明 README.txt。清单按文件字节签名，ZIP 时间戳、压缩方式及说明文件不在签名范围内。通过独立渠道核对公钥指纹后，确认六项完整和原始回执有效。历史包无清单，不能作为整包验签证据。如需整包签名，应从原项目重新导出，保留旧包。

## 恢复验证包

从备份与恢复重新下载工具。验证 recovery-v1 的 summary.html、backup.json、timeline.json、tables.json、scope.json、lifecycle.json。验签结论与数据一致性结论分开展示。核对独立取得的项目指纹，确认清单与六文件有效后再查看离线报告。报告不含数据库转储，不可用于还原数据库。

## 平台灾备演练

平台级备份验证成功后导出签名灾备报告，独立核对项目公钥指纹后用离线工具打开 ZIP。核对 summary.html、batch.json、stages.json、inventory.json、replica.json 和 readiness.json 六项。报告记录最近作业，不能替代备份。

### 加密迁移包

迁移包使用独立节点公钥，与六文件演练报告分开验证。先通过受信渠道从节点 portable.key 对应公钥取得 DER SHA-256 指纹。解压到隔离空目录，逐步执行，第一步指纹不一致或任何一步失败即停止。不得预先运行包内代码。

```sh
openssl pkey -pubin -in public.pem -outform DER | sha256sum
openssl pkeyutl -verify -pubin -inkey public.pem -rawin -in SHA256SUMS -sigfile manifest.sig
sha256sum -c SHA256SUMS
```

确认 payload.gpg、scan.json、recover.yml、README.txt 四项均通过，再按[可信工程 EE 入口](../docs/OPERATIONS.md#独立预检)预检。旧包中的宿主机命令仅供历史参考。

### 离线图形预检
从可信 Portal 的平台级备份下载本批次 HTML。断网后用 Chrome 打开，先从独立渠道比对公钥指纹。选择原始 portable.zip，签名、四项摘要、批次通过后，仅在可信离线页面输入口令。工具读取解密流并检查 12 个必需目录项，不执行包内代码。检查结束清空会话并关闭窗口。教学样包不计入真实验证。自查记录为未签名人工声明，不证明异地保管或实际接管。
维护者修改 backend/dr-offline.html 后运行 python3 tools/embed-dr.py 更新 app.js。固定模板中的批次和指纹在导出时由当前签名任务替换。

### 保管报告
从独立渠道取得 Portal 项目签名公钥的 DER SHA-256 指纹。使用已安装 cryptography 的 Python 环境，在工程根目录执行以下命令，替换报告路径、原始自查路径和指纹。与加密迁移包的节点密钥分别管理。

```sh
python3 tools/verify-custody.py report.json --source custody.json --fingerprint 项目公钥指纹
```

报告签名覆盖审批及版本记录。演练结论不证明实际分存。

从保管与复核底部下载 AEVP-Verify.html，在断网 Chrome 中核对独立可信指纹，选择 custody-drill-编号.json（演练）或 custody-编号.json（真实记录），勿选原始自查。旧版仅改版本号会提示无实质变化。相同工具可打开工程、应用、恢复验证、灾备演练 ZIP。加密恢复包仍使用专用解密工具。
