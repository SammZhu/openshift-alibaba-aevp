'use strict'
const {test} = require('node:test')
const {once} = require('node:events')
const assert = require('node:assert/strict')
const {serve, sync} = require('../operator/manager.cjs')

test('readiness follows a successful sync, liveness is independent and shutdown closes the port', async () => {
  let release
  const gate = new Promise(resolve => { release = resolve })
  const api = async (path, lease) => {
    if (path.includes("/leases")) {
      if (!lease) throw Object.assign(new Error(), {code:404})
      return {...lease,metadata:{uid:"lease"}}
    }
    await gate
    return {items: [], metadata: {}}
  }
  const {health, stop} = serve(api, 'example', 0, '127.0.0.1')
  try {
    await once(health, 'listening')
    const probe = async path => (await fetch('http://127.0.0.1:' + health.address().port + path)).status
    assert.equal(await probe('/livez'), 200)
    assert.equal(await probe('/readyz'), 503)
    release()
    assert.equal(await probe('/readyz'), 200)
  } finally {
    stop()
    assert.equal(health.listening, false)
  }
})

test('only labelled, non-deleting objects from the local namespace can reach status', async () => {
  const label = {'aevp.sammzhu.github.io/managed': 'true'}
  const obj = {apiVersion:'aevp.sammzhu.github.io/v1alpha1', kind:'ValidationRun',
    spec:{mode:'Simulation', planRef:'missing', cancel:false}}
  const accepted = {namespace:'example', labels:label, name:'sample', generation:1, uid:'first', resourceVersion:'14'}
  const writes = []
  const api = async (path, data) => {
    if (path.includes("/configmaps/")) return {metadata:{}}
    if (data) return writes.push([path, data])
    const url = new URL(path, 'https://example.invalid')
    assert.equal(url.searchParams.get('labelSelector'), 'aevp.sammzhu.github.io/managed=true')
    if (!url.pathname.endsWith('/validationruns')) return {items:[], metadata:{}}
    if (!url.searchParams.get('continue')) {
      return {metadata:{continue:'part/2'}, items:[{...obj,metadata:accepted}]}
    }
    assert.equal(url.searchParams.get('continue'), 'part/2')
    return {metadata:{}, items:[{labels:{}}, {namespace:'external'}, {deletionTimestamp:'now'}]
      .map((change, i) => ({...obj,metadata:{...accepted,name:'ignored-'+i,...change}}))}
  }
  assert.equal(await sync(api, 'example'), 1)
  assert.ok(writes[0][0].endsWith('/validationruns/sample/status'))
  assert.equal(writes[0][1].status.phase, 'Blocked')
  assert.equal(writes[0][1].spec, undefined)
  assert.equal(writes[0][1].metadata.resourceVersion, '14')
  assert.equal(writes[0][1].metadata.uid, 'first')
  await assert.rejects(sync(api, '../other'))
  await assert.rejects(sync(async () => { throw new Error('denied') }, 'example'))
})

const {election} = require('../operator/election.cjs')
const {decision} = require('../operator/platform.cjs')

test('renewal resets observation, conflicts lose, old leaders fail closed', async () => {
  let time = 0, lease, conflict = false, revision = 0
  const api = async (path, data) => {
    if (data) {
      if (conflict) throw Object.assign(new Error(), {code:409})
      lease = structuredClone(data)
      lease.metadata.uid = 'only'
      lease.metadata.resourceVersion = String(++revision)
    }
    if (!lease) throw Object.assign(new Error(), {code:404})
    return structuredClone(lease)
  }
  const first = election(api, 'lab', 'a', () => time)
  const next = election(api, 'lab', 'b', () => time)
  assert.ok(await first.acquire())
  assert.equal(await next.acquire(), false)
  time = 16000
  assert.ok(await first.acquire())
  assert.equal(await next.acquire(), false)
  time = 31000
  assert.equal(await next.acquire(), false)
  await first.guard()
  time = 35000
  await assert.rejects(first.guard())
  time = 47000
  conflict = true
  assert.equal(await next.acquire(), false)
  await assert.rejects(next.guard())
  conflict = false
  assert.ok(await next.acquire())
  assert.equal(lease.spec.leaseTransitions, 1)
  lease.spec.holderIdentity = 'other'
  await assert.rejects(next.guard())
  lease.metadata.labels = {}
  await assert.rejects(first.acquire())
})

