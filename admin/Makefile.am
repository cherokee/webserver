## Cherokee: Makefile.am  -*- makefile -*-

SUBDIRS =
if INSTALL_ADMIN
SUBDIRS += plugins wizards CTK icons static
endif

gen_data = configured.py

generateddir = $(datadir)/cherokee/admin
admin_scripts = server.py upgrade_config.py

adminpydir = $(datadir)/cherokee/admin
admin_data = \
About.py \
Auth.py \
Balancer.py \
Certs.py \
CgiBase.py \
Cherokee.py \
Flags.py \
Graph.py \
Handler.py \
Icons.py \
Mime.py \
Page.py \
PageAdvanced.py \
PageEntry.py \
PageError.py \
PageException.py \
PageGeneral.py \
PageHelp.py \
PageIndex.py \
PageNewConfig.py \
PageRule.py \
PageSource.py \
PageSources.py \
PageStatus.py \
PageVServer.py \
PageVServers.py \
Rule.py \
RuleSimple.py \
SaveButton.py \
SelectionPanel.py \
SystemInfo.py \
SystemStats.py \
SystemStatsWidgets.py \
Wizard.py \
XMLServerDigest.py \
config_version.py \
consts.py \
util.py \
popen.py \
validations.py \
SavingChecks.py

html_data = \
exception.html \
help.html \
theme.html

template_data =

adminhelpdir = $(datadir)/cherokee/admin
if INSTALL_ADMIN
generated_DATA = $(gen_data)
adminpy_SCRIPTS = $(admin_scripts)
adminpy_DATA = $(admin_data) $(html_data)
adminhelp_DATA = $(template_data)
endif

EXTRA_DIST = \
configured.py.in \
test_admin.py \
$(html_data) \
$(admin_data) \
server.py.in \
upgrade_config.py.in \
$(template_data)

DISTCLEANFILES = \
$(gen_data) server.py upgrade_config.py

test:
if INSTALL_ADMIN
	$(PYTHON) -B -c "import os,sys; [compile(open(os.path.join(r,f),'rb').read(),os.path.join(r,f),'exec') for r,d,fs in os.walk(sys.argv[1]) for f in fs if f.endswith('.py')]" $(srcdir)
	$(PYTHON) -B "$(srcdir)/test_admin.py"
else
	@echo "Skipping admin tests: Cherokee-admin is disabled"
endif

check-local: test

.PHONY: test check-local

clean-local:
	find . -type f -name "*.pyc" -exec rm -f {} \;
