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

import os
import subprocess
import sys


def _resolve_user (su):
    import pwd
    if isinstance(su, str):
        try:
            entry = pwd.getpwnam(su)
        except KeyError:
            raise ValueError(f"Unknown user for su: {su}") from None
    elif isinstance(su, int) and not isinstance(su, bool):
        try:
            entry = pwd.getpwuid(su)
        except KeyError:
            raise ValueError(f"No passwd entry for su user id: {su}") from None
    else:
        raise TypeError("su must be a user name or numeric user id")
    return entry.pw_name, entry.pw_uid, entry.pw_gid


def _make_preexec (username, uid, gid):
    def preexec ():
        if hasattr(os, 'initgroups'):
            try:
                os.initgroups(username, gid)
            except PermissionError:
                if (os.getuid(), os.getgid()) != (uid, gid):
                    raise
        os.setgid(gid)
        os.setuid(uid)
    return preexec


def popen_sync (command, env=None, stdout=True, stderr=True, retcode=True, cd=None, su=None):
    """Run a command and collect both streams.

    On Python 3.8, switching users uses a preexec_fn compatibility path
    in the child that resolves the account and sets supplementary groups,
    gid and uid in that order. Switching users requires the appropriate
    privileges; this is not a thread-safe replacement for subprocess's
    native user support.
    """
    kwargs = {'shell': isinstance(command, str), 'env': env,
              'stdin': subprocess.DEVNULL, 'capture_output': True,
              'encoding': 'utf-8', 'errors': 'replace', 'cwd': cd}
    if su is not None:
        if sys.version_info >= (3, 9):
            kwargs['user'] = su
        else:
            username, uid, gid = _resolve_user(su)
            kwargs['preexec_fn'] = _make_preexec(username, uid, gid)
    result = subprocess.run(command, **kwargs)
    return {'command': command, 'stdout': result.stdout, 'stderr': result.stderr,
            'retcode': result.returncode}
