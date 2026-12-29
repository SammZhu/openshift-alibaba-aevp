"""Read only tracked examples, guides and playbooks. Never load an installation."""
from pathlib import Path
import json, re, subprocess, sys
import yaml
root = Path(sys.argv[1]).resolve()
a = root/'ansible'
def read(p):
    return yaml.load(p.read_text(), Loader=yaml.BaseLoader)
def tasks(seq):
    for t in seq:
        if 'name' in t:
            yield ' '.join(re.sub(r'{{.*?}}','…',t['name']).split())[:140]
        for sub in ('block','rescue','always'):
            yield from tasks(t.get(sub,[]))
examples = [read(a/'group_vars'/name) for name in ['all.yml.example','all.yml.apsara.example']]
keys = [list(x) for x in examples]
fields = set(keys[0]+keys[1])
books = {}
guides = [root/'README.md',root/'QUICKSTART.md',a/'README.md',*sorted((root/'docs').rglob('*.md'))]
files = sorted((a/'playbooks').glob('*.yml'))
sources={}
for p in guides+files:
    # Standalone installation forms must not expose EE test harness options.
    if p == root/'docs/STS-OFFLINE.md':
        continue
    raw=p.read_text()
    for match in re.finditer(r"""(?<![a-zA-Z0-9_-])(?:-e|--extra-vars)\s+['"]?([a-z][a-z0-9_]*)=""",raw):
        sources.setdefault(match[1],set()).add(str(p.relative_to(root)))
    for match in re.finditer(r"""(?:-e|--extra-vars)\s+'(\{[^'\n]+\})'""",raw):
        try:
            for key in json.loads(match[1]):
                sources.setdefault(key,set()).add(str(p.relative_to(root)))
        except ValueError:
            continue
for p in files:
    plays=read(p)
    words=set(re.findall(r'\b[a-z_][a-z0-9_]*\b',yaml.dump(plays)))
    books[p.stem]=dict(imports=[t['ansible.builtin.import_playbook'][:-4] for t in plays if 'ansible.builtin.import_playbook' in t],
        tasks=[n for play in plays for area in ['pre_tasks','tasks','post_tasks','handlers'] for n in tasks(play.get(area,[]))],
        refs=sorted(words & fields))
version=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
print(json.dumps(dict(version=version,keys=keys,env=list(examples[1]['cloud_env']),books=books,flags={k:sorted(v) for k,v in sorted(sources.items())}),ensure_ascii=False,separators=(',',':')))
