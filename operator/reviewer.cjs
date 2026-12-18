'use strict'
const {createHash, createPublicKey, sign, verify} = require('node:crypto')
const fs = require('node:fs')
const fields = ['reviewer','sourceUID','namespace','kind','uid','planDigest','decision','issuedAt','expiresAt']

function payload(record) {
  if (!fields.every(k => typeof record[k] === 'string') ||
      !/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,126}$/.test(record.reviewer)) throw new Error('invalid identity')
  return Buffer.from(JSON.stringify(['aevp-review-v1', ...fields.map(k => record[k])]))
}

function identity(text, sourceUID, trusted) {
  try {
    const record = JSON.parse(text)
    if (record.sourceUID !== sourceUID || !Object.hasOwn(trusted, record.reviewer) ||
        Object.keys(record).length !== fields.length + 1 || typeof record.signature !== 'string') return
    const pem = trusted[record.reviewer]
    if (!pem.startsWith('-----BEGIN PUBLIC KEY-----')) return
    const key = createPublicKey(pem)
    if (key.asymmetricKeyType !== 'rsa' || key.asymmetricKeyDetails.modulusLength < 3072 ||
        !verify('sha256', payload(record), key, Buffer.from(record.signature,'base64'))) return
    return {reviewer:record.reviewer, keyHash:createHash('sha256')
      .update(key.export({type:'spki',format:'der'})).digest('hex')}
  } catch { return undefined }
}

// Only validated entries reach either state machine. Keep original bytes for audit hashing.
function authenticate(map, trust) {
  map.authenticated = Object.create(null)
  map.identities = Object.create(null)
  for (const [uid, text] of Object.entries(map.data || {})) {
    const actor = identity(text, map.metadata.uid, trust)
    if (actor) map.identities[uid] = actor
    map.authenticated[uid] = actor ? text : 'invalid'
  }
  return map
}

if (require.main === module) {
  const record = JSON.parse(fs.readFileSync(0,'utf8'))
  const key = fs.readFileSync(process.argv[2])
  record.signature = sign('sha256', payload(record), key).toString('base64')
  if (!identity(JSON.stringify(record), record.sourceUID, {[record.reviewer]:createPublicKey(key).export({type:'spki',format:'pem'})})) throw new Error('invalid key')
  console.log(JSON.stringify(record))
}
module.exports = {authenticate, identity, payload}
