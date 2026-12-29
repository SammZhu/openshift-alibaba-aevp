"""Networkless STS contract for Ansible. No SDK, credential files or live fallback."""
import hmac
import re
import secrets
import sys
import time


class OfflineSTS:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.current = None
        self.count = 0

    def issue(self, audience):
        self.count += 1
        self.current = dict(AccessKeyId='offline-'+secrets.token_hex(12),
                            AccessKeySecret=secrets.token_urlsafe(32),
                            SecurityToken=secrets.token_urlsafe(32),
                            Expiration=self.clock()+30, audience=audience)
        return self.current.copy()

    def read(self, audience, request, token, key, proof):
        item = self.current
        if (not item or self.clock() >= item['Expiration'] or audience != item['audience']
                or not hmac.compare_digest(token,item['SecurityToken'])
                or key != item['AccessKeyId'] or not hmac.compare_digest(
                    hmac.digest(item['AccessKeySecret'].encode(), request, 'sha256'), proof)):
            raise PermissionError()


class Session:
    def __init__(self, issuer, audience):
        self.issuer = issuer
        self.audience = audience
        self.item = None

    def invoke(self, operation):
        if operation not in ('DescribeRegions','DescribeInstances'):
            raise PermissionError()
        if not self.item or self.item['Expiration'] <= self.issuer.clock()+10:
            new = self.issuer.issue(self.audience)
            if (new['Expiration'] <= self.issuer.clock()+10 or new['audience'] != self.audience
                    or not all(new[k] for k in ('AccessKeyId','AccessKeySecret','SecurityToken'))
                    or self.item and new['SecurityToken'] == self.item['SecurityToken']):
                raise PermissionError()
            self.item = new
        request = (self.audience+operation).encode()+secrets.token_bytes(16)
        self.issuer.read(self.audience,request,self.item['SecurityToken'],self.item['AccessKeyId'],
                         hmac.digest(self.item['AccessKeySecret'].encode(), request, 'sha256'))


def run(scope, duration):
    if not re.fullmatch('[0-9a-f]{64}-[0-5]',scope) or duration not in (0,65):
        raise ValueError()
    provider = OfflineSTS()
    client = Session(provider,scope)
    client.invoke('DescribeRegions')
    for _ in range(duration):
        time.sleep(1)
        client.invoke('DescribeInstances')
    if duration and provider.count < 4:
        raise RuntimeError()
    print('offline grants',provider.count)


if __name__ == '__main__':
    run(sys.argv[1],int(sys.argv[2]))
