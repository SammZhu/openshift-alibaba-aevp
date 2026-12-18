'use strict'

const {readFileSync} = require('node:fs')
const {demoScope} = require('../src/acm.js')
const {reconcile, settle, digest} = require('./controller.cjs')

function initialize(docs, request = "fixture-1") {
  const [assessment, plan, run, report] = docs
  for (const {metadata, kind} of docs) {
    metadata.generation = 1
    metadata.uid = digest([kind, metadata.namespace, metadata.name, request])
  }
  return {assessment, plan, run, report, now: demoScope.asOf}
}

function step(state, action, snapshots = state.route?.fleet === 'Direct' ? [] : require('../fixtures/acm.json').isolated) {
  const {run, plan, job} = state
  switch (action) {
    case 'approve':
      if (run.status.phase !== 'AwaitingApproval') throw new Error('No pending approval')
      state.approval = {namespace: run.metadata.namespace, runUID: run.metadata.uid,
        planDigest: plan.status.planDigest, granted: true, issuedAt: state.now,
        expiresAt: new Date(Date.parse(state.now) + 60000).toISOString()}
      break
    case 'cancel':
      if (!run.spec.cancel) run.metadata.generation++
      run.spec.cancel = true
      break
    case 'success':
    case 'failure':
      settle(state, job.id, action === 'success' ? 'Succeeded' : 'Failed')
      break
    case 'expire':
      state.now = state.approval.expiresAt
      break
    case 'reconcile':
      break
    default:
      throw new Error('Unknown simulation event')
  }
  // The mock API and job record are passed over stdin, never sourced from a cluster.
  reconcile(Object.assign(state, {snapshots}))
  delete state.snapshots
  return state
}

if (require.main === module) {
  const data = JSON.parse(readFileSync(0, 'utf8'))
  const state = Array.isArray(data) ? initialize(data) : data
  process.stdout.write(JSON.stringify(step(state, process.argv[2])))
}

module.exports = {initialize, step}
