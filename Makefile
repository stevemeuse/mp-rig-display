# Single install recipe shared by the Debian (debian/rules) and RPM (mp-rig-display.spec) builds.
#   make install DESTDIR=/tmp/stage PREFIX=/usr
NAME     := mp-rig-display
VERSION  := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' rig_display/__init__.py)
PREFIX   ?= /usr/local
DESTDIR  ?=
PYTHON   ?= /usr/bin/python3
APPDIR    = $(PREFIX)/share/$(NAME)
DISTFILES = Makefile README.md LICENSE $(NAME) $(NAME).spec rig_display tests data debian images

.PHONY: all run install uninstall test dist deb rpm clean

all:
	@:

run:
	$(PYTHON) -m rig_display

install:
	install -d $(DESTDIR)$(APPDIR)/rig_display $(DESTDIR)$(PREFIX)/bin \
	           $(DESTDIR)$(PREFIX)/share/applications $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps \
	           $(DESTDIR)$(PREFIX)/share/metainfo $(DESTDIR)$(PREFIX)/share/man/man1
	install -m 644 rig_display/*.py $(DESTDIR)$(APPDIR)/rig_display/
	install -m 644 data/$(NAME).svg $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/
	install -m 644 data/$(NAME).desktop $(DESTDIR)$(PREFIX)/share/applications/
	install -m 644 data/$(NAME).metainfo.xml $(DESTDIR)$(PREFIX)/share/metainfo/
	install -m 644 data/$(NAME).1 $(DESTDIR)$(PREFIX)/share/man/man1/
	sed -e 's|@PYTHON@|$(PYTHON)|' -e 's|@APPDIR@|$(APPDIR)|' data/launcher.in > $(DESTDIR)$(PREFIX)/bin/$(NAME)
	chmod 755 $(DESTDIR)$(PREFIX)/bin/$(NAME)

uninstall:
	rm -rf $(DESTDIR)$(APPDIR)
	rm -f $(DESTDIR)$(PREFIX)/bin/$(NAME) $(DESTDIR)$(PREFIX)/share/applications/$(NAME).desktop \
	      $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/$(NAME).svg \
	      $(DESTDIR)$(PREFIX)/share/metainfo/$(NAME).metainfo.xml $(DESTDIR)$(PREFIX)/share/man/man1/$(NAME).1

test:
	QT_QPA_PLATFORM=offscreen $(PYTHON) -m unittest discover -s tests -t . -v

# Source tarball (also usable directly with: rpmbuild -tb mp-rig-display-X.Y.Z.tar.gz)
dist: clean
	tar czf ../$(NAME)-$(VERSION).tar.gz --transform 's,^,$(NAME)-$(VERSION)/,' $(DISTFILES)
	@echo "Wrote ../$(NAME)-$(VERSION).tar.gz"

deb:
	dpkg-buildpackage -us -uc -b
	@echo "Package written to the parent directory (../$(NAME)_$(VERSION)_all.deb)"

rpm: dist
	rpmbuild $(RPMBUILD_FLAGS) -tb ../$(NAME)-$(VERSION).tar.gz

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
