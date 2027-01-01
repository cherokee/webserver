## Cherokee: Makefile.am  -*- makefile -*-

SUBDIRS = po m4 www icons themes qa doc . admin contrib cherokee cget packages dbslayer
ACLOCAL_AMFLAGS = -I m4

bin_SCRIPTS = cherokee-config

# M4 macro file for inclusion with autoconf
m4datadir = $(datadir)/aclocal
m4data_DATA = cherokee.m4

# Manual pages
common_man_pages =                \
cherokee.1                \
cherokee-config.1         \
cherokee-tweak.1          \
cherokee-worker.1

admin_man_pages = cherokee-admin.1 cherokee-admin-launcher.1
man_MANS = $(common_man_pages)
if INSTALL_ADMIN
man_MANS += $(admin_man_pages)
endif

# pkg-config
pkgconfigdir = $(libdir)/pkgconfig
pkgconfig_DATA = cherokee.pc

# Configuration files
cherokeeconfdir = $(sysconfdir)/cherokee
cherokeeadmindir = $(datadir)/cherokee/admin

CONFIGS =                \
constants.h              \
cherokee.conf.sample     \
performance.conf.sample  \
http-cherokee.xml

DISTCLEANFILES = \
cherokee.pc \
cherokee-config \
cherokee.spec \
org.cherokee.webserver.plist \
$(CONFIGS)

# install-data-local creates cherokee.conf from the sample only when it
# does not exist, and uninstall-local preserves it.  distcheck's
# uninstall check must ignore that intentionally retained user file.
distuninstallcheck_listfiles = \
find . \( -type f -o -type l \) ! -path '*/etc/cherokee/cherokee.conf' -print

COMPILATION_TESTS = \
debian_testing.sh   \
debian_testing_chroot.sh


EXTRA_DIST =                    \
README.rst                      \
autogen.sh                      \
censor-artwork.py               \
contributing.md                 \
mods-admin.sample               \
pam.samba.m4                    \
SECURITY.md                     \
cherokee.spec.in                \
org.cherokee.webserver.plist.in \
SUNWcherokee.spec               \
pam.d_cherokee                  \
cherokee-config.in              \
cherokee.pc.in                  \
developers.py                   \
constants.h.in                  \
cherokee.conf.sample.in         \
performance.conf.sample.in      \
http-cherokee.xml.in            \
$(m4data_DATA)                  \
$(common_man_pages)             \
$(admin_man_pages)              \
$(COMPILATION_TESTS)

all-local: add_user_group

add_user_group: cherokee.conf.sample
	@if test "x$(WWW_USER)" != "x" ; then \
		grep -e '^server!user' cherokee.conf.sample >/dev/null 2>/dev/null || ( \
			printf 'Adding default user %s to cherokee.conf.sample..\n' '$(WWW_USER)'; \
			printf 'server!user = %s\n' '$(WWW_USER)' >> cherokee.conf.sample; \
		); \
	fi
	@if test "x$(WWW_GROUP)" != "x" ; then \
		grep -e '^server!group' cherokee.conf.sample >/dev/null 2>/dev/null || ( \
			printf 'Adding default group %s to cherokee.conf.sample..\n' '$(WWW_GROUP)'; \
			printf 'server!group = %s\n' '$(WWW_GROUP)' >> cherokee.conf.sample; \
		); \
	fi

install-data-local:
	@$(mkinstalldirs) "$(DESTDIR)$(localstatedir)"
	@$(mkinstalldirs) "$(DESTDIR)$(localstatedir)/run"
	@$(mkinstalldirs) "$(DESTDIR)$(localstatedir)/log"
	@$(mkinstalldirs) "$(DESTDIR)$(localstatedir)/lib/cherokee/graphs/images"
	@$(mkinstalldirs) "$(DESTDIR)$(cherokeeconfdir)"
	@if test -f "$(DESTDIR)$(cherokeeconfdir)/cherokee.conf" ; then \
		echo "$@ will not overwrite existing $(DESTDIR)$(cherokeeconfdir)/cherokee.conf"; \
	else \
		$(INSTALL_DATA) "$(top_builddir)/cherokee.conf.sample" "$(DESTDIR)$(cherokeeconfdir)/cherokee.conf"; \
	fi
if INSTALL_ADMIN
	@$(mkinstalldirs) "$(DESTDIR)$(cherokeeadmindir)"
	$(INSTALL_DATA) "$(top_builddir)/cherokee.conf.sample" "$(DESTDIR)$(cherokeeadmindir)/cherokee.conf.sample"
	$(INSTALL_DATA) "$(top_builddir)/performance.conf.sample" "$(DESTDIR)$(cherokeeadmindir)/performance.conf.sample"
endif
	@if test -f "$(DESTDIR)$(cherokeeconfdir)/cherokee.conf.perf_sample" ; then \
		echo "$@ will not overwrite existing $(DESTDIR)$(cherokeeconfdir)/cherokee.conf.perf_sample"; \
	else \
		$(INSTALL_DATA) "$(top_builddir)/performance.conf.sample" "$(DESTDIR)$(cherokeeconfdir)/cherokee.conf.perf_sample"; \
	fi
	@if test -d "$(DESTDIR)$(sysconfdir)/pam.d" && test ! -d "$(DESTDIR)$(sysconfdir)/pam.d/cherokee" ; then \
		$(INSTALL_DATA) "$(top_srcdir)/pam.d_cherokee" "$(DESTDIR)$(sysconfdir)/pam.d/cherokee"; \
	fi
	$(mkinstalldirs) "$(DESTDIR)$(localstatedir)"

uninstall-local:
	@if test -f "$(DESTDIR)$(cherokeeconfdir)/cherokee.conf.perf_sample" ; then \
		echo "rm -f $(DESTDIR)$(cherokeeconfdir)/cherokee.conf.perf_sample"; \
		$(RM) -f "$(DESTDIR)$(cherokeeconfdir)/cherokee.conf.perf_sample"; \
	fi
if INSTALL_ADMIN
	$(RM) -f "$(DESTDIR)$(cherokeeadmindir)/cherokee.conf.sample"
	$(RM) -f "$(DESTDIR)$(cherokeeadmindir)/performance.conf.sample"
endif

test:
	$(MAKE) -C doc test
	$(MAKE) -C admin test
	$(MAKE) -C po test
	$(MAKE) -C qa test

update-po:
	$(MAKE) -C po/admin update-po

.PHONY: test update-po
