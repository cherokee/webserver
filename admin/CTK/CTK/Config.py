# CTK: Cherokee Toolkit
#
# Authors:
#      Alvaro Lopez Ortega <alvaro@alobbs.com>
#
# Copyright (C) 2009-2026 Alvaro Lopez Ortega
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

import copy
import errno
import os
import shutil
import tempfile
import threading
from typing import Optional
from functools import cmp_to_key, wraps
from .i18n import _


def _cmp(left, right):
    return (left > right) - (left < right)

class ConfigNode (object):
    def __init__ (self):
        self._val   = None
        self._child = {}

    # Value
    #
    def _get_value (self):
        return self._val
    def _set_value (self, val):
        self._val = val

    value = property (_get_value, _set_value)

    def get_val (self, key, default=None):
        try:
            subcfg = self[key]
        except:
            return default
        if not subcfg:
            return default
        return subcfg.value

    def get_vals (self, keys, default=None):
        values = []
        for k in keys:
            values += [self.get_val(k)]
        return values

    # Get child
    #
    def _getitem_simple (self, key):
        if not key in self._child:
            return None

        r = self._child[key]
        assert (isinstance(r, ConfigNode))
        return r

    def _getitem_complex (self, path):
        node = self
        for p in path.split('!'):
            tmp = node[p]
            if not tmp:
                return None
            node = tmp
        return node

    def __getitem__ (self, path):
        if '!' in path:
            return self._getitem_complex (path)
        else:
            return self._getitem_simple (path)

    # Add children
    #
    def _create_path (self, path):
        node = self
        for p in path.split('!'):
            tmp = node[p]
            if not tmp:
                tmp = ConfigNode()
                node[p] = tmp
            node = tmp
        return node

    def _setitem_simple (self, key, val):
        assert (isinstance(val, ConfigNode))
        self._child[key] = val

    def __setitem__ (self, key, val):
        if '!' in key:
            obj = self[key]
            if not obj:
                self._create_path(key)

        if isinstance (val, ConfigNode):
            if '!' in key:
                parts = key.split('!')
                last  = parts[-1]
                prev  = '!'.join(parts[:-1])
                obj = self[prev]
                obj._child[last] = val
            else:
                self._child[key] = val
        else:
            if '!' in key:
                self[key].value = val
            else:
                child = self[key]
                if not child:
                    child = self._create_path (key)
                child.value = val

    # Modify child
    #
    def __delitem__ (self, key):
        del (self._child[key])

    def __iter__ (self):
        return iter(self._child)

    # Serialize
    def serialize (self, path=''):
        content = ''
        if self._val is not None:
            if type(self._val) == bool:
                val = str(int(self._val))
            else:
                val = str(self._val)
            content += f'{path} = {val}\n'

        for name in self._child:
            if not path and name == 'tmp':
                continue

            node = self._child[name]
            if len(path) != 0:
                new_path = f"{path}!{name}"
            else:
                new_path = name

            content += node.serialize (new_path)
        return content

    # Sub-tree operations
    def set_value (self, key, val):
        if not key in self._child:
            cfg = ConfigNode()
            self._child[key] = cfg
        else:
            cfg = self._child[key]

        cfg.value = val

    def has_child (self):
        return len(self._child) > 0

    def keys (self):
        return list(self._child.keys())

    def __contains__ (self, key):
        return key in self._child

    def __eq__ (self, other):
        if not isinstance(other, ConfigNode):
            return NotImplemented
        return self._val == other._val and self._child == other._child


