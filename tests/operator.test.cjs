'use strict'

const {test} = require('node:test')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {initialize, step} = require('../operator/step.cjs')
const {reconcile, settle} = require('../operator/controller.cjs')
const fixture = require('../fixtures/acm.json')
const samples = JSON.parse(readFileSync(0, 'utf8'))

function waiting() {
  const state = initialize(structuredClone(samples))
  step(state, 'reconcile')
  step(state, 'reconcile')
  assert.equal(state.run.status.phase, 'AwaitingApproval')
  assert.equal(state.job, undefined)
  state.snapshots = structuredClone(fixture.isolated)
  return state
}

function approved() {
  const s = waiting()
  s.approval = {
    runUID: s.run.metadata.uid, namespace: s.run.metadata.namespace,
    planDigest: s.plan.status.planDigest, granted: true, issuedAt: s.now,
    expiresAt: new Date(Date.parse(s.now) + 60000).toISOString()
  }
  return s
}

function hub(s) {
  return s.snapshots.find(h => h.id === s.assessment.spec.target.hub)
}

for (const [name, mutate] of Object.entries({
  namespace: s => s.approval.namespace = 'other',
  run: s => s.approval.runUID = 'other',
  future: s => s.approval.issuedAt = s.approval.expiresAt,
  expired: s => s.now = s.approval.expiresAt,
  revoked: s => s.approval.granted = false,
  plan: s => s.plan.spec.workers++,
  recreated: s => s.plan.metadata.uid = 'replacement',
  evidence: s => hub(s).capturedAt = s.now
})) {
  test('invalid approval: ' + name, () => {
    const s = approved()
    mutate(s)
    reconcile(s)
    assert.equal(s.run.status.phase, 'AwaitingApproval')
    assert(!s.job && !s.approval)
  })
}

for (const [name, mutate] of Object.entries({
  cluster: s => s.assessment.spec.target.clusterID = 'foreign',
  uid: s => s.assessment.spec.target.uid = 'other',
  tenant: s => s.assessment.spec.tenant = 'other',
  source: s => s.plan.metadata.deletionTimestamp = s.now,
  hub: s => s.snapshots = [],
  duplicate: s => s.snapshots.push(hub(s)),
  stale: s => hub(s).capturedAt = '2000-01-01T00:00:00Z',
  placement: s => hub(s).items = hub(s).items.filter(x => x.kind !== 'PlacementDecision'),
  governance: s => hub(s).items = hub(s).items.filter(x => x.kind !== 'Policy'),
  revision: s => s.plan.spec.catalogRevision = '0'.repeat(40),
  assessmentRef: s => s.plan.spec.assessmentRef = 'other',
  planRef: s => s.run.spec.planRef = 'other'
})) {
  test('blocked before submission and cancelled after submission: ' + name, () => {
    for (const active of [false, true]) {
      const s = approved()
      if (active) reconcile(s)
      mutate(s)
      reconcile(s)
      assert.equal(s.run.status.phase, active ? 'Cancelled' : 'Blocked')
      assert.equal(s.job?.state, active ? 'Cancelled' : undefined)
      assert.equal(s.report.status.phase, active ? 'Available' : 'Pending')
    }
  })
}

test('approval cannot revive after a governance gap', () => {
  const s = approved()
  const snapshots = s.snapshots
  s.snapshots = []
  reconcile(s)
  s.snapshots = snapshots
  reconcile(s)
  assert.equal(s.run.status.phase, 'AwaitingApproval')
  assert(!s.job)
})

test('reconcile is idempotent across a crash after dispatch before status write', () => {
  const s = approved()
  let submissions = 0
  assert.throws(() => reconcile(s, () => { submissions++; throw new Error('crash') }), /crash/)
  assert.equal(s.run.status.phase, 'AwaitingApproval')
  const restored = JSON.parse(JSON.stringify(s))
  reconcile(restored, () => submissions++)
  const previous = structuredClone(restored)
  reconcile(restored, () => submissions++)
  assert.equal(submissions, 1)
  assert.deepEqual(restored, previous)
  assert.equal(restored.run.status.jobID, s.job.id)
  delete restored.job
  assert.throws(() => reconcile(restored), /ledger/)
})

