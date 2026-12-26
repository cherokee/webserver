if NLS_ENABLED
SUBDIRS = admin
else
SUBDIRS =
endif

test:
	./po_stats.py admin/*.po

EXTRA_DIST = \
po_stats.py \
admin/README.transifex \
admin/generate_POTFILESin.py
