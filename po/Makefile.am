if NLS_ENABLED
SUBDIRS = admin
else
SUBDIRS =
endif

test:
	$(PYTHON) $(srcdir)/po_stats.py $(srcdir)/admin/*.po

check-local: test

.PHONY: test check-local

EXTRA_DIST = \
po_stats.py \
admin/README.transifex \
admin/generate_POTFILESin.py
