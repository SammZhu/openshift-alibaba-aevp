"""Cross-account OSS SDK V2 bucket adapter. The caller supplies a scoped STS grant."""
from datetime import datetime, timezone
import re
from xml.etree import ElementTree as ET

import alibabacloud_oss_v2 as oss
from enterprise.vault import require


def grant_provider(source, target, role, session, grant):
    require(all(re.fullmatch(r"[0-9]{16}", v) for v in (source,target)) and source != target)
    require(role == f"acs:ram::{target}:role/aevp-archive" and session == "aevp-audit")
    require(grant["AssumedRoleUser"]["Arn"] == f"{role}/{session}")
    creds = grant["Credentials"]
    expiry = datetime.fromisoformat(creds["Expiration"])
    require(expiry.tzinfo is not None and (expiry-datetime.now(timezone.utc)).total_seconds() > 60)
    values = [creds[k] for k in ("AccessKeyId","AccessKeySecret","SecurityToken")]
    require(all(isinstance(v,str) and v for v in values))
    return oss.credentials.StaticCredentialsProvider(*values)


class SDKBucket:
    def __init__(self, client, name, target, prefix="audit", readonly=False):
        require(prefix in ("audit", "engineering"))
        self.prefix, self.readonly = prefix, readonly
        self.client, self.name, self.target = client, name, target

    def guard(self):
        acl = self.client.get_bucket_acl(oss.GetBucketAclRequest(bucket=self.name))
        require(acl.owner.id == self.target and acl.acl == "private")
        version = self.client.get_bucket_versioning(oss.GetBucketVersioningRequest(bucket=self.name))
        require(version.version_status in ("",None))

    def get_bucket_worm(self):
        self.guard()
        policy = self.client.get_bucket_worm(oss.GetBucketWormRequest(bucket=self.name)).worm_configuration
        root = ET.Element("WormConfiguration")
        for name, value in [("WormId",policy.worm_id),("State",policy.state),
                            ("RetentionPeriodInDays",policy.retention_period_in_days),
                            ("CreationDate",policy.creation_date)]:
            ET.SubElement(root,name).text = str(value)
        return ET.tostring(root)

    def key(self, key):
        require(re.fullmatch(r"[a-f0-9]{64}\.json",key))
        return self.prefix+"/"+key

    def put_object(self,key,body,headers):
        require(not self.readonly)
        require(headers == {"x-oss-forbid-overwrite":"true"})
        try:
            self.client.put_object(oss.PutObjectRequest(bucket=self.name,key=self.key(key),
                                   forbid_overwrite=True,body=body))
        except oss.exceptions.OperationError as error:
            exc = error.unwrap()
            if isinstance(exc,oss.exceptions.ServiceError) and exc.status_code == 409 and exc.code == "FileAlreadyExists":
                raise FileExistsError(key) from exc
            raise

    def get_object(self,key):
        self.guard()
        obj = self.client.get_object(oss.GetObjectRequest(bucket=self.name,key=self.key(key)))
        try:
            return obj.body.read()
        finally:
            obj.body.close()
