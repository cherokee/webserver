#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# Cherokee-admin
#
# Authors:
#      Alvaro Lopez Ortega <alvaro@alobbs.com>
#
# Copyright (C) 2001-2026 Alvaro Lopez Ortega
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of version 2 of the GNU General Public
# License as published by the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA
# 02110-1301, USA.
#

# Remote Debugging
# Uncomment the following two lines to enable remote debugging
#import pydevd
#pydevd.settrace('localhost', port=9091, stdoutToServer=True, stderrToServer=True)

# System
import os
import sys
import stat
import socket
import signal
import _thread
from functools import partial

# Import CTK
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), 'CTK'))
import CTK
from CTK.i18n import _, N_

# Cherokee imports
import config_version
from configured import *
import PageError


def init (scgi_port):
    # Translation support
    CTK.i18n.install ('cherokee', LOCALEDIR)

    # Ensure SIGCHLD is set. It needs to receive the signal in order
    # to detect when its child processes finish.
    if signal.getsignal (signal.SIGCHLD) == signal.SIG_IGN:
        signal.signal (signal.SIGCHLD, signal.SIG_DFL)

    # Move to the server directory
    pathname, scriptname = os.path.split(sys.argv[0])
    os.chdir(os.path.abspath(pathname))

    # Let the user know what is going on
    version = VERSION
    pid     = os.getpid()

    if scgi_port.isdigit():
        print(_("Server %(version)s running.. PID=%(pid)d Port=%(scgi_port)s") % (locals()))
    else:
        print(_("Server %(version)s running.. PID=%(pid)d Socket=%(scgi_port)s") % (locals()))

    # Init CTK
    if scgi_port.isdigit():
        # Verify the IPv4 loopback endpoint used by Cherokee.
        try:
            socket.getaddrinfo ("127.0.0.1", int(scgi_port))
        except socket.gaierror:
            print("[FATAL ERROR]: The IPv4 loopback address cannot be resolved.\n", file=sys.stderr)
            sys.exit(1)

        CTK.init (host="127.0.0.1", port=int(scgi_port), sec_cookie=True, sec_submit=True,
                  post_lock=CTK.cfg.lock)

    else:
        # Remove the unix socket if it already exists
        try:
            mode = os.stat (scgi_port)[stat.ST_MODE]
            if stat.S_ISSOCK(mode):
                print(f"Removing an old '{scgi_port}' unix socket..")
                os.unlink (scgi_port)
        except OSError:
            pass

        CTK.init (unix_socket=scgi_port, sec_cookie=True, sec_submit=True,
                  post_lock=CTK.cfg.lock)

    # At this moment, CTK must be forced to work as a syncronous
    # server. All the initial tests (config file readable, correct
    # installation, etc) must be performed in the safest possible way,
    # ensuring that race conditions don't cause trouble. It will be
    # upgraded to asyncronous mode just before the mainloop is reached
    CTK.set_synchronous (True)


def _load_configuration(cfg_file):
    """Return a recovery page until we can use this configuration."""
    CTK.cfg.file = cfg_file
    try:
        CTK.cfg.load()
        os.stat(cfg_file)
    except FileNotFoundError:
        import PageNewConfig
        return PageNewConfig.Render()
    except IsADirectoryError:
        return partial(PageError.NotWritable, cfg_file)
    except UnicodeDecodeError:
        return partial(PageError.ConfigReadError, cfg_file,
                       _("Convert the configuration file to UTF-8 and reload this page."))
    except OSError as exc:
        return partial(PageError.ConfigReadError, cfg_file, exc.strerror)
    except ValueError:
        return partial(PageError.ConfigReadError, cfg_file,
                       _("Check the configuration file syntax and reload this page."))

    if not all(v.isdigit() for v in CTK.cfg.keys('vserver')):
        return partial(PageError.AncientConfig, cfg_file)
    if not os.access(cfg_file, os.W_OK):
        return partial(PageError.NotWritable, cfg_file)
    # The backup is beside the selected path. An atomic replacement must
    # also be created beside the target when the selected path is a symlink.
    for path in (os.path.abspath(cfg_file), os.path.realpath(cfg_file)):
        directory = os.path.dirname(path)
        if not os.access(directory, os.W_OK | os.X_OK):
            return partial(PageError.ConfigReadError, directory,
                           _("Allow writing to this directory and reload this page."))

    try:
        config_version.config_version_update_cfg(CTK.cfg)
    except ValueError:
        return partial(PageError.ConfigReadError, cfg_file,
                       _("Check the configuration version and reload this page."))
    return None


