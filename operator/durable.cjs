'use strict'

const {readFileSync} = require('node:fs')
const {initialize,step} = require('./step.cjs')
const {readHub,demoScope} = require('../src/acm.js')
const {deliveryPlan,observeApplication} = require('../src/gitops.js')
const {action,docs,key,saved,observation,revision,route} = JSON.parse(readFileSync(0,'utf8'))
const state = saved || initialize(docs,key)
if (!saved && route) state.route = route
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

function execute() {
  if (action === 'prepare') {
    step(state,'reconcile')
    step(state,'reconcile')
    step(state,'approve')
  } else {
    step(state,'reconcile')
    if (action === 'observe' && state.job.state === 'Running') {
      if (state.route?.delivery === 'Manual') {
        // Manual runs have no GitOps sync or health observation.
        step(state, observation === 'healthy' ? 'success' : 'failure')
        return
      }
      const {delivery,release} = structuredClone(intent)
      const target = state.assessment.spec.target
      let pair
      if (state.route?.fleet === 'Direct') {
        const row = require('./controller.cjs').directTarget(target)
        pair = require('../src/gitops.js').directPlan(delivery,release,row,name)
      } else {
        const hub = require('../fixtures/acm.json').isolated.find(h=>h.id===target.hub)
        const row = readHub(hub,hub.id,{...demoScope,asOf:state.now}).rows.find(r=>r.uid===target.uid)
        pair = deliveryPlan(delivery,release,row,name)
      }
      const {applicationSet,application} = pair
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
}
execute()
process.stdout.write(JSON.stringify(result))
