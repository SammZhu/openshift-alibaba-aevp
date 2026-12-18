// Pure offline adapter shared by Node and the standalone page. No cluster client.
function deliveryPlan(delivery, release, row, runName) {
  if (!row || !row.decision || row.compliance !== 'Compliant' || row.state !== 0 ||
      row.placement !== delivery.spec.placement) throw new Error('Placement denied')
  return renderApplication(delivery,release,row,runName,{'aevp/decision':row.decision,'aevp/hub':row.hub,'aevp/uid':row.uid})
}

// Explicit list, without claiming a Placement or Policy observation.
function directPlan(delivery, release, row, runName) {
  if (!row || row.hub !== 'direct' || !row.uid) throw new Error('Direct release denied')
  return renderApplication(delivery,release,row,runName,{'aevp/uid':row.uid,'aevp/source':'direct'})
}

function renderApplication(delivery, release, row, runName, annotations) {
  const d = delivery.spec, r = release.spec
  if (row.reasons.length || ![0,1].includes(row.cloud) ||
      row.name !== runName || d.tenant !== row.tenant || d.project !== row.namespace ||
      delivery.metadata.namespace !== row.namespace || release.metadata.namespace !== row.namespace ||
      d.mode !== 'Simulation' || r.mode !== 'Simulation' || r.deliveryRef !== delivery.metadata.name ||
      r.runRef !== runName || r.revision === r.previousRevision ||
      !/^[0-9a-f]{40}$/.test(r.revision) || !/^sha256:[a-f0-9]{64}$/.test(r.imageDigest)) {
    throw new Error('GitOps target or release denied')
  }
  const name = d.application + '-' + row.name
  const spec = {project:d.project, destination:{name:row.name,namespace:row.namespace},
    source:{repoURL:d.repository,targetRevision:r.revision,path:'overlays/'+row.name,
      kustomize:{images:[d.application+'@'+r.imageDigest]}}}
  const application = {apiVersion:'argoproj.io/v1alpha1',kind:'Application',
    metadata:{name,namespace:row.namespace,annotations},spec}
  const applicationSet = {apiVersion:application.apiVersion,kind:'ApplicationSet',
    metadata:{name,namespace:row.namespace},spec:{
      generators:[{list:{elements:[{cluster:row.name}]}}],
      syncPolicy:{applicationsSync:'create-update',preserveResourcesOnDeletion:true},
      template:{metadata:{name:d.application+'-{{cluster}}',annotations},
        spec:{...spec,destination:{...spec.destination,name:'{{cluster}}'}}}
    }}
  return {applicationSet,application}
}

function observeApplication(expected, actual) {
  const a = actual?.metadata, e = expected.metadata
  if (actual?.kind !== 'Application' || actual.apiVersion !== expected.apiVersion ||
      a?.name !== e.name || a.namespace !== e.namespace ||
      Object.entries(e.annotations).some(([k,v])=>a.annotations?.[k] !== v) ||
      actual.spec?.project !== expected.spec.project ||
      actual.spec?.destination?.name !== expected.spec.destination.name ||
      actual.spec.destination.namespace !== expected.spec.destination.namespace ||
      actual.spec?.source?.repoURL !== expected.spec.source.repoURL ||
      actual.spec.source.path !== expected.spec.source.path ||
      actual.spec.source.targetRevision !== expected.spec.source.targetRevision ||
      JSON.stringify(actual.spec.source.kustomize?.images) !== JSON.stringify(expected.spec.source.kustomize.images)) {
    return {phase:'Blocked',sync:'Unknown',health:'Unknown'}
  }
  const status = actual.status
  const observedRevision = status?.sync?.revision
  if(!/^[a-f0-9]{40}$/.test(observedRevision)) return {phase:'Blocked',sync:'Unknown',health:'Unknown'}
  const sync = status.sync.status === 'Synced' && observedRevision === expected.spec.source.targetRevision
    ? 'Synced' : 'OutOfSync'
  const health = ['Progressing','Healthy','Degraded'].includes(status.health?.status)
    ? status.health.status : 'Unknown'
  const phase = sync !== 'Synced' ? 'OutOfSync' : health === 'Unknown' ? 'Blocked' : health
  return {phase,observedRevision,sync,health}
}

if (typeof module !== 'undefined') module.exports = {deliveryPlan, directPlan, observeApplication}
