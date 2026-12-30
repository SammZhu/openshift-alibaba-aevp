# 独立保管与异地恢复

## 当前范围

本地演练只接受合成数据。它使用同一台 Mac 的 Podman VM，容器网络模拟两个节点，另用无网络仓库容器和命名卷模拟第三地存储。仅在测试控制进程存活期间提供独立浏览器工作台。禁止录入真实凭据或手机验证码。独立 TOTP 测试身份与 Portal 登录绑定隔离。

在[隔离回归](CLOUD-REGISTRATION.md#隔离回归入口)指定的一次性工作区中，从仓库根运行以下命令，替代原先的单条双角色回归。另需空闲 49189、未占用的 aevp-site-test 与 aevp-custody-site-lab。每次必须使用新库、新目录和新的安全 Pod。

```sh
ansible-playbook -i localhost, tests/bao/lab.yml --skip-tags browser
ansible-playbook -i localhost, tests/bao/site.yml
ansible-playbook -i localhost, tests/bao/regress.yml
```

复核员保存合成样本后，工程师仅能申请使用。独立保管员通过安全域核验后批准一次。紧急撤销阻止后续使用，不能中断已执行的任务或撤销云密钥。解封需要 A、B 各提交一次，第三份只模拟离线保留。恢复先由一席发起，再由另一席于 120 秒内确认。恢复流程在写入前校验加密包，清除当前授权，验证测试数据和解密能力。演练后按原指南清理临时 Pod，另移除本次测试仓库容器；保留卷直到恢复验证完成，实验卷和恢复材料不可用于生产。

## 物理部署设计（未部署）

| 管理域 | 容器与存储 | 允许的路径 |
|---|---|---|
| A · Portal | Web、数据库、无密钥边缘客户端 | 客户端持独立证书向 B:9443 提交受限操作，不挂载容器管理套接字 |
| B · 安全节点 | 独立保管入口、授权服务、OpenBao Raft 持久卷、受控任务代理 | 保管员仅通过管理网 HTTPS 进入 B；8200 只对本机受控服务；B 主动推送密文至异地 |
| 既有异地仓库 | 独立账号、版本锁定、异地介质 | 接受只追加的加密快照，恢复使用另一只读身份，不提供解封材料 |

复制 deploy/custody/inventory.example.yml 到本地非版本控制目录，按各自运维域分别配置身份。以下仅是只读预检，下文另有 B 节点封存启动入口。

```sh
ansible-playbook -i /path/to/private-inventory.yml deploy/custody/preflight.yml --check
```

预检只比较主机身份、Rootless Podman、SELinux 和磁盘，不证明管理员独立。正式部署前逐项验收：

1. 两节点分别由不同人员维护，独立证书、镜像签名和管理权限。测试控制机不能继续持有全部宿主机执行权。B 使用独立站点和受信录入页面，禁止 A 分发凭据输入脚本。
2. 使用独立的保管员绑定与恢复流程。三个持有人分开保管分片，每次手动提交，禁止像测试那样由同一进程加载。分开管理解封、备份、恢复令牌和密钥。B 管理员仍能接触运行中的代理，需要更强隔离时另行配置机密执行或外部签名服务。
3. B 以独立卷持久化 Raft、审计和授权代次。跨站使用受认证传输、独立索引签名、不可变对象版本及外部密钥托管。实验使用宿主机临时密钥文件与本地转运，不满足此项。
4. 恢复时停止新请求、排空作业、双人选定归档、校验签名和版本，在干净节点演练替换，重新解封、废止旧授权和令牌，并核对新代次。失败保持封锁。禁止从快照恢复旧审批。独立记录拒绝事件并定期核对恢复时间和数据损失窗口。

## 预置检查

在各组私有清单定义 `custody_images` 为审核过的离线镜像摘要列表，每项为仓库名加 @sha256 和完整摘要。预置剧本先检查独立身份、镜像存在性与空目录，再规划各域独立目录。仅在授权的隔离主机做检查，禁止直接执行实验镜像。以下入口目前仅做过语法验证。

```sh
ansible-playbook -i /path/to/private-inventory.yml deploy/custody/stage.yml --check
```

A 只允许边缘客户端证书，B 分设 raft、audit、gateway 和 desk 路径，仓库分设 objects 和 manifests。正式服务应以固定摘要、独立服务账号、只读根文件系统、SELinux 私有挂载和受限网络启动。尚未提供生产网关、保管台和边缘服务联调入口。演练用的宿主机控制器及独立测试域不能替代生产认证。实验仅展示最近恢复点，密钥与索引须与仓库卷共同保留才能恢复。

## B 节点首次启动（尚未现场验证）

从仓库根执行。先在隔离机使用已缓存的 quay.io/openbao/openbao:2.7.4 和 OpenSSL 3 验证模板。仅使用临时卷、测试证书和合成分片，同一控制器持有全部材料，禁止用于正式解封。

```sh
ansible-playbook -i localhost, deploy/custody/smoke.yml
```

三域预检和 stage 检查通过后，经各域授权执行上述 stage 命令去掉 --check，仅用于空目录。正式 B 由独立管理端执行 bootstrap。使用 RHEL 9 rootless Quadlet、已启用 linger 的专用用户、禁用 swap、无其他进程占用 8200。清单中 bao_image 必须在 custody_images 内，预先独立验证签名并确保镜像内有 /usr/bin/bao。B 本地在 ~/.local/share/aevp-custody 的 tls 放 server.pem（含 IP SAN 127.0.0.1）、server.key、clients.pem，在 probe 放 ca.pem、client.pem、client.key。文件 0600，目录 0700。使用独立客户端及服务端证书。仅在站点、独立管理员及备份凭据核实后将 custody_site_reviewed 和 custody_backup_verified 设为 true。这是人工声明。

```sh
ansible-playbook -i /path/to/security-only.yml deploy/custody/bootstrap.yml --check
ansible-playbook -i /path/to/security-only.yml deploy/custody/bootstrap.yml
```

仅针对 security_node 新空卷，拒绝覆盖。预期未初始化、封存、无证书拒绝。探测失败停服务并禁用新单元，保留数据供检查。启动阶段仅在可信隔离主机进行，初始化接口须限制访问。正式初始化、分片分别交付、审计启用、撤销初始令牌、代理接入及异地恢复仍需独立执行与验收。禁止将分片写入清单。切换前继续使用原 Portal。

## Lite 单机首次封存启动

此入口只部署 OpenBao 存储层。正式 Portal 未切换凭据源。禁止将测试控制器部署到正式节点。单机管理员仍有控制运行环境的能力。

在仓库根运行。控制端私有变量文件设置 lite_transport 为已验证主机指纹、以非特权身份从标准输入运行 bash -s 的 SSH 命令，禁止包含口令。lite_backup 为该节点 ~/aevp-p0-lab 下由现场备份流程生成的 custody-pre. 加八位字母数字目录名，内含 manifest。该入口适用于当前实验布局。先准备 RHEL 9 x86_64、rootless Podman、linger、无交换空间、SELinux Enforcing、已缓存的剧本固定摘要和空闲回环端口 8200。

```sh
ansible-playbook -i localhost, deploy/custody/lite.yml -e @/path/to/private-lite.yml --check
ansible-playbook -i localhost, deploy/custody/lite.yml -e @/path/to/private-lite.yml
```

重复部署遇到已有目录或容器应停止。单元 aevp-bao.service，状态目录 ~/.local/share/aevp-lite。检查 systemctl --user is-active aevp-bao 和 podman port aevp-bao。首次启动后重启服务核对封存。现场自签叶证书一年有效，签发私钥在生成后删除，到期前整体轮换信任链，另行准备代理身份。回退可用 systemctl --user stop aevp-bao，将新建的 ~/.config/containers/systemd/aevp-bao.container 移出单元目录后执行 systemctl --user daemon-reload，保留数据。正式初始化前按 [OpenBao 初始化文档](https://openbao.org/docs/commands/operator/init/) 核实三个独立分片接收人及管理令牌接收人的公钥。禁止借用测试分片。后续独立节点仍走三域预检，切换需验证快照、重新解封、撤销和代理身份，不直接复制运行目录。

## 首次初始化图形演练

仅适用于隔离测试机。按上文隔离回归入口准备 Python、Chrome 与 Podman 镜像，PGHOST 指向空白 /tmp/aevp-cloud- 前缀的私有临时目录。独占 49189、aevp-init-raft、aevp-key-private 和实验 Pod。不要与工作台测试共用容器。从仓库根执行以下命令。

```sh
ansible-playbook -i localhost, tests/bao/wizard.yml --skip-tags browser
PYTHONPATH=backend python -m unittest discover -s tests/bao
```

这里跳过旧版自动初始化后的 Portal 浏览器任务，新向导仍会启动 Chrome。三个独立临时席位分别设置口令，下载并重新导入加密分片。A、B 首次解封，重启 OpenBao 容器后 A、C 再次解封。结束后按增强模拟步骤移除本轮容器与网络，并仅移除刚刚创建的 aevp-init-raft 测试卷。随后用全新临时数据库按上文运行独立工作台回归。不要在真实节点运行这些测试。

两套测试独立运行。向导的临时代理在完成初始化前集中持有分片、初始令牌，处理输入口令，控制机能访问运行时材料。代理中途丢失可能无法继续初始化。独立工作台使用另一套模拟分片。当前没有跨工作台移交、生产身份注册、分片独立直投或整机中断恢复保证。不得用于正式初始化。

## OpenPGP 接收人与审批

三名分片接收人和初始令牌接收人各自独立生成 RSA 3072 位或更长的加密密钥。仅交付导出的公钥，各自离线保存私钥备份并验证解密。通过第二渠道核对完整主密钥指纹。不要上传私钥、验证码或解封材料。

当前实验节点在“个人设置 → 身份安全 → 核对接收人”读取四份公钥指纹，必须使用 FreeOTP 会话。工程师提交，复核员独立确认后可以批准或撤销。送审起 15 分钟失效。尚未配置时显示等待公钥。批准仅适用于该清单。两个角色由同一人持有时无法证明人员独立。

现场管理员需将 A、B、C、admin 四个键及对应的大写 40 位主指纹写入 Portal 私有 .login/recipients.json，在安全侧 delivery 目录配置同名 .gpg 公钥。加密助手必须通过只读路径读取同一份审批记录和指纹清单。当前未接通该路径，禁止直接执行初始化。助手只保存密文。密文持久化后可重读，若请求结果不确定且密文未落盘，保持阻断并交由独立人员复核，禁止重复初始化或清除 Raft。未实现已丢失响应的自动找回。尚不能用演练工作台接收正式材料。

在带 GnuPG 的 Mac Podman VM 和预缓存镜像环境，从仓库根运行离线集成测试。测试通过本机回环临时端口访问一次性实例。

```sh
ansible-playbook -i localhost, tests/bao/pgp.yml
```

在已迁移的独立空白实验数据库环境中，按隔离回归入口设置 PGHOST，释放 49187，执行以下命令。测试只允许使用新建目录和临时绑定。

```sh
ansible-playbook -i localhost, tests/bao/roles.yml
```

## Lite 安全保管只读入口

工程师从平台管理中心、复核员从个人设置进入「安全保管」，也可从身份安全进入。要求 north 对应角色 FreeOTP 会话。当前实验节点通过用户级 aevp-bao-status.timer 每 15 秒启动 status.py，使用既有本地探测证书访问健康与封存状态，投递白名单字段。接口拒绝超过 40 秒的快照。暂停时页面保留上次采样，按采样时间判断新鲜度。已初始化时清单只读。状态文件不构成初始化授权，不能用来决定再次初始化。独立保管员操作仍在 Portal 外。现场热更新需在更换容器时重新部署。

隔离组件验证需要安装 Playwright 与 Chrome，从仓库根运行 `ansible-playbook -i localhost, tests/bao/desk.yml`。使用模拟状态，无真实身份或解封材料。

## 双席断网演练

仅在 Mac 隔离环境使用。预装 GPG Suite、Ansible、Python cryptography 和 Playwright、Chrome、Podman VM，确保 49189 空闲，已有 quay.io/openbao/openbao:2.7.4、localhost/bao-agent:lab、localhost/aevp-install-ee:dev。仓库根执行

```sh
ansible-playbook -i localhost, tests/bao/quorum.yml
```

测试创建无外部网络的临时 Pod 和本机回环工作台。两个 Chrome 上下文使用临时 TOTP 身份，每步需不同席位确认。临时钥匙环生成四把无口令测试密钥，导出流分别用独立的临时 AES-GCM 密钥加密，绑定席位及指纹，验证错误绑定被拒后恢复到新目录。包密钥仅在测试内存中，退出后无法用于长期恢复。随后，对比公钥并解密本次初始化密文。仅测试数据允许这样处理。控制进程可接触合成材料，不具备人员、物理介质或宿主机管理员隔离。安装 EE 仅运行随机挑战，未调用云接口。退出时清理临时 Pod 和钥匙环。验收覆盖审计抽查、限制路径、拒绝写入、单次授权和容器重启。演练结果不能授权正式撤销或整机重启。

正式迁移前，分别在每位持有人的可信设备导出受强口令保护的密钥备份，使用分离的加密介质保管。用独立空钥匙环恢复，断开原钥匙环后对照完整指纹与加密子密钥，使用无敏感内容的随机挑战验证。不得从工作台上传私钥。核验离线副本、审计持久化与轮转、恢复快照和替代管理身份后，再独立确认撤销及维护窗口。不要把三份分片与令牌恢复材料集中备份到同一介质。

## Lite 工作台集成与验证

从 Portal 根目录运行 `ansible-playbook -i localhost, tests/bao/integrated.yml`。控制端 Python 需安装后端依赖与 Playwright，本机需有 Chrome。可设置 AEVP_SHOTS 为已有截图目录。使用临时绑定、模拟工作区、通知和节点状态，真实登录与保管处理器。此入口不修改正式环境。

工程师从平台管理中心进入安全保管，复核员从个人设置进入。使用各自业务 FreeOTP 登录，再以独立保管席动态码核验。保管席不由业务角色自动授予。A、B 均可发起安全检查，仅发起席可取消，另一席点击刷新检查并在 120 秒内复核。席位会话最多 5 分钟，同一业务会话仅允许一个席位。退出保管席后仍保留业务会话。节点自动刷新仅刷新状态。复核只核对活动状态及审计文件的存在、非空和访问模式，不验证审计连续性，不签发管理令牌。

Portal 默认连接 /run/aevp-control/desk.sock。部署前在 Lite 操作员目录 .local/share/aevp-lite 下创建专用 desk-ipc 目录，授予 Portal 映射 UID 读取与遍历权限，Portal 只读挂载此目录。保管服务设置 AEVP_DESK_SOCKET 为该目录下 desk.sock 的宿主机绝对路径，AEVP_DESK_UID 为映射 UID。SELinux 强制模式下在 control 目录同时安装 live.py 与 relay.py，设置 AEVP_DESK_PORTAL 为 Portal 容器名、AEVP_DESK_IMAGE 为已验证的本地 Portal 镜像 ID。服务启动无网络的 aevp-desk-relay，沿用 Portal 安全类别，用标准管道转发限定请求。服务停止时清理该转发容器。必须先启动 Portal，切换镜像后重新核对 UID 与标签并重启保管服务。不要挂载保管数据库、包装密钥或审计目录。正式切换时停止旧 HTTP 服务和对应转发，保留原 control.db 和 wrap.pem。不要同时启用两个实例。服务仍需原工作目录读取探测证书和审计文件。统一入口信任 Portal 的脚本和转发进程，同源脚本或宿主机管理员失陷超出本方案防护范围。

Mac 备份工具仅用于本次个人实验，需支持 diskutil image create blank 的 macOS、GPG Suite 及 Ansible。仓库根运行 `ansible-playbook -i localhost, deploy/custody/mac-images.yml` 创建四个空映像，已有文件跳过。使用包含 recipients 映射（A、B、C、admin 四份已审批完整主指纹）的本地私有清单，执行 `ansible-playbook -i localhost, deploy/custody/mac-restore.yml -e @recipients.yml` 完成导出和恢复验证，创建空映像本身不代表备份完成。每个映像只放对应的密钥备份。映像解锁期间应避免其他不受信任进程访问。映像和原件同盘，仍需分开保存到独立介质。

已完成独立身份配置且本机已收到绑定密文时，安装 Xcode 命令行工具后运行 `ansible-playbook -i localhost, deploy/custody/scan.yml` 本机查看二维码。可加 `-e seat=A` 或 `-e seat=B` 单独显示。重新打开同一份绑定材料不会轮换身份。不要上传密文、二维码或私钥。工作台正式双席登录验收通过前，请保留所有恢复材料。

## Lite 合成样本取用验证

正式节点上使用独立 KV v2 和 AppRole 挂载 aevp-probe。read.hcl 仅允许读取 north 的 probe 数据。SecretID 限一次、90 秒，令牌限一次、60 秒，不附默认策略。首次配置只在不存在同名挂载和策略时执行，失败后先检查已创建项，不覆盖旧配置。节点本地配置助手仅由私有 Ansible 清单调用。不要把初始令牌写入命令行、变量文件或浏览器。

独立复验使用本地保管操作清单 issue-now.yml，签发助手核对策略与次数，代理子进程只接收一次性票据，镜像按已核验 ID 启动。EE 无网络，不挂载外部目录，标准输入仅接收随机样本，输出为挑战响应。审计核对请求和拒绝记录。安全检查复核不授权自动签发。签发仍需受控管理身份，尚未接入业务凭据或后台调度。Lite 宿主机管理员不在隔离范围内。

## Lite 独立签发及长任务离线核验

旧版旁路模式（已由下节替换）的 aevp-dispatch.timer 每 15 秒只读检查 north 的 Portal 安装记录。需要运行中的单目标 Local 部署、匹配的计划摘要与执行轮次、独立审批、已消费确认、未释放预留以及有效执行声明。限制为预留开始后 6 小时。每 45 秒重新检查并签发一次，取消或条件不符即停止后续签发。执行中的 EE 不被强制中断。审计操作与 EE 断网挑战独立于业务安装流程，不会向安装 Playbook 注入云凭据，不替代其原有检查。

签发身份为独立 AppRole，仅能更新指定合成 EE 的 secret-id。签发登录凭据由节点私有目录按 0600 保存，30 天失效，需在到期前受控更换。它与节点管理员不隔离。每次登录只取一个票据，EE 角色的 SecretID 限 90 秒一次，取值令牌限 60 秒一次。不要重复运行创建助手。使用现场私有 Ansible 清单的 renew-final.yml 做重启后复验，禁止在其它环境直接使用现场清单。

aevp-rotate.timer 每分钟检查审计，单文件 32 MiB 或 24 小时轮转，HUP 重开，保留原文件。审计目录累计 768 MiB 或余量低于 8 GiB 时写入服务日志警告，累计达到 1 GiB 或余量低于 4 GiB、重开未完成时阻止该代理新取用。此保护不限制其它 OpenBao 请求，需独立归档和监视磁盘。服务重启后 OpenBao 需人工分片解封。不要重复初始化。

在已准备好的 Mac 隔离环境，从仓库根运行以下命令。第一条使用一次性断网 OpenBao，第二条验证模拟时钟、取消、轮转与低容量。
```sh
ansible-playbook -i localhost, tests/bao/issuer.yml
PYTHONPATH=deploy/custody python3 tests/bao/test_dispatch.py
```

使用支持 JSON 运算符的 SQLite 运行 `python3 tests/bao/test_eligibility.py`，替换时间函数并检查单目标授权及十一种拒绝条件。

### Lite 安装内授权确认

本轮替换上述 45 秒旁路检查。仅在现场 north 容器安装 backend/lite-linked 标记时生效。Local 执行器在启动前等待最多 40 秒，在停止检查点复核，并在剩余 30 秒时请求下一次证明。签发定时器每 15 秒处理请求。数据库 custody.requests 只传任务绑定、随机请求号及时间。凭据仅用于独立断网 EE 挑战，安装进程消费成功证明，未改变各执行器的作业超时。不能据此推断真实云 SDK 可以换证。撤销和过期会在下一停止检查点阻止继续。

本地需已有上述两个 EE、OpenBao 和 docker.io/library/postgres 镜像。运行以下离线测试。
```sh
ansible-playbook -i localhost, tests/bao/issuer.yml
PYTHONPATH=backend:deploy/custody python3 tests/bao/lease_test.py
```
签发凭据根据现场文件原始修改时间估计 30 天寿命，提前七天向用户服务日志告警。实际有效性由 OpenBao 决定。轮换需独立授权，现场使用私有 Ansible lease-rotate.yml，验证新身份后原子替换并销毁旧 SecretID。出现 pending 或 retired 文件时停止重复操作，由保管员核对新旧身份状态。不得将管理令牌写入命令参数或日志。容器重建需重新部署现场补丁。

### 已有 Lite 节点的离线 STS 镜像升级

现场 sts1 已把原补丁中的授权客户端和开关固化到 Portal 镜像，三个镜像同步使用新阶段文件。安装计划摘要变化，旧计划重新复算审批。签发服务、数据库授权视图和 OpenBao 独立保留。仅支持已启用上节服务的 Lite 节点。

从工程根执行隔离测试，需本地已有安装 EE 镜像。
```sh
ansible-playbook -i localhost, tests/sts/run.yml
PYTHONPATH=backend python3 tests/sts/test_session.py
```
测试直接运行 deploy-local.yml。模拟凭据在每个阶段的 Python 进程内部生成并消费，30 秒生命周期，提前 10 秒更新。长测只在测试容器直接启动，未改变正式执行器超时。没有连接 STS、读取用户凭据或运行上游云资源操作。正式 EE 的普通阶段只做一次合成读取。

复用部署入口需要先准备私有 inventory 的 lite 组，以原 rootless Podman 用户连接。设置 lite_pod、release_tag（未用过的本地标签）、release_dir（已验证备份目录绝对路径）。该目录需有 sha256sum 格式的 manifest、记录缓存绝对目录的 cache.dir，缓存含 current.tar 和 cache.tar。release 子目录含 backend 下 deployment.py、task_lease.py、deploy-local.yml、deploy-stage.yml、ee_entry.py、sts_session.py，deploy/sts 两个 Python 助手、tests/sts/fixture.yml 和 portal.sha、engine.sha、ee.sha 三份经核准的 sha256sum 清单。清单只列运行层需要保留的应用程序绝对路径，勿包含数据、凭据和挂载卷。仅适用于相同服务命名、卷布局和回环入口。切换需在 inventory 指定 lite_port（Portal 本地端口）。运行 linked.py 或 dispatch.py 的服务需通过 AEVP_PG_CONTAINER 指定正确的 PostgreSQL 容器名。先核对空间、备份和空闲状态。
```sh
ansible-playbook -i inventory.yml deploy/sts/site.yml
```
默认构建并测试。维护窗口确认任务排空后追加 `-e maintenance_drained=true` 才切换。现场通过私有 SSH 跳板 Playbook 分步调用相同助手。禁止对未经审核的程序清单执行升级。

### sts2 已有节点部署补充

本版仍需已完成上节的 Lite 授权配置和备份。release 目录新增 upstream/lease 下的 session.py、credential_cli.py、soak.py、resume.py，upstream/playbooks 下的 00-preflight.yml 和 02-import-image.yml，以及 upstream/tasks 下的 lease.yml 和 lease_guard.yml。分别从审核的 alibaba-openshift 工程 ansible/files/lease、ansible/playbooks、ansible/tasks 复制，禁止带入库存、组变量、会话或凭据。仅用于执行 offline-lease 标签。运行层无应用补丁时三个 .sha 清单可为空。另用受信构建清单 release/sources.sha 核对升级输入，覆盖程序、部署助手、上游文件、测试夹具及三个清单。使用上节 inventory 的 release_dir 或设置节点用户目录 aevp-p0-lab 下的 backup_pointer 文件名（内容是备份目录绝对路径）。

```sh
ansible-playbook -i inventory.yml deploy/sts/site.yml
```

先验证两次 EE 重建、上游预检及导入 Playbook 的断网标签。核对上游三小时结果，重新备份并确认业务空闲后才可追加 `-e maintenance_drained=true`。不适用于裸机首次部署。安装器原有阶段限制仍生效。真实云授权代理未启用，未验证长时间上传中途接续。

<a id="oss-resume"></a>
## OpenBao 与 OSS 断点续传联合演练

从 Portal 仓库根目录运行。需要含 cryptography 的 Ansible 控制环境、Podman、本地 quay.io/openbao/openbao:2.7.4 和 localhost/aevp-field-ee:dev（含 aliyun 3.3.15）。默认上游目录为 Portal 同级的 upstream-sts，其他位置追加参数 `-e lease_dir=/绝对路径/ansible/files/lease`。仅使用已审查的测试代码。

```sh
ansible-playbook -i localhost, tests/bao/transfer.yml
```

一次性 OpenBao 与代理共享断网回环，独立 EE 只读挂载任务套接字目录。无需提供任何密钥。测试代理按任务和操作核对合成 KV 授权，通过受限 AppRole 每次重新读取。模拟 OSS 仅校验临时身份与令牌，不验证云端签名。第 3 片中断后换票续传。检查输出仅一次 init、分片 1 至 6 顺序完成、SHA256 与撤销检查均 PASS、failed=0。测试包括拒绝不同任务、删除操作和源文件变化。撤销测试覆盖后续取票，未使已发票据即时失效。演练不启用正式上传，不覆盖真实 STS、生产审批或跨容器持久恢复。

### 安装审批、传输取消与 EE 重建

从 Portal 根目录运行，沿用上节镜像和目录配置。还需要本地 docker.io/library/postgres 镜像和安装了 Portal 后端依赖的 Ansible Python 环境。

```sh
ansible-playbook -i localhost, tests/bao/lifecycle.yml
```

1. 临时 PostgreSQL 装载精简表及正式 custody.eligible 视图。以合成计划调用 install_gate.handle，检查待批拒绝、自审拒绝及独立复核。清单生成、执行记录和确认记录使用测试数据。测试适配器逐条执行 SQL，不验证生产事务并发、HTTP 身份或 FreeOTP。
2. 代理通过控制进程逐次查询任务资格。使用 34 秒模拟票据和真实时钟。第 3 片阻塞时 CLI 在到期前约 10 秒停止并自动换票。第 4 片传输中等待首票过期，检查第二张票仍有效。续传使用独立进程。
3. 调用 execution.cancel，检查 Cancelling、停止 CLI、拒绝继续取票。撤销由客户端主动执行，不能使外部已发票据立即作废。
4. 删除旧 EE，隔离库重置审批状态并更换执行标识，重新复核后新 EE 挂载同一临时工作卷。合成 OSS 从卷恢复前三片，CLI 应只补 4 至 6 片且整包 SHA-256 相符。禁止照搬测试库重置过程到现场。

核对三项 PASS 和 failed=0。此入口仅验证隔离链路，不用于生产部署或云端上传。


### desk3 节点升级补充

相对 sts2，release/backend 增加 app.js、console.css、server.py 和 custody_gate.py。另放入 deploy/custody/live.py 和 relay.py，随其他源文件一起核对摘要。deploy/sts/site.yml 仅构建和切换应用镜像，保管服务与 UID、ACL 配置需由节点运维流程完成。正式切换前核对双库、绑定、控制库和文件备份，确认没有在途任务。通过 Portal 从两个独立浏览器核对业务与保管席登录、申请、复核及审计结果。测试目录下 node_job、node_run 和 node_socket 仅限一次性合成验收，禁止连接业务库。受限代理仅签发离线证明，模拟 OSS 票据不授予云权限。

共享归档模式另见 [Lite 升级](ARCHIVE-UPGRADE.md)。容器日常升级不联动桌面 GPG。保管人应在自己的可信设备处理加密分片，私钥不随部署包分发。
