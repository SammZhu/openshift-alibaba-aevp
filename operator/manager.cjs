'use strict'

const https = require('node:https')
const http = require('node:http')
const fs = require('node:fs')
const {isDeepStrictEqual} = require('node:util')
const {reconcile, update} = require('./controller.cjs')
const {demoScope} = require('../src/acm.js')
const snapshots = require('../fixtures/acm.json').isolated
const types = ['assessments', 'installationplans', 'validationruns', 'evidencereports']
const label = 'aevp.sammzhu.github.io/managed'
const group = 'aevp.sammzhu.github.io/v1alpha1'
const account = '/var/run/secrets/kubernetes.io/serviceaccount'
const dns = /^[a-z0-9]([-a-z0-9]*[a-z0-9])?$/

// Read projected credentials on every request. Never consult kubeconfig or follow redirects.
function client(hostname, port, directory) {
  return (path, object) => new Promise((resolve, reject) => {
    const headers = {Authorization: 'Bearer ' + fs.readFileSync(directory + '/token', 'utf8').trim()}
    if (object) headers['Content-Type'] = 'application/json'
    const req = https.request({hostname, port, path, method: object ? 'PUT' : 'GET',
      ca: fs.readFileSync(directory + '/ca.crt'), headers, agent: false, signal: AbortSignal.timeout(8000)
    }, res => {
      const chunks = []
      let size = 0
      res.on('error', reject)
      res.on('data', chunk => {
        size += chunk.length
        if (size > 16 * 1024 * 1024) return res.destroy(new Error('response too large'))
        chunks.push(chunk)
      })
      res.on('end', () => {
        if (res.statusCode !== 200) return reject(Object.assign(new Error('API request failed'), {code: res.statusCode}))
        try { resolve(JSON.parse(Buffer.concat(chunks))) } catch (err) { reject(err) }
      })
    })
    req.on('error', reject)
    req.end(object ? JSON.stringify(object) : undefined)
  })
}

async function sync(api, namespace) {
  if (!dns.test(namespace) || namespace.length > 63) throw new Error('invalid namespace')
  const base = '/apis/' + group + '/namespaces/' + namespace + '/'
  const collections = await Promise.all(types.map(async type => {
    const items = new Map()
    let cursor = ''
    do {
      const query = new URLSearchParams({labelSelector: label + '=true', limit: '100', continue: cursor})
      const page = await api(base + type + '?' + query)
      for (const obj of page.items) {
        const m = obj.metadata
        if (m.namespace === namespace && m.labels?.[label] === 'true' && !m.deletionTimestamp &&
            m.uid && m.resourceVersion && obj.spec.mode === 'Simulation' && obj.apiVersion === group) {
          items.set(m.name, obj)
        }
      }
      cursor = page.metadata.continue
    } while (cursor)
    return items
  }))
  const [assessments, plans, runs, reports] = collections
  // Only status changes go back, with the UID and resourceVersion seen in this cycle.
  const previous = new Map(collections.flatMap(c => Array.from(c.values(), o => [o, o.status])))
  const now = new Date().toISOString()
  for (const run of runs.values()) {
    const plan = plans.get(run.spec.planRef)
    const assessment = assessments.get(plan?.spec.assessmentRef)
    if (run.status?.jobID || ['Running', 'Succeeded', 'Failed'].includes(run.status?.phase)) continue
    if (!plan || !assessment) {
      if (run.spec.cancel) update(run, now, 'Cancelled', 'CancellationRequested')
      else update(run, now, 'Blocked', 'MissingDependency')
      continue
    }
    // Synthetic ACM time is fixed. No approval, executor or customer credentials exist here.
    reconcile({assessment, plan, run, snapshots, now: demoScope.asOf}, undefined, namespace)
  }
  for (const report of reports.values()) {
    if (report.status?.phase === 'Available') continue
    const run = runs.get(report.spec.runRef)
    const proof = {verdict: 'NOT_TESTED', liveEvidence: false}
    const bound = report.status?.runUID
    if (bound && bound !== run?.metadata.uid) {
      update(report, now, 'Pending', 'RunReplaced', {...proof, runUID: bound})
    } else if (run?.status?.phase === 'Cancelled' && run.spec.cancel && !run.status.jobID) {
      update(report, now, 'Available', 'SimulationRecorded', {...proof, runUID: run.metadata.uid, outcome: 'Cancelled'})
    } else {
      if (run) proof.runUID = run.metadata.uid
      update(report, now, 'Pending', 'WaitingForRun', proof)
    }
  }
  let writes = 0
  for (const [i, items] of collections.entries()) {
    for (const obj of items.values()) {
      const old = previous.get(obj)
      if (isDeepStrictEqual(old, obj.status)) continue
      const condition = obj.status.conditions[0]
      if (old?.conditions[0].status !== condition.status) condition.lastTransitionTime = now
      const {name, uid, resourceVersion} = obj.metadata
      await api(base + types[i] + '/' + encodeURIComponent(name) + '/status',
        {apiVersion: group, kind: obj.kind, metadata: {name, namespace, uid, resourceVersion}, status: obj.status})
      writes++
    }
  }
  return writes
}

function serve(api, namespace, port = 8081, address = '0.0.0.0') {
  if (!dns.test(namespace) || namespace.length > 63) throw new Error('invalid namespace')
  let lastOK = 0
  let stopping = false
  const health = http.createServer((req, res) => {
    res.statusCode = req.url === '/livez' || (req.url === '/readyz' && Date.now() - lastOK < 45000) ? 200 : 503
    res.end()
  }).listen(port, address)
  let timer
  const stop = () => { stopping = true; clearTimeout(timer); health.close() }
  process.once('SIGTERM', stop)
  process.once('SIGINT', stop)
  async function cycle() {
    try {
      await sync(api, namespace)
      lastOK = Date.now()
    } catch (err) {
      console.error('Reconciliation deferred', Number.isInteger(err.code) ? err.code : 'unavailable')
    }
    if (!stopping) timer = setTimeout(cycle, 10000)
  }
  cycle()
  return {health, stop}
}

module.exports = {sync, client, serve}
if (require.main === module) {
  if (process.argv[2] === '--self-test') {
    if (!process.getuid() || !snapshots.length) process.exitCode = 1
    else console.log('Simulation only, uid=' + process.getuid())
  } else {
    try {
      const namespace = fs.readFileSync(account + '/namespace', 'utf8').trim()
      serve(client('kubernetes.default.svc', 443, account), namespace)
    } catch {
      console.error('Service account unavailable')
      process.exitCode = 1
    }
  }
}
