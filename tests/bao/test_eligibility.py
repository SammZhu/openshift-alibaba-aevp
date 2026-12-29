"""Exercise the deployed eligibility predicate with local synthetic rows."""
from pathlib import Path
import sqlite3

sql = (Path(__file__).resolve().parents[2] / 'deploy/custody/eligible.sql').read_text()
sql = sql.replace("clock_timestamp()-interval '6 hours'", "78400").replace("clock_timestamp()", "100000")
db = sqlite3.connect(':memory:')
db.executescript("""
CREATE TABLE executions(id,phase,kind,claim,request_key,payload);
CREATE TABLE installation_attempts(execution,attempt,frozen,actor,released,acquired);
CREATE TABLE deployment_confirmations(frozen,attempt,actor,consumed);
CREATE TABLE frozen_plans(digest,decision,author,reviewer);
CREATE TABLE deployment_targets(execution,intent,provider,state);
INSERT INTO executions VALUES(1,'Running','Installation','claim','install-d','{"frozen":"d"}');
INSERT INTO installation_attempts VALUES(1,2,'d','a',NULL,89200);
INSERT INTO deployment_confirmations VALUES('d',2,'a',1);
INSERT INTO frozen_plans VALUES('d','Approved','a','b');
INSERT INTO deployment_targets VALUES(1,'i','Local','Running');
""")
assert db.execute(sql).fetchall() == [(1,2,'d','i','claim')]
cases = [
    "UPDATE frozen_plans SET reviewer=author",
    "UPDATE frozen_plans SET decision='Pending'",
    "UPDATE executions SET phase='Cancelling'",
    "UPDATE executions SET claim=NULL",
    "UPDATE executions SET request_key='install-other'",
    "UPDATE installation_attempts SET released=1",
    "UPDATE installation_attempts SET acquired=78399",
    "UPDATE deployment_confirmations SET consumed=NULL",
    "UPDATE deployment_confirmations SET attempt=1",
    "UPDATE deployment_targets SET provider='AAP'",
    "INSERT INTO deployment_targets SELECT * FROM deployment_targets",
]
for change in cases:
    db.execute("SAVEPOINT fixture")
    db.execute(change)
    assert not db.execute(sql).fetchall(), change
    db.execute("ROLLBACK TO fixture")
    db.execute("RELEASE fixture")
print("eligibility PASS", len(cases))