test('wrong job, duplicate completion and late cancellation cannot replace a result', () => {
  const s = approved()
  reconcile(s)
  assert(!settle(s, 'other', 'Failed'))
  assert(!settle(s, s.job.id, 'Unknown'))
  assert(settle(s, s.job.id, 'Failed'))
  assert(!settle(s, s.job.id, 'Succeeded'))
  step(s, 'cancel')
  assert.equal(s.report.status.outcome, 'Failed')
  const before = structuredClone(s.report)
  step(s, 'success')
  assert.deepEqual(s.report, before)
  assert.equal(s.report.status.verdict, 'NOT_TESTED')
  assert.equal(s.report.status.liveEvidence, false)
})

test('cancel, delete and late job events cannot restart a run', () => {
  for (const active of [false, true]) {
    const s = approved()
    if (active) reconcile(s)
    s.run.metadata.deletionTimestamp = s.now
    reconcile(s)
    assert.equal(s.run.status.phase, 'Cancelled')
    if (active) assert(!settle(s, s.job.id, 'Succeeded'))
    else assert(!s.job)
    reconcile(s)
    assert.equal(s.report.status.outcome, 'Cancelled')
  }
})

test('report deletion has no executor side effects', () => {
  const s = approved()
  reconcile(s)
  delete s.report
  reconcile(s)
  assert.equal(s.job.state, 'Running')
  assert(!s.report)
})

test('pending report cannot attach to a same-name replacement run', () => {
  const s = waiting()
  s.run.metadata.uid = 'recreated'
  step(s, 'cancel')
  assert.equal(s.report.status.phase, 'Pending')
  assert.equal(s.report.status.conditions[0].reason, 'RunReplaced')
})

test('scope and simulation mode are mandatory for all objects', () => {
  for (const key of ['assessment', 'plan', 'run', 'report']) {
    const s = approved()
    s[key].metadata.namespace = 'foreign'
    assert.throws(() => reconcile(s), /namespace/)
    s[key].metadata.namespace = 'retail-demo'
    s[key].spec.mode = 'Live'
    assert.throws(() => reconcile(s), /Unsupported/)
    assert(!s.job)
  }
})

test('cancel spec advances observed generation once and preserves transition time', () => {
  const s = approved()
  reconcile(s)
  const first = s.run.status.conditions[0].lastTransitionTime
  s.now = new Date(Date.parse(s.now) + 1000).toISOString()
  step(s, 'cancel')
  assert.equal(s.run.status.observedGeneration, 2)
  assert.equal(s.run.status.conditions[0].observedGeneration, 2)
  assert.equal(s.run.status.conditions[0].lastTransitionTime, first)
  assert.equal(s.report.status.outcome, 'Cancelled')
  const previous = structuredClone(s)
  step(s, 'cancel')
  assert.deepEqual(s, previous)
})

test('a changed plan or expired grant cannot continue a running job', () => {
  for (const mutate of [
    s => s.plan.spec.workers++,
    s => s.now = s.approval.expiresAt,
    s => s.approval.granted = false
  ]) {
    const s = approved()
    reconcile(s)
    mutate(s)
    reconcile(s)
    assert.equal(s.job.state, 'Cancelled')
    assert.equal(s.report.status.outcome, 'Cancelled')
    assert.equal(s.report.status.planDigest, s.job.planDigest)
  }
})

test('an executor record from a different run fails closed', () => {
  const s = approved()
  reconcile(s)
  s.job.runUID = 'foreign'
  assert.throws(() => reconcile(s), /identity mismatch/)
})

test('foreign report reference receives no outcome', () => {
  const s = approved()
  s.report.spec.runRef = 'unrelated'
  delete s.report.status
  reconcile(s)
  step(s, 'success')
  assert.equal(s.report.status.phase, 'Pending')
  assert(!s.report.status.outcome && !s.report.status.runUID)
})
