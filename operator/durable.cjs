'use strict'

const {readFileSync} = require('node:fs')
const {initialize,step} = require('./step.cjs')
const {readHub,demoScope} = require('../src/acm.js')
const {deliveryPlan,observeApplication} = require('../src/gitops.js')
const {action,docs,key,saved,observation,revision} = JSON.parse(readFileSync(0,'utf8'))
const state = saved || initialize(docs,key)
const name = state.run.metadata.name
const intent = saved?.intent || require('../gitops/storefront.json')
if (!saved && revision) intent.release.spec.revision = revision
intent.release.spec.runRef = name
state.intent = intent
const result = {state}

function status(obj,phase,details={}) {
  const ready = ['Healthy','Ready'].includes(phase) ? 'True' : 'False'
  obj.status = {phase,observedGeneration:1,...details,conditions:[{
    type:'Ready',status:ready,observedGeneration:1,reason:phase,
    message:'Offline GitOps: '+phase,lastTransitionTime:state.now
  }]}
}

if (action === 'prepare') {
  step(state,'reconcile')
  step(state,'reconcile')
  step(state,'approve')
} else {
  step(state,'reconcile')
  if (action === 'observe' && state.job.state === 'Running') {
    const {delivery,release} = structuredClone(intent)
    const target = state.assessment.spec.target
    const hub = require('../fixtures/acm.json').isolated.find(h=>h.id===target.hub)
    const row = readHub(hub,hub.id,{...demoScope,asOf:state.now}).rows.find(r=>r.uid===target.uid)
    const {applicationSet,application} = deliveryPlan(delivery,release,row,name)
    const actual = structuredClone(application)
    actual.status = {
      sync:{revision:observation === 'drift' ? release.spec.previousRevision : release.spec.revision,
        status:'Synced'},
      health:{status:observation === 'degraded' ? 'Degraded' : 'Healthy'}
    }
    const summary = observeApplication(application,actual)
    status(delivery,'Ready')
    status(release,summary.phase,summary)
    result.gitops = {applicationSet,application:actual,delivery,release}
    if (summary.phase === 'Healthy') step(state,'success')
    if (summary.phase === 'Degraded') step(state,'failure')
  }
}
process.stdout.write(JSON.stringify(result))
