Portal 离线灾备材料 · 仅预检，不导入、不接管。
使用可信 Portal 工程和预载 EE，在 RHEL 9 x86_64 上准备 Podman、Python 3、OpenSSL 3、GnuPG、tar。无需宿主机 Ansible。
将 ZIP 解压至隔离空目录，用独立渠道取得公钥 DER SHA256 指纹和另行保管的口令文件。不要运行未验证的包内代码。
在可信工程根目录设置 AEVP_PROBE_IMAGE 为预载 EE 完整镜像 ID 并导出，替换以下三个参数。
python3 ansible/dr/ee.py preflight /解压目录 指纹 /安全目录/passphrase
验签失败立即停止。载荷为 GPG 加密 tar，包含备份及四个 OCI 镜像，未包含宿主系统、外部业务卷或异机接管流程。
