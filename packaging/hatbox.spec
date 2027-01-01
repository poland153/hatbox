# Packages record the name of the computer they were built on. Leave that out.
%global _buildhost localhost

Name:           hatbox
Version:        0.1.0
# No %%{?dist}: nothing in here is compiled, so one package serves every Fedora.
Release:        1
Summary:        Install Claude Desktop on Fedora and keep it up to date (unofficial)
License:        MIT
URL:            https://github.com/poland153/hatbox
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
# Claude Desktop is fetched for x86_64 only so far.
ExclusiveArch:  x86_64 noarch

BuildRequires:  make
BuildRequires:  python3
BuildRequires:  python3-pyside6
BuildRequires:  procps-ng
BuildRequires:  appstream
BuildRequires:  desktop-file-utils

Requires:       python3
Requires:       python3-pyside6
Requires:       alien
Requires:       rpm-build
Requires:       curl
Requires:       gnupg2
Requires:       /usr/bin/gpgv
Requires:       /usr/bin/flock
Requires:       /usr/bin/pkexec
Requires:       /usr/bin/notify-send
Requires:       procps-ng
Requires:       systemd
Requires:       hicolor-icon-theme

%description
Anthropic makes Claude Desktop for Linux as a Debian package only. This program
downloads that package from Anthropic, checks its signature, converts it to an
RPM on your computer and installs it, and tells you when there is a new version.

Hatbox is an open source project, not associated with Anthropic or Fedora. Claude
Desktop is proprietary software and is not part of this package.

%prep
%autosetup

%build

%install
%make_install

%check
python3 tests/test_hatbox.py
desktop-file-validate %{buildroot}%{_datadir}/applications/%{name}.desktop
appstreamcli validate --no-net --explain %{buildroot}%{_metainfodir}/%{name}.metainfo.xml

%files
%license LICENSE
%doc README.md
%{_bindir}/hatbox
%{_bindir}/update-claude-desktop
%{_libexecdir}/%{name}/
%{_datadir}/applications/%{name}.desktop
%{_metainfodir}/%{name}.metainfo.xml
%{_datadir}/polkit-1/actions/%{name}.policy
%{_datadir}/icons/hicolor/scalable/apps/%{name}*.svg
%config(noreplace) %{_sysconfdir}/yum.repos.d/%{name}.repo
%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-%{name}

%changelog
* Fri Jan 01 2027 poland153 - 0.1.0-1
- First version
