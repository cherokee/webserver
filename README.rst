Cherokee Web Server
===================

Web site
--------

Visit our main website for the latest updates: www.cherokee-project.com_.

.. _www.cherokee-project.com: http://www.cherokee-project.com

Compiling from source
---------------------

Building from the repository
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

To build from the repository you need ``autoconf`` (2.71 or newer),
``automake`` (1.11.2 or newer), ``libtool`` (2.4.2 or newer), a C11
compiler and Python 3.14 or newer. ``configure`` selects and
verifies an ISO C11 mode, so the compiler must accept ``-std=c11``.
Optional dependencies are detected automatically: ``libssl`` for TLS,
``gettext``/``msgfmt`` for the admin translations, PAM, OpenLDAP,
MySQL/MariaDB, GeoIP, FFmpeg/libav and a system PCRE. Missing optional
dependencies disable their feature with a warning; an explicitly
requested dependency that cannot be satisfied fails configure.

On Debian-based systems::

    sudo apt-get install autoconf automake libtool libtool-bin python3 libssl-dev gettext pkg-config

For Yum-based systems, such as RedHat, CentOS or Fedora::

    sudo yum install autoconf automake libtool python3 openssl-devel gettext pkgconfig

or, for Pacman-based systems such as ArchLinux::

    sudo pacman -Sy autoconf automake libtool python openssl gettext pkgconf

Check ``python3 --version`` after installing the packages. If your
distribution defaults to an older Python, install Python 3.14 or newer
alongside it. Both ``autogen.sh`` and ``configure`` look for versioned
executables such as ``python3.14``. To select one explicitly, pass
``--with-python=/path/to/python3.14`` to either script.

Cherokee-admin and the Cherokee Toolkit (CTK) are installed by default.
Keep the selected interpreter available at runtime. To omit the web
interface, CTK and their launchers, configure with ``--disable-admin``.
The server's independent admin handler remains available.

On macOS with Homebrew's keg-only OpenSSL, pass its prefix and runtime
library path explicitly::

    ./configure --with-libssl=/opt/homebrew/opt/openssl@3 \
        LDFLAGS="-Wl,-rpath,/opt/homebrew/opt/openssl@3/lib"

To check out the code from GitHub, run::

    git clone https://github.com/cherokee/webserver.git

Once cloned, ``cd`` into the resulting source directory and run
``./autogen.sh`` to set up the environment and generate ``./configure``::

    cd webserver
    ./autogen.sh [options]
    make
    make install

``./autogen.sh`` accepts the same options as ``./configure`` and runs it
for you, so you do not need to call both.

Several examples of using ``./autogen.sh`` follow shortly in the
`Frequently Asked Questions (FAQ)`_ section.

Building from a tar.gz file
^^^^^^^^^^^^^^^^^^^^^^^^^^^

After downloading and extracting a release tarball, run ``./configure`` with
the options that suit your system; ``./configure --help`` lists them all.
Typically the most interesting options are:

* the usual ``--prefix=/usr``
* ``--localstatedir=/var``
* ``--sysconfdir=/etc``

After running ``./configure``, run ``make``, and then ``make install``
(executing this last command as root if the destination permissions
require that). Out-of-tree builds are supported; create a build
directory and run ``../configure`` from it. ``make check`` runs the
deterministic build, documentation, translation, admin and tool
checks; ``make test`` runs the full QA suite (including TLS when
available).

Tying this all together will result in commands like the following::

    wget https://github.com/cherokee/webserver/releases/download/v1.3.0/cherokee-1.3.0.tar.gz
    tar xf cherokee-1.3.0.tar.gz
    cd cherokee-1.3.0
    ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var
    make
    make check
    sudo make install

The exact options passed to ``./configure`` can vary based upon your
configuration. Installed headers include the public API and module
headers plus a minimal ``cherokee/cherokee-config.h``; the internal
``config.h`` is not installed. Shared and static library linkage
metadata is available through ``pkg-config --libs cherokee``,
``pkg-config --libs --static cherokee`` and ``cherokee-config --libs
--static``.


License
-------

Cherokee is released under GPL v2. Read the ``COPYING`` file for more
information.


Community
---------

Questions, bug reports and feature requests belong on the GitHub issue
tracker:

    https://github.com/cherokee/webserver/issues

The project website hosts the documentation and the downloads:

    http://www.cherokee-project.com/

Do not report security problems in the issue tracker. The
``SECURITY.md`` file explains how to reach the maintainers privately.


Frequently Asked Questions (FAQ)
--------------------------------

Here are the questions about compilation and development builds
that come up most often. Everything else, from TLS certificates to
remote administration and configuration help, is answered in the
manual's FAQ: ``doc/other_faq.txt``.

How to compile it
^^^^^^^^^^^^^^^^^

::

   ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var
   make

How to create dynamic modules
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Modules are created dynamically by default. The installed ``.deps``
files apply to dynamic loading; static builds resolve module
dependencies at link time and during loader generation. The default
libtool build produces both shared and static library/plugin artifacts;
pass ``--disable-static`` to install only shared libraries and plugins.

How to configure the module xyz to be linked statically
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

``--enable-static-module=MODULE`` may be repeated for several modules:

::

    ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var \
        --enable-static-module=file --enable-static-module=cgi

Unknown module names and modules unavailable with the current
dependency configuration are rejected by configure.

How to build everything statically
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

::

    ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var --enable-static-module=all

Development
^^^^^^^^^^^

::

    ./autogen.sh --prefix=/usr --sysconfdir=/etc --localstatedir=/var \
        --enable-static-module=all --disable-shared \
        --without-mysql --without-ffmpeg --without-ldap \
        --enable-beta --enable-trace --enable-backtraces \
        --enable-maintainer-mode
    make V=1 CFLAGS="-ggdb3 -O0" -j8
    make check

How to create a release .tar.gz
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

::

    git clone https://github.com/cherokee/webserver.git
    cd webserver
    ./autogen.sh --disable-nls
    make dist-gzip

The resulting file will be created in the current directory and will be
a ``.tar.gz`` archive. ``make distcheck`` can be used to verify the
tarball builds, installs and passes ``make check`` out of tree.
