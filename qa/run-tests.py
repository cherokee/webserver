#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Cherokee QA Tests
#
# Authors:
#      Alvaro Lopez Ortega <alvaro@alobbs.com>
#
# Copyright (C) 2001-2026 Alvaro Lopez Ortega
# This file is distributed under the GPL2 license.

import os
import sys
import time
import socket
import copy
import signal
import shutil
import _thread
import string
import random
import tempfile

sys.dont_write_bytecode = True

HERE = os.path.dirname (os.path.abspath (__file__))
CWD  = os.getcwd ()
QA_DIR = os.environ.get ("CHEROKEE_QA_BUILD_DIR")
if not QA_DIR:
    if os.path.exists (os.path.join (CWD, "conf.py")):
        QA_DIR = CWD
    elif os.path.exists (os.path.join (HERE, "conf.py")):
        QA_DIR = HERE
if not QA_DIR or not os.path.exists (os.path.join (QA_DIR, "conf.py")):
    sys.stderr.write ("ERROR: qa/conf.py is missing; configure and "
                      "build the tree first (or set CHEROKEE_QA_BUILD_DIR)\n")
    sys.exit (2)
# Load the configured conf.py from the build directory before any source
# fallback, then find the uninstalled helper modules in the source tree.
for path in (CWD, HERE, QA_DIR):
    if path and path not in sys.path:
        sys.path.insert (0, path)

from base import *
from help import *
import tls_helpers
import wrappers

try:
    # Try to load a local configuration
    from conf_local import *
except ImportError:
    # Use default settings
    from conf import *

# Configuration parameters
num       = 1
thds      = 1
pause     = 0
tpause    = 0.0
bpause    = None
srv_thds  = None
ssl       = False
clean     = True
kill      = True
quiet     = False
valgrind  = None
strace    = False
port      = None
method    = None
nobody    = False
log       = False
help      = False
memproc   = False
randomize = False
proxy     = None

server    = CHEROKEE_PATH
delay     = SERVER_DELAY

# Make the DocumentRoot directory
www = tempfile.mkdtemp ("cherokee_www")
tmp = www + "/_tmp/"
pid = tmp + "cherokee.pid"
os.makedirs (tmp)

for path in (www, tmp):
    os.chmod (path, 0o777)

# Make the files list
files   = []
param   = []
skipped = []
if len(sys.argv) > 1:
    argv = sys.argv[1:]
    files = [x for x in argv if x[0] != '-']
    param = [x for x in argv if x[0] == '-']

# If not files were specified, use all of them from the source tree
if len(files) == 0:
    names = os.listdir (HERE)
    names = [x for x in names if x[-3:] == '.py']
    names = [x for x in names if len(x) > 3 and x[3] == '-']
    names = [x for x in names if len(x) > 2 and x[2] in string.digits]
    names.sort()
    files = [os.path.join (HERE, x) for x in names]
else:
    files = [f if os.path.exists (f) else os.path.join (HERE, f)
             for f in files]

# Process the parameters
for p in param:
    if   p     == '-c': clean     = False
    elif p     == '-k': kill      = False
    elif p     == '-q': quiet     = True
    elif p     == '-s': ssl       = True
    elif p     == '-x': strace    = True
    elif p     == '-b': nobody    = True
    elif p     == '-l': log       = True
    elif p     == '-h': help      = True
    elif p     == '-o': memproc   = True
    elif p     == '-a': randomize = True
    elif p[:2] == '-n': num       = int(p[2:])
    elif p[:2] == '-t': thds      = int(p[2:])
    elif p[:2] == '-p': port      = int(p[2:])
    elif p[:2] == '-r': delay     = int(p[2:])
    elif p[:2] == '-T': srv_thds  = int(p[2:])
    elif p[:2] == '-j': tpause    = float(p[2:])
    elif p[:2] == '-d': pause     = p[2:]
    elif p[:2] == '-D': bpause    = p[2:]
    elif p[:2] == '-m': method    = p[2:]
    elif p[:2] == '-e': server    = p[2:]
    elif p[:2] == '-v': valgrind  = p[2:]
    elif p[:2] == '-P': proxy     = p[2:]
    else:
        help = True

# Print help
if help:
    help_print_parameters()
    sys.exit(1)

# Fix up pause
if isinstance(pause, str):
    if len(pause) > 0:
        pause = int(pause)
    else:
        pause = sys.maxsize

# Check threads and pauses
if thds > 1 and pause > 1:
    print("ERROR: -d and -t are incompatible with each other.")
    sys.exit(1)

