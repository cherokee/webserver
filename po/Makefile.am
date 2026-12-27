if NLS_ENABLED
SUBDIRS = admin
else
SUBDIRS =
endif

test:
	$(PYTHON) $(srcdir)/po_stats.py $(srcdir)/admin/*.po

EXTRA_DIST = \
po_stats.py \
admin/README.transifex \
admin/generate_POTFILESin.py
