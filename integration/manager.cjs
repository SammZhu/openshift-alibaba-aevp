'use strict'
// Test adapter only. This file and the client arguments are not part of the image.
const {sync, client} = require('../operator/manager.cjs')
const [port, directory, namespace] = process.argv.slice(2)
sync(client('127.0.0.1', Number(port), directory), namespace)
  .then(writes => console.log(writes))
  .catch(err => {console.error(err.code || 'failed'); process.exitCode = 1})
