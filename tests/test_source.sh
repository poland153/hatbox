#!/usr/bin/bash
# Tries the whole way an update to Hatbox reaches people: make the software source, install an old
# version from a file, then update it with dnf. Everything is signed with a throwaway key.
# It installs and removes packages, so it only runs where the computer is thrown away afterwards.
set -euo pipefail
[[ ${CI:-} == true && $EUID == 0 ]] || { echo "this is for the automatic builds only"; exit 1; }
cd "$(dirname "$0")/.."
work=$(mktemp -d)
ok()   { echo "ok: $*"; }
fail() { echo "FAILED: $*"; exit 1; }
version() { rpm -q --qf '%{VERSION}' hatbox; }

export GNUPGHOME=$work/gnupg; mkdir -m 700 "$GNUPGHOME"
for who in owner stranger; do
  gpg --batch --quiet --passphrase '' --quick-generate-key "$who" rsa4096 sign never
done

# build VERSION SIGNER: a package of that version in $work/VERSION-SIGNER.rpm
cp -r . "$work/tree"; rm -rf "$work/tree/dist"
gpg --armor --export owner >"$work/tree/packaging/RPM-GPG-KEY-hatbox"
build() {
  sed -i "s/^Version: .*/Version: $1/" "$work/tree/packaging/hatbox.spec"
  make -C "$work/tree" rpm >"$work/build.log" 2>&1 || { tail -n 40 "$work/build.log"; fail "building $1"; }
  mv "$work/tree/dist/noarch/hatbox-$1-1.noarch.rpm" "$work/$1-$2.rpm"; rm -rf "$work/tree/dist"
  [[ $2 == nobody ]] || rpmsign --define "_gpg_name $2" --addsign "$work/$1-$2.rpm" >/dev/null
}
build 0.0.1 owner; build 0.0.2 owner; build 0.0.3 stranger; build 0.0.4 nobody
make_source="$work/tree/packaging/make-source"

for bad in 0.0.3-stranger 0.0.4-nobody; do
  ! "$make_source" "$work/refused-$bad" "$work/$bad.rpm" >/dev/null 2>&1 || fail "made a source from $bad"
  [[ ! -e $work/refused-$bad/rpm ]] || fail "$bad reached the website folder"
done
ok "a package signed by someone else, or by nobody, can't be published"

"$make_source" "$work/front"; [[ -f $work/front/index.html && ! -e $work/front/rpm ]] || fail "front page"
"$make_source" "$work/site" "$work/0.0.2-owner.rpm"
ok "the website is made, with and without a package"

dnf -y install "$work/0.0.1-owner.rpm" >"$work/dnf.log" 2>&1 || { cat "$work/dnf.log"; fail "installing from a file"; }
[[ $(version) == 0.0.1 ]] || fail "0.0.1 isn't installed"
ok "it installs from a downloaded file"

serve() { sed -i "s#^baseurl=.*#baseurl=file://$1/rpm/#" /etc/yum.repos.d/hatbox.repo; }
serve "$work/site"
dnf -y --refresh upgrade hatbox >"$work/dnf.log" 2>&1 || { cat "$work/dnf.log"; fail "updating"; }
[[ $(version) == 0.0.2 ]] || { cat "$work/dnf.log"; fail "still $(version) after updating"; }
ok "dnf updates it from the source"

# dnf leaves listings to the store, so ask for them as the store does.
dnf -y --refresh --setopt=optional_metadata_types=appstream makecache >"$work/dnf.log" 2>&1 || { cat "$work/dnf.log"; fail "reading the listing"; }
listing=$(find /var/cache/swcatalog /var/lib/swcatalog -type f -exec zgrep -l io.github.poland153.hatbox {} + 2>/dev/null || true)
[[ -n $listing ]] || { find /var/cache/swcatalog /var/lib/swcatalog "$work/site/rpm/repodata" -ls; cat "$work/dnf.log"; fail "no listing for Discover"; }
appstreamcli validate --no-net "$listing" >/dev/null || fail "the listing isn't valid"
ok "Discover and GNOME Software get its listing ($listing)"

# What someone who got into the website, but doesn't have the key, could try.
for bad in 0.0.3-stranger 0.0.4-nobody; do
  mkdir -p "$work/$bad/rpm"; cp "$work/$bad.rpm" "$work/$bad/rpm/"; createrepo_c --quiet "$work/$bad/rpm"
  serve "$work/$bad"
  if dnf -y --refresh upgrade hatbox >"$work/dnf.log" 2>&1; then cat "$work/dnf.log"; fail "dnf accepted $bad"; fi
  grep -q "${bad%-*}" "$work/dnf.log" || { cat "$work/dnf.log"; fail "$bad was never offered, so nothing was tested"; }
  [[ $(version) == 0.0.2 ]] || fail "$bad got installed"
done
ok "dnf refuses an update signed by someone else, or by nobody"

serve "$work/nowhere"
dnf -y --refresh makecache >"$work/dnf.log" 2>&1 || { cat "$work/dnf.log"; fail "dnf stops working when the website is down"; }
ok "dnf carries on when the website is down"

sed -i 's#^baseurl=.*#baseurl=https://poland153.github.io/hatbox/rpm/#' /etc/yum.repos.d/hatbox.repo
dnf -y remove hatbox >"$work/dnf.log" 2>&1 || { cat "$work/dnf.log"; fail "removing"; }
left=$(ls -d /etc/yum.repos.d/hatbox.repo* /etc/pki/rpm-gpg/RPM-GPG-KEY-hatbox /usr/libexec/hatbox 2>/dev/null || true)
[[ -z $left ]] || fail "left behind: $left"
ok "removing it takes the source away too"