# Configure the wrapper before any server starts.  LocalServer and
# LocalSupervisor pick the active wrapper up automatically.
active_wrapper = None
if valgrind is not None:
    try:
        active_wrapper = wrappers.ValgrindWrapper (valgrind)
    except (ValueError, wrappers.WrapperError) as exc:
        print("ERROR: %s" % exc)
        sys.exit(1)
    wrappers.set_active_wrapper (active_wrapper)
    delay += active_wrapper.startup_delay

if srv_thds:
    tls_helpers.set_default_server_threads (srv_thds)

# Check the interpreters
php_interpreter    = look_for_php()
python_interpreter = look_for_python()

print("Interpreters")
if php_interpreter:
    print_key('PHP', php_interpreter)
else:
    print_key('PHP', "Couldn't find a suitable PHP interpreter (with fastcgi support)")

if python_interpreter:
    print_key('Python', python_interpreter)
else:
    print_key('Python', "ERROR: Python interpreter not found")
print()

# Might need to fake PHP
fake_php = len(php_interpreter) == 0
if fake_php > 0:
    php_interpreter = "false"

# Set the panic script
panic = CHEROKEE_PANIC

if panic[0] != '/':
    panic = os.path.normpath (os.path.join (os.getcwd(), CHEROKEE_PANIC))

# Proxy
if not proxy:
    if ssl:
        client_port = PORT_TLS
    else:
        client_port = PORT

    client_host    = HOST
    listen         = '127.0.0.1'
    proxy_cfg_file = None
else:
    pieces = proxy.split(':')
    if len(pieces) == 2:
        client_host, client_port = pieces
        public_ip = figure_public_ip()
    else:
        client_host, client_port, public_ip = pieces

    listen = ''

    PROXY_CONF = """
server!chunked_encoding = 1
server!keepalive_max_requests = 500
server!log_flush_lapse = 0
server!panic_action = /usr/bin/cherokee-panic
server!bind!1!port = %(client_port)s

vserver!10!nick = default
vserver!10!document_root = /dev/null
vserver!10!logger = combined
vserver!10!logger!access!type = stderr
vserver!10!logger!error!type = stderr

vserver!10!rule!100!match = default
vserver!10!rule!100!match!final = 1
vserver!10!rule!100!handler = proxy
vserver!10!rule!100!handler!balancer = round_robin
vserver!10!rule!100!handler!balancer!source!1 = 1
vserver!10!rule!100!handler!in_preserve_host = 1

source!1!host = %(public_ip)s:%(PORT)s
source!1!nick = QA
source!1!type = host
""" % (locals())

    proxy_cfg_file = tempfile.mktemp("cherokee_proxy_cfg")
    with open (proxy_cfg_file, 'wb') as f:
        f.write (PROXY_CONF.encode('utf-8', 'surrogateescape'))

# Configuration file base
next_source = get_next_source()

CONF_BASE = """
#
# Cherokee QA tests
#
server!bind!1!port = %(PORT)d
server!bind!1!interface = %(listen)s
server!bind!2!port = %(PORT_TLS)d
server!bind!2!interface = %(listen)s
server!bind!2!tls = 1
server!keepalive = 1
server!panic_action = %(panic)s
server!pid_file = %(pid)s
server!module_dir = %(CHEROKEE_MODS)s
server!module_deps = %(CHEROKEE_DEPS)s
server!fdlimit = 8192
server!themes_dir = %(CHEROKEE_THEMES)s

vserver!1!nick = default
vserver!1!document_root = %(www)s
vserver!1!directory_index = test_index.html,test_index.php,/super_test_index.php
vserver!1!rule!1!match = default
vserver!1!rule!1!handler = common

source!%(next_source)d!type = interpreter
source!%(next_source)d!host = localhost:%(PHP_FCGI_PORT)d
source!%(next_source)d!env!PHP_FCGI_CHILDREN = 5
""" % (locals())

if 'fpm' in php_interpreter:
    CONF_BASE += "source!%(next_source)d!interpreter = %(php_interpreter)s -d listen=%(PHP_FCGI_PORT)d -d daemonize=Off\n"%(locals())
else:
    CONF_BASE += "source!%(next_source)d!interpreter = %(php_interpreter)s -b %(PHP_FCGI_PORT)d\n" %(locals())

php_ext = """\
10000!match = extensions
10000!match!extensions = php
10000!match!final = 0
10000!handler = fcgi
10000!handler!balancer = round_robin
10000!handler!balancer!source!1 = %(next_source)d\
""" % (locals())

for php in php_ext.split("\n"):
    CONF_BASE += "vserver!1!rule!%s\n" % (php)

if method:
    CONF_BASE += "server!poll_method = %s" % (method)

