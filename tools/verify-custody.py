"""Verify a Portal custody export with an independently trusted project key."""
import argparse
import hashlib
import json
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives import serialization as ser

parser = argparse.ArgumentParser()
parser.add_argument('report', type=Path)
parser.add_argument('--fingerprint', required=True)
parser.add_argument('--source', type=Path)
args = parser.parse_args()
report = json.loads(args.report.read_bytes())
key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(report['publicKey']))
der = key.public_bytes(ser.Encoding.DER, ser.PublicFormat.SubjectPublicKeyInfo)
if hashlib.sha256(der).hexdigest() != args.fingerprint:
    raise SystemExit('项目公钥指纹不符')
key.verify(bytes.fromhex(report['signature']), report['payload'].encode())
payload = json.loads(report['payload'])
record = payload['record']
if payload['format'] != 'custody-v1' or record['state'] != 'approved':
    raise SystemExit('报告格式或状态不符')
if args.source and hashlib.sha256(args.source.read_bytes()).hexdigest() != record['sha']:
    raise SystemExit('原始自查文件不匹配')
for version in record['versions']:
    raw = json.dumps(version['plan'], sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    if hashlib.sha256(raw.encode()).hexdigest() != version['digest']:
        raise SystemExit('冻结方案摘要不符')
if record['events'][-1]['actor'] == record['versions'][-1]['plan']['author']:
    raise SystemExit('审批身份异常')
print('签名有效', record['id'], payload['scope'])
