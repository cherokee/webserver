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
``automake``, ``libtool`` and ``python3`` (3.8 or newer), plus the
``libssl`` development files if you want TLS support. On Debian-based
systems::

    sudo apt-get install autoconf automake libtool libtool-bin python3 libssl-dev

For Yum-based systems, such as RedHat, CentOS or Fedora::

    sudo yum install autoconf automake libtool python3 openssl-devel

or, for Pacman-based systems such as ArchLinux::

    sudo pacman -Sy autoconf automake libtool openssl

On recent clang releases, ``cherokee/common.h`` can clash with the C23
``true``/``false`` keywords. If the build stops there, pass
``CFLAGS=-std=gnu11`` to ``./autogen.sh`` or ``make``.

To check out the code from GitHub, run::

    git clone https://github.com/cherokee/webserver.git

Once cloned, ``cd`` into the resulting source directory and run
``./autogen.sh`` to set up the environment and generate ``./configure``::

    cd webserver
    ./autogen.sh --with-python=/usr/bin/python3 [options]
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
require that).

Tying this all together will result in commands like the following::

    wget https://github.com/cherokee/webserver/archive/refs/tags/v1.2.104.tar.gz
    tar xf v1.2.104.tar.gz
    cd webserver-1.2.104
    ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var
    make
    sudo make install

The exact options passed to ``./configure`` can vary based upon your
configuration.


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

Here is a list of the most frequently asked questions regarding
compilation and similar topics:

How to compile it
^^^^^^^^^^^^^^^^^

::

   ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var
   make

How to create dynamic modules
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Modules are created dynamically by default.

How to configure the module xyz to be linked statically
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

::

    ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var --enable-static-module=xyz

How to build everything statically
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

::

    ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var --enable-static-module=all

Development
^^^^^^^^^^^

::

    ./autogen.sh --prefix=/usr --sysconfdir=/etc --localstatedir=/var --enable-static-module=all --enable-static --enable-shared=no --with-mysql=no --with-ffmpeg=no --with-ldap=no --enable-beta --enable-trace --enable-backtraces --enable-maintainer-mode
    make V=1 CFLAGS="-ggdb3 -O0" -j8

How to create a self signed certificate for TLS
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

::

    openssl req -days 1000 -new -x509 -nodes -out /etc/cherokee/ssl/cherokee.pem -keyout /etc/cherokee/ssl/cherokee.pem

How to create a release .tar.gz
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

::

    git clone http://github.com/cherokee/webserver.git
    cd webserver
    ./autogen.sh
    make dist-gzip

The resulting file will be created in the current directory and will be
a ``.tar.gz`` archive.
