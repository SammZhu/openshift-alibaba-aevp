'use strict'

const https = require('node:https')
const http = require('node:http')
const fs = require('node:fs')
const {isDeepStrictEqual} = require('node:util')
const {ensure, observation, external} = require('./ledger.cjs')
const {authenticate} = require('./reviewer.cjs')
const {platform, intent, delivery} = require('./platform.cjs')
const {election} = require('./election.cjs')
const {reconcile, update, digest} = require('./controller.cjs')
const {demoScope} = require('../src/acm.js')
const snapshots = require('../fixtures/acm.json').isolated
const types = ['assessments', 'installationplans', 'validationruns', 'evidencereports',
  'aevpplatforms','platformintegrations','credentialbindings','platformhealthchecks',
  'platforminitializations','applicationdeliveries','applicationreleases']
const label = 'aevp.sammzhu.github.io/managed'
const group = 'aevp.sammzhu.github.io/v1alpha1'
const account = '/var/run/secrets/kubernetes.io/serviceaccount'
const dns = /^[a-z0-9]([-a-z0-9]*[a-z0-9])?$/

// Read projected credentials on every request. Never consult kubeconfig or follow redirects.
function client(hostname, port, directory) {
  return (path, object, method = object ? 'PUT' : 'GET') => new Promise((resolve, reject) => {
    const headers = {Authorization: 'Bearer ' + fs.readFileSync(directory + '/token', 'utf8').trim()}
    if (object) headers['Content-Type'] = 'application/json'
    const req = https.request({hostname, port, path, method,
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
        if (res.statusCode !== 200 && res.statusCode !== 201) return reject(Object.assign(new Error('API request failed'), {code: res.statusCode}))
        try { resolve(JSON.parse(Buffer.concat(chunks))) } catch (err) { reject(err) }
      })
    })
    req.on('error', reject)
    req.end(object ? JSON.stringify(object) : undefined)
  })
}

async function approvals(api, namespace) {
  try {
    const map = await api('/api/v1/namespaces/' + namespace + '/configmaps/aevp-approvals')
    if (map.metadata.deletionTimestamp) return {}
    let trust
    try {
      trust = await api('/api/v1/namespaces/' + namespace + '/configmaps/aevp-reviewers')
    } catch (err) {
      if (err.code !== 404) throw err
    }
    return authenticate(map, trust?.metadata?.deletionTimestamp ? {} : trust?.data || {})
  } catch (err) {
    if (err.code !== 404) throw err
    return {}
  }
}

function jobFields(run) {
  const {planDigest,jobID,approvalRef,requestUID} = run.status || {}
  return {planDigest,jobID,approvalRef,requestUID}
}

