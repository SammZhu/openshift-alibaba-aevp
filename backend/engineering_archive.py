"""Produce signed engineering evidence from the authenticated tenant ledger only."""
from datetime import datetime, timezone
import json
import receipts
from multi_delivery import signed_archive
from repository import Conflict


def export(db, signer, execution, attempt, index):
    row = db.execute("""
        SELECT a.receipt, a.proof, f.manifest, f.author, f.decided_at
        FROM installation_attempts a JOIN frozen_plans f ON a.frozen=f.digest
        WHERE a.execution=%s AND a.attempt=%s AND a.released IS NOT NULL
          AND f.decision='Approved' AND a.proof IS NOT NULL
        """, (execution, attempt)).fetchone()
    if not row:
        raise FileNotFoundError()
    body, proof, doc, author, decided = row
    if (body["execution"], body["attempt"]) != (execution, attempt):
        raise Conflict()
    return build(signer, body, proof, doc, author, decided.isoformat(), index)


def unique(items, name):
    matches = [item for item in items if item["name"] == name]
    if len(matches) != 1:
        raise Conflict()
    return matches[0]


def build(signer, body, proof, doc, author, decided, index):
    receipts.check_signature(signer.public_key(), dict(body=body, signature=proof))
    if receipts.digest([doc, author]) != body["frozen"]:
        raise Conflict()
    if not 0 <= index < len(body["deployment"]):
        raise FileNotFoundError()
    actual = body["deployment"][index]
    name = actual["name"]
    plan = unique(doc["result"]["deployment"]["items"], name)
    params = unique(body.get("handoff", []), name)["variables"] if body.get("handoff") else {}
    zones, count = params.get("worker_zone_count"), params.get("replicas_per_zone")
    workers = zones * count if type(zones) is int and type(count) is int else None
    spec = plan.get("driver", {}).get("spec", {})
    rows = []

    def compare(field, a, b, source="回执参数"):
        result = "未核实" if a is None or b is None else "一致" if type(a) is type(b) and a == b else "差异"
        rows.append(dict(field=field, a=a, b=b, source=source, result=result))

    compare("执行器", plan["route"]["executor"], actual["provider"], "执行记录")
    compare("部署对象", plan["name"], name, "执行记录")
    compare("OpenShift", plan.get("version"), params.get("openshift_version"))
    compare("地域", plan.get("region"), params.get("region"))
    compare("安装方式", plan.get("method"), params.get("installation_method"))
    compare("Worker 数量", plan.get("workers"), workers)
    compare("VPC 网段", plan.get("vpc"), params.get("vpc_cidr"))
    compare("CCM", plan.get("ccm"), params.get("ccm_enabled"))
    compare("CSI 云盘", spec.get("disk", {}).get("enabled"), params.get("csi_disk_enabled"))
    compare("NAS", spec.get("nas", {}).get("enabled"), params.get("csi_nas_enabled"))
    compare("批次预算", doc["result"]["monthlyFen"], body["monthlyFen"], "执行记录")
    summary = dict(format="engineering-v2", execution=body["execution"], attempt=body["attempt"],
                   verdict=body["verdict"], target=name, linked=True, verification="原始回执签名有效",
                   generated=datetime.now(timezone.utc).isoformat(), scope="内部演练，含配置，限制分发")
    files = {
        "summary.json": summary, "comparison.json": rows, "execution.json": actual,
        "checks.json": [dict(name=n, group=g, evidence=e, requirement=h, state="NOT_TESTED")
                        for n, g, e, h in CHECKS],
        "frozen.json": dict(manifest=doc, author=author, decided=decided,
                            state="Approved", digest=body["frozen"]),
        "receipt.json": dict(receipt=body, digest=receipts.digest(body), proof=proof),
    }
    return signed_archive({k: json.dumps(v, ensure_ascii=False, indent=2).encode()
                           for k, v in files.items()}, signer, "工程包覆盖全部六份 JSON，原始回执保留独立签名。")


CHECKS = [
 ['节点与 Operator','平台','节点清单、版本与 Operator 状态','核对 3 个控制节点和计划中的 Worker，确认节点就绪、Operator 可用。'],
 ['DNS、入口与身份','平台','域名解析、Route 访问与登录记录','从客户网络验证 API 与应用入口，并检查身份和授权范围。'],
 ['Worker 扩缩容','计算','扩容、就绪及缩容记录','核对扩容后的节点状态，缩容后对照初始数量和资源清单。'],
 ['外部 ECS 保护','计算','受保护实例前后摘要','比对集群管理范围之外的实例，操作前后的摘要应一致。'],
 ['CSI 云盘读写','存储','卷绑定、挂载与读写记录','验证动态供应和挂载，重新挂载后读取已写入的数据。'],
 ['快照恢复校验','存储','原始、改写与恢复数据校验和','恢复值应等于快照时的值，并与改写后的值不同。'],
 ['停用与卸载保护','治理','驱动保护与清理记录','核对保护规则和卸载结果，确认受保护数据未被误删。'],
 ['用量与资源残留','治理','账单、资源清单及残留报告','比对实际费用、资产归属及临时资源清理结果。'],
 ['双签释放','治理','独立复核与释放凭据','核实两方签名、末次检查点和用量释放记录。']
]
