# Single install recipe shared by the Debian (debian/rules) and RPM (mp-rig-display.spec) builds.
#   make install DESTDIR=/tmp/stage PREFIX=/usr
NAME     := mp-rig-display
VERSION  := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' rig_display/__init__.py)
PREFIX   ?= /usr/local
DESTDIR  ?=
PYTHON   ?= /usr/bin/python3
COMMON   ?= ../mp-common
APPDIR    = $(PREFIX)/share/$(NAME)
DISTFILES = Makefile README.md LICENSE $(NAME) $(NAME).spec rig_display tests docs data debian images

.PHONY: all run install uninstall test dist deb rpm clean lint bump screenshots sync-common check-common

all:
	@:

run:
	$(PYTHON) -m rig_display

install:
	install -d $(DESTDIR)$(APPDIR)/rig_display $(DESTDIR)$(APPDIR)/docs $(DESTDIR)$(PREFIX)/bin \
	           $(DESTDIR)$(PREFIX)/share/applications $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps \
	           $(DESTDIR)$(PREFIX)/share/metainfo $(DESTDIR)$(PREFIX)/share/man/man1 \
	           $(DESTDIR)$(PREFIX)/lib/udev/rules.d
	install -m 644 data/70-$(NAME)-kpod.rules $(DESTDIR)$(PREFIX)/lib/udev/rules.d/
	install -m 644 rig_display/*.py $(DESTDIR)$(APPDIR)/rig_display/
	install -m 644 docs/USER_GUIDE.md $(DESTDIR)$(APPDIR)/docs/
	install -m 644 data/$(NAME).svg $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/
	install -m 644 data/$(NAME).desktop $(DESTDIR)$(PREFIX)/share/applications/
	install -m 644 data/$(NAME).metainfo.xml $(DESTDIR)$(PREFIX)/share/metainfo/
	install -m 644 data/$(NAME).1 $(DESTDIR)$(PREFIX)/share/man/man1/
	sed -e 's|@PYTHON@|$(PYTHON)|' -e 's|@APPDIR@|$(APPDIR)|' data/launcher.in > $(DESTDIR)$(PREFIX)/bin/$(NAME)
	chmod 755 $(DESTDIR)$(PREFIX)/bin/$(NAME)

uninstall:
	rm -rf $(DESTDIR)$(APPDIR)
	rm -f $(DESTDIR)$(PREFIX)/lib/udev/rules.d/70-$(NAME)-kpod.rules
	rm -f $(DESTDIR)$(PREFIX)/bin/$(NAME) $(DESTDIR)$(PREFIX)/share/applications/$(NAME).desktop \
	      $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/$(NAME).svg \
	      $(DESTDIR)$(PREFIX)/share/metainfo/$(NAME).metainfo.xml $(DESTDIR)$(PREFIX)/share/man/man1/$(NAME).1

test:
	QT_QPA_PLATFORM=offscreen $(PYTHON) -m unittest discover -s tests -t . -v

# Shared files from mp-common (checked out next to this repo); see docs/MP-STYLE.md section 9.
sync-common:
	$(PYTHON) $(COMMON)/sync.py . rig_display

check-common:
	$(PYTHON) $(COMMON)/sync.py --check . rig_display

# make bump V=X.Y.Z NOTES=notes.txt: the version in all five places, with changelog entries
bump:
	$(PYTHON) $(COMMON)/bump.py . rig_display $(V) --notes $(NOTES)

lint:
	ruff check .

# README images, Dark theme, rendered offscreen against fake or dummy hardware
screenshots:
	$(PYTHON) tools/screenshots.py

# Everything built here (tarball, .deb, .rpm) lands in ./dist, never in the parent directory.
DISTDIR  := $(CURDIR)/dist
DEBVER   := $(shell dpkg-parsechangelog -S Version 2>/dev/null || echo $(VERSION))

# Source tarball (also usable directly with: rpmbuild -tb dist/mp-rig-display-X.Y.Z.tar.gz)
dist: clean
	mkdir -p $(DISTDIR)
	tar czf $(DISTDIR)/$(NAME)-$(VERSION).tar.gz --transform 's,^,$(NAME)-$(VERSION)/,' $(DISTFILES)
	@echo "Wrote dist/$(NAME)-$(VERSION).tar.gz"

# dpkg-buildpackage always writes to the parent directory; move this build's output into dist/.
deb:
	dpkg-buildpackage -us -uc -b
	mkdir -p $(DISTDIR)
	mv ../$(NAME)_$(DEBVER)_*.deb ../$(NAME)_$(DEBVER)_*.buildinfo ../$(NAME)_$(DEBVER)_*.changes $(DISTDIR)/
	@echo "Package written to dist/"

# rpmbuild's work tree goes in dist/rpmbuild (not ~/rpmbuild); the .rpm itself lands in dist/.
rpm: dist
	rpmbuild $(RPMBUILD_FLAGS) --define "_topdir $(DISTDIR)/rpmbuild" --define "_rpmdir $(DISTDIR)" \
	         --define "_rpmfilename %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm" \
	         -tb $(DISTDIR)/$(NAME)-$(VERSION).tar.gz
	rm -rf $(DISTDIR)/rpmbuild
	@echo "Package written to dist/"

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
