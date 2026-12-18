'use strict'
// Test adapter only: each invocation is a new process against the same API server.
const {sync, client} = require('../operator/manager.cjs')
const {election} = require('../operator/election.cjs')
const [port, directory, namespace, identity = 'first', mode] = process.argv.slice(2)
const api = client('127.0.0.1', Number(port), directory)
async function run() {
  let clock = 0
  const candidate = election(api, namespace, identity, () => clock)
  if (mode === 'advance') {
    if (await candidate.acquire()) throw new Error('premature takeover')
    clock = 31000
  }
  if (!await candidate.acquire()) return -1
  return sync(api, namespace, candidate.guard)
}
run().then(writes => console.log(writes))
  .catch(err => {console.error(err.code || 'failed'); process.exitCode = 1})
