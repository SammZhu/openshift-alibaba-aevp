'use strict'

const {createHash} = require('node:crypto')
const {readHub, demoScope} = require('../src/acm.js')
const revision = require('../src/catalog.json').version
const terminal = new Set(['Succeeded', 'Failed', 'Cancelled'])
const api = 'aevp.sammzhu.github.io/v1alpha1'

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical)
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]))
  }
  return value
}

function digest(value) {
  return createHash('sha256').update(JSON.stringify(canonical(value))).digest('hex')
}

// Never include raw API errors or input payloads in status.
function update(obj, now, phase, reason, fields = {}) {
  const observedGeneration = obj.metadata.generation
  const old = obj.status?.conditions[0]
  const ready = ['Ready', 'Available', 'Succeeded', 'Complete', 'Healthy'].includes(phase) ? 'True' : 'False'
  const lastTransitionTime = old?.status === ready ? old.lastTransitionTime : now
  obj.status = {phase, observedGeneration, ...fields, conditions: [{
    type: 'Ready', status: ready, observedGeneration, lastTransitionTime,
    reason, message: 'Offline simulation: ' + reason
  }]}
}

// One simulated store per run. The executor ledger survives controller recreation.
// Only the first terminal event from the matching job can settle the run.
function settle(store, jobID, result) {
  const job = store.job
  if (!job || job.id !== jobID || job.state !== 'Running' || !terminal.has(result)) return false
  job.state = result
  return true
}

function directTarget(target) {
  const item = require('../fixtures/direct.json')[target.name]
  if (!item || item.ready !== true || target.hub !== 'direct' ||
      target.uid !== item.uid || target.clusterID !== item.clusterID) throw new Error('Direct identity mismatch')
  return {hub:'direct', tenant:demoScope.tenant, namespace:demoScope.namespace,
    name:target.name, uid:item.uid, clusterId:item.clusterID, cloud:item.cloud, reasons:[]}
}

function admission(store) {
  const {assessment, plan, run, snapshots, now} = store
  if (assessment.metadata.deletionTimestamp || plan.metadata.deletionTimestamp) return 'SourceDeleting'
  const target = assessment.spec.target
  let row
  try {
    if (store.route?.fleet === 'Direct') {
      row = directTarget(target)
    } else {
      const hubs = snapshots.filter(s => s.id === target.hub)
      if (hubs.length !== 1) return 'HubMismatch'
      const hub = readHub(hubs[0], target.hub, {...demoScope, asOf: now})
      row = hub.rows.find(r => r.name === target.name)
    }
  } catch {
    return 'InvalidSnapshot'
  }
  if (!row || assessment.spec.tenant !== demoScope.tenant ||
      target.uid !== row.uid || target.clusterID !== row.clusterId) return 'IdentityMismatch'
  if (row.reasons.length) return 'ACMDenied'
  update(assessment, now, 'Ready', 'TargetVerified')
  if (plan.spec.assessmentRef !== assessment.metadata.name ||
      plan.spec.catalogRevision !== revision ||
      plan.spec.installationMethod !== ['Assisted', 'Agent-based'][row.cloud]) return 'InvalidPlan'
  const planDigest = digest({
    namespace: plan.metadata.namespace, assessmentUID: assessment.metadata.uid,
    planUID: plan.metadata.uid, assessment: assessment.spec, plan: plan.spec, evidence: row, gitops: store.intent ?? null, ...(store.route ? {route: store.route} : {})
  })
  update(plan, now, 'Ready', 'PlanBound', {planDigest})
  if (run.spec.planRef !== plan.metadata.name) return 'PlanMismatch'
  return null
}

function approvalValid(store, planDigest) {
  const {approval, run, now} = store
  return approval && approval.runUID === run.metadata.uid && approval.planDigest === planDigest &&
    approval.namespace === run.metadata.namespace && approval.granted === true &&
    Date.parse(approval.issuedAt) <= Date.parse(now) && Date.parse(now) < Date.parse(approval.expiresAt)
}

