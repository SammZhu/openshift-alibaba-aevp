'use strict'
const {isDeepStrictEqual} = require('node:util')
const {digest, update} = require('./controller.cjs')
const {decision} = require('./platform.cjs')

// A lost POST response is reconciled by name. Never adopt a different intent.
async function ensure(api, collection, expected, beforeCreate, expectedUID) {
  const path = collection + '/' + expected.metadata.name
  let saved
  try {
    saved = await api(path)
  } catch (err) {
    if (err.code !== 404 || expectedUID) throw err
    await beforeCreate()
    try {
      saved = await api(collection, expected, 'POST')
    } catch (conflict) {
      if (conflict.code !== 409) throw conflict
      saved = await api(path)
    }
  }
  const m = saved.metadata
  if (!m.uid || (expectedUID && m.uid !== expectedUID) || m.deletionTimestamp ||
      m.ownerReferences?.length || m.namespace !== expected.metadata.namespace ||
      m.name !== expected.metadata.name || saved.kind !== expected.kind ||
      saved.apiVersion !== expected.apiVersion || !isDeepStrictEqual(saved.spec, expected.spec)) {
    throw new Error('ledger identity mismatch')
  }
  return saved
}

function observation(map, obj, planDigest, now) {
  const {namespace, uid} = obj.metadata
  const data = map.data || {}
  const result = decision(map.authenticated || (data[uid] ? {[uid]:'invalid'} : {}), obj, planDigest, now)
  const spec = {targetKind:obj.kind, targetUID:uid, planDigest, result, ...map.identities?.[uid],
    sourceUID:map.metadata?.uid || 'absent', sourceVersion:map.metadata?.resourceVersion || 'absent',
    entryHash:digest(data[uid] ?? null)}
  return {apiVersion:obj.apiVersion, kind:'ApprovalRecord', spec,
    metadata:{namespace, name:'review-' + digest([namespace,spec])}}
}

// Only called after Running and the original approval name have been persisted.
// A receipt belongs to exactly one request incarnation and one approved plan.
async function external(api, base, run, audit, entry, now, guard) {
  const {namespace,uid} = run.metadata
  const {jobID, planDigest, approvalRef, requestUID} = run.status
  const fields = {jobID,planDigest,approvalRef,...(requestUID && {requestUID})}
  if (!approvalRef) return update(run, now, 'Failed', 'MissingApprovalRecord', fields)
  if (approvalRef !== audit.metadata.name) {
    // Other reviewers can update unrelated keys in the same ConfigMap.
    const original = await api(base + 'approvalrecords/' + approvalRef)
    const expected = {...audit.spec, sourceVersion:original.spec.sourceVersion}
    if (original.metadata.deletionTimestamp || !isDeepStrictEqual(original.spec, expected) ||
        approvalRef !== 'review-' + digest([namespace,expected])) {
      return update(run, now, 'Cancelled', 'ApprovalReplaced', fields)
    }
  }
  const request = {apiVersion:run.apiVersion, kind:'ExecutionRequest',
    metadata:{namespace,name:'job-' + digest([namespace,uid])},
    spec:{mode:'Simulation',runName:run.metadata.name,runUID:uid,jobID,planDigest,approval:approvalRef,
      expiresAt:new Date(JSON.parse(entry).expiresAt).toISOString()}}
  const saved = await ensure(api, base + 'executionrequests', request, guard, requestUID)
  fields.requestUID = saved.metadata.uid
  if (!saved.status) return update(run, now, 'Running', 'WaitingForReceipt', fields)
  const receipt = saved.status
  if (receipt.jobID !== jobID || receipt.requestUID !== fields.requestUID ||
      !['Succeeded','Failed'].includes(receipt.outcome)) {
    return update(run, now, 'Failed', 'InvalidReceipt', fields)
  }
  update(run, now, receipt.outcome, 'Executor' + receipt.outcome, fields)
}

module.exports = {ensure, observation, external}
