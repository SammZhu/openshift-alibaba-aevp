'use strict'

const {randomUUID} = require('node:crypto')
const name = 'aevp-operator'
const duration = 30
const timestamp = () => new Date().toISOString().replace('Z', '000Z')

// Observe an unchanged resourceVersion for a full Lease duration before takeover.
// Do not compare a peer's wall clock to the local clock.
function election(api, namespace, identity = randomUUID(), clock = () => performance.now()) {
  const collection = '/apis/coordination.k8s.io/v1/namespaces/' + namespace + '/leases'
  const path = collection + '/' + name
  let observed, since, deadline = 0, leaseUID
  async function acquire() {
    deadline = 0
    let current
    const start = clock()
    try {
      current = await api(path)
    } catch (err) {
      if (err.code !== 404) throw err
    }
    const now = timestamp()
    if (current && (current.metadata.labels?.['aevp.sammzhu.github.io/election'] !== 'true' ||
        current.metadata.deletionTimestamp || current.spec?.leaseDurationSeconds !== duration)) {
      throw new Error('foreign lease')
    }
    const previous = current?.spec
    const same = previous?.holderIdentity === identity
    if (previous?.holderIdentity && !same) {
      if (observed !== current.metadata.resourceVersion) {
        observed = current.metadata.resourceVersion
        since = clock()
      }
      if (start - since < duration * 1000) return false
    }
    const lease = current || {apiVersion:'coordination.k8s.io/v1', kind:'Lease',
      metadata:{name, namespace, labels:{'aevp.sammzhu.github.io/election':'true'}}}
    lease.spec = {holderIdentity:identity, leaseDurationSeconds:duration, renewTime:now,
      acquireTime:same ? previous.acquireTime : now,
      leaseTransitions:(previous?.leaseTransitions || 0) + (current && !same ? 1 : 0)}
    let saved
    try {
      saved = await api(current ? path : collection, lease, current ? 'PUT' : 'POST')
    } catch (err) {
      if (err.code === 409) return false
      throw err
    }
    if (saved.spec.holderIdentity !== identity || !saved.metadata.uid) return false
    leaseUID = saved.metadata.uid
    deadline = start + 18000
    return clock() < deadline
  }
  async function guard() {
    if (clock() >= deadline) throw new Error('lease expired')
    const live = await api(path)
    if (clock() >= deadline || live.metadata.labels?.['aevp.sammzhu.github.io/election'] !== 'true' ||
        live.metadata.uid !== leaseUID || live.metadata.deletionTimestamp ||
        live.spec.holderIdentity !== identity || live.spec.leaseDurationSeconds !== duration) {
      deadline = 0
      throw new Error('leadership lost')
    }
  }
  return {acquire, guard}
}

module.exports = {election}