if ssl:
    CONF_BASE = """
server!tls = libssl
""" + CONF_BASE + """
vserver!1!ssl_certificate_file = %(SSL_CERT_FILE)s
vserver!1!ssl_certificate_key_file = %(SSL_CERT_KEY_FILE)s
""" % (globals())

if log:
    CONF_BASE += """
vserver!1!logger = %s
vserver!1!logger!access!type = file
vserver!1!logger!access!filename = %s
""" % (LOGGER_TYPE, LOGGER_ACCESS)

CONF_BASE += """
vserver!1!error_writer!type = stderr
"""

if srv_thds:
    CONF_BASE += """
server!thread_number = %d
""" % (srv_thds)

# Import modules
mods = []
for f in files:
    mod = importfile (f)
    mods.append (mod)

# Build objects
objs = []
for m in mods:
    obj = m.Test()
    # Update 'base.py': TestCollection if new
    # properties are added here!
    obj.tmp      = tmp
    obj.keep_files = not clean
    obj.nobody   = nobody
    obj.php_conf = php_ext
    obj.is_ssl   = ssl
    objs.append(obj)

# Prepare www files
for obj in objs:
    if obj.Precondition():
        obj.Prepare(www)

# Generate configuration
mod_conf = ""
for obj in objs:
    if obj.conf is None:
        continue
    if not obj.NeedsSharedServer():
        # Running its own worker and contributing to the shared
        # configuration are mutually exclusive by contract.
        sys.exit("%s: a private-server test must not set conf" % obj.file)
    if not obj.Precondition():
        # A skipped test must not contribute rules that may reference
        # modules disabled in this build (for example encoders when
        # configured --without-zlib) or otherwise break the shared server.
        continue
    mod_conf += obj.conf+"\n"

# Write down the configuration file
cfg = CONF_BASE + mod_conf
cfg_file = tempfile.mktemp("cherokee_tmp_cfg")
with open (cfg_file, 'wb') as cfg_fd:
    cfg_fd.write (cfg.encode('utf-8', 'surrogateescape'))

# Tests that declare private_server run their own worker and do not use
# the shared server, so it can be skipped entirely when none of them need it.
needs_shared_server = any (obj.NeedsSharedServer () for obj in objs)

# Launch Cherokee
pid = -1
shared_wrapped = None
if port is None and not needs_shared_server:
    print("Skipping the shared server: every selected test runs its own worker")
    if strace or memproc:
        print("Note: the strace/memproc options apply to the "
              "shared server only and are ignored here")
elif port is None:
    shared_cmd = None
    if active_wrapper is not None:
        shared_wrapped = active_wrapper.wrap (
            [server, "-C", cfg_file], log_dir=tmp, tag="shared")
        shared_cmd = shared_wrapped.argv
    pid = os.fork()
    if pid == 0:
        name = server[server.rfind('/') + 1:]

        env = dict (os.environ)
        if 'CHEROKEE_PANIC_OUTPUT' not in env:
            env['CHEROKEE_PANIC_OUTPUT'] = 'stdout'

        if shared_cmd is not None:
            env = shared_wrapped.environment (env)
            os.execve (shared_cmd[0], shared_cmd, env)
        elif strace:
            if sys.platform.startswith('darwin') or \
               sys.platform.startswith('sunos'):
                dtruss_path = look_for_exec_in_path ("dtruss")
                os.execl (dtruss_path, "dtruss", server, "-C", cfg_file)
            else:
                strace_path = look_for_exec_in_path ("strace")
                os.execl (strace_path, "strace", server, "-C", cfg_file)
        else:
            os.execle (server, name, "-C", cfg_file, env)
    else:
        print("Server")
        print_key ('PID', str(pid));
        print_key ('Path',   CHEROKEE_PATH)
        print_key ('Mods',   CHEROKEE_MODS)
        print_key ('Deps',   CHEROKEE_DEPS)
        print_key ('Panic',  CHEROKEE_PANIC)
        print_key ('Themes', CHEROKEE_THEMES)
        if proxy_cfg_file:
            print_key ('Proxy conf', proxy_cfg_file)
        if active_wrapper is not None:
            print_key ('Wrapper', active_wrapper.name)
        print()

        if memproc:
            cmd = 'xterm -e "             \
            ( while :; do                 \
               [ -d /proc/%d ] || break;  \
               date;                      \
               cat /proc/%d/status 2>/dev/null | egrep \'(VmSize|VmData|SleepAVG)\'; \
               echo;                      \
               sleep 1;                   \
            done; ) | less -b1024 -O/tmp/cherokee_mem.txt" &' % (pid, pid)
            os.system(cmd)

        # Count down, then make sure the worker is actually listening.
        # Cold-start hosts can need longer than the fixed delay.
        count_down ("Tests will start in %d secs", delay)
        probe_host = listen if listen else "127.0.0.1"
        wait_until  = time.time () + 30.0
        while time.time () < wait_until:
            try:
                probe = socket.create_connection ((probe_host, PORT), 0.3)
                probe.close ()
                break
            except OSError:
                time.sleep (0.1)

