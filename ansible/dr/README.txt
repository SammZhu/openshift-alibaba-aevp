Portal 离线灾备材料 · 仅预检，不导入或接管。需要 RHEL 9 x86_64、Podman、OpenSSL 3、GnuPG、Ansible。
在独立空目录解压，用独立可信渠道核对公钥 DER SHA256 后依次执行
openssl pkey -pubin -in public.pem -outform DER | sha256sum
openssl pkeyutl -verify -pubin -inkey public.pem -rawin -in SHA256SUMS -sigfile manifest.sig
sha256sum -c SHA256SUMS
验证通过后在当前目录运行（替换指纹和口令文件绝对路径）
ansible-playbook -i localhost, recover.yml -e trusted_fp=指纹 -e secret_file=/安全目录/passphrase
需从源节点另行安全保管口令文件与可信指纹。载荷为 GPG 加密 tar，包含备份时版本及四个 OCI 镜像，未包含宿主系统、外部业务卷或异机接管流程。
