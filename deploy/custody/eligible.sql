SELECT e.id,a.attempt,a.frozen,d.intent,e.claim
FROM executions e JOIN installation_attempts a ON a.execution=e.id
JOIN deployment_confirmations c ON c.frozen=a.frozen AND c.attempt=a.attempt AND c.actor=a.actor
JOIN frozen_plans p ON p.digest=a.frozen
JOIN deployment_targets d ON d.execution=e.id
WHERE e.phase='Running' AND e.kind='Installation' AND e.claim IS NOT NULL
AND e.request_key='install-'||a.frozen AND e.payload->>'frozen'=a.frozen
AND p.decision='Approved' AND p.author<>p.reviewer AND a.actor<>p.reviewer
AND a.released IS NULL AND c.consumed IS NOT NULL
AND d.provider='Local' AND d.state='Running'
AND (SELECT count(*) FROM deployment_targets t WHERE t.execution=e.id)=1
AND a.acquired BETWEEN clock_timestamp()-interval '6 hours' AND clock_timestamp()
