"""Build a data-only comparison from two trusted, local Git object stores."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess


def inspect(repo, revision):
    def git(*args):
        return subprocess.check_output(['git', '-C', repo, *args])
    sha = git('rev-parse', '--verify', revision+'^{commit}').decode().strip()
    tree = {path:meta.split()[2] for line in git('ls-tree','-r',sha).decode().splitlines()
            for meta,path in [line.split('\t',1)]}
    def read(path):
        return git('show',sha+':'+path)
    fields = {}
    for cloud, suffix in [('public',''),('apsara','.apsara')]:
        text = read('ansible/group_vars/all.yml'+suffix+'.example').decode()
        fields[cloud] = {k:hashlib.sha256(v.encode()).hexdigest() for k,v in
                         re.findall(r'^([a-zA-Z_][a-zA-Z0-9_]*):([^\n]*)', text, re.M)}
    return sha,tree,fields


def compare(base, candidate):
    old,a,left = base
    new,b,right = candidate
    changed = sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k))
    def diff(x,y):
        return sorted(('＋ ' if k not in x else '− ' if k not in y else 'Δ ')+k
                      for k in x.keys()|y.keys() if x.get(k)!=y.get(k))
    return dict(base=old, candidate=new, files=changed, automation=[k for k in changed if k.startswith('ansible/')],
                fields={k:diff(left[k],right[k]) for k in left}, books=[Path(k).stem for k in b
                if re.fullmatch('ansible/playbooks/[^/]+[.]yml',k)])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for key in ['base','candidate','revision','output']:
        parser.add_argument('--'+key,required=True)
    args=parser.parse_args()
    pin=json.loads((Path(__file__).resolve().parents[2]/'fixtures/deployment-lock.json').read_text())['source']
    if not re.fullmatch('[a-f0-9]{40}',args.revision):
        raise ValueError('full immutable candidate SHA required')
    Path(args.output).write_text(json.dumps(compare(inspect(args.base,pin),inspect(args.candidate,args.revision)),indent=2)+'\n')
