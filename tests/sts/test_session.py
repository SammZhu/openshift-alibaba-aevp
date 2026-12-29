from sts_session import OfflineSTS, Session
now=[0]
provider=OfflineSTS(lambda:now[0])
client=Session(provider,'synthetic')
for n in range(10800):
    now[0]=n
    client.invoke('DescribeInstances')
assert provider.count==540
now[0]+=25
provider.issue=lambda _:client.item
try:
    client.invoke('DescribeInstances')
except PermissionError:
    print('PASS synthetic 3h, 540 grants, stale refresh refused')
else:
    raise AssertionError()
