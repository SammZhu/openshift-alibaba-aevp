"""Invoked with -I -S -B in a new job directory. No user site or Portal dependencies."""
from pathlib import Path
import sys

if __name__ == "__main__":
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        sys.exit("isolated Python required")
    sys.path.append(str(Path.cwd()/"packages"))
    from ansible.cli.playbook import main
    sys.argv[0] = "ansible-playbook"
    sys.exit(main())
