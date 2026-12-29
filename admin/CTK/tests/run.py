#!/usr/bin/env python3

import os
import sys
import shlex
import tempfile
import subprocess

def write_cherokee_conf (test):
    # Figure out paths
    here = os.path.abspath (os.path.dirname (__file__))
    root = os.path.abspath (os.path.join (here, ".."))

    # Write the custom configuration file
    test_path = shlex.join([sys.executable, os.path.join(here, test)])

    with open(os.path.join(here, 'cherokee.conf.orig'), encoding='utf-8') as stream:
        config = stream.read()
    config = config.replace ('vserver!10!document_root = /var/www',
                             'vserver!10!document_root = ' + root)
    config = config.replace ('source!1!interpreter = /usr/bin/true',
                             'source!1!interpreter = ' + test_path)
    config = config.replace ('vserver!10!rule!200!document_root = /var/www/static',
                             f'vserver!10!rule!200!document_root = {root}/static')

    return config, root


def main (test):
    config, root = write_cherokee_conf(test)
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(filter(None, (root, env.get('PYTHONPATH'))))
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8') as stream:
        stream.write(config)
        stream.flush()
        return subprocess.call(['cherokee', '-C', stream.name], env=env)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("USAGE:")
        print(f"  {sys.argv[0]} test.py")
        raise SystemExit

    sys.exit(main(sys.argv[1]))
