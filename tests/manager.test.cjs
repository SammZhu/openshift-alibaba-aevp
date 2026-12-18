'use strict'
const {test} = require('node:test')
const {once} = require('node:events')
const assert = require('node:assert/strict')
const {serve, sync} = require('../operator/manager.cjs')

test('readiness follows a successful sync, liveness is independent and shutdown closes the port', async () => {
  let release
  const gate = new Promise(resolve => { release = resolve })
  const api = async () => {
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
