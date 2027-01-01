# make check     run the tests
# make srpm      source package
# make rpm       build the package here
# make install   used by the package; DESTDIR says where
NAME    = hatbox
VERSION = $(shell sed -n 's/^Version: *//p' packaging/$(NAME).spec)
FILES   = hatbox.py update-claude-desktop install-helper $(NAME).desktop icons tests packaging Makefile README.md LICENSE
outdir ?= dist
LIBEXEC = $(DESTDIR)/usr/libexec/$(NAME)
SHARE   = $(DESTDIR)/usr/share

check:
	python3 tests/test_hatbox.py

srpm:
	mkdir -p $(outdir)
	tar -czf $(outdir)/$(NAME)-$(VERSION).tar.gz --owner=root:0 --group=root:0 --exclude=__pycache__ --transform 's,^,$(NAME)-$(VERSION)/,' $(FILES)
	rpmbuild -bs --define '_sourcedir $(abspath $(outdir))' --define '_srcrpmdir $(abspath $(outdir))' packaging/$(NAME).spec

rpm: srpm
	rpmbuild --rebuild --define '_topdir $(abspath $(outdir))/build' --define '_rpmdir $(abspath $(outdir))' $(outdir)/$(NAME)-$(VERSION)-*.src.rpm

install:
	install -Dpm755 -t $(LIBEXEC) hatbox.py update-claude-desktop install-helper
	echo $(VERSION) >$(LIBEXEC)/version
	mkdir -p $(DESTDIR)/usr/bin
	ln -s ../libexec/$(NAME)/hatbox.py $(DESTDIR)/usr/bin/$(NAME)
	ln -s ../libexec/$(NAME)/update-claude-desktop $(DESTDIR)/usr/bin/update-claude-desktop
	install -Dpm644 -t $(SHARE)/applications $(NAME).desktop
	install -Dpm644 -t $(SHARE)/metainfo packaging/$(NAME).metainfo.xml
	install -Dpm644 -t $(SHARE)/polkit-1/actions packaging/$(NAME).policy
	install -Dpm644 -t $(SHARE)/icons/hicolor/scalable/apps icons/$(NAME).svg icons/$(NAME)-update.svg
	install -Dpm644 -t $(DESTDIR)/etc/yum.repos.d packaging/$(NAME).repo
	install -Dpm644 -t $(DESTDIR)/etc/pki/rpm-gpg packaging/RPM-GPG-KEY-$(NAME)

.PHONY: check srpm rpm install