def _locked(method):
    @wraps(method)
    def locked(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return locked


def _replace_file(path, data, original=None):
    """Publish a complete file in one rename, keeping existing access rights."""
    stream = tempfile.NamedTemporaryFile(dir=os.path.dirname(path), delete=False)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            if original is not None:
                metadata = os.fstat(original.fileno())
                fd = stream.fileno()
                current = os.fstat(fd)
                if (current.st_uid, current.st_gid) != (metadata.st_uid, metadata.st_gid):
                    try:
                        os.fchown(fd, metadata.st_uid, metadata.st_gid)
                    except OSError as exc:
                        if exc.errno != errno.EPERM:
                            raise
                        raise PermissionError(
                            _('Could not preserve configuration file ownership: '
                              'saving requires running as the file owner or root')) from exc
                # copystat also preserves extended attributes where supported.
                shutil.copystat(original.name, stream.name)
                os.utime(stream.name)
            os.fsync(stream.fileno())
        os.replace(stream.name, path)
    except BaseException:
        os.unlink(stream.name)
        raise


class Config:
    """
    Class to represent and interact with the configuration tree. An
    optional configuration file can be passed as argument on
    instantiation to load and parse an initial configuration tree.
    """
    def __init__ (self, file: Optional[str] = None):
        self.lock = threading.RLock()
        self._save_lock = threading.Lock()
        self.root      = ConfigNode()
        self.root_orig = None
        self.file      = file

        # Build ConfigNode tree
        if file:
            self.load()

    def load (self):
        """Load and Parse the configuration file specified on
        initialization."""
        if self.file is None:
            raise ValueError('A configuration file is required')

        with self._save_lock:
            self._load_file()

    def _load_file(self):
        try:
            with open(self.file, encoding='utf-8') as stream:
                contents = stream.read()
        except FileNotFoundError:
            # The first-run wizard handles a configuration that does not exist.
            contents = ''
        loaded = Config()
        loaded._parse(contents)
        with self.lock:
            self.root = loaded.root
            self.root_orig = copy.deepcopy(self.root)

    def _create_path (self, path):
        node = self.root
        for p in path.split('!'):
            tmp = node[p]
            if not tmp:
                tmp = ConfigNode()
                node[p] = tmp
            node = tmp
        return node

    def _parse (self, config_string):
        for line in config_string.split('\n'):
            node = self.root

            while len(line) > 1 and line[-1] in " \r\n\t":
                line = line[:-1]

            if len(line) < 5: continue
            if line[0] == '#': continue

            try:
                path, value = line.split (" = ", 1)
            except:
                msg = _("ERROR: Couldn't unpack '%s'")
                print(msg % (line))
                raise

            node = self._create_path (path)
            node.value = value

    def __str__ (self):
        return self.root.serialize()

    # Access
    def __getitem__ (self, path):
        return self.root[path]

    @_locked
    def clone (self, path_old, path_new):
        """Clone a given branch into another location in the
        configuration tree."""
        if self.root[path_new]:
            return True
        copied = copy.deepcopy (self[path_old])
        self.set_sub_node (path_new, copied)

    @_locked
    def rename (self, path_old, path_new):
        """Rename a branch in the configuration tree given by path_old
        to a new name given by path_new."""
        error = self.clone (path_old, path_new)
        if not error:
            del(self[path_old])
        return error

    @_locked
    def set_sub_node (self, path, config_node):
        assert isinstance(config_node, ConfigNode), type(config_node)

        # Top level entry
        if not '!' in path:
            self.root[path] = config_node
            return

        # Deep entries
        parent, parent_path, child_name = self._get_parent_node (path)
        if not parent:
            # Target parent does not exist
            self._create_path (parent_path)
            parent, parent_path, child_name = self._get_parent_node (path)

        if child_name not in parent._child:
            parent._create_path(child_name)

        parent._child[child_name] = config_node

    @_locked
    def __setitem__ (self, path, val):
        if not isinstance (val, ConfigNode):
            if val is None or val == '':
                del (self[path])
                return

        tmp = self[path]
        if not tmp:
            tmp = self._create_path (path)

        tmp.value = val

    def _get_parent_node (self, path):
        preg = path.split('!')
        last = preg[-1]
        pres = '!'.join(preg[:-1])
        return (self[pres], pres, last)

    def get_val (self, path, default=None):
        """Return the value of a configuration entry given by the
        'path' argument. If not found, return the value of the
        optional 'default' argument."""
        return self.root.get_val (path, default)

    def get_vals (self, paths, default=None):
        return self.root.get_vals (paths, default)

    @_locked
    def __delitem__ (self, path):
        # Remove empty ancestors too. Adding and then clearing a setting
        # must restore the original tree, including previously absent groups.
        parts = path.split('!')
        node = self.root
        parents = []
        for key in parts:
            if key not in node._child:
                return
            parents.append((node, key))
            node = node._child[key]
        for parent, key in reversed(parents):
            del parent._child[key]
            if parent._val is not None or parent._child:
                break

    def keys (self, path):
        """Show keys for a given configuration path."""
        tmp = self[path]
        if not tmp:
            return []
        return list(tmp.keys())

    @_locked
    def pop (self, key):
        """Pop an element from the configuration tree given by
        argument key."""
        tmp = self.get_val(key)
        del (self[key])
        return tmp

    # Serialization
    def serialize (self):
        """Dump the contents of the configuration tree into a
        string."""
        def sorter(x,y):
            order = ['config', 'server', 'vserver', 'source', 'icons', 'mime', 'admin']
            a = x.split('!')
            b = y.split('!')
            try:
                ai = order.index(a[0])
                bi = order.index(b[0])
            except:
                return _cmp(x,y)

            # Different tags
            if ai > bi:
                return  1
            elif ai < bi:
                return -1

            # Sort rules: reverse
            if ((len(a) > 3) and
                (a[0] == b[0] == 'vserver') and
                (a[1] == b[1]) and
                (a[2] == b[2] == 'rule')):
                re = _cmp (int(b[3]), int(a[3]))
                if re != 0:
                    return re

            return _cmp(x,y)

        tmp = self.root.serialize().split('\n')
        tmp.sort(key=cmp_to_key(sorter))
        return '\n'.join ([x for x in tmp if len(x) > 1])

    def save (self, validate=None):
        """Validate and persist one snapshot. Return any validation errors."""
        if self.file is None:
            raise ValueError('A configuration file is required')

        # Only one writer may replace the backup, file and saved baseline.
        # Edits may continue while validation and disk I/O are in progress.
        with self._save_lock:
            snapshot = Config()
            with self.lock:
                snapshot.root = copy.deepcopy(self.root)
                filename = os.path.abspath(self.file)
            if validate:
                errors = validate(snapshot)
                if errors:
                    return errors

            data = snapshot.serialize().encode('utf-8')
            # Follow an existing configuration symlink without replacing it.
            target = os.path.realpath(filename)
            try:
                original = open(target, 'rb')
            except FileNotFoundError:
                _replace_file(target, data)
            else:
                with original:
                    if not os.access(target, os.W_OK):
                        raise PermissionError(_('Configuration file is not writable'))
                    _replace_file(filename + '.backup', original.read(), original)
                    _replace_file(target, data, original)

            with self.lock:
                self.root_orig = snapshot.root

    # Checks
    def is_writable (self):
        """Check if configuration file is writeable."""
        if self.file is None:
            return False
        if not os.path.exists (self.file):
            return False
        return os.access (self.file, os.W_OK)

    def has_tree (self):
        """Check if configuration tree exists."""
        return len(self.root._child) > 0

    # Utilities
    def get_next_entry_prefix (self, pre):
        """Return next element to insert into a configuration node
        given by the 'pre' prefix."""
        entries = [int(x) for x in self.keys(pre)]
        entries.sort()

        if not entries:
            return f'{pre}!1'

        return f'{pre}!{int(entries[-1] + 1)}'

    def get_lowest_entry (self, pre):
        """Return first existing element of a configuration node given
        by the 'pre' prefix."""
        entries = [int(x) for x in self.keys(pre)]
        entries.sort()

        if entries:
            return entries[0]

        return 1

    @_locked
    def normalize (self, pre, step=10):
        """Reenumerate the branch given by the 'pre' prefix for
        normalization. An optional step can be provided."""
        keys = self.keys(pre)
        keys.sort (key=int)

        del (self['tmp!normalize'])

        n = step
        for k in keys:
            self.clone (f'{pre}!{k}', f'tmp!normalize!{pre}!{n}')
            n += step

        del (self[pre])
        if self['tmp!normalize']:
            self.rename (f'tmp!normalize!{pre}', pre)

    @_locked
    def apply_chunk (self, chunk):
        """Insert a configuration chunk into the configuration tree,
        all at once. This is an in-memory operation. Manual steps must
        be taken to update the configuration file if needed."""
        lines = [l.strip() for l in chunk.split('\n')]
        lines = [x for x in lines if len(x) and x[0] != '#']

        for line in lines:
            left, right = line.split (" = ", 1)
            self[left] = right

    @_locked
    def has_changed (self):
        """Check if configuration tree differs from the last one that
        was saved to the configuration file."""
        # Temporary UI state is never written to the configuration file.
        def persistent_children(node):
            return {k: child for k, child in node._child.items() if k != 'tmp'}

        original = persistent_children(self.root_orig) if self.root_orig else {}
        return persistent_children(self.root) != original