test('approval is scoped to identity, plan, kind and a bounded wall-clock window', () => {
  const target = {kind:'ValidationRun', metadata:{uid:'id',namespace:'lab'}}
  const valid = {kind:target.kind, uid:'id', namespace:'lab', planDigest:'digest', decision:'Approve',
    issuedAt:new Date(0).toISOString(), expiresAt:new Date(60000).toISOString()}
  const check = change => decision({id:JSON.stringify({...valid,...change})}, target, 'digest', 30000)
  assert.equal(check({}), 'Approve')
  for (const change of [{namespace:'other'},{uid:'old'},{kind:'PlatformInitialization'},
      {planDigest:'old'},{expiresAt:new Date(1000000).toISOString()},
      {issuedAt:new Date(31000).toISOString()},{expiresAt:'never'},{decision:'Auto'}]) {
    assert.notEqual(check(change), 'Approve')
  }
  assert.equal(decision({id:'{'}, target, 'digest', 0), 'Invalid')
})

const {ensure, observation} = require('../operator/ledger.cjs')

test('lost POST response, duplicate, competing creator and a replaced request', async () => {
  const expected = {metadata:{name:'job',namespace:'lab'}, spec:{runUID:'bound'},
    apiVersion:'example/v1',kind:'ExecutionRequest'}
  const stored = {...expected, metadata:{...expected.metadata,uid:'first'}}
  let state, posts = 0
  const api = async (path, data, method) => {
    if (method === 'POST') {
      posts++
      state = stored
      throw Object.assign(new Error('interrupted'), {code:posts === 1 ? 504 : 409})
    }
    if (!state) throw Object.assign(new Error(), {code:404})
    return state
  }
  const save = uid => ensure(api, '/queue', expected, async () => {}, uid)
  await assert.rejects(save(), {code:504})
  assert.equal(await save(), stored)
  assert.equal(posts, 1)
  state = null
  await assert.rejects(save('first'), {code:404})
  await assert.rejects(ensure(api, '/queue', expected, async () => { throw new Error('lease lost') }))
  assert.equal(posts, 1)
  assert.equal(await save(), stored)
  assert.equal(posts, 2)
  await assert.rejects(save('replaced'), /identity/)
  state = {...stored,spec:{runUID:'foreign'}}
  await assert.rejects(save(), /identity/)
})

test('observation stores only bounded identity, digests and outcome, with stable replay', () => {
  const map = {metadata:{uid:'map',resourceVersion:'1'},data:{target:'unsafe raw text'}}
  const target = {metadata:{namespace:'lab',uid:'target'},kind:'ValidationRun'}
  const record = observation(map, target, 'digest', 0)
  assert.equal(record.spec.result,'Invalid')
  assert.ok(!JSON.stringify(record).includes('unsafe raw text'))
  assert.deepEqual(observation(map, target, 'digest', 20), record)
  map.metadata.resourceVersion = '2'
  assert.notEqual(observation(map, target, 'digest', 20).metadata.name, record.metadata.name)
})

test('signed decisions bind the administrator-selected public key, reviewer, source and action', () => {
  const {sign,generateKeyPairSync} = require('node:crypto')
  const {identity,payload} = require('../operator/reviewer.cjs')
  const {publicKey,privateKey} = generateKeyPairSync('rsa',{modulusLength:3072})
  const pem = publicKey.export({type:'spki',format:'pem'})
  const review = {reviewer:'reader',sourceUID:'source',namespace:'lab',kind:'ValidationRun',
    uid:'uid',planDigest:'digest',decision:'Approve',issuedAt:'start',expiresAt:'end'}
  const trusted = {reader:pem, other:pem}
  const verify = (changes={}, source='source', keys=trusted) =>
    identity(JSON.stringify({...review,...changes}),source,keys)
  assert.equal(verify(),undefined)
  review.signature = sign('sha256',payload(review),privateKey).toString('base64')
  assert.equal(verify().reviewer,'reader')
  for (const change of [{reviewer:'other'},{decision:'Revoke'},{uid:'replaced'},{namespace:'other'},
    {planDigest:'replaced'},{expiresAt:'later'},{extra:'unexpected'}]) assert.equal(verify(change),undefined)
  assert.equal(verify({},'replaced'),undefined)
  assert.equal(verify({},'source',{}),undefined)
})