async function sync(api, namespace, guard = async () => {}) {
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
  const [deliveries, releases] = collections.slice(9)
  const map = await approvals(api, namespace)
  const records = map.authenticated || {}
  const observed = new Map()
  async function audit(obj, planDigest) {
    const record = observation(map, obj, planDigest, Date.parse(now))
    if (record.spec.result !== 'Pending' || obj.status?.phase === 'Running') {
      await ensure(api, base + 'approvalrecords', record, guard)
    }
    observed.set(obj, record)
    return record
  }
  async function confirm(obj) {
    const record = observed.get(obj)
    const fresh = await approvals(api, namespace)
    if (!record || record.spec.result !== 'Approve' ||
        observation(fresh, obj, record.spec.planDigest, Date.now()).metadata.name !== record.metadata.name) {
      throw new Error('approval changed')
    }
    await guard()
  }
  const previous = new Map(collections.flatMap(c => Array.from(c.values(), o => [o, o.status])))
  const now = new Date().toISOString()
  platform(collections.slice(4, 9), records, now)
  for (const init of collections[8].values()) {
    if (!['Complete','Rejected'].includes(previous.get(init)?.phase) && init.status.phase !== 'Blocked') {
      await audit(init, init.spec.planDigest)
    }
  }
  for (const run of runs.values()) {
    const plan = plans.get(run.spec.planRef)
    const assessment = assessments.get(plan?.spec.assessmentRef)
    const terminal = ['Cancelled','Succeeded','Failed'].includes(run.status?.phase)
    if (run.spec.cancel && !terminal) {
      update(run, now, 'Cancelled', 'CancellationRequested', jobFields(run))
      continue
    }
    if (!plan || !assessment) {
      if (run.status?.phase === 'Running') update(run, now, 'Cancelled', 'DependencyLost',
        jobFields(run))
      else if (!terminal) update(run, now, 'Blocked', 'MissingDependency')
      continue
    }
    // Recompute admission from immutable inputs, never from an earlier status.
    const probe = {...run, status:{phase:'Pending',conditions:[]}, spec:{...run.spec,cancel:false}}
    reconcile({assessment, plan, run:probe, snapshots, now:demoScope.asOf}, undefined, namespace)
    if (probe.status.phase === 'AwaitingApproval') {
      const links = intent(run, deliveries, releases)
      run.currentDigest = links.length ? digest([probe.status.planDigest, links]) : probe.status.planDigest
      if (run.spec.executor) run.currentDigest = digest([run.currentDigest,run.spec.executor])
    }
    if (terminal) continue
    if (!run.currentDigest) {
      if (run.status?.phase === 'Running') update(run, now, 'Cancelled', 'AdmissionLost',
        jobFields(run))
      else update(run, now, 'Blocked', 'AdmissionDenied')
      continue
    }
    const fields = {planDigest:run.currentDigest}
    const record = await audit(run, run.currentDigest)
    const result = record.spec.result
    if (!run.status) update(run, now, 'Pending', 'RunCreated', fields)
    else if (run.status.phase === 'Running') {
      const valid = result === 'Approve' && run.status.planDigest === run.currentDigest &&
        run.status.jobID === digest([namespace,run.metadata.uid,run.currentDigest])
      if (valid && run.spec.executor) {
        await external(api, base, run, record, records[run.metadata.uid], now, async () => {
          const page = await api(base + 'validationruns?fieldSelector=metadata.name%3D' + encodeURIComponent(run.metadata.name))
          const latest = page.items[0]?.metadata
          if (latest?.uid !== run.metadata.uid || latest.resourceVersion !== run.metadata.resourceVersion ||
              latest.deletionTimestamp) throw new Error('run changed')
          await confirm(run)
        })
      } else update(run, now, valid ? 'Succeeded' : 'Cancelled', valid ? 'SimulationCompleted' : 'ApprovalLost',
        jobFields(run))
    } else if (result === 'Approve') {
      update(run, now, 'Running', 'SimulationStarted',
        {...fields, approvalRef:record.metadata.name, jobID:digest([namespace,run.metadata.uid,run.currentDigest])})
    } else if (['Reject','Revoke'].includes(result)) {
      update(run, now, 'Cancelled', 'Approval' + result, fields)
    } else update(run, now, 'AwaitingApproval', 'Approval' + result, fields)
  }
  delivery(deliveries, releases, runs, now)
  for (const report of reports.values()) {
    if (report.status?.phase === 'Available') continue
    const run = runs.get(report.spec.runRef)
    const proof = {verdict: 'NOT_TESTED', liveEvidence: false}
    const bound = report.status?.runUID
    if (bound && bound !== run?.metadata.uid) {
      update(report, now, 'Pending', 'RunReplaced', {...proof, runUID: bound})
    } else if (['Cancelled','Succeeded','Failed'].includes(run?.status?.phase)) {
      const {phase,jobID,planDigest} = run.status
      update(report, now, 'Available', 'SimulationRecorded', {...proof, runUID:run.metadata.uid,
        outcome:phase, ...(jobID && {jobID,planDigest})})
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
      await guard()
      if (['Running','Succeeded','Complete'].includes(obj.status.phase)) {
        await confirm(obj)
      }
      await api(base + types[i] + '/' + encodeURIComponent(name) + '/status',
        {apiVersion: group, kind: obj.kind, metadata: {name, namespace, uid, resourceVersion}, status: obj.status})
      writes++
    }
  }
  return writes
}

function serve(api, namespace, port = 8081, address = '0.0.0.0') {
  if (!dns.test(namespace) || namespace.length > 63) throw new Error('invalid namespace')
  const lease = election(api, namespace)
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
      if (await lease.acquire()) {
        await sync(api, namespace, async () => {
          if (stopping) throw new Error('stopping')
          await lease.guard()
        })
      }
      lastOK = Date.now()
    } catch (err) {
      lastOK = 0
      console.error('Reconciliation deferred', Number.isInteger(err.code) ? err.code : 'unavailable')
    }
    if (!stopping) timer = setTimeout(cycle, 5000)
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