its_clean = False
def clean_up():
    global clean
    global its_clean

    if its_clean:
        return []
    its_clean = True

    print()

    # Stop the shared server first so wrapper summaries are complete
    # before their log files are read or removed.
    if kill and pid > 0:
        print("Sending SIGTERM..")
        try:
            os.kill (pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        linger = wrappers.scale_timeout (4, active_wrapper)
        stopped = False
        deadline = time.time() + linger
        while time.time() < deadline:
            try:
                waited, _status = os.waitpid (pid, os.WNOHANG)
            except ChildProcessError:
                stopped = True
                break
            if waited == pid:
                stopped = True
                break
            time.sleep (0.05)
        if not stopped:
            print("Sending SIGKILL..")
            try:
                os.kill (pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                os.waitpid (pid, 0)
            except ChildProcessError:
                pass

    errors = []
    if shared_wrapped is not None and kill:
        errors = shared_wrapped.errors ()
        if errors:
            print("Wrapper reported errors:")
            for entry in errors:
                print("  %s" % entry)

    # Clean up
    if clean and not errors:
        if os.path.exists (cfg_file):
            os.unlink (cfg_file)
        shutil.rmtree (www, True)
    else:
        print_key ("Testdir", www)
        print_key ("Config",  cfg_file)
        print()

    # Skipped tests
    if not quiet:
        print("Skipped tests: %d" % (len(skipped)))

    return errors

def do_pause():
    global pause
    print("Press <Enter> to continue..")
    sys.stdin.readline()
    pause = pause - 1

def mainloop_iterator (objs, main_thread=True):
    global port
    global pause
    global its_clean

    time.sleep (.2)

    for n in range(num):
        # Randomize files
        if randomize:
            random.shuffle(objs)

        # Iterate
        for obj in objs:
            wrapper_skipped = False
            if obj.disabled:
                go_ahead = False
            else:
                go_ahead = obj.Precondition()

            if proxy and not obj.proxy_suitable:
                go_ahead = False

            if (active_wrapper is not None) and go_ahead and \
               (not obj.SupportsWrapper ()):
                go_ahead = False
                wrapper_skipped = True

            if go_ahead and main_thread:
                if pause > 0:
                    do_pause()
                elif bpause and obj.file.startswith(bpause):
                    do_pause()

            if not quiet:
                if ssl:
                    print("SSL:", end=' ')
                print("%s: " % (obj.name) + " "*(40 - len(obj.name)), end=' ')
                sys.stdout.flush()

            if not go_ahead:
                if not quiet:
                    if obj.disabled:
                        print(MESSAGE_DISABLED)
                    elif wrapper_skipped:
                        print(MESSAGE_WRAPPER_SKIPPED)
                    else:
                        print(MESSAGE_SKIPPED)
                    if not obj in skipped:
                        skipped.append(obj)
                continue

            try:
                obj.JustBefore(www)
                ret = obj.Run (client_host, client_port)
                obj.JustAfter(www)
            except Exception as e:
                if not its_clean:
                    print(e)
                    try:
                        print_sec(obj)
                    finally:
                        clean_up()
                sys.exit(1)

            if ret != 0:
                if not its_clean:
                    print(MESSAGE_FAILED)
                    try:
                        print_sec (obj)
                    finally:
                        clean_up()
                sys.exit(1)
            elif not quiet:
                print(MESSAGE_SUCCESS)
                obj.Clean()

            if main_thread and tpause > 0.0:
                if not quiet:
                    print("Sleeping %2.2f seconds..\r" % (tpause), end=' ')
                    sys.stdout.flush()
                time.sleep (tpause)


# If we want to pause once do it before launching the threads
if pause == 1:
    do_pause()

# Maybe launch some threads
for n in range(thds-1):
    # Delay launch a little
    delay = ((random.randint(0,50) + len(objs)) / 100.0)
    time.sleep (delay)

    # Launch the thread
    objs_copy = copy.deepcopy(objs)
    _thread.start_new_thread (mainloop_iterator, (objs_copy, False))

# Execute the tests
mainloop_iterator(objs)

# We're done. Kill the server.
errors = clean_up()
if errors:
    sys.exit(1)