def wait_for_configuration(cfg_file):
    if _load_configuration(cfg_file) is None:
        return

    # Check again on each visit. After repair, redirect the browser once the
    # synchronous startup loop can hand over to the normal page handlers.
    ready = False

    def retry():
        nonlocal ready
        page = _load_configuration(cfg_file)
        if page is not None:
            return page()
        ready = True
        return CTK.HTTP_Redir('/')

    CTK.publish(r'', retry)
    try:
        while not ready:
            CTK.step()
    finally:
        CTK.unpublish(r'')
        # The creation wizard is only available during synchronous startup.
        if 'PageNewConfig' in sys.modules:
            wizard = sys.modules['PageNewConfig']
            CTK.unpublish(f'^{wizard.URL_BASE}')
            CTK.unpublish(f'^{wizard.URL_APPLY}')


def debug_set_up():
    def debug_callback (sig, frame):
        import code, traceback

        d = {'_frame':frame}       # Allow access to frame object.
        d.update(frame.f_globals)  # Unless shadowed by global
        d.update(frame.f_locals)

        i = code.InteractiveConsole(d)
        message  = "Signal recieved : entering python shell.\nTraceback:\n"
        message += ''.join(traceback.format_stack(frame))
        i.interact(message)

    def trace_callback (sig, stack):
        import traceback, threading

        id2name = dict([(th.ident, th.name) for th in threading.enumerate()])
        for threadId, stack in list(sys._current_frames().items()):
            print(f'\n# Thread: {id2name[threadId]}({int(threadId)})')
            for filename, lineno, name, line in traceback.extract_stack(stack):
                print(f'File: "{filename}", line {int(lineno)}, in {name}')
                if line:
                    print(f'  {line.strip()}')

    print("DEBUG: SIGUSR1 invokes the console..")
    print("       SIGUSR2 prints a backtrace..")
    signal.signal (signal.SIGUSR1, debug_callback)
    signal.signal (signal.SIGUSR2, trace_callback)

if __name__ == "__main__":
    # Read the arguments
    try:
        scgi_port = sys.argv[1]
        cfg_file  = os.path.abspath(sys.argv[2])
    except:
        print(_("Incorrect parameters: PORT CONFIG_FILE"))
        raise SystemExit

    # Debugging mode
    if '-x' in sys.argv:
        debug_set_up()

    # Init
    init (scgi_port)

    wait_for_configuration(cfg_file)

    for path in (CHEROKEE_WORKER, CHEROKEE_SERVER, CHEROKEE_ICONSDIR):
        if not os.path.exists (path):
            CTK.publish (r'', PageError.ResourceMissing, path=CHEROKEE_WORKER)

            while not os.path.exists (path):
                CTK.step()

            CTK.unpublish (r'')

    # Set up the error page
    import PageException
    CTK.error.page = PageException.Page

    # Launch the SystemStats ASAP
    import SystemStats
    SystemStats.get_system_stats()

    # Import the Pages
    import PageIndex
    import PageGeneral
    import PageVServers
    import PageVServer
    import PageRule
    import PageEntry
    import PageSources
    import PageSource
    import PageAdvanced
    import PageHelp
    import PageStatus

    # Wizards 2.0 (TMP!)
    wizards2_path = os.path.realpath (__file__ + "/../wizards2")
    if os.path.exists (wizards2_path):
        import importlib
        wizards2 = importlib.import_module('wizards2')

    # Init translation
    if CTK.cfg['admin!lang']:
        PageIndex.language_set (CTK.cfg.get_val('admin!lang'))

    # Let's get asyncronous..
    CTK.set_synchronous (False)

    # Run forever
    CTK.run()

    # Kill lingering processes
    try:
        # Parent
        cherokee_admin_pid = os.getppid()
        os.kill (cherokee_admin_pid, signal.SIGTERM)

        # Itself
        os.killpg (0, signal.SIGTERM)
    except OSError:
        pass
