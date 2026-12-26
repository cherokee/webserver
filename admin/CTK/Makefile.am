## Cherokee: Makefile.am  -*- makefile -*-

SUBDIRS = static CTK

bin_SCRIPTS = CTK-run

CTK-run: CTK-run.pre
	sed -e "s|%sysconfdir%|${sysconfdir}|g; s|%sbindir%|${sbindir}|g; s|%docdir%|${docdir}|g; s|%prefix%|${prefix}|g; s|%localstatedir%|${localstatedir}|g; s|%libdir%|${libdir}|g; s|%wwwroot%|${WWW_ROOT}|g; s|%version%|${PACKAGE_VERSION}|g; s|%phpcgi%|${PHPCGI}|g; s|%datadir%|${datadir}|g; s|%localedir%|${localedir}|g" $(top_srcdir)/admin/CTK/CTK-run.pre > CTK-run

EXTRA_DIST = \
CTK-run.pre \
AUTHORS \
LICENSE \
MANIFEST.in \
README \
setup.py \
tests/cherokee.conf.orig \
tests/druid-submits.py \
tests/run.py \
tests/test1.py \
tests/test11.py \
tests/test14.py \
tests/test15.py \
tests/test16.py \
tests/test19.py \
tests/test1_env.py \
tests/test2-login.py \
tests/test22.py \
tests/test2_post.py \
tests/test3.py \
tests/test5.py \
tests/test6.py \
tests/test7.py

CLEANFILES = \
CTK-run
