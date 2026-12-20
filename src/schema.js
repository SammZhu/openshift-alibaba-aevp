// Only names, types and specimen choices. Protected inputs never accept arbitrary values.
const schema={}, presets={}, labels={}
function define(code,title,fields){
 const file=Object.hasOwn(catalog.books,code)?code:Object.keys(catalog.books).find(f=>f.startsWith(code+'-'))
 if(!file)throw Error(code)
 labels[file]=title
 schema[file]=Object.fromEntries(fields.split(' ').filter(Boolean).map(x=>{
  const [key,label,...variants]=x.split(':')
  const descriptor={label,variants}
  if(key in presets&&!variants.length)return [key,presets[key]]
  presets[key]=descriptor
  return [key,descriptor]
 }))
}
const base='cloud_platform:目标平台:public:apsara cluster_name:集群名称 base_domain:基础域名'
const mirror='mirror_build_force:强制重建镜像包:false:true mirror_restore_from_snapshot:快照恢复:true:false mirror_snapshot_enabled:生成快照:true:false'
const operator='operator_hosts:操作机范围 operator_proxy:代理引用 operator_oc_only:仅获取客户端:false:true'
const worker='worker_confirm_cluster:独立核验集群ID worker_confirm_secret:凭据UID'
const boot='bootimage_become:提权构建:auto:false:true bootimage_force_tcg:软件虚拟化:auto:true:false rhcos_qcow:本地镜像引用 skip_upload_until_gate:仅重制镜像:false:true'
const size='replicas_per_zone:每区副本:1:2:3:4 worker_instance_type:实例规格 worker_zone_count:可用区数:1:2:3 autoscale_enabled:伸缩注解:false:true autoscale_min:最小台数:0:1:2 autoscale_max:最大台数:3:5:8 autoscale_cpu:规格核数:4:8:16 autoscale_memory:规格内存:8Gi:16Gi:32Gi'
const storage='csi_smoke_image:测试镜像引用 csi_smoke_keep_ns:保留测试空间:false:true csi_smoke_nas:NAS探测:auto:false'
const lb='ccm_dataplane_image:业务测试镜像引用 ccm_keep:保留负载均衡:false:true'
const teardownScope='teardown_target:回收范围:cluster:mirror:both'
const agent='agent_iso_build:引导镜像构建:mirror-ecs:container'
const flags='ccm_enabled:云控制器:true:false csi_disk_enabled:云盘:true:false csi_nas_enabled:文件存储:true:false'
define('00','检查环境',base)
define('00a','准备操作机',operator+' cloud_platform')
define('01','生成发现镜像',base)
define('02','导入启动镜像','')
define('03-create-mirror-stack','创建镜像仓库网络','mirror_restore_from_snapshot:快照恢复:true:false')
define('03-create-stack-LEGACY','旧版单栈部署','')
define('04','同步私有镜像','')
define('05','验证仓库','mirror_snapshot_enabled:生成快照:true:false')
define('06','创建控制平面','')
define('06a','生成引导镜像',agent+' ccm_enabled:云控制器:true:false')
define('06b','更换系统盘','')
define('07-install-cluster','完成辅助安装','')
define('07-install-cluster-agent','完成引导安装','')
define('08','部署计算与存储组件',flags)
define('08a','安装集群控制器','')
for(const [k,t] of [['08b','计算'],['08c','存储'],['08d','云控制器']])define(k,'构建'+t+'镜像','platform_build_offline:预置源码:false:true')
define('08e','补装云控制器','ccm_scale_up:启动控制器:false:true')
define('09','计算专项测试','capa_smoke_image:控制器镜像引用 smoke_image:测试镜像ID')
define('10','准备节点镜像',boot+' worker_boot_image_id:已核验的镜像记录')
define('11','已停用的单机加入','')
define('12','调整节点池',size)
define('13','云盘与快照验证',storage)
define('14','验证负载均衡','lb_wait_seconds:等待秒数:180:240:300')
define('15','业务连通验证',lb+' lb_wait_seconds')
define('99-teardown','资源回收评审',teardownScope+' teardown_plan_only:仅生成计划:true cluster_includes_ai:包含安装服务:false:true teardown_preserves_ai:保留安装服务:false:true delete_mirror_snapshots:删除镜像快照:false:true teardown_offline_cluster:离线集群ID teardown_confirmed:交互确认保护:false')
define('99-teardown-LEGACY','旧版单栈回收','teardown_from:历史阶段 teardown_confirmed keep_image:保留镜像:true:false')
define('capi-restore-cvo-overrides','恢复升级配置','capi_override_restore_compatible:兼容性复核')
define('csi-lifecycle','存储驱动生命周期','csi_action:操作:inspect:configure:uninstall csi_confirm_uid:驱动UID csi_managed:控制器管理:true:false csi_disk_enabled csi_nas_enabled')
define('mirror-build','准备离线镜像包','mirror_build_force:强制重建镜像包:false:true')
define('mirror-rebuild','重建镜像仓库','mirror_redownload:重新下载:true:false')
define('platform-acceptance','查阅与登记验收','acceptance_run:实机运行编号 acceptance_cleanup_verified:人工清理确认')
define('platform-compatibility','离线检查组合',base+' compatibility_cli:渲染工具:oc:kubectl')
define('platform-health','平台健康检查','platform_stale_seconds:过期秒数:1800:900:3600')
define('platform-diagnostics','平台诊断','platform_stale_seconds')
define('platform-managed','集中调度交接','managed_action:操作:verify:handoff:audit:inspect:renew:status:return managed_scheduler_drained:调度已排空 managed_target:受控目标清单 managed_root:独立目录 managed_kubeconfig:文件引用 '+worker)
define('platform-oadp','准备备份订阅','oadp_action:操作:inspect:prepare oadp_confirm_cluster:集群ID')
define('platform-ownership','登记安装归属','ownership_confirm_cluster:集群ID ownership_namespace:管理命名空间')
define('platform-regression','组合回归与恢复','regression_mode:模式:inspect:live:recover regression_confirm_cluster:集群ID regression_isolated:隔离确认 regression_confirm_platform:确认平台:public:apsara regression_test_image:测试镜像摘要 regression_recover_run:恢复编号 regression_worker_source:源池:caworkers-a:caworkers-b:caworkers-c regression_retries:重试次数:90:60:120 regression_delay:间隔秒数:10:5:20 regression_worker_namespace:源命名空间')
define('platform-resource-audit','云资源审计','')
define('platform-security-audit','安全基线检查','security_report_only:只生成报告:false:true')
define('platform-sync','组件源码同步','')
define('platform-teardown-plan','归属与回收预览',teardownScope)
define('platform-pilot','试点离线预检','pilot_step:投影:network:create:register:inspect')
define('verify-worker-peak','峰值与接入回归','')
define('platform-versions','版本锁检查','')
define('platform-worker-client','Worker 身份管理','worker_client_action:操作:inspect:create:renew:rotate '+worker)
define('platform-worker-timer','凭据续期调度','worker_timer_action:操作:preview:enable:disable '+worker)
define('propose-component','组件版本提案','component:组件:capa:csi release_tag:发布标签 release_sha:完整提交 release_digest:镜像摘要 bundle_digest:安装包摘要 catalog_digest:目录摘要')
define('recover-image','恢复镜像记录','recover_component:组件:capa:csi:ccm recover_digest:推送摘要')
define('render-ccm','渲染云控制器清单',base+' ccm_output:输出位置')
define('site','公有云辅助安装',base+' '+mirror.split(' ').slice(1).join(' '))
define('site-agent','公有云引导安装',base+' '+agent+' '+mirror.split(' ').slice(1).join(' '))
define('site-post','已登记集群协调',flags+' '+boot+' '+size)
define('site-apsara','专有云分段安装','apsara_from:起始阶段 apsara_to:终止阶段 apsara_skip:跳过阶段 allow_offmenu_version:非目录版本保护:false '+operator+' '+mirror+' '+agent+' '+flags+' '+boot+' '+size+' '+storage+' '+lb+' platform_build_offline')
define('tools-list-instance-types','查询可用机型','min_cores:最小核心数:0:4:8:16')