function reconcileRun(store, afterSubmit) {
  const {assessment, plan, run, now, job} = store
  if (terminal.has(run.status?.phase)) return
  const identity = digest([run.metadata.namespace, run.metadata.uid])
  if (job && (job.id !== identity || job.runUID !== run.metadata.uid)) {
    throw new Error('Executor identity mismatch')
  }
  const previous = run.status?.jobID
  if (previous && (!job || previous !== job.id || run.status.planDigest !== job.planDigest)) {
    throw new Error('Missing or inconsistent job ledger')
  }
  const jobFields = job ? {jobID: job.id, planDigest: job.planDigest} : {}
  if (job && terminal.has(job.state)) {
    return update(run, now, job.state, 'Job' + job.state, jobFields)
  }
  if (run.spec.cancel || run.metadata.deletionTimestamp) {
    if (job) settle(store, job.id, 'Cancelled')
    return update(run, now, 'Cancelled', 'CancellationRequested', jobFields)
  }
  const denied = admission(store)
  if (denied && !['InvalidPlan', 'PlanMismatch'].includes(denied)) {
    update(assessment, now, 'Blocked', denied)
  }
  if (denied && denied !== 'PlanMismatch') update(plan, now, 'Blocked', denied)
  const planDigest = plan.status.planDigest
  if (denied || (job && job.planDigest !== planDigest)) {
    delete store.approval
    if (job) settle(store, job.id, 'Cancelled')
    return update(run, now, job ? 'Cancelled' : 'Blocked', denied || 'PlanChanged', jobFields)
  }
  if (!approvalValid(store, planDigest)) {
    delete store.approval
    if (job) settle(store, job.id, 'Cancelled')
    return update(run, now, job ? 'Cancelled' : 'AwaitingApproval',
      job ? 'ApprovalRevoked' : 'ApprovalRequired', job ? jobFields : {planDigest})
  }
  if (!job) {
    store.job = {id: identity, runUID: run.metadata.uid, planDigest, state: 'Running'}
    afterSubmit?.()
  }
  const {state, id} = store.job
  update(run, now, state, 'Job' + state, {jobID: id, planDigest})
}

// Callers validate the simulation contract and supply the single permitted namespace.
// An absent report never triggers deletion or cancellation of other objects.
function reconcile(store, afterSubmit, namespace = demoScope.namespace) {
  const {assessment, plan, run, report, now} = store
  for (const [kind, obj] of Object.entries({Assessment: assessment, InstallationPlan: plan,
    ValidationRun: run, ...(report && {EvidenceReport: report})})) {
    if (obj.kind !== kind || obj.apiVersion !== api || obj.spec.mode !== 'Simulation' ||
        obj.metadata.namespace !== namespace || !obj.metadata.uid) {
      throw new Error('Unsupported object or namespace')
    }
  }
  if (!run.status && !run.spec.cancel && !run.metadata.deletionTimestamp) {
    update(run, now, 'Pending', 'RunCreated')
  } else {
    reconcileRun(store, afterSubmit)
  }
  if (!report || report.metadata.deletionTimestamp || report.status?.phase === 'Available') return
  const proof = {liveEvidence: false, verdict: 'NOT_TESTED'}
  if (report.status?.runUID && report.status.runUID !== run.metadata.uid) {
    return update(report, now, 'Pending', 'RunReplaced', {...proof, runUID: report.status.runUID})
  }
  if (report.spec.runRef === run.metadata.name) proof.runUID = run.metadata.uid
  if (report.spec.runRef !== run.metadata.name || !terminal.has(run.status.phase)) {
    return update(report, now, 'Pending', 'WaitingForRun', proof)
  }
  const {phase, planDigest, jobID} = run.status
  update(report, now, 'Available', 'SimulationRecorded', {
    ...proof, runUID: run.metadata.uid, outcome: phase,
    ...(jobID && {jobID, planDigest})
  })
}

module.exports = {reconcile, settle, digest, directTarget, update}
