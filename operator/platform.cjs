'use strict'
const {digest, update} = require('./controller.cjs')
const {isDeepStrictEqual} = require('node:util')
const storefront = require('../gitops/storefront.json')
const object = obj => [obj.metadata.uid, obj.spec]

function decision(records, target, planDigest, now) {
  const text = records[target.metadata.uid]
  if (!text) return 'Pending'
  let record
  try { record = JSON.parse(text) } catch { return 'Invalid' }
  if (!record || record.uid !== target.metadata.uid || record.namespace !== target.metadata.namespace ||
      record.kind !== target.kind || record.planDigest !== planDigest ||
      !['Approve','Reject','Revoke'].includes(record.decision)) return 'Invalid'
  if (record.decision !== 'Approve') return record.decision
  const from = Date.parse(record.issuedAt)
  const until = Date.parse(record.expiresAt)
  return typeof record.issuedAt === 'string' && typeof record.expiresAt === 'string' &&
    from <= now && now < until && until - from <= 900000 ? 'Approve' : 'Expired'
}

function platform([platforms, integrations, bindings, checks, initializations], records, now) {
  for (const b of bindings.values()) {
    const i = integrations.get(b.spec.integrationRef)
    const p = platforms.get(b.spec.platformRef)
    const valid = i && p && p.spec.integrationRefs.includes(i.metadata.name) &&
      i.spec.platformRef === p.metadata.name && i.spec.credentialRef === b.metadata.name &&
      b.spec.access === (i.spec.strategy === 'Install' ? 'Initialize' : 'Observe') &&
      b.spec.secretRef === 'fixture-' + i.spec.component
    update(b, now, valid ? 'Ready' : 'Blocked', valid ? 'FixtureBound' : 'InvalidBinding',
      valid ? {bindingUID:b.metadata.uid} : {})
  }
  for (const i of integrations.values()) {
    const p = platforms.get(i.spec.platformRef)
    const b = bindings.get(i.spec.credentialRef)
    const valid = p?.spec.integrationRefs.includes(i.metadata.name) &&
      (i.spec.strategy === 'Native' || (b?.status.phase === 'Ready' && b.spec.integrationRef === i.metadata.name))
    if (!valid) update(i, now, 'Blocked', 'InvalidReference')
    else if (i.spec.strategy === 'Disabled') update(i, now, 'Skipped', 'IntegrationDisabled')
    else update(i, now, 'Ready', 'SimulationOnly', {capabilities:[i.spec.component], resourceUID:i.metadata.uid})
  }
  for (const p of platforms.values()) {
    const refs = p.spec.integrationRefs.map(ref => integrations.get(ref))
    const valid = refs.length === 3 && refs.every(i => i && i.spec.platformRef === p.metadata.name &&
      ['Ready','Skipped'].includes(i.status.phase)) && new Set(refs.map(i => i.spec.component)).size === 3
    if (!valid) update(p, now, 'Blocked', 'InvalidIntegrations')
    else {
      const inputs = refs.map(i => [object(i), i.spec.credentialRef ? object(bindings.get(i.spec.credentialRef)) : null])
      update(p, now, 'Ready', 'PlanComputed', {activePlan:digest([p.metadata.namespace, object(p), inputs])})
    }
  }
  for (const h of checks.values()) {
    const p = platforms.get(h.spec.platformRef)
    const valid = p?.status.phase === 'Ready' && isDeepStrictEqual(h.spec.integrationRefs, p.spec.integrationRefs)
    update(h, now, valid ? 'Ready' : 'Blocked', valid ? 'ReferencesVerified' : 'PlatformMismatch',
      {blockers:valid ? [] : ['invalid-platform'], warnings:['simulation-only']})
  }
  for (const init of initializations.values()) {
    if (init.status?.phase === 'Rejected') continue
    const p = platforms.get(init.spec.platformRef)
    const h = checks.get(init.spec.healthRef)
    if (!p || h?.status.phase !== 'Ready' || h.spec.platformRef !== p.metadata.name ||
        init.spec.planDigest !== p.status.activePlan) {
      update(init, now, 'Blocked', 'PlanMismatch')
      continue
    }
    if (init.status?.phase === 'Complete') continue
    const result = decision(records, init, p.status.activePlan, Date.parse(now))
    if (result === 'Approve') {
      const completed = p.spec.integrationRefs.filter(ref => integrations.get(ref).status.phase === 'Ready')
      update(init, now, 'Complete', 'SimulationRecorded', {attempts:1, completed})
    } else if (['Reject','Revoke'].includes(result)) update(init, now, 'Rejected', 'Approval' + result)
    else update(init, now, 'AwaitingApproval', 'Approval' + result)
  }
}

function intent(run, deliveries, releases) {
  return [...releases.values()].filter(r => r.spec.runRef === run.metadata.name)
    .sort((a,b) => a.metadata.name.localeCompare(b.metadata.name))
    .map(r => {
      const delivery = deliveries.get(r.spec.deliveryRef)
      return [object(r), delivery ? object(delivery) : null]
    })
}

function delivery(deliveries, releases, runs, now) {
  for (const d of deliveries.values()) {
    const valid = isDeepStrictEqual(d.spec, storefront.delivery.spec)
    update(d, now, valid ? 'Ready' : 'Blocked', valid ? 'FixtureVerified' : 'InvalidDelivery')
  }
  for (const r of releases.values()) {
    const d = deliveries.get(r.spec.deliveryRef)
    const run = runs.get(r.spec.runRef)
    const bound = r.status?.runUID || run?.metadata.uid
    const valid = d?.status.phase === 'Ready' && run && bound === run.metadata.uid &&
      isDeepStrictEqual(r.spec, storefront.release.spec) && run.status?.phase === 'Succeeded' &&
      run.currentDigest && run.status.planDigest === run.currentDigest &&
      run.status.jobID === digest([run.metadata.namespace,run.metadata.uid,run.currentDigest])
    update(r, now, valid ? 'Healthy' : 'Blocked', valid ? 'SimulatedSync' : 'UnverifiedRelease',
      {...(bound && {runUID:bound}), ...(valid ? {sync:'Synced', health:'Healthy', observedRevision:r.spec.revision} : {})})
  }
}
module.exports = {decision, platform, intent, delivery}
