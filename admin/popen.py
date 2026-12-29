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

import subprocess


def popen_sync (command, env=None, stdout=True, stderr=True, retcode=True, cd=None, su=None):
    """Run a command and collect both streams without forking from Python threads."""
    result = subprocess.run(command, shell=isinstance(command, str), env=env,
                            stdin=subprocess.DEVNULL, capture_output=True,
                            encoding='utf-8', errors='replace', cwd=cd, user=su)
    return {'command': command, 'stdout': result.stdout, 'stderr': result.stderr,
            'retcode': result.returncode}
